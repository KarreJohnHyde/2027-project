# Isolated PostgreSQL acceptance on the verified portable PostgreSQL 16.16 (EDB zip, signature-checked binaries).
# Loopback only, dedicated port and test role, synthetic data only. Never a service; always stopped in finally.
param([int]$Port = 55432, [string]$Tests = "", [string]$CandidateCommit = "", [string]$EvidenceDirectory = "")
$ErrorActionPreference = "Stop"
if ($CandidateCommit -and ($CandidateCommit -cnotmatch '^[0-9a-f]{40}$' -or $Tests -or -not $EvidenceDirectory)) {
    throw "CANDIDATE_REQUIRES_FULL_SHA_FULL_SUITE_AND_FRESH_EVIDENCE_DIRECTORY"
}
$base = "D:\project\.cache\portable-pg16"
$bin = "$base\dist\pgsql\bin"
$data = "$base\data"
$verify = if ($EvidenceDirectory) { [IO.Path]::GetFullPath($EvidenceDirectory) } else { "D:\project\.cache\verify" }
$runId = [guid]::NewGuid().ToString()
$receipt = [ordered]@{ run_id = $runId; started = (Get-Date).ToString("o"); version = $null; port = $Port; data_directory = $data }

function Invoke-PgCtl([string[]]$PgArgs, [string]$Name) {
    $p = Start-Process -FilePath "$bin\pg_ctl.exe" -ArgumentList $PgArgs -RedirectStandardOutput "$base\pg_ctl_$Name.log" `
         -RedirectStandardError "$base\pg_ctl_$Name.err" -NoNewWindow -PassThru
    $null = $p.Handle  # keeps the exit code readable after exit (Windows PowerShell 5.1)
    if (-not $p.WaitForExit(120000)) { throw "PG_CTL_$($Name.ToUpper())_TIMEOUT" }
    return $p.ExitCode
}
function Get-AvailableGiB { [math]::Round((Get-CimInstance Win32_OperatingSystem).FreePhysicalMemory / 1MB, 2) }
function Get-OurPostgres { Get-CimInstance Win32_Process -Filter "Name='postgres.exe'" | Where-Object { $_.CommandLine -and $_.CommandLine.Contains($data) -or $_.ExecutablePath -like "$bin*" } }

if ((Get-CimInstance Win32_Battery).BatteryStatus -ne 2) { throw "NOT_ON_MAINS" }
if (Get-NetTCPConnection -State Listen -LocalPort $Port -ErrorAction SilentlyContinue) { throw "PORT_IN_USE $Port" }
if (Get-OurPostgres) { throw "A PORTABLE POSTGRES IS ALREADY RUNNING" }
$receipt.available_gib_before_start = Get-AvailableGiB

if (-not (Test-Path "$data\PG_VERSION")) {
    New-Item -ItemType Directory -Force "$base\secret" | Out-Null
    $password = -join ((1..32) | ForEach-Object { '{0:x}' -f (Get-Random -Maximum 16) })
    [IO.File]::WriteAllText("$base\secret\pwfile", $password)
    & "$bin\initdb.exe" -D $data -U medtwin_test --pwfile="$base\secret\pwfile" --auth=scram-sha-256 --encoding=UTF8 --no-locale | Out-File "$base\initdb.log" -Encoding utf8
    if ($LASTEXITCODE -ne 0) { throw "INITDB_FAILED" }
    Add-Content "$data\postgresql.conf" "`n# MedTwin isolated acceptance: loopback only`nlisten_addresses = '127.0.0.1'`nport = $Port`n"
}
$password = [IO.File]::ReadAllText("$base\secret\pwfile").Trim()
$env:PGPASSWORD = $password
$sampler = $null
try {
    # Not a pipe and not "& pg_ctl": the server pg_ctl starts inherits the caller's handles, and PowerShell would wait for
    # its output pipe to close, i.e. until the server stops. Output to files; wait for pg_ctl itself only.
    if ((Invoke-PgCtl @("start", "-D", "`"$data`"", "-l", "`"$base\server.log`"", "-w", "-t", "60", "-o", "`"-p $Port`"") "start") -ne 0) { throw "PG_START_FAILED" }
    $q = { param($sql, $db = "postgres") & "$bin\psql.exe" -h 127.0.0.1 -p $Port -U medtwin_test -d $db -tAX -v ON_ERROR_STOP=1 -c $sql }
    $identity = (& $q "SELECT version() || '|' || current_setting('data_directory') || '|' || current_setting('port') || '|' || current_setting('listen_addresses') || '|' || inet_server_addr()").Trim()
    $v, $dir, $p, $listen, $addr = $identity -split '\|'
    $receipt.version = $v; $receipt.listen_addresses = $listen; $receipt.server_addr = $addr
    if ($v -notlike "PostgreSQL 16.16*" -or (Resolve-Path $dir).Path -ne (Resolve-Path $data).Path -or $p -ne "$Port" -or $listen -ne "127.0.0.1") { throw "IDENTITY_MISMATCH" }
    if (-not (& $q "SELECT 1 FROM pg_database WHERE datname = 'medtwin_acceptance'")) { & $q "CREATE DATABASE medtwin_acceptance" | Out-Null }
    & $q "COMMENT ON DATABASE medtwin_acceptance IS 'medtwin-synthetic-acceptance $runId'" | Out-Null
    Start-Sleep -Seconds 5
    $receipt.available_gib_after_start = Get-AvailableGiB
    $receipt.postgres_working_set_mb_after_start = [math]::Round(((Get-OurPostgres | ForEach-Object { (Get-Process -Id $_.ProcessId).WorkingSet64 }) | Measure-Object -Sum).Sum / 1MB)
    if ($receipt.available_gib_after_start -lt 6) { throw "ADMISSION_REFUSED available $($receipt.available_gib_after_start) GiB < 6" }

    $url = "postgresql+psycopg://medtwin_test:$password@127.0.0.1:$Port/medtwin_acceptance"
    # The test URL must reach this run's server and database, identified by the marker, before any test runs.
    $env:MEDTWIN_CHECK_URL = $url
    $check = & D:\project\.venv\Scripts\python.exe -I "$PSScriptRoot\pg_identity_check.py" $runId $data
    Remove-Item Env:MEDTWIN_CHECK_URL
    if ($LASTEXITCODE -ne 0 -or $check -ne "OK") { throw "TEST_URL_DOES_NOT_REACH_THIS_RUN" }
    $receipt.url_identity_verified = $true

    New-Item -ItemType Directory -Force $verify | Out-Null
    $flag = "$base\sampling.flag"; Set-Content $flag "1"
    $sampler = Start-Job -ArgumentList $flag, "$verify\pg-portable-memory.csv", $data -ScriptBlock { param($flag, $out, $data)
        "time,available_gib,postgres_mb" | Out-File $out -Encoding utf8
        while (Test-Path $flag) { $a = [math]::Round((Get-CimInstance Win32_OperatingSystem).FreePhysicalMemory / 1MB, 2)
            $pg = [math]::Round(((Get-CimInstance Win32_Process -Filter "Name='postgres.exe'" | Where-Object { $_.CommandLine -like "*$data*" -or $_.ExecutablePath -like "*portable-pg16*" } | ForEach-Object { (Get-Process -Id $_.ProcessId -ErrorAction SilentlyContinue).WorkingSet64 }) | Measure-Object -Sum).Sum / 1MB)
            "$((Get-Date).ToString('HH:mm:ss')),$a,$pg" | Out-File $out -Append -Encoding utf8; Start-Sleep -Seconds 30 } }

    $env:MEDTWIN_TEST_POSTGRES_URL = $url
    $env:CUDA_VISIBLE_DEVICES = "-1"
    $env:PYTHONPATH = "D:\project\.venv-cov-overlay"
    $env:COVERAGE_FILE = "$verify\.coverage-backend-pg"
    if ($CandidateCommit) {
        $env:MEDTWIN_PRIVATE_PG_RUN_ID = $runId
        $env:MEDTWIN_PRIVATE_PG_DATA_DIR = $data
        $pyArgs = @("-m", "scripts.private_validation_run", "backend", "--candidate", $CandidateCommit,
                    "--junit", "`"$verify\junit-backend-pg.xml`"")
        $workingDirectory = "D:\project"
    } else {
        $pyArgs = @("-m", "pytest", "-q", "-p", "no:cacheprovider", "-rs", "--cov=app", "--cov-branch", "--cov-report=json:$verify\coverage-backend-pg.json",
                    "--junitxml=$verify\junit-backend-pg.xml")
        if ($Tests) { $pyArgs += $Tests -split ' ' }
        $workingDirectory = "D:\project\backend"
    }
    $proc = Start-Process -FilePath D:\project\.venv\Scripts\python.exe -ArgumentList $pyArgs -WorkingDirectory $workingDirectory -NoNewWindow -Wait -PassThru `
        -RedirectStandardOutput "$verify\backend-pg.log" -RedirectStandardError "$verify\backend-pg.err"
    $receipt.pytest_exit = $proc.ExitCode
    $receipt.pytest_tail = [string](Get-Content "$verify\backend-pg.log" -Tail 1)
}
finally {
    Remove-Item Env:MEDTWIN_TEST_POSTGRES_URL, Env:MEDTWIN_PRIVATE_PG_RUN_ID, Env:MEDTWIN_PRIVATE_PG_DATA_DIR -ErrorAction SilentlyContinue
    Remove-Item Env:PGPASSWORD -ErrorAction SilentlyContinue
    if (Test-Path "$base\sampling.flag") { Remove-Item "$base\sampling.flag" }
    if ($sampler) { Wait-Job $sampler -Timeout 60 | Out-Null; Remove-Job $sampler -Force }
    $receipt.pg_ctl_stop_exit = Invoke-PgCtl @("stop", "-D", "`"$data`"", "-m", "fast", "-w", "-t", "60") "stop"
    $receipt.stopped = (Get-Date).ToString("o")
    $receipt.postgres_processes_left = @(Get-OurPostgres).Count
    $receipt | ConvertTo-Json | Out-File "$verify\pg-portable-receipt-$($runId.Substring(0,8)).json" -Encoding utf8
    "RECEIPT: " + ($receipt | ConvertTo-Json -Compress)
}
