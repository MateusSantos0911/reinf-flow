from __future__ import annotations

import json
from dataclasses import dataclass
from datetime import date
from functools import lru_cache

from .config import settings


@dataclass(frozen=True)
class RuleViolation:
    rule_id: str
    field: str
    value: int
    description: str


class R4000RuleEngine:
    def __init__(self) -> None:
        self.data = json.loads(settings.rule_overlay_path.read_text(encoding="utf-8"))

    def applicable_rules(
        self,
        event_type: str,
        nature_code: str,
        effective_date: date,
        context: str = "payment",
    ) -> list[dict]:
        applicable = []
        for rule in self.data.get("rules", []):
            valid_from = date.fromisoformat(rule["valid_from"])
            valid_to = date.fromisoformat(rule["valid_to"]) if rule.get("valid_to") else None
            nature_codes = rule.get("nature_codes", [])
            if rule["event_type"] != event_type or rule["context"] != context:
                continue
            if nature_codes and nature_code not in nature_codes:
                continue
            if effective_date < valid_from or (valid_to and effective_date > valid_to):
                continue
            applicable.append(rule)
        return applicable

    def validate(
        self,
        event_type: str,
        nature_code: str,
        effective_date: date,
        context: str,
        values_by_field: dict[str, list[int]],
    ) -> list[RuleViolation]:
        violations = []
        for rule in self.applicable_rules(event_type, nature_code, effective_date, context):
            supplied = values_by_field.get(rule["field"], [])
            allowed = set(rule["values"])
            invalid = []
            if rule["effect"] == "allowed_values":
                invalid = [value for value in supplied if value not in allowed]
            elif rule["effect"] == "forbidden_values":
                invalid = [value for value in supplied if value in allowed]
            for value in invalid:
                violations.append(
                    RuleViolation(rule["id"], rule["field"], value, rule["description"])
                )
        return violations


@lru_cache(maxsize=1)
def get_rule_engine() -> R4000RuleEngine:
    return R4000RuleEngine()
