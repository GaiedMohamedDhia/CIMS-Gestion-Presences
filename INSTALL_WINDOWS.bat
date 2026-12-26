@echo off
setlocal
cd /d "%~dp0"
title Installation CIMS
echo.
echo   Installation de CIMS - Gestion intelligente des presences
echo.
set "PY="
for %%C in ("py -3" "python") do if not defined PY (
  %%~C -c "import sys; sys.exit(0 if sys.version_info >= (3, 11) else 1)" >nul 2>&1 && set "PY=%%~C"
)
if not defined PY (
  echo Python 3.11 ou plus recent est introuvable.
  echo Installez-le depuis https://www.python.org/downloads/ en cochant "Add Python to PATH", puis relancez ce fichier.
  goto :echec
)
if not exist venv\Scripts\python.exe (
  echo Creation de l environnement Python...
  %PY% -m venv venv || goto :echec
)
echo Installation des composants, quelques minutes selon la connexion...
venv\Scripts\python.exe -m pip install --disable-pip-version-check -r requirements.txt || goto :echec
if not exist .env copy .env.example .env >nul
echo.
echo   Installation terminee. Double-cliquez sur START_WINDOWS.bat.
if not "%~1"=="/auto" pause
exit /b 0
:echec
echo.
echo   L installation a echoue. Lisez le message ci-dessus et le guide INSTALLATION_GUIDE.md.
if not "%~1"=="/auto" pause
exit /b 1
