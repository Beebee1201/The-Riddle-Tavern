#!/usr/bin/env python3
"""Package explicit source/assets, never keys, Git metadata, logs, or venvs."""
import hashlib
from pathlib import Path
import zipfile

ROOT = Path(__file__).resolve().parents[2]


def main():
    # The deployed test suite imports the shared log verifier. Keep that tool
    # and the same root README with the runtime instead of packaging only tests.
    paths = [ROOT / name for name in ('bc.py', 'bcai.py', 'bcadvanced.py', 'bc_selftest.py',
                                      'requirements.txt', 'README.md', 'tools/verify_logs.py')]
    for folder in ('bcweb', 'ai-data', 'web', 'assets', 'tests', 'deploy/oci'):
        for path in (ROOT / folder).rglob('*'):
            if (path.is_file() and not path.is_symlink() and '__pycache__' not in path.parts
                    and path.suffix not in ('.pyc', '.key', '.pem', '.zip') and not path.name.startswith('.env')):
                paths.append(path)
    target = ROOT / 'test-results/oci-website.zip'
    target.parent.mkdir(exist_ok=True)
    with zipfile.ZipFile(target, 'w', zipfile.ZIP_DEFLATED) as archive:
        for path in sorted(set(paths)):
            archive.write(path, path.relative_to(ROOT).as_posix())
    print(f'{len(paths)} files, {target.stat().st_size} bytes')
    print(f'SHA256 {hashlib.sha256(target.read_bytes()).hexdigest()}')


if __name__ == '__main__':
    main()
