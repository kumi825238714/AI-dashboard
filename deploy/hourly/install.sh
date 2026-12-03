#!/bin/sh
# Run as root after installing the verified application under current.
set -eu
runtime=/opt/edu-dashboard-refresh
public=/srv/edu-dashboard-public
state=/var/lib/edu-dashboard-refresh
name=edu-dashboard-refresh
baseline_sha=117b780c69f8db8b317da82fa62b0211b1b33df069920d1ab6f20b49f5ce00dc
baseline="$public/releases/7c0a9f621ed7d037f72a565ded35d676c1768febae7751356b1d243c22307c4c/ai-dashboard/dashboard.json"
/usr/bin/python3 -c 'import sqlite3,sys; assert sys.version_info >= (3,9); assert sqlite3.connect(":memory:").execute("select json_valid(?)", ("{}",)).fetchone()[0]'
test -L "$public/current"
test -d "$public/releases"
test -f "$runtime/current/intelligence/hourly_publish.py"
if ! id -u "$name" >/dev/null 2>&1; then
    useradd --system --user-group --no-create-home --home-dir "$state" --shell /usr/sbin/nologin "$name"
fi
install -d -m 0700 -o "$name" -g "$name" "$state"
install -d -m 0755 "$runtime/baseline"
if ! test -e "$runtime/baseline/dashboard.json"; then
    printf '%s  %s\n' "$baseline_sha" "$baseline" | sha256sum -c -
    install -m 0644 "$baseline" "$runtime/baseline/dashboard.json"
fi
printf '%s  %s\n' "$baseline_sha" "$runtime/baseline/dashboard.json" | sha256sum -c -
# The account needs to create a new release and atomically replace current.
# Keep ownership and modes of every previously published release intact.
chgrp "$name" "$public" "$public/releases"
chmod g+rwx "$public" "$public/releases"
install -m 0644 "$runtime/current/deploy/hourly/$name.service" "/etc/systemd/system/$name.service"
install -m 0644 "$runtime/current/deploy/hourly/$name.timer" "/etc/systemd/system/$name.timer"
systemctl daemon-reload
systemctl enable --now "$name.timer"
systemctl list-timers --all "$name.timer" --no-pager
