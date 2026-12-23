#!/bin/zsh
cd "$(dirname "$0")" || exit 1
if [[ ! -f frontend/dist/index.html ]] || [[ -n "$(find frontend/src frontend/index.html frontend/package.json frontend/pnpm-lock.yaml frontend/vite.config.ts -newer frontend/dist/index.html -print -quit)" ]]; then
  echo '正在构建审阅中心…'
  (cd frontend && pnpm install --frozen-lockfile --ignore-scripts && npm run build) || {
    echo '审阅中心构建失败，请检查 Node 和 pnpm。原雷达可继续使用。'
  }
fi
exec python3 -B serve.py --open
