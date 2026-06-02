from databricks.sdk import WorkspaceClient

w = WorkspaceClient(profile="DEFAULT")

resp = w.statement_execution.execute_statement(
    warehouse_id="35a3497367a15e28",
    statement="SELECT post_id, transcript FROM workplace.`5_28_tiktok`.`5_28_nigeria` WHERE transcript IS NOT NULL LIMIT 5",
    wait_timeout="30s",
)

print("STATE:", resp.status.state)
if resp.status.state.value != "SUCCEEDED":
    print("ERROR:", resp.status.error)
else:
    print("COLUMNS:", [c.name for c in resp.manifest.schema.columns])
    for row in resp.result.data_array:
        print("ROW:", row)