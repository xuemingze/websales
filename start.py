# -*- coding: utf-8 -*-
"""启动并测试Flask进销账簿Web服务"""
import subprocess, sys, time, os

os.chdir(r"C:\Users\Administrator\Desktop\进销账簿_web")
print("Starting Flask server on port 5000...")
proc = subprocess.Popen(
    [sys.executable, "app.py"],
    stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
    text=True, encoding="utf-8"
)
time.sleep(3)
print("Server output:")
print(proc.stdout.read()[:500] or "(running...)")
print("\nPID:", proc.pid)
print("\nOpen in browser: http://localhost:5000")
print("Press Ctrl+C to stop")