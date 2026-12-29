$ErrorActionPreference = "Stop"
python -m pip install --upgrade pip
python -m pip install pyinstaller
if (Test-Path dist) { Remove-Item -Recurse -Force dist }
if (Test-Path build) { Remove-Item -Recurse -Force build }
pyinstaller --noconfirm --clean --onefile --windowed launcher.py --name launcher_template
Copy-Item "dist/launcher_template.exe" "launcher_template.exe"
pyinstaller --noconfirm --clean --onefile --windowed compiler.py --name Zip2Exe --add-binary "launcher_template.exe;."
Write-Host "Built dist/Zip2Exe.exe"
