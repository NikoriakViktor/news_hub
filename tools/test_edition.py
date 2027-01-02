import json
import tempfile
import unittest
from pathlib import Path

import yaml

import devbooks_edition as edition


class EditionTest(unittest.TestCase):
    def test_invalid_identifiers(self):
        for key, bad in [("isbn", "9780306406158"), ("orcid", "0009-0007-9934-4152"),
                         ("doi", "https://doi.org/10.1234/example")]:
            with self.subTest(key=key), self.assertRaises(ValueError):
                edition.validate(dict(edition.read(), **{key: bad}))

    def test_optional_fields(self):
        for full in [False, True]:
            e = dict(edition.read(), doi="10.1234/example" if full else None,
                     isbn="978-0-306-40615-7" if full else None,
                     publication_date="2027-01-02" if full else None)
            with tempfile.TemporaryDirectory() as tmp:
                path = Path(tmp)
                edition.export(e, path)
                z = json.loads((path / "zenodo-draft.json").read_text())["metadata"]
                c = yaml.safe_load((path / "CITATION.cff").read_text())["preferred-citation"]
                self.assertEqual(z.get("imprint_isbn"), e["isbn"])
                self.assertEqual(z.get("publication_date"), e["publication_date"])
                self.assertNotIn("doi", z)
                self.assertEqual(c.get("doi"), e["doi"])
                self.assertEqual(c.get("isbn"), e["isbn"])
                html = "".join(body for _, body in edition.front(e, "a"*40))
                self.assertEqual("DOI ·" in html, full)
                self.assertEqual("ISBN ·" in html, full)

    def test_committed_files(self):
        with tempfile.TemporaryDirectory() as tmp:
            edition.export(edition.read(), Path(tmp))
            for name in ("CITATION.cff", "zenodo-draft.json", "citation.txt"):
                src = Path(name) if name.endswith(".cff") else Path("publishing", name)
                self.assertEqual(src.read_text(), Path(tmp, name).read_text())


if __name__ == "__main__":
    unittest.main()
