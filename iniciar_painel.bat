@echo off
setlocal
cd /d "%~dp0"
set "PYTHON=C:\Users\USUARIO\AppData\Local\Programs\Python\Python312\python.exe"

if not exist "%PYTHON%" (
  echo Python 3.12 nao encontrado em "%PYTHON%".
  pause
  exit /b 1
)

rem Se o painel ja estiver ativo, apenas abra a interface existente.
curl.exe -fsS http://127.0.0.1:8000/health >nul 2>nul
if not errorlevel 1 (
  start "" "http://localhost:8000"
  exit /b 0
)

rem Verifica se o Ollama responde e inicia o processo local quando estiver instalado.
curl.exe -fsS http://127.0.0.1:11434/api/tags >nul 2>nul
if errorlevel 1 (
  where ollama.exe >nul 2>nul
  if not errorlevel 1 (
    echo Iniciando o servidor Ollama local...
    start "Ollama" /min ollama.exe serve
  ) else (
    echo Ollama nao encontrado. O painel abrira, mas producoes ficarao sem o modelo local.
  )
)

rem Mantem as producoes do painel no modelo local, sem consumir creditos de API remota.
set "OPENAI_PROVIDER=ollama"
set "OPENAI_BASE_URL=http://127.0.0.1:11434/v1"
set "OLLAMA_MODEL=qwen2.5:7b"

rem Aguarda o health local e abre o navegador uma vez que o FastAPI responder.
start "" /b powershell.exe -NoProfile -Command "$until=(Get-Date).AddSeconds(60); while((Get-Date) -lt $until){try{$r=Invoke-RestMethod -Uri 'http://127.0.0.1:8000/health' -TimeoutSec 1;if($r.service -eq 'motionstudio-api'){Start-Process 'http://localhost:8000';exit 0}}catch{};Start-Sleep -Seconds 1}"

"%PYTHON%" -m uvicorn backend.app.main:app --host 127.0.0.1 --port 8000
set "EXIT_CODE=%ERRORLEVEL%"
if not "%EXIT_CODE%"=="0" (
  echo O painel encerrou com codigo %EXIT_CODE%. Verifique se a porta 8000 esta livre e se as dependencias estao instaladas.
  pause
)
endlocal & exit /b %EXIT_CODE%
