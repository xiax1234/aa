#!/usr/bin/env bash
set -euo pipefail

API_BASE="${1:-http://localhost:8000}"
COLLECTION="${2:-低代码SR报告}"
DIR="${3:-/Users/mars/低代码/docs/支持SR}"

if [ ! -d "$DIR" ]; then
  echo "目录不存在: $DIR" >&2
  exit 1
fi

ENC_COLLECTION=$(python3 - <<'PY' "$COLLECTION"
import urllib.parse,sys
print(urllib.parse.quote(sys.argv[1]))
PY
)

count=0
ok=0
fail=0

while IFS= read -r -d '' file; do
  count=$((count+1))
  echo "[$count] 上传: $file"
  if curl -sS -m 180 -F "file=@$file" "$API_BASE/api/v1/knowledge/upload?collection=$ENC_COLLECTION" >/tmp/kb_upload_resp.json; then
    if jq -e '.chunks >= 0' /tmp/kb_upload_resp.json >/dev/null 2>&1; then
      ok=$((ok+1))
    else
      fail=$((fail+1))
      echo "  失败响应: $(cat /tmp/kb_upload_resp.json)"
    fi
  else
    fail=$((fail+1))
    echo "  请求失败"
  fi
  sleep 0.1

done < <(find "$DIR" -type f \( -name '*.md' -o -name '*.txt' -o -name '*.pdf' -o -name '*.doc' -o -name '*.docx' -o -name '*.ppt' -o -name '*.pptx' -o -name '*.xls' -o -name '*.xlsx' -o -name '*.csv' \) -print0)

echo "完成: 总数=$count 成功=$ok 失败=$fail"
