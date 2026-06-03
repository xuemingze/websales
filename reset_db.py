# -*- coding: utf-8 -*-
import sqlite3, os

db = os.path.join(os.path.dirname(__file__), '进销账簿.db')
conn = sqlite3.connect(db)
cur = conn.cursor()
for t in ['inventory','purchases','expenses','sales_detail','repayments','month_loss','loss_items']:
    cur.execute('DELETE FROM ' + t)
conn.execute("DELETE FROM meta WHERE key NOT LIKE 'store_name_%' AND key != 'current_month'")
conn.commit()
conn.close()
print('Done. Debt and store names preserved.')