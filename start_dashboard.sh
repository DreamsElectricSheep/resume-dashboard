#!/bin/sh
cd "$(dirname "$0")" || exit 1

find_python() {
  for p in python3 python3.14 python3.13 python3.12 python3.11 python3.10 \
           /Library/Frameworks/Python.framework/Versions/Current/bin/python3 \
           /opt/homebrew/bin/python3 /usr/local/bin/python3; do
    found=$(command -v "$p") || continue
    # A Mac's own python3 is too old, or only offers to install developer tools.
    [ "$(uname)" = Darwin ] && [ "$found" = /usr/bin/python3 ] && continue
    "$found" -c 'import sys; sys.exit(sys.version_info < (3, 10))' 2>/dev/null && { echo "$found"; return 0; }
  done
  return 1
}

if ! cmp -s requirements.txt venv/installed.txt; then
  python=$(find_python) || {
    echo "Python 3.10 or newer is needed. Get it from https://www.python.org/downloads/, install it, then run this again."
    [ "$(uname)" = Darwin ] && [ "$1" != install ] && open https://www.python.org/downloads/
    exit 1
  }
  echo "Installing what the dashboard needs. This can take a few minutes..."
  "$python" -m venv venv && venv/bin/python -m pip install -r requirements.txt || { echo "Setup didn't finish. See the message above."; exit 1; }
  cp requirements.txt venv/installed.txt
fi
[ "$1" = install ] && exit 0
claude=$(PATH="$PATH:$HOME/.local/bin:$HOME/.claude/local:/opt/homebrew/bin:/usr/local/bin" command -v claude)
if [ -z "$claude" ]; then
  echo "Claude Code isn't installed yet. The page in your browser shows how to add it."
  exec venv/bin/python app.py
fi
venv/bin/python app.py > dashboard.log 2>&1 &
app=$!
trap 'kill $app 2>/dev/null' EXIT
trap 'exit 1' HUP TERM
# Uses your Claude plan, even if an API key is set on this computer for something else.
unset ANTHROPIC_API_KEY ANTHROPIC_AUTH_TOKEN
"$claude" "/dashboard"
