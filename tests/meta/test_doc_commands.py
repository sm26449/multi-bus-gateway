# Multi-Bus Gateway — multi-protocol Modbus/HTTP/MQTT acquisition gateway.
# Copyright (C) 2024-2026 Stefan Maldaianu <stefan@multibus.dev>  — AGPL-3.0-or-later
"""The commands and names in the user documents are true.

People copy them. In 2026-12 a documented backup of the history packed an empty volume, the
manual's install stopped for want of four passwords, and 30 places named a menu that was gone.
Nothing here starts a container: the shell parts are run in a temporary directory, the Compose
parts are compared with docker-compose.yml."""
import ast
import json
import re
import shlex
import shutil
import subprocess
from pathlib import Path

import pytest
import yaml

from multibus.lifecycle import bundle_stores as bs

ROOT = Path(__file__).resolve().parents[2]
PAIRS = ("alarms", "disk-full", "handover", "replace-device")
DOCS = ["README.md", "README.ro.md"] + [f"docs/{n}.md" for n in (
    "install", "operations", "upgrade-guide", "troubleshooting", "MANUAL", "MANUAL.ro", "rtu-serial",
    "config-reference", "influxdb-schema", *PAIRS, *(f"{p}.ro" for p in PAIRS))]
TEXT = {d: (ROOT / d).read_text(encoding="utf-8") for d in DOCS}
COMPOSE_TEXT = (ROOT / "docker-compose.yml").read_text(encoding="utf-8")
COMPOSE = yaml.safe_load(COMPOSE_TEXT)
REQUIRED = sorted(set(re.findall(r"\$\{(\w+):\?", COMPOSE_TEXT)))
PIN = "sed -i '/^#* *MBG_VERSION=/d' .env && echo 'MBG_VERSION="


def _blocks(text):
    """The shell blocks of a document, without the indentation of a list."""
    out = []
    for m in re.finditer(r"(?m)^( *)```(?:bash|sh)\n(.*?)^ *```", text, re.S):
        out.append(re.sub(rf"(?m)^{m[1]}", "", m[2]))
    return out


BLOCKS = [(d, b) for d in DOCS for b in _blocks(TEXT[d])]


def _commands(block):
    """Each simple command as words; what the shell would do with ; && || | is only split."""
    joined = re.sub(r"\\\n\s*", " ", block)
    for line in joined.splitlines():
        lex = shlex.shlex(line, posix=True, punctuation_chars=";&|")
        lex.whitespace_split = True
        words = []
        try:
            tokens = list(lex)
        except ValueError:                       # a loop's quotes over several lines
            continue
        for w in tokens + [";"]:
            if w and set(w) <= set(";&|"):
                if words:
                    yield words
                words = []
            else:
                words.append(w)


ALL = [(d, c) for d, b in BLOCKS for c in _commands(b)]


def _sub(words):
    """(options, subcommand, the rest) of a docker compose command."""
    rest, opts = words[2:], []
    while rest and rest[0].startswith("-"):
        n = 1 if "=" in rest[0] else 2
        opts, rest = opts + [rest[:n]], rest[n:]
    return opts, (rest or [""])[0], rest[1:]


COMPOSE_CMDS = [(d, *_sub(c)) for d, c in ALL if c[:2] == ["docker", "compose"]]


def test_the_documents_have_commands():
    assert len(BLOCKS) > 25 and len(COMPOSE_CMDS) > 40 and len(REQUIRED) == 5, REQUIRED


@pytest.mark.skipif(not shutil.which("bash"), reason="no bash here")
def test_every_block_is_valid_shell():
    bad = {}
    for d, b in BLOCKS:
        if "…" in b:
            continue
        r = subprocess.run(["bash", "-n"], input=b, capture_output=True, text=True)
        if r.returncode:
            bad[d] = r.stderr
    assert not bad


def test_compose_commands_name_what_the_compose_file_has():
    services = COMPOSE["services"]
    profiles = {p for s in services.values() for p in s.get("profiles", [])}
    bad = []
    for d, opts, sub, rest in COMPOSE_CMDS:
        for o in opts:
            if o[0] in ("-f", "--file") and not (ROOT / o[1]).exists():
                bad.append((d, o))
            if o[0] == "--profile" and o[1] not in profiles | {"extras"}:       # extras: the override shown there
                bad.append((d, o))
        if sub in ("up", "stop", "pull", "build", "restart", "start"):
            bad += [(d, sub, a) for a in rest if not a.startswith("-") and a not in services]
        elif sub in ("logs", "exec", "run"):
            takes = {"--since", "--tail", "-v", "--volume", "--entrypoint", "--user", "-u", "-e", "-w"}
            args, i = [], 0
            while i < len(rest):
                i += 2 if rest[i] in takes else 1
                if i <= len(rest) and not rest[i - 1].startswith("-") and rest[max(i - 2, 0)] not in takes:
                    args.append(rest[i - 1])
            if args and args[0] not in services:
                bad.append((d, sub, args[0]))
        elif sub not in ("down", "ps", "config", "ls", "kill", ""):
            bad.append((d, sub))
    assert not bad


def test_no_volume_is_mounted_by_a_name_docker_would_invent():
    """Compose puts the project's name in front of a volume's; `docker run -v influxdb-data:…`
    makes a new empty one and says nothing."""
    fixed = {v["name"] for v in COMPOSE["volumes"].values() if isinstance(v, dict) and v.get("name")}
    bad = []
    for d, c in ALL:
        if c[0] != "docker" or not {"run", "create"} & set(c):
            continue
        for i, w in enumerate(c[:-1]):
            src = c[i + 1].split(":")[0]
            if w in ("-v", "--volume") and not re.match(r"[/.~$]", src) and src not in fixed:
                bad.append((d, src))
    assert not bad


@pytest.mark.parametrize("service", ["influxdb"])
def test_the_backup_of_the_history_packs_the_volumes_of_the_service(service):
    paths = {v.split(":")[1].lstrip("/") for v in COMPOSE["services"][service]["volumes"]}
    runs = [r for d, _o, s, r in COMPOSE_CMDS if d == "docs/operations.md" and s == "run" and service in r]
    assert len(runs) == 2                                    # there and back
    pack = next(r for r in runs if "tar" in r)
    assert paths <= set(pack)
    back = next(r for r in runs if "sh" in r)[-1]
    assert all(f"/{p}" in back for p in paths)


def test_every_install_block_sets_the_passwords_before_it_starts():
    asked = [v for v in REQUIRED if v != "MQTT_USERNAME"]         # .env.example has one
    seen = 0
    for d, b in BLOCKS:
        if "cp .env.example .env" not in b and ".env.example -o .env" not in b:
            continue
        seen += 1
        before = re.split(r"(?m)^\s*docker compose (?:pull|up|build)", b)[0]
        assert all(v in before for v in asked), d
    assert seen >= 5
    for d, t in TEXT.items():                                     # nor in a sentence
        assert not re.search(r"\.env\.example \.env`? *&&", t), d


def _run(script, cwd):
    subprocess.run(["sh", "-ec", script], cwd=cwd, check=True, capture_output=True, timeout=20)


def _env(p):
    return dict(ln.split("=", 1) for ln in (p / ".env").read_text().splitlines() if re.match(r"\w+=", ln))


def test_the_password_loop_works_and_can_be_run_twice(tmp_path):
    loops = {re.search(r"(?ms)^for v in MQTT_PASSWORD.*?^done$", b)[0] for _d, b in BLOCKS if "for v in MQTT_PASSWORD" in b}
    assert len(loops) == 1, "the same words in every document"
    shutil.copy(ROOT / ".env.example", tmp_path / ".env")
    _run(loops.copy().pop(), tmp_path)
    first = _env(tmp_path)
    assert all(first.get(v) for v in REQUIRED)
    assert len({first[v] for v in REQUIRED}) == len(REQUIRED) and "change-me" not in str(first)
    _run(loops.pop(), tmp_path)
    assert _env(tmp_path) == first


def test_a_pinned_version_stays_pinned(tmp_path):
    for d, t in TEXT.items():
        assert not re.search(r"MBG_VERSION=\S+ docker", t), f"{d}: it holds for that one command only"
    lines = {ln.strip() for _d, b in BLOCKS for ln in b.splitlines() if "MBG_VERSION=" in ln}
    assert len(lines) >= 2 and all(ln.startswith(PIN) for ln in lines), lines
    for start in ((ROOT / ".env.example").read_text(), "A=1\nMBG_VERSION=3.0.0\n", "A=1\n"):
        for ln in lines:
            (tmp_path / ".env").write_text(start)
            _run(ln, tmp_path)
            assert re.findall(r"(?m)^.*MBG_VERSION=.*$", (tmp_path / ".env").read_text()) == [
                "MBG_VERSION=" + re.search(r"echo 'MBG_VERSION=([\d.]+)'", ln)[1]]


def test_nobody_is_sent_to_a_menu_that_is_gone():
    files = [*DOCS, ".env.example", "docker-compose.yml", "main.py", "config/config.example.yaml",
             *(str(p.relative_to(ROOT)) for p in (ROOT / "multibus").rglob("*.py"))]
    bad = [f"{f}: {ln.strip()[:90]}" for f in files for ln in (ROOT / f).read_text(encoding="utf-8").splitlines()
           if re.search(r"\bConfig *(→|->)", ln)]
    assert not bad


@pytest.mark.parametrize("lang,head", [("en", "System → Settings → "), ("ro", "Sistem → Setări → ")])
def test_the_settings_tabs_have_the_names_of_the_page(lang, head):
    words = set(v for v in json.loads((ROOT / f"ui/languages/{lang}.json").read_text(encoding="utf-8")).values()
                if isinstance(v, str))
    # a tab whose name is the same in every language is written in the page itself
    page = (ROOT / "ui/templates/index.html").read_text(encoding="utf-8")
    words |= {n.strip() for n in re.findall(r'data-cfgtab="[^"]*"[^>]*><i [^>]*></i>([^<]+)</button>', page)}
    bad, seen = [], 0
    for d, t in TEXT.items():
        for m in re.finditer(re.escape(head) + r"([^*→:;,.()|]+)", re.sub(r"\s+", " ", t)):
            seen += 1
            bad += [(d, name) for name in map(str.strip, m[1].split("/")) if name not in words]
    assert seen > 5 and not bad


@pytest.mark.parametrize("doc", ["README.md", "README.ro.md"])
def test_the_project_structure_is_the_tree(doc):
    block = re.search(r"```\n(multi-bus-gateway/\n.*?)```", TEXT[doc], re.S)[1]
    bad = []
    for ln in block.splitlines()[1:]:
        depth, names = re.match(r"((?:│   )*)[├└]── (.*)", ln).groups()
        for n in names.split("#")[0].split("·"):
            p = ROOT / ("multibus" if depth else "") / n.strip()
            if not p.exists() and n.strip() not in ("serial-bridge/",):
                bad.append(n.strip())
    assert not bad


def _slug(h):
    h = re.sub(r"\[([^]]*)\]\([^)]*\)", r"\1", h)
    return re.sub(r"[^\w\- ]", "", h.strip().lower()).replace(" ", "-")


def test_links_between_the_documents_lead_somewhere():
    bad = []
    for d, t in TEXT.items():
        for target in re.findall(r"\]\((?!https?:|mailto:)([^)\s]+)\)", t):
            f, _, anchor = target.partition("#")
            p = (ROOT / d).parent / f if f else ROOT / d
            if not p.exists():
                bad.append((d, target))
            elif anchor and p.suffix == ".md":
                heads = {_slug(h) for h in re.findall(r"(?m)^#+ (.*)$", p.read_text(encoding="utf-8"))}
                if anchor not in heads:
                    bad.append((d, target))
    assert not bad


def test_the_table_of_what_to_back_up_is_the_table_of_the_code():
    said = {}
    for ln in TEXT["docs/operations.md"].split("| File | What it holds | Export")[1].split("\n\n")[0].splitlines()[2:]:
        name, _what, export, point = [c.strip() for c in ln.strip("|").split("|")]
        for f in re.findall(r"`([^`]+)`", name):
            said[f.rstrip("/")] = (export, point)
    bad = []
    for s in bs.STORES:
        key = s.pattern[:-2] if s.pattern.endswith("/*") else s.pattern.rstrip("*")
        if key not in said:
            if s.export != "no" or s.snapshot:
                bad.append(f"{key}: not in the table")
            continue
        export, point = said[key]
        want = {"yes": "yes", "secrets": "only with secrets", "no": "no"}[s.export]
        if not export.strip("*").startswith(want) or (point.startswith("yes")) != s.snapshot:
            bad.append(f"{key}: {export} / {point}, the code says {want} / {s.snapshot}")
    assert not bad


def _alarm_texts(doc):
    rows = [ln for ln in TEXT[doc].splitlines() if ln.startswith("| ") and not ln.startswith(("| Alarm", "|--"))]
    return [m for ln in rows for m in re.findall(r"`([^`]+)`", re.split(r"(?<!\\)\|", ln)[1])]


def test_every_alarm_the_page_explains_exists():
    code = []
    for p in (ROOT / "multibus").rglob("*.py"):
        for node in ast.walk(ast.parse(p.read_text(encoding="utf-8"))):
            if isinstance(node, ast.JoinedStr):
                code.append("".join(v.value if isinstance(v, ast.Constant) else "…" for v in node.values))
            elif isinstance(node, ast.Constant) and isinstance(node.value, str) and " " in node.value:
                code.append(re.sub(r"\{[^{}]*\}", "…", node.value))
    whole = "\n".join(code) + "\nMQTT\nInfluxDB\n"
    # built from parts: the reason of a link without one, and "{side} {danger|warning} limit"
    assert "not responding" in whole
    whole += "down — not responding\n"
    whole += "\n".join(f"{a} {b} limit " for a in ("above", "below") for b in ("danger", "warning"))
    texts = _alarm_texts("docs/alarms.md")
    assert len(texts) > 25 and texts == _alarm_texts("docs/alarms.ro.md")
    bad = [t for t in texts for part in t.split("…") if part.strip(" ()…") and part not in whole]
    assert not bad


@pytest.mark.parametrize("name", PAIRS)
def test_the_short_pages_say_the_same_in_both_languages(name):
    en, ro = TEXT[f"docs/{name}.md"], TEXT[f"docs/{name}.{'ro'}.md"]
    for mark in (r"(?m)^#+ ", r"(?m)^\| ", r"(?m)^- \[ \]", r"(?m)^\d\. "):
        assert len(re.findall(mark, en)) == len(re.findall(mark, ro)), mark
    code = [[re.sub(r"\s*#.*", "", ln) for b in _blocks(t) for ln in b.splitlines()] for t in (en, ro)]
    assert code[0] == code[1]
    assert f"({name}.{'ro'}.md)" in en and f"({name}.md)" in ro
