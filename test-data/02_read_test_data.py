#!/usr/bin/env python3
"""Step 2: print the parquet files of a test batch: row count + first rows.

Usage: python3 test-data/02_read_test_data.py [batch folder] [rows]
  python3 test-data/02_read_test_data.py                                  latest batch, 2 rows
  python3 test-data/02_read_test_data.py batch-20261206133333 5           that batch, 5 rows
(needs: pip install pyarrow)
"""
import glob
import os
import sys

import pyarrow.parquet as pq

DATA = os.path.join(os.path.dirname(os.path.abspath(__file__)), "data")  # test-data/data/
batch = sys.argv[1] if len(sys.argv) > 1 else sorted(glob.glob(f"{DATA}/batch-2*"))[-1]  # newest by name
batch = batch if os.path.isdir(batch) else f"{DATA}/{batch}"
n = int(sys.argv[2]) if len(sys.argv) > 2 else 2

print(f"### {os.path.basename(batch)}")
for path in sorted(glob.glob(f"{batch}/*.parquet")):
    table = pq.read_table(path)
    print(f"\n== {os.path.basename(path)}  ({table.num_rows} rows, showing {min(n, table.num_rows)})")
    for row in table.slice(0, n).to_pylist():
        print({k: str(v) if v is not None else None for k, v in row.items()})
