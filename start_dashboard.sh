#!/bin/sh
cd "$(dirname "$0")" || exit 1
if [ ! -x venv/bin/python ]; then
  echo "First run: setting up..."
  python3 -m venv venv && venv/bin/python -m pip install -r requirements.txt || exit 1
fi
[ -f .env ] || cp .env.example .env
echo "Open http://127.0.0.1:5010 in your browser. Press Ctrl+C to stop."
exec venv/bin/python app.py
