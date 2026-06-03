# -*- coding: utf-8 -*-
"""
init_db.py — 重建空数据库（开源版）

功能：
  - 在项目根目录下创建空的 进销账簿.db
  - 执行与 app.py init_db() 一致的建表语句
  - **不预置任何业务数据**（供应商/债务/销售等全部由管理员在前端或 API 录入）

用法：
  python init_db.py [path/to/进销账簿.db]
  # 不传参数则默认使用项目根目录的 进销账簿.db
"""
import sqlite3
import os
import sys
from datetime import datetime

# ── 路径处理 ────────────────────────────────────────
DEFAULT_DB = os.path.join(os.path.dirname(os.path.abspath(__file__)), "进销账簿.db")
db_path = sys.argv[1] if len(sys.argv) > 1 else DEFAULT_DB

if os.path.abspath(db_path) == os.path.abspath(DEFAULT_DB):
    # 默认路径：二次确认
    print(f"目标数据库: {db_path}")
    ans = input("确认要重建（会删除现有数据库）？输入 yes 继续：").strip().lower()
    if ans != "yes":
        print("[ABORT] 已取消。")
        sys.exit(0)

if os.path.exists(db_path):
    os.remove(db_path)
    print(f"[OK] 已删除旧库: {db_path}")

conn = sqlite3.connect(db_path)
conn.execute("PRAGMA foreign_keys = ON")

# ── 建表（与 app.py 保持一致） ─────────────────────
conn.executescript("""
CREATE TABLE meta (
    key TEXT PRIMARY KEY,
    value TEXT
);

CREATE TABLE inventory (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    store TEXT NOT NULL,
    category TEXT NOT NULL,
    month TEXT NOT NULL,
    prev_stock REAL DEFAULT 0,
    purchased REAL DEFAULT 0,
    sold_estimate REAL DEFAULT 0,
    end_stock REAL DEFAULT 0,
    unit_price REAL DEFAULT 0,
    end_value REAL DEFAULT 0,
    loss REAL DEFAULT 0,
    UNIQUE(store, category, month)
);

CREATE TABLE purchases (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    date TEXT NOT NULL,
    supplier TEXT,
    shop TEXT,
    category TEXT,
    doc_no TEXT,
    amount REAL DEFAULT 0,
    period INTEGER DEFAULT 0,
    due_date TEXT,
    status TEXT DEFAULT '未付',
    month TEXT NOT NULL
);

CREATE TABLE expenses (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    date TEXT NOT NULL,
    big_cat TEXT,
    detail TEXT,
    payee TEXT,
    doc_no TEXT,
    amount REAL DEFAULT 0,
    pay_method TEXT,
    shop TEXT,
    month TEXT NOT NULL
);

CREATE TABLE sales_detail (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    month TEXT NOT NULL,
    for_month TEXT NOT NULL,
    date TEXT,
    amount REAL DEFAULT 0,
    note TEXT
);

CREATE TABLE debts (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    supplier TEXT NOT NULL,
    category TEXT,
    importance TEXT,
    total_debt REAL DEFAULT 0,
    repaid REAL DEFAULT 0,
    age_months INTEGER DEFAULT 0,
    note TEXT
);

CREATE TABLE loss_items (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    month TEXT NOT NULL,
    amount REAL DEFAULT 0,
    note TEXT
);

CREATE TABLE repayments (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    debt_id INTEGER,
    month TEXT,
    amount REAL DEFAULT 0,
    FOREIGN KEY (debt_id) REFERENCES debts(id)
);

CREATE TABLE month_loss (
    id INTEGER PRIMARY KEY,
    month TEXT UNIQUE,
    loss REAL DEFAULT 0
);

CREATE TABLE cash_flow (
    month TEXT PRIMARY KEY,
    initial_cash REAL DEFAULT 0,
    note TEXT
);
""")

# ── 仅写入框架默认配置：当前月份 ─────────────────────
conn.execute(
    "INSERT INTO meta VALUES (?, ?)",
    ("current_month", datetime.now().strftime("%Y-%m")),
)

conn.commit()
conn.close()

print(f"[OK] 空数据库已建好: {db_path}")
print(f"     SQLite version: {sqlite3.sqlite_version}")
print()
print("下一步：")
print("  1. python app.py        启动服务（首次运行会弹出初始化账号/密钥）")
print("  2. 用管理员账号登录后，从前端「债务管理」/「进货/费用」页录入业务数据")
