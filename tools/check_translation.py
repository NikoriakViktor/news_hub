"""Compare x.en.md with x.md: nothing may be lost or changed except the language.

Same headings (level + anchor), same code blocks in the same order (comments may differ), same link targets,
same table sizes and admonitions, and no Ukrainian text left outside code. A note that only the English page needs
goes between <!-- en-only --> and <!-- /en-only -->.

Usage:  python tools/check_translation.py [docs/page.en.md ...]      (default: every *.en.md in docs/)
"""
from __future__ import annotations

import re
import sys
from pathlib import Path

DOCS = Path(__file__).resolve().parent.parent / "docs"
FENCE = re.compile(r"^( *)(`{3,})([^\n]*)\n(.*?)^\1\2[ ]*$", re.M | re.S)
EN_ONLY = re.compile(r"<!-- en-only -->.*?<!-- /en-only -->\n*", re.S)
CYRILLIC = re.compile(r"[А-Яа-яІіЇїЄєҐґ]+")


def blocks(text: str) -> list[tuple[str, str]]:
    return [(m[3].split()[0] if m[3].split() else "", m[4]) for m in FENCE.finditer(text)]


def skeleton(kind: str, code: str) -> str:
    """Code without comments, docstrings and Ukrainian words: this part must not change."""
    if kind == "mermaid":
        return " ".join(re.findall(r"classDef \w+|^\s*class [\w,]+ \w+|-->|-\.->|--&gt;|subgraph", code, re.M))
    if kind == "text":
        return code
    code = re.sub(r'"""(.*?)"""', '""""""', code, flags=re.S)
    code = re.sub(r"(?m)(^|\s)(#|--|//)\s.*$", "", code)
    return re.sub(r"\s+", " ", code).strip()


def facts(text: str) -> dict[str, list]:
    prose = FENCE.sub("", text)
    return {
        "headings": [(len(a), c or "") for a, c in re.findall(r"^(#{1,6}) .*?(\{ *#[\w-]+ *\})?\s*$", prose, re.M)],
        "links": sorted(re.sub(r"(nikoriak\.dev/[\w-]+/)en/", r"\1", link.replace("tiangolo.com/uk/", "tiangolo.com/")) for link in re.findall(r"\]\(([^)\s]+)", prose)),
        "admonitions": re.findall(r"^ *([?!]{3}\+? \w+)", prose, re.M),
        "tabs": re.findall(r"^ *(===) ", prose, re.M),
        "tables": [row.count("|") for row in re.findall(r"^ *\|[-:| ]+\|\s*$", prose, re.M)],
        "table rows": [len(re.findall(r"^ *\|.*\|\s*$", prose, re.M))],
        "code": [(kind, skeleton(kind, code)) for kind, code in blocks(text)],
    }


def check(en: Path) -> list[str]:
    uk = en.with_name(en.name.removesuffix(".en.md") + ".md")
    source, target = uk.read_text(encoding="utf-8"), en.read_text(encoding="utf-8")
    target = EN_ONLY.sub("", target)
    problems = []
    a, b = facts(source), facts(target)
    for name in a:
        if a[name] != b[name]:
            where = next((i for i, (x, y) in enumerate(zip(a[name], b[name])) if x != y), min(len(a[name]), len(b[name])))
            show = lambda items: repr(items[where])[:300] if where < len(items) else "—"
            problems.append(f"{name}: {len(a[name])} vs {len(b[name])}, first difference #{where}\n    uk {show(a[name])}\n    en {show(b[name])}")
    prose = re.sub(r"`[^`\n]*`|<code>.*?</code>", "", FENCE.sub("", target))      # inline code first: it may hold quotes
    prose = re.sub(r"«[^»\n]*»|\"[^\"\n]*\"", "", prose)
    left = [f"{n}: {line.strip()[:120]}" for n, line in enumerate(prose.splitlines(), 1) if CYRILLIC.search(line)]
    if left:
        problems.append(f"Ukrainian outside code and quotes, {len(left)} lines:\n    " + "\n    ".join(left[:15]))
    return problems


def main(args: list[str]) -> int:
    failed = 0
    for page in [Path(a).resolve() for a in args] or sorted(DOCS.rglob("*.en.md")):
        problems = check(page)
        failed += bool(problems)
        print(("FAIL " if problems else "ok   ") + page.name)
        for problem in problems:
            print("  " + problem)
    return failed > 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
