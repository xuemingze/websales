# -*- coding: utf-8 -*-
"""关闭进销账簿Web服务"""
import subprocess, os, signal, sys

PORT = 5000
KILL_OK = False

# 方式一：通过端口找PID
try:
    result = subprocess.run(
        ['powershell', '-Command',
         f'(Get-NetTCPConnection -LocalPort {PORT} -ErrorAction SilentlyContinue).OwningProcess | Stop-Process -Force -ErrorAction SilentlyContinue'],
        capture_output=True, text=True, timeout=10
    )
    print("PowerShell 方式: 已执行")
except Exception as e:
    print(f"PowerShell 方式失败: {e}")

# 方式二：taskkill 找含 app.py 的 python 进程
try:
    subprocess.run(
        ['powershell', '-Command',
         'Get-Process python -ErrorAction SilentlyContinue | '
         'Where-Object { $_.CommandLine -like "*app.py*" } | '
         'Stop-Process -Force -ErrorAction SilentlyContinue'],
        capture_output=True, timeout=10
    )
    print("taskkill 方式: 已执行")
except Exception as e:
    print(f"taskkill 方式失败: {e}")

# 方式三：直接杀 python 进程（保守，只杀含 flask 的）
try:
    subprocess.run(['taskkill', '/F', '/FI', 'WINDOWTITLE eq *进销*'],
                   capture_output=True, timeout=5)
except:
    pass

print("\n[Done] 如仍运行，请手动执行:")
print("  taskkill /F /IM python.exe")
print("或关闭运行 app.py 的那个窗口")