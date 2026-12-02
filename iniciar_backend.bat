@echo off
setlocal
cd /d "%~dp0"
set "PYTHON=C:\Users\USUARIO\AppData\Local\Programs\Python\Python312\python.exe"
if not exist "%PYTHON%" (
  echo Python 3.12 nao encontrado em "%PYTHON%".
  pause
  exit /b 1
)
"%PYTHON%" -m uvicorn backend.app.main:app --host 127.0.0.1 --port 8000
endlocal
