"""High-level QC function. It only calls the other layers and has no logic of its own."""
from pathlib import Path

from checks.duplicate import run_duplicate_checks
from checks.infer import describe_employees, link_people, separate_rehired
from checks.possible_match import find_possible_matches
from readers.excel import read_data
from reporting.excel import save_report, write_report

"""
List down all the QC checks that need to be performed on the employee data.
1. Run duplicate checks on the employee data.
And more like:-
2. Run format checks on the employee data.
3. Run completeness checks on the employee data.
4. etc.
"""
def run_quality_checks(file, file_name: str, rules: list[str] | None = None) -> Path:
    """Run the given rules (default: all) on the workbook. Returns the path of the saved report.

    file_name is the name of the uploaded file. The report is named after it.
    """
    sheets = read_data(file)
    # Each sheet is checked on its own. Add other types of checks here later,
    # e.g. run_duplicate_checks(df, rules) + run_format_checks(df)
    results, people, possible, total_records = {}, {}, {}, {}
    for sheet, df in sheets.items():
        found = run_duplicate_checks(df, rules)
        linked = link_people(found)
        results[sheet] = separate_rehired(df, found, linked)
        people[sheet] = describe_employees(df, linked)
        possible[sheet] = find_possible_matches(df, results[sheet])
        total_records[sheet] = len(df)
    report = write_report(results, people, possible, total_records)
    return save_report(report, file_name)
