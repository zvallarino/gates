"""
run_classify.py
Runs classify_inclusion.sql against the Databricks SQL warehouse, waits for it
to finish, then previews the results so you can eyeball them.
 
Usage:  python run_classify.py
Auth comes from the same ~/.databrickscfg profile the Databricks CLI uses.
"""
import time
from databricks.sdk import WorkspaceClient
import sys

# ---- config -----------------------------------------------------------------
COUNTRY      = sys.argv[1] if len(sys.argv) > 1 else "nigeria"
WAREHOUSE_ID = "35a3497367a15e28"
SQL_FILE     = "classify_inclusion.sql"
SRC_TABLE    = f"5_28_{COUNTRY}"
OUT_TABLE    = f"{COUNTRY}_inclusion"
OUTPUT_TABLE = f"workplace.`5_28_tiktok`.`{OUT_TABLE}`"
POLL_SECONDS = 10
MAX_MINUTES  = 30                          # safety cap for the full run
# -----------------------------------------------------------------------------
 
w = WorkspaceClient(profile="DEFAULT")
 
 
def run_sql(sql, wait="50s"):
    """Submit a statement, poll to a terminal state, return the response."""
    resp = w.statement_execution.execute_statement(
        warehouse_id=WAREHOUSE_ID, statement=sql, wait_timeout=wait
    )
    sid = resp.statement_id
    deadline = time.time() + MAX_MINUTES * 60
    while resp.status.state.value in ("PENDING", "RUNNING"):
        if time.time() > deadline:
            raise TimeoutError(
                f"Statement {sid} still {resp.status.state.value} after "
                f"{MAX_MINUTES} min. Check Query History in the UI."
            )
        print(f"  ...{resp.status.state.value} ({time.strftime('%H:%M:%S')})")
        time.sleep(POLL_SECONDS)
        resp = w.statement_execution.get_statement(sid)
    return resp
 
 
def preview(label, sql):
    """Run a preview query and print rows, loudly surfacing any failure."""
    print(f"\n=== {label} ===")
    resp = run_sql(sql, wait="30s")
    if resp.status.state.value != "SUCCEEDED":
        print("  QUERY FAILED:", resp.status.error)
        return
    for row in (resp.result.data_array or []):
        print("  ", row)
 
 
# ---- 1. read + run the SQL --------------------------------------------------
with open(SQL_FILE, "r", encoding="utf-8") as f:
    sql = f.read()
sql = sql.replace("{{SRC_TABLE}}", SRC_TABLE).replace("{{OUT_TABLE}}", OUT_TABLE)
 
print(f"Submitting {SQL_FILE} ...")
resp = run_sql(sql)
if resp.status.state.value != "SUCCEEDED":
    print("FAILED:", resp.status.error)
    raise SystemExit(1)
print(f"SUCCEEDED. Table {OUTPUT_TABLE} created/replaced.")
 
# ---- 2. previews (inclusion_result is now a typed STRUCT) -------------------
preview("Include Y/N split",
    f"SELECT inclusion_result.Include AS inc, count(*) AS n "
    f"FROM {OUTPUT_TABLE} GROUP BY 1 ORDER BY 1")
 
preview("Category breakdown (for INCLUDED rows)",
    f"SELECT inclusion_result.Category AS cat, count(*) AS n "
    f"FROM {OUTPUT_TABLE} WHERE inclusion_result.Include = 'Y' "
    f"GROUP BY 1 ORDER BY n DESC")
 
preview("Any rows where the struct failed to parse (Include is null)?",
    f"SELECT count(*) AS unparsed FROM {OUTPUT_TABLE} "
    f"WHERE inclusion_result.Include IS NULL")
 
# sample rows per category so you can sanity-check the sort
print("\n=== sample INCLUDED rows (transcript trimmed) ===")
resp = run_sql(
    f"SELECT inclusion_result.Category, inclusion_result.Include_Reason, transcript "
    f"FROM {OUTPUT_TABLE} WHERE inclusion_result.Include = 'Y' LIMIT 20", wait="30s")
if resp.status.state.value == "SUCCEEDED":
    for row in (resp.result.data_array or []):
        cat, reason, text = row[0], row[1], (row[2] or "")[:90].replace("\n", " ")
        print(f"  [{cat}] {reason}  ::  {text}...")
else:
    print("  QUERY FAILED:", resp.status.error)
 