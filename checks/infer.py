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
    """True for rows with an inactive status. A blank or unknown status counts as active."""
    inactive = clean_text(pd.Series(INACTIVE_STATUSES))
    return clean_text(df["status"]).isin(inactive)


def separate_rehired(df: pd.DataFrame, results: list[dict], people: pd.Series) -> list[dict]:
    """Move rehired people out of the rules and into one extra result named "rehired".

    Rehired: the person has at least one active and at least one inactive record.
    """
    if "status" not in df.columns:
        return [*results, {"rule": "rehired", "status": "SKIPPED RUN, no columns: status", "rows": None}]
    if all(result["rows"] is None for result in results):
        return [*results, {"rule": "rehired", "status": "SKIPPED RUN, no rule could run", "rows": None}]

    # For each row: does its person have any inactive record, and are all of them inactive?
    inactive = is_inactive(df)[people.index].groupby(people)
    rehired = people[inactive.transform("any") & ~inactive.transform("all")]

    remaining = []
    for result in results:
        rows = result["rows"]
        if rows is not None:
            rows = rows[~rows.index.isin(rehired.index)]
            # Number the groups again, so there are no gaps where a group was removed.
            rows = rows.assign(Group=pd.factorize(rows["Group"])[0] + 1)
            result = {**result, "status": "Passed" if rows.empty else "Duplicates found", "rows": rows}
        remaining.append(result)

    rows = df.loc[rehired.index]
    rows.insert(0, "Group", pd.factorize(rehired)[0] + 1)  # one group per person
    rows = rows.sort_values("Group", kind="stable")
    return [*remaining, {"rule": "rehired", "status": "Passed" if rows.empty else "Rehired found", "rows": rows}]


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
