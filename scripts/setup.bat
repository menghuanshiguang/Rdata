@echo off
chcp 65001 >nul
cd /d %~dp0..
echo 正在安装依赖...
python -m pip install -r requirements.txt
if errorlevel 1 (
    echo 安装失败，请检查网络或 Python 环境。
    pause
    exit /b 1
)
echo 依赖安装完成。
echo 可以双击 fetch_all.bat 一键拉取数据。
pause
