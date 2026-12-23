"""Tests for telling rehired employees from duplicates."""
import pandas as pd
import pytest

from checks.duplicate import run_duplicate_checks
from checks.infer import describe_employees, link_people, separate_rehired


def check(rows, rules=("name_phone", "name_email", "exact_match")):
    """Run the checks on rows of (name, phone, email, status). Returns rule -> groups, and people."""
    df = pd.DataFrame(rows, columns=["name", "phone", "email", "status"])
    df.insert(0, "Excel row", range(2, len(df) + 2))
    found = run_duplicate_checks(df, list(rules))
    linked = link_people(found)
    groups = {
        r["rule"]: r["rows"].groupby("Group")["Excel row"].apply(list).to_dict()
        for r in separate_rehired(df, found, linked)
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
        assert groups["name_phone"] == groups["name_email"] == all_rows
        assert groups["rehired"] == {}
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
    assert groups["name_phone"] == {1: [4, 5]}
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
