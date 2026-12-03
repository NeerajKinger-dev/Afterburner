# ==============================================================================
# Afterburner: Windows Inkscape Workspace Engine & Add-on Deployer
# Targets: Inkscape across Windows profile locations
# ==============================================================================

param(
    [switch]$Uninstall
)

$ErrorActionPreference = "Stop"

try {
    [Console]::OutputEncoding = [System.Text.Encoding]::UTF8
} catch {
    # Ignore if stdout is redirected or host does not support OutputEncoding
}

try {
    Clear-Host
} catch {
    # Ignore in non-interactive hosts
}

Write-Host "  █████╗ ███████╗████████╗███████╗██████╗ ██████╗ ██╗   ██╗██████╗ ███╗   ██╗███████╗██████╗ " -ForegroundColor Red
Write-Host " ██╔══██╗██╔════╝╚══██╔══╝██╔════╝██╔══██╗██╔══██╗██║   ██║██╔══██╗████╗  ██║██╔════╝██╔══██╗" -ForegroundColor Red
Write-Host " ███████║█████╗     ██║   █████╗  ██████╔╝██████╔╝██║   ██║██████╔╝██╔██╗ ██║█████╗  ██████╔╝" -ForegroundColor Red
Write-Host " ██╔══██║██╔══╝     ██║   ██╔══╝  ██╔══██╗██╔══██╗██║   ██║██╔══██╗██║╚██╗██║██╔══╝  ██╔══██╗" -ForegroundColor Red
Write-Host " ██║  ██║██║        ██║   ███████╗██║  ██║██████╔╝╚██████╔╝██║  ██║██║ ╚████║███████╗██║  ██║" -ForegroundColor Red
Write-Host " ╚═╝  ╚═╝╚═╝        ╚═╝   ╚══════╝╚═╝  ╚═╝╚═════╝  ╚═════╝ ╚═╝  ╚═╝╚═╝  ╚═══╝╚══════╝╚═╝  ╚═╝" -ForegroundColor Red
Write-Host ""
Write-Host "  🔥 Inkscape workspace add-on | v2.4" -ForegroundColor DarkYellow
Write-Host "  ─────────────────────────────────────────────────────────────────────────────────────────────" -ForegroundColor DarkGray
Write-Host ""

$PayloadDir = Join-Path -Path $PSScriptRoot -ChildPath "config-payload\inkscape"
$ManifestFileName = "afterburner-manifest.txt"
$ManifestHeader = "# Afterburner install manifest v1"
$BackupRootDirName = "afterburner-backup"

# Legacy filenames from earlier Afterburner releases removed on upgrade/uninstall
$LegacyRelFiles = @(
    "palettes/CorelDRAW.gpl",
    "extensions/export_corel_interop.py",
    "extensions/export_corel_interop.inx"
)

# Current and legacy payload paths checked during uninstall leftover sweep
$UninstallSweepFiles = @(
    "palettes/classic-swatches.gpl",
    "palettes/CorelDRAW.gpl",
    "extensions/export_pdf_eps.py",
    "extensions/export_pdf_eps.inx",
    "extensions/export_corel_interop.py",
    "extensions/export_corel_interop.inx"
)

function Get-NormalizedProfilePath {
    param(
        [Parameter(Mandatory = $true)]
        [string]$Path
    )
    $trimmed = $Path.Trim()
    if ($trimmed.Length -gt 3) {
        $trimmed = $trimmed.TrimEnd('\', '/')
    }
    return $trimmed
}

function Test-PathInList {
    param(
        [Parameter(Mandatory = $true)]
        [string]$Candidate,
        [System.Collections.Generic.List[string]]$List
    )
    $normCandidate = Get-NormalizedProfilePath -Path $Candidate
    foreach ($item in $List) {
        if ((Get-NormalizedProfilePath -Path $item) -ieq $normCandidate) {
            return $true
        }
    }
    return $false
}

function Test-SafeRelativePath {
    param(
        [string]$RelativePath
    )
    if ([string]::IsNullOrWhiteSpace($RelativePath)) {
        return $false
    }
    if ($RelativePath.StartsWith("/") -or $RelativePath.StartsWith("\")) {
        return $false
    }
    if ([System.IO.Path]::IsPathRooted($RelativePath)) {
        return $false
    }
    $segments = $RelativePath -split '[/\\]'
    foreach ($seg in $segments) {
        if ($seg -eq "." -or $seg -eq ".." -or $seg.Contains(":")) {
            return $false
        }
    }
    return $true
}

function Convert-RelPathToLocal {
    param(
        [Parameter(Mandatory = $true)]
        [string]$BaseDir,
        [Parameter(Mandatory = $true)]
        [string]$RelativePath
    )
    $nativeRel = $RelativePath -replace '/', [System.IO.Path]::DirectorySeparatorChar
    return (Join-Path -Path $BaseDir -ChildPath $nativeRel)
}

function Add-PayloadFilesRecursive {
    param(
        [Parameter(Mandatory = $true)]
        [string]$BaseDir,
        [Parameter(Mandatory = $true)]
        [string]$RelPrefix,
        [Parameter(Mandatory = $true)]
        [AllowEmptyCollection()]
        [System.Collections.Generic.List[string]]$Collector
    )
    $srcDir = Convert-RelPathToLocal -BaseDir $BaseDir -RelativePath $RelPrefix
    if (-not (Test-Path -LiteralPath $srcDir -PathType Container)) {
        return
    }
    $items = @(Get-ChildItem -LiteralPath $srcDir -Force | Where-Object {
        $_.Name -ine "__pycache__" -and $_.Name -inotlike "*.pyc"
    } | Sort-Object -Property Name)
    foreach ($item in $items) {
        if ($null -eq $item) {
            continue
        }
        $relPath = "$RelPrefix/$($item.Name)"
        if ($item.PSIsContainer) {
            Add-PayloadFilesRecursive -BaseDir $BaseDir -RelPrefix $relPath -Collector $Collector
        } else {
            $Collector.Add($relPath)
        }
    }
}

function Read-AfterburnerManifest {
    param(
        [Parameter(Mandatory = $true)]
        [string]$ManifestPath
    )
    $entries = New-Object System.Collections.Generic.List[PSCustomObject]
    if (-not (Test-Path -LiteralPath $ManifestPath -PathType Leaf)) {
        return ,$entries
    }
    $lines = [System.IO.File]::ReadAllLines($ManifestPath, [System.Text.Encoding]::UTF8)
    foreach ($rawLine in $lines) {
        $line = $rawLine.TrimEnd("`r")
        if ([string]::IsNullOrEmpty($line) -or $line.StartsWith("#")) {
            continue
        }
        $parts = $line -split '\|', 3
        if ($parts.Length -eq 3 -and $parts[0] -eq "FILE" -and (-not [string]::IsNullOrEmpty($parts[1]))) {
            $entries.Add([PSCustomObject]@{
                RelPath       = $parts[1]
                BackupRelPath = $parts[2]
            })
        }
    }
    return ,$entries
}

function Test-ManifestHasRelPath {
    param(
        [Parameter(Mandatory = $true)]
        [AllowEmptyCollection()]
        [System.Collections.Generic.List[PSCustomObject]]$Entries,
        [Parameter(Mandatory = $true)]
        [string]$RelPath
    )
    foreach ($entry in $Entries) {
        if ($entry.RelPath -ieq $RelPath) {
            return $true
        }
    }
    return $false
}

function Write-AfterburnerManifest {
    param(
        [Parameter(Mandatory = $true)]
        [string]$ManifestPath,
        [Parameter(Mandatory = $true)]
        [AllowEmptyCollection()]
        [System.Collections.Generic.List[PSCustomObject]]$Entries
    )
    $lines = New-Object System.Collections.Generic.List[string]
    $lines.Add($ManifestHeader)
    foreach ($entry in $Entries) {
        $lines.Add("FILE|$($entry.RelPath)|$($entry.BackupRelPath)")
    }
    $content = ($lines -join "`n") + "`n"
    $tmpPath = "$ManifestPath.tmp.$PID"
    $utf8NoBom = New-Object System.Text.UTF8Encoding($false)
    [System.IO.File]::WriteAllText($tmpPath, $content, $utf8NoBom)
    Move-Item -LiteralPath $tmpPath -Destination $ManifestPath -Force
}

function Remove-EmptyParentDirectories {
    param(
        [Parameter(Mandatory = $true)]
        [string]$DirectoryPath,
        [Parameter(Mandatory = $true)]
        [string]$StopRoot
    )
    $current = Get-NormalizedProfilePath -Path $DirectoryPath
    $root = Get-NormalizedProfilePath -Path $StopRoot
    $sep = [System.IO.Path]::DirectorySeparatorChar
    $rootPrefix = "$root$sep"

    while ((-not [string]::IsNullOrWhiteSpace($current)) -and ($current -ine $root)) {
        if (-not $current.StartsWith($rootPrefix, [System.StringComparison]::OrdinalIgnoreCase)) {
            break
        }
        if (-not (Test-Path -LiteralPath $current -PathType Container)) {
            break
        }
        $children = @(Get-ChildItem -LiteralPath $current -Force -ErrorAction SilentlyContinue)
        if ($children.Count -gt 0) {
            break
        }
        try {
            Remove-Item -LiteralPath $current -Force
        } catch {
            break
        }
        $current = Split-Path -Path $current -Parent
        if ([string]::IsNullOrWhiteSpace($current)) {
            break
        }
        $current = Get-NormalizedProfilePath -Path $current
    }
}

function Install-InkscapeProfile {
    param(
        [Parameter(Mandatory = $true)]
        [string]$TargetProfileDir,
        [Parameter(Mandatory = $true)]
        [string]$SourcePayloadDir,
        [Parameter(Mandatory = $true)]
        [AllowEmptyCollection()]
        [System.Collections.Generic.List[string]]$BackupDirs
    )

    $normTarget = Get-NormalizedProfilePath -Path $TargetProfileDir
    $manifestPath = Join-Path -Path $normTarget -ChildPath $ManifestFileName
    $timestamp = Get-Date -Format "yyyyMMdd-HHmmss"
    $backupRelRoot = "$BackupRootDirName/$timestamp"
    $backupAbsRoot = Convert-RelPathToLocal -BaseDir $normTarget -RelativePath $backupRelRoot
    $backedUpCount = 0

    # Collect payload relative file paths (skipping __pycache__ and *.pyc)
    $payloadFiles = New-Object System.Collections.Generic.List[string]
    foreach ($subDir in @("keys", "palettes", "extensions")) {
        Add-PayloadFilesRecursive -BaseDir $SourcePayloadDir -RelPrefix $subDir -Collector $payloadFiles
    }

    # Load any existing manifest so re-running install keeps original backup records
    $manifestEntries = Read-AfterburnerManifest -ManifestPath $manifestPath

    # Phase 1: Backup pre-existing files before copying anything
    foreach ($relPath in $payloadFiles) {
        if (Test-ManifestHasRelPath -Entries $manifestEntries -RelPath $relPath) {
            continue
        }
        $dstFile = Convert-RelPathToLocal -BaseDir $normTarget -RelativePath $relPath
        if (Test-Path -LiteralPath $dstFile -PathType Leaf) {
            $backupRel = "$backupRelRoot/$relPath"
            $backupFile = Convert-RelPathToLocal -BaseDir $normTarget -RelativePath $backupRel
            $backupParent = Split-Path -Path $backupFile -Parent
            New-Item -ItemType Directory -Path $backupParent -Force | Out-Null
            Copy-Item -LiteralPath $dstFile -Destination $backupFile -Force
            $manifestEntries.Add([PSCustomObject]@{
                RelPath       = $relPath
                BackupRelPath = $backupRel
            })
            $backedUpCount++
        } else {
            $manifestEntries.Add([PSCustomObject]@{
                RelPath       = $relPath
                BackupRelPath = ""
            })
        }
    }

    if ($backedUpCount -gt 0) {
        $BackupDirs.Add($backupAbsRoot)
        Write-Host "  ℹ [ INFO ]  Backed up $backedUpCount pre-existing file(s) to: $backupAbsRoot" -ForegroundColor Cyan
    }

    # Phase 2: Create profile subdirectories and copy payload files
    if (-not (Test-Path -LiteralPath $normTarget -PathType Container)) {
        New-Item -ItemType Directory -Path $normTarget -Force | Out-Null
    }
    foreach ($subDir in @("keys", "palettes", "extensions")) {
        $targetSubDir = Join-Path -Path $normTarget -ChildPath $subDir
        New-Item -ItemType Directory -Path $targetSubDir -Force | Out-Null
    }
    foreach ($relPath in $payloadFiles) {
        $srcFile = Convert-RelPathToLocal -BaseDir $SourcePayloadDir -RelativePath $relPath
        $dstFile = Convert-RelPathToLocal -BaseDir $normTarget -RelativePath $relPath
        $dstParent = Split-Path -Path $dstFile -Parent
        if (-not (Test-Path -LiteralPath $dstParent -PathType Container)) {
            New-Item -ItemType Directory -Path $dstParent -Force | Out-Null
        }
        Copy-Item -LiteralPath $srcFile -Destination $dstFile -Force
    }

    # Phase 2b: Clean up legacy filenames from earlier Afterburner releases
    foreach ($legacyRel in $LegacyRelFiles) {
        $legacyFile = Convert-RelPathToLocal -BaseDir $normTarget -RelativePath $legacyRel
        if (Test-Path -LiteralPath $legacyFile -PathType Leaf) {
            Remove-Item -LiteralPath $legacyFile -Force
        }
    }

    $filteredEntries = New-Object System.Collections.Generic.List[PSCustomObject]
    foreach ($entry in $manifestEntries) {
        $isLegacy = $false
        foreach ($legacyRel in $LegacyRelFiles) {
            if ($entry.RelPath -ieq $legacyRel) {
                $isLegacy = $true
                break
            }
        }
        if ($isLegacy -and [string]::IsNullOrEmpty($entry.BackupRelPath)) {
            continue
        }
        $filteredEntries.Add($entry)
    }

    # Phase 3: Write manifest
    Write-AfterburnerManifest -ManifestPath $manifestPath -Entries $filteredEntries
}

function Uninstall-InkscapeProfile {
    param(
        [Parameter(Mandatory = $true)]
        [string]$TargetProfileDir,
        [Parameter(Mandatory = $true)]
        [AllowEmptyCollection()]
        [System.Collections.Generic.List[string]]$PreservedBackupRoots
    )

    $normTarget = Get-NormalizedProfilePath -Path $TargetProfileDir
    $manifestPath = Join-Path -Path $normTarget -ChildPath $ManifestFileName
    if (-not (Test-Path -LiteralPath $manifestPath -PathType Leaf)) {
        return $false
    }

    Write-Host "  🔥 [ PATCH ] Found Afterburner manifest: $manifestPath" -ForegroundColor DarkYellow

    $entries = Read-AfterburnerManifest -ManifestPath $manifestPath
    $restoredCount = 0
    $removedCount = 0
    $restoredRelPaths = New-Object System.Collections.Generic.List[string]

    foreach ($entry in $entries) {
        $relPath = $entry.RelPath
        $backupRel = $entry.BackupRelPath

        if (-not (Test-SafeRelativePath -RelativePath $relPath)) {
            Write-Host "  ⚠ [ WARN ]  Skipping unsafe manifest path: $relPath" -ForegroundColor Yellow
            continue
        }

        $dstFile = Convert-RelPathToLocal -BaseDir $normTarget -RelativePath $relPath

        if (-not [string]::IsNullOrEmpty($backupRel)) {
            if (-not (Test-SafeRelativePath -RelativePath $backupRel)) {
                Write-Host "  ⚠ [ WARN ]  Skipping unsafe backup path for '$relPath': $backupRel" -ForegroundColor Yellow
                continue
            }
            $backupFile = Convert-RelPathToLocal -BaseDir $normTarget -RelativePath $backupRel
            if (Test-Path -LiteralPath $backupFile -PathType Leaf) {
                $dstParent = Split-Path -Path $dstFile -Parent
                if (-not (Test-Path -LiteralPath $dstParent -PathType Container)) {
                    New-Item -ItemType Directory -Path $dstParent -Force | Out-Null
                }
                Copy-Item -LiteralPath $backupFile -Destination $dstFile -Force
                $restoredCount++
                $restoredRelPaths.Add($relPath)
            } else {
                Write-Host "  ⚠ [ WARN ]  Backup file missing for '$relPath': $backupFile" -ForegroundColor Yellow
                if (Test-Path -LiteralPath $dstFile -PathType Leaf) {
                    Remove-Item -LiteralPath $dstFile -Force
                    $removedCount++
                    Remove-EmptyParentDirectories -DirectoryPath (Split-Path -Path $dstFile -Parent) -StopRoot $normTarget
                }
            }
        } else {
            if (Test-Path -LiteralPath $dstFile -PathType Leaf) {
                Remove-Item -LiteralPath $dstFile -Force
                $removedCount++
                Remove-EmptyParentDirectories -DirectoryPath (Split-Path -Path $dstFile -Parent) -StopRoot $normTarget
            }
        }
    }

    # Leftover sweep for current and legacy Afterburner payload files not restored from backup
    foreach ($sweepRel in $UninstallSweepFiles) {
        $wasRestored = $false
        foreach ($rPath in $restoredRelPaths) {
            if ($rPath -ieq $sweepRel) {
                $wasRestored = $true
                break
            }
        }
        if ($wasRestored) {
            continue
        }
        $sweepFile = Convert-RelPathToLocal -BaseDir $normTarget -RelativePath $sweepRel
        if (Test-Path -LiteralPath $sweepFile -PathType Leaf) {
            Remove-Item -LiteralPath $sweepFile -Force
            $removedCount++
            Remove-EmptyParentDirectories -DirectoryPath (Split-Path -Path $sweepFile -Parent) -StopRoot $normTarget
        }
    }

    Remove-Item -LiteralPath $manifestPath -Force

    Write-Host "  ✔ [ SUCCESS ] Restored $restoredCount original file(s) and removed $removedCount Afterburner file(s)." -ForegroundColor Green

    $backupRootPath = Join-Path -Path $normTarget -ChildPath $BackupRootDirName
    if (Test-Path -LiteralPath $backupRootPath -PathType Container) {
        Write-Host "  ℹ [ INFO ]  Backup directory preserved at: $backupRootPath" -ForegroundColor Cyan
        $PreservedBackupRoots.Add($backupRootPath)
    }
    Write-Host ""

    return $true
}

function Test-ToolAvailable {
    param(
        [Parameter(Mandatory = $true)]
        [string[]]$Names
    )
    foreach ($name in $Names) {
        if (Get-Command -Name $name -ErrorAction SilentlyContinue) {
            return $true
        }
    }
    return $false
}

function Show-RuntimeToolWarnings {
    $missingAny = $false

    if (-not (Test-ToolAvailable -Names @("inkscape"))) {
        Write-Host "  ⚠ [ WARN ]  Inkscape not found on PATH (Inkscape >= 1.2 is required for PDF export): install via Microsoft Store, 'winget install Inkscape.Inkscape', or inkscape.org." -ForegroundColor Yellow
        $missingAny = $true
    }

    if (-not (Test-ToolAvailable -Names @("cdr2xhtml", "soffice"))) {
        Write-Host "  ⚠ [ WARN ]  Optional .cdr importer backend not found (soffice or cdr2xhtml): install LibreOffice via 'winget install TheDocumentFoundation.LibreOffice' or libreoffice.org." -ForegroundColor Yellow
        $missingAny = $true
    }

    if (-not (Test-ToolAvailable -Names @("pdftocairo", "pdf2svg"))) {
        Write-Host "  ⚠ [ WARN ]  Optional PDF-to-SVG tool not found (pdftocairo or pdf2svg; Inkscape's own PDF import is used if neither): install Poppler via 'winget install oschwartz10612.Poppler' or 'choco install poppler'." -ForegroundColor Yellow
        $missingAny = $true
    }

    if (-not (Test-ToolAvailable -Names @("qpdf", "pdfunite"))) {
        Write-Host "  ⚠ [ WARN ]  Optional multi-page PDF merge tool not found (pypdf/qpdf/pdfunite; Inkscape's native multi-page export is used otherwise): install via 'winget install QPDF.QPDF' or 'pip install pypdf'." -ForegroundColor Yellow
        $missingAny = $true
    }

    if ($missingAny) {
        Write-Host ""
    }
}

$DefaultProfile = if (-not [string]::IsNullOrWhiteSpace($env:APPDATA)) {
    Join-Path -Path $env:APPDATA -ChildPath "inkscape"
} else {
    ""
}

if ($Uninstall) {
    Write-Host "  ℹ [ INFO ]  Scanning active Windows environment for Afterburner installation manifests..." -ForegroundColor Cyan
    Write-Host ""

    $UninstalledPaths = New-Object System.Collections.Generic.List[string]
    $PreservedBackupRoots = New-Object System.Collections.Generic.List[string]

    # 1. Check INKSCAPE_PROFILE_DIR override first (never create directories)
    if (-not [string]::IsNullOrWhiteSpace($env:INKSCAPE_PROFILE_DIR)) {
        $overrideProfile = Get-NormalizedProfilePath -Path $env:INKSCAPE_PROFILE_DIR
        if (Uninstall-InkscapeProfile -TargetProfileDir $overrideProfile -PreservedBackupRoots $PreservedBackupRoots) {
            $UninstalledPaths.Add($overrideProfile)
        }
    }

    # 2. Check standard %APPDATA%\inkscape profile
    if ((-not [string]::IsNullOrWhiteSpace($DefaultProfile)) -and (-not (Test-PathInList -Candidate $DefaultProfile -List $UninstalledPaths))) {
        $normDefault = Get-NormalizedProfilePath -Path $DefaultProfile
        if (Uninstall-InkscapeProfile -TargetProfileDir $normDefault -PreservedBackupRoots $PreservedBackupRoots) {
            $UninstalledPaths.Add($normDefault)
        }
    }

    # 3. Check Microsoft Store Inkscape package profile(s)
    if (-not [string]::IsNullOrWhiteSpace($env:LOCALAPPDATA)) {
        $packagesRoot = Join-Path -Path $env:LOCALAPPDATA -ChildPath "Packages"
        if (Test-Path -LiteralPath $packagesRoot -PathType Container) {
            $storePackages = @(Get-ChildItem -LiteralPath $packagesRoot -Filter "*Inkscape*" -Directory -ErrorAction SilentlyContinue)
            foreach ($pkg in $storePackages) {
                if ($null -ne $pkg) {
                    $storeProfile = Get-NormalizedProfilePath -Path (Join-Path -Path $pkg.FullName -ChildPath "LocalCache\Roaming\inkscape")
                    if (-not (Test-PathInList -Candidate $storeProfile -List $UninstalledPaths)) {
                        if (Uninstall-InkscapeProfile -TargetProfileDir $storeProfile -PreservedBackupRoots $PreservedBackupRoots) {
                            $UninstalledPaths.Add($storeProfile)
                        }
                    }
                }
            }
        }
    }

    Write-Host "  ─────────────────────────────────────────────────────────────────────────────────────────────" -ForegroundColor DarkGray
    if ($UninstalledPaths.Count -eq 0) {
        Write-Host "  ℹ [ UNINSTALL ] No Afterburner installation manifest found; nothing to uninstall." -ForegroundColor Cyan
    } else {
        Write-Host "  ✔ [ UNINSTALL COMPLETE ] Afterburner removed successfully." -ForegroundColor Green
        Write-Host "  Uninstalled from profile path(s):" -ForegroundColor Cyan
        foreach ($p in $UninstalledPaths) {
            Write-Host "    - $p" -ForegroundColor White
        }
        if ($PreservedBackupRoots.Count -gt 0) {
            Write-Host "  Backup directory preserved at:" -ForegroundColor Cyan
            foreach ($b in $PreservedBackupRoots) {
                Write-Host "    - $b" -ForegroundColor White
            }
        }
        Write-Host "  👉 Restart Inkscape to apply changes." -ForegroundColor DarkYellow
    }
    Write-Host "  ─────────────────────────────────────────────────────────────────────────────────────────────" -ForegroundColor DarkGray
    Write-Host ""
    exit 0
}

if (-not (Test-Path -LiteralPath $PayloadDir -PathType Container)) {
    Write-Host "  ✖ [ ERROR ] Payload directory '$PayloadDir' not found." -ForegroundColor Red
    Write-Host "  ✖ [ ERROR ] Please run this script from the root of the Afterburner folder." -ForegroundColor Red
    Write-Host ""
    exit 1
}

Write-Host "  ℹ [ INFO ]  Scanning active Windows environment for Inkscape profiles..." -ForegroundColor Cyan
Write-Host ""

$PatchedPaths = New-Object System.Collections.Generic.List[string]
$BackupDirs = New-Object System.Collections.Generic.List[string]

# 1. Honor INKSCAPE_PROFILE_DIR override if set and non-empty
if (-not [string]::IsNullOrWhiteSpace($env:INKSCAPE_PROFILE_DIR)) {
    $overrideProfile = Get-NormalizedProfilePath -Path $env:INKSCAPE_PROFILE_DIR
    if (Test-Path -LiteralPath $overrideProfile -PathType Container) {
        Write-Host "  🔥 [ PATCH ] Found INKSCAPE_PROFILE_DIR profile: $overrideProfile" -ForegroundColor DarkYellow
    } else {
        Write-Host "  ℹ [ INFO ]  INKSCAPE_PROFILE_DIR is set; initializing profile: $overrideProfile" -ForegroundColor Cyan
    }
    Install-InkscapeProfile -TargetProfileDir $overrideProfile -SourcePayloadDir $PayloadDir -BackupDirs $BackupDirs
    $PatchedPaths.Add($overrideProfile)
    Write-Host "  ✔ [ SUCCESS ] Injected shortcuts, palettes & extensions." -ForegroundColor Green
    Write-Host ""
}

# 2. Detect existing standard %APPDATA%\inkscape profile
if ((-not [string]::IsNullOrWhiteSpace($DefaultProfile)) -and (Test-Path -LiteralPath $DefaultProfile -PathType Container) -and (-not (Test-PathInList -Candidate $DefaultProfile -List $PatchedPaths))) {
    $normDefault = Get-NormalizedProfilePath -Path $DefaultProfile
    Write-Host "  🔥 [ PATCH ] Found target Inkscape profile: $normDefault" -ForegroundColor DarkYellow
    Install-InkscapeProfile -TargetProfileDir $normDefault -SourcePayloadDir $PayloadDir -BackupDirs $BackupDirs
    $PatchedPaths.Add($normDefault)
    Write-Host "  ✔ [ SUCCESS ] Injected shortcuts, palettes & extensions." -ForegroundColor Green
    Write-Host ""
}

# 3. Detect Microsoft Store Inkscape package profile(s)
if (-not [string]::IsNullOrWhiteSpace($env:LOCALAPPDATA)) {
    $packagesRoot = Join-Path -Path $env:LOCALAPPDATA -ChildPath "Packages"
    if (Test-Path -LiteralPath $packagesRoot -PathType Container) {
        $storePackages = @(Get-ChildItem -LiteralPath $packagesRoot -Filter "*Inkscape*" -Directory -ErrorAction SilentlyContinue)
        foreach ($pkg in $storePackages) {
            if ($null -ne $pkg) {
                $storeProfile = Get-NormalizedProfilePath -Path (Join-Path -Path $pkg.FullName -ChildPath "LocalCache\Roaming\inkscape")
                if (-not (Test-PathInList -Candidate $storeProfile -List $PatchedPaths)) {
                    Write-Host "  🔥 [ PATCH ] Found Microsoft Store Inkscape profile: $storeProfile" -ForegroundColor DarkYellow
                    Install-InkscapeProfile -TargetProfileDir $storeProfile -SourcePayloadDir $PayloadDir -BackupDirs $BackupDirs
                    $PatchedPaths.Add($storeProfile)
                    Write-Host "  ✔ [ SUCCESS ] Injected shortcuts, palettes & extensions." -ForegroundColor Green
                    Write-Host ""
                }
            }
        }
    }
}

# 4. Fallback: create and deploy to default %APPDATA%\inkscape if no profile was found
if ($PatchedPaths.Count -eq 0 -and (-not [string]::IsNullOrWhiteSpace($DefaultProfile))) {
    $normDefault = Get-NormalizedProfilePath -Path $DefaultProfile
    Write-Host "  ⚠ [ WARN ]  No existing Inkscape profile found. Initializing default: $normDefault" -ForegroundColor Yellow
    Install-InkscapeProfile -TargetProfileDir $normDefault -SourcePayloadDir $PayloadDir -BackupDirs $BackupDirs
    $PatchedPaths.Add($normDefault)
    Write-Host "  ✔ [ SUCCESS ] Created profile & injected Afterburner v2.4 payload." -ForegroundColor Green
    Write-Host ""
}

Show-RuntimeToolWarnings

Write-Host "  ─────────────────────────────────────────────────────────────────────────────────────────────" -ForegroundColor DarkGray
Write-Host "  🚀 [ COMPLETE ] Afterburner v2.4 injected successfully!" -ForegroundColor Green
if ($PatchedPaths.Count -gt 0) {
    Write-Host "  Patched profile path(s):" -ForegroundColor Cyan
    foreach ($p in $PatchedPaths) {
        Write-Host "    - $p" -ForegroundColor White
    }
}
if ($BackupDirs.Count -gt 0) {
    Write-Host "  Backup location(s):" -ForegroundColor Cyan
    foreach ($b in $BackupDirs) {
        Write-Host "    - $b" -ForegroundColor White
    }
}
Write-Host "  To uninstall and restore backups: .\install.ps1 -Uninstall" -ForegroundColor Cyan
Write-Host "  👉 Restart Inkscape to activate your Afterburner shortcuts and extensions." -ForegroundColor DarkYellow
Write-Host "  ─────────────────────────────────────────────────────────────────────────────────────────────" -ForegroundColor DarkGray
Write-Host ""
