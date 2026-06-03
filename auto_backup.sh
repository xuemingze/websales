#!/bin/bash
# /opt/sales-web/auto_backup.sh
# 自动备份脚本：每晚 0 点将 sales-web 代码 + 数据库推送到 GitHub
# 由 cron 触发

set -e
cd /opt/sales-web

LOG_FILE="/opt/sales-web/backups/auto-backup.log"
ERR_FILE="/opt/sales-web/backups/auto-backup-error.log"
TS=$(date +'%Y-%m-%d %H:%M:%S')

log() {
    echo "[$TS] $1" >> "$LOG_FILE"
}

err() {
    echo "[$TS] $1" >> "$ERR_FILE"
    echo "[$TS] $1" >> "$LOG_FILE"
}

log "=== backup start ==="

# 1. 健康检查
if ! git rev-parse --git-dir > /dev/null 2>&1; then
    err "not a git repo, abort"
    exit 1
fi

# 2. 先 pull（防止 cron 启动期间有人手动 push）
if ! git pull --rebase --autostash origin main 2>>"$LOG_FILE"; then
    err "git pull failed, abort"
    exit 1
fi

# 3. 检查是否有变化
git add -A
if git diff --cached --quiet; then
    log "no changes, skip"
    exit 0
fi

# 4. 提交
COMMIT_MSG="auto-backup: $(date +'%Y-%m-%d %H:%M')"
if ! git commit -m "$COMMIT_MSG" 2>>"$LOG_FILE"; then
    err "git commit failed"
    exit 1
fi
log "committed: $COMMIT_MSG"

# 5. Push（重试 3 次）
RETRY=0
MAX_RETRY=3
until [ $RETRY -ge $MAX_RETRY ]; do
    RETRY=$((RETRY+1))
    if git push origin main 2>>"$LOG_FILE"; then
        log "pushed OK (attempt $RETRY)"
        exit 0
    fi
    log "push failed attempt $RETRY/$MAX_RETRY"
    sleep 30
done

err "push failed after $MAX_RETRY retries"
exit 1
