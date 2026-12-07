"""S3 trigger on <batch_id>/_receipt.json. One flat folder per batch:
  <batch_id>/customers.parquet, customers.receipt.json, ... (x4 tables), _receipt.json (uploaded LAST)

1. Read the batch receipt: which tables are SUCCESS and loaded by this pipeline
   {"batch_id": "batch-20261206093512", "tables": {"messages": {"status": "SUCCESS", "row_count": 26}, ...}}
2. Check S3: each <table>.receipt.json is there, and every file it lists is there.
   Missing -> wait POLL_WAIT s and check again, up to POLL_RETRIES times (the upload may still be running)
3. DynamoDB: complete table -> PENDING + its file paths, still missing after the retries -> FAILED + what's missing
4. Anything PENDING -> start one Glue run for this batch, with --BATCH_ID <batch_id>
"""
import json
import os
import time
from datetime import datetime, timezone
from urllib.parse import unquote_plus

import boto3

s3 = boto3.client("s3")
glue = boto3.client("glue")
batches = boto3.resource("dynamodb").Table(os.environ["BATCHES_TABLE"])
GLUE_JOB = os.environ["GLUE_JOB"]
TABLES = os.environ["TABLES"].split(",")  # tables this pipeline loads

POLL_RETRIES = 3
POLL_WAIT = 5  # seconds; Lambda timeout in lambda.tf must cover POLL_RETRIES * POLL_WAIT


def read_json(bucket, key):
    return json.loads(s3.get_object(Bucket=bucket, Key=key)["Body"].read())


def check_files(bucket, batch_folder, tables):
    """Phase 2: per table, its receipt + every file it lists must be in the batch folder.
    Returns ({table: [s3 paths]} for complete tables, {table: [missing keys]})."""
    found = {o["Key"] for o in s3.list_objects_v2(Bucket=bucket, Prefix=f"{batch_folder}/").get("Contents", [])}
    complete, missing = {}, {}
    for table in tables:
        receipt_key = f"{batch_folder}/{table}.receipt.json"
        if receipt_key not in found:
            missing[table] = [receipt_key]
            continue
        keys = [f"{batch_folder}/{f}" for f in read_json(bucket, receipt_key)["files"]]
        if absent := [k for k in keys if k not in found]:
            missing[table] = absent
        else:
            complete[table] = [f"s3://{bucket}/{k}" for k in keys]
    return complete, missing


def put_row(table, batch_id, status, **fields):
    """Phase 3: write only if new, or still PENDING (an earlier try couldn't start Glue).
    LOADED / FAILED rows are never overwritten = the same batch can't load twice."""
    try:
        batches.put_item(
            Item={"table_name": table, "batch_id": batch_id, "status": status,
                  "created_at": datetime.now(timezone.utc).isoformat(), **fields},
            ConditionExpression="attribute_not_exists(batch_id) OR #s = :p",
            ExpressionAttributeNames={"#s": "status"},
            ExpressionAttributeValues={":p": "PENDING"},
        )
        print(f"{table} {batch_id}: {status} {fields}")
        return status == "PENDING"
    except batches.meta.client.exceptions.ConditionalCheckFailedException:
        print(f"{table} {batch_id}: already LOADED or FAILED, skipped")
        return False


def handle_batch(bucket, key):
    """Phases 1-3 for one batch receipt. Returns the batch_id if something is PENDING, else None."""
    batch_folder = key.rsplit("/", 1)[0]  # batch-20261206093512/_receipt.json -> batch-20261206093512

    # 1. Batch receipt -> tables to load
    receipt = read_json(bucket, key)
    batch_id = receipt["batch_id"]
    tables = []
    for table, info in receipt["tables"].items():
        if table in TABLES and info["status"] == "SUCCESS":
            tables.append(table)
        else:
            print(f"{table} {batch_id}: skipped (not loaded here, or status {info['status']})")

    # 2. Poll until every table receipt + data file is in S3, or the retries run out
    for attempt in range(POLL_RETRIES + 1):
        complete, missing = check_files(bucket, batch_folder, tables)
        if not missing or attempt == POLL_RETRIES:
            break
        print(f"{batch_id}: missing {missing}, retry {attempt + 1}/{POLL_RETRIES} in {POLL_WAIT}s")
        time.sleep(POLL_WAIT)

    # 3. DynamoDB rows
    needs_load = False
    for table, files in complete.items():
        if put_row(table, batch_id, "PENDING", s3_files=files):
            needs_load = True
    for table, absent in missing.items():
        put_row(table, batch_id, "FAILED", error=f"missing after {POLL_RETRIES} retries: {absent}")
    return batch_id if needs_load else None


def handler(event, context):
    # S3 puts the uploaded file in the event: Records[].s3.object.key = batch-20261206093512/_receipt.json
    for record in event["Records"]:
        key = unquote_plus(record["s3"]["object"]["key"])
        batch_id = handle_batch(record["s3"]["bucket"]["name"], key)

        # 4. One Glue run for this batch. Another batch still loading? Glue queues this run (glue-job.tf)
        if batch_id:
            run_id = glue.start_job_run(JobName=GLUE_JOB, Arguments={"--BATCH_ID": batch_id})["JobRunId"]
            print(f"{batch_id}: started {GLUE_JOB} run {run_id}")
