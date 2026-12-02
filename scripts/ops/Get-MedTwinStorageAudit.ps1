#Requires -Version 5.1
<#
.SYNOPSIS
    Read-only storage inventory for the MedTwin workstation (Windows PowerShell 5.1).

.DESCRIPTION
    Nothing is modified, moved or deleted. The script:
      * records capacity and free space for every local fixed drive;
      * walks each -Root without following junctions or symbolic links (reparse points are counted, never entered);
      * totals logical file sizes for every directory up to -Depth levels below each root;
      * lists files of at least -MinFileMB;
      * measures the known locations in the candidate table and classifies each one:
          GREEN  disposable cache with a known owner that rebuilds itself on demand;
          AMBER  rebuildable, but in use, large, slow to rebuild or holding diagnostics: needs its own plan;
          RED    protected: source, evidence, datasets, checkpoints, databases, environments, system or personal files.
    Cloud-only placeholder files (OneDrive "files on demand") are reported separately: they use no local space.
    Folders named in -SummarizeOnly (by default D:\MedTwin_Private) are totalled without listing anything inside them.

    Paths under the user profile can name personal files, so write -OutDir outside the repository.

.OUTPUTS
    summary.json, directories.csv, large-files.csv, candidates.csv, reparse-points.txt in -OutDir.

.EXAMPLE
    powershell -NoProfile -File scripts\ops\Get-MedTwinStorageAudit.ps1 -OutDir $env:USERPROFILE\MedTwin_Disk_Audit_20261122
#>
[CmdletBinding()]
param(
    [string[]]$Root = @('C:\', 'D:\'),
    [Parameter(Mandatory = $true)][string]$OutDir,
    [int]$Depth = 3,
    [double]$MinDirMB = 100,
    [double]$MinFileMB = 500,
    [string]$ProjectRoot = 'D:\project',
    [string[]]$SummarizeOnly = @('D:\MedTwin_Private'),
    [switch]$CandidatesOnly
)

Set-StrictMode -Version 2.0
$ErrorActionPreference = 'Stop'

# Cloud placeholders: Offline, RECALL_ON_OPEN (0x40000) and RECALL_ON_DATA_ACCESS (0x400000) report a logical size only.
$PlaceholderMask = [int][System.IO.FileAttributes]::Offline -bor 0x40000 -bor 0x400000

function Get-UtcStamp { (Get-Date).ToUniversalTime().ToString('yyyy-MM-ddTHH:mm:ssZ') }

function ConvertTo-FullPath([string]$Path) {
    $full = [System.IO.Path]::GetFullPath($Path)
    if ($full.Length -gt 3) { $full = $full.TrimEnd('\') }
    return $full
}

function Measure-MedTwinTree {
    <# Walks one tree. Returns totals for the root and, up to MaxDepth, for every directory below it. #>
    param(
        [Parameter(Mandatory = $true)][string]$RootPath,
        [int]$MaxDepth = 0,
        [long]$MinFileBytes = [long]::MaxValue,
        [string[]]$Hidden = @()
    )
    $comparer = [System.StringComparer]::OrdinalIgnoreCase
    $bytes = New-Object 'System.Collections.Generic.Dictionary[string,long]' $comparer
    $files = New-Object 'System.Collections.Generic.Dictionary[string,long]' $comparer
    $newest = New-Object 'System.Collections.Generic.Dictionary[string,datetime]' $comparer
    $depthOf = New-Object 'System.Collections.Generic.Dictionary[string,int]' $comparer
    $large = New-Object System.Collections.Generic.List[object]
    $reparse = New-Object System.Collections.Generic.List[string]
    $denied = New-Object System.Collections.Generic.List[string]
    $stats = @{ directories = 0L; files = 0L; denied = 0L; reparse_points = 0L; placeholder_files = 0L; placeholder_bytes = 0L }
    $hiddenSet = New-Object 'System.Collections.Generic.HashSet[string]' $comparer
    foreach ($path in $Hidden) { [void]$hiddenSet.Add((ConvertTo-FullPath $path)) }

    $rootInfo = New-Object System.IO.DirectoryInfo (ConvertTo-FullPath $RootPath)
    $result = @{ root = $rootInfo.FullName; exists = $rootInfo.Exists; is_reparse_point = $false }
    if (-not $rootInfo.Exists) { return $result }
    if (($rootInfo.Attributes -band [System.IO.FileAttributes]::ReparsePoint) -ne 0 -and $rootInfo.FullName.Length -gt 3) {
        $result.is_reparse_point = $true
        return $result
    }
    $rootKey = $rootInfo.FullName
    $depthOf[$rootKey] = 0
    $stack = New-Object System.Collections.Generic.Stack[object]
    $stack.Push(@($rootInfo, 0, [string[]]@($rootKey), $hiddenSet.Contains($rootKey)))
    while ($stack.Count -gt 0) {
        $item = $stack.Pop()
        $dir = $item[0]; $level = $item[1]; $chain = $item[2]; $isHidden = $item[3]
        $stats.directories++
        $sum = 0L; $count = 0L; $latest = [datetime]::MinValue
        try {
            foreach ($entry in $dir.EnumerateFileSystemInfos()) {
                if ($entry -is [System.IO.DirectoryInfo]) {
                    if (($entry.Attributes -band [System.IO.FileAttributes]::ReparsePoint) -ne 0) {
                        $stats.reparse_points++
                        if (-not $isHidden -and $reparse.Count -lt 1000) { $reparse.Add($entry.FullName) }
                        continue
                    }
                    $childChain = $chain
                    if ($level + 1 -le $MaxDepth -and -not $isHidden) {
                        $childChain = [string[]]($chain + $entry.FullName)
                        $depthOf[$entry.FullName] = $level + 1
                    }
                    $stack.Push(@($entry, ($level + 1), $childChain, ($isHidden -or $hiddenSet.Contains($entry.FullName))))
                }
                else {
                    if (([int]$entry.Attributes -band $PlaceholderMask) -ne 0) {
                        $stats.placeholder_files++
                        $stats.placeholder_bytes += $entry.Length
                        continue
                    }
                    $length = $entry.Length
                    $sum += $length
                    $count++
                    $written = $entry.LastWriteTimeUtc
                    if ($written -gt $latest) { $latest = $written }
                    if ($length -ge $MinFileBytes -and -not $isHidden) {
                        $large.Add([pscustomobject]@{ path = $entry.FullName; bytes = $length; gib = [math]::Round($length / 1GB, 3)
                                last_write_utc = $written.ToString('yyyy-MM-ddTHH:mm:ssZ') })
                    }
                }
            }
        }
        catch [System.UnauthorizedAccessException], [System.IO.IOException], [System.Security.SecurityException] {
            $stats.denied++
            if (-not $isHidden -and $denied.Count -lt 1000) { $denied.Add($dir.FullName) }
        }
        $stats.files += $count
        foreach ($key in $chain) {
            if ($bytes.ContainsKey($key)) { $bytes[$key] += $sum; $files[$key] += $count } else { $bytes[$key] = $sum; $files[$key] = $count }
            if (-not $newest.ContainsKey($key) -or $latest -gt $newest[$key]) { $newest[$key] = $latest }
        }
    }
    $directories = foreach ($key in $bytes.Keys) {
        $written = $newest[$key]
        [pscustomobject]@{ path = $key; depth = $depthOf[$key]; bytes = $bytes[$key]; gib = [math]::Round($bytes[$key] / 1GB, 3)
            files = $files[$key]; newest_write_utc = $(if ($written -eq [datetime]::MinValue) { '' } else { $written.ToString('yyyy-MM-ddTHH:mm:ssZ') }) }
    }
    $result.bytes = $bytes[$rootKey]
    $result.files = $files[$rootKey]
    $result.newest_write_utc = ($directories | Where-Object { $_.path -eq $rootKey }).newest_write_utc
    $result.directories = @($directories)
    $result.large_files = $large.ToArray()
    $result.reparse_points = $reparse.ToArray()
    $result.denied = $denied.ToArray()
    $result.stats = $stats
    return $result
}

function Get-MedTwinCandidateTable {
    <# Known locations. Class is decided here, from ownership and rebuild facts, never from size. #>
    param([string]$ProjectRoot)
    $local = $env:LOCALAPPDATA; $roaming = $env:APPDATA; $profileDir = $env:USERPROFILE; $temp = $env:TEMP
    $rows = @(
        @('GREEN', 'pip-cache', "$local\pip\Cache", 'pip download and wheel cache; pip refills it on demand', 'Re-download on the next install', ''),
        @('GREEN', 'npm-cache', "$local\npm-cache", 'npm package cache; npm verifies content and refills it', 'Re-download on the next install', 'node'),
        @('GREEN', 'uv-cache', "$local\uv\cache", 'uv package cache', 'Re-download on the next install', ''),
        @('GREEN', 'yarn-cache', "$local\Yarn\Cache", 'Yarn package cache', 'Re-download on the next install', ''),
        @('GREEN', 'pytest-temp', "$temp\pytest-of-$env:USERNAME", 'pytest temporary folders; pytest keeps the last three sessions and recreates the folder', 'None', 'python'),
        @('GREEN', 'docker-scout-aborted', "$ProjectRoot\.cache\docker-scout-aborted", 'Output of an aborted Docker Scout scan; nothing references it', 'Rerun the scan if wanted', ''),
        @('GREEN', 'playwright-results', "$ProjectRoot\tools\browser-qa\test-results", 'Last local Playwright run output; evidence runs keep their own copy', 'Rerun the browser suite', ''),
        @('GREEN', 'playwright-report', "$ProjectRoot\tools\browser-qa\playwright-report", 'Last local Playwright HTML report', 'Rerun the browser suite', ''),
        @('AMBER', 'crash-dumps', "$local\CrashDumps", 'Application crash dumps; inspect for the 2026-11-21 16:31 stop before removing', 'Not rebuildable (diagnostics)', ''),
        @('AMBER', 'user-temp', $temp, 'Holds live session scratch, the CASE-D QA stack and files of running apps; only old, unlocked, owned subfolders qualify', 'Varies', ''),
        @('AMBER', 'pnpm-store', "$local\pnpm\store", 'pnpm content store, hard-linked into node_modules; deleting frees little and forces re-download', 'pnpm install', ''),
        @('AMBER', 'torch-hub', "$profileDir\.cache\torch", 'Pretrained weights used by the trainers', 'Re-download (network, licence check)', 'python'),
        @('AMBER', 'huggingface', "$profileDir\.cache\huggingface", 'Model and tokenizer downloads', 'Re-download (network, licence check)', 'python'),
        @('AMBER', 'nvidia-compute-cache', "$roaming\NVIDIA\ComputeCache", 'CUDA kernel cache used by PyTorch while the GPU job runs', 'Recompiled on first use', 'python'),
        @('AMBER', 'playwright-browsers', "$local\ms-playwright", 'Browser builds for Playwright', 'npx playwright install', ''),
        @('AMBER', 'chrome-cache', "$local\Google\Chrome\User Data\Default\Cache", 'Browser cache; use the browser''s own Clear browsing data while it is closed', 'Refills while browsing', 'chrome'),
        @('AMBER', 'edge-cache', "$local\Microsoft\Edge\User Data\Default\Cache", 'Browser cache; use the browser''s own Clear browsing data while it is closed', 'Refills while browsing', 'msedge'),
        @('AMBER', 'windows-update-cache', 'C:\Windows\SoftwareDistribution\Download', 'Windows Update downloads; the owner manages updates; use Disk Cleanup', 'Windows Update re-downloads', ''),
        @('AMBER', 'windows-temp', 'C:\Windows\Temp', 'System temp; needs administrator rights; use Disk Cleanup', 'None', ''),
        @('AMBER', 'windows-old', 'C:\Windows.old', 'Previous Windows installation; removing it ends rollback; use Disk Cleanup', 'Not rebuildable', ''),
        @('AMBER', 'ocr-candidates', "$ProjectRoot\.cache\ocr-candidates", 'OCR candidate engines and outputs behind the uncommitted OCR results document', 'Re-download and rerun the comparison', ''),
        @('AMBER', 'brain-tumour-cache', "$ProjectRoot\_derived\cache\msd_brain_tumour", 'Preprocessed MSD brain-tumour volumes; no queued job uses it; hours of CPU to rebuild', 'Rebuilt by the trainer', ''),
        @('AMBER', 'node-modules', "$ProjectRoot\node_modules", 'Frontend dependencies used by the build and test steps', 'npm ci', 'node'),
        @('AMBER', 'browser-qa-node-modules', "$ProjectRoot\tools\browser-qa\node_modules", 'Playwright test dependencies', 'npm ci', 'node'),
        @('AMBER', 'blender-venv', "$ProjectRoot\.venv-blender", 'Python environment for the Blender asset pipeline', 'Recreate from requirements', ''),
        @('AMBER', 'publish-snapshot', 'D:\mtwin-publish', 'History-free snapshot checkout pushed on 2026-11-16', 'Rebuild from the snapshot procedure', ''),
        @('RED', 'docker-disk', "$local\Docker\wsl\disk\docker_data.vhdx", 'Docker data disk (containers, volumes, the test database); compaction needs administrator rights and owner approval', 'Not rebuildable (volumes)', 'com.docker.backend'),
        @('RED', 'claude-session', "$temp\claude", 'Live Claude Code session scratch', 'Not applicable', ''),
        @('RED', 'case-d-qa', "$temp\medtwin-ieee-case", 'CASE-D QA stack state', 'Not rebuildable', ''),
        @('RED', 'project-venv', "$ProjectRoot\.venv", 'Training and test environment in use', 'Recreate from lock files (hours)', 'python'),
        @('RED', 'codex-interpreter', "$ProjectRoot\.cache\codex-python312", 'Interpreter copy used by the independent reviewer', 'Copy again', ''),
        @('RED', 'dev-stack', "$ProjectRoot\.cache\dev-stack", 'Development database and object state', 'Not rebuildable', ''),
        @('RED', 'artifacts', "$ProjectRoot\artifacts", 'Evidence, training and development runs', 'Not rebuildable', ''),
        @('RED', 'derived-datasets', "$ProjectRoot\_derived\datasets", 'Prepared datasets and manifests', 'Hours to days', ''),
        @('RED', 'derived-cache', "$ProjectRoot\_derived\cache", 'Trainer caches, including the running pancreas job', 'Hours of CPU', 'python'),
        @('RED', 'git', "$ProjectRoot\.git", 'Repository history', 'Not rebuildable', ''),
        @('RED', 'archives', 'D:\MedTwin_Archives', 'Original dataset archives', 'Not rebuildable', ''),
        @('RED', 'private', 'D:\MedTwin_Private', 'Private material; never listed', 'Not rebuildable', ''),
        @('RED', 'downloads', "$profileDir\Downloads", 'Personal files', 'Not rebuildable', '')
    )
    foreach ($row in $rows) {
        [pscustomobject]@{ class = $row[0]; category = $row[1]; path = $row[2]; reason = $row[3]; rebuild = $row[4]; process = $row[5] }
    }
}

function Get-MedTwinRecycleBin {
    try {
        $shell = New-Object -ComObject Shell.Application
        $items = @($shell.NameSpace(10).Items())
        $total = 0L
        foreach ($item in $items) { $total += [long]$item.Size }
        return [pscustomobject]@{ items = $items.Count; bytes = $total; gib = [math]::Round($total / 1GB, 3); measured = $true }
    }
    catch {
        return [pscustomobject]@{ items = $null; bytes = $null; gib = $null; measured = $false; error = $_.Exception.GetType().Name }
    }
}

function Invoke-MedTwinStorageAudit {
    $started = Get-UtcStamp
    New-Item -ItemType Directory -Force -Path $OutDir | Out-Null
    $drives = @(Get-CimInstance Win32_LogicalDisk -Filter 'DriveType=3' | ForEach-Object {
            [pscustomobject]@{ drive = $_.DeviceID; size_gib = [math]::Round($_.Size / 1GB, 2); free_gib = [math]::Round($_.FreeSpace / 1GB, 2)
                free_percent = [math]::Round(100 * $_.FreeSpace / $_.Size, 1) }
        })
    $running = @(Get-Process | Select-Object -ExpandProperty ProcessName -Unique)
    $candidates = foreach ($row in Get-MedTwinCandidateTable -ProjectRoot $ProjectRoot) {
        $measured = $null
        if ($row.class -ne 'RED' -or $row.category -in @('docker-disk', 'claude-session', 'case-d-qa', 'codex-interpreter', 'dev-stack')) {
            if (Test-Path -LiteralPath $row.path -PathType Leaf) {
                $file = Get-Item -LiteralPath $row.path -Force
                $measured = @{ exists = $true; bytes = $file.Length; files = 1; newest_write_utc = $file.LastWriteTimeUtc.ToString('yyyy-MM-ddTHH:mm:ssZ'); is_reparse_point = $false }
            }
            else {
                $measured = Measure-MedTwinTree -RootPath $row.path -MaxDepth 0 -Hidden $SummarizeOnly
            }
        }
        $exists = Test-Path -LiteralPath $row.path
        [pscustomobject]@{
            class = $row.class; category = $row.category; path = $row.path; exists = $exists
            gib = $(if ($measured -and $measured.ContainsKey('bytes') -and $null -ne $measured.bytes) { [math]::Round($measured.bytes / 1GB, 3) } else { $null })
            bytes = $(if ($measured -and $measured.ContainsKey('bytes')) { $measured.bytes } else { $null })
            files = $(if ($measured -and $measured.ContainsKey('files')) { $measured.files } else { $null })
            newest_write_utc = $(if ($measured -and $measured.ContainsKey('newest_write_utc')) { $measured.newest_write_utc } else { $null })
            owner_process_running = $(if ($row.process) { $running -contains $row.process } else { $null })
            is_reparse_point = $(if ($measured -and $measured.ContainsKey('is_reparse_point')) { $measured.is_reparse_point } else { $null })
            # False when a folder could not be read (for example C:\Windows folders without administrator rights): the size is a floor.
            measurement_complete = $(if ($measured -and $measured.ContainsKey('stats')) { $measured.stats.denied -eq 0 } else { $null })
            reason = $row.reason; rebuild = $row.rebuild
        }
    }
    $candidates | Export-Csv -NoTypeInformation -Encoding UTF8 -Path (Join-Path $OutDir 'candidates.csv')
    $recycle = Get-MedTwinRecycleBin

    $walks = @()
    $allDirectories = New-Object System.Collections.Generic.List[object]
    $allLarge = New-Object System.Collections.Generic.List[object]
    $allReparse = New-Object System.Collections.Generic.List[string]
    if (-not $CandidatesOnly) {
        foreach ($path in $Root) {
            $walk = Measure-MedTwinTree -RootPath $path -MaxDepth $Depth -MinFileBytes ([long]($MinFileMB * 1MB)) -Hidden $SummarizeOnly
            foreach ($row in $walk.directories) { if ($row.depth -le 1 -or $row.bytes -ge $MinDirMB * 1MB) { $allDirectories.Add($row) } }
            foreach ($row in $walk.large_files) { $allLarge.Add($row) }
            foreach ($row in $walk.reparse_points) { $allReparse.Add($row) }
            $walks += [pscustomobject]@{ root = $walk.root; gib = [math]::Round($walk.bytes / 1GB, 2); files = $walk.files; stats = $walk.stats
                denied_examples = @($walk.denied | Select-Object -First 20) }
        }
        $allDirectories | Sort-Object bytes -Descending | Export-Csv -NoTypeInformation -Encoding UTF8 -Path (Join-Path $OutDir 'directories.csv')
        $allLarge | Sort-Object bytes -Descending | Export-Csv -NoTypeInformation -Encoding UTF8 -Path (Join-Path $OutDir 'large-files.csv')
        $allReparse | Set-Content -Encoding UTF8 -Path (Join-Path $OutDir 'reparse-points.txt')
    }
    $byClass = @{}
    foreach ($class in 'GREEN', 'AMBER', 'RED') {
        $sum = 0L
        foreach ($row in @($candidates)) { if ($row.class -eq $class -and $null -ne $row.bytes) { $sum += [long]$row.bytes } }
        $byClass[$class] = [math]::Round($sum / 1GB, 2)
    }
    $summary = [ordered]@{
        schema = 'medtwin.storage-audit.v1'; started_utc = $started; finished_utc = Get-UtcStamp; read_only = $true
        computer_drives = $drives; recycle_bin = $recycle; candidate_gib_by_class = $byClass; walks = $walks
        depth = $Depth; min_dir_mb = $MinDirMB; min_file_mb = $MinFileMB; summarized_without_listing = $SummarizeOnly
        notes = @('Sizes are logical file lengths; compressed, sparse or deduplicated files can use less space.',
            'Reparse points (junctions, symbolic links) are counted but never entered, so nothing is counted twice.',
            'GREEN means disposable and self-rebuilding, not approved: every deletion needs owner approval of exact paths.')
    }
    $summary | ConvertTo-Json -Depth 6 | Set-Content -Encoding UTF8 -Path (Join-Path $OutDir 'summary.json')
    return $summary
}

if ($MyInvocation.InvocationName -ne '.') {
    $null = Invoke-MedTwinStorageAudit
    Write-Output "Storage audit written to $OutDir"
}
