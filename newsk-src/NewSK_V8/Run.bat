@echo off
setlocal EnableExtensions
chcp 65001 >nul
set "PYTHON_MANAGER_AUTOMATIC_INSTALL=false"
set "PYLAUNCHER_ALLOW_INSTALL="
set "PYLAUNCHER_DRYRUN="
set "PYTHONHOME="
set "PYTHONPATH="
pushd "%~dp0" || exit /b 1
rem bootstrap.py uses only the standard library and selects the macro runtime itself.
py -3 --version >nul 2>&1
if errorlevel 1 goto try_python
py -3 bootstrap.py %*
set "NEWSK_EXIT=%errorlevel%"
goto finished
:try_python
python --version >nul 2>&1
if errorlevel 1 goto no_python
python bootstrap.py %*
set "NEWSK_EXIT=%errorlevel%"
goto finished
:no_python
echo Python 실행기를 찾지 못했습니다. py -0p 결과를 확인해 주세요.
set "NEWSK_EXIT=1"
:finished
if "%NEWSK_EXIT%"=="0" goto success
echo.
echo 위 오류를 확인해 주세요. 이 창은 자동으로 닫히지 않습니다.
pause
goto exit_launcher
:success
if /i "%~1"=="test" pause
:exit_launcher
popd
exit /b %NEWSK_EXIT%
