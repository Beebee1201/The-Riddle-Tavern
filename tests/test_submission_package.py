"""The archive must keep its root README and exclude private/generated inputs."""
import hashlib
import json
from pathlib import Path
import tempfile
import unittest
import zipfile

from tools.package_submission import build_archive


class SubmissionPackageTests(unittest.TestCase):
    def test_root_readme_and_manifest_match_without_private_files(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            files = {'README.md':'# 測試 README\n', 'LICENSE':'MIT License', 'bc.py':'# core', 'bcai.py':'# ai',
                     'bcadvanced.py':'# advanced', 'requirements.txt':'aiohttp==3.14.5',
                     'ai-data/secret-profile.json':'{}', 'web/index.html':'<html></html>',
                     'bcweb/app.py':'# app', 'web/.env':'TOKEN=private',
                     'web/asset.key':'private', 'logs/game.jsonl':'private',
                     'tests/__pycache__/private.py':'private', 'experiments/raw.jsonl':'private',
                     'experiments/reference-ai-100/REPORT.md':'# Reference experiment',
                     'experiments/reference-ai-100/server-logs/game.jsonl':'{}',
                     'experiments/reference-ai-100/source/reference_bc.py':'# reference',
                     'experiments/reference-ai-100/source/.env':'TOKEN=private',
                     'experiments/reference-ai-100/source/secret.key':'private'}
            for name,text in files.items():
                p=root/name
                p.parent.mkdir(parents=True,exist_ok=True)
                p.write_text(text,encoding='utf-8')
            output=root/'output.zip'
            result=build_archive(output,root)
            with zipfile.ZipFile(output) as archive:
                self.assertEqual(archive.read('README.md'),(root/'README.md').read_bytes())
                self.assertTrue({'bc.py','README.md','LICENSE','requirements.txt'} <= set(archive.namelist()))
                self.assertTrue({'experiments/reference-ai-100/REPORT.md',
                                 'experiments/reference-ai-100/server-logs/game.jsonl',
                                 'experiments/reference-ai-100/source/reference_bc.py'} <= set(archive.namelist()))
                for name in ['web/.env','web/asset.key','logs/game.jsonl',
                             'tests/__pycache__/private.py','experiments/raw.jsonl',
                             'experiments/reference-ai-100/source/.env',
                             'experiments/reference-ai-100/source/secret.key']:
                    self.assertNotIn(name,archive.namelist())
                manifest=json.loads(archive.read('SUBMISSION_CONTENTS.json'))
                self.assertEqual(manifest['readme_sha256'],result['readme_sha256'])
                for name,digest in manifest['files'].items():
                    self.assertEqual(hashlib.sha256(archive.read(name)).hexdigest(),digest)


if __name__=='__main__':
    unittest.main()
