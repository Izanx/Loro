@echo off
setlocal
cd /d "%~dp0\.."

if not exist ".venv-build" (
    python -m venv .venv-build
)
call .venv-build\Scripts\activate.bat
python -m pip install --upgrade pip
pip install -r requirements-dev.txt

pyinstaller --noconfirm --clean loro.spec
echo Built Windows executable at: %CD%\dist\Loro.exe
endlocal
