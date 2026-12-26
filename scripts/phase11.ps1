# Run from the repository root after building both indexes and installing local models.
param([switch]$ReuseRankings)

$ErrorActionPreference = 'Stop'
$env:PYTHONUNBUFFERED = '1'
$app = '.\.venv\Scripts\python.exe'
$metrics = '.\.local\metrics-env\Scripts\python.exe'
$work = '.local/phase-11'
if (-not $ReuseRankings) {
    & $app -m finlens.final_eval rank
    if ($LASTEXITCODE) { throw 'Ranking failed' }
}
& $app -m finlens.final_eval collect
if ($LASTEXITCODE) { throw 'Collection failed. Resume to retry missing or failed responses.' }
& $app -m finlens.final_eval export
if ($LASTEXITCODE) { throw 'Input verification failed' }
& $metrics -m finlens.phase11_score --output "$work/report.json"
if ($LASTEXITCODE) { throw 'Ragas scoring failed' }
& $metrics -m finlens.phase11_score --offline --output "$work/replay.json"
if ($LASTEXITCODE) { throw 'Offline replay failed' }
if ((Get-FileHash "$work/report.json").Hash -ne (Get-FileHash "$work/replay.json").Hash) {
    throw 'Offline replay differs from the first report'
}
& $metrics -m finlens.phase11_score --audit "$work/report.json"
if ($LASTEXITCODE) { throw 'Report audit failed' }
Write-Output "Verified $work/report.json"
