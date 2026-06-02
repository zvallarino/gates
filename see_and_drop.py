# see_and_drop.py — STAGE 1: inspect unnamed_61 before deciding to drop
from databricks.sdk import WorkspaceClient

w = WorkspaceClient(profile="DEFAULT")
WAREHOUSE = "35a3497367a15e28"
TABLE = "workplace.`5_28_tiktok`.`5_28_nigeria`"

def run(sql):
    r = w.statement_execution.execute_statement(
        warehouse_id=WAREHOUSE, statement=sql, wait_timeout="30s"
    )
    if r.status.state.value != "SUCCEEDED":
        print("  FAILED:", r.status.error)
        return None
    cols = [c.name for c in r.manifest.schema.columns] if r.manifest and r.manifest.schema else []
    rows = r.result.data_array if (r.result and r.result.data_array) else []
    return cols, rows

# 1. How many non-null values does it hold?
print("=== non-null count in unnamed_61 ===")
res = run(f"SELECT count(*) AS total, count(`unnamed_61`) AS non_null FROM {TABLE}")
if res: print(res[0], res[1])

# 2. What do the non-null values actually look like?
print("\n=== sample non-null values ===")
res = run(f"SELECT `unnamed_61` FROM {TABLE} WHERE `unnamed_61` IS NOT NULL LIMIT 10")
if res:
    for row in res[1]:
        print("  ", row)
    if not res[1]:
        print("   (no non-null values — column is entirely empty)")

# 3. What's its declared data type?
print("\n=== column data type ===")
res = run(f"DESCRIBE TABLE {TABLE}")
if res:
    for row in res[1]:
        if row and row[0] == "unnamed_61":
            print("  ", row)