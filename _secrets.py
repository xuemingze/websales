# -*- coding: utf-8 -*-
"""
_secrets.py — 统一密钥/账号加载工具
─────────────────────────────────────────
三级回退策略（每项独立）：
  1. 环境变量（部署友好）
  2. 本地 secrets.json（开发友好，gitignore 掉）
  3. 启动时 input() 弹出输入（首次运行）
─────────────────────────────────────────
所有写入 secrets.json 的密码会先 SHA256 哈希后再落盘，文件本身也是 600 权限。

依赖：标准库，无第三方。
"""

import os
import sys
import json
import getpass
import hashlib
import tempfile
from pathlib import Path

# 配置文件统一放在项目根目录的 secrets.json（不进 git）
_CONFIG_DIR = Path(__file__).resolve().parent
_SECRETS_FILE = _CONFIG_DIR / "secrets.json"
_USERS_FILE = _CONFIG_DIR / "users.json"

# 密码哈希——和 app.py 里的 login 逻辑保持一致
def _hash_password(plain: str) -> str:
    return hashlib.sha256(plain.encode("utf-8")).hexdigest()


def _load_json(path: Path, default: dict) -> dict:
    if not path.exists():
        return default
    try:
        with open(path, "r", encoding="utf-8") as f:
            return json.load(f)
    except (json.JSONDecodeError, OSError):
        return default


def _save_json(path: Path, data: dict, mode: int = 0o600) -> None:
    """原子写入：先写临时文件再 rename，避免半截文件"""
    fd, tmp = tempfile.mkstemp(prefix=".secrets_", dir=str(path.parent))
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            json.dump(data, f, ensure_ascii=False, indent=2)
        if hasattr(os, "chmod"):
            try:
                os.chmod(tmp, mode)
            except OSError:
                pass
        os.replace(tmp, path)
    except Exception:
        if os.path.exists(tmp):
            os.unlink(tmp)
        raise


def _prompt(label: str, secret: bool = False, allow_empty: bool = False) -> str:
    """跨平台弹出输入。secret=True 不回显（用 getpass），失败则回退到 input。"""
    sys.stdout.write(f"{label}: ")
    sys.stdout.flush()
    try:
        if secret:
            val = getpass.getpass("").strip()
        else:
            val = input("").strip()
    except (EOFError, KeyboardInterrupt):
        sys.stdout.write("\n[ABORT] 输入被中断，配置未保存。\n")
        sys.exit(1)
    if not val and not allow_empty:
        sys.stdout.write(f"  [WARN] {label} 不能为空，请重新输入。\n")
        return _prompt(label, secret=secret, allow_empty=allow_empty)
    return val


# ═══════════════════════════════════════════════════
# Flask SECRET_KEY
# ═══════════════════════════════════════════════════
def get_flask_secret() -> str:
    """获取 Flask session 加密密钥"""
    # 1. 环境变量优先
    env_val = os.environ.get("FLASK_SECRET_KEY")
    if env_val:
        return env_val

    # 2. 本地 JSON
    cfg = _load_json(_SECRETS_FILE, {})
    if cfg.get("flask_secret_key"):
        return cfg["flask_secret_key"]

    # 3. 弹出输入；空输入则随机生成 32 字节密钥（推荐）
    sys.stdout.write("\n[SETUP] 首次运行需要配置 Flask SECRET_KEY\n")
    sys.stdout.write("        留空将自动生成随机 32 字节密钥（推荐）\n")
    user_input = _prompt("  请输入 Flask SECRET_KEY（回车随机生成）", allow_empty=True)
    if not user_input:
        user_input = hashlib.sha256(os.urandom(32)).hexdigest()
        sys.stdout.write(f"  [OK] 已自动生成: {user_input[:8]}…（完整密钥见 secrets.json）\n")

    cfg["flask_secret_key"] = user_input
    _save_json(_SECRETS_FILE, cfg)
    return user_input


# ═══════════════════════════════════════════════════
# OCR.space API Key
# ═══════════════════════════════════════════════════
def get_ocr_space_key() -> str:
    """获取 OCR.space API key"""
    env_val = os.environ.get("OCR_SPACE")
    if env_val:
        return env_val

    cfg = _load_json(_SECRETS_FILE, {})
    if cfg.get("ocr_space_key"):
        return cfg["ocr_space_key"]

    sys.stdout.write("\n[SETUP] 首次运行需要配置 OCR.space API Key\n")
    sys.stdout.write("        （用于送货单 OCR 识别；没有可留空跳过）\n")
    user_input = _prompt("  请输入 OCR.space API Key", allow_empty=True)
    if not user_input:
        user_input = ""
        sys.stdout.write("  [WARN] 未配置 OCR key，送货单 OCR 功能将不可用。\n")

    cfg["ocr_space_key"] = user_input
    _save_json(_SECRETS_FILE, cfg)
    return user_input


# ═══════════════════════════════════════════════════
# 公司名（登录页 logo / 标题 / title）
# ═══════════════════════════════════════════════════
def get_company_name(default: str = "进销存管理系统") -> str:
    """获取公司名（登录页展示用）

    三级回退：环境变量 COMPANY_NAME → secrets.json → 启动时 input() → 默认占位
    """
    env_val = os.environ.get("COMPANY_NAME")
    if env_val:
        return env_val

    cfg = _load_json(_SECRETS_FILE, {})
    if cfg.get("company_name"):
        return cfg["company_name"]

    sys.stdout.write("\n[SETUP] 首次运行：配置公司名（登录页 logo / 标题）\n")
    sys.stdout.write(f"        留空将使用默认: 「{default}」\n")
    user_input = _prompt("  请输入公司名", allow_empty=True)
    if not user_input:
        user_input = default
        sys.stdout.write(f"  [OK] 使用默认公司名: {default}\n")

    cfg["company_name"] = user_input
    _save_json(_SECRETS_FILE, cfg)
    return user_input


# ═══════════════════════════════════════════════════
# 用户账号/密码
# ═══════════════════════════════════════════════════
def get_users() -> dict:
    """
    返回 {username: sha256_hash} 字典
    """
    # 1. 环境变量优先（格式：USERS_JSON='{"admin": "<sha256>"}'）
    env_val = os.environ.get("USERS_JSON")
    if env_val:
        try:
            data = json.loads(env_val)
            if isinstance(data, dict) and data:
                return data
        except json.JSONDecodeError:
            pass

    # 2. 本地 users.json
    cfg = _load_json(_USERS_FILE, {})
    if cfg.get("users"):
        return cfg["users"]

    # 3. 弹出输入，首次注册一个管理员账号
    sys.stdout.write("\n[SETUP] 首次运行需要创建管理员账号\n")
    sys.stdout.write("        至少 1 个账号，可创建多个（用 Ctrl+C 中止）\n")
    users = {}
    while True:
        username = _prompt("  请输入账号（留空结束添加）", allow_empty=True)
        if not username:
            if not users:
                sys.stdout.write("  [WARN] 至少需要 1 个账号，请继续添加。\n")
                continue
            break
        if username in users:
            sys.stdout.write(f"  [WARN] 账号 {username} 已存在，跳过。\n")
            continue
        password = _prompt(f"  请输入 [{username}] 的密码", secret=True)
        confirm = _prompt(f"  请再输入一次 [{username}] 的密码确认", secret=True)
        if password != confirm:
            sys.stdout.write("  [ERROR] 两次密码不一致，请重新输入。\n")
            continue
        users[username] = _hash_password(password)
        sys.stdout.write(f"  [OK] 账号 [{username}] 已添加。\n")
        again = _prompt("  是否继续添加更多账号？(y/N)", allow_empty=True)
        if again.lower() != "y":
            break

    _save_json(_USERS_FILE, {"users": users})
    sys.stdout.write(f"  [OK] 已写入 {len(users)} 个账号到 users.json（已加入 .gitignore）\n")
    return users


def add_user(username: str, password: str) -> None:
    """供管理接口添加新账号用"""
    cfg = _load_json(_USERS_FILE, {})
    users = cfg.get("users", {})
    users[username] = _hash_password(password)
    cfg["users"] = users
    _save_json(_USERS_FILE, cfg)


# ═══════════════════════════════════════════════════
# 临时自检
# ═══════════════════════════════════════════════════
if __name__ == "__main__":
    print("== Flask SECRET_KEY ==")
    print(get_flask_secret()[:8] + "…")
    print("\n== OCR.space Key ==")
    print((get_ocr_space_key() or "(空)")[:8] + "…")
    print("\n== Users ==")
    print(list(get_users().keys()))
