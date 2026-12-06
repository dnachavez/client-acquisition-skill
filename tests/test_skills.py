import re
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SKILLS = ROOT / "skills"
ALLOWED_KEYS = {"name", "description", "license", "compatibility", "metadata"}


def frontmatter(path):
    text = path.read_text(encoding="utf-8")
    if not text.startswith("---\n"):
        return {}, text
    _, rest = text.split("---\n", 1)
    block, body = rest.split("\n---\n", 1)
    keys = {}
    for line in block.splitlines():
        match = re.match(r"^([a-z_-]+):(.*)$", line)
        if match:
            keys[match.group(1)] = match.group(2).strip()
    return keys, body


class SkillTests(unittest.TestCase):
    def setUp(self):
        self.skills = sorted(path for path in SKILLS.iterdir() if (path / "SKILL.md").is_file())

    def test_the_skill_set_is_present(self):
        self.assertEqual(
            [path.name for path in self.skills],
            [
                "client-acquisition",
                "inbox-followup",
                "lead-discovery",
                "lead-enrichment",
                "outreach",
                "proposal-close",
                "sales-qualification",
            ],
        )

    def test_frontmatter_uses_only_canonical_fields(self):
        for skill in self.skills:
            keys, _ = frontmatter(skill / "SKILL.md")
            self.assertTrue(keys, f"{skill.name} has no frontmatter")
            self.assertLessEqual(
                set(keys), ALLOWED_KEYS, f"{skill.name} has non-standard keys: {set(keys) - ALLOWED_KEYS}"
            )

    def test_name_matches_directory(self):
        for skill in self.skills:
            keys, _ = frontmatter(skill / "SKILL.md")
            self.assertEqual(keys["name"], skill.name)

    def test_description_has_a_use_when_clause(self):
        for skill in self.skills:
            text = (skill / "SKILL.md").read_text(encoding="utf-8").split("\n---\n", 1)[0]
            self.assertIn("Use when", text, f"{skill.name} description has no trigger clause")

    def test_descriptions_do_not_nest(self):
        descriptions = []
        for skill in self.skills:
            text = (skill / "SKILL.md").read_text(encoding="utf-8").split("\n---\n", 1)[0]
            flat = " ".join(text.split())
            descriptions.append((skill.name, flat))
        for name, text in descriptions:
            for other_name, other in descriptions:
                if name == other_name:
                    continue
                self.assertNotIn(text, other, f"{name} description is contained in {other_name}")

    def test_bare_host_fields_are_absent(self):
        forbidden = ("context: fork", "allowed-tools:", "disable-model-invocation", "when_to_use")
        for skill in self.skills:
            text = (skill / "SKILL.md").read_text(encoding="utf-8")
            head = text.split("\n---\n", 1)[0]
            for field in forbidden:
                self.assertNotIn(field, head, f"{skill.name} carries a host-specific field")

    def test_every_reference_named_in_a_skill_exists_under_that_skill(self):
        for skill in self.skills:
            text = (skill / "SKILL.md").read_text(encoding="utf-8")
            for reference in re.findall(r"`(references/[A-Z_]+\.md|assets/[a-z-]+\.txt)`", text):
                target = skill / reference
                self.assertTrue(target.exists(), f"{skill.name} references missing {reference}")

    def test_every_reference_and_asset_is_named_by_its_own_skill(self):
        for skill in self.skills:
            if not skill.is_dir():
                continue
            text = (skill / "SKILL.md").read_text(encoding="utf-8")
            for folder in ("references", "assets"):
                directory = skill / folder
                if not directory.is_dir():
                    continue
                for item in directory.iterdir():
                    self.assertIn(
                        f"{folder}/{item.name}", text, f"{skill.name} does not load {item.name}"
                    )

    def test_skill_bodies_stay_short(self):
        for skill in self.skills:
            _, body = frontmatter(skill / "SKILL.md")
            self.assertLess(len(body.splitlines()), 110, f"{skill.name} body is too long")
