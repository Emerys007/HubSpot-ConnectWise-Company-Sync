"""Build deterministic, reviewable changes without contacting either service."""

from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass
from urllib.parse import urlsplit


FIELDS = {"name": "name", "phone": "phoneNumber"}


def domain(value: str | None) -> str | None:
    """Use host names as matching clues, never as proof of identity."""
    if not value:
        return None
    raw = str(value).strip().lower()
    if not raw:
        return None
    host = urlsplit(raw if "://" in raw else "https://" + raw).hostname
    if not host:
        return None
    host = host.removeprefix("www.").rstrip(".")
    return host if "." in host and " " not in host else None


def clean(value: object) -> str:
    return " ".join(str(value or "").split())


@dataclass(frozen=True)
class Decision:
    source_id: str
    status: str
    reason: str
    target_id: int | None = None
    changes: tuple[dict, ...] = ()

    def as_dict(self) -> dict:
        return {
            "source_id": self.source_id,
            "status": self.status,
            "reason": self.reason,
            "target_id": self.target_id,
            "changes": list(self.changes),
        }


def plan(companies: list[dict], targets: list[dict]) -> list[dict]:
    """Match only unambiguous domains; leave every unsafe case for a person."""
    source_domains: dict[str, list[dict]] = defaultdict(list)
    target_domains: dict[str, list[dict]] = defaultdict(list)
    for company in companies:
        source_domains[domain(company.get("properties", {}).get("domain"))].append(company)
    for target in targets:
        target_domains[domain(target.get("website"))].append(target)

    decisions = []
    seen_ids = set()
    for company in sorted(companies, key=lambda item: str(item.get("id", ""))):
        source_id = str(company.get("id", ""))
        if not source_id or source_id in seen_ids:
            raise ValueError("HubSpot records need unique, nonempty IDs")
        seen_ids.add(source_id)
        properties = company.get("properties") or {}
        key = domain(properties.get("domain"))
        if not key:
            decision = Decision(source_id, "review", "missing or invalid HubSpot domain")
        elif len(source_domains[key]) != 1:
            decision = Decision(source_id, "review", "duplicate HubSpot domain")
        elif len(target_domains[key]) == 0:
            decision = Decision(source_id, "review", "no ConnectWise company with this domain")
        elif len(target_domains[key]) != 1:
            decision = Decision(source_id, "review", "duplicate ConnectWise website")
        else:
            target = target_domains[key][0]
            target_id = target.get("id")
            if not isinstance(target_id, int) or target_id < 1:
                decision = Decision(source_id, "review", "ConnectWise ID is invalid")
            else:
                changes = []
                for source_field, target_field in FIELDS.items():
                    desired = clean(properties.get(source_field))
                    current = clean(target.get(target_field))
                    if desired and desired != current:
                        changes.append({"field": target_field, "before": current, "after": desired})
                decision = Decision(
                    source_id,
                    "update" if changes else "unchanged",
                    "unique domain match",
                    target_id,
                    tuple(changes),
                )
        decisions.append(decision.as_dict())
    return decisions
