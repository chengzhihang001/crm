"""
CRM 系统 - API 接口测试脚本
测试所有核心 API 接口
"""
import requests
import json
from datetime import datetime

BASE_URL = "http://localhost:8008/api/v1"

# 测试结果记录
test_results = []

def log_test(test_id, name, status, message=""):
    """记录测试结果"""
    result = {
        "test_id": test_id,
        "name": name,
        "status": status,
        "message": message,
        "timestamp": datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    }
    test_results.append(result)
    status_icon = "[PASS]" if status == "PASS" else "[FAIL]"
    print(f"{status_icon} [{test_id}] {name}: {status} - {message}")

def test_auth():
    """测试认证模块"""
    print("\n=== 测试认证模块 ===")
    
    # AUTH-01: 正常登录
    try:
        response = requests.post(
            f"{BASE_URL}/auth/login",
            data={"username": "admin", "password": "admin123"},
            headers={"Content-Type": "application/x-www-form-urlencoded"}
        )
        if response.status_code == 200:
            data = response.json()
            if data.get("code") == 200 and "access_token" in data.get("data", {}):
                log_test("AUTH-01", "正常登录", "PASS", "登录成功")
                return data["data"]["access_token"]
            else:
                log_test("AUTH-01", "正常登录", "FAIL", f"响应格式错误：{data}")
                return None
        else:
            log_test("AUTH-01", "正常登录", "FAIL", f"状态码：{response.status_code}")
            return None
    except Exception as e:
        log_test("AUTH-01", "正常登录", "FAIL", f"异常：{str(e)}")
        return None
    
    # AUTH-02: 密码错误
    try:
        response = requests.post(
            f"{BASE_URL}/auth/login",
            data={"username": "admin", "password": "wrong_password"},
            headers={"Content-Type": "application/x-www-form-urlencoded"}
        )
        if response.status_code == 401:
            log_test("AUTH-02", "密码错误", "PASS", "正确返回 401")
        else:
            log_test("AUTH-02", "密码错误", "FAIL", f"期望 401，实际：{response.status_code}")
    except Exception as e:
        log_test("AUTH-02", "密码错误", "FAIL", f"异常：{str(e)}")
    
    # AUTH-03: 用户不存在
    try:
        response = requests.post(
            f"{BASE_URL}/auth/login",
            data={"username": "nonexistent_user", "password": "password"},
            headers={"Content-Type": "application/x-www-form-urlencoded"}
        )
        if response.status_code == 401:
            log_test("AUTH-03", "用户不存在", "PASS", "正确返回 401")
        else:
            log_test("AUTH-03", "用户不存在", "FAIL", f"期望 401，实际：{response.status_code}")
    except Exception as e:
        log_test("AUTH-03", "用户不存在", "FAIL", f"异常：{str(e)}")

def test_customers(token):
    """测试客户管理模块"""
    print("\n=== 测试客户管理模块 ===")
    
    headers = {"Authorization": f"Bearer {token}"}
    
    # CUST-01: 客户列表
    try:
        response = requests.get(
            f"{BASE_URL}/customers",
            params={"page": 1, "page_size": 20},
            headers=headers
        )
        if response.status_code == 200:
            data = response.json()
            if data.get("code") == 200 and "items" in data.get("data", {}):
                log_test("CUST-01", "客户列表", "PASS", f"返回 {len(data['data']['items'])} 条记录")
            else:
                log_test("CUST-01", "客户列表", "FAIL", f"响应格式错误：{data}")
        else:
            log_test("CUST-01", "客户列表", "FAIL", f"状态码：{response.status_code}")
    except Exception as e:
        log_test("CUST-01", "客户列表", "FAIL", f"异常：{str(e)}")
    
    # CUST-02: 创建客户
    try:
        customer_data = {
            "name": f"测试客户_{datetime.now().strftime('%Y%m%d%H%M%S')}",
            "type": "enterprise",
            "level": "A",
            "contact_name": "测试联系人",
            "contact_phone": "13800138000"
        }
        response = requests.post(
            f"{BASE_URL}/customers",
            json=customer_data,
            headers=headers
        )
        if response.status_code == 200:
            data = response.json()
            if data.get("code") == 200:
                log_test("CUST-02", "创建客户", "PASS", f"客户 ID: {data['data']['id']}")
                return data["data"]["id"]
            else:
                log_test("CUST-02", "创建客户", "FAIL", f"响应错误：{data}")
                return None
        else:
            log_test("CUST-02", "创建客户", "FAIL", f"状态码：{response.status_code}")
            return None
    except Exception as e:
        log_test("CUST-02", "创建客户", "FAIL", f"异常：{str(e)}")
        return None

def test_opportunities(token):
    """测试销售机会模块"""
    print("\n=== 测试销售机会模块 ===")
    
    headers = {"Authorization": f"Bearer {token}"}
    
    # OPP-01: 机会列表
    try:
        response = requests.get(
            f"{BASE_URL}/opportunities",
            params={"page": 1, "page_size": 20},
            headers=headers
        )
        if response.status_code == 200:
            data = response.json()
            if data.get("code") == 200:
                log_test("OPP-01", "机会列表", "PASS", f"返回 {len(data['data']['items'])} 条记录")
            else:
                log_test("OPP-01", "机会列表", "FAIL", f"响应格式错误")
        else:
            log_test("OPP-01", "机会列表", "FAIL", f"状态码：{response.status_code}")
    except Exception as e:
        log_test("OPP-01", "机会列表", "FAIL", f"异常：{str(e)}")

def test_payments(token):
    """测试收款管理模块"""
    print("\n=== 测试收款管理模块 ===")
    
    headers = {"Authorization": f"Bearer {token}"}
    
    # PAY-01: 收款列表
    try:
        response = requests.get(
            f"{BASE_URL}/payments",
            params={"page": 1, "page_size": 20},
            headers=headers
        )
        if response.status_code == 200:
            data = response.json()
            if data.get("code") == 200:
                log_test("PAY-01", "收款列表", "PASS", f"返回 {len(data['data']['items'])} 条记录")
            else:
                log_test("PAY-01", "收款列表", "FAIL", f"响应格式错误")
        else:
            log_test("PAY-01", "收款列表", "FAIL", f"状态码：{response.status_code}")
    except Exception as e:
        log_test("PAY-01", "收款列表", "FAIL", f"异常：{str(e)}")

def test_backups(token):
    """测试数据备份模块"""
    print("\n=== 测试数据备份模块 ===")
    
    headers = {"Authorization": f"Bearer {token}"}
    
    # BACKUP-01: 备份列表
    try:
        response = requests.get(
            f"{BASE_URL}/backups",
            params={"page": 1, "page_size": 20},
            headers=headers
        )
        if response.status_code == 200:
            data = response.json()
            if data.get("code") == 200:
                log_test("BACKUP-01", "备份列表", "PASS", f"返回 {len(data['data']['items'])} 条记录")
            else:
                log_test("BACKUP-01", "备份列表", "FAIL", f"响应格式错误")
        else:
            log_test("BACKUP-01", "备份列表", "FAIL", f"状态码：{response.status_code}")
    except Exception as e:
        log_test("BACKUP-01", "备份列表", "FAIL", f"异常：{str(e)}")

def test_users(token):
    """测试用户管理模块"""
    print("\n=== 测试用户管理模块 ===")
    
    headers = {"Authorization": f"Bearer {token}"}
    
    # SYS-01: 用户列表
    try:
        response = requests.get(
            f"{BASE_URL}/users",
            params={"page": 1, "page_size": 20},
            headers=headers
        )
        if response.status_code == 200:
            data = response.json()
            if data.get("code") == 200:
                log_test("SYS-01", "用户列表", "PASS", f"返回 {len(data['data']['items'])} 条记录")
            else:
                log_test("SYS-01", "用户列表", "FAIL", f"响应格式错误")
        else:
            log_test("SYS-01", "用户列表", "FAIL", f"状态码：{response.status_code}")
    except Exception as e:
        log_test("SYS-01", "用户列表", "FAIL", f"异常：{str(e)}")

def generate_report():
    """生成测试报告"""
    total = len(test_results)
    passed = sum(1 for r in test_results if r["status"] == "PASS")
    failed = sum(1 for r in test_results if r["status"] == "FAIL")
    pass_rate = (passed / total * 100) if total > 0 else 0
    
    report = f"""
# CRM 系统 - API 接口测试报告

> 测试日期：{datetime.now().strftime("%Y-%m-%d %H:%M:%S")}  
> 测试范围：核心 API 接口

## 测试结果汇总

- **总测试用例**: {total}
- **通过**: {passed}
- **失败**: {failed}
- **通过率**: {pass_rate:.1f}%

## 详细结果

"""
    
    for result in test_results:
        status_icon = "✅" if result["status"] == "PASS" else "❌"
        report += f"{status_icon} **[{result['test_id']}]** {result['name']}: {result['status']}\n"
        if result['message']:
            report += f"   - {result['message']}\n"
    
    report += f"""

## 测试结论

"""
    if pass_rate >= 90:
        report += "[PASS] **测试通过** - 系统功能正常，可以交付\n"
    elif pass_rate >= 70:
        report += "[WARN] **基本通过** - 存在少量问题，建议修复后交付\n"
    else:
        report += "[FAIL] **测试未通过** - 存在较多问题，需要修复\n"
    
    return report

if __name__ == "__main__":
    print("=" * 60)
    print("CRM 系统 - API 接口测试")
    print("=" * 60)
    
    # 测试认证
    token = test_auth()
    
    if token:
        # 测试各模块
        test_customers(token)
        test_opportunities(token)
        test_payments(token)
        test_backups(token)
        test_users(token)
    else:
        print("\n[ERROR] 认证失败，无法继续测试其他模块")
    
    # 生成报告
    report = generate_report()
    
    # 保存报告
    import os
    report_dir = "../测试报告"
    if not os.path.exists(report_dir):
        os.makedirs(report_dir)
    
    report_path = os.path.join(report_dir, "API 接口测试报告.md")
    with open(report_path, "w", encoding="utf-8") as f:
        f.write(report)
    
    print("\n" + "=" * 60)
    print(f"测试完成，报告已保存到：{report_path}")
    print("=" * 60)
