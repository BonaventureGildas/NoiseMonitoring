<#
 Construit dist\NoiseMonitoring.exe (client Windows).
 Usage (depuis la racine du projet) :
     .\scripts\build_client.ps1            # un seul .exe
     .\scripts\build_client.ps1 -OneDir    # dossier + zip (repli si l'extraction du .exe echoue)
 Prerequis : Python 3.11 ou 3.12 (64 bits) installe sur Windows. Aucun secret n'est utilise.
#>
param([switch]$OneDir)

$ErrorActionPreference = "Stop"
Set-Location (Split-Path -Parent $PSScriptRoot)

function Invoke-Checked {
    param([string]$Exe, [string[]]$Arguments)
    & $Exe @Arguments
    if ($LASTEXITCODE -ne 0) { throw "Echec : $Exe $($Arguments -join ' ') (code $LASTEXITCODE)" }
}

$venv = ".venv-build"
if (-not (Test-Path "$venv\Scripts\python.exe")) {
    Write-Host "Creation de l'environnement de build ($venv)..."
    Invoke-Checked "python" @("-m", "venv", $venv)
}
$py = "$venv\Scripts\python.exe"
Invoke-Checked $py @("-m", "pip", "install", "--upgrade", "pip")
Invoke-Checked $py @("-m", "pip", "install", "-r", "requirements-build.txt")

Remove-Item -Recurse -Force build, dist -ErrorAction SilentlyContinue

$mode = if ($OneDir) { "--onedir" } else { "--onefile" }
$args = @(
    "-m", "PyInstaller", "--noconfirm", "--clean", $mode, "--console", "--noupx",
    "--name", "NoiseMonitoring",
    "--paths", ".",
    "--collect-all", "_sounddevice_data",
    "--collect-all", "vosk",
    "--exclude-module", "cassandra",
    "--exclude-module", "fastapi",
    "--exclude-module", "uvicorn",
    "--exclude-module", "dotenv",
    "--exclude-module", "pytest",
    "--exclude-module", "tkinter",
    "scripts\noise_client.py"
)
Invoke-Checked $py $args

if ($OneDir) {
    $exe = "dist\NoiseMonitoring\NoiseMonitoring.exe"
} else {
    $exe = "dist\NoiseMonitoring.exe"
}
if (-not (Test-Path $exe)) { throw "Executable introuvable : $exe" }

Write-Host "Auto-test de l'executable..."
Invoke-Checked $exe @("--selftest")

if ($OneDir) {
    Compress-Archive -Path "dist\NoiseMonitoring\*" -DestinationPath "dist\NoiseMonitoring-windows.zip" -Force
    $hashTarget = "dist\NoiseMonitoring-windows.zip"
} else {
    $hashTarget = $exe
}
$hash = (Get-FileHash $hashTarget -Algorithm SHA256).Hash.ToLower()
$name = Split-Path $hashTarget -Leaf
Set-Content -Path "$hashTarget.sha256" -Value "$hash  $name" -Encoding ascii
Write-Host ""
Write-Host "OK : $hashTarget"
Write-Host "SHA-256 : $hash"
