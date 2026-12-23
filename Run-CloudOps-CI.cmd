@echo off
setlocal
cd /d "%~dp0" || exit /b 1
python -B ci\run_jenkins.py
set "RESULT=%ERRORLEVEL%"
if "%RESULT%"=="10" (
    echo Security gate blocked this build. See security\summary.json in the output directory.
) else if not "%RESULT%"=="0" (
    echo CloudOps CI failed. Check the error and README.md.
)
pause
exit /b %RESULT%
