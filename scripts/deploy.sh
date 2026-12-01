#!/usr/bin/env bash
# Deploy one half of KhmerCV, but only from a tree that is committed.
#
# Background: on 2026-12-01 the API was deployed twice from a dirty working tree.
# A half-finished `backend/vercel.json` went with it (a catch-all rewrite to
# `/api/index`), and the live API answered `401 not_signed_in` on every path,
# including `/api/health` — the app could not sign in. A second time the same
# thing happened because the fix had never been committed.
#
# So: this script refuses to deploy a target whose files have uncommitted
# changes. `--allow-dirty` exists for a deliberate emergency, and it says loudly
# what it is about to ship.
#
#   scripts/deploy.sh api            # backend/ -> khmercv-volunteer-api
#   scripts/deploy.sh web            # app     -> khmercv-volunteer-app
#   scripts/deploy.sh api --allow-dirty
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$ROOT"

target="${1:-}"
allow_dirty=false
for arg in "$@"; do
  [[ "$arg" == "--allow-dirty" ]] && allow_dirty=true
done

case "$target" in
  api) dir="backend"; paths=("backend"); url="https://khmercv-volunteer-api.vercel.app/api/health" ;;
  # The web build consumes all of these, so all of them are guarded: a dirty
  # package.json or vite.config.ts changes the bundle as surely as src/ does.
  web)
    dir="."
    paths=("src" "package.json" "package-lock.json" "index.html" "vite.config.ts" "tsconfig.json" "vercel.json" "public")
    url="https://khmercv-volunteer-app.vercel.app/"
    ;;
  *)
    echo "usage: scripts/deploy.sh <api|web> [--allow-dirty]" >&2
    exit 2
    ;;
esac

# Untracked-but-deployed files matter too: `git status --porcelain` covers both.
dirty="$(git status --porcelain -- "${paths[@]}" | sed 's/^/  /')"
if [[ -n "$dirty" ]]; then
  if [[ "$allow_dirty" == false ]]; then
    echo "refusing to deploy '$target': these files are not committed —" >&2
    echo "$dirty" >&2
    echo >&2
    echo "Commit them first (git add / git commit), then run this again." >&2
    echo "If this really must ship uncommitted, add: --allow-dirty" >&2
    exit 1
  fi
  echo "warning: deploying '$target' with uncommitted changes:" >&2
  echo "$dirty" >&2
fi

if ! command -v vercel >/dev/null 2>&1; then
  echo "error: the Vercel CLI is not installed (npm i -g vercel)." >&2
  exit 1
fi

echo "deploying $target from $dir/ …"
( cd "$dir" && vercel --prod --yes )

echo -n "checking $url … "
for _ in $(seq 1 20); do
  code="$(curl -s -o /dev/null -w '%{http_code}' -m 10 "$url" || true)"
  if [[ "$code" == "200" ]]; then
    echo "200 ok"
    exit 0
  fi
  sleep 2
done

echo "last status: ${code:-no response}" >&2
echo "error: the deployment answered, but not with 200. Check it before telling anyone it is live." >&2
exit 1
