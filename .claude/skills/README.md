# Skills

Third-party Claude Code skills vendored into this repository. Each folder keeps its upstream licence file.

| Skill | Source | Commit | Licence | Purpose here |
|---|---|---|---|---|
| `beautifulsoup-parsing` | [Mindrally/skills · beautifulsoup-parsing](https://github.com/Mindrally/skills/tree/main/beautifulsoup-parsing) | `7682ca7` | Apache-2.0 (`beautifulsoup-parsing/LICENSE`) | reference for the BeautifulSoup chapters of the book (`docs/01_http_and_rest/html_parsing.md`, `scraping_responsibly.md`, `docs/tutorials/01_fastapi_basics/parser.md`) |

## Known inaccuracies in `beautifulsoup-parsing/SKILL.md`

The book follows the official documentation (https://www.crummy.com/software/BeautifulSoup/bs4/doc/), not these lines:

- `str(element)` is labelled «Inner HTML». It is the **outer** HTML (the tag with its own markup); inner HTML is `element.decode_contents()`.
- `next_element` / `previous_element` are described as skipping whitespace. Neither they nor `next_sibling` / `previous_sibling` skip whitespace strings; `find_next_sibling()` and the other `find_*` methods do, because they search for tags.
- The scraping example sends a browser-like `User-Agent`. The book teaches an honest one that names the bot and gives a contact URL.
