@echo off
rem SymbioDeck / Pannello PC: doppio clic per installare (nessun permesso di amministratore).
rem Avvia installa.ps1 senza dover cambiare i criteri di esecuzione di PowerShell.
powershell.exe -NoProfile -ExecutionPolicy Bypass -File "%~dp0installa.ps1" %*
if errorlevel 1 pause
