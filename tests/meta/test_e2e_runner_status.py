# Multi-Bus Gateway — multi-protocol Modbus/HTTP/MQTT acquisition gateway.
# Copyright (C) 2024-2026 Stefan Maldaianu <stefan@multibus.dev>  — AGPL-3.0-or-later
"""tools/e2e/run_all.sh says how the run went in its exit code, not only in its table
(CX-TEST-01). Docker and node are fakes on PATH; the scripts chosen need no gateway."""
import os
import shutil
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
pytestmark = pytest.mark.skipif(shutil.which("bash") is None, reason="no bash")

NODE = """#!/bin/sh
case "$1" in
  lock_text_test.mjs) echo "  PASS all well"; exit 0 ;;
  status_model_test.mjs) echo "  FAIL one check"; exit 1 ;;
esac
exit 0
"""


def _run(tmp_path, only, root=ROOT):
    bin_ = tmp_path / "bin"
    bin_.mkdir()
    for name, text in {"node": NODE, "docker": "#!/bin/sh\nexit 0\n", "git": "#!/bin/sh\necho x\n"}.items():
        (bin_ / name).write_text(text)
        (bin_ / name).chmod(0o755)
    env = dict(os.environ, PATH=f"{bin_}:{os.environ['PATH']}", RUN_DIR=str(tmp_path / "run"), RUN_ONLY=only,
               CHROMIUM_PATH="/none", HOME=str(tmp_path))
    r = subprocess.run(["bash", str(root / "tools/e2e/run_all.sh")], env=env, capture_output=True, text=True, timeout=120)
    lines = (tmp_path / "run" / "results.tsv").read_text().splitlines()
    return r.returncode, {x.split("\t")[1]: x.split("\t")[0] for x in lines}


@pytest.mark.parametrize("only, ok, table", [
    ("lock_text_test", True, {"lock_text_test": "PASS"}),
    ("status_model_test", False, {"status_model_test": "FAIL"}),
    ("lock_text_test,status_model_test", False, {"lock_text_test": "PASS", "status_model_test": "FAIL"}),
    ("security_model_test", False, {"security_model_test": "FAIL"}),                 # exit 0, no check ran
    ("lock_text_tset", False, {"lock_text_tset": "FAIL"}),                           # a typo
    ("pq_e2e", False, {"pq_e2e": "SKIP"}),                                           # nothing ran
    ("lock_text_test,nope", False, {"lock_text_test": "PASS", "nope": "FAIL"}),
])
def test_the_exit_code_says_what_the_table_says(tmp_path, only, ok, table):
    rc, got = _run(tmp_path, only)
    assert got == table
    assert (rc == 0) is ok


def test_what_the_public_tree_does_not_have_is_skipped_not_failed(tmp_path):
    tree = tmp_path / "public"
    (tree / "tools/e2e").mkdir(parents=True)
    for f in ("run_all.sh", "lock_text_test.mjs", "device_components_e2e.mjs"):
        shutil.copy(ROOT / "tools/e2e" / f, tree / "tools/e2e" / f)
    rc, got = _run(tmp_path, "lock_text_test,ov_tuning_e2e,device_components_e2e,cmd_dispatch_live", tree)
    assert rc == 0 and got == {"lock_text_test": "PASS", "ov_tuning_e2e": "SKIP",
                               "device_components_e2e": "SKIP", "cmd_dispatch_live": "SKIP"}
    # the development tree has everything: there a missing script is a failure
    (tree / "tools/release").mkdir()
    shutil.rmtree(tmp_path / "bin")
    rc, got = _run(tmp_path, "lock_text_test,ov_tuning_e2e", tree)
    assert rc != 0 and got["ov_tuning_e2e"] == "FAIL"
