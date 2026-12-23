"""Run with: python3 -m unittest discover tests"""
import contextlib
import copy
import io
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
import check_policy as cp  # noqa: E402


def run(*args):
    out, err = io.StringIO(), io.StringIO()
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
        try:
            code = cp.main([str(a) for a in args])
        except SystemExit as e:
            code = e.code
    return code, out.getvalue() + err.getvalue()


def filled_template():
    policy = cp.load(ROOT / "policy.toml")
    policy["approver"] = "Site owner"
    return policy


class Shipped(unittest.TestCase):
    def test_examples_are_complete_and_protect_the_basics(self):
        files = sorted((ROOT / "examples").glob("*.toml"))
        self.assertEqual(len(files), 3)
        for path in files:
            with self.subTest(path.name):
                policy = cp.load(path)
                self.assertEqual(cp.problems_in(policy), [])
                for action in ("change_own_limits", "reveal_credentials"):
                    self.assertEqual(cp.decide(policy, action)[0], "never")

    def test_template_only_needs_an_approver(self):
        self.assertEqual(len(cp.problems_in(cp.load(ROOT / "policy.toml"))), 1)
        self.assertEqual(cp.problems_in(filled_template()), [])

    def test_log_template_can_be_reviewed(self):
        self.assertEqual(cp.review(ROOT / "templates" / "approval-log.csv"), {"publish_one_off_event": [2, 1]})


class Validate(unittest.TestCase):
    def setUp(self):
        self.policy = filled_template()

    def problems(self, change):
        policy = copy.deepcopy(self.policy)
        change(policy)
        return cp.problems_in(policy)

    def test_each_mistake_is_reported(self):
        def action(field, value):
            return lambda p: p["action"][0].__setitem__(field, value)

        cases = {
            "default auto": lambda p: p.update(default="auto"),
            "default missing": lambda p: p.pop("default"),
            "wrong version": lambda p: p.update(version=2),
            "no approver": lambda p: p.update(approver=" "),
            "no approval section": lambda p: p.pop("approval"),
            "approval not exact": lambda p: p["approval"].update(exact_version=False),
            "no expiry": lambda p: p["approval"].pop("expires_after_hours"),
            "expiry is zero": lambda p: p["approval"].update(expires_after_hours=0),
            "expiry is true": lambda p: p["approval"].update(expires_after_hours=True),
            "expiry is infinite": lambda p: p["approval"].update(expires_after_hours=float("inf")),
            "nothing excluded": lambda p: p["approval"].pop("does_not_count"),
            "misspelled table": lambda p: p.update(actions=[]),
            "misspelled approval key": lambda p: p["approval"].update(exact=True),
            "misspelled action key": action("undoo", "x"),
            "misspelled stop key": lambda p: p["stop"][0].update(than="x"),
            "no actions": lambda p: p.pop("action"),
            "action is text": lambda p: p.update(action="send"),
            "no stop rules": lambda p: p.update(stop=[]),
            "stop without then": lambda p: p["stop"][0].pop("then"),
            "unknown decision": action("decision", "maybe"),
            "decision is a list": action("decision", ["auto"]),
            "bad id": action("id", "Edit Draft"),
            "id is a number": action("id", 3),
            "auto without undo": action("undo", ""),
            "check that auto ignores": action("check", "Compare it with the source"),
            "show that auto ignores": action("show", "The full text"),
            "duplicate id": lambda p: p["action"].append(copy.deepcopy(p["action"][0])),
        }
        for name, change in cases.items():
            with self.subTest(name):
                self.assertTrue(self.problems(change))

    def test_every_decision_needs_its_fields(self):
        for i, item in enumerate(self.policy["action"]):
            for field in cp.REQUIRED[item["decision"]]:
                with self.subTest(item["id"], field=field):
                    self.assertTrue(self.problems(lambda p: p["action"][i].pop(field)))


class Decide(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.folder = Path(folder.name)
        text = (ROOT / "policy.toml").read_text(encoding="utf-8").replace(cp.PLACEHOLDER, "Site owner")
        self.policy = self.folder / "policy.toml"
        self.policy.write_text(text, encoding="utf-8-sig")  # some editors add a byte order mark

    def test_exit_codes(self):
        cases = {
            "edit_draft": ("auto", 10),
            "update_known_page": ("auto_after_check", 11),
            "send_message": ("ask", 12),
            "change_own_limits": ("never", 13),
            "something_new": ("ask", 12),
        }
        for action, (decision, code) in cases.items():
            with self.subTest(action):
                got, text = run("decide", self.policy, action)
                self.assertEqual((got, text.splitlines()[0]), (code, decision))

    def test_failures_never_look_like_a_decision(self):
        broken = {
            "syntax.toml": b"version = ",
            "unsafe.toml": b'version = 1\ndefault = "auto"\n',
            "binary.toml": b"\xff\xfe\x00",
            "number.toml": b"version = " + b"9" * 5000,
            "nested.toml": b"version = " + b"[" * 20000,
        }
        for name, data in broken.items():
            (self.folder / name).write_bytes(data)
        calls = [("decide", self.folder / name, "edit_draft") for name in [*broken, "missing.toml"]]
        calls += [("decide", self.policy), ("decide", self.policy, "-h"), ("decide", self.policy, "--help"), ("unknown",), ()]
        for call in calls:
            with self.subTest(call=[str(c) for c in call]):
                self.assertNotIn(run(*call)[0], cp.EXIT.values())
                self.assertNotEqual(run(*call)[0], 0)


class Review(unittest.TestCase):
    HEADER = "date,action,version,result,outcome_changed,note\n"

    def review(self, body):
        with tempfile.TemporaryDirectory() as d:
            path = Path(d) / "log.csv"
            path.write_text(body, encoding="utf-8")
            return run("review", path)

    def test_only_repeated_approvals_without_effect_are_questioned(self):
        rows = "2027-01-01,quiet,a,approved,no,\n" * 5 + "2027-01-01,rare,a,approved,no,\n"
        rows += "2027-01-01,useful,a,approved,no,\n" * 5 + "2027-01-01,useful,a,changed,YES,\n"
        code, text = self.review(self.HEADER + rows)
        self.assertEqual(code, 0)
        lines = {line.split(":")[0]: line for line in text.splitlines()}
        self.assertIn("could replace", lines["quiet"])
        self.assertNotIn("could replace", lines["rare"])
        self.assertIn("6 requests, 1 changed", lines["useful"])
        self.assertNotIn("could replace", lines["useful"])

    def test_bad_logs_are_refused(self):
        for body in ("date,action\n", "", self.HEADER + "2027-01-01,x,a,approved,maybe,\n", self.HEADER + "2027-01-01\n",
                     self.HEADER + '2027-01-01,x,a,approved,no,"open\n2027-01-02,x,a,changed,yes,\n',
                     self.HEADER + "2027-01-01,x,a,refused,no,\n", self.HEADER + "2027-01-01,x,a,approved,yes,\n",
                     self.HEADER + "2027-01-01,x,a,aproved,no,\n", self.HEADER + "2027-01-01,,a,approved,no,\n",
                     "outcome_changed,date,action,version,result,note\nyes\n"):
            with self.subTest(body[-30:]):
                code, text = self.review(body)
                self.assertEqual(code, 1)
                self.assertNotIn("Traceback", text)

    def test_one_request_is_singular(self):
        self.assertIn("x: 1 request, 0 changed", self.review(self.HEADER + "2027-01-01,x,a,approved,no,\n")[1])


if __name__ == "__main__":
    unittest.main()
