# 进销账簿 Web（开源版）

> 一个用于多门店进销存、债务管理、利润核算的 Flask Web 系统。
> 仓库只包含**框架代码**，所有业务数据、密钥、账号由部署者自行配置。

## 快速开始

```bash
# 1. 安装依赖（Python 3.9+）
pip install flask requests pandas openpyxl werkzeug

# 2. 重建空数据库（仅首次需要）
python init_db.py
#   → 会要求输入 yes 二次确认

# 3. 启动服务
python app.py
#   → 首次运行会弹出输入：
#     [a] Flask SECRET_KEY（留空随机生成）
#     [b] OCR.space API Key（用于送货单 OCR，可留空）
#     [c] 管理员账号 + 密码
#   → 上述配置写入 secrets.json / users.json（已加入 .gitignore）

# 4. 浏览器访问
#   http://localhost:5000
#   用刚才创建的管理员账号登录
```

## 配置优先级

所有密钥/账号都遵循三级回退：

| 优先级 | 来源 | 适用场景 |
|---|---|---|
| 1️⃣ 环境变量 | `FLASK_SECRET_KEY` / `OCR_SPACE` / `USERS_JSON` | 生产部署 / CI |
| 2️⃣ 本地 JSON | `secrets.json` / `users.json` | 个人开发机 |
| 3️⃣ 启动时 `input()` | 终端交互 | 首次运行 / 重置 |

> 想重新配置？直接删除 `secrets.json` 和 `users.json`，重启服务时会再次弹出输入。

## 数据录入

- **门店名称**：前端「设置」页（调用 `/api/stores`）
- **债务（供货商/初始欠款）**：前端「债务管理」页（调用 `/api/debts`）
- **进货/费用**：前端录入或 Excel 导入（`/api/import`）
- **销货明细**：前端「销货」页（`/api/sales-detail`）
- **库存/损耗**：前端「库存」页

## 目录结构

```
.
├── app.py                # Flask 主程序
├── _secrets.py           # 密钥/账号加载工具
├── init_db.py            # 重建空数据库脚本
├── reset_db.py           # 清空业务数据（保留门店/债务）
├── start.py / stop.py    # Windows 下启停服务
├── test_api.py           # 登录 + 拉取 /api/profit 自检
├── test_profit.py        # 利润计算离线自检
├── check_db.py           # 库存表/月损耗表检查
├── fix_keyword.py        # 修复历史乱码的旧数据
├── inject_meta.py        # 注入 meta 配置项
├── write_bat.py          # 生成 Windows 重置 bat
├── auto_backup.sh        # Linux 自动备份脚本
├── templates/            # 前端 HTML
│   ├── login.html
│   └── index.html
├── static/               # 静态资源
└── backups/              # 备份目录（不入库，自动生成）
```

## 环境变量速查

详见 [`.env.example`](.env.example)。

## 许可证

本仓库仅含框架代码，按需自取。
