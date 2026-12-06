import io
import json
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path

import install as installer
import uninstall as uninstaller


def quiet(function, *args):
    with redirect_stdout(io.StringIO()):
        return function(*args)


SKILL_COUNT = len(
    [path for path in installer.SKILLS.iterdir() if (path / "SKILL.md").is_file()]
)


class InstallerTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        self.dest = self.root / "skills"

    def tearDown(self):
        self.tmp.cleanup()

    def resolve(self, host, scope):
        return installer.resolved_destination(host, scope, self.root)

    def test_every_host_and_scope_has_a_documented_destination(self):
        expected = {
            ("claude-code", "user"): Path.home() / ".claude" / "skills",
            ("claude-code", "project"): self.root / ".claude" / "skills",
            ("codex", "user"): Path.home() / ".agents" / "skills",
            ("codex", "project"): self.root / ".agents" / "skills",
            ("gemini", "user"): Path.home() / ".gemini" / "skills",
            ("gemini", "project"): self.root / ".gemini" / "skills",
            ("copilot", "user"): Path.home() / ".copilot" / "skills",
            ("copilot", "project"): self.root / ".github" / "skills",
            ("cursor", "user"): Path.home() / ".cursor" / "skills",
            ("cursor", "project"): self.root / ".cursor" / "skills",
        }
        for (host, scope), path in expected.items():
            self.assertEqual(self.resolve(host, scope), path, f"{host}/{scope}")

    def test_copilot_project_path_is_not_the_user_path(self):
        self.assertNotEqual(
            self.resolve("copilot", "project"), Path.home() / ".copilot" / "skills"
        )

    def test_dry_run_writes_nothing(self):
        code = quiet(
            installer.install,
            "codex", "project", self.root, str(self.dest), "symlink", True, True,
        )
        self.assertEqual(code, 0)
        self.assertFalse(self.dest.exists())

    def test_dry_run_names_the_resolved_path_and_skills(self):
        import io
        from contextlib import redirect_stdout

        buffer = io.StringIO()
        with redirect_stdout(buffer):
            installer.install(
                "claude-code", "project", self.root, str(self.dest), "symlink", True, True
            )
        report = json.loads(buffer.getvalue())
        self.assertEqual(report["destination"], str(self.dest))
        self.assertIn("client-acquisition", report["skills"])
        self.assertEqual(len(report["skills"]), SKILL_COUNT)

    def test_symlink_install_then_uninstall_removes_only_manifest_entries(self):
        code = quiet(
            installer.install,
            "codex", "project", self.root, str(self.dest), "symlink", False, True,
        )
        self.assertEqual(code, 0)
        self.assertTrue((self.dest / "client-acquisition" / "SKILL.md").exists())
        manifest = json.loads((self.dest / installer.MANIFEST_NAME).read_text())
        self.assertEqual(len(manifest["entries"]), SKILL_COUNT)

        bystander = self.dest / "user-skill"
        bystander.mkdir()
        (bystander / "SKILL.md").write_text("---\nname: user-skill\n---\n")

        quiet(
            uninstaller.main,
            [
                "--host", "codex", "--scope", "project",
                "--project-root", str(self.root), "--dest", str(self.dest), "--json",
            ],
        )
        self.assertFalse((self.dest / "client-acquisition").exists())
        self.assertTrue(bystander.exists())

    def test_copy_install_produces_independent_directories(self):
        code = quiet(
            installer.install,
            "cursor", "project", self.root, str(self.dest), "copy", False, True,
        )
        self.assertEqual(code, 0)
        target = self.dest / "outreach" / "SKILL.md"
        self.assertTrue(target.exists())
        self.assertFalse((self.dest / "outreach").is_symlink())

    def test_auto_without_a_host_reports_manual_paths(self):
        import io
        from contextlib import redirect_stdout
        from unittest import mock

        buffer = io.StringIO()
        with mock.patch.object(installer, "detect_hosts", return_value=[]), redirect_stdout(buffer):
            code = installer.install("auto", "user", self.root, None, "symlink", True, True)
        self.assertEqual(code, 1)
        self.assertIn("error", json.loads(buffer.getvalue()))


if __name__ == "__main__":
    unittest.main()
