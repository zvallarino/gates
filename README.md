# SRHR TikTok Classification — Inclusion Pass

Classifies TikTok posts for relevance to the vaginal-contraceptives /
vaginal-health study, using Claude Haiku 4.5 via Databricks `ai_query`.

## What this does

For each post, Haiku reads the `transcript` and decides whether it contains an
**inclusion keyword** used in its relevant SRHR sense. Output is two fields:

- `Include` — "Y" or "N"
- `Include_Reason` — which keyword(s) triggered it, or "no inclusion keyword present"

This is the **inclusion pass only**. The exclusion pass is a separate, parallel
job with the exclusion keyword list (not built yet as of this writing).

## Files

| File                    | What it is                                              |
|-------------------------|---------------------------------------------------------|
| `classify_inclusion.sql`| The `ai_query` statement. Prompt + keywords live here.  |
| `run_classify.py`       | Runs the SQL, waits for it, previews results.           |
| `test_connect.py`       | Scratch script for connection / column checks.          |

## How to run

1. Activate the virtual environment (every new PowerShell session):
   ```powershell
   .\.venv\Scripts\Activate.ps1
   ```
   First time only: `pip install databricks-sdk`

2. Run:
   ```powershell
   python run_classify.py
   ```
   It prints the Y/N split, a parse-error count, and a sample of INCLUDED rows.

3. **Dry run first.** `classify_inclusion.sql` ends with `LIMIT 50`. Run as-is,
   eyeball the sample output (especially false positives, see below). Only then
   remove the `LIMIT 50` line and rerun for the full ~7,756 rows.

## Key facts about this setup (so you don't relearn them)

- **Warehouse**: Serverless Starter Warehouse, ID `35a3497367a15e28`. It
  auto-stops when idle; the first query after a gap takes ~15-30s to cold-start.
  That's normal, not a failure.
- **Auth**: comes from the Databricks CLI's `DEFAULT` profile
  (`~/.databrickscfg`). No separate setup.
- **Source table**: `workplace.5_28_tiktok.5_28_nigeria`. Swap to `5_28_kenya`
  for the other country (change the table name in BOTH the SQL's output-table
  line and FROM clause, and `OUTPUT_TABLE` in run_classify.py).
- **Output table**: `workplace.5_28_tiktok.nigeria_inclusion`. It's narrow on
  purpose — `post_id`, `transcript`, and the result struct. Join back to the
  source on `post_id` if you need the other columns.
- **Text column** is `transcript`. Confirmed.

## GOTCHAS (the ones that already bit us)

- **NEVER use `SELECT *` on 5_28_nigeria.** It has a phantom column
  `unnamed_61` of type `void` — a junk artifact from the original scrape with no
  data. `SELECT *` tries to read it and fails with a BAD_REQUEST error. We
  decided NOT to drop it (it's a shared table with other people's prior work in
  it, and the column harms nothing as long as you select named columns). If it
  ever needs a real fix, it should be fixed at ingest, not by rewriting the table.
- **This table already has `classification`, `include_exclude`, `reason`,
  `confidence_score`, `rational` columns** from someone's earlier run, plus
  `tmp_*` summary tables in the schema. We are running a fresh inclusion pass
  with a refined prompt. Don't confuse our `nigeria_inclusion` output with those.
- **The 429 rate-limit problem is gone** by design — `ai_query` runs inside the
  warehouse and manages endpoint concurrency itself. There is nothing to throttle
  client-side. (This was the original reason for moving off per-row API calls.)
- **PowerShell quirks** that cost time earlier: paste commands WITHOUT the
  `PS C:\...>` prompt prefix; variable assignments need the `$`
  (`$x = "..."`, not `x = "..."`).

## False-positive watchlist

When eyeballing the dry run, look hardest at these terms — they're the ones most
likely to match the wrong sense:

- **protection** — should NOT match security/police/data/financial "protection"
- **Ukeni / Kusafisha / kuosha ukeni** (Swahili) — should NOT match general
  cleaning of unrelated things
- **castor oil / Neem oil / Mafuta** — should NOT match cooking/hair/skincare uses

If Haiku is over-flagging any of these, tighten that term's instruction in the
MATCHING RULES section of `classify_inclusion.sql` and rerun the dry run before
committing to the full table.

## Next steps after inclusion is done

1. Build the exclusion pass (same structure, exclusion keyword list, `Exclude` /
   `Exclude_Reason` fields).
2. Final routing combines the two: a post is kept if included; an exclusion hit
   is overridden when an inclusion keyword co-occurs. (That routing logic is a
   separate downstream step, NOT part of these per-keyword scans.)
