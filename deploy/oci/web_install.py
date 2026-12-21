#!/usr/bin/env python3
"""Install this website into its own account/release; leave BC 5040 intact."""
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path, PurePosixPath
import pwd
import shutil
import subprocess
import sys
import zipfile


def run(*args):
    subprocess.run(args, check=True)


def install_file(source, target, mode=0o644):
    target = Path(target)
    target.parent.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(source, target)
    os.chown(target, 0, 0)
    target.chmod(mode)


def main():
    if os.geteuid() != 0:
        raise SystemExit('Root required')
    archive = Path(sys.argv[1])
    digest = hashlib.sha256(archive.read_bytes()).hexdigest()
    release = Path('/opt/riddle-tavern-web/releases') / digest[:16]
    if release.exists():
        raise SystemExit('Release already exists; review before re-running installer')
    try:
        account = pwd.getpwnam('riddle-web')
    except KeyError:
        run('useradd', '--system', '--user-group', '--home-dir', '/var/lib/riddle-tavern-web',
            '--no-create-home', '--shell', '/usr/sbin/nologin', 'riddle-web')
        account = pwd.getpwnam('riddle-web')
    if account.pw_uid == 0 or account.pw_shell != '/usr/sbin/nologin':
        raise SystemExit('Unexpected account')
    backup = Path('/var/lib/riddle-tavern-admin') / ('web-' + datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%SZ'))
    backup.mkdir(mode=0o700)
    for command in ('iptables-save', 'ip6tables-save'):
        (backup / (command + '.txt')).write_bytes(subprocess.check_output([command]))
    original_default = Path('/etc/nginx/sites-enabled/default')
    if original_default.exists():
        (backup / 'nginx-default.conf').write_bytes(original_default.read_bytes())
        (backup / 'nginx-default-link.txt').write_text(str(original_default.resolve()))
    existing = [p for p in Path('/etc/nginx/sites-enabled').iterdir() if p.name != 'default']
    if existing:
        raise SystemExit('Unexpected existing nginx sites; refusing to replace configuration')
    if Path('/opt/riddle-tavern-web/current').exists():
        raise SystemExit('An existing website needs a reviewed rolling update')
    release.mkdir(parents=True, mode=0o755)
    hashes = {}
    with zipfile.ZipFile(archive) as z:
        if sum(item.file_size for item in z.infolist()) > 100 * 1024**2:
            raise SystemExit('Archive is too large')
        for item in z.infolist():
            path = PurePosixPath(item.filename)
            if (item.is_dir() or path.is_absolute() or '..' in path.parts or '\\' in item.filename
                    or not (path.parts[0] in ('bc.py', 'bcai.py', 'bcadvanced.py', 'ai-data', 'bc_selftest.py', 'requirements.txt', 'README.md', 'bcweb', 'web', 'assets', 'tests', 'deploy')
                            or path.as_posix() == 'tools/verify_logs.py')):
                raise SystemExit('Unexpected archive path')
            target = release.joinpath(*path.parts)
            target.parent.mkdir(parents=True, exist_ok=True, mode=0o755)
            content = z.read(item)
            target.write_bytes(content)
            target.chmod(0o644)
            hashes[item.filename] = hashlib.sha256(content).hexdigest()
    (backup / 'release-sha256.json').write_text(json.dumps(hashes, indent=2))
    for path in ('/var/lib/riddle-tavern-web', '/var/log/riddle-tavern-web'):
        Path(path).mkdir(exist_ok=True)
        os.chown(path, account.pw_uid, account.pw_gid)
        Path(path).chmod(0o750)
    challenge = Path('/var/lib/letsencrypt/.well-known/acme-challenge')
    challenge.mkdir(parents=True, exist_ok=True, mode=0o755)
    (challenge / 'riddle-connectivity-check').write_text('riddle-tavern-acme-ready\n')
    venv = Path('/opt/riddle-tavern-web/venv')
    run('/usr/bin/python3', '-m', 'venv', str(venv))
    run(str(venv / 'bin/pip'), 'install', '--only-binary=:all:', '-r', str(release / 'requirements.txt'))
    Path('/opt/riddle-tavern-web/current').symlink_to(release, target_is_directory=True)
    config = release / 'deploy/oci'
    install_file(config / 'web_firewall.py', '/usr/local/sbin/riddle-tavern-web-firewall.py')
    units = ('riddle-tavern-web-firewall.service', 'riddle-tavern-web.service',
             'riddle-tavern-web-storage.service', 'riddle-tavern-web-storage.timer')
    for unit in units:
        install_file(config / unit, '/etc/systemd/system/' + unit)
    install_file(config / 'nginx-bootstrap.conf', '/etc/nginx/sites-available/riddle-tavern')
    if original_default.exists():
        original_default.unlink()
    Path('/etc/nginx/sites-enabled/riddle-tavern').symlink_to('/etc/nginx/sites-available/riddle-tavern')
    dropin = Path('/etc/systemd/system/nginx.service.d/riddle-tavern.conf')
    dropin.parent.mkdir(exist_ok=True)
    dropin.write_text('[Unit]\nRequires=riddle-tavern-web-firewall.service\nAfter=riddle-tavern-web-firewall.service\n')
    run('nginx', '-t')
    run('systemd-analyze', 'verify', *('/etc/systemd/system/' + unit for unit in units))
    run('systemctl', 'daemon-reload')
    print(json.dumps({'release': str(release), 'archive_sha256': digest, 'backup': str(backup),
                      'prepared': True, 'website_started': False}, indent=2))


if __name__ == '__main__':
    main()
