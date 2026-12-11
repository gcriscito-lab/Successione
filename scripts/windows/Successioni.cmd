@echo off
rem Avvia Successioni con la console visibile (per l'assistenza): il collegamento sul desktop fa lo stesso senza console.
rem Si apre la finestra del programma (o il browser se manca WebView2; "Successioni.cmd --browser" per scegliere il browser).
rem Chiudere questa console termina il programma: i dati sono salvati a ogni modifica.
setlocal
set "BASE=%~dp0"
title Successioni - lasciare aperta questa finestra durante il lavoro
"%BASE%python\python.exe" -s "%BASE%app\avvia_successioni.py" gui %*
if errorlevel 1 (
  echo.
  echo Avvio non riuscito. Eseguire Diagnosi.cmd e conservare il rapporto mostrato.
  pause
)
endlocal
