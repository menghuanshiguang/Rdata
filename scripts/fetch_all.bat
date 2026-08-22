@echo off
chcp 65001 >nul
cd /d %~dp0..
echo ============================================
echo  Rdata 市场数据一键抓取
echo ============================================

set PYTHONPATH=%CD%\src;%PYTHONPATH%

where python >nul 2>nul
if errorlevel 1 (
    echo [错误] 未找到 Python，请先安装 Python 3.10+
    pause
    exit /b 1
)

python -m market_sdk.cli fetch --all --force

echo.
echo 抓取完成。
pause
