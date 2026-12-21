#!/usr/bin/env python3
"""Prepare the first deployment from an explicit archive; does not open ports.

Usage: sudo python3 install.py /path/to/riddle-tavern.zip
Firewall activation has a separate rollback-and-reconnect step in README.md.
"""
import datetime
import hashlib
import json
import os
from pathlib import Path
import pwd
import shutil
import subprocess
import sys
import zipfile


def command(*args):
    return subprocess.run(args, check=True, text=True, capture_output=True).stdout


def main():
    if os.geteuid() != 0:
        raise SystemExit('Run this installer as root')
    if Path('/opt/riddle-tavern/bc.py').exists():
        raise SystemExit('Deployment already exists; review updates rather than overwriting it')
    try:
        account = pwd.getpwnam('riddle-tavern')
    except KeyError:
        command('useradd', '--system', '--user-group', '--home-dir', '/var/lib/riddle-tavern',
                '--no-create-home', '--shell', '/usr/sbin/nologin', 'riddle-tavern')
        account = pwd.getpwnam('riddle-tavern')
    if account.pw_uid == 0 or account.pw_shell != '/usr/sbin/nologin':
        raise SystemExit('Unexpected service account identity')

    backup = Path('/var/lib/riddle-tavern-admin') / datetime.datetime.now(datetime.timezone.utc).strftime('%Y%m%dT%H%M%SZ')
    backup.mkdir(parents=True, mode=0o700)
    backup.parent.chmod(0o700)
    for binary in ('iptables-save', 'ip6tables-save'):
        (backup / (binary + '.txt')).write_text(command(binary))
    for name in ('/opt/riddle-tavern', '/etc/riddle-tavern', '/var/lib/riddle-tavern', '/var/log/riddle-tavern'):
        Path(name).mkdir(parents=True, exist_ok=True)
    for name in ('/var/lib/riddle-tavern', '/var/log/riddle-tavern'):
        os.chown(name, account.pw_uid, account.pw_gid)
        Path(name).chmod(0o750)
    Path('/opt/riddle-tavern').chmod(0o755)
    Path('/etc/riddle-tavern').chmod(0o750)

    targets = {
        'bc.py': '/opt/riddle-tavern/bc.py',
        'bcai.py': '/opt/riddle-tavern/bcai.py',
        'bcadvanced.py': '/opt/riddle-tavern/bcadvanced.py',
        'ai-data/secret-profile.json': '/opt/riddle-tavern/ai-data/secret-profile.json',
        'bc_selftest.py': '/opt/riddle-tavern/bc_selftest.py',
        'deploy/oci/check_storage.py': '/opt/riddle-tavern/check_storage.py',
        'deploy/oci/firewall.py': '/usr/local/sbin/riddle-tavern-firewall.py',
        'deploy/oci/server.conf': '/etc/riddle-tavern/server.conf',
        **{f'deploy/oci/{name}': f'/etc/systemd/system/{name}' for name in (
            'riddle-tavern.service', 'riddle-tavern-firewall.service',
            'riddle-tavern-storage.service', 'riddle-tavern-storage.timer')},
    }
    hashes = {}
    with zipfile.ZipFile(sys.argv[1]) as archive:
        for source, dest in targets.items():
            content = archive.read(source)
            # Only explicit targets are written; no extractall/path traversal.
            Path(dest).parent.mkdir(parents=True, exist_ok=True)
            Path(dest).write_bytes(content)
            os.chown(dest, 0, 0)
            Path(dest).chmod(0o640 if dest.endswith('server.conf') else 0o644)
            hashes[source] = hashlib.sha256(content).hexdigest()
    (backup / 'deployed-sha256.json').write_text(json.dumps(hashes, indent=2))
    command('systemd-analyze', 'verify', *[p for p in targets.values() if p.endswith(('.service', '.timer'))])
    command('systemctl', 'daemon-reload')
    print(json.dumps({'prepared': True, 'backup': str(backup), 'uid': account.pw_uid,
                      'bc_sha256': hashes['bc.py']}, indent=2))


if __name__ == '__main__':
    main()
