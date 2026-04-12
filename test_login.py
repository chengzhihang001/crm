import requests

url = "http://localhost:8008/api/v1/auth/login"
data = {
    "username": "admin",
    "password": "admin123"
}
headers = {
    "Content-Type": "application/x-www-form-urlencoded"
}

# 使用表单格式
response = requests.post(url, data=data, headers=headers)
print(f"Status: {response.status_code}")
print(f"Response: {response.text}")