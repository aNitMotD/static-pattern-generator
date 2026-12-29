@echo off
setlocal
chcp 65001 >nul
where py.exe >nul 2>&1
if errorlevel 1 goto python
py -3 -X utf8 "%~dp0view.py" %*
goto finish
:python
python -X utf8 "%~dp0view.py" %*
:finish
if not errorlevel 1 exit /b 0
echo Check Python 3.8+ and FFmpeg with libx265.
if "%~1"=="" pause
exit /b 1
