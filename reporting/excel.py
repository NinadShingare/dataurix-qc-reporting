"""Write the results to Excel."""
import re
from datetime import datetime
from io import BytesIO
from pathlib import Path

import pandas as pd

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
    results: dict[str, list[dict]], people: dict[str, pd.DataFrame], total_records: dict[str, int]
) -> bytes:
    """One Summary tab for all checked sheets, then two tabs per sheet: Dup and Inference.

    Dup has the duplicate and rehired rows in full.
    Inference has one line per person with the result in words.
    All arguments have one entry per checked sheet.
    """
    summary = []
    for sheet, sheet_results in results.items():
        summary += summarise(sheet, sheet_results, total_records[sheet])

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

        # Make the columns wide enough to read.
        for tab in writer.sheets.values():
            for column in tab.columns:
                width = max(len(str(cell.value or "")) for cell in column)
                tab.column_dimensions[column[0].column_letter].width = min(width + 2, 50)
    return buffer.getvalue()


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
