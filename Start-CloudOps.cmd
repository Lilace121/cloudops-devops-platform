@echo off
setlocal
title CloudOps - local console
cd /d "%~dp0" || exit /b 1
set "JAR=app\cloudops-demo\target\cloudops-demo-1.0.jar"
if not exist "%JAR%" (
    echo Build the application first. See README.md.
    pause
    exit /b 1
)
set "JVM=java.exe"
if defined JAVA_HOME if exist "%JAVA_HOME%\bin\java.exe" set "JVM=%JAVA_HOME%\bin\java.exe"
for /d %%I in ("..\.tools\zulu21*") do if exist "%%~fI\bin\java.exe" set "JVM=%%~fI\bin\java.exe"
echo Open http://127.0.0.1:18081/console/ after "Started Application" appears.
echo Local only. Keep this window open and press Ctrl+C to stop.
"%JVM%" -Xmx256m -jar "%JAR%" --server.address=127.0.0.1 --server.port=18081
if errorlevel 1 (
    echo Check Java 21 and port 18081. No other services have been stopped.
    pause
    exit /b 1
)
