$ErrorActionPreference = 'Stop'
Set-Location (Split-Path -Parent $PSScriptRoot)

python -m unittest discover -s tests -v
if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }

python -m PyInstaller --noconfirm --clean --onedir --windowed `
  --name "clean by haidang" `
  --icon "assets\hello_kitty.ico" `
  --add-data "assets;assets" `
  --version-file "scripts\version_info.txt" `
  main.py
if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }

$iscc = Get-Command iscc -ErrorAction SilentlyContinue | Select-Object -ExpandProperty Source
if (-not $iscc) {
  $candidates = @(
    "$env:USERPROFILE\scoop\apps\inno-setup\current\ISCC.exe",
    "${env:ProgramFiles(x86)}\Inno Setup 6\ISCC.exe"
  )
  $iscc = $candidates | Where-Object { Test-Path $_ } | Select-Object -First 1
}
if (-not $iscc) { throw "ISCC.exe (Inno Setup) not found. Install via: scoop install extras/inno-setup" }

& $iscc "installer\clean_by_haidang.iss"
if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }

Write-Output "Built installer successfully: $(Resolve-Path 'dist\clean by haidang Setup.exe')"
