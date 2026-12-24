"""Tests for finding possible duplicates by comparing one short string per record."""
import pandas as pd
import pytest

from checks import similar_key
from checks.duplicate import run_duplicate_checks
from checks.similar_key import find_pairs, make_keys, run_key_check

COLUMNS = {
    "name": 4, "date_of_birth": 8, "address": 6, "phone": -4, "email": 10, "bank_account": -4,
    "emergency_name": 4, "emergency_phone": -4, "pan": -5,
}
BASE = dict(zip(COLUMNS, [
    "Divya Sharma", "1990-04-03", "12 Lake Road, Pune", "9812344567", "divya.sharma@x.test",
    "50100023456789", "Manoj Sharma", "9700008888", "XXXXX1605X",
]))
NEW = {
    "address": "7 Hill View, Mumbai", "phone": "9700001111", "email": "new@x.test",
    "bank_account": "999900001111",
}
TWIN = {"name": "Rohan Sharma", "email": "rohan90@x.test", "bank_account": "999900001111", "pan": "XXXXX2931X"}


@pytest.fixture(autouse=True)
def settings(monkeypatch):
    """Fixed settings, so that changing config.yaml does not break these tests."""
    fixed = {
        "columns": COLUMNS, "min_similarity": 65, "min_filled": 5,
        "compare_if_same": ["date_of_birth", "phone", "email", "bank_account"],
    }
    monkeypatch.setattr(similar_key, "SETTINGS", fixed)
    return fixed


def new(*columns):
    return {column: NEW[column] for column in columns}


def sheet(*changes):
    """One record per argument: the base record with these changes."""
    df = pd.DataFrame([BASE | change for change in changes])
    df.insert(0, "Excel row", range(2, len(df) + 2))
    return df


def pairs(df, found=()):
    rows = run_key_check(df, pd.Index(found))["rows"]
    return list(zip(rows["Row A"], rows["Row B"]))


def test_string_takes_characters_from_the_start_or_the_end():
    rows = run_key_check(sheet({}, {"bank_account": None}), pd.Index([]))["rows"]
    assert rows.at[0, "String A"] == "divy|19900403|12lake|4567|divyasharm|6789|mano|8888|1605x"
    assert rows.at[0, "String B"] == "divy|19900403|12lake|4567|divyasharm||mano|8888|1605x"
    assert rows.at[0, "Alike %"] == 92  # 4 of 49 characters are missing
    assert "bank_account" not in rows.at[0, "Same"]


@pytest.mark.parametrize("changes, expected", [
    # The same person, entered again.
    ({"name": "Dviya Sharma"}, True),
    ({"name": "Divya Mehta"} | new("email"), True),
    ({"name": "Sharma Divya"}, True),
    ({"name": "Divya R Sharma"} | new("phone"), True),
    ({"name": None}, True),
    ({"name": "D. Sharma"} | new("address"), True),
    ({"name": "Dviya Sharma", "date_of_birth": "1990-03-04"}, True),
    ({"name": "Dviya Sharma", "address": "12 Lake Rd, Pune 411001"} | new("phone", "bank_account"), True),
    # Known limit: too much of the string changed.
    (new("address", "phone", "email", "bank_account"), False),
    # Different people: twins with one family phone and the same emergency contact.
    (TWIN, False),
])
def test_cases_the_exact_rules_miss(changes, expected):
    df = sheet({}, changes)
    assert all(r["rows"].empty for r in run_duplicate_checks(df) if r["rows"] is not None)
    assert pairs(df) == ([(2, 3)] if expected else [])


def test_min_similarity_is_the_limit(settings):
    df = sheet({}, TWIN)
    settings["min_similarity"] = 40
    assert pairs(df) == [(2, 3)]


def test_only_compared_if_one_of_the_chosen_columns_is_the_same(settings):
    df = sheet({}, {"name": "Dviya Sharma"})
    settings["compare_if_same"] = ["name"]
    assert pairs(df) == []
    settings["compare_if_same"] = ["name", "phone"]
    assert pairs(df) == [(2, 3)]


def test_records_with_few_filled_columns_are_not_compared():
    blank = dict.fromkeys(["phone", "email", "bank_account", "emergency_name", "emergency_phone"])
    assert pairs(sheet(blank, blank)) == []  # 4 columns left
    del blank["phone"]
    assert pairs(sheet(blank, blank)) == [(2, 3)]  # 5 columns left


def test_large_groups_are_compared_in_full(monkeypatch):
    # A group is compared in chunks. The result must not depend on their size.
    keys, _ = make_keys(sheet(*[{}] * 7))
    expected = [(a, b) for a in range(7) for b in range(a + 1, 7)]
    for size in (1, 2, 3, 6, 7, 500):
        monkeypatch.setattr(similar_key, "CHUNK", size)
        found = find_pairs(keys)
        assert list(zip(found["a"], found["b"])) == expected


def test_pairs_already_found_by_a_rule_are_not_repeated():
    df = sheet({}, {}, {})
    # Rows 2 and 3 are known duplicates. Row 4 is new, so it is compared with both.
    result = run_key_check(df, pd.Index([0, 1]))
    assert pairs(df, [0, 1]) == [(2, 4), (3, 4)]
    assert result["records"] == 1


def test_columns_that_hardly_vary_are_left_out():
    # The mock data has the same PAN for everyone, so it must not count as a match.
    df = sheet(*[{"name": f"{i:04} Rao", "phone": f"980000{i:04}"} for i in range(30)])
    keys, left_out = make_keys(df)
    assert "pan" in left_out
    assert list(keys.columns) == ["name", "phone"]


@pytest.mark.parametrize("missing", [
    ["phone", "email", "bank_account", "emergency_name", "emergency_phone"],  # too few columns
    ["date_of_birth", "phone", "email", "bank_account"],  # none of the compare_if_same columns
])
def test_skipped_if_columns_are_missing(missing):
    result = run_key_check(sheet({}, {}).drop(columns=missing), pd.Index([]))
    assert result["status"].startswith("SKIPPED RUN")
    assert result["rows"] is None


def test_not_run_if_only_other_rules_were_chosen():
    assert run_key_check(sheet({}, {}), pd.Index([]), ["name_phone"]) is None
