import sqlite3
conn = sqlite3.connect(r'C:\Users\Administrator\Desktop\进销账簿_web\进销账簿.db')
conn.execute("INSERT OR IGNORE INTO meta VALUES ('system_init_month', '2026-05')")
conn.execute("INSERT OR IGNORE INTO meta VALUES ('old_debt_keyword', '收回历史欠款')")
conn.commit()
cur = conn.cursor()
cur.execute('SELECT key, value FROM meta')
for r in cur.fetchall():
    print(r)
conn.close()
print('Done')