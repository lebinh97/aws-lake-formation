"""Triggered by S3 when <batch_id>/_manifest.json lands in the landing bucket.

1. Read the batch manifest: {"batch_id": "batch-20261206093512", "tables": {"messages": {"status": "SUCCESS", "row_count": 26}, ...}}
   (<batch_id>/<table>/_manifest.json also fires this Lambda, and is skipped)
2. For each SUCCESS table: add a PENDING row to DynamoDB, only if (table, batch) isn't there yet = dedup
3. If anything is PENDING: start the Glue job (it loads ALL pending batches)
"""
import json
import os
from datetime import datetime, timezone
from urllib.parse import unquote_plus

import boto3

s3 = boto3.client("s3")
dynamodb = boto3.client("dynamodb")
glue = boto3.client("glue")

BATCHES_TABLE = os.environ["BATCHES_TABLE"]
GLUE_JOB = os.environ["GLUE_JOB"]
TABLES = os.environ["TABLES"].split(",")


def add_pending(table, batch_id, s3_path):
    """Add a PENDING row. Returns True if the batch still needs loading."""
    try:
        dynamodb.put_item(
            TableName=BATCHES_TABLE,
            Item={
                "table_name": {"S": table},
                "batch_id": {"S": batch_id},
                "status": {"S": "PENDING"},
                "s3_path": {"S": s3_path},
                "created_at": {"S": datetime.now(timezone.utc).isoformat()},
            },
            # Check + write in one step: two events for the same batch can't both get in
            ConditionExpression="attribute_not_exists(table_name)",
        )
        print(f"{table} {batch_id}: new -> PENDING")
        return True

    except dynamodb.exceptions.ConditionalCheckFailedException:
        # Seen before. Still PENDING = an earlier try didn't manage to start Glue -> start it again
        item = dynamodb.get_item(
            TableName=BATCHES_TABLE,
            Key={"table_name": {"S": table}, "batch_id": {"S": batch_id}},
        )["Item"]
        status = item["status"]["S"]
        print(f"{table} {batch_id}: already {status}")
        return status == "PENDING"


def handler(event, context):
    needs_load = False

    for record in event["Records"]:
        bucket = record["s3"]["bucket"]["name"]
        key = unquote_plus(record["s3"]["object"]["key"])  # e.g. batch-20261206093512/_manifest.json
        batch_folder, _ = key.rsplit("/", 1)               # e.g. batch-20261206093512
        if "/" in batch_folder:
            print(f"{key}: table manifest, skipped (only the batch manifest starts a load)")
            continue

        manifest = json.loads(s3.get_object(Bucket=bucket, Key=key)["Body"].read())
        batch_id = manifest["batch_id"]

        for table, info in manifest["tables"].items():
            if table not in TABLES:
                print(f"{table} {batch_id}: not a table this pipeline loads, skipped")
                continue
            if info["status"] != "SUCCESS":
                print(f"{table} {batch_id}: status {info['status']}, skipped")
                continue
            if add_pending(table, batch_id, f"s3://{bucket}/{batch_folder}/{table}/"):
                needs_load = True

    if not needs_load:
        print("Nothing to load")
        return

    try:
        run_id = glue.start_job_run(JobName=GLUE_JOB)["JobRunId"]
        print(f"Started {GLUE_JOB}: {run_id}")
    except glue.exceptions.ConcurrentRunsExceededException:
        # A run is busy. It re-checks for PENDING batches before it ends, so it will usually pick this up.
        # Raise anyway so AWS retries this Lambda in ~1-2 min, in case that run had already done its last check.
        raise RuntimeError(f"{GLUE_JOB} is already running, retrying later")
