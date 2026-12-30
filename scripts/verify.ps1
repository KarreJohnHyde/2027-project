<#
.SYNOPSIS
  Runs the MedTwin verification suite and records what actually executed.

.DESCRIPTION
  Steps: backend and script pytest (from the repository root, so backend/, ml_training/ and scripts/ all import as
  they do in CI), frontend typecheck / lint / production build, privacy scan of the working tree (and Git history
  with -History), and optionally the browser walkthrough against the isolated QA stack (-Browser; starts
  scripts/dev.ps1 -Mode qa when no stack is running).

  The repository root is resolved from this script's own location, so the result does not depend on the directory the
  script is started from. Each step's command, working directory, exit code, duration, output tail and full log are
  written to <OutDir>/<UTC stamp>.json (default artifacts/verify/); every run gets a new file, so earlier records are
  never overwritten. A step passes only if its command started and exited 0; a step that cannot start (missing
  interpreter, missing directory, exception) is recorded as failed with exit code -1. The record is written even when
  a step or the script itself fails, and the script exits 1 when any step failed.

.EXAMPLE
  powershell -ExecutionPolicy Bypass -File scripts/verify.ps1
  powershell -ExecutionPolicy Bypass -File scripts/verify.ps1 -Browser -History
  powershell -ExecutionPolicy Bypass -File scripts/verify.ps1 -Browser -BrowserSections "routes,validation"
  # Only some steps, a narrower pytest target and a separate record directory (used by scripts/tests/test_verify_harness.py):
  powershell -ExecutionPolicy Bypass -File scripts/verify.ps1 -Steps backend-pytest -PytestTargets backend/tests/test_health.py -OutDir D:\tmp\verify
  # A full browser run requires one public-research image binding for every runnable
  # image_2d registry entry; omitted/duplicate/model-mismatched bindings fail closed.
  powershell -ExecutionPolicy Bypass -File scripts/verify.ps1 -Browser -BrowserModelImages "gi_kvasir_seg_polyp_segmenter:ENDOSCOPY=D:\public-kvasir.jpg","hematology_cnmc_all_classifier:MICROSCOPY=D:\public-cnmc.bmp"
#>
param(
    [switch]$Browser,
    [switch]$History,
    [string]$BrowserSections = "",
    [string[]]$BrowserImages = @(),
    [string[]]$BrowserModelImages = @(),
    [string]$QaState = (Join-Path $env:TEMP "medtwin-qa"),
    # Comma-separated subset of: backend-pytest, frontend-typecheck, frontend-lint, frontend-build, privacy-scan-tree.
    [string]$Steps = "",
    # pytest targets relative to the repository root (default: backend and script tests).
    [string[]]$PytestTargets = @("backend/tests", "scripts/tests"),
    [string]$OutDir = ""
)

$ErrorActionPreference = "Continue"
$Root = (Resolve-Path (Join-Path $PSScriptRoot "..")).Path
$Python = Join-Path $Root ".venv\Scripts\python.exe"
$stamp = (Get-Date).ToUniversalTime().ToString("yyyyMMddTHHmmssZ")
if (-not $OutDir) { $OutDir = Join-Path $Root "artifacts\verify" }
New-Item -ItemType Directory -Force -Path $OutDir | Out-Null
$logDir = Join-Path $OutDir $stamp
New-Item -ItemType Directory -Force -Path $logDir | Out-Null
$results = New-Object System.Collections.Generic.List[object]
$known = @("backend-pytest", "frontend-typecheck", "frontend-lint", "frontend-build", "privacy-scan-tree")
$selected = if ($Steps) { @($Steps.Split(",") | ForEach-Object { $_.Trim() } | Where-Object { $_ }) } else { $known }
$unknown = @($selected | Where-Object { $known -notcontains $_ })

function Get-PytestCounts([string]$Text) {
    # The final pytest summary, e.g. "3 failed, 1171 passed, 5 skipped, 10 warnings in 296.49s".
    $line = @($Text -split "`r?`n" | Where-Object { $_ -match "\d+ (passed|failed|errors?|skipped|deselected|no tests ran)" -or $_ -match "no tests ran" }) | Select-Object -Last 1
    $counts = [ordered]@{ passed = 0; failed = 0; errors = 0; skipped = 0; deselected = 0; xfailed = 0; xpassed = 0 }
    if ($line) {
        foreach ($m in [regex]::Matches($line, "(\d+) (passed|failed|errors?|skipped|deselected|xfailed|xpassed)")) {
            $key = $m.Groups[2].Value; if ($key -eq "error") { $key = "errors" }
            $counts[$key] = [int]$m.Groups[1].Value
        }
    }
    return [ordered]@{ summary_line = $(if ($line) { $line.Trim(" =") } else { $null }); counts = $counts }
}

function Invoke-Step([string]$Name, [string]$WorkingDirectory, [string]$Command) {
    Write-Host "==> $Name"
    $watch = [Diagnostics.Stopwatch]::StartNew()
    $output = @()
    $code = $null
    $startError = $null
    $started = (Get-Date).ToUniversalTime().ToString("o")
    if (-not (Test-Path -LiteralPath $WorkingDirectory -PathType Container)) {
        $startError = "working directory not found: $WorkingDirectory"
    } else {
        Push-Location -LiteralPath $WorkingDirectory
        try {
            $global:LASTEXITCODE = $null
            $output = @(& cmd.exe /d /c "$Command 2>&1")
            $code = $LASTEXITCODE
        } catch {
            $startError = "could not run the step: $($_.Exception.Message)"
        } finally {
            Pop-Location
        }
    }
    if ($startError) { $output = @($startError); $code = -1 }
    if ($null -eq $code) { $code = -1; $output += "no exit code was reported; recorded as failed" }
    $log = Join-Path $logDir "$Name.log"
    ($output | ForEach-Object { "$_" }) | Set-Content -Encoding utf8 -LiteralPath $log
    $text = ($output | ForEach-Object { "$_" }) -join "`n"
    $entry = [ordered]@{ name = $Name; command = $Command; cwd = $WorkingDirectory; started_at = $started; exit_code = $code; passed = ($code -eq 0)
                         seconds = [math]::Round($watch.Elapsed.TotalSeconds, 1); log = $log; output_tail = (@($output | Select-Object -Last 25) -join "`n") }
    if ($Name -like "*pytest*") {
        $parsed = Get-PytestCounts $text
        $entry.pytest_summary = $parsed.summary_line
        $entry.pytest_counts = $parsed.counts
        # Collection errors or failures are failures even if a wrapper were to report exit 0.
        if ($parsed.counts.failed -gt 0 -or $parsed.counts.errors -gt 0 -or -not $parsed.summary_line) { $entry.passed = $false }
    }
    if ($startError) { $entry.start_error = $startError }
    $results.Add($entry)
    Write-Host ("    {0} (exit {1}, {2:N1}s)" -f $(if ($entry.passed) { "PASS" } else { "FAIL" }), $code, $watch.Elapsed.TotalSeconds)
}

$fatal = $null
try {
    if ($unknown.Count) { throw "unknown step name(s): $($unknown -join ', '); known: $($known -join ', ')" }
    if (-not (Test-Path -LiteralPath $Python)) { throw "project virtual environment not found: $Python" }
    $targets = ($PytestTargets | ForEach-Object { "`"$_`"" }) -join " "
    if ($selected -contains "backend-pytest") {
        # The regression suite is CPU-only, as in CI and portable_postgres_run.py: serving picks CUDA whenever it is
        # visible, and a test run must not compete with a GPU trainer. The caller's value is restored afterwards.
        $callerCuda = $env:CUDA_VISIBLE_DEVICES
        $env:CUDA_VISIBLE_DEVICES = "-1"
        try { Invoke-Step "backend-pytest" $Root "`"$Python`" -m pytest $targets -q -p no:cacheprovider" }
        finally { $env:CUDA_VISIBLE_DEVICES = $callerCuda }
    }
    if ($selected -contains "frontend-typecheck") { Invoke-Step "frontend-typecheck" $Root "npm run -s typecheck" }
    if ($selected -contains "frontend-lint") { Invoke-Step "frontend-lint" $Root "npm run -s lint" }
    if ($selected -contains "frontend-build") { Invoke-Step "frontend-build" $Root "npm run -s build" }
    if ($selected -contains "privacy-scan-tree") { Invoke-Step "privacy-scan-tree" $Root "`"$Python`" -I scripts\privacy_scan.py --tree" }
    if ($History) { Invoke-Step "privacy-scan-history" $Root "`"$Python`" -I scripts\privacy_scan.py --history" }

    if ($Browser) {
        $startedStack = $false
        if (-not (Test-Path (Join-Path $QaState "stack.json"))) {
            & powershell -NoProfile -ExecutionPolicy Bypass -File (Join-Path $PSScriptRoot "dev.ps1") -Mode qa -StateDir $QaState -Fresh
            $startedStack = $LASTEXITCODE -eq 0
        }
        $imageArgs = ($BrowserImages | ForEach-Object { "--image `"$_`"" }) -join " "
        $modelImageArgs = ($BrowserModelImages | ForEach-Object { "--model-image `"$_`"" }) -join " "
        $sectionArgs = if ($BrowserSections) { "--sections `"$BrowserSections`"" } else { "" }
        $walkOut = Join-Path $QaState "walkthrough-$stamp"
        Invoke-Step "browser-walkthrough" (Join-Path $Root "tools\browser-qa") "node walkthrough.mjs --state `"$QaState`" --out `"$walkOut`" $sectionArgs $imageArgs $modelImageArgs"
        if ($startedStack) { & powershell -NoProfile -ExecutionPolicy Bypass -File (Join-Path $PSScriptRoot "dev.ps1") -Stop -StateDir $QaState | Out-Null }
    }
} catch {
    $fatal = $_.Exception.Message
    Write-Host "FATAL: $fatal"
} finally {
    $commit = (& git -C $Root rev-parse HEAD 2>$null)
    $dirty = [bool](& git -C $Root status --porcelain 2>$null)
    $failed = @($results | Where-Object { -not $_.passed })
    $summary = [ordered]@{ run_at = (Get-Date).ToUniversalTime().ToString("o"); repository_root = $Root; invoked_from = (Get-Location).Path
                           git_commit = $commit; working_tree_dirty = $dirty; python = $Python; selected_steps = $selected; fatal_error = $fatal
                           steps = $results; all_passed = ($results.Count -gt 0 -and $failed.Count -eq 0 -and -not $fatal) }
    $report = Join-Path $OutDir "$stamp.json"
    $summary | ConvertTo-Json -Depth 6 | Set-Content -Encoding utf8 -LiteralPath $report
    Write-Host "Report: $report"
}
if (-not $summary.all_passed) { exit 1 }
exit 0
