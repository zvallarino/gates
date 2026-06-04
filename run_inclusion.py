"""
run_inclusion.py
Runs classify_inclusion.sql against the Databricks SQL warehouse, waits for it
to finish, then previews the results so you can eyeball them.
 
Usage:  python run_inclusion.py [country]
Auth comes from the same ~/.databrickscfg profile the Databricks CLI uses.
"""
import sys
import time
from databricks.sdk import WorkspaceClient
 
# ---- config -----------------------------------------------------------------
COUNTRY      = sys.argv[1] if len(sys.argv) > 1 else "nigeria"
WAREHOUSE_ID = "35a3497367a15e28"
SQL_FILE     = "classify_inclusion.sql"
SRC_TABLE    = f"5_28_{COUNTRY}"
OUT_TABLE    = f"{COUNTRY}_inclusion"
OUTPUT_TABLE = f"workplace.`5_28_tiktok`.`{OUT_TABLE}`"
 
# Polling: start fast, back off, cap. Quick queries stay snappy; long ones
# don't spam logs. The main ai_query run will sit at the cap most of its life.
POLL_MIN_SECONDS  = 5
POLL_MAX_SECONDS  = 30
POLL_BACKOFF      = 1.5
 
MAIN_MAX_MINUTES    = 90   # cap for the ai_query run
PREVIEW_MAX_MINUTES = 5    # cap for preview queries (they should be quick)
 
# If more than this fraction of rows fail to parse into the struct, abort
# rather than silently handing a garbage table to the next stage.
UNPARSED_FAIL_THRESHOLD = 0.05
# -----------------------------------------------------------------------------
 
w = WorkspaceClient(profile="DEFAULT")
 
 
def run_sql(sql, max_minutes=PREVIEW_MAX_MINUTES):
    """Submit a statement async, poll to a terminal state, return the response.
 
    Uses wait_timeout='0s' so submission returns immediately; the polling loop
    is the single source of truth for state. Avoids the ~50s blocking wait the
    SDK does by default when ai_query is going to take minutes anyway.
    """
    resp = w.statement_execution.execute_statement(
        warehouse_id=WAREHOUSE_ID, statement=sql, wait_timeout="0s"
    )
    sid = resp.statement_id
    deadline = time.time() + max_minutes * 60
    sleep_s = POLL_MIN_SECONDS
 
    while resp.status.state.value in ("PENDING", "RUNNING"):
        if time.time() > deadline:
            raise TimeoutError(
                f"Statement {sid} still {resp.status.state.value} after "
                f"{max_minutes} min. Check Query History in the UI."
            )
        # UTC timestamp so it lines up with Databricks Query History.
        ts = time.strftime('%H:%M:%SZ', time.gmtime())
        print(f"  ...{resp.status.state.value} ({ts}) next poll in {sleep_s:.0f}s")
        time.sleep(sleep_s)
        sleep_s = min(sleep_s * POLL_BACKOFF, POLL_MAX_SECONDS)
        resp = w.statement_execution.get_statement(sid)
    return resp
 
 
def rows_from(resp):
    """Pull rows out, flagging the case where the SDK returned an external
    manifest instead of inline data (happens once result sets get larger)."""
    if resp.result is None:
        return []
    if resp.result.data_array is None:
        # External link manifest path — small previews shouldn't hit this, but
        # if a future LIMIT bump trips it we want a loud signal, not silence.
        print("  NOTE: result.data_array is None (external manifest); "
              "row count not shown inline.")
        return []
    return resp.result.data_array
 
 
def preview(label, sql):
    """Run a preview query and print rows, loudly surfacing any failure."""
    print(f"\n=== {label} ===")
    resp = run_sql(sql, max_minutes=PREVIEW_MAX_MINUTES)
    if resp.status.state.value != "SUCCEEDED":
        print("  QUERY FAILED:", resp.status.error)
        return None
    rows = rows_from(resp)
    for row in rows:
        print("  ", row)
    return rows
 
 
# ---- 1. read + run the SQL --------------------------------------------------
with open(SQL_FILE, "r", encoding="utf-8") as f:
    sql = f.read()
sql = sql.replace("{{SRC_TABLE}}", SRC_TABLE).replace("{{OUT_TABLE}}", OUT_TABLE)
 
print(f"Submitting {SQL_FILE} ...")
resp = run_sql(sql, max_minutes=MAIN_MAX_MINUTES)
if resp.status.state.value != "SUCCEEDED":
    print("FAILED:", resp.status.error)
    raise SystemExit(1)
print(f"SUCCEEDED. Table {OUTPUT_TABLE} created/replaced.")
 
# ---- 2. combined summary (one table scan instead of three) ------------------
# GROUPING SETS gives us: per-Include totals, per-(Include,Category) totals,
# and the grand total in one pass. We pull unparsed-row count out of the same
# result set via the row where Include is NULL.
print("\n=== summary (Include / Category / totals) ===")
summary_resp = run_sql(
    f"""
    SELECT
      inclusion_result.Include  AS inc,
      inclusion_result.Category AS cat,
      count(*)                  AS n
    FROM {OUTPUT_TABLE}
    GROUP BY GROUPING SETS ((inc), (inc, cat), ())
    ORDER BY inc NULLS FIRST, n DESC
    """,
    max_minutes=PREVIEW_MAX_MINUTES,
)
if summary_resp.status.state.value != "SUCCEEDED":
    print("  QUERY FAILED:", summary_resp.status.error)
    raise SystemExit(1)
 
summary_rows = rows_from(summary_resp)
total_rows   = 0
unparsed     = 0
for inc, cat, n in summary_rows:
    n = int(n)
    if inc is None and cat is None:
        total_rows = n
        print(f"  TOTAL: {n}")
    elif cat is None:
        # Per-Include subtotal. inc IS NULL here means the struct failed to parse.
        if inc is None:
            unparsed = n
            print(f"  unparsed (Include IS NULL): {n}")
        else:
            print(f"  Include={inc}: {n}")
    else:
        print(f"     [{inc}] {cat}: {n}")
 
# ---- 3. fail loud if too many rows didn't parse -----------------------------
if total_rows > 0:
    bad_frac = unparsed / total_rows
    if bad_frac > UNPARSED_FAIL_THRESHOLD:
        print(f"\nABORT: {unparsed}/{total_rows} rows ({bad_frac:.1%}) failed to "
              f"parse into the inclusion struct, above the "
              f"{UNPARSED_FAIL_THRESHOLD:.0%} threshold. Not handing a garbage "
              f"table to the next stage. Check the ai_query response shape.")
        raise SystemExit(2)
 
# ---- 4. sample INCLUDED rows for sanity check -------------------------------
print("\n=== sample INCLUDED rows (transcript trimmed) ===")
sample_resp = run_sql(
    f"SELECT inclusion_result.Category, inclusion_result.Include_Reason, transcript "
    f"FROM {OUTPUT_TABLE} WHERE inclusion_result.Include = 'Y' LIMIT 20",
    max_minutes=PREVIEW_MAX_MINUTES,
)

ep = w.serving_endpoints.get("databricks-claude-haiku-4-5")
print(ep.as_dict())

if sample_resp.status.state.value == "SUCCEEDED":
    for row in rows_from(sample_resp):
        cat, reason, text = row[0], row[1], (row[2] or "")[:90].replace("\n", " ")
        print(f"  [{cat}] {reason}  ::  {text}...")
else:
    print("  QUERY FAILED:", sample_resp.status.error)