# Shared helpers for the infra scripts. Use:   . "$(dirname "$0")/_common.sh"
# POSIX sh without bashisms, so it also runs in dash and in Git Bash.

set -eu

ROOT=$(CDPATH= cd -- "$(dirname -- "$0")/.." && pwd)
cd "$ROOT"

# The project's Python: PY from the Makefile, else the venv of `make setup`, else python3.
if [ -z "${PY:-}" ]; then
  if [ -x "$ROOT/.venv/bin/python" ]; then
    PY="$ROOT/.venv/bin/python"
  elif [ -x "$ROOT/.venv/Scripts/python.exe" ]; then
    PY="$ROOT/.venv/Scripts/python.exe"
  else
    PY=python3
  fi
fi

# cfg <key>            print a setting of config/project.yaml, .env overrides applied
# cfg_required <key>   the same, but stop while the value is missing or still CHANGE_ME
cfg() { "$PY" -m pipeline.common.config get "$1"; }
cfg_required() { "$PY" -m pipeline.common.config require "$1"; }

# load_env   export the KEY=value lines of .env. A variable that is already set
#            wins and empty values are skipped: the rules of config.load_env().
load_env() {
  [ -f "$ROOT/.env" ] || return 0
  while IFS= read -r line || [ -n "$line" ]; do
    line=$(printf '%s' "$line" | tr -d '\r')
    case "$line" in
      '' | '#'*) continue ;;
      *=*) ;;
      *) continue ;;
    esac
    key=${line%%=*}
    value=${line#*=}
    case "$key" in
      '' | [0-9]* | *[!A-Za-z0-9_]*) continue ;;
    esac
    case "$value" in
      \"*\") value=${value#\"} && value=${value%\"} ;;
      \'*\') value=${value#\'} && value=${value%\'} ;;
    esac
    [ -n "$value" ] || continue
    eval "current=\${$key:-}"
    [ -n "$current" ] || export "$key=$value"
  done <"$ROOT/.env"
}

# todo <owner and what>   stop with exit code 3, the code for "not built yet"
todo() {
  echo "not implemented yet: $*" >&2
  exit 3
}
