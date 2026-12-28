#!/bin/sh
cd "$(dirname "$0")" || exit 1
if [ ! -f venv/installed.txt ]; then
  echo "First run: setting up..."
  python3 -c 'import sys; sys.exit(sys.version_info < (3, 10))' || { echo "Python 3.10 or newer is needed."; exit 1; }
  python3 -m venv venv && venv/bin/python -m pip install -r requirements.txt || { echo "Setup didn't finish. See the message above."; exit 1; }
  echo ok > venv/installed.txt
fi
[ -f .env ] || cp .env.example .env
exec venv/bin/python app.py
