"""Set or replace settings in /etc/samewave/samewave.env. Runs on the VM as root.

Reads NAME=value lines from standard input (so secrets never appear in a command line or a log),
replaces lines with the same NAME or appends new ones, and keeps the file root:samewave 640.
Prints only the names it changed, never the values.
Usage on the VM:  ... | sudo python3 /tmp/set-env.py [/etc/samewave/samewave.env]
"""
import os
import re
import shutil
import sys
import tempfile

# Values must be safe both for systemd's EnvironmentFile and for bash, which release.sh uses to load
# the file: plain characters only, or one double-quoted string without quotes, $, ` or backslashes.
PLAIN = re.compile(r'^[A-Za-z0-9@._:/+=,-]+$')
QUOTED = re.compile(r'^"[^"$`\\]+"$')
ALLOWED = re.compile(r'^(DJANGO_ALLOWED_HOSTS|MAIL_MODE|ACS_ENDPOINT|ACS_ACCESS_KEY|ACS_SENDER|SMTP_HOST|SMTP_PORT|SMTP_USER|SMTP_PASSWORD|SMTP_FROM'
                     r'|BACKUP_[A-Z_]+)$')


def parse(stream):
    updates = {}
    for raw in stream.read().splitlines():
        if not raw.strip():
            continue
        name, sep, value = raw.partition('=')
        if not sep or not ALLOWED.match(name):
            raise SystemExit(f'Refusing setting name {name!r}')
        if not (PLAIN.match(value) or QUOTED.match(value)):
            raise SystemExit(f'Refusing an empty or unsafe value for {name}')
        updates[name] = value
    if not updates:
        raise SystemExit('No settings given')
    return updates


def apply(path, updates):
    with open(path) as f:
        lines = f.read().splitlines()
    seen, out = set(), []
    for line in lines:
        name = line.split('=', 1)[0]
        if name in updates:
            if name not in seen:
                out.append(f'{name}={updates[name]}')
                seen.add(name)
            continue  # drop duplicates of a replaced setting
        out.append(line)
    out += [f'{n}={v}' for n, v in updates.items() if n not in seen]
    stat = os.stat(path)
    fd, tmp = tempfile.mkstemp(dir=os.path.dirname(path), prefix='.samewave.env.')
    with os.fdopen(fd, 'w') as f:
        f.write('\n'.join(out) + '\n')
    os.chmod(tmp, 0o640)
    if os.geteuid() == 0:
        os.chown(tmp, stat.st_uid, stat.st_gid)
    shutil.move(tmp, path)
    return sorted(updates)


if __name__ == '__main__':
    target = sys.argv[1] if len(sys.argv) > 1 else '/etc/samewave/samewave.env'
    for name in apply(target, parse(sys.stdin)):
        print(f'  set {name}')
