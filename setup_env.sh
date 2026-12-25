#!/bin/bash
# Makes the Python environment (.venv) for running or building Die Study from its source code.
# Needs Homebrew's python@3.12 and python-tk@3.12; another Python 3.12 with Tk: PYTHON=/path/to/python3.12 bash setup_env.sh
set -e
cd "$(dirname "$0")"
PY=${PYTHON:-/opt/homebrew/bin/python3.12}
if ! "$PY" -c 'import tkinter' 2>/dev/null; then echo "Python 3.12 with Tk was not found. First run: brew install python@3.12 python-tk@3.12"; exit 1; fi
"$PY" -m venv .venv
.venv/bin/pip install -q --upgrade pip
.venv/bin/pip install -q -r requirements.txt
echo "Ready. Start Die Study with: .venv/bin/python -m diestudy.app"
