from databricks.sdk import WorkspaceClient
w = WorkspaceClient(profile="DEFAULT")
# list recent statements, newest first
for s in w.statement_execution.list_statements(page_size=10):
    print(s.statement_id, "|", s.status.state.value, "|", str(s.statement_text)[:50])