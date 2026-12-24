#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/.."
exec node backend/service.js start
