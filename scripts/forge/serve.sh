#!/usr/bin/env bash
# Runs the Forgejo instance from scripts/forge/init.py in the foreground, on 127.0.0.1 only
set -euo pipefail
cd "$(dirname "$0")/../.."
work="$(pwd)/data/forgejo"
exec forgejo web --config "$work/custom/conf/app.ini" --work-path "$work"
