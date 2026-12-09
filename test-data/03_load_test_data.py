#!/usr/bin/env python3
"""Step 3: upload test batches to the landing bucket, in a safe order.

S3 can't upload several files as one step, so the order does the job, per batch:
  1. every <table>.parquet         (data first)
  2. every <table>.receipt.json
  3. _receipt.json LAST            (fires the Lambda, which then finds everything already there)

Usage (needs: pip install boto3, and AWS credentials for the account):
  python3 test-data/03_load_test_data.py                           every batch-* folder in test-data/data/
  python3 test-data/03_load_test_data.py batch-20261207090000 ...  only these
A batch that was already loaded is skipped by the Lambda (DynamoDB), so uploading it again is harmless.
"""
import glob
import os
import sys

import boto3

BUCKET = "lf-learn-dev-903036621622-landing"  # terraform output landing_bucket
DATA = os.path.join(os.path.dirname(os.path.abspath(__file__)), "data")  # test-data/data/


def load_test_data(bucket, batch_dirs):
    s3 = boto3.client("s3")
    for out in batch_dirs:
        batch_id = os.path.basename(out.rstrip("/"))
        files = sorted(os.listdir(out))
        ordered = ([f for f in files if f.endswith(".parquet")]
                   + [f for f in files if f.endswith(".receipt.json")]
                   + ["_receipt.json"])
        for f in ordered:
            s3.upload_file(f"{out}/{f}", bucket, f"{batch_id}/{f}")
        print(f"{batch_id}: uploaded {len(ordered)} files to s3://{bucket}/{batch_id}/")


names = sys.argv[1:] or sorted(os.path.basename(p) for p in glob.glob(f"{DATA}/batch-2*"))
load_test_data(BUCKET, [f"{DATA}/{n}" for n in names])
