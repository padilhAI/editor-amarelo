@echo off
rem Editor Amarelo - instalador para Windows 10 e 11 (64 bits).
rem Baixa um Python proprio para %USERPROFILE%\.editor-amarelo\python (nao mexe em nada do sistema, nao pede
rem administrador) e chama o instalar.py, que faz o resto. Pode rodar de novo: ele continua de onde parou.
rem
rem Dois cliques neste arquivo, ou no terminal:  instalar.bat
rem Opcoes (repassadas ao instalar.py):  --deepgram CHAVE   --sem-teste   --sem-perguntas
rem
rem (Este arquivo fica sem acentos de proposito: o cmd do Windows le .bat na pagina de codigo do sistema.)
setlocal
set "AQUI=%~dp0"
if "%EDITOR_AMARELO_CASA%"=="" set "EDITOR_AMARELO_CASA=%USERPROFILE%\.editor-amarelo"
set "CASA=%EDITOR_AMARELO_CASA%"
set "PYURL=https://github.com/astral-sh/python-build-standalone/releases/download/20260901/cpython-3.12.14%%2B20260901-x86_64-pc-windows-msvc-install_only.tar.gz"
set "PYSHA=e90c1b6419da3bd812dd73bb3de40287a21abf153438147639ec5e20375ea93f"
set "ERRO=0"
set "DUPLO=0"
rem Aberto com dois cliques (cmd /c): espera uma tecla no fim para a janela nao fechar sozinha.
set "LINHA=%cmdcmdline:"=%"
echo "%LINHA%" | findstr /i /c:" /c " >nul 2>&1 && set "DUPLO=1"
rem Chamado por outro programa (--sem-perguntas): nao espera tecla no fim.
for %%A in (%*) do if /i "%%~A"=="--sem-perguntas" set "DUPLO=0"

if not exist "%AQUI%instalar.py" goto sem_pacote
if not exist "%AQUI%app\amarelo.py" goto sem_pacote

where curl.exe >nul 2>&1
if errorlevel 1 goto sem_curl
where tar.exe >nul 2>&1
if errorlevel 1 goto sem_curl

if not exist "%CASA%\baixados" mkdir "%CASA%\baixados"
if not exist "%CASA%\baixados" goto sem_pasta
rem Dali em diante os comandos usam caminhos relativos a pasta do usuario (nomes com acento nao passam por argumento).
pushd "%CASA%"
if errorlevel 1 goto sem_pasta

if not exist "python\python.exe" goto baixar_python
"python\python.exe" -E -s -c "import sys; sys.exit(0 if sys.version_info[:3] == (3, 12, 14) else 1)" >nul 2>&1
if errorlevel 1 goto baixar_python
goto instalar

:baixar_python
echo Baixando o Python 3.12.14 do Editor Amarelo (46 MB)...
curl.exe --fail --location --retry 3 --retry-delay 2 --connect-timeout 30 --progress-bar --output "baixados\python.tar.gz" "%PYURL%"
if errorlevel 1 goto erro_download
certutil -hashfile "baixados\python.tar.gz" SHA256 | findstr /i /c:"%PYSHA%" >nul 2>&1
if errorlevel 1 goto erro_assinatura
if exist "python" rmdir /s /q "python"
if exist "python" goto erro_em_uso
tar.exe -xzf "baixados\python.tar.gz"
if errorlevel 1 goto erro_extrair
if not exist "python\python.exe" goto erro_extrair
"python\python.exe" -E -s -c "import ssl, sqlite3" >nul 2>&1
if errorlevel 1 goto erro_bloqueio

:instalar
"python\python.exe" -E -s "%AQUI%instalar.py" %*
set "ERRO=%errorlevel%"
goto fim

:sem_curl
echo ERRO: este instalador precisa do curl.exe e do tar.exe, que vem com o Windows 10 (versao 1803 ou mais nova) e o 11.
echo Atualize o Windows e rode de novo.
set "ERRO=1"
goto fim_sem_popd

:sem_pacote
echo ERRO: o pacote nao esta inteiro nesta pasta. Descompacte o arquivo .zip todo antes de instalar
echo (botao direito no .zip, "Extrair tudo") e rode o instalar.bat de dentro da pasta extraida.
set "ERRO=1"
goto fim_sem_popd

:sem_pasta
echo ERRO: nao consegui criar ou abrir a pasta %CASA%
set "ERRO=1"
goto fim_sem_popd

:erro_download
echo ERRO: nao consegui baixar o Python. Confira a internet (rede de empresa pode bloquear) e rode de novo.
set "ERRO=1"
goto fim

:erro_assinatura
echo ERRO: o Python baixado nao tem a assinatura esperada (download incompleto ou alterado). Rode de novo.
del /q "baixados\python.tar.gz" >nul 2>&1
set "ERRO=1"
goto fim

:erro_em_uso
echo ERRO: nao consegui trocar a pasta do Python (algum programa do Editor Amarelo esta aberto?). Feche e rode de novo.
set "ERRO=1"
goto fim

:erro_bloqueio
echo ERRO: o Python baixado nao conseguiu rodar neste computador.
echo O mais comum e o antivirus, o "Controle Inteligente de Aplicativos" do Windows 11 ou uma regra da empresa
echo bloquearem programas baixados. Libere a pasta %CASA% e rode de novo.
set "ERRO=1"
goto fim

:erro_extrair
echo ERRO: nao consegui descompactar o Python em %CASA%
set "ERRO=1"
goto fim

:fim
popd
:fim_sem_popd
if "%DUPLO%"=="1" (
  echo.
  pause
)
endlocal & exit /b %ERRO%
