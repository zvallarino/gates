# run.ps1 — runs a .sql file against a Databricks SQL warehouse, with polling
$ErrorActionPreference = "Stop"

$WarehouseId = "<YOUR_WAREHOUSE_ID>"   # SQL Warehouses UI -> your warehouse -> ID
$SqlFile     = "classify_inclusion.sql"
$PollSeconds = 10                       # how often to re-check while running
$MaxMinutes  = 30                       # safety cap; raise if full runs take longer

# --- helper: run the CLI, fail loudly on non-zero exit, return parsed JSON ----
function Invoke-DbApi {
    param([string]$Method, [string]$Path, [string]$JsonBody)

    if ($JsonBody) {
        $out = $JsonBody | databricks api $Method $Path --json '@-' 2>&1
    } else {
        $out = databricks api $Method $Path 2>&1
    }
    if ($LASTEXITCODE -ne 0) {
        throw "Databricks CLI failed (exit $LASTEXITCODE):`n$out"
    }
    return ($out | Out-String | ConvertFrom-Json)
}

# --- 1. read the SQL file as one string (preserves newlines) ------------------
$sql = Get-Content -Path $SqlFile -Raw

# --- 2. build JSON payload (ConvertTo-Json escapes the prompt for us) ---------
$payload = @{
    warehouse_id = $WarehouseId
    statement    = $sql
    wait_timeout = "50s"
} | ConvertTo-Json -Depth 5 -Compress

Write-Host "Submitting statement..." -ForegroundColor Cyan
$resp = Invoke-DbApi -Method "post" -Path "/api/2.0/sql/statements" -JsonBody $payload

$statementId = $resp.statement_id
$state       = $resp.status.state
Write-Host "Statement $statementId -> $state"

# --- 3. poll until terminal state ---------------------------------------------
$deadline = (Get-Date).AddMinutes($MaxMinutes)
while ($state -in @("PENDING", "RUNNING")) {
    if ((Get-Date) -gt $deadline) {
        throw "Timed out after $MaxMinutes min. Statement $statementId still $state. " +
              "Check the Query History UI; it may still be running server-side."
    }
    Start-Sleep -Seconds $PollSeconds
    $resp  = Invoke-DbApi -Method "get" -Path "/api/2.0/sql/statements/$statementId"
    $state = $resp.status.state
    Write-Host "  ...$state  ($(Get-Date -Format HH:mm:ss))"
}

# --- 4. report outcome --------------------------------------------------------
switch ($state) {
    "SUCCEEDED" {
        Write-Host "`nDONE. Statement $statementId succeeded." -ForegroundColor Green
        Write-Host "Table created/replaced. Run your sanity-check SELECTs next."
    }
    "FAILED" {
        throw "Statement FAILED: $($resp.status.error.message)"
    }
    default {
        throw "Statement ended in state '$state'. Full status:`n$($resp.status | ConvertTo-Json -Depth 5)"
    }
}