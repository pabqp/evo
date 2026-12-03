@echo off
title AI Desktop Assistant - Web Server Local
cd /d "%~dp0"
echo ==============================================================
echo   Iniciando AI Desktop Assistant (Interfaz Web Local)...
echo   Abriendo navegador en http://127.0.0.1:8000
echo ==============================================================
echo.
python main.py
if %ERRORLEVEL% NEQ 0 (
    echo.
    echo Ocurrio un error al ejecutar la aplicacion.
    pause
)