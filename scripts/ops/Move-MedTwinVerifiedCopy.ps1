#Requires -Version 5.1
<#
.SYNOPSIS
    Moves an owner-approved folder to another volume by copy, SHA-256 verification and only then source removal.
    Dry run unless -Execute is given.

.DESCRIPTION
    For irreplaceable material (archives) whose move the owner approved by exact path. The script:
      1. refuses when the source is missing, is or contains a junction or symbolic link, the destination already exists,
         both are on the same volume (a same-volume move frees nothing), or the destination volume would keep less than
         -MinFreeAfterGB after the copy;
      2. hashes every source file, copies it, hashes the copy and compares;
      3. writes MOVE-MANIFEST.json (relative path, bytes, SHA-256 for every file) inside the destination and in -LogDir;
      4. only when every file matches, and each source file still has the size and time it had when hashed, deletes the
         source files one by one, then the empty source folders, and leaves "<source>.MOVED-TO.txt" pointing at the
         destination and naming the manifest's SHA-256.
    Any mismatch or error stops before step 4: the source is never touched and the partial copy is reported, not removed.
    Paths use the \\?\ prefix so files deeper than 260 characters are handled.

.EXAMPLE
    powershell -NoProfile -File scripts\ops\Move-MedTwinVerifiedCopy.ps1 -Source D:\medtwin-storage-recovery-20261027 `
        -Destination C:\MedTwin_Archives_moved\medtwin-storage-recovery-20261027 -LogDir ... -ApprovedBy "owner, in chat" -Execute
#>
[CmdletBinding()]
param(
    [Parameter(Mandatory = $true)][string]$Source,
    [Parameter(Mandatory = $true)][string]$Destination,
    [Parameter(Mandatory = $true)][string]$LogDir,
    [Parameter(Mandatory = $true)][string]$ApprovedBy,
    [double]$MinFreeAfterGB = 10,
    [switch]$Execute
)

Set-StrictMode -Version 2.0
$ErrorActionPreference = 'Stop'

function Get-UtcStamp { (Get-Date).ToUniversalTime().ToString('yyyy-MM-ddTHH:mm:ssZ') }
function ConvertTo-FullPath([string]$Path) { $full = [System.IO.Path]::GetFullPath($Path); if ($full.Length -gt 3) { $full = $full.TrimEnd('\') }; return $full }
function ConvertTo-LongPath([string]$Path) { if ($Path.StartsWith('\\?\')) { return $Path }; return '\\?\' + $Path }

function Get-Sha256([string]$Path) {
    $stream = [System.IO.File]::Open((ConvertTo-LongPath $Path), 'Open', 'Read', 'Read')
    try {
        $sha = [System.Security.Cryptography.SHA256]::Create()
        try { return ([System.BitConverter]::ToString($sha.ComputeHash($stream)) -replace '-', '').ToLowerInvariant() } finally { $sha.Dispose() }
    }
    finally { $stream.Dispose() }
}

function Get-SourceFiles([string]$Root) {
    $files = New-Object System.Collections.Generic.List[object]
    $directories = New-Object System.Collections.Generic.List[string]
    $reparse = New-Object System.Collections.Generic.List[string]
    $stack = New-Object System.Collections.Generic.Stack[System.IO.DirectoryInfo]
    $stack.Push((New-Object System.IO.DirectoryInfo (ConvertTo-LongPath $Root)))
    while ($stack.Count -gt 0) {
        $dir = $stack.Pop()
        $directories.Add($dir.FullName.Substring(4))
        foreach ($entry in $dir.EnumerateFileSystemInfos()) {
            if (($entry.Attributes -band [System.IO.FileAttributes]::ReparsePoint) -ne 0) { $reparse.Add($entry.FullName.Substring(4)); continue }
            if ($entry -is [System.IO.DirectoryInfo]) { $stack.Push($entry); continue }
            $full = $entry.FullName.Substring(4)
            $files.Add([pscustomobject]@{ path = $full; relative = $full.Substring($Root.Length).TrimStart('\'); bytes = $entry.Length
                    last_write_utc = $entry.LastWriteTimeUtc })
        }
    }
    return @{ files = $files.ToArray(); directories = $directories.ToArray(); reparse = $reparse.ToArray() }
}

function Invoke-MedTwinVerifiedMove {
    $source = ConvertTo-FullPath $Source
    $destination = ConvertTo-FullPath $Destination
    New-Item -ItemType Directory -Force -Path $LogDir | Out-Null
    $stamp = (Get-Date).ToUniversalTime().ToString('yyyyMMddTHHmmssZ')
    $log = [ordered]@{ schema = 'medtwin.verified-move.v1'; mode = $(if ($Execute) { 'EXECUTE' } else { 'DRY_RUN' }); source = $source
        destination = $destination; approved_by = $ApprovedBy; started_utc = Get-UtcStamp; outcome = $null; detail = $null
        script_sha256 = (Get-FileHash -Algorithm SHA256 -LiteralPath $PSCommandPath).Hash.ToLowerInvariant() }
    $logPath = Join-Path $LogDir "verified-move-$($log.mode.ToLowerInvariant())-$stamp.json"
    try {
        if ($source.Length -le 3 -or -not [System.IO.Directory]::Exists((ConvertTo-LongPath $source))) { throw 'SOURCE_MISSING_OR_DRIVE_ROOT' }
        if ((Get-Item -LiteralPath $source -Force).Attributes -band [System.IO.FileAttributes]::ReparsePoint) { throw 'SOURCE_IS_REPARSE_POINT' }
        if (Test-Path -LiteralPath $destination) { throw 'DESTINATION_EXISTS' }
        $sourceDrive = [System.IO.Path]::GetPathRoot($source).ToUpperInvariant()
        $destinationDrive = [System.IO.Path]::GetPathRoot($destination).ToUpperInvariant()
        if ($sourceDrive -eq $destinationDrive) { throw 'SAME_VOLUME_MOVE_FREES_NOTHING' }
        $inventory = Get-SourceFiles $source
        if ($inventory.reparse.Count) { throw ('SOURCE_CONTAINS_REPARSE_POINT: ' + ($inventory.reparse[0])) }
        $total = 0L
        foreach ($file in $inventory.files) { $total += $file.bytes }
        $free = [long](Get-CimInstance Win32_LogicalDisk -Filter ("DeviceID='" + $destinationDrive.Substring(0, 2) + "'")).FreeSpace
        $log.files = $inventory.files.Count; $log.bytes = $total; $log.destination_free_before = $free
        if ($free - $total -lt $MinFreeAfterGB * 1GB) { throw "INSUFFICIENT_DESTINATION_SPACE: $free free, $total needed, $MinFreeAfterGB GiB must remain" }
        if (-not $Execute) { $log.outcome = 'WOULD_MOVE' }
        else { Invoke-CopyVerifyRemove -inventory $inventory -source $source -destination $destination -stamp $stamp -log $log }
    }
    catch {
        $log.outcome = $(if ($log.outcome) { $log.outcome } else { 'REFUSED_OR_STOPPED' })
        $log.detail = "$($_.Exception.Message)"
    }
    finally {
        $log.finished_utc = Get-UtcStamp
        $log | ConvertTo-Json -Depth 4 | Set-Content -Encoding UTF8 -LiteralPath $logPath
    }
    return [pscustomobject]@{ outcome = $log.outcome; detail = $log.detail; log = $logPath }
}

function Invoke-CopyVerifyRemove($inventory, [string]$source, [string]$destination, [string]$stamp, $log) {
        $manifest = New-Object System.Collections.Generic.List[object]
        foreach ($file in $inventory.files) {
            $sourceHash = Get-Sha256 $file.path
            $target = Join-Path $destination $file.relative
            [System.IO.Directory]::CreateDirectory((ConvertTo-LongPath (Split-Path -Parent $target))) | Out-Null
            [System.IO.File]::Copy((ConvertTo-LongPath $file.path), (ConvertTo-LongPath $target), $false)
            $copyHash = Get-Sha256 $target
            if ($copyHash -ne $sourceHash) { throw "COPY_HASH_MISMATCH: $($file.relative)" }
            $manifest.Add([pscustomobject]@{ relative = $file.relative; bytes = $file.bytes; sha256 = $sourceHash })
        }
        $manifestJson = [ordered]@{ schema = 'medtwin.move-manifest.v1'; source = $source; destination = $destination; approved_by = $ApprovedBy
            verified_utc = Get-UtcStamp; files = $manifest.ToArray() } | ConvertTo-Json -Depth 4
        $manifestPath = Join-Path $destination 'MOVE-MANIFEST.json'
        [System.IO.File]::WriteAllText((ConvertTo-LongPath $manifestPath), $manifestJson, (New-Object System.Text.UTF8Encoding $false))
        Copy-Item -LiteralPath $manifestPath -Destination (Join-Path $LogDir "move-manifest-$stamp.json")
        $manifestHash = Get-Sha256 $manifestPath
        $log.manifest_sha256 = $manifestHash; $log.copied_and_verified = $manifest.Count

        foreach ($file in $inventory.files) {
            $now = New-Object System.IO.FileInfo (ConvertTo-LongPath $file.path)
            if ($now.Length -ne $file.bytes -or $now.LastWriteTimeUtc -ne $file.last_write_utc) { throw "SOURCE_CHANGED_DURING_MOVE: $($file.relative)" }
        }
        foreach ($file in $inventory.files) { [System.IO.File]::Delete((ConvertTo-LongPath $file.path)) }
        foreach ($dir in ($inventory.directories | Sort-Object Length -Descending)) { [System.IO.Directory]::Delete((ConvertTo-LongPath $dir), $false) }
        $pointer = "$source.MOVED-TO.txt"
        [System.IO.File]::WriteAllText($pointer, ("Moved on $(Get-UtcStamp) with owner approval ($ApprovedBy).`r`nNew location: $destination`r`n" +
                "Manifest: $manifestPath (SHA-256 $manifestHash), $($manifest.Count) files, every copy verified by SHA-256 before the source was removed.`r`n"),
            (New-Object System.Text.UTF8Encoding $false))
        $log.pointer = $pointer
        $log.outcome = 'MOVED'
}

if ($MyInvocation.InvocationName -ne '.') {
    $result = Invoke-MedTwinVerifiedMove
    Write-Output "$($result.outcome) $($result.detail)"
    Write-Output "Log: $($result.log)"
    if ($result.outcome -notin @('MOVED', 'WOULD_MOVE')) { exit 2 }
}
