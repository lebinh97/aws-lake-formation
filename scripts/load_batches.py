"""Load every PENDING batch from the landing bucket into its Iceberg table.

For each table, oldest batch first:
  1. read the parquet, cast it to the Iceberg table's columns (missing column = FAILED)
  2. dedup inside the batch: keep the latest row per primary key (by updated_on)
  3. MERGE on the primary key: update only if the new row is newer, insert if new
     -> loading the same batch twice changes nothing
  4. mark the batch LOADED in DynamoDB (or FAILED + error)
Then check DynamoDB again, in case a batch arrived while this run was busy.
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
DATABASE = args["DATABASE"]
PRIMARY_KEYS = json.loads(args["PRIMARY_KEYS"])  # {"messages": ["message_id"], ...}
CDC_COLUMN = "updated_on"                         # every contract has it: last change in the source

spark = SparkSession.builder.getOrCreate()  # Iceberg settings come from --conf in glue-job.tf
batches = boto3.resource("dynamodb").Table(args["BATCHES_TABLE"])


def now():
    return datetime.now(timezone.utc).isoformat()


def pending_batches(table):
    """PENDING rows for one table, oldest batch_id first."""
    items, start = [], None
    while True:
        page = batches.query(
            KeyConditionExpression=Key("table_name").eq(table),
            FilterExpression=Attr("status").eq("PENDING"),
            **({"ExclusiveStartKey": start} if start else {}),
        )
        items += page["Items"]
        start = page.get("LastEvaluatedKey")
        if not start:
            return items  # sorted by batch_id (the range key)


def load(table, batch):
    target = f"glue_catalog.{DATABASE}.{table}"
    keys = PRIMARY_KEYS[table]

    # 1. Read + cast to the table's columns, in the table's order
    target_schema = spark.table(target).schema
    src = spark.read.parquet(batch["s3_path"])
    src = src.select([F.col(f.name).cast(f.dataType).alias(f.name) for f in target_schema])

    # 2. Same key twice in this batch -> keep the latest
    latest_first = Window.partitionBy(*keys).orderBy(F.col(CDC_COLUMN).desc())
    src = src.withColumn("_rn", F.row_number().over(latest_first)).filter("_rn = 1").drop("_rn")
    src = src.cache()
    row_count = src.count()
    src.createOrReplaceTempView("src")

    # 3. MERGE: newer rows update, new keys insert, older/equal rows are ignored
    on = " AND ".join(f"t.`{k}` = s.`{k}`" for k in keys)
    spark.sql(f"""
        MERGE INTO {target} t
        USING src s
        ON {on}
        WHEN MATCHED AND s.`{CDC_COLUMN}` > t.`{CDC_COLUMN}` THEN UPDATE SET *
        WHEN NOT MATCHED THEN INSERT *
    """)
    src.unpersist()
    return row_count


failed = []

# Loop until nothing is PENDING (max 5 rounds so a stuck batch can't loop forever)
for _ in range(5):
    found = False
    for table in PRIMARY_KEYS:
        for batch in pending_batches(table):
            found = True
            key = {"table_name": table, "batch_id": batch["batch_id"]}
            try:
                rows = load(table, batch)
                # 4. Only after the MERGE committed. If the job dies before this line,
                #    the batch stays PENDING and the next run MERGEs it again = no change
                batches.update_item(
                    Key=key,
                    UpdateExpression="SET #s = :s, loaded_at = :t, row_count = :n REMOVE #e",
                    ExpressionAttributeNames={"#s": "status", "#e": "error"},
                    ExpressionAttributeValues={":s": "LOADED", ":t": now(), ":n": rows},
                )
                print(f"{table} {batch['batch_id']}: LOADED {rows} rows")
            except Exception as e:
                batches.update_item(
                    Key=key,
                    UpdateExpression="SET #s = :s, failed_at = :t, #e = :e",
                    ExpressionAttributeNames={"#s": "status", "#e": "error"},
                    ExpressionAttributeValues={":s": "FAILED", ":t": now(), ":e": str(e)[:1000]},
                )
                print(f"{table} {batch['batch_id']}: FAILED {e}")
                failed.append(f"{table}/{batch['batch_id']}")
    if not found:
        break

# Make the Glue run itself show as failed, so it's visible in the console
if failed:
    raise RuntimeError(f"Failed batches: {failed}")
