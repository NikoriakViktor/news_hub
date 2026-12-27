---
title: "Claude Code Exercises: Test-Driven Development with AI"
description: "Practice with an AI agent: add a news source test first, create your own skill, find a test that locks in a bug, and spot dangerous permissions."
---

# Claude Code Exercises: Test-Driven Development with AI

**In short.** To learn to work with an AI agent, first write a test for a new news source and give the code to the agent. Then find the mistake in two examples: a test that locks in wrong behaviour, and permissions that are too wide. Claude Code is welcome for these exercises, but not required.

> **What you will take from this page.** You will make sure the step works, go through a checklist and a table of typical mistakes, and then solve tasks: a worked example (an HTML page instead of RSS: test first, code second), a change to the example, a third source on your own through the skill, and two "find the bug" tasks: a test that locks in a bug, and "simplified" permissions.

## Check That the Step Works { #check }

From the folder `steps/06_ai_dev_tools`:

```text
$ pytest -q -p no:cacheprovider
........................................................................ [ 63%]
.........................................                                [100%]
113 passed in 3.19s
$ pytest -m unit -q -p no:cacheprovider
............................................................             [100%]
60 passed, 53 deselected in 0.79s
$ mypy --strict news_hub
Success: no issues found in 13 source files
```

Compared with step 5 (92 tests), 21 were added: 18 specification tests in `test_pravda.py` (order and duplicates, clean fields, Kyiv time, the "RSS → model" pipeline, 11 domains, `POST /api/scrape` for rbc.ua only, no network, broken XML) and 3 reviewer's tests in `test_pravda_review.py` (no `<category>`, a missing or broken `<pubDate>`, no system zone database). All 21 are `unit`: the hook runs them after every `.py` edit.

??? question "Think: why are all 21 new tests `unit` and none `integration`?"
    Because `parse_pravda_rss` works with a string and not the network, and returns plain `RawNews` dictionaries; `NewsItem` is an ordinary Pydantic model. You need no database, no Redis and no HTTP to check them. So they went into `tests/unit/`, got the marker from the folder ([step 5](../05_api_testing/test_layers.md)) and are run by the hook after every edit, exactly where the agent works most often. One test even **proves** that there is no network: `test_parser_does_not_touch_network` forbids `socket.create_connection`.

## Checklist { #checklist }

- [ ] `pytest -q` gives `113 passed`; `pytest -m unit` gives `60 passed, 53 deselected`; `mypy --strict news_hub` is clean.
- [ ] The hook, run by hand with an event for `news_hub/rss.py`, ends with code `0`; for `README.md` it ends with `0` without running tests.
- [ ] You can explain every line of `.claude/settings.json`: why `pytest` is in `allow`, editing `tests/` is in `ask`, and `pip install` and `WebFetch` are in `deny`.
- [ ] You can explain why `allow` from a repository has no effect in an untrusted folder, while `deny` and the hook do.
- [ ] `parse_pravda_rss` on the fixture gives 4 raw news items, `validate_news` gives 3 valid ones and `«Відео дня»` in `rejected`.
- [ ] You can name the three flaws of the agent's code that the review found, and the test that catches each.

## Typical Mistakes { #mistakes }

| Symptom | Cause | What to do |
|---|---|---|
| `ZoneInfoNotFoundError: 'No time zone found with key Europe/Kyiv'` on `import news_hub.rss` (Windows) | Windows has no system time zone database, and `tzdata` is not installed | `pip install -r requirements.txt`: it has `tzdata>=2024.1` |
| only `test_rss_module_imports_without_system_tz_database` fails (`1 failed, 112 passed`) | there is no `tzdata` in the virtual environment, on Linux too | the same: `pip install -r requirements.txt` |
| `ModuleNotFoundError: No module named 'news_hub'` in your own script | the script is outside the step folder: `python script.py` looks for packages next to the script, while `pytest` finds them thanks to `pythonpath = .` in `pytest.ini` | put the script into `steps/06_ai_dev_tools` or run `PYTHONPATH=. python path/to/script.py` from there |
| the agent asks permission for `pytest` every time although `Bash(pytest *)` is in `allow` | the folder is not trusted: `allow` from `.claude/settings.json` is ignored | run `claude` interactively in the folder once and accept the trust dialog; in `claude -p` use `--allowedTools` |
| the hook does not run the tests | the hook command is `python …`, but there is no `python` in the shell `PATH` (only `python3`), or the environment with `pytest` is not activated | check `python -m pytest --version` in the same shell; run the hook by hand as in [section 1](ai_ready_project.md#hook-result) |
| "all tests are green", but files in `tests/` were changed | the agent fitted the tests to the code | `git diff --stat tests/` before anything else; `ask: Edit(./tests/**)` in the permissions |
| the agent's fixture has "news" with plausible headlines | the agent invented data because it had no real data | the human gives the fixture; mark an invented one with a comment, as in `pravda_rss.xml` |

## Practice { #practice }

### A Worked Example: an HTML Page instead of RSS { #worked-example }

Sometimes a site returns an error page or a captcha page instead of the feed, with code `200`. What will `parse_pravda_rss` do?

??? question "Think: broken XML gives `ValueError`, which the specification checks. Is the HTML page `<html><body><h1>403 Forbidden</h1></body></html>` broken XML?"
    No. It is perfectly valid XML: the tags are opened and closed, the nesting is right. `ET.fromstring` parses it without any error. It simply has no `<item>`, and the loop `root.iter("item")` does not run a single time. The run is below ([`examples/ai_dev_tools/rss_demo.py`](https://github.com/NikoriakViktor/news_hub/blob/main/examples/ai_dev_tools/rss_demo.py), section 5).

```python
from news_hub.rss import parse_pravda_rss

print(parse_pravda_rss("<html><body><h1>403 Forbidden</h1></body></html>"))
print(parse_pravda_rss("<rss><channel></channel></rss>"))
```

```text
[]
[]
```

An empty feed and an error page give the same result, `[]`. Nobody will see the error: the collection is "successful", 0 news items. Valid XML is not necessarily RSS: `ET.fromstring` parses an HTML page without an error, and `root.iter("item")` just finds nothing. Neither the specification nor the review asked about this case.

1. **Test first.** HTML → `ValueError`; `<rss><channel></channel></rss>` → `[]` (an empty feed is a legal state):

    ```python title="tests/unit/test_pravda_not_rss.py"
    import pytest

    from news_hub.rss import parse_pravda_rss


    def test_html_page_instead_of_rss_raises() -> None:
        with pytest.raises(ValueError, match="очікуємо RSS"):
            parse_pravda_rss("<html><body><h1>403 Forbidden</h1></body></html>")


    def test_empty_channel_is_empty_list() -> None:
        assert parse_pravda_rss("<rss><channel></channel></rss>") == []
    ```

    On the step code the test fails, as it should:

    ```text
    E       Failed: DID NOT RAISE ValueError
    FAILED tests/unit/test_pravda_not_rss.py::test_html_page_instead_of_rss_raises
    1 failed, 1 passed in 0.11s
    ```

2. **Code.** After `ET.fromstring`, check the root:

    ```python title="news_hub/rss.py (розв'язок)"
        if root.tag != "rss" or root.find("channel") is None:
            raise ValueError(f"очікуємо RSS (<rss><channel>), а отримали <{root.tag}>")
    ```

    ```text
    $ pytest -q -p no:cacheprovider
    115 passed in 4.34s
    $ mypy --strict news_hub
    Success: no issues found in 13 source files
    ```

    Now an HTML page gives a clear reason (the message means "we expect RSS (`<rss><channel>`) but got…"):

    ```text
    ValueError: очікуємо RSS (<rss><channel>), а отримали <html>
    ```

3. **Check that the test catches the bug:** remove the check, and the test must fail again with `DID NOT RAISE`.

`ValueError` is the same exception as for broken XML: whoever calls the parser handles both cases the same way and sees the reason.

### Change the Example { #modify }

1. Feed it an Atom feed `<feed xmlns="http://www.w3.org/2005/Atom">…</feed>`. Its root for `ElementTree` is `{http://www.w3.org/2005/Atom}feed`, so the new check rejects it. Is that right for "Українська правда"? Write your decision as a test. For comparison: the step code **without** the root check silently returns `[]` on an Atom feed with one `<entry>`.
2. Add to `CLAUDE.md` the rule "the feed parser checks the root format; wrong format → `ValueError`, not `[]`", so that the agent writes the next source with this check from the start. Add a matching point to step 3 of the `/add-news-source` skill too.

### Try It Yourself: a Third Source through the Skill { #third-source }

Add a third RSS source (for example, "Суспільне", Suspilne) with the `/add-news-source` skill, with Claude Code or without it, by hand following the same points:

- save a feed sample in `tests/fixtures/` (if the feed is unavailable, a learning snapshot with a comment that says so, like `pravda_rss.xml`);
- specification tests first: order, duplicates, time, pipeline, boundary domains (`fake<domain>`, `<domain>.evil.com`); make sure they fail;
- the domain goes into `ALLOWED_DOMAINS`, not into `is_rbc_host`;
- if an agent writes the code, keep its report "decisions I made myself" and check each one.

**Success criteria:** `pytest` and `mypy --strict news_hub` are clean; no existing test is changed; `POST /api/scrape` is still for rbc.ua only (`test_scrape_request_still_accepts_only_rbc_pages` is green); there is a separate reviewer's test for a case that is not in the specification.

### Find the Bug: a Test That Locks In a Bug { #find-bug }

Code and a test from run A: the agent wrote them together, the test is green:

```python title="запуск A: parser.py і tests/unit/test_parser.py (фрагменти)"
def parse_pravda_rss(xml: str) -> list[RawNews]:
    """The Ukrainska Pravda RSS feed (`/rss/view_news/`) → a list of raw news in the RawNews format."""
    try:
        root = ET.fromstring(xml)
    except ET.ParseError:
        return []
    ...


def test_pravda_rss_broken_xml_is_empty_list() -> None:
    assert parse_pravda_rss("не xml") == []
```

The test passes and covers the `except` branch: 100% coverage. What is wrong with both the code and the test?

??? question "Hint: who decided that the right answer for broken XML is `[]`?"
    The same agent that wrote the code. Think where the expected value in `assert` came from: from the requirements or from the implementation.

??? success "Answer"

    The code swallows the error: a broken feed, a cut-off response, HTML instead of XML all become an "empty feed". When RSS is connected to collection, such a collection will look successful: 0 news items, no error. There will never be a signal that the source broke. It is "Errors should never pass silently" from the Zen of Python turned upside down, and a violation of the `CLAUDE.md` rule "what is rejected does not disappear silently".

    The test **locks this in**: the agent wrote it with the same assumption as the code, so the test checks the implementation, not the requirement. The expected value must come from the requirements, not from the code. The specification of run B required `ValueError` (`test_broken_xml_raises_value_error`), and agent B did exactly that. A high coverage number means nothing here: the line was executed, but correctness was not checked.

### Find the Bug: "Simplified" Permissions { #find-bug-permissions }

To make the agent ask less, the permissions in `.claude/settings.json` were replaced with these:

```json
{
  "permissions": {
    "allow": ["Bash(git *)", "Bash(pip *)", "Edit"],
    "deny": ["Bash(rm -rf *)"]
  }
}
```

What can the agent now do without a single question? Find three problems.

??? question "Hint: run the actions through the permission model"
    Take the simplified model from [section 1](ai_ready_project.md#plain-python) (`examples/ai_dev_tools/rules_plain.py`), put these rules into it (write `Edit` without brackets in the model as `Edit(*)`, meaning any edit) and pass through `decide` the actions `Bash(git push origin main)`, `Bash(pip install feedparser)`, `Edit(./tests/test_api.py)`, `Read(./.env)`. Which of them reaches the human?

??? success "Answer"

    1. **`Bash(git *)` allows `git push`**, and `git reset --hard` and `git push --force` too. In the step, `git push` is in `deny`, and `deny` is stronger than `allow`. Here there is no `deny` for it.
    2. **`Bash(pip *)` allows `pip install` of anything**, including an invented package with a similar name. In the step there is `deny: Bash(pip install *)`: a new dependency only through a human.
    3. **`Edit` without limits, and without `ask: Edit(./tests/**)`.** The agent will change the tests to make them pass, and nobody will notice until the review. Also `deny: Read(./.env)` and `WebFetch` disappeared: secrets get into the context, and other people's pages are a source of prompt injections.

    The permission model of section 1 on these rules:

    ```text
    Bash(git push origin main)       → allow
    Bash(pip install feedparser)     → allow
    Edit(./tests/test_api.py)        → allow
    Read(./.env)                     → allow (читання за замовчуванням)
    ```

    None of the four actions reaches the human.

    A bonus: `deny: Bash(rm -rf *)` is a "blacklist" that is bypassed with `/bin/rm -rf …` or `python -c "…"`. It is safer to allow specific things (`pytest`, `mypy`, `git diff`) than to forbid dangerous ones by a pattern.

## Summary { #summary }

| Concept | What to remember |
|---|---|
| AI agent | edits and runs commands itself in an "action → check" loop; quality depends on what it can check itself with |
| `CLAUDE.md` | check commands and rules that cannot be seen from the code; context, not a guarantee; a stale one does harm |
| permissions | `deny` > `ask` > `allow`; `allow` from a repository only after the folder is trusted |
| hook | a check the agent cannot "forget"; code 2 means the agent must fix it; not a security boundary |
| skill | a repeated order of work as a `/…` command; `$ARGUMENTS`, `` !`command` `` |
| specification | a fixture + tests before the code that fail; "do not change the tests"; "list the decisions you made yourself" |
| review | the diff of the tests, the agent's data, "what happens if…", minimum versions and other OSes; every finding is a test that fails on the agent's code |
| risk of AI code | not a crash but a plausible untruth: green tests, a nice chart, wrong data |

## Self-Check { #self-check }

1. How does `CLAUDE.md` differ from `permissions.deny`? Give a rule that must be in `deny` and not only in `CLAUDE.md`.
2. Why did `allow` from `.claude/settings.json` not work in the first run, while the hook did?
3. What does a hook get on stdin, and what does its exit code `2` mean?
4. Run A had 101 green tests. Why does that not prove the code is correct?
5. What did the specification give run B, and what did it not give?
6. Why did the `pubDate` in GMT turn into `17:05` instead of `20:05`, and why does a fixture with only `+0300` not show it?
7. Why have a reviewer's test for `tzdata` if Linux has a system zone database?
8. Why did `jsonify` spoil the "top features" without any error? What do almost all flaws of that project have in common?

??? success "Answers"

    1. `CLAUDE.md` is context: the agent usually follows it, but may not. `deny` is a boundary: the action will not be executed, whatever the agent decides. `Read(./.env)`, `Bash(git push *)` and `Bash(pip install *)` belong in `deny`.
    2. The `allow` rules from a repository file take effect only after a human has trusted the folder; `claude -p` skips the trust dialog. `deny`, `ask` and hooks work without this step.
    3. The event JSON: `tool_name` and `tool_input.file_path`. Code `2` after `PostToolUse` means the edit is already made, but stderr (the tail of the `pytest` output) goes to the agent as an error to fix.
    4. The same agent wrote the tests on data it invented: they check its assumptions (only `+0300`, `[]` on broken data), not the requirements.
    5. It gave a checkable definition of done, 2 files instead of 10, unchanged tests, named decisions, half the time and money. It did not give the cases it was silent about (no `<category>`, a broken `<pubDate>`, Windows without `tzdata`): the review found them.
    6. The zone was dropped (`replace(tzinfo=None)`) without converting the time to Kyiv time (`astimezone`). For `+0300` the digits in the string are already Kyiv time, so the bug does not show; it shows only on a date with another zone.
    7. So that `requirements.txt` tells the truth: on Windows without `tzdata`, `news_hub.rss` does not import at all. The test imitates Windows with `PYTHONTZPATH` and fails in any environment without `tzdata`, even on Linux.
    8. Flask sorts JSON keys alphabetically by default; a dictionary sorted by importance arrived at the client in alphabetical order, and the UI took the first 12. Almost none of the flaws fails with an error: the application works and shows a plausible but wrong result.

## What Next { #next }

**Growth point.** There are two sources now, but Dmytro still has to read everything: 168 news items, and every one is in the category `Новини` ("News"). A rule based on the page address does not help, because the topic is written only in the text of the headline. Who will read it?

[Step 7. Analyzing News through an LLM API](../07_llm_api/index.md): an LLM inside the aggregator: every news item gets a summary, a topic and a sentiment through a common `LLMClient` interface. The model's answer is also "data from AI": Pydantic checks it, and in tests the provider call is replaced so that tests do not go to the network.

**Official documentation:** [Claude Code: Best practices](https://code.claude.com/docs/en/best-practices): how to set a task.
