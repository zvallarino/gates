from databricks.sdk import WorkspaceClient
w = WorkspaceClient(profile="DEFAULT")

def run(sql):
    r = w.statement_execution.execute_statement(
        warehouse_id="35a3497367a15e28", statement=sql, wait_timeout="30s")
    print("STATE:", r.status.state.value)
    if r.status.state.value != "SUCCEEDED":
        print("ERROR:", r.status.error); return
    for row in (r.result.data_array or []):
        print("  ", row)

T = "workplace.`5_28_tiktok`.`nigeria_inclusion`"

# Y/N split, parsing the JSON string
print("=== Y/N split ===")
run(f"""SELECT from_json(inclusion_result, 'STRUCT<Include:STRING, Include_Reason:STRING>').Include AS inc,
        count(*) AS n FROM {T} GROUP BY 1 ORDER BY 1""")

print("=== sample Y rows ===")
run(f"""SELECT transcript,
        from_json(inclusion_result, 'STRUCT<Include:STRING, Include_Reason:STRING>').Include_Reason AS reason
        FROM {T}
        WHERE from_json(inclusion_result, 'STRUCT<Include:STRING, Include_Reason:STRING>').Include = 'Y'
        LIMIT 15""")