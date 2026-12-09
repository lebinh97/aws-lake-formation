#!/usr/bin/env python3
"""Step 1: write random test batches to test-data/data/ (gitignored). Then 02_read_test_data.py, 03_load_test_data.py.

  test-data/data/batch-20261207090000/      (one flat folder)
    customers.parquet  + customers.receipt.json   {"batch_id", "table", "files": ["customers.parquet"], "row_count"}
    conversations.*  participants.*  messages.*  (same)
    _receipt.json   {"batch_id", "tables": {"customers": {"status": "SUCCESS", "row_count": 4}, ...}}  <- upload LAST
  Only _receipt.json ends in "_receipt.json", so only it fires the Lambda.

Batch times: <start_time>, then +1 hour per batch. Chats in a batch happen in the hour before its time.
Same SEED + start_time = same data. Change either for different ids and data.
Built-in test cases:
  - one message is in each batch twice (older version first): only the edited one should load
  - customers come back in later batches with a newer updated_on: MERGE should update them

Usage (needs: pip install pyarrow):
  python3 test-data/01_gen_test_data.py <start_time yyyymmddhhmmss> [n_batches, default 3]
  python3 test-data/01_gen_test_data.py 20261207090000      -> batch-20261207090000, -100000, -110000
  python3 test-data/01_gen_test_data.py 20261207120000 2    -> batch-20261207120000, -130000
"""
import json
import os
import random
import sys
from datetime import datetime, timedelta
from decimal import Decimal

import pyarrow as pa
import pyarrow.parquet as pq

HERE = os.path.dirname(os.path.abspath(__file__))     # test-data/
DATA = os.path.join(HERE, "data")                     # batches are written here
CONTRACTS = os.path.join(HERE, "..", "data-contracts")

SEED = 42            # change me -> different batch ids + data
N_BATCHES = 3        # default batches per run, 1 hour apart (2nd argument overrides)
CHATS_PER_BATCH = 5

TABLES = ["customers", "conversations", "participants", "messages"]
TYPES = {"string": pa.string(), "int": pa.int32(), "timestamp": pa.timestamp("us"),
         "decimal(12,2)": pa.decimal128(12, 2)}

QUEUES = {"q-01": 1, "q-02": 2, "q-03": 3}  # queue_id -> priority
AGENTS = {"a-01": "Linh", "a-02": "Minh", "a-03": "Hoa", "a-04": "Tuan"}
FIRST = ["An", "Binh", "Chi", "Dung", "Giang", "Hai", "Khanh", "Lan", "Mai", "Nam"]
LAST = ["Nguyen", "Tran", "Le", "Pham", "Hoang", "Vu"]
CUSTOMER_LINES = ["My payment went through but the shop says it failed", "I see a charge I didn't make",
                  "How do I change my phone number?", "My card was declined", "Ok, thanks", "Still not working"]
AGENT_LINES = ["Let me check your recent transactions", "I've blocked the card for now",
               "Can you confirm your date of birth?", "The refund will arrive in 3-5 days", "Anything else?"]

if len(sys.argv) not in (2, 3):
    sys.exit("Usage: python3 test-data/01_gen_test_data.py <start_time yyyymmddhhmmss> [n_batches], e.g. 20261207090000 3")
START = datetime.strptime(sys.argv[1], "%Y%m%d%H%M%S")  # first batch time
N_BATCHES = int(sys.argv[2]) if len(sys.argv) == 3 else N_BATCHES

rng = random.Random(f"{SEED}-{sys.argv[1]}")  # new start time -> new data, not the same ids again


def new_id(prefix):
    return f"{prefix}-{rng.getrandbits(32):08x}"


def secs(lo, hi):
    return timedelta(seconds=rng.randint(lo, hi))


# Customer pool for this SEED. A customer can chat in several batches -> newer updated_on = an update
customers = []
for _ in range(8):
    name = f"{rng.choice(FIRST)} {rng.choice(LAST)}"
    customers.append(dict(
        customer_id=new_id("c"), full_name=name,
        email=f"{name.lower().replace(' ', '.')}{rng.randint(1, 99)}@example.com",
        phone_number=f"+849{rng.randint(10_000_000, 99_999_999)}", country="VN",
        preferred_language=rng.choice(["vi", "en"]),
        segment=rng.choices(["standard", "vip", "enterprise"], weights=[6, 3, 1])[0],
        lifetime_value=Decimal(rng.randint(0, 5_000_000)).scaleb(-2),
        created_at=datetime(2025, 1, 1) + secs(0, 300 * 86400),
    ))


def chat(start, rows):
    """One customer chat, 1 leg or 2 (transfer). Appends to rows[table]."""
    cust = rng.choice(customers)
    cust["lifetime_value"] += Decimal(rng.randint(0, 50_000)).scaleb(-2)  # changes every time they show up
    rows["customers"][cust["customer_id"]] = dict(cust, updated_on=start)

    legs = 2 if rng.random() < 0.3 else 1
    initial = prev = None
    t = start
    for leg in range(legs):
        conv_id = new_id("conv")
        initial = initial or conv_id
        queue, agent = rng.choice(list(QUEUES)), rng.choice(list(AGENTS))
        enqueued = t + secs(1, 10)
        connected = enqueued + secs(10, 300)

        p_cust, p_agent = new_id("p"), new_id("p")
        speakers = [(p_cust, CUSTOMER_LINES), (p_agent, AGENT_LINES)]
        sent, first_response = enqueued, None
        for i in range(rng.randint(2, 6)):  # customer first, then take turns
            pid, lines = speakers[i % 2]
            sent = max(sent, connected) + secs(5, 90) if i else enqueued
            first_response = first_response or (sent if pid == p_agent else None)
            rows["messages"].append(dict(
                message_id=new_id("m"), conversation_id=conv_id, participant_id=pid,
                message_type="MESSAGE", content_type="text/plain", content=rng.choice(lines),
                attachment_name=None, attachment_s3_uri=None, sent_at=sent, updated_on=sent))
        ended = sent + secs(10, 60)
        transferred = leg < legs - 1

        rows["participants"] += [
            dict(participant_id=p_cust, conversation_id=conv_id, participant_role="CUSTOMER",
                 customer_id=cust["customer_id"], agent_id=None, display_name=cust["full_name"].split()[0],
                 joined_at=t, left_at=ended, updated_on=ended),
            dict(participant_id=p_agent, conversation_id=conv_id, participant_role="AGENT",
                 customer_id=None, agent_id=agent, display_name=AGENTS[agent],
                 joined_at=connected, left_at=ended, updated_on=ended),
        ]
        rows["conversations"].append(dict(
            conversation_id=conv_id, initial_conversation_id=initial, previous_conversation_id=prev,
            queue_id=queue, initiation_method="TRANSFER" if prev else "API", channel="CHAT",
            priority=QUEUES[queue], status="ENDED", initiated_at=t, enqueued_at=enqueued,
            agent_connected_at=connected, first_agent_response_at=first_response, disconnected_at=ended,
            disconnect_reason="TRANSFERRED" if transferred else rng.choice(["CUSTOMER_DISCONNECT", "AGENT_DISCONNECT"]),
            csat_score=None if transferred else rng.choice([None, 1, 2, 3, 4, 5]),
            updated_on=ended + secs(0, 60)))
        prev, t = conv_id, ended


def write_batch(batch_time):
    batch_id = f"batch-{batch_time:%Y%m%d%H%M%S}"
    out = f"{DATA}/{batch_id}"
    rows = {"customers": {}, "conversations": [], "participants": [], "messages": []}
    for _ in range(CHATS_PER_BATCH):
        chat(batch_time - timedelta(minutes=60) + secs(0, 30 * 60), rows)  # chats end before the batch time
    rows["customers"] = list(rows["customers"].values())

    # Same message twice: older version first, edited version 10s later. Only the edited one should load
    i = rng.randrange(len(rows["messages"]))
    old = dict(rows["messages"][i])
    rows["messages"][i].update(content=old["content"] + " (edited)", updated_on=old["updated_on"] + timedelta(seconds=10))
    rows["messages"].insert(i, old)

    os.makedirs(out, exist_ok=True)
    status = {}
    for table in TABLES:
        # Column names, order and types come from the data contract
        contract = json.load(open(f"{CONTRACTS}/{table}-data-contract.json"))
        schema = pa.schema([(c["name"], TYPES[c["type"]], c["nullable"]) for c in contract["columns"]])
        pq.write_table(pa.Table.from_pylist(rows[table], schema=schema), f"{out}/{table}.parquet")

        n = len(rows[table])
        with open(f"{out}/{table}.receipt.json", "w") as f:
            json.dump({"batch_id": batch_id, "table": table, "files": [f"{table}.parquet"], "row_count": n}, f, indent=2)
        status[table] = {"status": "SUCCESS", "row_count": n}

    with open(f"{out}/_receipt.json", "w") as f:
        json.dump({"batch_id": batch_id, "tables": status}, f, indent=2)
    print(out, {t: s["row_count"] for t, s in status.items()})


for b in range(N_BATCHES):
    write_batch(START + timedelta(hours=b))
