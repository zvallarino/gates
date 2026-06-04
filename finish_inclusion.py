"""
finish_inclusion.py
Recovery script: the main run_inclusion.py timed out client-side at 30 min,
but the ai_query keeps running on Databricks. This polls the existing
statement until it's done, then runs the same summary + sample block.

Usage:  python finish_inclusion.py
"""
import time
from databricks.sdk import WorkspaceClient

# ---- config (matches run_inclusion.py) -------------------------------------
STATEMENT_ID = "01f15ee6-3a8f-161e-9bf8-f659b22f2a51"
WAREHOUSE_ID = "35a3497367a15e28"
COUNTRY      = "nigeria"
OUT_TABLE    = f"{COUNTRY}_inclusion"
OUTPUT_TABLE = f"workplace.`5_28_tiktok`.`{OUT_TABLE}`"

POLL_SECONDS = 30
MAX_WAIT_MIN = 120   # generous; the run is already mostly done
UNPARSED_FAIL_THRESHOLD = 0.05
# ---------------------------------------------------------------------------

w = WorkspaceClient(profile="DEFAULT")


def run_sql(sql, max_minutes=5):
    resp = w.statement_execution.execute_statement(
        warehouse_id=WAREHOUSE_ID, statement=sql, wait_timeout="0s"
    )
    sid = resp.statement_id
    deadline = time.time() + max_minutes * 60
    while resp.status.state.value in ("PENDING", "RUNNING"):
        if time.time() > deadline:
            raise TimeoutError(f"{sid} still {resp.status.state.value}")
        time.sleep(5)
        resp = w.statement_execution.get_statement(sid)
    return resp


def rows_from(resp):
    if resp.result is None or resp.result.data_array is None:
        return []
    return resp.result.data_array


# ---- 1. wait for the main statement to finish ------------------------------
print(f"Checking statement {STATEMENT_ID} ...")
resp = w.statement_execution.get_statement(STATEMENT_ID)
deadline = time.time() + MAX_WAIT_MIN * 60

while resp.status.state.value in ("PENDING", "RUNNING"):
    if time.time() > deadline:
        print(f"Still {resp.status.state.value} after {MAX_WAIT_MIN} min. Check the UI.")
        raise SystemExit(1)
    ts = time.strftime('%H:%M:%SZ', time.gmtime())
    print(f"  ...{resp.status.state.value} ({ts}) next poll in {POLL_SECONDS}s")
    time.sleep(POLL_SECONDS)
    resp = w.statement_execution.get_statement(STATEMENT_ID)

if resp.status.state.value != "SUCCEEDED":
    print(f"Statement ended in state {resp.status.state.value}:", resp.status.error)
    raise SystemExit(1)
print(f"Main statement SUCCEEDED. Table {OUTPUT_TABLE} is ready.")

# ---- 2. summary -------------------------------------------------------------
print("\n=== summary (Include / Category / totals) ===")
summary_resp = run_sql(f"""
    SELECT
      inclusion_result.Include  AS inc,
      inclusion_result.Category AS cat,
      count(*)                  AS n
    FROM {OUTPUT_TABLE}
    GROUP BY GROUPING SETS ((inc), (inc, cat), ())
    ORDER BY inc NULLS FIRST, n DESC
""")
if summary_resp.status.state.value != "SUCCEEDED":
    print("  QUERY FAILED:", summary_resp.status.error)
    raise SystemExit(1)

total_rows = 0
unparsed   = 0
for inc, cat, n in rows_from(summary_resp):
    n = int(n)
    if inc is None and cat is None:
        total_rows = n
        print(f"  TOTAL: {n}")
    elif cat is None:
        if inc is None:
            unparsed = n
            print(f"  unparsed (Include IS NULL): {n}")
        else:
            print(f"  Include={inc}: {n}")
    else:
        print(f"     [{inc}] {cat}: {n}")

if total_rows > 0:
    bad_frac = unparsed / total_rows
    if bad_frac > UNPARSED_FAIL_THRESHOLD:
        print(f"\nABORT: {unparsed}/{total_rows} rows ({bad_frac:.1%}) failed to parse.")
        raise SystemExit(2)

# ---- 3. sample INCLUDED rows ------------------------------------------------
print("\n=== sample INCLUDED rows (transcript trimmed) ===")
sample_resp = run_sql(
    f"SELECT inclusion_result.Category, inclusion_result.Include_Reason, transcript "
    f"FROM {OUTPUT_TABLE} WHERE inclusion_result.Include = 'Y' LIMIT 20"
)
if sample_resp.status.state.value == "SUCCEEDED":
    for row in rows_from(sample_resp):
        cat, reason, text = row[0], row[1], (row[2] or "")[:90].replace("\n", " ")
        print(f"  [{cat}] {reason}  ::  {text}...")
else:
    print("  QUERY FAILED:", sample_resp.status.error)
