import os

lines = [
    "@echo off",
    'cd /d "%~dp0"',
    "",
    "echo ========================================",
    "echo   Reset Database",
    "echo ========================================",
    "echo.",
    "echo   Warning: All business data will be deleted!",
    "echo   Including: inventory, purchases, expenses, sales, loss, repayments",
    "echo   Only debt and store settings will be preserved.",
    "echo.",
    "echo   To confirm, enter the correct answer:",
    "echo   2 + 3 = ?",
    "echo.",
    'set /p confirm="Answer: "',
    'if "%confirm%"=="5" goto DO_IT',
    "echo.",
    "echo   Wrong answer. Aborted.",
    "pause >nul",
    "exit /b",
    ":DO_IT",
    'python -c "import sqlite3, os; db=os.path.join(os.path.dirname(__file__), chr(进销账簿).db); conn=sqlite3.connect(db); cur=conn.cursor(); [cur.execute(fDELETE FROM {t}) for t in [chr(quote)inventoryquote,chr(quote)purchasesquote,chr(quote)expensesquote,chr(quote)sales_detailquote,chr(quote)repaymentsquote,chr(quote)month_lossquote,chr(quote)loss_itemsquote]]; conn.execute(chr(quote)DELETE FROM meta WHERE key NOT LIKE chr(quote)store_name_pctchr(quote) AND key != chr(quote)current_monthchr(quote)); conn.commit(); conn.close(); print(chr(quote)Done. Debt and store settings preserved.chr(quote))"',
    "echo.",
    "pause",
]

bat = os.path.join(os.path.dirname(__file__), "数据库初始化.bat")
with open(bat, "w", encoding="gbk") as f:
    f.write("\r\n".join(lines))

print("done")