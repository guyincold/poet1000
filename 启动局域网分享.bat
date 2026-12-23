@echo off
chcp 65001 >nul
cd /d "%~dp0"
where node >nul 2>nul
if errorlevel 1 (
  echo 未检测到 Node.js。也可以安装 Python 后在此目录运行：python -m http.server 8080
  pause
  exit /b 1
)
node share-server.js 8080
pause
