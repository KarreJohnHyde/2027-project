<#
Runs the GPU training queue strictly one launcher at a time (11 December 2026).

The queue file lists one launcher per line, in order: "<launcher.cmd> [arguments]"; blank lines and lines starting with
# are ignored. The argument "resume-if-exists:<folder>" becomes "resume" only when that folder exists. Each launcher is an existing resumable artifacts\training\resumable\*.cmd that runs one job under
ml_training/gpu_guard.py and resumes from its own state when rerun.

- One runner at a time, machine-wide: an exclusive lock on <queue>.lock is held for the whole run; a second copy, from
  any session, exits at once. Windows releases the lock when the process dies, so a crash never leaves a stale lock.
- No overlap with an orphan: before each launcher the runner waits while any ml_training.gpu_guard or trainer process is
  alive (for example a job whose runner was killed), so a new job never starts beside a surviving one.
- Exit status: 0 only if every listed launcher is finished; 1 if any failed, was skipped or is missing.
- The queue file is read again after each pass, so a launcher appended while the runner works is run in the same session;
  the runner ends after a pass that launches nothing.
- It also exits if the earlier runner version (session mutex Local\MedTwinGpuQueue) is still running.
- A launcher that exits 0 is recorded in <queue>.done and skipped from then on.
- A launcher that exits non-zero is recorded in <queue>.attempts and retried on the next run (it resumes); after
  -MaxAttempts failures it is skipped and reported, so a deterministic failure cannot loop forever.
- A file named <queue>.stop makes the runner stop before the next launcher.
- Launchers run sequentially, so their own "wait for the previous log" checks are always already satisfied; the runner,
  not those checks, is what keeps two trainers off the GPU.

Usage: powershell -NoProfile -ExecutionPolicy Bypass -File scripts\ops\run_gpu_queue.ps1 -Queue <queue file>
#>
param(
    [Parameter(Mandatory = $true)][string]$Queue,
    [int]$MaxAttempts = 3,
    # Python command lines that count as a running GPU job; tests pass a pattern that matches nothing.
    [string]$JobPattern = 'ml_training\.(gpu_guard|segment|volumetric|volumetric_multichannel|classification_development|detector_development|echo_development)\b',
    # Session mutex of the earlier runner version; tests pass another name.
    [string]$LegacyMutex = 'Local\MedTwinGpuQueue'
)
$ErrorActionPreference = 'Stop'
$queuePath = (Resolve-Path $Queue).Path
$dir = Split-Path $queuePath
$doneFile = "$queuePath.done"; $attemptsFile = "$queuePath.attempts"; $stopFile = "$queuePath.stop"; $log = "$queuePath.log"
function Write-QueueLog([string]$message) {
    $line = "[{0}] {1}" -f (Get-Date -Format 'yyyy-MM-dd HH:mm:ss'), $message
    [IO.File]::AppendAllText($log, $line + "`r`n")
}
try { $lock = [IO.File]::Open("$queuePath.lock", 'OpenOrCreate', 'ReadWrite', 'None') }
catch { Write-QueueLog 'another queue runner holds the lock; exiting'; exit 0 }
$legacy = New-Object Threading.Mutex($false, $LegacyMutex)
if (-not $legacy.WaitOne(0)) { Write-QueueLog 'an earlier-version queue runner is still running; exiting'; $lock.Dispose(); exit 0 }
function Get-QueueEntries {
    Get-Content -LiteralPath $queuePath | ForEach-Object { $_.Trim() } | Where-Object { $_ -and -not $_.StartsWith('#') }
}
function Get-GpuJob {
    Get-CimInstance Win32_Process -Filter "Name='python.exe'" | Where-Object {
        $_.CommandLine -match $JobPattern }
}
$problems = 0
try {
    Write-QueueLog "runner start pid $PID"
    do {
    $launched = 0; $problems = 0; $stopped = $false; $queueChanged = $false
    $entries = @(Get-QueueEntries)
    foreach ($entry in $entries) {
        if (Test-Path $stopFile) { Write-QueueLog 'stop file present; stopping before the next launcher'; $stopped = $true; break }
        $name = ($entry -split '\s+', 2)[0]
        $arguments = if ($entry -match '\s') { ($entry -split '\s+', 2)[1] } else { '' }
        $done = if (Test-Path $doneFile) { Get-Content $doneFile } else { @() }
        if ($done -contains $name) { continue }
        $attempts = @(if (Test-Path $attemptsFile) { Get-Content $attemptsFile | Where-Object { $_ -eq $name } }).Count
        if ($attempts -ge $MaxAttempts) { Write-QueueLog "$name skipped after $attempts failed attempts; needs a look"; $problems++; continue }
        # "resume-if-exists:<folder>" passes "resume" only when that folder (relative to D:\project) already exists.
        if ($arguments -match '^resume-if-exists:(.+)$') {
            $arguments = if (Test-Path (Join-Path 'D:\project' $Matches[1])) { 'resume' } else { '' }
        }
        $launcher = Join-Path $dir $name
        if (-not (Test-Path $launcher)) { Write-QueueLog "$name missing; skipped"; $problems++; continue }
        $waited = $false
        while ($running = @(Get-GpuJob)) {
            if (-not $waited) { Write-QueueLog ("waiting: GPU job already running (pid " + (($running | ForEach-Object ProcessId) -join ',') + ")") }
            if ((Test-Path -LiteralPath $stopFile) -or @(Get-QueueEntries) -cnotcontains $entry) { break }
            $waited = $true; Start-Sleep -Seconds 60
        }
        # A stop request or removal may have arrived during the orphan wait or a previous launcher.
        if (Test-Path -LiteralPath $stopFile) {
            Write-QueueLog 'stop file present; stopping before the next launcher'
            $stopped = $true; break
        }
        if (@(Get-QueueEntries) -cnotcontains $entry) {
            Write-QueueLog "$name queue entry changed; reloading before launch"
            $queueChanged = $true; break
        }
        $launched++
        Write-QueueLog "$name start $arguments"
        $process = Start-Process -FilePath 'cmd.exe' -ArgumentList '/c', "`"$launcher`" $arguments" -WorkingDirectory 'D:\project' -NoNewWindow -PassThru -Wait
        $code = $process.ExitCode
        if ($code -eq 0) { Add-Content -Path $doneFile -Value $name; Write-QueueLog "$name finished (exit 0)" }
        else { Add-Content -Path $attemptsFile -Value $name; Write-QueueLog "$name exit $code (attempt $($attempts + 1) of $MaxAttempts)"; $problems++ }
    }
    } while (($launched -gt 0 -or $queueChanged) -and -not $stopped)
    Write-QueueLog "runner end ($problems problem(s))"
}
finally { $legacy.ReleaseMutex(); $legacy.Dispose(); $lock.Dispose() }
if ($problems -gt 0) { exit 1 }
exit 0
