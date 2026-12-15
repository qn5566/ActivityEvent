#!/usr/bin/env bash
# 定時更新觀光署資料 → 離線翻譯 → 自動 commit 並 push 到 origin main
#
# 用法：
#   手動立即執行：bash scripts/cron_update_tourism_data.sh
#   搭配 crontab 每 14 天執行（每週一觸發，隔週執行）：
#     0 8 * * 1 /Users/ted.hsu/Documents/GitHub/ActivityEvent/scripts/cron_update_tourism_data.sh --biweekly

set -euo pipefail

export PATH="/opt/homebrew/bin:/usr/local/bin:/usr/bin:/bin:${PATH:-}"

ROOT_DIR="$(cd "$(dirname "$0")/.." && pwd)"
LOG_FILE="/tmp/activityevent_cron_update.log"
LOCK_DIR="/tmp/activityevent_cron_update.lock"

# 若帶 --biweekly 參數，僅在偶數週執行（達成真正的每 14 天一次）
if [[ "${1:-}" == "--biweekly" ]]; then
  if (( ($(date +%s) / 604800) % 2 != 0 )); then
    exit 0
  fi
fi

# 避免前一次還沒跑完又重複啟動
if ! mkdir "$LOCK_DIR" 2>/dev/null; then
  echo "[$(date '+%Y-%m-%d %H:%M:%S')] 已有任務執行中，略過本次。" >> "$LOG_FILE"
  exit 0
fi
trap 'rmdir "$LOCK_DIR" 2>/dev/null || true' EXIT

exec >> "$LOG_FILE" 2>&1

echo "========================================"
echo "[$(date '+%Y-%m-%d %H:%M:%S')] 開始自動更新觀光資料"

cd "$ROOT_DIR"

# 1. 下載並比對三個官方 ZIP
python3 scripts/update_tourism_data_local.py

# 若 data/ 沒有任何變更，直接結束，不重跑翻譯也不做空提交
if [[ -z "$(git status --porcelain -- data)" ]]; then
  echo "[$(date '+%Y-%m-%d %H:%M:%S')] data/ 無變更，結束。"
  exit 0
fi

# 2. 執行增量離線翻譯與打包
bash run.sh

# 3. 僅提交 data/ 變更並推送
if [[ -n "$(git status --porcelain -- data)" ]]; then
  git add data
  git commit -m "chore: update tourism data ($(date '+%Y-%m-%d'))"
  git push origin main
  echo "[$(date '+%Y-%m-%d %H:%M:%S')] 已提交並推送至 origin main。"
else
  echo "[$(date '+%Y-%m-%d %H:%M:%S')] 翻譯完成但無待提交變更。"
fi
