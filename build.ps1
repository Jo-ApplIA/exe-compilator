$ErrorActionPreference = "Stop"

python -m pip install --upgrade pip pyinstaller pytest
if ($LASTEXITCODE -ne 0) { throw "Impossible d'installer les dependances Python." }

python -m pytest -q
if ($LASTEXITCODE -ne 0) { throw "Les tests ont echoue." }

if (Test-Path "dist") { Remove-Item -Recurse -Force "dist" }
if (Test-Path "build") { Remove-Item -Recurse -Force "build" }
if (Test-Path "launcher_template.exe") { Remove-Item -Force "launcher_template.exe" }

# Run this script from a Visual Studio Developer PowerShell (MSVC x64).
& cl /nologo /O2 /MT /DUNICODE /D_UNICODE launcher.c /link /SUBSYSTEM:WINDOWS shell32.lib user32.lib /OUT:launcher_template.exe
if ($LASTEXITCODE -ne 0) { throw "La compilation du lanceur Windows a echoue." }

python -m PyInstaller --noconfirm --clean --onefile --windowed --name Zip2Exe --version-file version_info.txt --add-binary "launcher_template.exe;." compiler.py
if ($LASTEXITCODE -ne 0) { throw "La creation de Zip2Exe.exe a echoue." }

if (-not (Test-Path "dist/Zip2Exe.exe")) { throw "Zip2Exe.exe est introuvable apres le build." }
Write-Host "Build termine : dist/Zip2Exe.exe"
