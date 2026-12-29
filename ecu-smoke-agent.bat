@echo off
setlocal
set "PROGRAM=%~dp0.venv\Scripts\ecu-smoke-agent.exe"
if not exist "%PROGRAM%" (
    echo Run "python setup_venv.py" first. 1>&2
    exit /b 1
)
"%PROGRAM%" %*
exit /b %ERRORLEVEL%
