# ────────────────────────────────────────────────
# app.py — 进销账簿 Web平台
# 运行: python app.py
# 访问: http://localhost:5000
# ────────────────────────────────────────────────

import sqlite3, os, hashlib, re, tempfile, subprocess, json, base64, sys
import requests as _http
from datetime import datetime
from functools import wraps
from flask import Flask, request, jsonify, render_template, g, session, redirect, url_for
from werkzeug.utils import secure_filename
# 先把系统 pandas 加入路径（/usr/local/lib64/python3.11/site-packages）
sys.path.insert(0, '/usr/local/lib64/python3.11/site-packages')
import pandas as pd

# 统一密钥/账号加载（环境变量 → 本地 JSON → 启动时 input()）
import _secrets

app = Flask(__name__)
app.config['SECRET_KEY']    = _secrets.get_flask_secret()
app.config['DATABASE']      = os.path.join(os.path.dirname(__file__), '进销账簿.db')
app.config['OCR_SPACE_KEY'] = _secrets.get_ocr_space_key()

# 允许的用户账号 {username: sha256_hash} —— 从 users.json 加载或首次启动时设置
USERS = _secrets.get_users()
# 公司名（登录页 logo / 标题 / title）—— 启动时配置一次
COMPANY_NAME = _secrets.get_company_name()


@app.context_processor
def inject_globals():
    """所有 Jinja 模板都能直接用 {{ company_name }} 变量"""
    return {'company_name': COMPANY_NAME}

def login_required(f):
    @wraps(f)
    def decorated(*args, **kwargs):
        if not session.get('logged_in'):
            return redirect(url_for('login'))
        return f(*args, **kwargs)
    return decorated

# ────────────────────────────────────────────────
# 登录认证
# ────────────────────────────────────────────────
@app.route('/login', methods=['GET', 'POST'])
def login():
    error = None
    if request.method == 'POST':
        username = request.form.get('username', '').strip()
        password = request.form.get('password', '').strip()
        pw_hash = hashlib.sha256(password.encode()).hexdigest()
        if username in USERS and USERS[username] == pw_hash:
            session['logged_in'] = True
            session['username'] = username
            return redirect(url_for('index'))
        else:
            error = '账号或密码错误'
    return render_template('login.html', error=error)

@app.route('/logout')
def logout():
    session.clear()
    return redirect(url_for('login'))

# ═══════════════════════════════════════════════════
# 数据库
# ═══════════════════════════════════════════════════

def get_db():
    if 'db' not in g:
        g.db = sqlite3.connect(app.config['DATABASE'])
        g.db.row_factory = sqlite3.Row
    return g.db

@app.teardown_appcontext
def close_db(e=None):
    db = g.pop('db', None)
    if db is not None:
        db.close()

def init_db():
    db = get_db()
    tables = [
        "CREATE TABLE IF NOT EXISTS meta (key TEXT PRIMARY KEY, value TEXT)",
        "CREATE TABLE IF NOT EXISTS inventory (id INTEGER PRIMARY KEY AUTOINCREMENT, store TEXT NOT NULL, category TEXT NOT NULL, month TEXT NOT NULL, prev_stock REAL DEFAULT 0, purchased REAL DEFAULT 0, sold_estimate REAL DEFAULT 0, end_stock REAL DEFAULT 0, unit_price REAL DEFAULT 0, end_value REAL DEFAULT 0, loss REAL DEFAULT 0, UNIQUE(store, category, month))",
        "CREATE TABLE IF NOT EXISTS purchases (id INTEGER PRIMARY KEY AUTOINCREMENT, date TEXT NOT NULL, supplier TEXT, shop TEXT, category TEXT, doc_no TEXT, amount REAL DEFAULT 0, period INTEGER DEFAULT 0, due_date TEXT, status TEXT DEFAULT '未付', month TEXT NOT NULL)",
        "CREATE TABLE IF NOT EXISTS expenses (id INTEGER PRIMARY KEY AUTOINCREMENT, date TEXT NOT NULL, big_cat TEXT, detail TEXT, payee TEXT, doc_no TEXT, amount REAL DEFAULT 0, pay_method TEXT, shop TEXT, month TEXT NOT NULL)",
        "CREATE TABLE IF NOT EXISTS sales_detail (id INTEGER PRIMARY KEY AUTOINCREMENT, month TEXT NOT NULL, for_month TEXT NOT NULL, date TEXT, amount REAL DEFAULT 0, note TEXT)",
        "CREATE TABLE IF NOT EXISTS debts (id INTEGER PRIMARY KEY AUTOINCREMENT, supplier TEXT NOT NULL, category TEXT, importance TEXT, total_debt REAL DEFAULT 0, repaid REAL DEFAULT 0, age_months INTEGER DEFAULT 0, note TEXT)",
        "CREATE TABLE IF NOT EXISTS loss_items (id INTEGER PRIMARY KEY AUTOINCREMENT, month TEXT NOT NULL, amount REAL DEFAULT 0, note TEXT)",
        "CREATE TABLE IF NOT EXISTS repayments (id INTEGER PRIMARY KEY AUTOINCREMENT, debt_id INTEGER, month TEXT, amount REAL DEFAULT 0, FOREIGN KEY (debt_id) REFERENCES debts(id))",
        "CREATE TABLE IF NOT EXISTS month_loss (id INTEGER PRIMARY KEY, month TEXT UNIQUE, loss REAL DEFAULT 0)",
        "CREATE TABLE IF NOT EXISTS cash_flow (month TEXT PRIMARY KEY, initial_cash REAL DEFAULT 0, note TEXT)",
    ]
    for sql in tables:
        db.execute(sql)
    # 已有数据库补充 for_month 字段
    try:
        db.execute("ALTER TABLE sales_detail ADD COLUMN for_month TEXT DEFAULT ''")
    except Exception:
        pass
    db.execute("UPDATE sales_detail SET for_month=month WHERE for_month='' OR for_month IS NULL")
    db.commit()
    # —— 债务表保持空，由管理员在 /api/debts 或前端「债务管理」页录入 ——
    # 默认当前月份
    cur = db.execute("SELECT value FROM meta WHERE key='current_month'").fetchone()
    if not cur:
        db.execute("INSERT INTO meta VALUES ('current_month', ?)",
                   (datetime.now().strftime('%Y-%m'),))
    db.commit()

with app.app_context():
    init_db()

# ═══════════════════════════════════════════════════
# 工具
# ═══════════════════════════════════════════════════

def prev_month(m):
    y, mo = m.split('-')
    y, mo = int(y), int(mo)
    if mo == 1: return f"{y-1}-12"
    return f"{y}-{mo-1:02d}"

def get_month():
    db = get_db()
    r = db.execute("SELECT value FROM meta WHERE key='current_month'").fetchone()
    return r['value'] if r else datetime.now().strftime('%Y-%m')

def calc_profit(db, month):
    # ─── 0. 动态获取系统设置的「初始月份」与「历史回款关键字」 ───
    init_row = db.execute("SELECT value FROM meta WHERE key='system_init_month'").fetchone()
    system_init_month = init_row['value'] if init_row else '2026-05'
    kw_row = db.execute("SELECT value FROM meta WHERE key='old_debt_keyword'").fetchone()
    old_debt_keyword = kw_row['value'] if kw_row else '收回历史欠款'

    # ─── 1. 归属月正常销售收入（排除历史回款，防止利润虚高） ───
    normal_sale_row = db.execute(
        "SELECT COALESCE(SUM(amount),0) FROM sales_detail WHERE for_month=? AND (note NOT LIKE '%' || ? || '%' OR note IS NULL)",
        (month, old_debt_keyword)
    ).fetchone()
    sales_total = normal_sale_row[0] or 0

    # ─── 2. 历史老账回笼现金 ───
    old_debt_back = db.execute(
        "SELECT COALESCE(SUM(amount),0) FROM sales_detail WHERE for_month=? AND note LIKE '%' || ? || '%'",
        (month, old_debt_keyword)
    ).fetchone()[0] or 0

    prev_m = prev_month(month)
    purchased_total = db.execute("SELECT COALESCE(SUM(amount),0) FROM purchases WHERE month=?", (month,)).fetchone()[0] or 0
    expense_total = db.execute("SELECT COALESCE(SUM(amount),0) FROM expenses WHERE month=?", (month,)).fetchone()[0] or 0
    inv = db.execute("SELECT COALESCE(SUM(end_value),0) FROM inventory WHERE month=?", (month,)).fetchone()[0] or 0
    prev_inv = db.execute("SELECT COALESCE(SUM(end_value),0) FROM inventory WHERE month=?", (prev_m,)).fetchone()[0] or 0
    loss = db.execute("SELECT COALESCE(SUM(amount),0) FROM loss_items WHERE month=?", (month,)).fetchone()[0] or 0

    cogs = prev_inv + purchased_total - inv - loss
    if cogs < 0: cogs = 0
    net_profit = sales_total - cogs - expense_total

    # ─── 3. 还款资金池动态模型 ───
    if month == system_init_month:
        repay_pool = (sales_total + old_debt_back) - (purchased_total + expense_total)
        if repay_pool < 0: repay_pool = 0
    else:
        repay_pool = (net_profit * 0.3 if net_profit > 0 else 0) + old_debt_back

    return {
        'sales_total': round(sales_total, 2),
        'start_inventory': round(prev_inv, 2),
        'purchase_total': round(purchased_total, 2),
        'end_inventory': round(inv, 2),
        'loss_total': round(loss, 2),
        'loss': round(loss, 2),
        'cogs': round(cogs, 2),
        'expense_total': round(expense_total, 2),
        'profit': round(net_profit, 2),
        'reserve': round(net_profit * 0.25, 2),
        'repay_pool': round(repay_pool, 2),
        'old_debt_back': round(old_debt_back, 2),
        'is_init_month': month == system_init_month
    }

def r2d(r): return dict(r) if r else {}

# ═══════════════════════════════════════════════════
# 路由
# ═══════════════════════════════════════════════════

@app.route('/')
@login_required
def index(): return render_template('index.html')

@app.route('/api/stores', methods=['GET', 'POST'])
@login_required
def api_stores():
    db = get_db()
    default_stores = ['门店一', '门店二', '门店三', '总仓库']
    if request.method == 'GET':
        rows = db.execute("SELECT value FROM meta WHERE key LIKE 'store_name_%' ORDER BY key").fetchall()
        if not rows:
            return jsonify(default_stores)
        return jsonify([r['value'] for r in rows])
    d = request.get_json(force=True) or {}
    for i, name in enumerate(d.get('stores', [])):
        db.execute("INSERT OR REPLACE INTO meta (key, value) VALUES (?,?)",
                   (f'store_name_{i}', name))
    db.commit()
    return jsonify({'ok': True})

@app.route('/api/profit')
@login_required
def api_profit():
    db = get_db()
    m = request.args.get('month') or get_month()
    return jsonify(calc_profit(db, m))

@app.route('/api/debts', methods=['GET', 'POST', 'PUT', 'DELETE'])
@login_required
def api_debts():
    db = get_db()
    if request.method == 'GET':
        rows = db.execute("SELECT * FROM debts ORDER BY id").fetchall()
        return jsonify([r2d(r) for r in rows])
    d = request.get_json(force=True) or {}
    if request.method == 'DELETE':
        db.execute("DELETE FROM debts WHERE id=?", (d.get('id'),))
        db.commit(); return jsonify({'ok': True})
    db.execute('''INSERT OR REPLACE INTO debts (id,supplier,category,importance,total_debt,repaid,age_months,note)
                  VALUES (?,?,?,?,?,?,?,?)''',
               (d.get('id'), d.get('supplier',''), d.get('category',''), d.get('importance',''),
                float(d.get('total_debt',0) or 0), float(d.get('repaid',0) or 0), int(d.get('age_months',0) or 0), d.get('note','')))
    db.commit(); return jsonify({'ok': True})

@app.route('/api/debt-progress')
@login_required
def api_debt_progress():
    db = get_db()
    debts = db.execute("SELECT * FROM debts ORDER BY id").fetchall()
    repayments = db.execute("SELECT * FROM repayments ORDER BY id").fetchall()
    result = []
    for debt in debts:
        paid = sum(r['amount'] for r in repayments if r['debt_id'] == debt['id']) or 0
        result.append({**r2d(debt), 'paid': paid, 'remaining': debt['total_debt'] - paid})
    return jsonify(result)

@app.route('/api/purchases', methods=['GET', 'POST', 'PUT', 'DELETE'])
@login_required
def api_purchases():
    db = get_db()
    m = request.args.get('month') or get_month()
    if request.method == 'GET':
        rows = db.execute("SELECT * FROM purchases WHERE month=? ORDER BY date DESC, id DESC",(m,)).fetchall()
        return jsonify([r2d(r) for r in rows])
    d = request.get_json(force=True) or {}
    date_str = (d.get('date') or '').strip()
    month_from_date = date_str[:7] if len(date_str) >= 7 and date_str[4:5] == '-' else ''
    month_used = (d.get('month') or '').strip() or request.args.get('month', '').strip() or month_from_date or m
    if request.method == 'POST':
        db.execute('''INSERT INTO purchases (date,supplier,shop,category,doc_no,amount,period,status,month)
                      VALUES (?,?,?,?,?,?,?,?,?)''',
                   (d.get('date'), d.get('supplier',''), d.get('shop',''), d.get('category',''),
                    d.get('doc_no',''), float(d.get('amount',0) or 0), int(d.get('period',0) or 0),
                    d.get('status','未付'), month_used))
        db.commit(); return jsonify({'ok': True})
    if request.method == 'PUT':
        id = d.get('id')
        if not id: return jsonify({'ok': False, 'error': '缺少id'})
        updates = []
        args = []
        for field in ('date', 'shop', 'status', 'supplier', 'category', 'doc_no', 'amount', 'period'):
            if field in d and d[field] is not None:
                updates.append(f"{field}=?")
                args.append(d[field])
        if 'date' in d and d.get('date'):
            updates.append("month=?")
            args.append(d['date'][:7])
        if updates:
            db.execute(f"UPDATE purchases SET {','.join(updates)} WHERE id=?", (*args, id))
            db.commit()
        return jsonify({'ok': True})
    db.execute("DELETE FROM purchases WHERE id=?",(d.get('id'),)); db.commit()
    return jsonify({'ok': True})

@app.route('/api/expenses', methods=['GET', 'POST', 'PUT', 'DELETE'])
@login_required
def api_expenses():
    db = get_db()
    m = request.args.get('month') or get_month()
    if request.method == 'GET':
        rows = db.execute("SELECT * FROM expenses WHERE month=? ORDER BY date DESC, id DESC",(m,)).fetchall()
        return jsonify([r2d(r) for r in rows])
    d = request.get_json(force=True) or {}
    date_str = (d.get('date') or '').strip()
    month_from_date = date_str[:7] if len(date_str) >= 7 and date_str[4:5] == '-' else ''
    month_used = (d.get('month') or '').strip() or request.args.get('month', '').strip() or month_from_date or m
    if request.method == 'POST':
        db.execute('''INSERT INTO expenses (date,big_cat,detail,payee,doc_no,amount,pay_method,shop,month)
                      VALUES (?,?,?,?,?,?,?,?,?)''',
                   (d.get('date'), d.get('big_cat',''), d.get('detail',''),
                    d.get('payee',''), d.get('doc_no',''), float(d.get('amount',0) or 0),
                    d.get('pay_method',''), d.get('shop',''), month_used))
        db.commit(); return jsonify({'ok': True})
    if request.method == 'PUT':
        id = d.get('id')
        if not id: return jsonify({'ok': False, 'error': '缺少id'})
        updates = []
        args = []
        for field in ('date', 'shop', 'status', 'big_cat', 'detail', 'payee', 'doc_no', 'amount', 'pay_method'):
            if field in d and d[field] is not None:
                updates.append(f"{field}=?")
                args.append(d[field])
        if 'date' in d and d.get('date'):
            updates.append("month=?")
            args.append(d['date'][:7])
        if updates:
                args.append(d[field])
        if updates:
            db.execute(f"UPDATE expenses SET {','.join(updates)} WHERE id=?", (*args, id))
            db.commit()
        return jsonify({'ok': True})
    db.execute("DELETE FROM expenses WHERE id=?",(d.get('id'),)); db.commit()
    return jsonify({'ok': True})

@app.route('/api/inventory', methods=['GET', 'POST'])
@login_required
def api_inventory():
    db = get_db()
    m = request.args.get('month') or get_month()
    if request.method == 'GET':
        store_rows = db.execute("SELECT value FROM meta WHERE key LIKE 'store_name_%' ORDER BY key").fetchall()
        stores = [r['value'] for r in store_rows] if store_rows else ['门店一', '门店二', '门店三', '总仓库']
        cats = ['猪肉/排骨','牛肉/内脏','叶菜类','根茎类','禽类','冻品水产','调料干货','其他']
        result = {}
        for store in stores:
            result[store] = []
            for cat in cats:
                row = db.execute("SELECT * FROM inventory WHERE store=? AND category=? AND month=?",(store, cat, m)).fetchone()
                if row:
                    result[store].append(r2d(row))
                else:
                    result[store].append({'store': store, 'category': cat, 'month': m,
                                         'prev_stock': 0, 'purchased': 0, 'sold_estimate': 0,
                                         'end_stock': 0, 'unit_price': 0, 'end_value': 0, 'loss': 0})
        return jsonify(result)
    d = request.get_json(force=True) or {}
    try:
        store = d.get('store', '')
        category = d.get('category', '')
        end_val = float(d.get('end_value', 0) or 0)
        month_used = d.get('month', '').strip() or request.args.get('month', '').strip() or get_month()
        if not store or not category:
            return jsonify({'ok': False, 'error': 'store/category required'}), 400
        db.execute('''INSERT OR REPLACE INTO inventory (store,category,month,end_value)
                      VALUES (?,?,?,?)''', (store, category, month_used, end_val))
        db.commit()
        return jsonify({'ok': True, 'store': store, 'month': month_used, 'end_value': end_val})
    except Exception as ex:
        return jsonify({'ok': False, 'error': str(ex)}), 500

@app.route('/api/inventory-loss', methods=['GET', 'POST'])
@login_required
def api_inventory_loss():
    db = get_db()
    m = request.args.get('month') or get_month()
    if request.method == 'GET':
        row = db.execute("SELECT loss FROM month_loss WHERE month=?",(m,)).fetchone()
        return jsonify({'loss': row['loss'] if row else 0})
    d = request.get_json(force=True) or {}
    month_used = d.get('month', '').strip() or request.args.get('month', '').strip() or get_month()
    db.execute("INSERT OR REPLACE INTO month_loss (month, loss) VALUES (?,?)",
               (month_used, float(d.get('loss', 0) or 0)))
    db.commit(); return jsonify({'ok': True, 'month': month_used})

@app.route('/api/loss-items', methods=['GET', 'POST'])
@login_required
def api_loss_items():
    db = get_db()
    m = request.args.get('month') or get_month()
    if request.method == 'GET':
        rows = db.execute("SELECT * FROM loss_items WHERE month=? ORDER BY id", (m,)).fetchall()
        return jsonify([r2d(r) for r in rows])
    d = request.get_json(force=True) or {}
    month_used = d.get('month', '').strip() or request.args.get('month', '').strip() or m
    db.execute("INSERT INTO loss_items (month, amount, note) VALUES (?,?,?)",
               (month_used, float(d.get('amount', 0) or 0), d.get('note', '')))
    db.commit()
    return jsonify({'ok': True})

@app.route('/api/loss-items/<int:id>', methods=['DELETE'])
@login_required
def api_loss_items_delete(id):
    db = get_db()
    db.execute("DELETE FROM loss_items WHERE id=?", (id,))
    db.commit()
    return jsonify({'ok': True})

@app.route('/api/cash-flow', methods=['GET', 'POST'])
@login_required
def api_cash_flow():
    db = get_db()
    m = request.args.get('month') or get_month()
    if request.method == 'GET':
        row = db.execute("SELECT * FROM cash_flow WHERE month=?", (m,)).fetchone()
        profit = calc_profit(db, m)
        return jsonify({
            'initial_cash': row['initial_cash'] if row else 0,
            'note': row['note'] if row else '',
            'sales_total': profit['sales_total'],
            'purchase_total': profit['purchase_total'],
            'expense_total': profit['expense_total'],
            'free_cash': profit['repay_pool']
        })
    d = request.get_json(force=True) or {}
    month_used = d.get('month', '').strip() or request.args.get('month', '').strip() or m
    db.execute("INSERT OR REPLACE INTO cash_flow (month, initial_cash, note) VALUES (?,?,?)",
               (month_used, float(d.get('initial_cash', 0) or 0), d.get('note', '')))
    db.commit()
    return jsonify({'ok': True})

@app.route('/api/sales-cash')
@login_required
def api_sales_cash():
    """实际到账金额（按收款月份统计），用于现金流标签页"""
    db = get_db()
    m = request.args.get('month') or get_month()
    row = db.execute("SELECT COALESCE(SUM(amount),0) as total FROM sales_detail WHERE month=?",(m,)).fetchone()
    return jsonify({'month': m, 'cash_received': row['total'] or 0})

@app.route('/api/sales-detail', methods=['GET','POST'])
@login_required
def api_sales_detail():
    db = get_db()
    m = request.args.get('month') or get_month()
    if request.method == 'GET':
        rows = db.execute("SELECT * FROM sales_detail WHERE month=? ORDER BY id",(m,)).fetchall()
        return jsonify([r2d(r) for r in rows])
    try:
        d = request.get_json(force=True) or {}
    except Exception:
        try:
            d = request.json or {}
        except Exception:
            d = {}
    amount = float(d.get('amount', 0) or 0)
    for_month = d.get('for_month', m).strip() or m
    db.execute("INSERT INTO sales_detail (month, for_month, date, amount, note) VALUES (?,?,?,?,?)",
               (m, for_month, for_month, amount, d.get('note','')))
    db.commit()
    return jsonify({'ok': True, 'amount': amount, 'month': m, 'for_month': for_month})

@app.route('/api/sales-detail/<int:id>', methods=['DELETE'])
@login_required
def api_sales_detail_delete(id):
    db = get_db()
    db.execute("DELETE FROM sales_detail WHERE id=?", (id,))
    db.commit()
    return jsonify({'ok': True})

@app.route('/api/repayments', methods=['GET', 'POST'])
@login_required
def api_repayments():
    db = get_db()
    if request.method == 'GET':
        rows = db.execute("SELECT * FROM repayments ORDER BY debt_id").fetchall()
        return jsonify([r2d(r) for r in rows])
    d = request.get_json(force=True) or {}
    month_used = d.get('month', '').strip() or request.args.get('month', '').strip() or get_month()
    db.execute("INSERT OR REPLACE INTO repayments (debt_id, month, amount) VALUES (?,?,?)",
               (d.get('debt_id'), month_used, float(d.get('amount', 0) or 0)))
    db.commit(); return jsonify({'ok': True})

@app.route('/api/repay-pool')
@login_required
def api_repay_pool():
    db = get_db()
    m = request.args.get('month') or get_month()
    profit = calc_profit(db, m)
    repay_pool = profit['repay_pool']
    debts = db.execute("SELECT * FROM debts ORDER BY id").fetchall()
    total_debt = sum(r['total_debt'] for r in debts) or 1
    total_repaid = sum(r2d(r).get('repaid', 0) or 0 for r in debts)
    suppliers = []
    for d in debts:
        ratio = d['total_debt'] / total_debt
        base = round(repay_pool * ratio, 2)
        suppliers.append({'id': d['id'], 'supplier': d['supplier'],
                         'total_debt': d['total_debt'], 'repaid': r2d(d).get('repaid', 0),
                         'ratio': round(ratio, 4),
                         'base_allocation': base, 'adjustment': 0, 'final_allocation': base})
    return jsonify({'repay_pool': repay_pool, 'total_debt': total_debt, 'total_repaid': total_repaid, 'total_remaining': total_debt - total_repaid, 'suppliers': suppliers})

# ──────────────────────────────────────────────────
# Excel 导入接口
# ──────────────────────────────────────────────────
def _normalize(s):
    """去除空白、括号、书名号，全角转半角"""
    if s is None: return ''
    s = str(s).strip().replace('（','(').replace('）',')').replace(' ','')
    # 全角字母数字转半角
    s = s.encode('utf-8').decode('utf-8')
    import unicodedata
    return ''.join(unicodedata.normalize('NFKC', s))

def _match_col(cols, *candidates):
    """模糊匹配列名，返回匹配到的列名或None"""
    cols_lower = {c.lower(): c for c in cols}
    for cand in candidates:
        cand_l = cand.lower()
        if cand_l in cols_lower:
            return cols_lower[cand_l]
        # 模糊匹配：包含关键词即可
        for col in cols:
            if cand_l in col.lower():
                return col
    return None

def _safe_float(v, default=0.0):
    try: return float(str(v).replace(',','').replace(' ','')) if v not in (None,'','-','nan') else default
    except: return default

def _safe_int(v, default=0):
    try: return int(float(str(v).replace(',','').replace(' ',''))) if v not in (None,'','-','nan') else default
    except: return default

def _date_str(v):
    """返回 YYYY-MM-DD 格式字符串"""
    if not v or str(v) in ('nan',''): return ''
    v = str(v).strip()
    # 已经是 YYYY-MM-DD
    if re.match(r'\d{4}-\d{2}-\d{2}', v): return v[:10]
    # YYYY/MM/DD
    m = re.match(r'(\d{4})[/\-](\d{1,2})[/\-](\d{1,2})', v)
    if m: return f"{m.group(1)}-{m.group(2).zfill(2)}-{m.group(3).zfill(2)}"
    # Excel 序列号
    try:
        t = datetime.today()
        d = datetime(1899,12,30) + pd.Timedelta(days=float(v))
        return d.strftime('%Y-%m-%d')
    except: pass
    return v[:10] if len(v) >= 10 else v

PURCHASE_COLS_MAP = {
    'date':       ['日期','date'],
    'supplier':   ['供货商','供应商','supplier'],
    'shop':       ['店铺','门店','采购店铺','shop'],
    'category':   ['品类','分类','category'],
    'doc_no':     ['单据','单据编号','doc_no','凭证'],
    'amount':     ['金额','进货金额','amount','货款'],
    'period':     ['账期','付款账期','period','days'],
    'due_date':   ['到期日','应付日期','due_date','due'],
    'status':     ['状态','付款状态','status'],
}
EXPENSE_COLS_MAP = {
    'date':       ['日期','date'],
    'big_cat':    ['大类','费用大类','big_cat','类别'],
    'detail':     ['明细','费用明细','detail','描述'],
    'payee':      ['收款方','收款人','payee','户名'],
    'doc_no':     ['单据','单据编号','doc_no','凭证'],
    'amount':     ['金额','费用金额','amount'],
    'pay_method': ['付款方式','支付方式','pay_method','方式'],
    'shop':       ['店铺','门店','shop'],
}

@app.route('/api/import', methods=['POST'])
@login_required
def api_import():
    """接收 Excel 文件，type=expenses|purchases"""
    file = request.files.get('file')
    imp_type = request.form.get('type', '')   # 'expenses' or 'purchases'
    month_override = request.form.get('month', '').strip()
    if not file: return jsonify({'ok':False,'error':'未上传文件'}), 400
    if imp_type not in ('expenses','purchases'): return jsonify({'ok':False,'error':'type无效'}), 400

    try:
        df = pd.read_excel(file, header=0, engine='openpyxl')
    except Exception as ex:
        return jsonify({'ok':False,'error':'Excel读取失败: '+str(ex)}), 400

    df.columns = [str(c).strip() for c in df.columns]
    # 去除空行
    df = df.dropna(how='all')

    col_map = PURCHASE_COLS_MAP if imp_type == 'purchases' else EXPENSE_COLS_MAP
    mapped = {}
    for field, candidates in col_map.items():
        matched = _match_col(df.columns, *candidates)
        mapped[field] = matched

    db = get_db()
    imported, skipped = 0, 0
    errors = []

    for _, row in df.iterrows():
        try:
            rec = {}
            for field, col in mapped.items():
                if col and col in df.columns:
                    rec[field] = str(row[col]).strip() if pd.notna(row[col]) else ''
                else:
                    rec[field] = ''

            # 日期
            date_val = _date_str(rec.get('date',''))
            if not date_val:
                skipped += 1; continue

            # 金额
            amount = _safe_float(rec.get('amount', 0))
            if amount <= 0:
                skipped += 1; continue

            # 月份
            month = month_override
            if not month:
                m = re.match(r'(\d{4})-(\d{2})', date_val)
                month = f"{m.group(1)}-{m.group(2)}" if m else get_month()

            if imp_type == 'purchases':
                doc_no   = rec.get('doc_no','')
                supplier = rec.get('supplier','其他')
                shop     = rec.get('shop','总店')
                category = rec.get('category','其他')
                period   = _safe_int(rec.get('period', 0))
                status   = rec.get('status','未付') if rec.get('status') else '未付'
                due_date = rec.get('due_date','')
                db.execute('''INSERT INTO purchases (date,supplier,shop,category,doc_no,amount,period,due_date,status,month)
                              VALUES (?,?,?,?,?,?,?,?,?,?)''',
                           (date_val, supplier, shop, category, doc_no, amount, period, due_date, status, month))
            else:
                big_cat  = rec.get('big_cat','其他')
                detail   = rec.get('detail','')
                payee    = rec.get('payee','')
                doc_no   = rec.get('doc_no','')
                pay_meth = rec.get('pay_method','')
                shop     = rec.get('shop','')
                db.execute('''INSERT INTO expenses (date,big_cat,detail,payee,doc_no,amount,pay_method,shop,month)
                              VALUES (?,?,?,?,?,?,?,?,?)''',
                           (date_val, big_cat, detail, payee, doc_no, amount, pay_meth, shop, month))
            imported += 1
        except Exception as ex:
            skipped += 1
            if len(errors) < 5: errors.append(str(ex))

    db.commit()
    return jsonify({'ok':True, 'imported':imported, 'skipped':skipped, 'errors':errors})


# ──────────────────────────────────────────────────
# OCR 识别接口（依赖顶层已导入的 tempfile / subprocess / json）
# ──────────────────────────────────────────────────
# MiniMax API Key（可在 platform.minimaxi.com 获取）
_MINIMAX_API_KEY = os.environ.get('MINIMAX_API_KEY', '')

@app.route('/api/ocr', methods=['POST'])
@login_required
def api_ocr():
    file = request.files.get('file')
    if not file: return jsonify({'ok':False,'error':'no file uploaded'}), 400

    import uuid, os
    media_dir = '/opt/sales-web/media'
    os.makedirs(media_dir, exist_ok=True)
    ext = os.path.splitext(file.filename)[1] if file.filename else '.jpg'
    saved_filename = uuid.uuid4().hex + ext
    saved_path = os.path.join(media_dir, saved_filename)
    file.seek(0)
    file.save(saved_path)

    with open(saved_path, 'rb') as f:
        img_bytes = f.read()

    # OCR key 来自 _secrets.get_ocr_space_key()（环境变量 → secrets.json → 启动时 input）
    # 启动时若未配置则为空字符串，OCR 调用会被 OCR 服务拒绝，前端会看到错误
    ocr_key = app.config.get('OCR_SPACE_KEY', '')

    try:
        ocr_resp = _http.post(
            'https://api.ocr.space/parse/image',
            files={'file': (saved_filename, img_bytes, file.content_type or 'image/jpeg')},
            data={'apikey': ocr_key, 'language': 'chs', 'isOverlayRequired': 'false'},
            timeout=30
        )
        ocr_data = ocr_resp.json()
    except Exception as ex:
        return jsonify({'ok':False,'error':'OCR failed: '+str(ex)}), 200

    if ocr_resp.status_code != 200:
        return jsonify({'ok':False,'error':str(ocr_data), 'status':ocr_resp.status_code}), 200
    parsed_results = ocr_data.get('ParsedResults')
    if not parsed_results:
        err_str = ' '.join(ocr_data.get('ErrorMessage', ['unknown']))
        return jsonify({'ok':False,'error':err_str, 'raw':str(ocr_data)[:300]}), 200
    raw_text = parsed_results[0].get('ParsedText', '').strip()

    result = _parse_ocr_text(raw_text)
    return jsonify(result)

import re

def _parse_ocr_text(raw_text: str):
    """Parse OCR raw text into form fields using pure Python regex."""
    text = raw_text.strip()
    result = {
        "date": "", "supplier": "", "shop": "总仓库", "category": "肉类",
        "doc_no": "", "amount": 0, "period": 0, "status": "未付", "raw_text": text[:100]
    }

    # Amount: priority 1. '195元 欠' or '欠 195元'
    m = re.search(r'(\d+(?:,\d{3})*(?:\.\d+)?)\s*元[^\d]*欠', text)
    if not m: m = re.search(r'欠[^\d]*(\d+(?:,\d{3})*(?:\.\d+)?)\s*元', text)
    if not m: m = re.search(r'(?:合计|总计|金额|应付)[：:]?\s*(\d+(?:,\d{3})*(?:\.\d+)?)', text)
    if not m:
        all_amounts = re.findall(r'(\d+(?:,\d{3})*(?:\.\d+)?)\s*元', text)
        if all_amounts:
            try: result["amount"] = float(all_amounts[-1].replace(",", ""))
            except: pass
            m = None
    if m:
        try: result["amount"] = float(m.group(1).replace(",", ""))
        except: pass

    # Status
    result["status"] = "未付" if re.search(r'(欠|未付|记账|未结)', text) else "已付"

    # Supplier: N号店名, XX商/贸/批发/供应商
    m = re.search(r'(\d+号[^\s\d]{1,8})', text)
    if m: result["supplier"] = m.group(1)
    else:
        m = re.search(r'([\u4e00-\u9fff]{1,4}(?:店|商|贸|批发|供应商)[^\s\d,，。]{0,6})', text)
        if m: result["supplier"] = m.group(1)

    # Category
    for kw in ['牛腩','牛肋条','牛腱','猪肉','排骨','羊肉','蔬菜','牛肉','鸡','水产','卤味','冻品','豆制品']:
        if kw in text: result["category"] = kw; break

    # Date: N号M日, M/N, M-N
    m = re.search(r'(\d{1,2})[号/-](\d{1,2})', text)
    if m: result["date"] = "2026-{}-{}".format(m.group(1).zfill(2), m.group(2).zfill(2))
    else:
        m = re.search(r'(\d{4})[/-](\d{1,2})[/-](\d{1,2})', text)
        if m: result["date"] = "{}-{}-{}".format(m.group(1), m.group(2).zfill(2), m.group(3).zfill(2))

    # Period: 记账30天
    m = re.search(r'(?:记账|欠款|账期)[：:]\s*(\d+)\s*天', text)
    if m:
        try: result["period"] = int(m.group(1))
        except: pass

    return {"ok": True, "data": result}

if __name__ == '__main__':
    app.run(host='0.0.0.0', port=5000, threaded=True, use_reloader=False)
