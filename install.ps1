# resolve-kit installer: deploy Workspace menu scripts for DaVinci Resolve (free).
# Re-runnable. Run from anywhere:  powershell -ExecutionPolicy Bypass -File install.ps1

$ErrorActionPreference = 'Stop'
$SuiteRoot = Split-Path -Parent $MyInvocation.MyCommand.Path
$Edit = Join-Path $env:APPDATA 'Blackmagic Design\DaVinci Resolve\Support\Fusion\Scripts\Edit'

Write-Host '=============================================='
Write-Host '  resolve-kit installer'
Write-Host '=============================================='

if (-not (Test-Path (Join-Path $SuiteRoot 'lib\resolve_api.py'))) {
    throw "Suite files missing next to install.ps1 ($SuiteRoot)"
}

New-Item -ItemType Directory -Path $Edit -Force | Out-Null
$count = 0
Get-ChildItem (Join-Path $SuiteRoot 'scripts') -Filter 'kit_*.py' | ForEach-Object {
    Copy-Item $_.FullName (Join-Path $Edit $_.Name) -Force
    Write-Host "  installed $($_.Name)"
    $count++
}
Set-Content -Path (Join-Path $Edit '_resolve_kit_root.txt') -Value $SuiteRoot -Encoding UTF8

$configPath = Join-Path $SuiteRoot 'config.json'
if (-not (Test-Path $configPath)) { Write-Host "  WARN config.json not found at $configPath" -ForegroundColor Yellow }
$py = ''
if (Test-Path $configPath) {
    try {
        $cfg = Get-Content -Raw -Path $configPath | ConvertFrom-Json
        if ($cfg.resolve -and $cfg.resolve.python_exe) { $py = [string]$cfg.resolve.python_exe }
    } catch { Write-Host "  WARN could not parse config.json: $_" -ForegroundColor Yellow }
}
if (-not $py) { $py = 'python' }
if ($py -eq 'python') {
    $ff = Get-Command python -ErrorAction SilentlyContinue
    if (-not $ff) { Write-Host '  WARN python not on PATH (set resolve.python_exe in config.json)' -ForegroundColor Yellow }
} elseif (-not (Test-Path $py)) { Write-Host "  WARN python not found at $py (check config.json)" -ForegroundColor Yellow }
$ff = Get-Command ffmpeg -ErrorAction SilentlyContinue
if (-not $ff) { Write-Host '  WARN ffmpeg not on PATH' -ForegroundColor Yellow }

($edit = $Edit) | Out-Null
Write-Host ''
Write-Host "$count script(s) deployed to:"
Write-Host "  $Edit"
Write-Host 'Restart DaVinci Resolve if it is open to refresh Workspace > Scripts.'
Write-Host ''
Write-Host 'Note: CLI scripts cannot connect to Resolve from outside on Resolve free (Studio-only API).'
Write-Host '      Use the kit_* scripts inside Resolve (Workspace > Scripts) or the standalone CLI'
Write-Host '      tools (python cli\...) and import the generated EDL/SRT files via Resolve''s UI.'
