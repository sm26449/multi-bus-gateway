# Multi-Bus Gateway — multi-protocol Modbus/HTTP/MQTT acquisition gateway.
# Copyright (C) 2024-2026 Stefan Maldaianu <stefan@multibus.dev>  — AGPL-3.0-or-later
"""What .github/workflows/release.yml may do, and in which order: only the image job can publish
or sign (CX-SEC-03), and nothing is tagged that was not scanned on both architectures (CX-TEST-02)."""
import re
from pathlib import Path

import yaml

WF = Path(__file__).resolve().parents[2] / ".github" / "workflows"
RELEASE = yaml.safe_load((WF / "release.yml").read_text())
CI = yaml.safe_load((WF / "ci.yml").read_text())
STEPS = RELEASE["jobs"]["image"]["steps"]


def _of(action):
    return [(i, s) for i, s in enumerate(STEPS) if str(s.get("uses", "")).startswith(action + "@")]


def test_only_the_image_job_can_publish_or_sign():
    assert RELEASE["permissions"] == {"contents": "read"}
    for name, job in RELEASE["jobs"].items():
        writes = {k for k, v in (job.get("permissions") or {}).items() if v == "write"}
        assert writes == ({"packages", "id-token", "attestations"} if name == "image" else set()), name
    assert RELEASE["jobs"]["image"]["needs"] == ["test"]


def test_both_images_are_pushed_without_a_tag():
    builds = _of("docker/build-push-action")
    assert [s["id"] for _, s in builds] == ["build", "build-bridge"]
    for _, s in builds:
        assert "tags" not in s["with"] and "push" not in s["with"]
        assert "push-by-digest=true" in s["with"]["outputs"]


def test_every_image_is_scanned_by_digest_on_every_architecture_before_it_is_signed_or_tagged():
    scans = _of("aquasecurity/trivy-action")
    want = {(b["id"], p) for _, b in _of("docker/build-push-action") for p in b["with"]["platforms"].split(",")}
    got = set()
    for _, s in scans:
        got.add((re.search(r"@\$\{\{ steps\.([\w-]+)\.outputs\.digest \}\}$", s["with"]["image-ref"]).group(1),
                 s["env"]["TRIVY_PLATFORM"]))
        assert str(s["with"]["exit-code"]) == "1" and "continue-on-error" not in s and "if" not in s
    assert got == want and len(got) == 4
    signs = _of("actions/attest-build-provenance")
    tag = [i for i, s in enumerate(STEPS) if "imagetools create" in str(s.get("run", ""))]
    assert len(signs) == 2 and tag == [len(STEPS) - 1]
    assert max(i for i, _ in scans) < min(i for i, _ in signs) and max(i for i, _ in signs) < tag[0]


def test_a_tag_and_main_are_scanned_and_tested_by_the_same_rules():
    scan = next(s for s in CI["jobs"]["image-scan"]["steps"] if "trivy" in str(s.get("uses")))
    for _, s in _of("aquasecurity/trivy-action"):
        assert s["uses"] == scan["uses"]
        assert {k: v for k, v in s["with"].items() if k != "image-ref"} == {
            k: v for k, v in scan["with"].items() if k != "image-ref"}

    def suite(wf):
        return next(s["run"].strip() for s in wf["jobs"]["test"]["steps"] if s.get("name") == "Run test suite")
    assert suite(RELEASE) == suite(CI)
