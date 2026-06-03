import sqlite3
conn = sqlite3.connect(r'C:\Users\Administrator\Desktop\进销账簿_web\进销账簿.db')
conn.row_factory = sqlite3.Row

def prev_month(m):
    y, mo = m.split('-')
    y, mo = int(y), int(mo)
    if mo == 1: return f"{y-1}-12"
    return f"{y}-{mo-1:02d}"

def calc(db, month):
    init_row = db.execute("SELECT value FROM meta WHERE key='system_init_month'").fetchone()
    system_init_month = init_row[0] if init_row else '2026-05'
    kw_row = db.execute("SELECT value FROM meta WHERE key='old_debt_keyword'").fetchone()
    old_debt_keyword = kw_row[0] if kw_row else '收回历史欠款'
    normal_sale = db.execute("SELECT COALESCE(SUM(amount),0) FROM sales_detail WHERE for_month=? AND (note NOT LIKE ? OR note IS NULL)", (month, f'%{old_debt_keyword}%')).fetchone()[0] or 0
    old_back = db.execute("SELECT COALESCE(SUM(amount),0) FROM sales_detail WHERE for_month=? AND note LIKE ?", (month, f'%{old_debt_keyword}%')).fetchone()[0] or 0
    prev_m = prev_month(month)
    purchased = db.execute("SELECT COALESCE(SUM(amount),0) FROM purchases WHERE month=?", (month,)).fetchone()[0] or 0
    expense = db.execute("SELECT COALESCE(SUM(amount),0) FROM expenses WHERE month=?", (month,)).fetchone()[0] or 0
    inv = db.execute("SELECT COALESCE(SUM(end_value),0) FROM inventory WHERE month=?", (month,)).fetchone()[0] or 0
    prev_inv = db.execute("SELECT COALESCE(SUM(end_value),0) FROM inventory WHERE month=?", (prev_m,)).fetchone()[0] or 0
    loss = db.execute("SELECT COALESCE(SUM(amount),0) FROM loss_items WHERE month=?", (month,)).fetchone()[0] or 0
    cogs = prev_inv + purchased - inv - loss
    if cogs < 0: cogs = 0
    net_profit = normal_sale - cogs - expense
    if month == system_init_month:
        repay_pool = (normal_sale + old_back) - (purchased + expense)
        if repay_pool < 0: repay_pool = 0
    else:
        repay_pool = (net_profit * 0.3 if net_profit > 0 else 0) + old_back
    print(f'  normal_sale={normal_sale}, old_back={old_back}')
    print(f'  cogs={cogs}, net_profit={net_profit}')
    print(f'  is_init={month==system_init_month}, repay_pool={repay_pool}')
    return {
        'sales_total': round(normal_sale, 2),
        'start_inventory': round(prev_inv, 2),
        'purchase_total': round(purchased, 2),
        'end_inventory': round(inv, 2),
        'loss_total': round(loss, 2),
        'loss': round(loss, 2),
        'cogs': round(cogs, 2),
        'expense_total': round(expense, 2),
        'profit': round(net_profit, 2),
        'reserve': round(net_profit * 0.25, 2),
        'repay_pool': round(repay_pool, 2),
        'old_debt_back': round(old_back, 2),
        'is_init_month': month == system_init_month
    }

result = calc(conn, '2026-05')
print('Result:', result)
conn.close()