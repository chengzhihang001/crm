#!/bin/bash

echo "启动法律服务 CRM 系统..."
echo

# 检查Python
if ! command -v python3 &> /dev/null; then
    echo "错误：未找到Python3，请安装Python 3.8+"
    exit 1
fi

# 检查Node.js
if ! command -v node &> /dev/null; then
    echo "错误：未找到Node.js，请安装Node.js 16+"
    exit 1
fi

echo "安装后端依赖..."
cd backend
pip3 install -r requirements.txt
if [ $? -ne 0 ]; then
    echo "后端依赖安装失败"
    exit 1
fi

echo
echo "安装前端依赖..."
cd ../frontend
npm install
if [ $? -ne 0 ]; then
    echo "前端依赖安装失败"
    exit 1
fi

echo
echo "依赖安装完成！"
echo
echo "启动说明："
echo "1. 后端：cd backend && python3 -m app.main"
echo "2. 前端：cd frontend && npm run dev"
echo
echo "访问地址："
echo "- 后端API：http://localhost:8008"
echo "- 前端页面：http://localhost:3030"