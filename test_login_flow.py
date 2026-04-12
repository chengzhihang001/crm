"""
测试登录流程 - 模拟前端行为
"""
import requests
import json

BASE_URL = 'http://localhost:8008/api/v1'

def test_login_flow():
    """测试完整的登录流程"""
    
    print("=" * 50)
    print("1. 测试登录接口")
    print("=" * 50)
    
    login_url = f'{BASE_URL}/auth/login'
    login_data = {'username': 'admin', 'password': 'admin123'}
    
    response = requests.post(login_url, data=login_data)
    print(f'状态码: {response.status_code}')
    
    if response.status_code != 200:
        print(f'登录失败: {response.text}')
        return
    
    login_result = response.json()
    print(f'登录响应: {json.dumps(login_result, indent=2, ensure_ascii=False)}')
    
    # 检查响应格式
    has_code = 'code' in login_result
    print(f'\n响应是否有code字段: {has_code}')
    
    if has_code:
        print('前端拦截器会检查code !== 200，然后返回data')
        token = login_result.get('data', {}).get('access_token')
    else:
        print('前端拦截器会直接返回整个响应')
        token = login_result.get('access_token')
    
    print(f'提取的token: {token[:50]}...' if token else '未获取到token')
    
    if not token:
        print('错误: 无法获取token')
        return
    
    print("\n" + "=" * 50)
    print("2. 测试获取用户信息接口")
    print("=" * 50)
    
    me_url = f'{BASE_URL}/auth/me'
    headers = {'Authorization': f'Bearer {token}'}
    
    me_response = requests.get(me_url, headers=headers)
    print(f'状态码: {me_response.status_code}')
    
    if me_response.status_code != 200:
        print(f'获取用户信息失败: {me_response.text}')
        return
    
    me_result = me_response.json()
    print(f'用户信息响应: {json.dumps(me_result, indent=2, ensure_ascii=False)}')
    
    # 检查响应格式
    has_code_me = 'code' in me_result
    print(f'\n响应是否有code字段: {has_code_me}')
    
    if has_code_me:
        print('前端拦截器会检查code !== 200，然后返回data')
        user_info = me_result.get('data')
    else:
        print('前端拦截器会直接返回整个响应')
        user_info = me_result
    
    print(f'用户信息: {json.dumps(user_info, indent=2, ensure_ascii=False)}')
    
    print("\n" + "=" * 50)
    print("3. 测试Dashboard接口")
    print("=" * 50)
    
    dashboard_url = f'{BASE_URL}/reports/dashboard'
    dashboard_response = requests.get(dashboard_url, headers=headers)
    print(f'状态码: {dashboard_response.status_code}')
    
    if dashboard_response.status_code != 200:
        print(f'获取Dashboard数据失败: {dashboard_response.text}')
        return
    
    dashboard_result = dashboard_response.json()
    print(f'Dashboard响应: {json.dumps(dashboard_result, indent=2, ensure_ascii=False)[:500]}...')
    
    # 检查响应格式
    has_code_dashboard = 'code' in dashboard_result
    print(f'\n响应是否有code字段: {has_code_dashboard}')
    
    if has_code_dashboard:
        if dashboard_result.get('code') == 200:
            print('前端拦截器会返回data部分')
            dashboard_data = dashboard_result.get('data')
        else:
            print(f'前端拦截器会报错: {dashboard_result.get("message")}')
            return
    else:
        print('前端拦截器会直接返回整个响应')
        dashboard_data = dashboard_result
    
    print(f'Dashboard数据: {json.dumps(dashboard_data, indent=2, ensure_ascii=False)[:500]}...')
    
    print("\n" + "=" * 50)
    print("测试结论")
    print("=" * 50)
    print("所有API接口正常工作!")
    print("问题可能在前端:")
    print("1. 检查前端是否正确启动")
    print("2. 检查浏览器控制台是否有JavaScript错误")
    print("3. 检查网络请求是否成功")

if __name__ == '__main__':
    test_login_flow()