"""Tests for telling rehired employees from duplicates."""
import pandas as pd
import pytest

from checks.duplicate import run_duplicate_checks
from checks.infer import count_once, describe_employees, link_people


def check(rows, rules=("exact_match", "name_phone", "name_email")):
    """Run the checks on rows of (name, phone, email, status). Returns rule -> groups, and people."""
    df = pd.DataFrame(rows, columns=["name", "phone", "email", "status"])
    df.insert(0, "Excel row", range(2, len(df) + 2))
    found = run_duplicate_checks(df, list(rules))
    linked = link_people(found)
    groups = {
        r["rule"]: r["rows"].groupby("Group")["Excel row"].apply(list).to_dict()
        for r in count_once(df, found, linked)
    }
    return groups, describe_employees(df, linked)


def person(*statuses, name="Divya Rao", phone="9800000001"):
    return [(name, phone, f"{phone}@x.test", status) for status in statuses]


@pytest.mark.parametrize("statuses, active, inactive, result", [
    (["Active", "Active"], 2, 0, "Duplicate: keep one"),
    (["Inactive", "Active"], 1, 1, "Rehired"),
    (["INACTIVE ", "active"], 1, 1, "Rehired"),
    (["Inactive", "Inactive", "Active"], 1, 2, "Rehired"),
    (["Inactive", "Active", "Active"], 2, 1, "Rehired, has 2 Active records"),
    (["Inactive", "Inactive"], 0, 2, "Duplicate: all records are Inactive"),
    ([None, "Active"], 2, 0, "Duplicate: keep one"),  # blank counts as active
    ([None, "Inactive"], 1, 1, "Rehired"),
    (["On leave", "Active"], 2, 0, "Duplicate: keep one"),  # unknown counts as active
])
def test_status_decides_the_result(statuses, active, inactive, result):
    groups, people = check(person(*statuses))
    all_rows = {1: list(range(2, len(statuses) + 2))}
    if result.startswith("Rehired"):
        # Found by several rules, but reported once and only as rehired.
        assert groups == {"name_phone": {}, "name_email": {}, "exact_match": {}, "rehired": all_rows}
    else:
        # Found by name_phone and name_email too, but counted once, under the first rule.
        first = "exact_match" if len(set(statuses)) == 1 else "name_phone"
        assert {rule: rows for rule, rows in groups.items() if rows} == {first: all_rows}
    assert len(people) == 1
    line = people.iloc[0]
    assert [line["Name"], line["Active"], line["Inactive"], line["Result"]] == [
        "Divya Rao", active, inactive, result,
    ]


def test_remaining_groups_are_numbered_without_gaps():
    groups, people = check([
        *person("Inactive", "Active"),
        *person("Active", "Active", name="Amit Shah", phone="9800000002"),
        *person("Active", name="Yash Jain", phone="9800000003"),
    ])
    assert groups["exact_match"] == {1: [4, 5]}
    assert groups["rehired"] == {1: [2, 3]}
    assert list(people["Name"]) == ["Divya Rao", "Amit Shah"]  # Yash has only one record
    assert list(people["Excel rows"]) == ["2, 3", "4, 5"]


def test_rows_linked_by_different_rules_are_one_person():
    groups, people = check([
        ("Divya Rao", "9800000001", "old@x.test", "Active"),
        ("Divya Rao", "9800000001", "new@x.test", "Inactive"),  # same phone as row 2
        ("Divya Rao", "9800000009", "new@x.test", "Active"),  # same email as row 3
    ])
    assert groups["rehired"] == {1: [2, 3, 4]}
    assert groups["name_phone"] == groups["name_email"] == {}
    assert list(people["Excel rows"]) == ["2, 3, 4"]


def test_a_partial_match_joins_its_exact_copies():
    """Row 4 matches the two exact copies only by phone. It must not end up as unique."""
    rows = [*person("Active", "Active"), ("Divya Rao", "9800000001", "new@x.test", "Active")]
    df = pd.DataFrame(rows, columns=["name", "phone", "email", "status"])
    df.insert(0, "Excel row", range(2, 5))
    found = run_duplicate_checks(df, ["exact_match", "name_phone", "name_email"])
    results = {r["rule"]: r["rows"] for r in count_once(df, found, link_people(found))}
    assert list(results["exact_match"]["Excel row"]) == [2, 3, 4]
    assert list(results["exact_match"]["Matched on"]) == [
        "exact_match, name_phone, name_email", "exact_match, name_phone, name_email", "name_phone",
    ]
    assert all(results[rule].empty for rule in ["rehired", "name_phone", "name_email"])


def test_rehired_goes_before_exact_match():
    groups, people = check([
        *person("Active", "Active"),  # exact copies
        ("Divya Rao", "9800000001", "old@x.test", "Inactive"),
    ])
    assert groups == {"rehired": {1: [2, 3, 4]}, "exact_match": {}, "name_phone": {}, "name_email": {}}
    assert list(people["Result"]) == ["Rehired, has 2 Active records"]


def test_only_the_chosen_rules_link_people():
    rows = [
        ("Divya Rao", "9800000001", "a@x.test", "Active"),
        ("Divya Rao", "9800000009", "a@x.test", "Inactive"),  # same email, different phone
    ]
    assert check(rows, ["name_phone"])[0] == {"name_phone": {}, "rehired": {}}
    assert check(rows, ["name_email"])[0] == {"name_email": {}, "rehired": {1: [2, 3]}}


def test_no_duplicates_at_all():
    groups, people = check(person("Active"))
    assert groups["rehired"] == {}
    assert people.empty
