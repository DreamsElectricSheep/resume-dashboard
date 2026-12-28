#!/bin/sh
cd "$(dirname "$0")" || exit 1
if ! cmp -s requirements.txt venv/installed.txt; then
  echo "Installing what the dashboard needs. This can take a few minutes..."
  python3 -c 'import sys; sys.exit(sys.version_info < (3, 10))' || { echo "Python 3.10 or newer is needed. Get it from https://www.python.org/downloads/ and run this again."; exit 1; }
  python3 -m venv venv && venv/bin/python -m pip install -r requirements.txt || { echo "Setup didn't finish. See the message above."; exit 1; }
  cp requirements.txt venv/installed.txt
fi
[ "$1" = install ] && exit 0
claude=$(PATH="$PATH:$HOME/.local/bin:$HOME/.claude/local:/opt/homebrew/bin" command -v claude)
if [ -z "$claude" ]; then
  echo "Claude Code isn't installed yet. The page in your browser shows how to add it."
  exec venv/bin/python app.py
fi
venv/bin/python app.py > dashboard.log 2>&1 &
trap 'kill $! 2>/dev/null' EXIT
# Uses your Claude plan, even if an API key is set on this computer for something else.
unset ANTHROPIC_API_KEY ANTHROPIC_AUTH_TOKEN
"$claude" "/dashboard"
