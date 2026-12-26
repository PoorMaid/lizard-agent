$ErrorActionPreference = "Stop"
$root = Split-Path -Parent $MyInvocation.MyCommand.Path
Set-Location $root

if (-not (Test-Path ".venv")) {
    py -m venv .venv
}

& ".\.venv\Scripts\python.exe" -m pip install --upgrade pip -q
& ".\.venv\Scripts\python.exe" -m pip install -q requests pillow pyinstaller
& ".\.venv\Scripts\python.exe" -m pip install -q winsdk

& ".\.venv\Scripts\pyinstaller.exe" --noconfirm --clean --onefile --windowed --name "蜥蜴AI-Agent" --add-data "ui;ui" --add-data "core;core" lizard_agent.py

if (Test-Path "dist\蜥蜴AI-Agent.exe") {
    $f = Get-Item "dist\蜥蜴AI-Agent.exe"
    "OK $($f.FullName) $($f.Length) bytes"
} else {
    "BUILD FAILED"
    exit 1
}
