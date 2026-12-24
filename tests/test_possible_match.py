"""Tests for the match probability of the remaining unique records."""
import random

import pandas as pd
import pytest

from checks.duplicate import run_duplicate_checks
from checks.possible_match import (
    chance_agreement, compare, find_possible_matches, level_name, one_typo, pick_pairs, similar_name, to_percent,
)

DIVYA = {
    "name": "Divya Rao", "date_of_birth": "1990-04-13", "phone": "9812345678",
    "email": "divya.rao@x.test", "bank_account": "555000111222", "address": "7 Lake View, Pune",
}


def letters(rnd, count):
    return "".join(rnd.choices("abcdefghijklmnopqrstuvwxyz", k=count))


def unrelated_people(count=300):
    """Random people, needed to measure how often details agree by chance."""
    rnd = random.Random(1)
    return [{
        "name": f"{letters(rnd, 6)} {letters(rnd, 7)}",
        "date_of_birth": f"{rnd.randint(1960, 2000)}-{rnd.randint(1, 12):02}-{rnd.randint(1, 28):02}",
        "phone": str(rnd.randint(7 * 10**9, 10**10 - 1)),
        "email": f"{letters(rnd, 10)}@x.test",
        "bank_account": str(rnd.randint(10**11, 10**12 - 1)),
        "address": f"{letters(rnd, 12)} road",
    } for _ in range(count)]


def check(people, **options):
    """Check exactly these people. They are in rows 2, 3, ... of the sheet."""
    df = pd.DataFrame(people).drop(columns=options.get("without", []))
    df.insert(0, "Excel row", range(2, len(df) + 2))
    return find_possible_matches(df, run_duplicate_checks(df, options.get("rules")))


def match(*people, **options):
    """Check these people, placed first in the sheet, among 300 unrelated ones."""
    return check([*people, *unrelated_people()], **options)


@pytest.mark.parametrize("changes", [
    {"name": "Rao Divya", "date_of_birth": "1990-04-14"},  # words swapped, typo in the date
    {"name": "Divya Roa", "bank_account": "999", "address": "new"},
    {"name": "Divya Roa", "phone": "7000000000", "email": "new", "address": "new"},
    {"name": "Divya Kulkarni", "address": "new"},  # new surname
    {"name": "Divya Roa", "phone": None, "email": None},  # blanks do not count against a match
])
def test_changed_copies_are_found(changes):
    result = match(DIVYA, DIVYA | changes)
    line, = result["rows"].to_dict("records")
    assert (line["Row A"], line["Row B"], line["Level"]) == (2, 3, "High")
    assert result["records"] == 2


def test_the_reasons_are_listed():
    other = DIVYA | {"name": "Divya Roa", "phone": "9812345679", "email": None, "address": "new"}
    line = match(DIVYA, other)["rows"].iloc[0]
    assert line["Same"] == "date_of_birth, bank_account"
    # Similar and Different also show both values, as typed in the file.
    assert line["Similar"] == (
        "name A: Divya Rao\nname B: Divya Roa\nphone A: 9812345678\nphone B: 9812345679"
    )
    # email is blank in one record, so it was not compared and is in none of the lists.
    assert line["Different"] == "address A: 7 Lake View, Pune\naddress B: new"


def test_only_the_same_name_is_not_reported():
    result = match(DIVYA, dict.fromkeys(DIVYA, "zzzzzz") | {"name": "Divya Rao"})
    assert result["rows"].empty
    assert (result["status"], result["records"]) == ("Passed", 0)


def test_many_hidden_duplicates_do_not_hide_a_weaker_match():
    people = unrelated_people(341)
    people, new = people[:320], people[320:]  # new: other people, used for the changed details
    # 20 people have a clear copy (only the name changed), so shared phones and dates look common.
    copies = [person | {"name": other["name"]} for person, other in zip(people, new[:20])]
    # One more person shares only the phone and date of birth. That is still rare for strangers.
    weak = new[20] | {key: people[20][key] for key in ("phone", "date_of_birth")}
    rows = check([*people, *copies, weak])["rows"]
    assert (22, 342) in set(zip(rows["Row A"], rows["Row B"]))
    assert len(rows) == 21


def test_unrelated_people_are_not_reported():
    assert match()["rows"].empty


def test_unique_record_is_compared_with_known_duplicates():
    result = match(DIVYA, DIVYA, DIVYA | {"name": "Divya Roa"})
    rows = result["rows"]
    # Row 4 is the unique one. Rows 2 and 3 are not listed as a pair, the rules already found them.
    assert sorted(zip(rows["Row A"], rows["Row B"])) == [(4, 2), (4, 3)]
    assert result["records"] == 1


def test_same_result_every_time():
    people = [DIVYA, DIVYA | {"name": "Divya Roa", "address": "new"}]
    pd.testing.assert_frame_equal(match(*people)["rows"], match(*people)["rows"])


def test_skipped_when_nothing_can_be_compared():
    assert match(DIVYA, without=["bank_account"], rules=["name_bank_account"])["rows"] is None
    result = match(DIVYA, without=list(DIVYA))
    assert result["status"].startswith("SKIPPED RUN, no columns: name")


def test_missing_columns_are_left_out():
    result = match(DIVYA, DIVYA | {"name": "Divya Roa"}, without=["bank_account", "address"])
    assert result["rows"]["Same"].tolist() == ["date_of_birth, phone, email"]


def test_very_small_sheets_do_not_fail():
    for count in (0, 1, 2):
        df = pd.DataFrame([DIVYA, DIVYA | {"name": "Divya Roa"}][:count], columns=list(DIVYA))
        df.insert(0, "Excel row", range(2, count + 2))
        assert find_possible_matches(df, run_duplicate_checks(df))["rows"] is not None


def test_typos():
    assert one_typo("9800000001", "9800000007")  # changed
    assert one_typo("9800000001", "980000001")  # missing
    assert one_typo("1990-04-13", "1990-04-31")  # neighbours swapped
    assert not one_typo("9800000001", "9800000077")
    assert similar_name("divya rao", "divya roa")
    assert similar_name("divya rao", "rao divya")
    assert not similar_name("divya rao", "divya jain")


def test_blank_has_no_level():
    column = pd.Series(["a rao", "", "a rao", "b"], name="name")
    assert compare(column, [0, 0, 0], [1, 2, 3]) == [None, "same", "different"]


def test_pairs_are_picked_once_and_common_values_skipped(monkeypatch):
    keys = pd.DataFrame({"name": ["a", "a", "b", "b", "b"], "phone": ["1", "1", "2", "", ""]})
    pairs = pick_pairs(keys, pd.Index([0, 1, 2, 3, 4]))
    assert pairs.values.tolist() == [[0, 1], [2, 3], [2, 4], [3, 4]]
    monkeypatch.setitem(find_possible_matches.__globals__["SETTINGS"], "common_value_limit", 2)
    assert pick_pairs(keys, pd.Index([0, 1, 2, 3, 4])).values.tolist() == [[0, 1]]


def test_chance_is_counted_in_the_data():
    # 4 values make 6 pairs: 1 the same, 2 similar (each "aaaa" with "aaab"), 3 different.
    chance = chance_agreement(pd.Series(["aaaa", "aaaa", "aaab", "zzzz"], name="email"))
    assert chance == pytest.approx({"same": 1 / 6, "similar": 2 / 6, "different": 3 / 6})


@pytest.mark.parametrize("percent, level", [
    (50, "Low"), (69, "Low"), (70, "Medium"), (89, "Medium"), (90, "High"), (99, "High"),
])
def test_level_limits(percent, level):
    assert level_name(percent) == level


def test_pairs_below_the_low_limit_are_not_reported(monkeypatch):
    people = [DIVYA, DIVYA | {"name": "Divya Roa"}]
    percent = match(*people)["rows"]["Probability %"].iloc[0]
    settings = find_possible_matches.__globals__["SETTINGS"]
    monkeypatch.setitem(settings, "low_from", percent)  # exactly on the limit: reported
    assert len(match(*people)["rows"]) == 1
    monkeypatch.setitem(settings, "low_from", percent + 1)
    assert match(*people)["rows"].empty


def test_more_points_give_a_higher_percentage():
    percents = [to_percent(points, 1000) for points in (-20, 0, 12, 15, 50)]
    assert percents == sorted(percents)
    assert (percents[0], percents[-1]) == (0, 99)
