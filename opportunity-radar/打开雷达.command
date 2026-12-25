#!/bin/zsh
cd "$(dirname "$0")" || exit 1
if [[ ! -f frontend/dist/index.html ]] || [[ -n "$(find frontend/src frontend/index.html frontend/package.json frontend/pnpm-lock.yaml frontend/vite.config.ts -newer frontend/dist/index.html -print -quit)" ]]; then
  echo '正在构建国内商机雷达…'
  (cd frontend && pnpm install --frozen-lockfile --ignore-scripts && npm run build) || {
    echo '国内商机雷达构建失败，请检查 Node 和 pnpm，重新构建后再启动。'
    exit 1
  }
fi
exec python3 -B serve.py --open
