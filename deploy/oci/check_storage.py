#!/usr/bin/env python3
"""Stop accepting games before their logs can exhaust the shared VM disk.

Never removes game evidence. Archive logs as an administrator before restarting
after the 512 MiB budget or 1 GiB free-space threshold has been reached.
"""
import pathlib
import os
import shutil
import subprocess
import sys

LOG_DIR = pathlib.Path(os.environ.get('RIDDLE_LOG_DIR', '/var/log/riddle-tavern'))
MAX_BYTES = 512 * 1024**2
MIN_FREE = 1024**3


def main():
    total = sum(p.stat().st_size for p in LOG_DIR.rglob('*.jsonl')
                if p.is_file() and not p.is_symlink())
    free = shutil.disk_usage(LOG_DIR).free
    if total >= MAX_BYTES or free < MIN_FREE:
        print(f'BC storage guard: logs={total}, free={free}; archive logs before restarting.', flush=True)
        if '--stop' in sys.argv:
            unit = 'riddle-tavern-web.service' if '--web' in sys.argv else 'riddle-tavern.service'
            subprocess.run(['systemctl', 'stop', unit], check=True)
        return 1
    print(f'BC storage guard OK: logs={total}, free={free}')
    return 0


if __name__ == '__main__':
    sys.exit(main())
