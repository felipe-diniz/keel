#!/bin/sh
# keel's launcher: runs scripts/<name>.py with the first working Python 3, on Linux, macOS and Windows (Git Bash).
#
#   sh "<plugin>/scripts/run-python.sh" <name>.py [args...]
#
# Order: $KEEL_PYTHON when set, then python3, python and py -3. Windows usually has no python3, or only the Microsoft
# Store stub under ...\WindowsApps\ that prints how to install Python and fails: a candidate there is probed first (with
# stdin closed, so the hook's JSON stays for the script) and skipped when it does not run Python 3. Everywhere else the
# first one found runs at once, with no probe. With no Python at all it exits 0 (a hook must never block a session) and
# says why on stderr; at session start (rules.py) also on stdout, so the agent tells the user.
case "$0" in
  */*) here=${0%/*} ;;
  *) here=. ;;
esac
script=$here/$1
shift

works() {
  "$@" -c "import sys; sys.exit(sys.version_info[0] != 3)" </dev/null >/dev/null 2>&1
}

if [ -n "$KEEL_PYTHON" ]; then
  exec "$KEEL_PYTHON" "$script" "$@"
fi

for candidate in python3 python py; do
  found=$(command -v "$candidate" 2>/dev/null) || continue
  [ -n "$found" ] || continue
  version=
  [ "$candidate" = py ] && version=-3
  case "$found" in
    *WindowsApps*) works "$found" $version || continue ;;
  esac
  exec "$found" $version "$script" "$@"
done

notice="keel: the plugin's hooks are off on this machine: no Python 3 found (python3, python or py -3). Tell the user to install Python 3 (python.org) and restart, or set KEEL_PYTHON to its path."
echo "$notice" >&2
case "$script" in
  */rules.py) echo "$notice" ;;
esac
exit 0
