@echo off
chcp 65001 >nul
setlocal
set "PYTHONUTF8=1"
pushd "%~dp0" || goto failed
if not exist "runtime\python.exe" goto setup
"runtime\python.exe" -X utf8 -I -B backend\bank_switch.py --confirm-replace replace %*
if errorlevel 1 goto failed
popd
pause
exit /b 0
:setup
echo Распакуйте папку runtime вместе с сайтом.
:failed
echo Операция не выполнена. См. сообщение выше.
pause
exit /b 1
