@echo off
setlocal
cd /d "%~dp0"
title CIMS - Gestion des presences
if not exist venv\Scripts\python.exe (
  echo L application n est pas installee : lancez d abord INSTALL_WINDOWS.bat.
  pause
  exit /b 1
)
set "ADRESSE=http://127.0.0.1:5000"
for /f "usebackq tokens=1,2 delims==" %%A in (".env") do if /i "%%A"=="PORT" set "ADRESSE=http://127.0.0.1:%%B"
if not "%~1"=="/auto" start "" /b powershell -NoProfile -Command "for($i=0;$i -lt 60;$i++){try{Invoke-WebRequest -UseBasicParsing -TimeoutSec 2 '%ADRESSE%/login' | Out-Null; Start-Process '%ADRESSE%'; break}catch{Start-Sleep 1}}"
echo Demarrage... Le premier lancement cree la base de donnees.
venv\Scripts\python.exe app.py
if errorlevel 1 (
  echo.
  echo   L application s est arretee. Si le port est deja utilise, changez PORT dans le fichier .env.
  if not "%~1"=="/auto" pause
)
