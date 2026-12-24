"""Tests on small made-up data."""
from io import BytesIO

import pandas as pd
import pytest
from fastapi.testclient import TestClient

from checks.duplicate import find_duplicates, find_exact_duplicates
from checks.registry import REPORT_COLUMNS, RULE_LABELS, RULES, SHEETS
from main import app
from reporting.excel import label, save_report, summarise, tab_name


@pytest.fixture(autouse=True)
def output_folder(tmp_path, monkeypatch):
    """Save the reports of every test in a temporary folder, not in the real output folder."""
    folder = tmp_path / "output"
    monkeypatch.setattr("reporting.excel.OUTPUT_FOLDER", folder)
    return folder


def test_every_report_is_saved(output_folder):
    responses = [call_api(configured_file()) for _ in range(2)]
    saved = sorted(output_folder.glob("qc_report_staff_*.xlsx"))  # the upload is called staff.xlsx
    assert len(saved) == 2  # the second run did not overwrite the first
    assert [file.read_bytes() for file in saved] == [r.content for r in responses]
    # The download has the same name as the saved file.
    for file, response in zip(saved, responses):
        assert file.name in response.headers["content-disposition"]


@pytest.mark.parametrize("input_name, expected", [
    ("staff.xlsx", "qc_report_staff_"),
    ("c360 export 18Dec2026 .xlsx", "qc_report_c360 export 18Dec2026_"),
    ("../../main.xlsx", "qc_report_main_"),  # must not leave the output folder
    ("..\\..\\main.xlsx", "main_"),
    ('a<b>:"c|?*.xlsx', "qc_report_a_b_"),  # characters Windows does not allow
    ("x" * 500 + ".xlsx", "qc_report_xxx"),
])
def test_report_is_named_after_the_input(output_folder, input_name, expected):
    path = save_report(b"data", input_name)
    assert expected in path.name
    assert list(output_folder.iterdir()) == [path]


def test_finds_duplicates_despite_formatting():
    df = pd.DataFrame({
        "name": ["Divya Rao", "Yash Rao", "**DIVYA  rao**"],
        "address": ["1 Main St., Pune", "1 Main St., Pune", "1 main st Pune"],
    })
    found = find_duplicates(df, ["name", "address"])
    assert list(found.index) == [0, 2]
    assert list(found["Group"]) == [1, 1]


def test_phone_formats_match():
    df = pd.DataFrame({"phone": ["9800000001", "+91 98000-00001", "09800000001", "9800000002"]})
    assert list(find_duplicates(df, ["phone"]).index) == [0, 1, 2]


def test_date_formats_match():
    df = pd.DataFrame({"date_of_birth": [
        "1990-04-03", "1990-04-03 00:00:00", "1990/04/03", "03-04-1990", "03/04/1990", "03.04.1990",
        "1990-03-04",  # a different day
    ]})
    assert list(find_duplicates(df, ["date_of_birth"]).index) == [0, 1, 2, 3, 4, 5]


def test_impossible_dates_do_not_match():
    df = pd.DataFrame({"date_of_birth": ["31-02-2025", "31-02-2025", "unknown", "unknown"]})
    assert find_duplicates(df, ["date_of_birth"]).empty


def test_all_columns_must_match():
    df = pd.DataFrame({"name": ["Divya Rao"] * 2, "phone": ["9800000001", "9800000002"]})
    assert find_duplicates(df, ["name", "phone"]).empty


def test_blanks_do_not_match():
    df = pd.DataFrame({"name": ["Divya Rao"] * 4, "phone": [None, None, "-", "-"]})
    assert find_duplicates(df, ["name", "phone"]).empty


def test_exact_match_compares_the_whole_row():
    row = {"Test Record #": "1", "scenario": "a", "name": "Divya Rao", "city": "Pune", "team": None}
    df = pd.DataFrame([
        row,
        row | {"city": "Delhi"},  # one column differs
        row | {"name": "DIVYA RAO"},  # typed differently
        row | {"team": "x"},  # blank in the first row, filled here
        row | {"Test Record #": "2", "scenario": "b"},  # only ignored columns differ
        dict.fromkeys(row),  # empty rows are not duplicates of each other
        dict.fromkeys(row),
    ])
    df.insert(0, "Excel row", range(2, 9))
    found = find_exact_duplicates(df)
    assert list(found["Excel row"]) == [2, 6]
    assert list(found["Group"]) == [1, 1]
    assert list(found["Test Record #"]) == ["1", "2"]  # ignored columns are still in the report


def call_api(sheets, query=""):
    """Upload a workbook, given as sheet name -> list of rows."""
    file = BytesIO()
    with pd.ExcelWriter(file, engine="openpyxl") as writer:
        for sheet, rows in sheets.items():
            pd.DataFrame(rows).to_excel(writer, sheet_name=sheet, index=False)
    return TestClient(app).post(f"/qc{query}", files={"file": ("staff.xlsx", file.getvalue())})


def configured_file():
    """Per configured sheet: two identical employees and a different one, without bank account."""
    data = {}
    for sheet, columns in SHEETS.items():
        row = {"Some other column": "x1"}
        row |= {header: "x1" for name, header in columns.items() if name != "bank_account"}
        row |= {columns["date_of_birth"]: "1990-04-03", columns["phone"]: "9800000001"}
        other = {header: "x2" for header in row}
        other |= {columns["date_of_birth"]: "1991-01-01", columns["phone"]: "9800000002"}
        data[sheet] = [row, row, other]
    return data


@pytest.mark.parametrize("query, expected", [
    ("", list(RULES)),  # no rules given: run all
    ("?rules=all", list(RULES)),
    ("?rules=name_phone&rules=all", list(RULES)),  # "all" wins over single rules
    ("?rules=name_phone", ["name_phone"]),
    ("?rules=exact_match", ["exact_match"]),
    ("?rules=name_email&rules=name_phone", ["name_phone", "name_email"]),
    ("?rules=name_bank_account", ["name_bank_account"]),  # nothing can run
])
def test_api_runs_the_requested_rules(query, expected):
    response = call_api(configured_file(), query)
    assert response.status_code == 200
    report = pd.read_excel(BytesIO(response.content), sheet_name=None)
    for sheet in SHEETS:
        summary = report["Summary"].query("Sheet == @sheet").set_index("Finding")
        findings = [label(rule, "finding") for rule in ["rehired", *expected, "uniques"]]
        # The similar key check runs with all rules, but not if only other rules were chosen.
        runs_all = expected == list(RULES)
        possible = [label("similar_key", "finding")] if runs_all else []
        assert list(summary.index) == [*findings, "Total", *possible]
        assert (f"Possible - {sheet}"[:31] in report) == runs_all
        summary = summary.drop(index=possible)
        summary.index = ["rehired", *expected, "uniques", "Total"]  # short names, easier to test
        meaning, summary = summary["What it means"], summary[["People", "Records"]]
        assert summary.at["Total", "Records"] == 3
        if expected == ["name_bank_account"]:
            assert meaning["name_bank_account"].startswith("SKIPPED RUN")
            assert meaning["rehired"].startswith("SKIPPED RUN")
            assert summary.drop(index="Total").isna().all(axis=None)  # nothing was compared
            assert pd.isna(summary.at["Total", "People"])
            continue
        # Several rules find the same two rows, but only the first one counts them.
        ran = [rule for rule in expected if rule != "name_bank_account"]
        assert list(summary.loc[ran[0]]) == [1, 2]
        for rule in [*ran[1:], "rehired"]:
            assert list(summary.loc[rule]) == [0, 0]
        assert list(report[f"Status Inference - {sheet}"[:31]]["Excel rows"]) == ["2, 3"]
        assert list(summary.loc["uniques"]) == [1, 1]
        assert summary.at["Total", "People"] == 2  # one duplicated employee + one unique
        # The lines above the Total add up to it.
        lines = summary.drop(index=["Total", "name_bank_account"], errors="ignore")
        assert list(lines.sum()) == list(summary.loc["Total"])
        duplicates = report[f"Dup - {sheet}"]
        assert list(duplicates["Excel row"]) == [2, 3]  # each row is listed once
        assert set(duplicates["Matched on"]) == {", ".join(label(rule, "short") for rule in ran)}
        assert set(duplicates["Finding"]) == {label(ran[0], "finding")}
        # Columns that are not in the config are shown too, after the key columns.
        shown = list(duplicates.columns)
        key_columns = [column for column in REPORT_COLUMNS if column in shown]
        assert shown.index("Some other column") > max(map(shown.index, key_columns))


def test_similar_key_can_run_alone():
    response = call_api(configured_file(), "?rules=similar_key")
    assert response.status_code == 200
    report = pd.read_excel(BytesIO(response.content), sheet_name=None)
    for sheet in SHEETS:
        # No rule found the two identical employees first, so the key check reports them.
        pairs = report[f"Possible - {sheet}"[:31]]
        assert list(zip(pairs["Row A"], pairs["Row B"])) == [(2, 3)]
        line = report["Summary"].query("Sheet == @sheet").iloc[-1]
        assert line["Finding"] == label("similar_key", "finding")
        assert line["Records"] == 2


@pytest.fixture
def two_sheets(monkeypatch):
    """Configure two sheets with different headers. Only the second has a bank account."""
    monkeypatch.setattr("readers.excel.SHEETS", {
        "Employees": {"name": "Display Name", "phone": "Mobile"},
        "Contractors": {"name": "Full Name", "phone": "Contact No", "bank_account": "Account"},
    })


EMPLOYEES = [
    {"Display Name": "Divya Rao", "Mobile": "9800000001"},
    {"Display Name": "Yash Rao", "Mobile": "9800000002"},
]
CONTRACTORS = [
    # Also in Employees, but only once in this sheet. "name" is an extra, unrelated column.
    {"Full Name": "Divya Rao", "Contact No": "9800000001", "Account": "111", "name": "z"},
    {"Full Name": "Amit Shah", "Contact No": "9800000003", "Account": "222", "name": "z"},
    {"Full Name": "AMIT SHAH", "Contact No": "+91 9800000003", "Account": "222", "name": "z"},
]


def test_each_sheet_is_checked_on_its_own(two_sheets):
    sheets = {"Employees": EMPLOYEES, "Contractors": CONTRACTORS, "Notes": [{"a": "b"}]}
    response = call_api(sheets, "?rules=name_phone&rules=name_bank_account")
    assert response.status_code == 200
    report = pd.read_excel(BytesIO(response.content), sheet_name=None)
    summary = report["Summary"].set_index(["Sheet", "Finding"])
    meaning = summary["What it means"]
    summary = summary[["People", "Records"]]
    same_phone = label("name_phone", "finding")
    same_account = label("name_bank_account", "finding")

    assert list(summary.loc[("Employees", same_phone)]) == [0, 0]  # Divya is not matched across sheets
    assert meaning[("Employees", same_account)].startswith("SKIPPED RUN")
    assert summary.at[("Employees", "Total"), "Records"] == 2
    assert list(summary.loc[("Contractors", same_phone)]) == [1, 2]
    assert list(summary.loc[("Contractors", same_account)]) == [0, 0]  # already counted above
    assert summary.at[("Contractors", "Total"), "Records"] == 3
    assert "Notes" not in report["Summary"]["Sheet"].values  # not configured, so ignored

    # One tab per sheet, each with only its own rows and columns.
    assert list(report) == [
        "Summary", "Dup - Employees", "Status Inference - Employees",
        "Dup - Contractors", "Status Inference - Contractors",
    ]
    assert report["Dup - Employees"].empty
    assert "bank_account" not in report["Dup - Employees"].columns
    # These sheets have no status column: duplicates are still found, but nobody can be rehired.
    assert meaning[("Contractors", label("rehired", "finding"))] == "SKIPPED RUN, no columns: status"
    people = report["Status Inference - Contractors"]
    assert list(people["Result"]) == ["Duplicate: keep one"]
    assert people["Active"].isna().all()
    duplicates = report["Dup - Contractors"]
    assert list(duplicates["Excel row"]) == [3, 4]
    assert set(duplicates["Matched on"]) == {
        ", ".join(label(rule, "short") for rule in ["name_phone", "name_bank_account"])
    }
    assert set(duplicates["name"]) == {"Amit Shah", "AMIT SHAH"}
    assert set(duplicates["name (original)"]) == {"z"}


def test_every_rule_has_a_label():
    for rule in RULES:
        assert {"finding", "short", "meaning"} <= set(RULE_LABELS[rule])
    findings = [labels["finding"] for labels in RULE_LABELS.values()]
    assert len(set(findings)) == len(findings)  # two rules with one name could not be told apart


def test_a_rule_without_a_label_shows_its_own_name():
    rows = pd.DataFrame({"Group": [1, 1]})
    lines = summarise("Staff", [{"rule": "new_rule", "status": "Duplicates found", "rows": rows}], 3)
    assert [line["Finding"] for line in lines] == ["new_rule", label("uniques", "finding"), "Total"]
    assert [line["People"] for line in lines] == [1, 1, 2]


def test_tab_names_fit_excel_and_stay_different():
    long = "Employees of the Bangalore si"  # differs only after the part that fits
    tabs = ["Summary"]
    for sheet in [long + "1", long + "2", long.upper() + "3"]:
        tabs.append(tab_name("Dup", sheet, tabs))
    assert len({tab.lower() for tab in tabs}) == 4
    assert all(len(tab) <= 31 for tab in tabs)


def test_api_rejects_a_file_without_a_configured_sheet(two_sheets):
    response = call_api({"Employees": EMPLOYEES})
    assert response.status_code == 400
    assert "Contractors" in response.json()["detail"]


def test_api_rejects_unknown_rules():
    assert call_api(configured_file(), "?rules=nope").status_code == 422


def test_api_rejects_other_files():
    response = TestClient(app).post("/qc", files={"file": ("x.xlsx", b"not excel")})
    assert response.status_code == 400
