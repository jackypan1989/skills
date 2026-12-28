import json
import subprocess
import sys
import unittest
from pathlib import Path

PROBE = Path(__file__).resolve().parents[1] / "skills/agent-cli/scripts/probe-cli.py"


class ProbeJsonTests(unittest.TestCase):
    def assert_probe(self, output, status, fmt, rules):
        result = subprocess.run(
            [sys.executable, PROBE, "--json", "--", "printf", "%s", output],
            capture_output=True, text=True, timeout=10,
        )
        self.assertEqual(result.returncode, status, result.stderr or result.stdout)
        report = json.loads(result.stdout)
        self.assertEqual(report["stdout"]["format"], fmt)
        self.assertEqual([f["rule"] for f in report["findings"]], rules)

    def test_json_rejects_nan(self):
        self.assert_probe('{"x":NaN}', 1, "text", ["json"])

    def test_json_rejects_infinity(self):
        self.assert_probe('{"x":Infinity}', 1, "text", ["json"])

    def test_json_rejects_negative_infinity(self):
        self.assert_probe('{"x":-Infinity}', 1, "text", ["json"])

    def test_ndjson_rejects_nan(self):
        self.assert_probe('{"x":1}\n{"x":NaN}\n', 1, "text", ["json"])

    def test_ndjson_rejects_infinity(self):
        self.assert_probe('{"x":1}\n{"x":Infinity}\n', 1, "text", ["json"])

    def test_ndjson_rejects_negative_infinity(self):
        self.assert_probe('{"x":1}\n{"x":-Infinity}\n', 1, "text", ["json"])

    def test_json_accepts_quoted_nan_and_numbers(self):
        self.assert_probe('{"label":"NaN","x":42,"large":1e400}', 0, "json", [])

    def test_valid_ndjson(self):
        self.assert_probe('{"x":1}\n{"x":2}\n', 0, "ndjson", [])
