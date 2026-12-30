
param(
    [Parameter(Mandatory = $true)][string]$Manifest,
    [switch]$Apply
)

$ErrorActionPreference = 'Stop'
$plan = Get-Content -LiteralPath $Manifest -Raw | ConvertFrom-Json
if ($plan.schema -ne 'medtwin.cleanup-restore.v1') { throw 'Unsupported restore manifest schema' }

function Get-CheckedPath([string]$Root, [string]$Relative) {
    if (-not [IO.Path]::IsPathRooted($Root) -or [IO.Path]::IsPathRooted($Relative) -or
        $Relative -match '(^|[/\\])(\.{1,2})([/\\]|$)|:') { throw 'Invalid restore path' }
    $rootPath = [IO.Path]::GetFullPath($Root).TrimEnd('\', '/')
    $absolute = [IO.Path]::GetFullPath([IO.Path]::Combine($rootPath, $Relative))
    if (-not $absolute.StartsWith("$rootPath\", [StringComparison]::OrdinalIgnoreCase)) {
        throw 'Restore path leaves the authorized root'
    }
    $cursor = $absolute
    while ($cursor) {
        $item = Get-Item -LiteralPath $cursor -Force -ErrorAction SilentlyContinue
        if ($item -and ($item.Attributes -band [IO.FileAttributes]::ReparsePoint)) {
            throw "Restore path traverses a reparse point: $cursor"
        }
        $cursor = [IO.Path]::GetDirectoryName($cursor)
    }
    return $absolute
}

function Confirm-Hash([string]$Path, [string]$Hash, [long]$Bytes) {
    $item = Get-Item -LiteralPath $Path -Force
    if ($item.PSIsContainer -or $item.Length -ne $Bytes -or
        (Get-FileHash -LiteralPath $Path -Algorithm SHA256).Hash -ne $Hash) {
        throw "Size or SHA-256 mismatch: $Path"
    }
}

$seen = [Collections.Generic.HashSet[string]]::new([StringComparer]::OrdinalIgnoreCase)
foreach ($entry in $plan.entries) {
    $source = Get-CheckedPath $plan.quarantine_root $entry.relative_path
    $target = Get-CheckedPath $plan.workspace_root $entry.relative_path
    if (-not $seen.Add($target) -or $source -eq $target) { throw "Duplicate restore target: $target" }
    if ($entry.sha256 -notmatch '^[a-f0-9]{64}$' -or $entry.bytes -lt 0) {
        throw "Invalid restore entry: $target"
    }
    Confirm-Hash $source $entry.sha256 $entry.bytes
    if (Test-Path -LiteralPath $target) { throw "Restore target already exists: $target" }
}
foreach ($entry in $plan.entries) {
    $source = Get-CheckedPath $plan.quarantine_root $entry.relative_path
    $target = Get-CheckedPath $plan.workspace_root $entry.relative_path
    if ($Apply) {
        [IO.Directory]::CreateDirectory([IO.Path]::GetDirectoryName($target)) | Out-Null
        $temporary = "$target.restore-$([Guid]::NewGuid().ToString('n'))"
        try {
            [IO.File]::Copy($source, $temporary, $false)
            Confirm-Hash $temporary $entry.sha256 $entry.bytes
            [IO.File]::Move($temporary, $target)
        }
        finally {
            if (Test-Path -LiteralPath $temporary) { Remove-Item -LiteralPath $temporary -Force }
        }
    }
    [pscustomobject]@{ RelativePath = $entry.relative_path; Action = $(if ($Apply) { 'RESTORED' } else { 'VERIFIED' }) }
}
