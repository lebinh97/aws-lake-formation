"""Glue job: load every PENDING batch into its Iceberg table, then mark it LOADED / FAILED in DynamoDB.

Per batch: cast to the table's columns -> keep the latest row per key (updated_on) -> MERGE.
MERGE only updates when updated_on is newer, so loading the same batch twice changes nothing.
"""
import json
import sys
from datetime import datetime, timezone

import boto3
from awsglue.utils import getResolvedOptions
from boto3.dynamodb.conditions import Attr, Key
from pyspark.sql import SparkSession, Window
from pyspark.sql import functions as F

args = getResolvedOptions(sys.argv, ["DATABASE", "BATCHES_TABLE", "PRIMARY_KEYS"])
PRIMARY_KEYS = json.loads(args["PRIMARY_KEYS"])  # {"messages": ["message_id"], ...}

spark = SparkSession.builder.getOrCreate()  # Iceberg settings: --conf in glue-job.tf
batches = boto3.resource("dynamodb").Table(args["BATCHES_TABLE"])


def load(table, s3_path):
    target = f"glue_catalog.{args['DATABASE']}.{table}"
    keys = PRIMARY_KEYS[table]

    # Cast to the table's columns, in its order (a missing column raises -> FAILED)
    src = spark.read.parquet(s3_path)
    src = src.select([F.col(f.name).cast(f.dataType).alias(f.name) for f in spark.table(target).schema])

    # Same key twice in this batch -> keep the latest
    latest = Window.partitionBy(*keys).orderBy(F.col("updated_on").desc())
    src = src.withColumn("_rn", F.row_number().over(latest)).filter("_rn = 1").drop("_rn")
    src.createOrReplaceTempView("src")  # MERGE below reads it by this name

    on = " AND ".join(f"t.{k} = s.{k}" for k in keys)
    spark.sql(f"""
        MERGE INTO {target} t USING src s ON {on}
        WHEN MATCHED AND s.updated_on > t.updated_on THEN UPDATE SET *
        WHEN NOT MATCHED THEN INSERT *
    """)
    return src.count()


failed = []

# Up to 5 rounds: a batch may land while this run is busy
for _ in range(5):
    pending = [
        (table, item)
        for table in PRIMARY_KEYS
        for item in batches.query(  # sorted by batch_id = oldest first
            KeyConditionExpression=Key("table_name").eq(table),
            FilterExpression=Attr("status").eq("PENDING"),
        )["Items"]
    ]
    if not pending:
        break

    for table, item in pending:
        key = {"table_name": table, "batch_id": item["batch_id"]}
        now = datetime.now(timezone.utc).isoformat()
        try:
            rows = load(table, item["s3_path"])
            # Only after MERGE committed: if the job dies before this, the batch stays PENDING and reloads safely
            batches.update_item(
                Key=key,
                UpdateExpression="SET #s = :s, loaded_at = :t, row_count = :n REMOVE #e",
                ExpressionAttributeNames={"#s": "status", "#e": "error"},
                ExpressionAttributeValues={":s": "LOADED", ":t": now, ":n": rows},
            )
            print(f"{table} {item['batch_id']}: LOADED {rows} rows")
        except Exception as e:
            batches.update_item(
                Key=key,
                UpdateExpression="SET #s = :s, failed_at = :t, #e = :e",
                ExpressionAttributeNames={"#s": "status", "#e": "error"},
                ExpressionAttributeValues={":s": "FAILED", ":t": now, ":e": str(e)[:1000]},
            )
            print(f"{table} {item['batch_id']}: FAILED {e}")
            failed.append(f"{table}/{item['batch_id']}")

# Show the Glue run as failed in the console
if failed:
    raise RuntimeError(f"Failed batches: {failed}")
