@echo off
setlocal
title Successioni - ARCHIVIO PRATICHE REALI
rem Archivio dedicato alle pratiche reali, separato da quelli di prova (%LOCALAPPDATA%\Successioni e %USERPROFILE%\Successioni-prova).
rem Il server MCP per Claude deve usare lo STESSO archivio: SUCCESSIONI_DATA=%USERPROFILE%\Successioni-reale (vedi docs/GUIDA_PRIMA_PRATICA_REALE.md).
rem 11/12/2026: parte senza la console nera (pythonw.exe), nella finestra del programma, come il collegamento del pacchetto
rem installato: questa finestra si chiude subito. Messaggi ed errori vanno in %USERPROFILE%\Successioni-reale\log\avvio.log;
rem un errore all'avvio compare anche in un messaggio di Windows. Chiudere la finestra del programma lo termina.
rem Con la console, come prima (per l'assistenza): Avvia-pratica-reale.cmd --console
set "SUCCESSIONI_DATA=%USERPROFILE%\Successioni-reale"
if not exist "%SUCCESSIONI_DATA%" mkdir "%SUCCESSIONI_DATA%"
if /i "%~1"=="--console" goto console
if not exist "%~dp0.venv\Scripts\pythonw.exe" (
  echo Ambiente Python del progetto non trovato in .venv.
  pause
  exit /b 1
)
start "" "%~dp0.venv\Scripts\pythonw.exe" "%~dp0scripts\windows\avvia_successioni.py" gui %*
endlocal
exit /b 0

:console
if not exist "%~dp0.venv\Scripts\python.exe" (
  echo Ambiente Python del progetto non trovato in .venv.
  pause
  exit /b 1
)
echo Archivio: %SUCCESSIONI_DATA%
"%~dp0.venv\Scripts\python.exe" "%~dp0scripts\windows\avvia_successioni.py" gui
if errorlevel 1 pause
endlocal
