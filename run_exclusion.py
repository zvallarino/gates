"""
run_exclusion.py
Runs classify_exclusion.sql, waits (up to 90 min) with a live elapsed-time
display, then previews results. If it hits the wait cap it exits cleanly with
the statement ID -- the query keeps running server-side either way.

Usage:  python run_exclusion.py [country]      e.g. python run_exclusion.py kenya
        (defaults to nigeria if no country is given)
"""
import sys
import time
from databricks.sdk import WorkspaceClient

# ---- config -----------------------------------------------------------------
COUNTRY      = sys.argv[1] if len(sys.argv) > 1 else "nigeria"
WAREHOUSE_ID = "35a3497367a15e28"
SQL_FILE     = "classify_exclusion.sql"
SRC_TABLE    = f"5_28_{COUNTRY}"                              # source table
OUT_TABLE    = f"{COUNTRY}_exclusion"                         # output table (short name)
OUTPUT_TABLE = f"workplace.`5_28_tiktok`.`{OUT_TABLE}`"       # fully-qualified, for previews
POLL_SECONDS = 15
MAX_MINUTES  = 90          # how long the SCRIPT waits; the query itself has no such cap
# -----------------------------------------------------------------------------

# optional guardrail against typos creating a junk table
ALLOWED = {"nigeria", "kenya","india","pakistan"}
if COUNTRY not in ALLOWED:
    raise SystemExit(f"Unknown country '{COUNTRY}'. Expected one of: {sorted(ALLOWED)}")

w = WorkspaceClient(profile="DEFAULT")


def _fmt(seconds):
    m, s = divmod(int(seconds), 60)
    return f"{m}m{s:02d}s"


def run_sql(sql, wait="50s"):
    """
    Submit a statement and poll to a terminal state.
    Returns (resp, timed_out). If timed_out is True the statement is still
    RUNNING server-side and resp holds its last-known status.
    """
    start = time.time()
    resp = w.statement_execution.execute_statement(
        warehouse_id=WAREHOUSE_ID, statement=sql, wait_timeout=wait)
    sid = resp.statement_id
    deadline = start + MAX_MINUTES * 60
    while resp.status.state.value in ("PENDING", "RUNNING"):
        elapsed = time.time() - start
        if time.time() > deadline:
            return resp, True
        # live, single-line elapsed display (overwrites itself)
        print(f"\r  {resp.status.state.value}  elapsed {_fmt(elapsed)}  "
              f"(waiting up to {MAX_MINUTES}m)   ", end="", flush=True)
        time.sleep(POLL_SECONDS)
        resp = w.statement_execution.get_statement(sid)
    print()  # newline after the live line finishes
    return resp, False


def preview(label, sql):
    print(f"\n=== {label} ===")
    resp, _ = run_sql(sql, wait="30s")
    if resp.status.state.value != "SUCCEEDED":
        print("  QUERY FAILED:", resp.status.error); return
    for row in (resp.result.data_array or []):
        print("  ", row)


# ---- run the main statement -------------------------------------------------
with open(SQL_FILE, "r", encoding="utf-8") as f:
    sql = f.read()
sql = sql.replace("{{SRC_TABLE}}", SRC_TABLE).replace("{{OUT_TABLE}}", OUT_TABLE)

print(f"Submitting {SQL_FILE} for '{COUNTRY}' ...  (this is the big run; live timer below)")
print(f"  source: workplace.5_28_tiktok.{SRC_TABLE}  ->  output: {OUTPUT_TABLE}")
resp, timed_out = run_sql(sql)

if timed_out:
    print()
    print("=" * 70)
    print(f"  Script stopped waiting after {MAX_MINUTES} min, but the query is")
    print("  STILL RUNNING server-side. Nothing is broken; nothing was lost.")
    print(f"  Statement ID: {resp.statement_id}")
    print("  Check it later with check.py, or watch it in the Databricks")
    print("  Query History UI. Do NOT re-run this script -- that would restart")
    print("  the job from scratch via CREATE OR REPLACE.")
    print("=" * 70)
    raise SystemExit(0)          # clean exit, no traceback

if resp.status.state.value != "SUCCEEDED":
    print("FAILED:", resp.status.error); raise SystemExit(1)
print(f"SUCCEEDED. Table {OUTPUT_TABLE} created/replaced.")

# ---- previews ---------------------------------------------------------------
preview("Exclude Y/N split",
    f"SELECT exclusion_result.Exclude AS exc, count(*) AS n FROM {OUTPUT_TABLE} GROUP BY 1 ORDER BY 1")

preview("Category breakdown (excluded rows)",
    f"SELECT exclusion_result.Exclude_Category AS cat, count(*) AS n FROM {OUTPUT_TABLE} "
    f"WHERE exclusion_result.Exclude = 'Y' GROUP BY 1 ORDER BY n DESC")

preview("RESCUE rows (excluded but herbal/traditional angle -- review these)",
    f"SELECT exclusion_result.Exclude_Reason, exclusion_result.Exclude_Category FROM {OUTPUT_TABLE} "
    f"WHERE exclusion_result.Rescue = 'Y'")

preview("Unparsed rows (Exclude null)?",
    f"SELECT count(*) AS unparsed FROM {OUTPUT_TABLE} WHERE exclusion_result.Exclude IS NULL")

print("\n=== sample EXCLUDED rows (transcript trimmed) ===")
resp, _ = run_sql(
    f"SELECT exclusion_result.Exclude_Category, exclusion_result.Rescue, "
    f"exclusion_result.Exclude_Reason, transcript "
    f"FROM {OUTPUT_TABLE} WHERE exclusion_result.Exclude = 'Y' LIMIT 20", wait="30s")
if resp.status.state.value == "SUCCEEDED":
    for row in (resp.result.data_array or []):
        cat, rescue, reason, text = row[0], row[1], row[2], (row[3] or "")[:80].replace("\n", " ")
        print(f"  [{cat}|rescue={rescue}] {reason}  ::  {text}...")
else:
    print("  QUERY FAILED:", resp.status.error)