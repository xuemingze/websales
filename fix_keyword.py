import sqlite3, os
# Force UTF-8 stdout
import sys
sys.stdout.reconfigure(encoding='utf-8')

conn = sqlite3.connect(r'C:\Users\Administrator\Desktop\进销账簿_web\进销账簿.db')
conn.text_factory = str
cur = conn.cursor()

# Step 1: read raw bytes from current garbled entry
cur.execute("SELECT value FROM meta WHERE key='old_debt_keyword'")
r = cur.fetchone()
if r:
    print('current bytes:', r[0].encode('utf-8', errors='replace'))
    print('current repr:', repr(r[0]))

# The stored value '�ջ���ʷǷ��' looks like it was written as GBK but read as UTF-8
# Let's try to decode it as GBK
try:
    decoded_gbk = r[0].encode('latin-1').decode('gbk')
    print('decoded as GBK:', decoded_gbk)
except Exception as e:
    print('GBK decode failed:', e)

# Fix: delete and use explicit bytes
conn.execute("DELETE FROM meta WHERE key='old_debt_keyword'")
# Insert using bytes to bypass any encoding issues
correct_bytes = '收回历史欠款'.encode('utf-8')
conn.execute("INSERT INTO meta (key, value) VALUES ('old_debt_keyword', ?)", (correct_bytes,))
conn.commit()

cur.execute("SELECT value FROM meta WHERE key='old_debt_keyword'")
r2 = cur.fetchone()
print('after fix repr:', repr(r2[0]))
print('after fix str:', str(r2[0]))

# Also fix the sales_detail note
cur.execute("SELECT id, note FROM sales_detail")
for row in cur.fetchall():
    print('sales before:', row)

conn.close()
print('done')