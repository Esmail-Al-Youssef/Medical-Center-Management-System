#!/usr/bin/env bash
# One command for Linux/macOS (equivalent of run_all.bat).
exec "$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)/start.sh" "$@"
