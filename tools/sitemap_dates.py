"""Put the date of the last change of every page into the sitemaps.

Zensical writes no <lastmod>, so a search engine cannot see which chapters were rewritten and has to
guess what to read again. The date is that of the last commit that touched the page's source file
(the workflow checks out the whole history). A page without a source file gets no date: a made-up
date is worse than none, search engines stop trusting the whole sitemap.

Run it last, after every script that rewrites the sitemap:  python tools/sitemap_dates.py site
"""
from __future__ import annotations

import gzip
import subprocess
import sys
import xml.etree.ElementTree as ET
from pathlib import Path
from urllib.parse import unquote, urlsplit

NS = "http://www.sitemaps.org/schemas/sitemap/0.9"
ET.register_namespace("", NS)
ET.register_namespace("xhtml", "http://www.w3.org/1999/xhtml")


def commit_dates(root: Path) -> dict[str, str]:
    """{path from the root of the repository: date of its last commit}; git lists the newest commit first."""
    log = subprocess.run(["git", "-c", "core.quotePath=false", "log", "--format=%x00%cs", "--name-only", "--", "docs"],
                         cwd=root, check=True, capture_output=True, encoding="utf-8").stdout
    dates: dict[str, str] = {}
    for commit in log.split("\0")[1:]:
        date, *files = commit.split("\n")
        for name in filter(None, files):
            dates.setdefault(name, date)
    return dates


def sources(route: str) -> list[str]:
    """Where the page of a route may come from. English pages live in docs/en/x.md or beside the original as x.en.md."""
    def files(path: str, suffixes: tuple[str, ...]) -> list[str]:
        path = path.rstrip("/")
        stems = [f"{path}/index", f"{path}/README"] if path else ["index", "README"]
        return [f"docs/{stem}{suffix}" for stem in ([path] if path else []) + stems for suffix in suffixes]

    if route.endswith(".html"):
        return [f"docs/{route}"]
    found = files(route, (".md", ".ipynb"))
    if route.startswith("en/"):
        found += files(route.removeprefix("en/"), (".en.md",))
    return found


def add_dates(site: Path, root: Path) -> tuple[int, list[str]]:
    dates, dated, unknown = commit_dates(root), 0, []
    for sitemap in filter(Path.is_file, (site / "sitemap.xml", site / "en/sitemap.xml")):
        tree = ET.parse(sitemap)
        for entry in tree.getroot().iter(f"{{{NS}}}url"):
            loc = entry.find(f"{{{NS}}}loc")
            assert loc is not None and loc.text
            route = unquote(urlsplit(loc.text.strip()).path).split("/", 2)[2]       # without /<book>/
            date = next((dates[name] for name in sources(route) if name in dates), None)
            for old in entry.findall(f"{{{NS}}}lastmod"):
                entry.remove(old)
            if date is None:
                unknown.append(route)
                continue
            lastmod = ET.Element(f"{{{NS}}}lastmod")
            lastmod.text = date
            entry.insert(list(entry).index(loc) + 1, lastmod)                       # the schema wants it after <loc>
            dated += 1
        ET.indent(tree)
        tree.write(sitemap, encoding="utf-8", xml_declaration=True)
        zipped = sitemap.with_suffix(".xml.gz")
        if zipped.exists():
            zipped.write_bytes(gzip.compress(sitemap.read_bytes(), mtime=0))
    return dated, unknown


if __name__ == "__main__":
    count, missing = add_dates(Path(sys.argv[1] if len(sys.argv) > 1 else "site"), Path(__file__).resolve().parent.parent)
    print(f"sitemap_dates: {count} pages dated, {len(missing)} without a source file {missing[:5]}")
    if missing and len(missing) > count // 20:
        sys.exit("sitemap_dates: too many pages without a source file: the route rules no longer match the build")
