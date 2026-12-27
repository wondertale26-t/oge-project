@echo off
setlocal
chcp 65001 >nul
pushd "%~dp0" || goto fail
title OGE - Mathematics and Informatics
if not exist "runtime\python.exe" goto fail
"runtime\python.exe" -X utf8 -B backend\start_demo.py %*
if errorlevel 1 goto fail
popd
exit /b 0
:fail
echo Не удалось открыть сайт. Распакуйте весь архив в новую папку. Проверьте, свободен ли порт 8000.
pause
exit /b 1
