# -*- coding: utf-8 -*-
import sqlite3
db_path = r"C:\Users\Administrator\Desktop\进销账簿_web\进销账簿.db"
conn = sqlite3.connect(db_path)
conn.row_factory = sqlite3.Row
rows = conn.execute("SELECT * FROM inventory ORDER BY month, store, category").fetchall()
print("All inventory rows:", len(rows))
for r in rows:
    print("  ", dict(r))
print()
loss_rows = conn.execute("SELECT * FROM month_loss").fetchall()
print("All month_loss rows:", len(loss_rows))
for r in loss_rows:
    print("  ", dict(r))