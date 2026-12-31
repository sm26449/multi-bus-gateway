# Multi-Bus Gateway — multi-protocol Modbus/HTTP/MQTT acquisition gateway.
# Copyright (C) 2024-2026 Stefan Maldaianu <stefan@multibus.dev>  — AGPL-3.0-or-later
"""The Help page's text, made from the manual (ADR-0090).

    python tools/build_help.py            # writes ui/help/{en,ro}.json
    python tools/build_help.py --check    # exit 1 when a written file is not what the docs say now
    python tools/build_help.py --list     # the ids, to name in docs/help/*.json

The manual stays the only source: a chapter (##) and its parts (###) become the sections of the
page, every "Symptom" table and docs/alarms*.md its list of problems. What only the page has (short
titles, areas, step guides, what the "?" of a page says) is in docs/help/<lang>.json.
Ids come from the manual's own numbers, so the two languages share them: s5-2 is § 5.2 in both.
"""
import html
import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DOCS, OUT = ROOT / "docs", ROOT / "ui" / "help"
REPO = "https://github.com/sm26449/multi-bus-gateway/blob/main/docs/"
FILES = {
    "en": {"manual": "MANUAL.md", "ui": "UI-GUIDE.md", "replace": "replace-device.md", "alarms": "alarms.md", "symptom": "Symptom", "alarm": "Alarm",
           "step": "step", "warn": r"⚠|Warning|Careful",
           "code": {"yaml": "Configuration example (YAML)", "bash": "Terminal commands", "json": "JSON example", "python": "Python example", "": "Example"}},
    "ro": {"manual": "MANUAL.ro.md", "ui": "GHID-UI.md", "replace": "replace-device.ro.md", "alarms": "alarms.ro.md", "symptom": "Simptom", "alarm": "Alarma",
           "step": "pasul", "warn": r"⚠|Atenție",
           "code": {"yaml": "Exemplu de configurare (YAML)", "bash": "Comenzi pentru terminal", "json": "Exemplu JSON", "python": "Exemplu Python", "": "Exemplu"}},
}
_ITEM = re.compile(r"^( {0,3})([-*]|\d+\.)( +)")
_RULE = re.compile(r"^\s*\|[\s:|-]+\|\s*$")


def _esc(s):
    return html.escape(s, quote=True).replace("&#x27;", "'")


def _slug(s):
    return re.sub(r"\s", "-", re.sub(r"[^\w\s-]", "", s.lower()).strip())


def _cells(line):
    return [c.strip().replace("\\|", "|") for c in re.split(r"(?<!\\)\|", re.sub(r"^\||\|$", "", line.strip()))]


def _bare(h):
    return re.sub(r"<[^>]+>", "", h)


class Help:
    def __init__(self, lang):
        self.lang, self.f = lang, FILES[lang]
        self.own = json.loads((DOCS / "help" / f"{lang}.json").read_text(encoding="utf-8"))
        self.secs, self.by_num, self.by_slug, self.titles = [], {}, {}, {}
        self.ui_num, self.here = {}, self.by_num        # the visual guide has numbers of its own
        self.dead = []                                  # a link to a chapter that is not there

    def _read(self, name):
        return (DOCS / self.f[name]).read_text(encoding="utf-8")

    # ── a line of text ───────────────────────────────────────────────────
    def inline(self, s, keep=None):
        """Markdown in a line → HTML. What is done already is kept aside under a mark, so a later
        step cannot read it again; the words of a link share the marks of the line they are in."""
        whole, keep = keep is None, [] if keep is None else keep

        def k(h):
            keep.append(h)
            return f"⟦{len(keep) - 1}⟧"

        def link(m):
            text, to = m.group(1), m.group(2)
            if to.startswith("#"):
                sid = self.by_slug.get(to[1:])
                if sid and re.fullmatch(r"§\s?[\w.]+", text):
                    return k(f'<a href="#/help/{sid}">{_esc(self.titles[sid])}</a>')
                text = re.sub(r"§\s?", "", text)
                if not sid:
                    self.dead.append(to)
                    return self.inline(text, keep)
                return k(f'<a href="#/help/{sid}">{self.inline(text, keep)}</a>')
            # a § in the words of a link to another document is that document's own number
            words = self.inline(re.sub(r"§\s?", "", text), keep)
            if not re.match(r"https?:", to):
                to = REPO + to if not to.startswith("../") else REPO.replace("/docs/", "/") + to[3:]
            return k(f'<a href="{_esc(to)}" target="_blank" rel="noopener">{words}</a>')

        s = re.sub(r"(\x60+)(.*?)\1", lambda m: k(f"<code>{_esc(m.group(2).strip())}</code>"), s, flags=re.S)
        s = re.sub(r"!\[[^\]]*\]\([^)]+\)", "", s)
        s = re.sub(r"\[([^\]]+)\]\(([^)\s]+)\)", link, s)
        s = _esc(s)

        def par(m):
            nums = self.by_num if m.group(1) else self.here
            sid = nums.get(m.group(2) + (m.group(3) or "")) or nums.get(m.group(2))
            if not sid:
                return m.group(0)
            step = f', {self.f["step"]} {m.group(4)}' if m.group(4) else ""
            return k(f'<a href="#/help/{sid}">{_esc(self.titles[sid])}</a>') + step
        s = re.sub(r"(MANUAL(?:\.ro)?\.md )?§\s?(\d+[a-e]?)(\.\d+)?(?:\s+" + self.f["step"] + r" (\d+))?", par, s)
        s = re.sub(r"\*\*(.+?)\*\*", r"<strong>\1</strong>", s, flags=re.S)
        s = re.sub(r"(^|[^*\w])\*([^*\s][^*]*?)\*(?!\w)", r"\1<em>\2</em>", s)
        while whole and "⟦" in s:
            s = re.sub(r"⟦(\d+)⟧", lambda m: keep[int(m.group(1))], s)
        return s

    # ── a block of lines ─────────────────────────────────────────────────
    def blocks(self, lines, sid=None, toc=None):
        out, i, n = [], 0, len(lines)
        while i < n:
            ln = lines[i]
            if not ln.strip() or ln.startswith("<!--") or re.match(r"^---+\s*$", ln):
                i += 1
                continue
            m = re.match(r"^( *)\x60\x60\x60(\w*)", ln)
            if m:
                code, i = [], i + 1
                while i < n and not re.match(r"^ *\x60\x60\x60", lines[i]):
                    code.append(re.sub(r"^ {0,%d}" % len(m.group(1)), "", lines[i]))
                    i += 1
                i += 1
                name = self.f["code"].get(m.group(2), self.f["code"][""])
                out.append(f'<details class="tech"><summary>{name}</summary><pre><code>{_esc(chr(10).join(code))}</code></pre></details>')
                continue
            m = re.match(r"^#{3,6} (.*)", ln)
            if m:
                out.append(f"<h3>{self.inline(m.group(1))}</h3>")
                i += 1
                continue
            if ln.lstrip().startswith("|") and i + 1 < n and _RULE.match(lines[i + 1]):
                head = [self.inline(c) for c in _cells(ln)]
                i, rows = i + 2, []
                while i < n and lines[i].lstrip().startswith("|"):
                    rows.append("<tr>" + "".join(
                        f'<td data-l="{_esc(html.unescape(_bare(head[j]))) if j < len(head) else ""}">{self.inline(c)}</td>'
                        for j, c in enumerate(_cells(lines[i]))) + "</tr>")
                    i += 1
                out.append("<table><thead><tr>" + "".join(f"<th>{h}</th>" for h in head) + "</tr></thead><tbody>" + "".join(rows) + "</tbody></table>")
                continue
            if ln.startswith(">"):
                q = []
                while i < n and lines[i].startswith(">"):
                    q.append(re.sub(r"^> ?", "", lines[i]))
                    i += 1
                kind = "warn" if re.search(self.f["warn"], " ".join(q)) else "tip"
                out.append(f'<aside class="{kind}">' + self.blocks([x.replace("⚠️ ", "") for x in q]) + "</aside>")
                continue
            m = _ITEM.match(ln)
            if m:
                i = self._list(lines, i, m, out, sid, toc)
                continue
            p = []
            while i < n and lines[i].strip() and not re.match(r"^(#{1,6} |>|\x60\x60\x60|---+\s*$|\s*\|)", lines[i]) and not (p and _ITEM.match(lines[i])):
                p.append(lines[i].strip())
                i += 1
            if not p:
                p.append(lines[i].strip())
                i += 1
            h = self.inline(" ".join(p))
            if h.strip():
                out.append(f'<aside class="warn"><p>{h}</p></aside>' if re.match(r"<strong>(Atenție|Warning|Careful)", h) else f"<p>{h}</p>")
        return "".join(out)

    def _list(self, lines, i, m, out, sid, toc):
        n, ordered, indent, items = len(lines), m.group(2)[0].isdigit(), len(m.group(1)), []
        while i < n:
            m = _ITEM.match(lines[i])
            if not m or len(m.group(1)) != indent or m.group(2)[0].isdigit() != ordered:
                break
            width, item, gap = len(m.group(0)), [lines[i][len(m.group(0)):]], False
            i += 1
            while i < n:
                x = lines[i]
                if not x.strip():
                    gap = True
                    item.append("")
                    i += 1
                    continue
                sp = len(x) - len(x.lstrip())
                if sp >= min(width, indent + 2):
                    item.append(x[min(sp, width):])
                    gap = False
                elif not gap and not _ITEM.match(x) and not re.match(r"^(#|\||>|\x60\x60\x60|---)", x):
                    item.append(x)
                else:
                    break
                i += 1
            h = re.sub(r"^<p>(.*?)</p>", r"\1", self.blocks(item), count=1, flags=re.S)
            lead = re.match(r"<strong>(.{2,70}?)</strong>", h, re.S) if toc is not None else None
            at = ""
            if lead:                                    # an item that begins in bold can be linked to
                at = f"{sid}--{len(toc) + 1}"
                toc.append([at, re.sub(r"[.:?]$", "", _bare(lead.group(1)))])
                at = f' id="{at}"'
            items.append(f"<li{at}>{h}</li>")
        tag = "ol" if ordered else "ul"
        out.append(f"<{tag}>{''.join(items)}</{tag}>")
        return i

    # ── a document, cut at its headings ──────────────────────────────────
    def cut(self, text, pre):
        cur = chap = None
        fence, nth = False, 0
        for ln in text.split("\n"):
            if ln.startswith("\x60\x60\x60"):
                fence = not fence
            m = None if fence else re.match(r"^(##|###) (.*)", ln)
            if not m:
                if cur:
                    cur["L"].append(ln)
                continue
            num = re.match(r"^(\d+[a-e]?(?:\.\d+[a-z]?)?)\.? (.*)", m.group(2))
            if m.group(1) == "##":
                if not num:
                    cur = chap = None
                    continue
                sid = chap = pre + num.group(1)
                nth = 0
            else:
                if not chap:
                    continue
                nth += 1
                sid = pre + num.group(1).replace(".", "-") if num else f"{chap}-x{nth}"
            title = re.sub(r"^(Active|Sistem|Analiză|Assets|System|Analysis) → ", "", (num.group(2) if num else m.group(2)).replace("\x60", ""))
            title = re.sub(r" \((Dashboard|Assets.*|Active →.*|Date →.*|Data →.*)\)$", "", title)
            cur = {"id": sid, "up": chap if m.group(1) == "###" else None, "t": self.own["titles"].get(sid, title), "L": []}
            self.secs.append(cur)
            self.titles[sid] = cur["t"]
            if pre == "s":
                self.by_slug[_slug(m.group(2))] = sid
            if num and pre in "sg":
                (self.by_num if pre == "s" else self.ui_num)[num.group(1)] = sid

    def build(self):
        self.cut(self._read("manual"), "s")
        self.cut(self._read("ui"), "g")
        rep = self._read("replace").split("\n")
        at = next(i for i, x in enumerate(rep) if x.startswith("# "))
        self.cut(f"## 1. {rep[at][2:]}\n" + re.sub(r"^## ", "#### ", "\n".join(rep[at + 1:]), flags=re.M), "r")
        problems = []
        for s in self.secs:
            lines, toc = s.pop("L"), []
            self.here = self.ui_num if s["id"].startswith("g") else self.by_num
            s["h"] = self.blocks(lines, s["id"], toc)
            if len(toc) > 2:
                s["toc"] = toc
            if any(x.startswith(f'| {self.f["symptom"]}') for x in lines):
                rows = [_cells(x) for x in lines if x.startswith("|") and not _RULE.match(x) and not x.startswith(f'| {self.f["symptom"]}')]
                problems += [{"id": f"{s['id']}-p{n}", "q": self.inline(c[0]), "a": self.inline(c[1]), "s": s["id"]}
                             for n, c in enumerate(rows, 1) if len(c) > 1 and c[1]]
        self.here = self.by_num
        group, nth, n = "", 0, 0
        for ln in self._read("alarms").split("\n"):
            m = re.match(r"^## (.*)", ln)
            if m:
                group, nth, n = m.group(1), nth + 1, 0
            if not ln.startswith("|") or _RULE.match(ln) or re.match(r"^\| ?" + self.f["alarm"], ln):
                continue
            c = _cells(ln)
            if len(c) == 3:
                n += 1
                problems.append({"id": f"a{nth}-p{n}", "q": self.inline(c[0]), "m": self.inline(c[1]), "a": self.inline(c[2]), "g": group})
        for s in self.secs:
            if s["up"] is None:
                del s["up"]
        return {"secs": self.secs, "problems": problems, **{k: v for k, v in self.own.items() if k != "titles"}}


def render(data):
    """One chapter, problem or guide a line: a change can be read, and a check can name its line."""
    def one(v):
        return json.dumps(v, ensure_ascii=False, separators=(",", ":"))
    return "{\n" + ",\n".join(f"{one(k)}:" + ("[\n" + ",\n".join(map(one, v)) + "\n]" if isinstance(v, list) and v and isinstance(v[0], dict) else one(v))
                               for k, v in data.items()) + "\n}\n"


def main(argv):
    stale = []
    for lang in FILES:
        h = Help(lang)
        data = h.build()
        if "--list" in argv:
            for s in data["secs"]:
                print(lang, s["id"], "|", s["t"])
            for p in data["problems"]:
                print(lang, p["id"], "|", _bare(p["q"]))
            print(lang, "links to no chapter:", h.dead)
            continue
        text, path = render(data), OUT / f"{lang}.json"
        if "--check" in argv:
            if not path.exists() or path.read_text(encoding="utf-8") != text:
                stale.append(path.relative_to(ROOT).as_posix())
            continue
        OUT.mkdir(exist_ok=True)
        path.write_text(text, encoding="utf-8")
        print(path.relative_to(ROOT), len(data["secs"]), "sections", len(data["problems"]), "problems", len(text.encode()), "bytes")
    if stale:
        print("not what the docs say now, run python tools/build_help.py:", ", ".join(stale))
    return 1 if stale else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
