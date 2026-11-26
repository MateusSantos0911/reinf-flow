from datetime import date

from reinf_service.rule_engine import get_rule_engine


def test_r4010_12001_exemption_12_overlay_is_effective_in_2026():
    rules = get_rule_engine().applicable_rules(
        "R-4010", "12001", date(2026, 1, 1), "payment"
    )
    assert any(rule["values"] == [12] for rule in rules)


def test_rra_rejects_unlisted_deduction_type():
    violations = get_rule_engine().validate(
        "R-4010",
        "12001",
        date(2026, 8, 1),
        "rra",
        {"deduction_type": [2], "exemption_type": [1]},
    )
    assert [(item.field, item.value) for item in violations] == [("deduction_type", 2)]


def test_10001_exemption_5_is_forbidden_from_may_2026():
    violations = get_rule_engine().validate(
        "R-4010",
        "10001",
        date(2026, 5, 1),
        "payment",
        {"exemption_type": [5]},
    )
    assert len(violations) == 1


def test_rra_requires_nature_marked_as_rra_eligible():
    violations = get_rule_engine().validate(
        "R-4010",
        "12001",
        date(2026, 8, 1),
        "rra",
        {"nature_rra_allowed": [0]},
    )
    assert [(item.field, item.value) for item in violations] == [
        ("nature_rra_allowed", 0)
    ]
