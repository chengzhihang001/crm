@echo off
echo 启动法律服务 CRM 系统...
echo.

REM 检查Python
python --version >nul 2>&1
if errorlevel 1 (
    echo 错误：未找到Python，请安装Python 3.8+
    exit /b 1
)

REM 检查Node.js
node --version >nul 2>&1
if errorlevel 1 (
    echo 错误：未找到Node.js，请安装Node.js 16+
    exit /b 1
)

echo 安装后端依赖...
cd backend
pip install -r requirements.txt
if errorlevel 1 (
    echo 后端依赖安装失败
    exit /b 1
)

echo.
echo 安装前端依赖...
cd ..\frontend
npm install
if errorlevel 1 (
    echo 前端依赖安装失败
    exit /b 1
)

echo.
echo 依赖安装完成！
echo.
echo 启动说明：
echo 1. 后端：cd backend ^&^& python -m app.main
echo 2. 前端：cd frontend ^&^& npm run dev
echo.
echo 访问地址：
echo - 后端API：http://localhost:8008
echo - 前端页面：http://localhost:3030
pause