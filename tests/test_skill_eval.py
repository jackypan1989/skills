import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

SCRIPT = Path(__file__).resolve().parents[1] / "skills/skill-eval/scripts/skill_eval.py"


class GradeCheckNamesTests(unittest.TestCase):
    def grade(self, *lines):
        """Grade one run whose check script prints these lines; return the result and run folder."""
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        base = Path(temp.name)
        (base / "fixture").mkdir()
        check = base / "check.sh"
        check.write_text("#!/bin/sh\ncat <<'END'\n" + "\n".join(lines) + "\nEND\n")
        check.chmod(0o755)
        (base / "config.json").write_text(json.dumps({
            "skill": "demo", "arms": {"none": None}, "runs": 1,
            "tasks": [{"id": "t", "prompt": "Build", "fixture": "fixture", "check": "check.sh"}],
        }))
        # TMPDIR keeps the workspaces that prep creates inside the directory cleaned up above.
        subprocess.run([sys.executable, SCRIPT, "prep", "config.json", "out"], cwd=base,
                       env={**os.environ, "TMPDIR": str(base)}, check=True, capture_output=True)
        result = subprocess.run([sys.executable, SCRIPT, "grade", "out", "--no-transcripts"],
                                cwd=base, capture_output=True, text=True, timeout=30)
        return result, next((base / "out/runs").iterdir())

    def assert_rejected(self, *lines):
        result, folder = self.grade(*lines)
        self.assertEqual(result.returncode, 1, result.stderr)
        for text in (folder.name, "'build'", str(folder.resolve() / "check.log")):
            self.assertIn(text, result.stderr)
        self.assertFalse((folder / "graded.json").exists())

    def test_rejects_fail_then_pass(self):
        self.assert_rejected("FAIL build", "PASS build")

    def test_rejects_pass_then_fail(self):
        self.assert_rejected("PASS build", "FAIL build")

    def test_rejects_same_result_twice(self):
        self.assert_rejected("PASS build", "PASS lint", "PASS build")

    def test_accepts_unique_names(self):
        result, folder = self.grade("PASS build", "FAIL build docs")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(json.loads((folder / "graded.json").read_text())["checks"],
                         {"build": True, "build docs": False})


if __name__ == "__main__":
    unittest.main()
