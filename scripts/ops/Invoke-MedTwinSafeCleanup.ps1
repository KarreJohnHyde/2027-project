#Requires -Version 5.1
<#
.SYNOPSIS
    Deletes only owner-approved, exact cleanup paths, fail-closed. Dry run unless -Execute is given.

.DESCRIPTION
    Input is an approval manifest (JSON) listing exact paths the owner approved, each with its class and the size seen
    when it was approved:

        { "schema": "medtwin.cleanup-approval.v1",
          "approved_by": "project owner, in chat", "approved_utc": "2026-11-22T10:00:00Z",
          "items": [ { "path": "D:\\project\\.cache\\docker-scout-aborted", "category": "docker-scout-aborted",
                       "class": "GREEN", "approved_bytes": 700000000 } ] }

    Every item is checked independently of the audit that proposed it. An item is refused when:
      * the manifest is malformed, the path is relative, a drive root, contains wildcards or '..', or does not exist;
      * the path is, contains or lies inside a protected location (system, program, profile root, repository history,
        evidence, training, datasets, archives, private material, registries, uploads, environments, Docker or WSL disks);
      * its class is RED, or AMBER without -AllowAmber and an amber_plan text;
      * it is or contains a junction or symbolic link (Windows PowerShell 5.1 can follow these while deleting);
      * inside the project it contains any file tracked by Git;
      * it contains protected data types (checkpoints, databases, DICOM, NIfTI, Blender, GLB), except in pytest's own
        temporary folders, which only hold synthetic test fixtures, or when the item names exactly which protected
        types the owner accepted (owner_accepted_types) together with what the owner was told (owner_disclosure);
    and it is deferred, not forced, when:
      * anything in it was written within -RecentMinutes (default 60), because a running job may own it;
      * it grew more than 10 % plus -GrowthSlackMB (default 64 MiB) beyond the approved size (re-approval needed);
      * it is locked: the folder is first renamed beside itself, which Windows refuses while files inside are open.
    Nothing is moved to another volume and nothing is quarantined: a same-volume move frees no space.
    A JSON log with every decision, the free space before and after per drive, and this script's SHA-256 is written to
    -LogDir in both modes.

.EXAMPLE
    # Dry run (default): reports WOULD_DELETE or the refusal for each item; changes nothing.
    powershell -NoProfile -File scripts\ops\Invoke-MedTwinSafeCleanup.ps1 -Manifest approval.json -LogDir $env:USERPROFILE\MedTwin_Disk_Audit_20261122

.EXAMPLE
    powershell -NoProfile -File scripts\ops\Invoke-MedTwinSafeCleanup.ps1 -Manifest approval.json -LogDir ... -Execute
#>
[CmdletBinding()]
param(
    [Parameter(Mandatory = $true)][string]$Manifest,
    [Parameter(Mandatory = $true)][string]$LogDir,
    [switch]$Execute,
    [switch]$AllowAmber,
    [string]$ProjectRoot = 'D:\project',
    [int]$RecentMinutes = 60,
    [double]$GrowthSlackMB = 64,
    [string[]]$ExtraProtected = @()
)

Set-StrictMode -Version 2.0
$ErrorActionPreference = 'Stop'

$ProtectedExtensions = @('.pt', '.pth', '.ckpt', '.safetensors', '.onnx', '.db', '.sqlite', '.sqlite3', '.dcm', '.nii', '.nrrd',
    '.mha', '.blend', '.glb', '.gltf', '.vhdx', '.edf', '.dat', '.hea', '.atr')

function Get-UtcStamp { (Get-Date).ToUniversalTime().ToString('yyyy-MM-ddTHH:mm:ssZ') }

function ConvertTo-FullPath([string]$Path) {
    $full = [System.IO.Path]::GetFullPath($Path)
    if ($full.Length -gt 3) { $full = $full.TrimEnd('\') }
    return $full
}

function ConvertTo-LongPath([string]$Path) {
    if ($Path.StartsWith('\\?\')) { return $Path }
    return '\\?\' + $Path
}

function Test-IsUnder([string]$Path, [string]$Parent) {
    $p = (ConvertTo-FullPath $Path).ToLowerInvariant()
    $q = (ConvertTo-FullPath $Parent).ToLowerInvariant()
    return ($p -eq $q) -or $p.StartsWith($q.TrimEnd('\') + '\')
}

function Get-MedTwinProtectedRoots {
    $profileDir = $env:USERPROFILE
    $roots = @(
        $env:SystemRoot, 'C:\Windows', 'C:\Program Files', 'C:\Program Files (x86)', 'C:\ProgramData', 'C:\Recovery', 'C:\$Recycle.Bin',
        'C:\System Volume Information', 'C:\pagefile.sys', 'C:\hiberfil.sys', 'C:\swapfile.sys',
        "$profileDir\Desktop", "$profileDir\Documents", "$profileDir\Downloads", "$profileDir\Pictures", "$profileDir\Videos",
        "$profileDir\Music", "$profileDir\OneDrive", "$profileDir\.ssh", "$profileDir\.codex", "$profileDir\.claude",
        "$env:LOCALAPPDATA\Docker", "$env:LOCALAPPDATA\Packages", "$env:LOCALAPPDATA\Programs", "$env:TEMP\claude", "$env:TEMP\medtwin-ieee-case",
        "$ProjectRoot\.git", "$ProjectRoot\artifacts", "$ProjectRoot\backend", "$ProjectRoot\src", "$ProjectRoot\ml_training",
        "$ProjectRoot\scripts", "$ProjectRoot\docs", "$ProjectRoot\dataset_registry", "$ProjectRoot\model_registry",
        "$ProjectRoot\rights_registry", "$ProjectRoot\assets", "$ProjectRoot\public", "$ProjectRoot\_derived\datasets",
        "$ProjectRoot\.venv", "$ProjectRoot\.cache\codex-python312", "$ProjectRoot\.cache\dev-stack",
        'D:\MedTwin_Private', 'D:\MedTwin_Archives', 'C:\MedTwin_Datasets', 'D:\MedTwin_Datasets'
    ) + $ExtraProtected
    return @($roots | Where-Object { $_ } | ForEach-Object { ConvertTo-FullPath $_ })
}

function Get-MedTwinPathRefusal {
    <# Returns the reason a path may never be deleted by this script, or $null. Pure path rules: nothing is read. #>
    param([string]$Path, [string[]]$Protected)
    if ([string]::IsNullOrWhiteSpace($Path)) { return 'PATH_EMPTY' }
    if ($Path.IndexOfAny([char[]]'*?[]') -ge 0) { return 'PATH_HAS_WILDCARD' }
    if (-not [System.IO.Path]::IsPathRooted($Path) -or $Path -notmatch '^[A-Za-z]:\\') { return 'PATH_NOT_ABSOLUTE' }
    if (($Path -split '[\\/]') -contains '..') { return 'PATH_HAS_PARENT_SEGMENT' }
    $full = ConvertTo-FullPath $Path
    if ($full.Length -le 3) { return 'PATH_IS_DRIVE_ROOT' }
    if ($full.ToLowerInvariant() -eq (ConvertTo-FullPath $env:USERPROFILE).ToLowerInvariant()) { return 'PATH_IS_PROFILE_ROOT' }
    if ($full.ToLowerInvariant() -eq (ConvertTo-FullPath $ProjectRoot).ToLowerInvariant()) { return 'PATH_IS_PROJECT_ROOT' }
    foreach ($root in $Protected) {
        if (Test-IsUnder $full $root) { return "PATH_INSIDE_PROTECTED:$root" }
        if (Test-IsUnder $root $full) { return "PATH_CONTAINS_PROTECTED:$root" }
    }
    $lower = $full.ToLowerInvariant()
    foreach ($marker in @('\medtwin_private', '\medtwin_archives', '\medtwin_datasets', '\.git', '\uploads', '\checkpoints', '.vhdx', '\wsl')) {
        if ($lower.Contains($marker)) { return "PATH_HAS_PROTECTED_MARKER:$marker" }
    }
    return $null
}

function Test-IsPytestTemp([string]$Path) {
    $base = ConvertTo-FullPath (Join-Path $env:TEMP "pytest-of-$env:USERNAME")
    return (Test-IsUnder $Path $base) -and ((ConvertTo-FullPath $Path).ToLowerInvariant() -ne $base.ToLowerInvariant())
}

function Get-MedTwinTreeFacts {
    <# One walk: bytes, files, newest write, reparse points and protected data types. Never follows reparse points. #>
    param([string]$Path)
    $facts = @{ bytes = 0L; files = 0L; newest = [datetime]::MinValue; reparse = @(); protected_files = @(); unreadable = @() }
    $item = Get-Item -LiteralPath $Path -Force
    if (($item.Attributes -band [System.IO.FileAttributes]::ReparsePoint) -ne 0) { $facts.reparse += $item.FullName; return $facts }
    if (-not $item.PSIsContainer) {
        $facts.bytes = $item.Length; $facts.files = 1; $facts.newest = $item.LastWriteTimeUtc
        if ($ProtectedExtensions -contains $item.Extension.ToLowerInvariant()) { $facts.protected_files += $item.FullName }
        return $facts
    }
    if ($item.LastWriteTimeUtc -gt $facts.newest) { $facts.newest = $item.LastWriteTimeUtc }
    $stack = New-Object System.Collections.Generic.Stack[System.IO.DirectoryInfo]
    # The \\?\ prefix lets the walk reach paths longer than 260 characters (deep Playwright result folders).
    $stack.Push((New-Object System.IO.DirectoryInfo (ConvertTo-LongPath $item.FullName)))
    while ($stack.Count -gt 0) {
        $dir = $stack.Pop()
        try {
            foreach ($entry in $dir.EnumerateFileSystemInfos()) {
                if ($entry.LastWriteTimeUtc -gt $facts.newest) { $facts.newest = $entry.LastWriteTimeUtc }
                if (($entry.Attributes -band [System.IO.FileAttributes]::ReparsePoint) -ne 0) { $facts.reparse += $entry.FullName; continue }
                if ($entry -is [System.IO.DirectoryInfo]) { $stack.Push($entry); continue }
                $facts.bytes += $entry.Length
                $facts.files++
                if ($ProtectedExtensions -contains $entry.Extension.ToLowerInvariant()) { $facts.protected_files += $entry.FullName }
            }
        }
        catch [System.UnauthorizedAccessException], [System.IO.IOException] {
            $facts.unreadable += $dir.FullName
        }
    }
    return $facts
}

function Clear-MedTwinReadOnly([string]$Path) {
    <# Clears the read-only flag on files inside an approved folder (for example Git object files in test repositories),
       which .NET's recursive delete otherwise refuses. Locks are never broken: a locked file still stops the delete. #>
    $cleared = 0
    $root = New-Object System.IO.DirectoryInfo (ConvertTo-LongPath $Path)
    foreach ($file in $root.EnumerateFiles('*', [System.IO.SearchOption]::AllDirectories)) {
        if (($file.Attributes -band [System.IO.FileAttributes]::ReadOnly) -ne 0) {
            $file.Attributes = $file.Attributes -band (-bnot [System.IO.FileAttributes]::ReadOnly)
            $cleared++
        }
    }
    return $cleared
}

function Get-TrackedFileCount([string]$Path) {
    if (-not (Test-IsUnder $Path $ProjectRoot)) { return 0 }
    $relative = (ConvertTo-FullPath $Path).Substring((ConvertTo-FullPath $ProjectRoot).Length).TrimStart('\')
    $output = & git -C $ProjectRoot --no-optional-locks ls-files -- $relative 2>$null
    if ($LASTEXITCODE -ne 0) { return -1 }
    return @($output | Where-Object { $_ }).Count
}

function Get-DriveFree {
    $result = [ordered]@{}
    foreach ($disk in Get-CimInstance Win32_LogicalDisk -Filter 'DriveType=3') { $result[$disk.DeviceID] = [long]$disk.FreeSpace }
    return $result
}

function Invoke-MedTwinSafeCleanup {
    New-Item -ItemType Directory -Force -Path $LogDir | Out-Null
    $stamp = (Get-Date).ToUniversalTime().ToString('yyyyMMddTHHmmssZ')
    $mode = $(if ($Execute) { 'EXECUTE' } else { 'DRY_RUN' })
    $log = [ordered]@{
        schema = 'medtwin.cleanup-log.v1'; mode = $mode; started_utc = Get-UtcStamp; manifest = (ConvertTo-FullPath $Manifest)
        manifest_sha256 = (Get-FileHash -Algorithm SHA256 -LiteralPath $Manifest).Hash.ToLowerInvariant()
        script_sha256 = (Get-FileHash -Algorithm SHA256 -LiteralPath $PSCommandPath).Hash.ToLowerInvariant()
        free_bytes_before = Get-DriveFree; items = @()
    }
    $logPath = Join-Path $LogDir "cleanup-$($mode.ToLowerInvariant())-$stamp.json"
    try {
        $approval = Get-Content -Raw -Encoding UTF8 -LiteralPath $Manifest | ConvertFrom-Json
        if ($approval.schema -ne 'medtwin.cleanup-approval.v1') { throw 'MANIFEST_SCHEMA_UNSUPPORTED' }
        if (-not $approval.approved_by -or -not $approval.approved_utc) { throw 'MANIFEST_APPROVAL_MISSING' }
        $protected = Get-MedTwinProtectedRoots
        $seen = @{}
        foreach ($entry in @($approval.items)) {
            $record = [ordered]@{ path = $entry.path; category = $entry.category; class = $entry.class; approved_bytes = $entry.approved_bytes
                outcome = $null; detail = $null; bytes = $null; files = $null; newest_write_utc = $null; freed_bytes = 0L }
            try {
                $refusal = Get-MedTwinPathRefusal -Path $entry.path -Protected $protected
                if ($refusal) { $record.outcome = 'REFUSED'; $record.detail = $refusal; continue }
                $full = ConvertTo-FullPath $entry.path
                if ($seen.ContainsKey($full.ToLowerInvariant())) { $record.outcome = 'REFUSED'; $record.detail = 'DUPLICATE_ITEM'; continue }
                $seen[$full.ToLowerInvariant()] = $true
                if ($entry.class -eq 'RED') { $record.outcome = 'REFUSED'; $record.detail = 'CLASS_RED'; continue }
                if ($entry.class -eq 'AMBER' -and -not ($AllowAmber -and $entry.PSObject.Properties['amber_plan'] -and $entry.amber_plan)) {
                    $record.outcome = 'REFUSED'; $record.detail = 'CLASS_AMBER_NEEDS_PLAN_AND_ALLOWAMBER'; continue
                }
                if ($entry.class -notin @('GREEN', 'AMBER')) { $record.outcome = 'REFUSED'; $record.detail = 'CLASS_UNKNOWN'; continue }
                if ($null -eq $entry.approved_bytes -or [long]$entry.approved_bytes -lt 0) { $record.outcome = 'REFUSED'; $record.detail = 'APPROVED_BYTES_MISSING'; continue }
                if (-not (Test-Path -LiteralPath $full)) { $record.outcome = 'SKIPPED_MISSING'; continue }
                $facts = Get-MedTwinTreeFacts -Path $full
                $record.bytes = $facts.bytes; $record.files = $facts.files
                $record.newest_write_utc = $(if ($facts.newest -eq [datetime]::MinValue) { $null } else { $facts.newest.ToString('yyyy-MM-ddTHH:mm:ssZ') })
                if ($facts.reparse.Count) { $record.outcome = 'REFUSED'; $record.detail = 'CONTAINS_REPARSE_POINT: ' + (($facts.reparse | Select-Object -First 3) -join '; '); continue }
                if ($facts.unreadable.Count) { $record.outcome = 'REFUSED'; $record.detail = 'UNREADABLE_SUBFOLDERS'; continue }
                if ($facts.protected_files.Count -and -not (Test-IsPytestTemp $full)) {
                    # The owner may accept named protected types for one item after being told what they are
                    # (owner_accepted_types plus owner_disclosure). Any other protected type still refuses the item.
                    $accepted = @()
                    if ($entry.PSObject.Properties['owner_accepted_types'] -and $entry.owner_accepted_types) {
                        $accepted = @($entry.owner_accepted_types | ForEach-Object { ([string]$_).ToLowerInvariant() })
                    }
                    $disclosed = [bool]($entry.PSObject.Properties['owner_disclosure'] -and $entry.owner_disclosure)
                    $other = @($facts.protected_files | Where-Object { $accepted -notcontains [System.IO.Path]::GetExtension($_).ToLowerInvariant() })
                    if (-not $accepted.Count -or -not $disclosed -or $other.Count) {
                        $record.outcome = 'REFUSED'
                        $record.detail = "CONTAINS_PROTECTED_DATA_TYPES ($($facts.protected_files.Count) files, $($other.Count) not accepted by the owner)"
                        continue
                    }
                    $record.detail = "owner accepted $($facts.protected_files.Count) protected-type files ($($accepted -join ', '))"
                }
                $tracked = Get-TrackedFileCount $full
                if ($tracked -ne 0) { $record.outcome = 'REFUSED'; $record.detail = $(if ($tracked -lt 0) { 'GIT_CHECK_FAILED' } else { "CONTAINS_GIT_TRACKED_FILES ($tracked)" }); continue }
                if ($facts.newest -gt (Get-Date).ToUniversalTime().AddMinutes(-$RecentMinutes)) {
                    $record.outcome = 'DEFERRED_RECENTLY_WRITTEN'; $record.detail = "written within $RecentMinutes minutes; a running job may own it"; continue
                }
                if ($facts.bytes -gt [long]$entry.approved_bytes * 1.10 + $GrowthSlackMB * 1MB) {
                    $record.outcome = 'DEFERRED_GREW_SINCE_APPROVAL'; $record.detail = "approved $($entry.approved_bytes) bytes, now $($facts.bytes)"; continue
                }
                if (-not $Execute) { $record.outcome = 'WOULD_DELETE'; continue }

                $item = Get-Item -LiteralPath $full -Force
                if ($item.PSIsContainer) {
                    # Lock test and commit point: Windows refuses to rename a folder while files inside it are open.
                    # The pending name is short (never longer paths than the original) and on the same volume.
                    $pending = Join-Path (Split-Path -Parent $full) ('~mtc-' + [guid]::NewGuid().ToString('N').Substring(0, 8))
                    try { [System.IO.Directory]::Move($full, $pending) }
                    catch { $record.outcome = 'DEFERRED_IN_USE'; $record.detail = $_.Exception.GetType().Name; continue }
                    try {
                        $readOnly = Clear-MedTwinReadOnly $pending
                        [System.IO.Directory]::Delete((ConvertTo-LongPath $pending), $true)
                        $record.outcome = 'DELETED'; $record.freed_bytes = $facts.bytes
                        if ($readOnly) { $record.detail = (@($record.detail, "cleared read-only flag on $readOnly files") | Where-Object { $_ }) -join '; ' }
                    }
                    catch {
                        $error1 = $_.Exception.GetType().Name
                        $left = $null
                        try { $left = $(if ([System.IO.Directory]::Exists((ConvertTo-LongPath $pending))) { (Get-MedTwinTreeFacts -Path $pending).bytes } else { 0L }) } catch { }
                        $record.outcome = 'PARTIAL'
                        $record.freed_bytes = $(if ($null -ne $left) { [math]::Max(0L, $facts.bytes - $left) } else { 0L })
                        $record.detail = "$error1; $(if ($null -ne $left) { $left } else { 'unknown' }) bytes remain in $pending (not forced)"
                    }
                }
                else {
                    try {
                        $stream = [System.IO.File]::Open($full, 'Open', 'ReadWrite', 'None')
                        $stream.Dispose()
                    }
                    catch { $record.outcome = 'DEFERRED_IN_USE'; $record.detail = $_.Exception.GetType().Name; continue }
                    [System.IO.File]::Delete($full)
                    $record.outcome = 'DELETED'; $record.freed_bytes = $facts.bytes
                }
            }
            catch {
                $record.outcome = 'ERROR'; $record.detail = "$($_.Exception.GetType().Name): $($_.Exception.Message)"
            }
            finally {
                $log.items += [pscustomobject]$record
            }
        }
    }
    catch {
        $log.error = "$($_.Exception.GetType().Name): $($_.Exception.Message)"
    }
    finally {
        $log.free_bytes_after = Get-DriveFree
        $freed = 0L
        foreach ($row in @($log.items)) { $freed += [long]$row.freed_bytes }
        $log.freed_bytes_total = $freed
        $log.finished_utc = Get-UtcStamp
        $log | ConvertTo-Json -Depth 6 | Set-Content -Encoding UTF8 -LiteralPath $logPath
    }
    return [pscustomobject]@{ log = $logPath; mode = $mode; error = $(if ($log.Contains('error')) { $log.error } else { $null }); items = $log.items }
}

if ($MyInvocation.InvocationName -ne '.') {
    $result = Invoke-MedTwinSafeCleanup
    foreach ($row in $result.items) { Write-Output ('{0,-28} {1,10:N3} GiB  {2}  {3}' -f $row.outcome, ([double]$(if ($row.bytes) { $row.bytes } else { 0 }) / 1GB), $row.path, $row.detail) }
    Write-Output "Log: $($result.log)"
    if ($result.error) { Write-Output "ERROR: $($result.error)"; exit 2 }
}
