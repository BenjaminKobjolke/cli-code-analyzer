@echo off
call python -c "import sys; raise SystemExit(sys.version_info < (3, 11))"
if errorlevel 1 (
    echo Python 3.11 or newer is required. Install a compatible version and make sure it is available as 'python' on PATH.
    exit /b 1
)

echo Creating virtual environment...
call python -m venv venv

echo Activating virtual environment...
call venv\Scripts\activate.bat

echo Installing requirements...
call pip install -r requirements.txt

echo Installation complete!

