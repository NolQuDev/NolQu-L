"""Public source selection must exclude private development material."""
import importlib.util
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[2]
SCRIPT = ROOT / "tools/check_publication.py"


class PublicationTests(unittest.TestCase):
    def policy(self):
        spec = importlib.util.spec_from_file_location("publication_policy", SCRIPT)
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        return module

    def test_private_material_is_rejected(self):
        policy = self.policy()
        for path in (
            "NOLQU_MAJOR_DEVELOPMENT_ASSEMBLY_LEVEL.md",
            "NOLQU_MAJOR_DEVELOPMENT_UPD_REVISED.md", "NolQu-LConcept.docx",
            "NolQu-L%20Concept%20-%20Refined%20v10%20Assembly-Level(1).docx",
            "docs/superpowers/plans/work.md", "docs/superpowers/specs/design.md",
            "NOLQU_MAJOR_PRIVATE.md", "subproject/.codex/config.toml",
            "subproject/.superpowers/session.json", "nested/.agents/skills/a/SKILL.md",
            "docs/project/C032_SESSION_REPORT.md", "NATIVE_HANDOFF.md",
            "NOLQU-L-LONG-TERM.md", "NOLQU-L-MODUL-EXAMPLE.md",
            "drafts/NolQu-L-Long-Term.MD", "notes/nolqu-l-modul-example.md",
            "docs/project/DEVELOPMENT_CHECKPOINT.md",
            r"docs\project\DEVELOPMENT_CHECKPOINT.md", r"notes\NOLQU-L-LONG-TERM.md",
            r"legacy\NOLQU-L-MODUL-EXAMPLE.md", r"docs\README.md",
            "C:/docs/README.md", "docs/README.md:stream",
            "notes/DEVELOPMENT_CHECKPOINT.md.", "NOLQU-L-LONG-TERM.md ",
            "docs./README.md", "docs /README.md", "notes/\0.md", "a/\x1f/b",
            "aux/note", "docs/NuL.tar.gz", "lpt2", "prn.txt", "COM¹.log",
            "LPT³/note", "docs/CoN .md", "docs/a?b.md", "a|b", 'a"b',
            "docs/bad\ud800", "docs/conin$.txt", "conout$/note",
            "docs/a\x7fb.md", "dir\x7f/note",
            "a<b", "a>b", "a*b",
            "Guildline/GUILDLINEFORNOLQU.md", ".agents/skills/helper/SKILL.md",
            ".codex/config.toml", ".claude/settings.json", ".cursor/rules.md",
            ".superpowers/sdd/report.json", ".venv-native/bin/python",
            ".migration-archives/state.tar.gz", ".nolqu-mcp/audit.jsonl",
            ".nql/cache.json", "tests/__pycache__/test.pyc", "../private.md",
            "/private.md", "docs/../NolQu-LConcept.docx", ".", "", "./README.md",
        ):
            with self.subTest(path=path):
                self.assertIsNotNone(policy.blocked_reason(path))

    def test_public_contracts_and_bootstrap_evidence_are_kept(self):
        policy = self.policy()
        for path in ("VERSION", "README.md", "docs/project/CHANGELOG.md",
                     "docs/auxiliary.md", "docs/com10.notes", "docs/.hidden",
                     "docs/CONTEXT.md", "docs/two words.md", "docs/日本語.md",
                     "docs/project/PUBLICATION.md", "docs/compiler/LINUX_CI.md",
                     "docs/compiler/NATIVE_TEST_EVIDENCE.md", "bootstrap/manifest.tsv",
                     "bootstrap/compiler/c0/CAPACITY.md", "bootstrap/compiler/c0/NATIVE_OS.md",
                     "bootstrap/compiler/c0/x86_64-linux/c0-backend.seed",
                     "bootstrap/compiler/c0/x86_64-linux/c0-backend.sha256",
                     "tests/meta/test_publication.py", ".github/workflows/linux-qualification.yml"):
            with self.subTest(path=path):
                self.assertIsNone(policy.blocked_reason(path))

    def test_private_work_records_are_ignored_and_rejected_when_selected(self):
        private = ["NOLQU-L-LONG-TERM.md", "NOLQU-L-MODUL-EXAMPLE.md",
                   "nested/NOLQU-L-LONG-TERM.md", "nested/NOLQU-L-MODUL-EXAMPLE.md",
                   "docs/project/DEVELOPMENT_CHECKPOINT.md"]
        public = ["docs/project/STATE_OF_PROJECT.md", "docs/project/ROADMAP.md",
                  "docs/project/VALIDATION.md", "bootstrap/compiler/c0/NEVER.md"]
        with tempfile.TemporaryDirectory(prefix="publication-work-") as directory:
            root = Path(directory)
            subprocess.run(["git", "init", "-q", directory], check=True)
            (root / ".gitignore").write_bytes((ROOT / ".gitignore").read_bytes())
            selected = public + private
            for name in selected:
                (root / name).parent.mkdir(parents=True, exist_ok=True)
                (root / name).write_text("fixture\n")
            ignored = subprocess.run(["git", "check-ignore", "--no-index", "--", *selected],
                                     cwd=root, capture_output=True, text=True, timeout=10)
            with self.subTest(source="ignore"):
                self.assertEqual(ignored.stdout.splitlines(), private, ignored.stderr)
            subprocess.run(["git", "add", "-f", "--", *selected], cwd=root, check=True)
            manifest = root / "selection.json"
            manifest.write_text(json.dumps({"files": [{"path": name} for name in selected]}))
            for source, target in (("--root", root), ("--manifest", manifest)):
                result = subprocess.run([sys.executable, str(SCRIPT), source, str(target)],
                                        capture_output=True, timeout=10)
                with self.subTest(source=source):
                    self.assertEqual(result.returncode, 1, result.stderr)
                    report = json.loads(result.stdout)
                    self.assertFalse(report["passed"])
                    self.assertEqual(report["files_checked"], len(selected))
                    self.assertCountEqual([item["path"] for item in report["blocked"]], private)

    def test_tracked_private_file_fails_even_when_gitignored(self):
        with tempfile.TemporaryDirectory(prefix="publication-control-") as directory:
            work = Path(directory)
            subprocess.run(["git", "init", "-q", str(work)], check=True)
            (work / ".gitignore").write_text("NOLQU_MAJOR_DEVELOPMENT*.md\n")
            private = "NOLQU_MAJOR_DEVELOPMENT_UPD_REVISED.md"
            (work / private).write_text("private notes\n")
            subprocess.run(["git", "-C", str(work), "add", "-f", private, ".gitignore"], check=True)
            result = subprocess.run([sys.executable, str(SCRIPT), "--root", str(work)],
                                    capture_output=True, check=False, timeout=10)
            self.assertEqual(result.returncode, 1, result.stderr)
            report = json.loads(result.stdout)
            self.assertFalse(report["passed"])
            self.assertEqual([item["path"] for item in report["blocked"]], [private])

    def test_selected_manifest_checks_every_entry(self):
        with tempfile.TemporaryDirectory(prefix="publication-manifest-") as directory:
            path = Path(directory) / "manifest.json"
            invalid = ["docs/superpowers/plans/task.md", "notes/a\0.md", "docs/a\x7fb.md",
                       "docs/DEVELOPMENT_CHECKPOINT.md.", "drafts/NOLQU-L-LONG-TERM.md "]
            path.write_text(json.dumps({"files": [{"path": name}
                                                 for name in ["README.md", *invalid]]}))
            result = subprocess.run([sys.executable, str(SCRIPT), "--manifest", str(path)],
                                    capture_output=True, check=False, timeout=10)
            self.assertEqual(result.returncode, 1, result.stderr)
            self.assertCountEqual([row["path"] for row in json.loads(result.stdout)["blocked"]],
                                  invalid)


if __name__ == "__main__":
    unittest.main()
