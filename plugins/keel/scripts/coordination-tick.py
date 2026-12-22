#!/usr/bin/env python3
"""keel: what a cron armed before 3.11.0 still calls. The tick gave way to coordination-watch.py, which spends no tokens
while nothing happens; this line makes the coordinator delete that cron. A cron expires after 7 days."""
print("keel tick: stop, the watch replaced this tick; delete this cron and start the watch "
      "(keel:coordinate-sessions, references/watch.md)")
