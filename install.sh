#!/usr/bin/env bash
# Install Bardoro for use from a terminal (macOS, Linux, WSL):
#   1. creates .venv in this folder and installs the Python packages from scripts/requirements.txt into it
#   2. links the `bardoro` command into ~/.local/bin (or --bin-dir DIR)
#   3. runs `bardoro check` to confirm Python, the packages and ffmpeg/ffprobe are ready
# Nothing is installed outside this folder except the one symlink. ffmpeg must come from your OS package manager.
#
# usage: ./install.sh [--bin-dir DIR] [--no-link] [--python PYTHON]
#   --bin-dir DIR    where to put the `bardoro` symlink (default: ~/.local/bin)
#   --no-link        skip the symlink; run scripts/bardoro from this folder instead
#   --python PYTHON  interpreter used to create .venv (default: python3)
# Run it again at any time to repair or update the environment. Uninstall: rm ~/.local/bin/bardoro and .venv/.
set -euo pipefail
ROOT="$(cd -P "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
BIN="$HOME/.local/bin"; LINK=1; PYTHON_BIN="python3"
while [ $# -gt 0 ]; do
  case "$1" in
    --bin-dir) BIN="$2"; shift 2 ;;
    --no-link) LINK=0; shift ;;
    --python)  PYTHON_BIN="$2"; shift 2 ;;
    -h|--help) sed -n '2,14p' "${BASH_SOURCE[0]}" | sed 's/^# \{0,1\}//'; exit 0 ;;
    *) echo "Unknown option: $1 (see ./install.sh --help)" >&2; exit 1 ;;
  esac
done

command -v "$PYTHON_BIN" >/dev/null 2>&1 || { echo "$PYTHON_BIN not found. Install Python 3.9 or newer first." >&2; exit 1; }
"$PYTHON_BIN" -c 'import sys; sys.exit(sys.version_info < (3, 9))' || { echo "Bardoro needs Python 3.9 or newer." >&2; exit 1; }

echo "== Python environment: $ROOT/.venv"
[ -x "$ROOT/.venv/bin/python" ] || "$PYTHON_BIN" -m venv "$ROOT/.venv"
"$ROOT/.venv/bin/python" -m pip install --quiet --upgrade pip
"$ROOT/.venv/bin/python" -m pip install --quiet -r "$ROOT/scripts/requirements.txt"
chmod +x "$ROOT/scripts/bardoro" "$ROOT/scripts/make-audiobook.sh"

CMD="$ROOT/scripts/bardoro"
if [ "$LINK" -eq 1 ]; then
  echo "== Command: $BIN/bardoro"
  mkdir -p "$BIN"
  if [ -e "$BIN/bardoro" ] && [ ! -L "$BIN/bardoro" ]; then
    echo "$BIN/bardoro exists and is not a symlink; leaving it alone. Use --bin-dir or remove it." >&2; exit 1
  fi
  ln -sfn "$CMD" "$BIN/bardoro"
  CMD=bardoro
  case ":$PATH:" in
    *":$BIN:"*) ;;
    *) echo "Note: $BIN is not on your PATH. Add this line to ~/.bashrc or ~/.zshrc, then open a new terminal:"
       echo "  export PATH=\"$BIN:\$PATH\""
       CMD="$BIN/bardoro" ;;
  esac
fi

echo "== Checking the setup"
"$ROOT/scripts/bardoro" check || echo "Fix the MISSING items above, then run: $CMD check"
echo
echo "Done. Try: $CMD help"
[ -n "${KOKORO_URL:-}" ] || echo "Then tell it where your server is: export KOKORO_URL=https://your-kokoro-server"
