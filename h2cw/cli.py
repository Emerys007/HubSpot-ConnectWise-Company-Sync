"""Plan first, then explicitly apply reviewed company updates."""

from __future__ import annotations

import argparse
import json
import os
import stat
import sys
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path

from .api import ApiError, ConnectWise, HubSpot, JsonTransport
from .planner import FIELDS, clean, plan


def read_json(path: str):
    return json.loads(Path(path).read_text(encoding="utf-8"))


def write_json(path: str, value):
    destination = Path(path)
    destination.parent.mkdir(parents=True, exist_ok=True)
    temporary = destination.with_name(destination.name + ".tmp")
    temporary.write_text(json.dumps(value, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    temporary.chmod(stat.S_IRUSR | stat.S_IWUSR)
    temporary.replace(destination)


def connectwise():
    return ConnectWise(
        os.getenv("CW_BASE_URL", ""), os.getenv("CW_COMPANY", ""),
        os.getenv("CW_PUBLIC_KEY", ""), os.getenv("CW_PRIVATE_KEY", ""),
        os.getenv("CW_CLIENT_ID", ""), JsonTransport(),
    )


def make_plan(args):
    if bool(args.hubspot_json) != bool(args.connectwise_json):
        raise ValueError("provide both fixture files or neither")
    if args.hubspot_json:
        source = read_json(args.hubspot_json)
        target = read_json(args.connectwise_json)
        mode = "fixture"
    else:
        source = list(HubSpot(os.getenv("HUBSPOT_TOKEN", ""), JsonTransport()).companies())
        target = list(connectwise().companies())
        mode = "live"
    if not isinstance(source, list) or not isinstance(target, list):
        raise ValueError("both input files must contain JSON arrays")
    decisions = plan(source, target)
    report = {
        "schema": 1, "mode": mode,
        "created_at": datetime.now(timezone.utc).isoformat(),
        "source_count": len(source), "target_count": len(target),
        "summary": dict(Counter(item["status"] for item in decisions)),
        "decisions": decisions,
    }
    write_json(args.output, report)
    print(f"Wrote {args.output}: {report['summary']}")
    if mode == "fixture":
        print("Fixture plan: use live credentials and re-plan before applying to a real tenant.")
    return 0


def apply_plan(args, client=None):
    if not args.commit:
        raise ValueError("apply requires --commit; inspect the plan first")
    report = read_json(args.plan)
    if report.get("schema") != 1 or report.get("mode") != "live":
        raise ValueError("only a live plan made by this version can be applied")
    decisions = report.get("decisions")
    if not isinstance(decisions, list):
        raise ValueError("plan has no decisions")
    updates = [item for item in decisions if item.get("status") == "update"]
    ids = [item.get("target_id") for item in updates]
    if len(ids) != len(set(ids)):
        raise ValueError("plan would update the same company twice")
    client = client or connectwise()
    # Preflight every target before the first write. A later API failure can still
    # leave earlier writes committed, which the audit file makes explicit.
    for item in updates:
        current = client.company(item["target_id"])
        if not isinstance(current, dict) or current.get("id") != item["target_id"]:
            raise ValueError(f"company {item['target_id']} could not be verified")
        changes = item.get("changes")
        if not isinstance(changes, list) or not changes:
            raise ValueError("update decision has no changes")
        for change in changes:
            field = change.get("field")
            if field not in FIELDS.values() or not isinstance(change.get("after"), str):
                raise ValueError("plan contains an unsupported field or value")
            if clean(current.get(field)) != change.get("before"):
                raise ValueError(f"company {item['target_id']} changed since planning: {field}")
    audit_path = Path(args.audit)
    audit_path.parent.mkdir(parents=True, exist_ok=True)
    with audit_path.open("a", encoding="utf-8") as audit:
        for item in updates:
            entry = {"at": datetime.now(timezone.utc).isoformat(),
                     "source_id": item["source_id"], "target_id": item["target_id"]}
            try:
                client.patch(item["target_id"], item["changes"])
                entry["result"] = "applied"
            except Exception as exc:
                entry["result"] = "failed"
                entry["error"] = type(exc).__name__
                audit.write(json.dumps(entry) + "\n")
                audit.flush()
                raise
            audit.write(json.dumps(entry) + "\n")
            audit.flush()
    print(f"Applied {len(updates)} updates; audit: {audit_path}")
    return 0


def main(argv=None):
    parser = argparse.ArgumentParser(prog="h2cw", description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    planning = commands.add_parser("plan", help="create a reviewable sync plan")
    planning.add_argument("--hubspot-json", help="local HubSpot fixture array")
    planning.add_argument("--connectwise-json", help="local ConnectWise fixture array")
    planning.add_argument("--output", default="plans/company-plan.json")
    applying = commands.add_parser("apply", help="apply a reviewed live plan")
    applying.add_argument("plan")
    applying.add_argument("--commit", action="store_true", help="allow ConnectWise writes")
    applying.add_argument("--audit", default="audit/company-sync.jsonl")
    args = parser.parse_args(argv)
    try:
        return make_plan(args) if args.command == "plan" else apply_plan(args)
    except (ApiError, ValueError, OSError, json.JSONDecodeError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
