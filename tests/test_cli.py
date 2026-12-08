import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace

from h2cw.cli import apply_plan


class FakeClient:
    def __init__(self, current):
        self.current = current
        self.patches = []

    def company(self, target_id):
        return self.current[target_id]

    def patch(self, target_id, changes):
        self.patches.append((target_id, changes))


class FailingClient(FakeClient):
    def patch(self, target_id, changes):
        raise RuntimeError("injected write failure")


class CliTests(unittest.TestCase):
    def fixture(self, root, before="Old"):
        doc = {"schema": 1, "mode": "live", "decisions": [
            {"status": "update", "source_id": "1", "target_id": 9,
             "changes": [{"field": "name", "before": before, "after": "New"}]}
        ]}
        path = root / "plan.json"
        path.write_text(json.dumps(doc))
        return path

    def test_apply_requires_explicit_commit(self):
        with tempfile.TemporaryDirectory() as temp:
            path = self.fixture(Path(temp))
            args = SimpleNamespace(plan=str(path), commit=False, audit=str(Path(temp) / "audit.jsonl"))
            with self.assertRaises(ValueError):
                apply_plan(args, FakeClient({9: {"id": 9, "name": "Old"}}))

    def test_apply_checks_stale_target_before_write(self):
        with tempfile.TemporaryDirectory() as temp:
            path = self.fixture(Path(temp))
            args = SimpleNamespace(plan=str(path), commit=True, audit=str(Path(temp) / "audit.jsonl"))
            client = FakeClient({9: {"id": 9, "name": "Changed"}})
            with self.assertRaisesRegex(ValueError, "changed since planning"):
                apply_plan(args, client)
            self.assertEqual(client.patches, [])

    def test_apply_records_success(self):
        with tempfile.TemporaryDirectory() as temp:
            path = self.fixture(Path(temp))
            audit = Path(temp) / "audit.jsonl"
            args = SimpleNamespace(plan=str(path), commit=True, audit=str(audit))
            client = FakeClient({9: {"id": 9, "name": "Old"}})
            self.assertEqual(apply_plan(args, client), 0)
            self.assertEqual(len(client.patches), 1)
            self.assertEqual(json.loads(audit.read_text())["result"], "applied")

    def test_fixture_plan_cannot_be_applied(self):
        with tempfile.TemporaryDirectory() as temp:
            path = self.fixture(Path(temp))
            report = json.loads(path.read_text())
            report["mode"] = "fixture"
            path.write_text(json.dumps(report))
            args = SimpleNamespace(plan=str(path), commit=True, audit=str(Path(temp) / "audit.jsonl"))
            with self.assertRaisesRegex(ValueError, "only a live plan"):
                apply_plan(args, FakeClient({9: {"id": 9, "name": "Old"}}))

    def test_preflight_all_targets_before_any_write(self):
        with tempfile.TemporaryDirectory() as temp:
            path = self.fixture(Path(temp))
            report = json.loads(path.read_text())
            report["decisions"].append({"status": "update", "source_id": "2", "target_id": 10,
                                        "changes": [{"field": "name", "before": "Old", "after": "New"}]})
            path.write_text(json.dumps(report))
            args = SimpleNamespace(plan=str(path), commit=True, audit=str(Path(temp) / "audit.jsonl"))
            client = FakeClient({9: {"id": 9, "name": "Old"}, 10: {"id": 10, "name": "Changed"}})
            with self.assertRaises(ValueError):
                apply_plan(args, client)
            self.assertEqual(client.patches, [])

    def test_failed_write_is_recorded(self):
        with tempfile.TemporaryDirectory() as temp:
            path = self.fixture(Path(temp))
            audit = Path(temp) / "audit.jsonl"
            args = SimpleNamespace(plan=str(path), commit=True, audit=str(audit))
            with self.assertRaises(RuntimeError):
                apply_plan(args, FailingClient({9: {"id": 9, "name": "Old"}}))
            self.assertEqual(json.loads(audit.read_text())["result"], "failed")

    def test_example_cli_runs_without_credentials(self):
        with tempfile.TemporaryDirectory() as temp:
            repo = Path(__file__).resolve().parents[1]
            output = Path(temp) / "plan.json"
            command = [sys.executable, "-m", "h2cw", "plan", "--hubspot-json",
                       str(repo / "examples/hubspot.json"), "--connectwise-json",
                       str(repo / "examples/connectwise.json"), "--output", str(output)]
            process = subprocess.run(command, cwd=repo, capture_output=True, text=True)
            self.assertEqual(process.returncode, 0, process.stderr)
            report = json.loads(output.read_text())
            self.assertEqual(report["summary"], {"review": 2, "unchanged": 1, "update": 1})


if __name__ == "__main__":
    unittest.main()
