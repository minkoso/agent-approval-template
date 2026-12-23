#!/usr/bin/env python3
"""Check an approval policy, look up a decision, or review past approvals.

  python3 check_policy.py validate policy.toml
  python3 check_policy.py decide policy.toml send_message
  python3 check_policy.py review approval-log.csv

Needs Python 3.11 or later and no other packages.

Exit codes for "decide", for use in a script or a hook:
  10  auto              go ahead
  11  auto_after_check  run the check first
  12  ask               wait for approval
  13  never             do not do it
Any other code means there is no decision. Treat it as "do not go ahead".
"""
import argparse
import csv
import math
import re
import sys
from collections import defaultdict

try:
    import tomllib
except ModuleNotFoundError:  # Python 3.10 or earlier
    sys.exit("error: check_policy.py needs Python 3.11 or later")

EXIT = {"auto": 10, "auto_after_check": 11, "ask": 12, "never": 13}
REQUIRED = {
    "auto": ["undo"],
    "auto_after_check": ["check", "undo"],
    "ask": ["show"],
    "never": ["instead"],
}
KEYS = {
    "policy": {"version", "approver", "default", "approval", "action", "stop"},
    "approval": {"exact_version", "expires_after_hours", "does_not_count"},
    "action": {"id", "what", "decision", "undo", "check", "show", "instead"},
    "stop": {"when", "then"},
}
# A field that only a stricter decision reads. With a weaker decision it is silently ignored.
STRICTER = {"check": "auto_after_check", "show": "ask", "instead": "never"}
PLACEHOLDER = "Name or role of the person who approves"
RESULTS = {"approved": "no", "changed": "yes", "refused": "yes"}  # result -> outcome_changed
LOG_COLUMNS = ["date", "action", "version", "result", "outcome_changed", "note"]
MIN_REQUESTS = 5  # fewer than this say little about whether one is needed


class PolicyError(Exception):
    pass


def load(path):
    try:
        with open(path, encoding="utf-8-sig") as f:
            return tomllib.loads(f.read())
    except (OSError, ValueError, RecursionError) as e:
        raise PolicyError(f"cannot read {path}: {e}") from e


def _text(value):
    return isinstance(value, str) and value.strip() != ""


def _unknown(table, kind, where, problems):
    for key in table:
        if key not in KEYS[kind]:
            problems.append(f"{where}: unknown key {key!r}, check the spelling")


def _tables(policy, key, problems):
    value = policy.get(key)
    if not isinstance(value, list) or not value or not all(isinstance(v, dict) for v in value):
        problems.append(f"add at least one [[{key}]] entry")
        return []
    return value


def problems_in(policy):
    """Return a list of problems. An empty list means the policy is usable."""
    out = []
    _unknown(policy, "policy", "policy", out)
    if policy.get("version") != 1:
        out.append("version must be 1")
    if not _text(policy.get("approver")):
        out.append("approver is missing")
    elif policy["approver"].strip() == PLACEHOLDER:
        out.append("approver still has the text from the template")
    if policy.get("default") not in ("ask", "never"):
        out.append('default must be "ask" or "never", so that an unlisted action never runs by itself')

    approval = policy.get("approval")
    if not isinstance(approval, dict):
        out.append("the [approval] section is missing")
    else:
        _unknown(approval, "approval", "approval", out)
        if approval.get("exact_version") is not True:
            out.append("approval.exact_version must be true, or an approval could cover text nobody saw")
        hours = approval.get("expires_after_hours")
        if isinstance(hours, bool) or not isinstance(hours, (int, float)) or not 0 < hours < math.inf:
            out.append("approval.expires_after_hours must be a number above 0")
        excluded = approval.get("does_not_count")
        if not isinstance(excluded, list) or not excluded or not all(_text(e) for e in excluded):
            out.append("approval.does_not_count must list what is never an approval")

    seen = set()
    for n, action in enumerate(_tables(policy, "action", out), 1):
        name = action.get("id")
        if not isinstance(name, str) or not re.fullmatch(r"[a-z][a-z0-9_]*", name):
            out.append(f"action {n}: id must start with a letter and use only lowercase letters, digits, and underscores")
            name = f"number {n}"
        elif name in seen:
            out.append(f"action {name}: this id is used more than once")
        seen.add(name)
        _unknown(action, "action", f"action {name}", out)
        if not _text(action.get("what")):
            out.append(f"action {name}: what is missing")
        decision = action.get("decision")
        if not isinstance(decision, str) or decision not in EXIT:
            out.append(f"action {name}: decision must be one of {', '.join(EXIT)}")
            continue
        for field in REQUIRED[decision]:
            if not _text(action.get(field)):
                out.append(f'action {name}: "{decision}" needs {field}')
        levels = list(EXIT)  # least to most restrictive
        for field, needed in STRICTER.items():
            if field in action and levels.index(decision) < levels.index(needed):
                out.append(f'action {name}: {field} has no effect with "{decision}", use "{needed}" or remove it')

    for n, stop in enumerate(_tables(policy, "stop", out), 1):
        _unknown(stop, "stop", f"stop {n}", out)
        for field in ("when", "then"):
            if not _text(stop.get(field)):
                out.append(f"stop {n}: {field} is missing")
    return out


def decide(policy, action_id):
    """Return (decision, details) for one action. Unlisted actions get the default."""
    problems = problems_in(policy)
    if problems:
        raise PolicyError("fix the policy first: " + "; ".join(problems))
    for action in policy["action"]:
        if action["id"] == action_id:
            decision = action["decision"]
            return decision, {k: action[k] for k in ["what", *REQUIRED[decision]]}
    return policy["default"], {"what": "This action is not listed, so the default applies"}


def review(path):
    """Count approval requests per action and how many of them changed the outcome."""
    counts = defaultdict(lambda: [0, 0])
    try:
        with open(path, newline="", encoding="utf-8-sig") as f:
            rows = csv.DictReader(f, strict=True)
            missing = [c for c in LOG_COLUMNS if c not in (rows.fieldnames or [])]
            if missing:
                raise PolicyError(f"{path} has no column named {', '.join(missing)}")
            for row in rows:
                where = f"{path} line {rows.line_num}"
                action = (row["action"] or "").strip()
                result = (row["result"] or "").strip().lower()
                changed = (row["outcome_changed"] or "").strip().lower()
                if not action:
                    raise PolicyError(f"{where}: action is missing")
                if result not in RESULTS:
                    raise PolicyError(f"{where}: result must be approved, changed, or refused")
                if changed not in ("yes", "no"):
                    raise PolicyError(f"{where}: outcome_changed must be yes or no")
                if changed != RESULTS[result]:
                    raise PolicyError(f"{where}: outcome_changed must be {RESULTS[result]} when result is {result}")
                count = counts[action]
                count[0] += 1
                count[1] += changed == "yes"
    except (OSError, ValueError, csv.Error) as e:
        raise PolicyError(f"cannot read {path} (save it as UTF-8 CSV): {e}") from e
    return dict(counts)


def main(argv=None):
    parser = argparse.ArgumentParser(description="Check an approval policy.")
    sub = parser.add_subparsers(dest="command", required=True)
    sub.add_parser("validate").add_argument("policy")
    p = sub.add_parser("decide", add_help=False)
    p.add_argument("policy")
    p.add_argument("action")
    sub.add_parser("review").add_argument("log")
    args = parser.parse_args(argv)
    try:
        if args.command == "validate":
            problems = problems_in(load(args.policy))
            for line in problems:
                print(f"- {line}")
            print("The policy needs changes." if problems else "No gaps found.")
            return 1 if problems else 0
        if args.command == "decide":
            decision, details = decide(load(args.policy), args.action)
            print(decision)
            for key, value in details.items():
                print(f"{key}: {value}")
            return EXIT[decision]
        for action, (total, changed) in sorted(review(args.log).items()):
            line = f"{action}: {total} request{'' if total == 1 else 's'}, {changed} changed the outcome"
            if total >= MIN_REQUESTS and changed == 0:
                line += ". Ask whether a check could replace this approval"
            print(line)
        return 0
    except PolicyError as e:
        print(f"error: {e}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    for stream in (sys.stdout, sys.stderr):
        stream.reconfigure(errors="replace")
    sys.exit(main())
