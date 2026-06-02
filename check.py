import sys
from databricks.sdk import WorkspaceClient

w = WorkspaceClient(profile="DEFAULT")
WAREHOUSE = "35a3497367a15e28"
SOURCE = "workplace.`5_28_tiktok`.`5_28_kenya`"

# which output table to check; default to exclusion, pass 'inclusion' to switch
which = sys.argv[1] if len(sys.argv) > 1 else "exclusion"
OUT = f"workplace.`5_28_tiktok`.`kenya_{which}`"

def count(tbl):
    r = w.statement_execution.execute_statement(
        warehouse_id=WAREHOUSE, statement=f"SELECT count(*) AS n FROM {tbl}",
        wait_timeout="30s")
    if r.status.state.value != "SUCCEEDED":
        return f"(query failed: {r.status.error})"
    return r.result.data_array[0][0]

print(f"Source rows:      {count(SOURCE)}")
print(f"{which} table:    {count(OUT)}")
print("\nNote: CREATE OR REPLACE swaps the table atomically at the END.")
print("Until the run finishes you'll see the OLD count (e.g. 50 from the")
print("trial). When it matches the source count, the run is done.")