"""Run the supplied self-test with portable UTF-8 evidence in test-results/."""
from pathlib import Path
import json
import os
import shlex
import shutil
import subprocess
import sys

root = Path(__file__).resolve().parent.parent
out = root / "test-results"
out.mkdir(exist_ok=True)
args = [sys.executable, str(root / "bc.py"), "server"]
server = subprocess.list2cmdline(args) if os.name == "nt" else shlex.join(args)
env = {**os.environ, "PYTHONIOENCODING": "utf-8", "PYTHONUTF8": "1"}
with (out / "selftest-output.txt").open("w", encoding="utf-8") as log:
    proc = subprocess.run([sys.executable, "-u", str(root / "bc_selftest.py"), "--server", server,
        "--json", str(out / "selftest.json")], cwd=root, env=env, stdout=log, stderr=subprocess.STDOUT)
if (out / "selftest.json").exists():
    data = json.loads((out / "selftest.json").read_text(encoding="utf-8"))
    source = Path(data["logdir"])
    target = out / "protocol-logs"
    # Only copy fresh evidence. Never remove or overwrite old game logs.
    target.mkdir(exist_ok=True)
    shutil.copytree(source, target, dirs_exist_ok=True)
    data["logdir"] = str(target)
    (out / "selftest.json").write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"Self-test: {data['passed']}/{data['total']} passed. Evidence: {out}")
else:
    print(f"Self-test did not produce results. Read {out / 'selftest-output.txt'}")
sys.exit(proc.returncode)
