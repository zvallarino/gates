"""
export_data.py
Exports the FULL dataset to an .xlsx workbook: every real source column joined
with the inclusion + exclusion classification results.

Usage:  python export_data.py [country]     e.g. python export_data.py kenya
        (defaults to nigeria)
Output: <country>_full_export.xlsx  (current folder)

Why xlsx instead of CSV: the transcripts mix Nigerian English, Pidgin, Swahili,
French and other scripts, plus embedded commas/newlines. CSV + Excel garbles the
encoding and field boundaries; .xlsx stores text as UTF-8 inside the file, so
Excel renders every language correctly with no BOM/delimiter games.

Still uses EXTERNAL_LINKS because the result exceeds the 25 MB inline limit --
the warehouse stages CSV chunks, we download + parse them properly (Python csv
module, not byte concat), then write one workbook. Skips phantom `unnamed_61`.
"""
import csv
import io
import sys
import time
import urllib.request
from openpyxl import Workbook
from openpyxl.cell.cell import ILLEGAL_CHARACTERS_RE
from databricks.sdk import WorkspaceClient
from databricks.sdk.service.sql import Disposition, Format

# ---- config -----------------------------------------------------------------
WAREHOUSE_ID = "35a3497367a15e28"
CATALOG      = "workplace"
SCHEMA       = "5_28_tiktok"
COUNTRY      = sys.argv[1] if len(sys.argv) > 1 else "nigeria"
SOURCE_TABLE = f"5_28_{COUNTRY}"
INCL_TABLE   = f"{COUNTRY}_inclusion"
EXCL_TABLE   = f"{COUNTRY}_exclusion"
OUTPUT_XLSX  = f"{COUNTRY}_full_export.xlsx"
PHANTOM_COLS = {"unnamed_61", "error"}

MAX_CELL_CHARS = 32_767          # Excel hard limit per cell
EXCEL_MAX_ROWS = 1_048_576       # Excel hard limit per sheet (incl. header)
# -----------------------------------------------------------------------------

# scraped transcripts can blow past the default csv field-size cap
csv.field_size_limit(2**31 - 1)

w = WorkspaceClient(profile="DEFAULT")


def run_inline(sql, wait="50s"):
    """Small query, inline result (used only for the column list)."""
    resp = w.statement_execution.execute_statement(
        warehouse_id=WAREHOUSE_ID, statement=sql, wait_timeout=wait)
    while resp.status.state.value in ("PENDING", "RUNNING"):
        time.sleep(2)
        resp = w.statement_execution.get_statement(resp.statement_id)
    if resp.status.state.value != "SUCCEEDED":
        raise RuntimeError(f"Query failed: {resp.status.error}")
    return resp


def clean(value):
    """Make a value safe for an xlsx cell: strip illegal control chars, cap length."""
    if value is None:
        return None
    s = ILLEGAL_CHARACTERS_RE.sub("", str(value))
    if len(s) > MAX_CELL_CHARS:
        s = s[:MAX_CELL_CHARS - 1] + "…"
    return s


# ---- 1. column list ---------------------------------------------------------
print(f"Reading source column list for '{COUNTRY}'...")
resp = run_inline(
    f"SELECT column_name FROM {CATALOG}.information_schema.columns "
    f"WHERE table_schema = '{SCHEMA}' AND table_name = '{SOURCE_TABLE}' "
    f"ORDER BY ordinal_position")
source_cols = [r[0] for r in (resp.result.data_array or []) if r[0] not in PHANTOM_COLS]
print(f"  {len(source_cols)} source columns (phantom skipped).")

# ---- 2. build join query ----------------------------------------------------
src_select = ",\n  ".join(f"s.`{c}`" for c in source_cols)
query = f"""
SELECT
  {src_select},
  i.inclusion_result.Include          AS Include,
  i.inclusion_result.Include_Reason   AS Include_Reason,
  i.inclusion_result.Category         AS Include_Category,
  e.exclusion_result.Exclude          AS Exclude,
  e.exclusion_result.Exclude_Reason   AS Exclude_Reason,
  e.exclusion_result.Exclude_Category AS Exclude_Category,
  e.exclusion_result.Rescue           AS Rescue
FROM {CATALOG}.`{SCHEMA}`.`{SOURCE_TABLE}` s
LEFT JOIN {CATALOG}.`{SCHEMA}`.`{INCL_TABLE}` i ON s.post_id = i.post_id
LEFT JOIN {CATALOG}.`{SCHEMA}`.`{EXCL_TABLE}` e ON s.post_id = e.post_id
"""

# ---- 3. run with EXTERNAL_LINKS (CSV chunks) --------------------------------
print("Running export (EXTERNAL_LINKS disposition)...")
resp = w.statement_execution.execute_statement(
    warehouse_id=WAREHOUSE_ID,
    statement=query,
    disposition=Disposition.EXTERNAL_LINKS,
    format=Format.CSV,
    wait_timeout="50s",
)
sid = resp.statement_id
while resp.status.state.value in ("PENDING", "RUNNING"):
    print(f"  ...{resp.status.state.value}")
    time.sleep(5)
    resp = w.statement_execution.get_statement(sid)
if resp.status.state.value != "SUCCEEDED":
    raise RuntimeError(f"Query failed: {resp.status.error}")

total_chunks = resp.manifest.total_chunk_count
total_rows   = resp.manifest.total_row_count
# CSV chunks have NO header row -> build it from the manifest schema.
header = [c.name for c in resp.manifest.schema.columns]
print(f"  {total_rows} rows across {total_chunks} external chunk(s).")

# ---- 4. write one xlsx workbook (write-only = low memory) -------------------
wb = Workbook(write_only=True)

def new_sheet(index):
    ws = wb.create_sheet(title=COUNTRY if index == 0 else f"{COUNTRY}_{index + 1}")
    ws.append(header)
    return ws

sheet_idx = 0
ws = new_sheet(sheet_idx)
rows_on_sheet = 1            # header counts as a row
written = 0

for idx in range(total_chunks):
    chunk = w.statement_execution.get_statement_result_chunk_n(sid, idx)
    for link in (chunk.external_links or []):
        with urllib.request.urlopen(link.external_link) as r:
            text = r.read().decode("utf-8")
        # csv.reader handles quoted fields with embedded commas/newlines correctly
        for row in csv.reader(io.StringIO(text)):
            if rows_on_sheet >= EXCEL_MAX_ROWS:
                sheet_idx += 1
                ws = new_sheet(sheet_idx)
                rows_on_sheet = 1
            ws.append([clean(c) for c in row])
            rows_on_sheet += 1
            written += 1
    print(f"  parsed chunk {idx + 1}/{total_chunks}  (rows so far: {written})")

wb.save(OUTPUT_XLSX)
sheets = sheet_idx + 1
print(f"\nDONE. Wrote {written} rows x {len(header)} columns -> {OUTPUT_XLSX}"
      + (f"  (split across {sheets} sheets — Excel's 1,048,576-row cap)" if sheets > 1 else ""))