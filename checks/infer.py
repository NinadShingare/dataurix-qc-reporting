"""Work out which duplicate rows belong to the same person, and who left and was rehired."""
import pandas as pd

from checks.cleaning import clean_text
from checks.registry import INACTIVE_STATUSES


def link_people(results: list[dict]) -> pd.Series:
    """Give every row found by any rule a person number. Returns row index -> person number.

    Groups that share a row are the same person. Example: name_phone finds rows 2 and 4, and
    name_email finds rows 4 and 9, so rows 2, 4 and 9 are one person.
    """
    person_of = {}  # row index -> the set of all rows of that person
    for result in results:
        if result["rows"] is None:  # the rule did not run
            continue
        for rows in result["rows"].groupby("Group").groups.values():
            # Join this group with every person that already has one of its rows.
            # The id() keys make sure that each person is joined only once.
            known = {id(person_of[row]): person_of[row] for row in rows if row in person_of}
            person = set(rows).union(*known.values())
            for row in person:
                person_of[row] = person

    # Number the people in the order they first appear in the sheet, starting at 1.
    first_row = pd.Series({row: min(person_of[row]) for row in sorted(person_of)}, dtype="int64")
    return pd.Series(pd.factorize(first_row)[0] + 1, index=first_row.index)


def is_inactive(df: pd.DataFrame) -> pd.Series:
    """True for rows with an inactive status. A blank or unknown counts as active."""
    inactive = clean_text(pd.Series(INACTIVE_STATUSES))
    return clean_text(df["status"]).isin(inactive)


def count_once(df: pd.DataFrame, results: list[dict], people: pd.Series) -> list[dict]:
    """Put each person under one rule only, so that the counts add up to the total.

    The rules have already searched all the rows, so no match is missed. Here we only decide
    where to count each person: under "rehired" if they are, otherwise under the first rule
    that found any of their rows. "Matched on" still lists every rule that found the row.
    """
    matched_on = {}  # row index -> all rules that found this row
    rule_of = {}  # person number -> the one rule this person is counted under
    for result in results:
        if result["rows"] is None:  # the rule did not run
            continue
        for row, person in people[result["rows"].index].items():
            matched_on.setdefault(row, []).append(result["rule"])
            rule_of.setdefault(person, result["rule"])  # keeps the first rule, ignores later ones

    # Rehired: the person has at least one active and at least one inactive record.
    if "status" not in df.columns:
        rehired_status = "SKIPPED RUN, no columns: status"
    elif all(result["rows"] is None for result in results):
        rehired_status = "SKIPPED RUN, no rule could run"
    else:
        rehired_status = None
        inactive = is_inactive(df)[people.index].groupby(people)
        for person in people[inactive.transform("any") & ~inactive.transform("all")]:
            rule_of[person] = "rehired"  # rehired goes before every rule

    def rows_of(rule: str) -> pd.DataFrame:
        """All rows of the people counted under this rule, with one group per person."""
        chosen = people[people.map(rule_of) == rule]
        rows = df.loc[chosen.index]
        rows.insert(0, "Group", pd.factorize(chosen)[0] + 1)
        rows.insert(1, "Matched on", [", ".join(matched_on[row]) for row in rows.index])
        return rows.sort_values("Group", kind="stable")

    if rehired_status:
        rehired = {"rule": "rehired", "status": rehired_status, "rows": None}
    else:
        rows = rows_of("rehired")
        rehired = {"rule": "rehired", "status": "Passed" if rows.empty else "Rehired found", "rows": rows}
    return [rehired] + [
        result if result["rows"] is None else {**result, "rows": rows_of(result["rule"])}
        for result in results
    ]


def describe_employees(df: pd.DataFrame, people: pd.Series) -> pd.DataFrame:
    """One line per person: how many active and inactive records, and what that means."""
    has_status = "status" in df.columns
    inactive = is_inactive(df) if has_status else None

    lines = []
    for _, rows in people.groupby(people).groups.items():
        names = df.loc[rows, "name"].dropna() if "name" in df.columns else []
        inactive_count = int(inactive[rows].sum()) if has_status else None
        active_count = len(rows) - inactive_count if has_status else None
        lines.append({
            "Name": names.iloc[0] if len(names) else None,
            "Active": active_count,
            "Inactive": inactive_count,
            "Excel rows": ", ".join(str(number) for number in df.loc[rows, "Excel row"]),
            "Result": infer_status(active_count, inactive_count),
        })
    return pd.DataFrame(lines, columns=["Name", "Active", "Inactive", "Excel rows", "Result"])


def infer_status(active: int | None, inactive: int | None) -> str:
    """The Result text for one person. The counts are None if the sheet has no status column."""
    if not inactive:
        return "Duplicate: keep one"
    if not active:
        return "Duplicate: all records are Inactive"
    if active == 1:
        return "Rehired"
    return f"Rehired, has {active} Active records"
