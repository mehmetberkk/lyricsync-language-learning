param(
    [string]$Version = "2.1.0",
    [string]$PythonExe = "",
    [switch]$SkipInstaller
)

$ErrorActionPreference = "Stop"

$Root = Split-Path -Parent $PSScriptRoot
$CleanVersion = $Version.TrimStart("v")

if (-not $PythonExe) {
    $venvPy = Join-Path $Root ".venv\Scripts\python.exe"
    if (Test-Path $venvPy) {
        $PythonExe = $venvPy
    } else {
        $PythonExe = "python"
    }
}

Push-Location $Root
try {
    $env:LYRICSYNC_VERSION = $CleanVersion

    Write-Host "==> Building standalone Windows bundle with PyInstaller (v$CleanVersion)..."
    & $PythonExe -m PyInstaller --clean --noconfirm (Join-Path $PSScriptRoot "lyricsync.spec")
    if ($LASTEXITCODE -ne 0) {
        throw "PyInstaller build failed with exit code $LASTEXITCODE"
    }

    $exePath = Join-Path $Root "dist\LyricSync Studio\LyricSync Studio.exe"
    if (-not (Test-Path $exePath)) {
        throw "Expected executable not found at $exePath"
    }

    if ($SkipInstaller) {
        Write-Host "==> SkipInstaller set; standalone bundle ready at: $exePath"
        return
    }

    $isccCandidates = @(
        (Get-Command iscc -ErrorAction SilentlyContinue | Select-Object -ExpandProperty Source -ErrorAction SilentlyContinue),
        "C:\Program Files (x86)\Inno Setup 6\ISCC.exe",
        "C:\Program Files\Inno Setup 6\ISCC.exe",
        (Join-Path $env:LOCALAPPDATA "Programs\Inno Setup 6\ISCC.exe")
    ) | Where-Object { $_ -and (Test-Path $_) }

    $iscc = $isccCandidates | Select-Object -First 1
    if (-not $iscc) {
        throw "Inno Setup 6 (ISCC.exe) not found. Install Inno Setup 6 or run with -SkipInstaller."
    }

    New-Item -ItemType Directory -Force -Path (Join-Path $Root "dist\release") | Out-Null

    Write-Host "==> Compiling Windows installer with Inno Setup ($iscc)..."
    & $iscc "/DMyAppVersion=$CleanVersion" (Join-Path $PSScriptRoot "windows_installer.iss")
    if ($LASTEXITCODE -ne 0) {
        throw "Inno Setup compilation failed with exit code $LASTEXITCODE"
    }

    $installerPath = Join-Path $Root "dist\release\LyricSync-Studio-Setup-v$CleanVersion-Windows.exe"
    if (-not (Test-Path $installerPath)) {
        throw "Expected installer not found at $installerPath"
    }

    $sizeMb = [math]::Round((Get-Item $installerPath).Length / 1MB, 1)
    Write-Host "==> Windows installer ready: $installerPath ($sizeMb MB)"
} finally {
    Pop-Location
}
