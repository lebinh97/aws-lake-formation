"""Glue job: load ONE batch (--BATCH_ID, passed by the Lambda) into Iceberg, then mark it LOADED / FAILED in DynamoDB.

Per table of the batch that is PENDING: cast to the table's columns -> keep the latest row per key (updated_on) -> MERGE.
MERGE only updates when updated_on is newer, so loading the same batch twice changes nothing,
and batches can load in any order.

Logs (CloudWatch, log stream = job run id):
  /aws-glue/jobs/output   one line: "<batch_id>: SUCCESS tables [...]" or "<batch_id>: FAILED tables [...]"
  /aws-glue/jobs/error    every step: arguments, DynamoDB row, row counts, LOADED / full errors
"""
import json
import logging
import sys
from datetime import datetime, timezone

import boto3
from awsglue.utils import getResolvedOptions
from pyspark.sql import SparkSession, Window
from pyspark.sql import functions as F

args = getResolvedOptions(sys.argv, ["DATABASE", "BATCHES_TABLE", "PRIMARY_KEYS", "BATCH_ID"])
BATCH_ID = args["BATCH_ID"]                       # e.g. batch-20261206093512
PRIMARY_KEYS = json.loads(args["PRIMARY_KEYS"])  # {"messages": ["message_id"], ...}

# Details -> stderr = error log, each line tagged [load_batches <batch_id>] to find it among Spark's lines
logging.basicConfig(stream=sys.stderr, level=logging.INFO, force=True,
                    format=f"%(asctime)s %(levelname)s [load_batches {BATCH_ID}] %(message)s")
log = logging.getLogger("load_batches")
log.info(f"start: BATCH_ID={BATCH_ID} (from Lambda), DATABASE={args['DATABASE']}, "
         f"BATCHES_TABLE={args['BATCHES_TABLE']}, PRIMARY_KEYS={PRIMARY_KEYS}")

spark = SparkSession.builder.getOrCreate()  # Iceberg settings: --conf in glue-job.tf
batches = boto3.resource("dynamodb").Table(args["BATCHES_TABLE"])


def load(table, s3_files):
    target = f"glue_catalog.{args['DATABASE']}.{table}"
    keys = PRIMARY_KEYS[table]

    # Cast to the table's columns, in its order (a missing column raises -> FAILED)
    src = spark.read.parquet(*s3_files)  # exact files from the table receipt (folder holds all tables)
    log.info(f"{table}: read {src.count()} rows from {s3_files}")
    src = src.select([F.col(f.name).cast(f.dataType).alias(f.name) for f in spark.table(target).schema])

    # Same key twice in this batch -> keep the latest
    latest = Window.partitionBy(*keys).orderBy(F.col("updated_on").desc())
    src = src.withColumn("_rn", F.row_number().over(latest)).filter("_rn = 1").drop("_rn")
    rows = src.count()
    log.info(f"{table}: {rows} rows after dedup on {keys}")
    src.createOrReplaceTempView("src")  # MERGE below reads it by this name

    on = " AND ".join(f"t.{k} = s.{k}" for k in keys)
    spark.sql(f"""
        MERGE INTO {target} t USING src s ON {on}
        WHEN MATCHED AND s.updated_on > t.updated_on THEN UPDATE SET *
        WHEN NOT MATCHED THEN INSERT *
    """)
    return rows


loaded, failed = [], []

for table in PRIMARY_KEYS:
    key = {"table_name": table, "batch_id": BATCH_ID}
    item = batches.get_item(Key=key).get("Item")
    log.info(f"{table}: DynamoDB row before = {item}")
    if not item or item["status"] != "PENDING":
        log.info(f"{table}: skipped ({item['status'] if item else 'no row for this batch'})")
        continue

    now = datetime.now(timezone.utc).isoformat()
    try:
        rows = load(table, item["s3_files"])
        # Only after MERGE committed: if the job dies before this, the row stays PENDING and a re-run is safe
        batches.update_item(
            Key=key,
            UpdateExpression="SET #s = :s, loaded_at = :t, row_count = :n REMOVE #e",
            ExpressionAttributeNames={"#s": "status", "#e": "error"},
            ExpressionAttributeValues={":s": "LOADED", ":t": now, ":n": rows},
        )
        log.info(f"{table}: LOADED {rows} rows")
        loaded.append(table)
    except Exception as e:
        log.exception(f"{table}: load failed")  # full stack trace
        batches.update_item(
            Key=key,
            UpdateExpression="SET #s = :s, failed_at = :t, #e = :e",
            ExpressionAttributeNames={"#s": "status", "#e": "error"},
            ExpressionAttributeValues={":s": "FAILED", ":t": now, ":e": str(e)[:1000]},
        )
        failed.append(table)

# The one line in the output log
if failed:
    print(f"{BATCH_ID}: FAILED tables {failed}")
    raise RuntimeError(f"{BATCH_ID}: failed tables {failed}")  # marks the Glue run as failed
print(f"{BATCH_ID}: SUCCESS tables {loaded}")
