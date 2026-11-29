#!/bin/sh
set -eu
base=$(CDPATH= cd -- "$(dirname -- "$0")" && pwd)
exec "$base/program/runtime/bin/python3.11" -I -B -u "$base/program/launch.py" "$@"
