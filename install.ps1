# ==============================================================================
# Afterburner: Windows Workspace Engine & CorelDRAW Patch Deployer
# Targets: Inkscape (CorelDRAW Profile) across Windows profile locations
# ==============================================================================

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
Write-Host "  🔥 CorelDRAW to Inkscape Workspace Engine | v2.2 Release" -ForegroundColor DarkYellow
Write-Host "  ─────────────────────────────────────────────────────────────────────────────────────────────" -ForegroundColor DarkGray
Write-Host ""

$PayloadDir = Join-Path -Path $PSScriptRoot -ChildPath "config-payload\inkscape"

if (-not (Test-Path -LiteralPath $PayloadDir -PathType Container)) {
    Write-Host "  ✖ [ ERROR ] Payload directory '$PayloadDir' not found." -ForegroundColor Red
    Write-Host "  ✖ [ ERROR ] Please run this script from the root of the Afterburner folder." -ForegroundColor Red
    Write-Host ""
    exit 1
}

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

function Copy-FilteredDirectory {
    param(
        [Parameter(Mandatory = $true)]
        [string]$SourceDir,
        [Parameter(Mandatory = $true)]
        [string]$DestinationDir
    )

    if (-not (Test-Path -LiteralPath $SourceDir -PathType Container)) {
        return
    }

    New-Item -ItemType Directory -Path $DestinationDir -Force | Out-Null

    $items = @(Get-ChildItem -LiteralPath $SourceDir -Force | Where-Object {
        $_.Name -ine "__pycache__" -and $_.Name -inotlike "*.pyc"
    })
    foreach ($item in $items) {
        if ($null -eq $item) {
            continue
        }
        $destPath = Join-Path -Path $DestinationDir -ChildPath $item.Name
        if ($item.PSIsContainer) {
            Copy-FilteredDirectory -SourceDir $item.FullName -DestinationDir $destPath
        } else {
            Copy-Item -LiteralPath $item.FullName -Destination $destPath -Force
        }
    }
}

function Install-InkscapeProfile {
    param(
        [Parameter(Mandatory = $true)]
        [string]$TargetProfileDir,
        [Parameter(Mandatory = $true)]
        [string]$SourcePayloadDir
    )

    if (-not (Test-Path -LiteralPath $TargetProfileDir -PathType Container)) {
        New-Item -ItemType Directory -Path $TargetProfileDir -Force | Out-Null
    }

    foreach ($subDir in @("keys", "palettes", "extensions")) {
        $targetSubDir = Join-Path -Path $TargetProfileDir -ChildPath $subDir
        New-Item -ItemType Directory -Path $targetSubDir -Force | Out-Null

        $sourceSubDir = Join-Path -Path $SourcePayloadDir -ChildPath $subDir
        if (Test-Path -LiteralPath $sourceSubDir -PathType Container) {
            Copy-FilteredDirectory -SourceDir $sourceSubDir -DestinationDir $targetSubDir
        }
    }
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

Write-Host "  ℹ [ INFO ]  Scanning active Windows environment for Inkscape profiles..." -ForegroundColor Cyan
Write-Host ""

$PatchedPaths = New-Object System.Collections.Generic.List[string]
$DefaultProfile = Join-Path -Path $env:APPDATA -ChildPath "inkscape"

# 1. Honor INKSCAPE_PROFILE_DIR override if set and non-empty
if (-not [string]::IsNullOrWhiteSpace($env:INKSCAPE_PROFILE_DIR)) {
    $overrideProfile = Get-NormalizedProfilePath -Path $env:INKSCAPE_PROFILE_DIR
    if (Test-Path -LiteralPath $overrideProfile -PathType Container) {
        Write-Host "  🔥 [ PATCH ] Found INKSCAPE_PROFILE_DIR profile: $overrideProfile" -ForegroundColor DarkYellow
    } else {
        Write-Host "  ℹ [ INFO ]  INKSCAPE_PROFILE_DIR is set; initializing profile: $overrideProfile" -ForegroundColor Cyan
    }
    Install-InkscapeProfile -TargetProfileDir $overrideProfile -SourcePayloadDir $PayloadDir
    $PatchedPaths.Add($overrideProfile)
    Write-Host "  ✔ [ SUCCESS ] Injected CorelDRAW shortcuts, palettes & extensions." -ForegroundColor Green
    Write-Host ""
}

# 2. Detect existing standard %APPDATA%\inkscape profile
if ((Test-Path -LiteralPath $DefaultProfile -PathType Container) -and (-not (Test-PathInList -Candidate $DefaultProfile -List $PatchedPaths))) {
    $normDefault = Get-NormalizedProfilePath -Path $DefaultProfile
    Write-Host "  🔥 [ PATCH ] Found target Inkscape profile: $normDefault" -ForegroundColor DarkYellow
    Install-InkscapeProfile -TargetProfileDir $normDefault -SourcePayloadDir $PayloadDir
    $PatchedPaths.Add($normDefault)
    Write-Host "  ✔ [ SUCCESS ] Injected CorelDRAW shortcuts, palettes & extensions." -ForegroundColor Green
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
                    Install-InkscapeProfile -TargetProfileDir $storeProfile -SourcePayloadDir $PayloadDir
                    $PatchedPaths.Add($storeProfile)
                    Write-Host "  ✔ [ SUCCESS ] Injected CorelDRAW shortcuts, palettes & extensions." -ForegroundColor Green
                    Write-Host ""
                }
            }
        }
    }
}

# 4. Fallback: create and deploy to default %APPDATA%\inkscape if no profile was found
if ($PatchedPaths.Count -eq 0) {
    $normDefault = Get-NormalizedProfilePath -Path $DefaultProfile
    Write-Host "  ⚠ [ WARN ]  No existing Inkscape profile found. Initializing default: $normDefault" -ForegroundColor Yellow
    Install-InkscapeProfile -TargetProfileDir $normDefault -SourcePayloadDir $PayloadDir
    $PatchedPaths.Add($normDefault)
    Write-Host "  ✔ [ SUCCESS ] Created profile & injected Afterburner v2.2 payload." -ForegroundColor Green
    Write-Host ""
}

Show-RuntimeToolWarnings

Write-Host "  ─────────────────────────────────────────────────────────────────────────────────────────────" -ForegroundColor DarkGray
Write-Host "  🚀 [ COMPLETE ] Afterburner v2.2 injected successfully!" -ForegroundColor Green
if ($PatchedPaths.Count -gt 0) {
    Write-Host "  Patched profile path(s):" -ForegroundColor Cyan
    foreach ($p in $PatchedPaths) {
        Write-Host "    - $p" -ForegroundColor White
    }
}
Write-Host "  👉 Restart Inkscape to activate your CorelDRAW workspace & extensions." -ForegroundColor DarkYellow
Write-Host "  ─────────────────────────────────────────────────────────────────────────────────────────────" -ForegroundColor DarkGray
Write-Host ""
