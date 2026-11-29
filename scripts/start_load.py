"""Triggered by S3 when <batch_id>/_manifest.json lands in the landing bucket.

1. Read the manifest: {"batch_id": "batch-0001", "tables": ["conversations", "participants", "messages"]}
2. For each table: add a PENDING row to DynamoDB, only if (table, batch) isn't there yet = dedup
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
        key = unquote_plus(record["s3"]["object"]["key"])  # e.g. batch-0001/_manifest.json
        batch_folder = key.rsplit("/", 1)[0]               # e.g. batch-0001

        manifest = json.loads(s3.get_object(Bucket=bucket, Key=key)["Body"].read())
        batch_id = manifest["batch_id"]

        for table in manifest["tables"]:
            if table not in TABLES:
                print(f"{table} {batch_id}: not a table this pipeline loads, skipped")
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
