"""
export_data.py
Exports the source table joined with its inclusion + exclusion classification
results to an .xlsx workbook.
 
Usage:  python export_data.py [country]     e.g. python export_data.py nigeria
        (defaults to nigeria)
Output: <country>_full_export_<YYYYMMDD_HHMMSS>.xlsx  (current folder)
 
Joins:  source `s` LEFT JOIN <country>_inclusion `i` and <country>_exclusion `e`
        on post_id. The inclusion/exclusion columns are pulled from struct fields
        (i.inclusion_result.*, e.exclusion_result.*). If a classification table
        doesn't exist for this country, its join is SKIPPED and the script tells
        you — source columns still export. (As of now only Nigeria has them.)
 
        Each join side is DEDUPED to one row per post_id via QUALIFY ROW_NUMBER,
        so duplicate post_ids in the classification tables don't cause a row
        explosion (which was making the Pakistan export hang). If you later find
        a sensible ordering column on those tables (e.g. a classified_at
        timestamp), swap the ORDER BY post_id for it to keep the latest result.
 
Void/phantom columns in the SOURCE table are discovered via DESCRIBE TABLE and
dropped dynamically (information_schema lies about void types); a name-based
fallback set catches any non-void phantoms too.
"""
import csv
import io
import sys
import time
import urllib.request
from datetime import datetime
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
TIMESTAMP    = datetime.now().strftime("%Y%m%d_%H%M%S")
OUTPUT_XLSX  = f"{COUNTRY}_full_export_{TIMESTAMP}.xlsx"
 
# Name-based fallback for phantom columns (the DESCRIBE void-filter is primary).
PHANTOM_COLS = {
    "unnamed_61",            # Nigeria
    "error",                 # Kenya (void)
    "error_code",            # Kenya (void)
    "input_search_keyword",  # Kenya (void)
    "input_num_of_posts",    # Kenya (void)
    "input_country",         # Kenya (void)
}
 
MAX_CELL_CHARS = 32_767          # Excel hard limit per cell
EXCEL_MAX_ROWS = 1_048_576       # Excel hard limit per sheet (incl. header)
# -----------------------------------------------------------------------------
 
csv.field_size_limit(2**31 - 1)   # scraped transcripts blow past the default cap
 
w = WorkspaceClient(profile="DEFAULT")
 
 
def run_inline(sql, wait="50s"):
    """Small query, inline result."""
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
 
 
# ---- 1. source column list via DESCRIBE TABLE (drops void phantoms) ---------
print(f"Reading source column list for '{COUNTRY}'...")
resp = run_inline(f"DESCRIBE TABLE {CATALOG}.`{SCHEMA}`.`{SOURCE_TABLE}`")
 
raw_rows = resp.result.data_array or []
col_rows = []
for row in raw_rows:
    name = (row[0] or "").strip()
    dtype = (row[1] or "").strip() if len(row) > 1 else ""
    if not name or name.startswith("#"):
        break  # end of column section
    col_rows.append((name, dtype))
 
skipped_void  = [n for n, t in col_rows if t.lower() == "void"]
skipped_named = [n for n, t in col_rows if n in PHANTOM_COLS and t.lower() != "void"]
source_cols   = [n for n, t in col_rows if t.lower() != "void" and n not in PHANTOM_COLS]
 
print(f"  {len(source_cols)} source columns kept (of {len(col_rows)} total).")
if skipped_void:
    print(f"  skipped (void type): {', '.join(skipped_void)}")
if skipped_named:
    print(f"  skipped (named phantom): {', '.join(skipped_named)}")
if not source_cols:
    raise RuntimeError("No columns to export — DESCRIBE returned an empty/unparseable list.")
 
# ---- 1b. which classification tables actually exist for this country? -------
resp = run_inline(
    f"SELECT table_name FROM {CATALOG}.information_schema.tables "
    f"WHERE table_schema = '{SCHEMA}' "
    f"AND table_name IN ('{INCL_TABLE}', '{EXCL_TABLE}')")
existing = {r[0] for r in (resp.result.data_array or [])}
has_incl = INCL_TABLE in existing
has_excl = EXCL_TABLE in existing
print(f"  inclusion table ({INCL_TABLE}): {'found' if has_incl else 'NOT FOUND — skipping'}")
print(f"  exclusion table ({EXCL_TABLE}): {'found' if has_excl else 'NOT FOUND — skipping'}")
 
# ---- 2. build query: source + whichever classification joins exist ----------
# Join sides are deduped to 1 row per post_id so duplicate keys in the
# classification tables can't blow up the result set.
src_select    = ",\n  ".join(f"s.`{c}`" for c in source_cols)
extra_selects = []
joins         = []
 
if has_incl:
    extra_selects += [
        "i.inclusion_result.Include        AS Include",
        "i.inclusion_result.Include_Reason AS Include_Reason",
        "i.inclusion_result.Category       AS Include_Category",
    ]
    joins.append(
        f"LEFT JOIN (\n"
        f"  SELECT post_id, inclusion_result FROM {CATALOG}.`{SCHEMA}`.`{INCL_TABLE}`\n"
        f"  QUALIFY ROW_NUMBER() OVER (PARTITION BY post_id ORDER BY post_id) = 1\n"
        f") i ON s.post_id = i.post_id"
    )
 
if has_excl:
    extra_selects += [
        "e.exclusion_result.Exclude          AS Exclude",
        "e.exclusion_result.Exclude_Reason   AS Exclude_Reason",
        "e.exclusion_result.Exclude_Category AS Exclude_Category",
        "e.exclusion_result.Rescue           AS Rescue",
    ]
    joins.append(
        f"LEFT JOIN (\n"
        f"  SELECT post_id, exclusion_result FROM {CATALOG}.`{SCHEMA}`.`{EXCL_TABLE}`\n"
        f"  QUALIFY ROW_NUMBER() OVER (PARTITION BY post_id ORDER BY post_id) = 1\n"
        f") e ON s.post_id = e.post_id"
    )
 
select_clause = src_select + ((",\n  " + ",\n  ".join(extra_selects)) if extra_selects else "")
query = (f"SELECT\n  {select_clause}\n"
         f"FROM {CATALOG}.`{SCHEMA}`.`{SOURCE_TABLE}` s\n" + "\n".join(joins))
 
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
print(f"  {total_rows} rows x {len(header)} columns across {total_chunks} external chunk(s).")
 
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