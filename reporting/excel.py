"""Write the results to Excel."""
import re
from datetime import datetime
from io import BytesIO
from pathlib import Path

import pandas as pd

from checks.registry import OUTPUT_FOLDER, REPORT_COLUMNS, RULE_LABELS

SUMMARY_NOTE = (
    "Each person is counted once, under the first finding in this list that applies. "
    "'Matched on' in the Dup tab shows everything that matched."
)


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
    possible: dict[str, dict | None],
    total_records: dict[str, int],
) -> bytes:
    """One Summary tab for all checked sheets, then up to three tabs per sheet.

    Dup has the duplicate and rehired rows in full.
    Status Inference has one line per person with the result in words.
    Possible has one line per pair of records with a similar string, if that check was chosen.
    All arguments have one entry per checked sheet.
    """
    summary = []
    for sheet, sheet_results in results.items():
        summary += summarise(sheet, sheet_results, total_records[sheet])
        if possible[sheet]:
            summary.append(summarise_possible(sheet, possible[sheet]))

    buffer = BytesIO()  # build the file in memory
    with pd.ExcelWriter(buffer, engine="openpyxl") as writer:
        pd.DataFrame(summary).to_excel(writer, sheet_name="Summary", index=False)

        for sheet, sheet_results in results.items():
            tab = tab_name("Dup", sheet, list(writer.sheets))
            combine(sheet_results).to_excel(writer, sheet_name=tab, index=False)
            # Keep the header and the Finding, Group and Excel row columns in view when scrolling.
            writer.sheets[tab].freeze_panes = "D2"

            tab = tab_name("Status Inference", sheet, list(writer.sheets))
            people[sheet].to_excel(writer, sheet_name=tab, index=False)
            writer.sheets[tab].freeze_panes = "A2"  # keep the header in view

            if possible[sheet] and possible[sheet]["rows"] is not None:
                tab = tab_name("Possible", sheet, list(writer.sheets))
                possible[sheet]["rows"].to_excel(writer, sheet_name=tab, index=False)
                writer.sheets[tab].freeze_panes = "A2"

        # Make the columns wide enough to read.
        for tab in writer.sheets.values():
            for column in tab.columns:
                width = max(len(str(cell.value or "")) for cell in column)
                tab.column_dimensions[column[0].column_letter].width = min(width + 2, 50)

        # Added after setting the widths, so this long text does not widen the first column.
        writer.sheets["Summary"].cell(row=len(summary) + 3, column=1, value=SUMMARY_NOTE)
    return buffer.getvalue()


def tab_name(prefix: str, sheet: str, used: list[str]) -> str:
    """'Dup', 'Contractors' -> 'Dup - Contractors'. Excel allows at most 31 characters."""
    name = f"{prefix} - {sheet}"[:31]
    if name.lower() in [tab.lower() for tab in used]:
        # Two long names became the same after cutting, so add a number to tell them apart.
        name = f"{prefix} {len(used)} - {sheet}"[:31]
    return name


def label(rule: str, part: str) -> str:
    """The "finding" or "short" name of a rule from config.yaml, or the rule name if it has none."""
    return RULE_LABELS.get(rule, {}).get(part, rule)


def summarise(sheet: str, results: list[dict], total_records: int) -> list[dict]:
    """The Summary lines of one sheet: one per rule, then the records without a match and Total."""
    lines = []

    def add_line(finding, meaning, people, records):
        lines.append({
            "Sheet": sheet, "Finding": finding, "What it means": meaning,
            "People": people, "Records": records,
        })

    # Every person is counted under one rule only, so the lines can simply be added up.
    found_people = found_records = 0
    for result in results:
        rule, rows = result["rule"], result["rows"]
        if rows is None:  # the rule did not run, so show the reason and leave the counts blank
            add_line(label(rule, "finding"), result["status"], None, None)
            continue
        people = rows["Group"].nunique()  # each group is one person
        add_line(label(rule, "finding"), RULE_LABELS.get(rule, {}).get("meaning"), people, len(rows))
        found_people += people
        found_records += len(rows)

    # Uniques: records that are neither duplicates nor rehired. Each one is a person of its own.
    # Total: the sum of the lines above, so all different people and all records of the sheet.
    if any(result["rows"] is not None for result in results):
        uniques = total_records - found_records
        add_line(label("uniques", "finding"), RULE_LABELS.get("uniques", {}).get("meaning"), uniques, uniques)
        add_line("Total", None, found_people + uniques, total_records)
    else:  # nothing was compared, so the number of different people is not known
        add_line(label("uniques", "finding"), "Not counted, because no rule could run", None, None)
        add_line("Total", None, None, total_records)
    return lines


def summarise_possible(sheet: str, possible: dict) -> dict:
    """The line for possible duplicates. It comes after Total, because its records are not
    confirmed duplicates and are already counted above."""
    if possible["rows"] is None:
        meaning = possible["status"]
    else:
        meaning = f"Pairs to check: {len(possible['rows'])}. Already counted above"
    if possible["left_out"]:
        meaning += f". Not used, values hardly vary: {', '.join(possible['left_out'])}"
    return {
        "Sheet": sheet, "Finding": label("similar_key", "finding"), "What it means": meaning,
        "People": None, "Records": possible["records"],
    }


def combine(results: list[dict]) -> pd.DataFrame:
    """Put the duplicate rows of all rules of one sheet in one table, with the key columns first."""
    # Leave out rules that did not run. Finding shows where each row is counted.
    found = [r["rows"].assign(Finding=label(r["rule"], "finding")) for r in results if r["rows"] is not None]
    if not found:
        return pd.DataFrame()
    rows = pd.concat(found)
    # "name_phone, name_email" -> "Name + phone, Name + email"
    rows["Matched on"] = [
        ", ".join(label(rule, "short") for rule in rules.split(", ")) for rules in rows["Matched on"]
    ]
    first = ["Finding", "Group", "Excel row", "Matched on", *(c for c in REPORT_COLUMNS if c in rows.columns)]
    others = [c for c in rows.columns if c not in first]
    return rows[first + others]
