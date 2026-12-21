"""Build a course submission from explicit source/asset allowlists.

The archive has no enclosing directory: README.md, bc.py and requirements.txt
are at its root. It copies README bytes without producing a second README.
Only the selected reference experiment includes controlled game transcripts;
other runtime logs and private workspace files are excluded.
"""
from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path
import tempfile
import zipfile

ROOT = Path(__file__).resolve().parents[1]
ROOT_FILES = (
    'README.md', 'LICENSE', 'MODIFICATIONS.md', 'bc.py', 'bcai.py', 'bcadvanced.py',
    'bc_selftest.py', 'requirements.txt', 'requirements-benchmark.txt',
    'start.bat', 'pixel-demo.bat',
)
TREES = {
    'bcweb': {'.py'},
    'web': {'.html', '.css', '.js', '.json', '.svg', '.png', '.ttf', '.woff2', '.txt', '.md'},
    'assets': {'.csv', '.md', '.txt'},
    'ai-data': {'.json'},
    'tests': {'.py', '.mjs'},
    'deploy/oci': {'.py', '.md', '.conf', '.service', '.timer'},
    # Only this controlled reference experiment includes raw game transcripts.
    'experiments/reference-ai-100': {'.md', '.json', '.jsonl', '.csv', '.py', '.txt'},
}
TOOLS = (
    'verify.py', 'verify_logs.py', 'package_submission.py', 'demo_server.py',
    'fetch_avatar_assets.py', 'benchmark_ai.py', 'verify_ai_tcp.py',
    'audit_ai_results.py', 'train_secret_policy.py', 'benchmark_advanced_ai.py',
    'verify_advanced_ai_tcp.py', 'report_advanced_ai.py',
    'benchmark_reference_ai.py',
)
REPORTS = (
    'experiments/AI.md',
    'experiments/ai-v1/REPORT.md', 'experiments/ai-v1/summary.json',
    'experiments/ai-validation/REPORT.md', 'experiments/ai-validation/summary.json',
    'experiments/ai-validation/audit.json',
    'experiments/secret-model/REPORT.md', 'experiments/secret-model/secret-results.json',
    'experiments/secret-model/combined-results.json',
    'experiments/secret-model/ablation/summary.json',
    'experiments/secret-model/holdout/summary.json',
    'experiments/secret-model/tcp/results.json',
    'experiments/ai-validation/tcp/results.json',
    'docs/FINAL_SUBMISSION.md',
    'docs/INTEGRATION.md',
)
BLOCKED_PARTS = {'.git', '.venv', '__pycache__', 'logs', 'client-logs', 'bot-logs',
                 'test-results', 'presentation', 'node_modules'}


def allowed_file(root, path):
    relative = path.relative_to(root)
    # Refuse symlinks even inside an allowed tree: do not follow a developer's
    # local link into credentials, user directories, or another checkout.
    return (path.is_file() and not any(p.is_symlink() for p in [path, *path.parents]
                                    if p != root.parent)
            and not any(part in BLOCKED_PARTS or part.startswith('.') for part in relative.parts)
            and path.suffix.lower() not in {'.key', '.pem', '.pfx', '.zip', '.pyc'})


def collect_files(root=ROOT):
    root = Path(root).resolve()
    selected = set()
    for name in ROOT_FILES:
        path = root / name
        if path.exists():
            selected.add(path)
    for folder, extensions in TREES.items():
        for path in (root / folder).rglob('*'):
            if path.suffix.lower() in extensions:
                selected.add(path)
    for name in [*(f'tools/{name}' for name in TOOLS), *REPORTS]:
        path = root / name
        if path.exists():
            selected.add(path)
    files = sorted((p for p in selected if allowed_file(root, p)),
                   key=lambda p:p.relative_to(root).as_posix())
    required = {'README.md', 'bc.py', 'bcai.py', 'bcadvanced.py', 'requirements.txt',
                'ai-data/secret-profile.json', 'web/index.html', 'bcweb/app.py'}
    present = {p.relative_to(root).as_posix() for p in files}
    missing = required - present
    if missing:
        raise ValueError(f'Missing required submission files: {sorted(missing)}')
    return files


def build_archive(output, root=ROOT):
    root, output = Path(root).resolve(), Path(output).resolve()
    if output.is_symlink():
        raise ValueError('Archive output must not be a symlink')
    files = collect_files(root)
    payload = {p.relative_to(root).as_posix():p.read_bytes() for p in files}
    manifest = {
        'format': 1,
        'readme_sha256': hashlib.sha256(payload['README.md']).hexdigest(),
        'files': {name:hashlib.sha256(data).hexdigest() for name,data in payload.items()},
        'excluded_evidence': ['unselected runtime logs', 'unselected experiment games.jsonl',
                              'score-matrix.npy', 'depths.npz', 'private working files'],
        'note': 'See docs/FINAL_SUBMISSION.md for external evidence and rerun commands.',
    }
    output.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(dir=output.parent, suffix='.zip', delete=False) as f:
        temporary = Path(f.name)
    try:
        with zipfile.ZipFile(temporary, 'w', zipfile.ZIP_DEFLATED) as archive:
            for name,data in payload.items():
                info = zipfile.ZipInfo(name, date_time=(2026, 1, 1, 0, 0, 0))
                info.compress_type = zipfile.ZIP_DEFLATED
                info.external_attr = 0o644 << 16
                archive.writestr(info, data)
            archive.writestr('SUBMISSION_CONTENTS.json', json.dumps(manifest, indent=2))
        with zipfile.ZipFile(temporary) as archive:
            if archive.read('README.md') != (root / 'README.md').read_bytes():
                raise ValueError('README changed during packaging; rebuild the archive')
            for name,digest in manifest['files'].items():
                if hashlib.sha256(archive.read(name)).hexdigest() != digest:
                    raise ValueError(f'Archive verification failed: {name}')
        temporary.replace(output)
    finally:
        if temporary.exists():
            temporary.unlink()
    return {'archive':str(output), 'files':len(payload), 'bytes':output.stat().st_size,
            'sha256':hashlib.sha256(output.read_bytes()).hexdigest(),
            'readme_sha256':manifest['readme_sha256']}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--output', type=Path, default=ROOT/'dist/the-riddle-tavern-submission.zip')
    args = parser.parse_args()
    print(json.dumps(build_archive(args.output), indent=2))


if __name__ == '__main__':
    main()
