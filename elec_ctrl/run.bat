@echo off
setlocal
chcp 65001 >nul
set "PYTHONUTF8=1"
cd /d "%~dp0"

set "PYTHON_CMD="

if defined VIRTUAL_ENV if exist "%VIRTUAL_ENV%\Scripts\python.exe" (
    set "PYTHON_CMD="%VIRTUAL_ENV%\Scripts\python.exe""
    goto :python_found
)

if defined CONDA_PREFIX if exist "%CONDA_PREFIX%\python.exe" (
    set "PYTHON_CMD="%CONDA_PREFIX%\python.exe""
    goto :python_found
)

where py >nul 2>nul
if not errorlevel 1 (
    py -3.11 -c "import sys" >nul 2>nul
    if not errorlevel 1 (
        set "PYTHON_CMD=py -3.11"
        goto :python_found
    )
)

python -c "import sys" >nul 2>nul
if not errorlevel 1 (
    set "PYTHON_CMD=python"
    goto :python_found
)

echo [错误] 未找到可用的 Python。
echo 推荐安装 Python 3.11，或执行：
echo   conda create -n puzzle-repro python=3.11 -y
echo   conda activate puzzle-repro
goto :failed

:python_found
%PYTHON_CMD% -c "import numpy, cv2, PIL" >nul 2>nul
if errorlevel 1 (
    echo [错误] 当前 Python 缺少项目依赖。
    echo 请在本目录执行：
    echo   %PYTHON_CMD% -m pip install -r requirements.txt
    goto :failed
)

%PYTHON_CMD% run.py %1 %2
set "RUN_EXIT=%ERRORLEVEL%"
echo.
if not "%RUN_EXIT%"=="0" echo [错误] 仿真运行失败，退出码 %RUN_EXIT%。
pause
exit /b %RUN_EXIT%

:failed
echo.
pause
exit /b 1
