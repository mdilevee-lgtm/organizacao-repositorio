@echo off
setlocal
chcp 65001 >nul
set "ROOT=C:\Projetos\MotionStudio-YT"
set "PYTHON=C:\Users\USUARIO\AppData\Local\Programs\Python\Python312\python.exe"
set "REQUIREMENTS=%ROOT%\requirements.txt"
cd /d "%ROOT%" || exit /b 1
if not exist "%PYTHON%" (
  echo [ERRO] Python nao encontrado ou sem acesso: %PYTHON%
  pause
  exit /b 9009
)

echo Instalando ou atualizando as dependencias Python...
"%PYTHON%" -m pip install --upgrade -r "%REQUIREMENTS%"
if errorlevel 1 goto dependency_error

echo Validando a sintaxe dos modulos Python...
"%PYTHON%" -m py_compile "%ROOT%\agents\pipeline_runner.py" "%ROOT%\agents\media_pipeline.py"
if errorlevel 1 goto syntax_error

if not "%~1"=="" goto custom_run

echo.
echo [1] Pipeline completo: pesquisa, roteiro aprovado, audio, SRT e MP4
echo [2] Dry-run de midia: usa approved_script.json sem chamar o modelo de texto
choice /c 12 /n /m "Escolha 1 ou 2: "
if errorlevel 2 goto media_dry_run

goto full_run

:full_run
"%PYTHON%" "%ROOT%\agents\pipeline_runner.py" --channel "Finanças Explicadas" --topic "juros compostos no crédito/parcelamento" --aspect-ratio 9:16
goto finished

:media_dry_run
"%PYTHON%" "%ROOT%\agents\pipeline_runner.py" --channel "Finanças Explicadas" --dry-run
goto finished

:custom_run
"%PYTHON%" "%ROOT%\agents\pipeline_runner.py" %*
goto finished

:dependency_error
echo [ERRO] A instalacao das dependencias falhou. Verifique a conexao e tente novamente.
set "RC=1"
goto finish

:syntax_error
echo [ERRO] py_compile encontrou um erro. Consulte a mensagem acima.
set "RC=1"
goto finish

:finished
set "RC=%ERRORLEVEL%"
:finish
echo.
echo Codigo de saida: %RC%
pause
exit /b %RC%
