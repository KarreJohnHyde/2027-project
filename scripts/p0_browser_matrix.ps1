# P0 acceptance matrix (owner criteria of 2026-11-15): the full browser suite in four configurations -
# anatomy models published or withheld, x no extra load or N busy CPU processes - keeping the Playwright JSON
# results, the run log with the API access log, and CPU/memory samples. The first run (before the asynchronous
# head-CT path) is in artifacts/report-runs/2026-11-15/remediation/p0-browser-matrix and is never overwritten.
#
#   powershell -NoProfile -File scripts/p0_browser_matrix.ps1            # needs `npm run build:check` first
#
# Acceptance is judged afterwards from summary.json: no unexpected test result, no uncaught page exception (the
# specs assert this), no authentication failure, no database-pool timeout and no unexpected HTTP 500.
param(
    [string]$OutDir = "",
    [ValidateRange(1, 64)][int]$LoadProcesses = 12,
    [string]$Python = "D:\project\.venv\Scripts\python.exe",
    # Busy-loop processes use the base interpreter, which starts no child process, so stopping one stops it all.
    [string]$LoadPython = "C:\Users\johnn\AppData\Local\Programs\Python\Python312\python.exe",
    [string]$Channel = "msedge",
    [string]$Configurations = "models-normal,nomodels-normal,nomodels-cpuload,models-cpuload"
)
$ErrorActionPreference = "Stop"
$root = Split-Path -Parent $PSScriptRoot
if (-not $OutDir) { $OutDir = "artifacts/report-runs/$(Get-Date -Format yyyy-MM-dd)/p0-browser-matrix" }
$out = Join-Path $root $OutDir
if (Test-Path $out) { throw "Output folder exists; earlier evidence is never overwritten: $out" }
New-Item -ItemType Directory -Force $out | Out-Null

$env:MEDTWIN_E2E_PYTHON = $Python
$env:MEDTWIN_E2E_CHANNEL = $Channel
$env:MEDTWIN_E2E_SERVER_STDOUT = "1"
$env:CUDA_VISIBLE_DEVICES = "-1"

$configs = @(
    @{ name = "models-normal"; noModels = "0"; load = $false },
    @{ name = "nomodels-normal"; noModels = "1"; load = $false },
    @{ name = "nomodels-cpuload"; noModels = "1"; load = $true },
    @{ name = "models-cpuload"; noModels = "0"; load = $true }
)
$requested = @($Configurations.Split(","))
if (-not $requested.Count -or @($requested | Select-Object -Unique).Count -ne $requested.Count -or
    @($requested | Where-Object { $_ -notin $configs.name }).Count) { throw "Select distinct named matrix configurations." }
$configs = @($configs | Where-Object { $_.name -in $requested })
$summary = @()
foreach ($c in $configs) {
    $env:MEDTWIN_E2E_NO_ANATOMY_ASSETS = $c.noModels
    $json = Join-Path $out "$($c.name).json"
    $log = Join-Path $out "$($c.name).log"
    $resources = Join-Path $out "$($c.name).resources.csv"
    $env:PLAYWRIGHT_JSON_OUTPUT_NAME = $json
    $env:PLAYWRIGHT_JSON_OUTPUT_FILE = $json
    "time,cpu_load_percent,free_memory_mb,expected_load_processes,live_load_processes,min_cumulative_load_cpu_ms" | Set-Content $resources -Encoding utf8
    $sampler = $null
    $samplerHealthy = $false
    $code = -1
    $burners = @()
    $loadSeeds = @()
    $loadVerified = $true
    $started = Get-Date
    try {
        if ($c.load) {
            foreach ($i in 1..$LoadProcesses) {
                # Start-Process joins ArgumentList on Windows. Keep quotes in
                # the command line so Python receives one complete -c value.
                $burner = Start-Process -FilePath $LoadPython -ArgumentList "-c", '"while True: pass"' -WindowStyle Hidden -PassThru
                $burners += $burner
                $null = $burner.Handle  # retain the exact owned process handle
            }
            Start-Sleep -Milliseconds 500
            foreach ($burner in $burners) {
                $burner.Refresh()
                if ($burner.HasExited) { throw "CPU load process exited before the browser run." }
                $loadSeeds += @{ id = $burner.Id; birth = $burner.StartTime.ToUniversalTime().Ticks; cpu = $burner.TotalProcessorTime.TotalMilliseconds }
            }
        }
        $sampleConfig = @{ file = $resources; loads = $loadSeeds }
        $sampler = Start-Job -ArgumentList $sampleConfig -ScriptBlock {
            param($config)
            while ($true) {
                $cpu = (Get-CimInstance Win32_Processor | Measure-Object LoadPercentage -Average).Average
                $free = [math]::Round((Get-CimInstance Win32_OperatingSystem).FreePhysicalMemory / 1024)
                $live = 0; $deltas = @()
                foreach ($expected in $config.loads) {
                    try {
                        $process = Get-Process -Id $expected.id -ErrorAction Stop
                        if ($process.StartTime.ToUniversalTime().Ticks -eq $expected.birth) {
                            $live++; $deltas += $process.TotalProcessorTime.TotalMilliseconds - $expected.cpu
                        }
                    } catch { }
                }
                $minimum = if ($deltas.Count) { [math]::Round(($deltas | Measure-Object -Minimum).Minimum, 2) } else { 0 }
                "$(Get-Date -Format o),$cpu,$free,$(@($config.loads).Count),$live,$minimum" | Add-Content $config.file -Encoding utf8
                Start-Sleep -Seconds 10
            }
        }
        Push-Location (Join-Path $root "tools/browser-qa")
        try {
            cmd /c "npx playwright test --reporter=list,json > `"$log`" 2>&1"
            $code = $LASTEXITCODE
        } finally { Pop-Location }
        $loadEnd = @()
        foreach ($burner in $burners) {
            $burner.Refresh()
            $seed = $loadSeeds | Where-Object { $_.id -eq $burner.Id }
            $alive = -not $burner.HasExited
            $delta = if ($alive) { $burner.TotalProcessorTime.TotalMilliseconds - $seed.cpu } else { 0 }
            if (-not $alive -or $delta -le 0) { $loadVerified = $false }
            $loadEnd += @{ id = $burner.Id; birth = $seed.birth; alive_before_cleanup = $alive; cpu_delta_ms = $delta }
        }
        ConvertTo-Json -InputObject @($loadEnd) -Depth 4 | Set-Content (Join-Path $out "$($c.name).load-processes.json") -Encoding utf8
    } finally {
        $samplerHealthy = $null -ne $sampler -and $sampler.State -eq "Running"
        # End observation before deliberate load shutdown, so cleanup cannot
        # become a false missing-load sample in otherwise valid evidence.
        if ($sampler) { Stop-Job $sampler -ErrorAction SilentlyContinue; Remove-Job $sampler -Force -ErrorAction SilentlyContinue }
        $cleanupFailed = $false
        foreach ($b in $burners) {
            try {
                # The base interpreter has no descendants. Use its retained
                # handle; an exited/reused PID must never target another job.
                if (-not $b.HasExited) { $b.Kill(); if (-not $b.WaitForExit(5000)) { $cleanupFailed = $true } }
            } catch { $cleanupFailed = $true } finally { $b.Dispose() }
        }
        if ($cleanupFailed) { throw "Owned CPU load shutdown was not verified." }
    }
    $minutes = [math]::Round(((Get-Date) - $started).TotalMinutes, 1)
    $stats = if (Test-Path $json) { (Get-Content $json -Raw -Encoding utf8 | ConvertFrom-Json).stats } else { $null }
    $text = Get-Content $log -Raw -Encoding utf8
    $samples = @(Import-Csv $resources)
    $cpu = $samples | ForEach-Object { [double]$_.cpu_load_percent }
    $configuredLoad = if ($c.load) { $LoadProcesses } else { 0 }
    $loadMismatches = @($samples | Where-Object { [int]$_.expected_load_processes -ne $configuredLoad -or [int]$_.live_load_processes -ne $configuredLoad }).Count
    $lastSampleAge = if ($samples.Count) { ([DateTimeOffset]::UtcNow - [DateTimeOffset]::Parse($samples[-1].time)).TotalSeconds } else { -1 }
    $loadVerified = $loadVerified -and $samples.Count -gt 0 -and $loadMismatches -eq 0 -and $samplerHealthy -and $lastSampleAge -ge 0 -and $lastSampleAge -le 45
    $statsVerified = $null -ne $stats -and $stats.expected -gt 0 -and $stats.unexpected -eq 0 -and $stats.flaky -eq 0 -and $stats.skipped -eq 0
    if (-not $statsVerified -and $code -eq 0) { $code = 1 }
    if (-not $loadVerified -and $code -eq 0) { $code = 1 }
    $summary += [ordered]@{
        run = $c.name; anatomy_models_absent = $c.noModels; extra_cpu_load = $c.load; load_processes = $(if ($c.load) { $LoadProcesses } else { 0 })
        exit_code = $code; minutes = $minutes
        load_processes_verified = $loadVerified; load_sample_mismatches = $loadMismatches; resource_samples = $samples.Count
        sampler_running_before_cleanup = $samplerHealthy; final_sample_age_seconds = [math]::Round($lastSampleAge, 2)
        load_cpu_delta_scope = "CUMULATIVE_SINCE_STARTUP"; playwright_stats_verified = $statsVerified
        expected = $stats.expected; unexpected = $stats.unexpected; flaky = $stats.flaky; skipped = $stats.skipped
        http_500 = ([regex]::Matches($text, '" 500\b')).Count
        http_401 = ([regex]::Matches($text, '" 401\b')).Count
        pool_timeouts = ([regex]::Matches($text, 'QueuePool limit|PoolTimeout|pool timeout')).Count
        tracebacks = ([regex]::Matches($text, 'Traceback \(most recent call last\)')).Count
        cpu_load_mean = $(if ($cpu) { [math]::Round(($cpu | Measure-Object -Average).Average, 1) } else { $null })
        cpu_load_max = $(if ($cpu) { ($cpu | Measure-Object -Maximum).Maximum } else { $null })
    }
    $summary | ConvertTo-Json | Set-Content (Join-Path $out "summary.json") -Encoding utf8
}
"done: $out"
if (@($summary | Where-Object { $_.exit_code -ne 0 -or $_.unexpected -or $_.flaky -or $_.skipped -or $_.http_500 -or $_.pool_timeouts -or $_.tracebacks }).Count) { exit 1 }
