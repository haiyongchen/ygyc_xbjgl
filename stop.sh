#!/usr/bin/env bash
# Stop the service that start.sh started from this directory. It ends only the
# process recorded in data/server.pid. Messages come from service.py.
set -euo pipefail
cd "$(dirname "$0")"
for candidate in python3 python py; do
  if command -v "$candidate" >/dev/null 2>&1 &&
    "$candidate" -c 'import sys; sys.exit(0 if sys.version_info >= (3, 10) else 1)' >/dev/null 2>&1; then
    exec "$candidate" service.py stop
  fi
done
echo "没有找到 Python 3.10 或以上版本，请先安装 Python。" >&2
exit 1
