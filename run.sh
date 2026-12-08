#!/usr/bin/env sh
# Bank statement ledger: makes .venv on first run, installs the tool, then opens the app in your browser.
# With arguments they go to bankledger instead, e.g.  ./run.sh convert statement.pdf --account "Current account"
set -e
cd "$(dirname "$0")"
PY="${PYTHON:-python3}"
if [ ! -x .venv/bin/bankledger ]; then
  echo "First start: setting up (a minute or two)..."
  [ -d .venv ] || "$PY" -m venv .venv
  .venv/bin/python -m pip install --quiet --upgrade pip
  .venv/bin/python -m pip install --quiet .
fi
if [ "$#" -eq 0 ]; then
  exec .venv/bin/bankledger app
fi
exec .venv/bin/bankledger "$@"
