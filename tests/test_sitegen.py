import sys
import tempfile
import unittest
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from sitegen import (  # noqa: E402
    BEGIN_MARKER,
    END_MARKER,
    render_project,
    render_projects,
    replace_generated_region,
    rank_repos,
    update_index,
)


class SitegenTests(unittest.TestCase):
    def test_ranking_preserves_tiers_and_skips_repositories(self):
        repos = [
            {
                "name": "zeta",
                "description": "zeta",
                "isPrivate": False,
                "defaultBranchRef": {"target": {"history": {"totalCount": 30}}},
            },
            {
                "name": "alpha",
                "description": "alpha",
                "isPrivate": False,
                "defaultBranchRef": {"target": {"history": {"totalCount": 30}}},
            },
            {
                "name": "personal",
                "description": "skip",
                "isPrivate": False,
                "defaultBranchRef": {"target": {"history": {"totalCount": 999}}},
            },
            {
                "name": "faber-trials",
                "description": "dead public repo; do not list",
                "isPrivate": False,
                "defaultBranchRef": {"target": {"history": {"totalCount": 7}}},
            },
            {
                "name": "drydock",
                "description": "do not list on the public site",
                "isPrivate": False,
                "defaultBranchRef": {"target": {"history": {"totalCount": 34}}},
            },
            {
                "name": "robonego",
                "description": "404 for visitors; do not list",
                "isPrivate": False,
                "defaultBranchRef": {"target": {"history": {"totalCount": 6}}},
            },
        ]

        rows, sections = rank_repos(repos)

        self.assertEqual([row["name"] for row in rows], ["alpha", "zeta"])
        self.assertEqual([row["name"] for row in sections["Featured Work"]], ["alpha", "zeta"])
        self.assertNotIn("faber-trials", [row["name"] for row in rows])
        self.assertNotIn("drydock", [row["name"] for row in rows])
        self.assertNotIn("robonego", [row["name"] for row in rows])

    def test_rendering_escapes_public_data_and_excludes_private_repos(self):
        rows, sections = rank_repos(
            [
                {
                    "name": "public&name",
                    "description": '<script>alert("x")</script>',
                    "isPrivate": False,
                    "defaultBranchRef": {"target": {"history": {"totalCount": 5}}},
                },
                {
                    "name": "secret",
                    "description": "internal details",
                    "isPrivate": True,
                    "defaultBranchRef": {"target": {"history": {"totalCount": 6}}},
                },
            ]
        )

        rendered = render_projects(sections)

        self.assertEqual([row["name"] for row in rows], ["public&name"])
        self.assertIn('href="https://github.com/ianzepp/public&amp;name"', rendered)
        self.assertIn("&lt;script&gt;alert(&quot;x&quot;)&lt;/script&gt;", rendered)
        self.assertNotIn("secret", rendered)
        self.assertNotIn('class="badge-private"', rendered)
        self.assertNotIn("https://github.com/ianzepp/secret", rendered)

    def test_public_descriptions_drop_latin_and_vivarium_promos(self):
        rows, _ = rank_repos(
            [
                {
                    "name": "tree-sitter-faber",
                    "description": "Tree-sitter grammar for Faber (Latin programming language)",
                    "isPrivate": False,
                    "defaultBranchRef": {"target": {"history": {"totalCount": 9}}},
                },
                {
                    "name": "xpaper",
                    "description": "Morning newspaper PDF from your X feed — agent skill + Python render CLI (Vivarium-style)",
                    "isPrivate": False,
                    "defaultBranchRef": {"target": {"history": {"totalCount": 5}}},
                },
            ]
        )

        by_name = {row["name"]: row["desc"] for row in rows}
        self.assertEqual(by_name["tree-sitter-faber"], "Tree-sitter grammar for Faber")
        self.assertNotIn("Latin", by_name["tree-sitter-faber"])
        self.assertNotIn("Vivarium", by_name["xpaper"])
        self.assertIn("Morning newspaper PDF", by_name["xpaper"])

    def test_vivi_description_uses_dispatch_wording(self):
        rows, _ = rank_repos(
            [
                {
                    "name": "vivi",
                    "description": "Local-first project mailspace for LLM agents",
                    "isPrivate": False,
                    "defaultBranchRef": {"target": {"history": {"totalCount": 20}}},
                }
            ]
        )

        self.assertEqual(
            rows[0]["desc"],
            "Distributed dispatch for agentic engineering jobs across a multi-machine cluster",
        )
        self.assertNotIn("mailspace", rows[0]["desc"])

    def test_missing_privacy_metadata_is_excluded_fail_closed(self):
        rows, _ = rank_repos(
            [
                {
                    "name": "unknown-visibility",
                    "description": "must not publish",
                    "defaultBranchRef": {"target": {"history": {"totalCount": 99}}},
                }
            ]
        )

        self.assertEqual(rows, [])

    def test_renderer_rejects_private_rows_even_if_called_directly(self):
        with self.assertRaisesRegex(ValueError, "private repository metadata"):
            render_project(
                {"name": "secret", "count": 1, "desc": "secret", "private": True},
                compact=False,
            )

    def test_generated_region_is_idempotent_and_rejects_bad_seams(self):
        document = f"<header>stable</header>\n{BEGIN_MARKER}\nold\n{END_MARKER}\n<footer>stable</footer>\n"
        generated = "  <div>generated</div>"

        first = replace_generated_region(document, generated)
        second = replace_generated_region(first, generated)

        self.assertEqual(first, second)
        self.assertEqual(first.splitlines()[0], "<header>stable</header>")
        self.assertEqual(first.splitlines()[-1], "<footer>stable</footer>")
        self.assertIn(f"\n{END_MARKER}\n", first)

        with self.assertRaisesRegex(ValueError, "exactly one"):
            replace_generated_region(document.replace(BEGIN_MARKER, ""), generated)
        with self.assertRaisesRegex(ValueError, "alone"):
            replace_generated_region(document.replace(BEGIN_MARKER, f"<main>{BEGIN_MARKER}"), generated)

    def test_update_index_does_not_touch_sibling_assets(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            index = root / "index.html"
            asset = root / "install.sh"
            index.write_text(f"before\n{BEGIN_MARKER}\nold\n{END_MARKER}\nafter\n", encoding="utf-8")
            asset.write_bytes(b"#!/bin/sh\necho stable\n")
            asset_before = asset.read_bytes()

            self.assertTrue(update_index(index, "new"))
            self.assertFalse(update_index(index, "new"))
            self.assertEqual(asset.read_bytes(), asset_before)

    def test_real_page_preserves_autobiography_around_generated_archive(self):
        document = (ROOT / "index.html").read_text(encoding="utf-8")

        updated = replace_generated_region(document, "  <div>replacement archive</div>")

        self.assertIn("Principal engineer and", updated)
        self.assertIn("The evidence ledger.", updated)
        self.assertIn("Six main lines of work.", updated)
        self.assertIn("Enter a domain, then verify the system.", updated)
        self.assertIn("replacement archive", updated)
        self.assertEqual(updated.count(BEGIN_MARKER), 1)
        self.assertEqual(updated.count(END_MARKER), 1)


if __name__ == "__main__":
    unittest.main()
