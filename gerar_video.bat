@echo off
setlocal
chcp 65001 >nul
set "ROOT=C:\Projetos\MotionStudio-YT"
set "PYTHON=C:\Users\USUARIO\AppData\Local\Programs\Python\Python312\python.exe"
cd /d "%ROOT%" || exit /b 1
if not exist "%PYTHON%" (
  echo [ERRO] Python nao encontrado: %PYTHON%
  exit /b 9009
)
"%PYTHON%" -m py_compile "%ROOT%\agents\pipeline_runner.py" "%ROOT%\agents\media_pipeline.py"
if errorlevel 1 exit /b 1
"%PYTHON%" "%ROOT%\agents\pipeline_runner.py" %*
exit /b %ERRORLEVEL%
