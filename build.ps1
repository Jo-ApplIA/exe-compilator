$ErrorActionPreference = "Stop"
python -m pip install --upgrade pip
python -m pip install pyinstaller
if (Test-Path dist) { Remove-Item -Recurse -Force dist }
if (Test-Path build) { Remove-Item -Recurse -Force build }
if (Test-Path launcher_template.exe) { Remove-Item -Force launcher_template.exe }

# Requires a Visual Studio Developer PowerShell / MSVC environment.
cl /nologo /O2 /DUNICODE /D_UNICODE launcher.c /link /SUBSYSTEM:WINDOWS /OUT:launcher_template.exe
pyinstaller --noconfirm --clean --onefile --windowed compiler.py --name Zip2Exe --add-binary "launcher_template.exe;."
Write-Host "Built dist/Zip2Exe.exe"
