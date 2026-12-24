"""Write the results to Excel."""
import re
from datetime import datetime
from io import BytesIO
from pathlib import Path

import pandas as pd
from openpyxl.styles import Alignment

from checks.registry import OUTPUT_FOLDER, REPORT_COLUMNS


def save_report(report: bytes, input_name: str) -> Path:
    """Save the report as qc_report_<input file name>_<date and time>.xlsx in the output folder."""
    OUTPUT_FOLDER.mkdir(parents=True, exist_ok=True)  # create the folder if it is not there yet

    # Path(...).stem drops any folders and the .xlsx ending. The name comes from the caller, so
    # replace characters that are not safe in a file name, and limit its length.
    name = re.sub(r"[^\w\-. ]", "_", Path(input_name).stem)[:100].strip()

    # Date and time down to the microsecond, so reports never overwrite each other.
    path = OUTPUT_FOLDER / f"qc_report_{name}_{datetime.now():%Y-%m-%d_%H-%M-%S-%f}.xlsx"
    path.write_bytes(report)
    return path


def write_report(
    results: dict[str, list[dict]],
    people: dict[str, pd.DataFrame],
    possible: dict[str, dict],
    total_records: dict[str, int],
) -> bytes:
    """One Summary tab for all checked sheets, then three tabs per sheet: Dup, Status Inference, Possible.

    Dup has the duplicate and rehired rows in full.
    Status Inference has one line per person with the result in words.
    Possible has one line per pair of records that are probably the same person.
    All arguments have one entry per checked sheet.
    """
    summary = []
    for sheet, sheet_results in results.items():
        summary += summarise(sheet, sheet_results, total_records[sheet])
        summary.append(summarise_possible(sheet, possible[sheet]))

    buffer = BytesIO()  # build the file in memory
    with pd.ExcelWriter(buffer, engine="openpyxl") as writer:
        pd.DataFrame(summary).to_excel(writer, sheet_name="Summary", index=False)

        for sheet, sheet_results in results.items():
            tab = tab_name("Dup", sheet, list(writer.sheets))
            combine(sheet_results).to_excel(writer, sheet_name=tab, index=False)
            # Keep the header and the Rule, Group and Excel row columns in view when scrolling.
            writer.sheets[tab].freeze_panes = "D2"

            tab = tab_name("Status Inference", sheet, list(writer.sheets))
            people[sheet].to_excel(writer, sheet_name=tab, index=False)
            writer.sheets[tab].freeze_panes = "A2"  # keep the header in view

            tab = tab_name("Possible", sheet, list(writer.sheets))
            pairs = possible[sheet]["rows"]  # None if the check did not run
            (pd.DataFrame() if pairs is None else pairs).to_excel(writer, sheet_name=tab, index=False)
            writer.sheets[tab].freeze_panes = "A2"
            show_all_lines(writer.sheets[tab])

        # Make the columns wide enough to read.
        for tab in writer.sheets.values():
            for column in tab.columns:
                # A cell can have several lines, so look for the longest line.
                width = max(len(line) for cell in column for line in str(cell.value or "").split("\n"))
                tab.column_dimensions[column[0].column_letter].width = min(width + 2, 70 if tab.title.startswith("Possible") else 50)
    return buffer.getvalue()


def show_all_lines(tab) -> None:
    """Make the rows high enough for cells with several lines, such as the values in Possible."""
    for row in tab.iter_rows(min_row=2):  # row 1 is the header
        for cell in row:
            cell.alignment = Alignment(wrap_text=True, vertical="top")
        lines = max(str(cell.value or "").count("\n") + 1 for cell in row)
        tab.row_dimensions[row[0].row].height = 15 * lines  # 15 is the height of one line


def tab_name(prefix: str, sheet: str, used: list[str]) -> str:
    """'Dup', 'Contractors' -> 'Dup - Contractors'. Excel allows at most 31 characters."""
    name = f"{prefix} - {sheet}"[:31]
    if name.lower() in [tab.lower() for tab in used]:
        # Two long names became the same after cutting, so add a number to tell them apart.
        name = f"{prefix} {len(used)} - {sheet}"[:31]
    return name


def summarise(sheet: str, results: list[dict], total_records: int) -> list[dict]:
    """The Summary lines of one sheet: one per rule, then uniques and Total."""
    lines = []
    # Sets, so a row flagged by several rules is counted only once.
    # so only once even if found against multiple duplicate rules.
    flagged = set()  # every row that is in a duplicate group
    repeats = set()  # the same, without the first row of each group
    for result in results:
        rows = result["rows"]
        if rows is None:  # the rule did not run, so show the reason instead of a count
            lines.append({"Sheet": sheet, "Rule": result["rule"], "Groups": result["status"]})
            continue
        lines.append({
            "Sheet": sheet, "Rule": result["rule"],
            "Groups": rows["Group"].nunique(), "Rows": len(rows),
        })
        flagged.update(rows["Excel row"])
        repeats.update(rows.loc[rows["Group"].duplicated(), "Excel row"])

    # Uniques: rows that are neither duplicates nor rehired. Each one is a group of its own.
    # Total: Groups counts each set of duplicates and each rehired person once, Rows counts every row in the sheet.
    # Counts stay blank if no rule could run, because then nothing was compared.
    ran = any(result["rows"] is not None for result in results)
    uniques = total_records - len(flagged) if ran else None
    groups = total_records - len(repeats) if ran else None
    lines.append({"Sheet": sheet, "Rule": "uniques", "Groups": uniques, "Rows": uniques})
    lines.append({"Sheet": sheet, "Rule": "Total", "Groups": groups, "Rows": total_records})
    return lines


def summarise_possible(sheet: str, possible: dict) -> dict:
    """The possible_match line. Its records are also counted in uniques, so it comes after Total."""
    line = {"Sheet": sheet, "Rule": "possible_match"}
    if possible["rows"] is None:
        return line | {"Groups": possible["status"]}
    # Groups = pairs, Rows = unique records with at least one possible match.
    return line | {"Groups": len(possible["rows"]), "Rows": possible["records"]}


def combine(results: list[dict]) -> pd.DataFrame:
    """Put the duplicate rows of all rules of one sheet in one table, with the key columns first."""
    # Leave out rules that did not run. The Rule column shows which rule found each row.
    found = [r["rows"].assign(Rule=r["rule"]) for r in results if r["rows"] is not None]
    if not found:
        return pd.DataFrame()
    rows = pd.concat(found)
    first = ["Rule", "Group", "Excel row", *(c for c in REPORT_COLUMNS if c in rows.columns)]
    others = [c for c in rows.columns if c not in first]
    return rows[first + others]
