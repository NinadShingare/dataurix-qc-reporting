"""The dedup logic."""
import pandas as pd

from checks.cleaning import clean
from checks.registry import EXACT_MATCH_IGNORE, RULES


def run_duplicate_checks(df: pd.DataFrame, rules: list[str] | None = None) -> list[dict]:
    """Run the given dedup rules, or all of them if none are given.

    Each result has the rule, its status and the rows found.
    """
    return [
        check_rule(df, rule, columns)
        for rule, columns in RULES.items()
        if not rules or rule in rules
    ]

"""Checking whether the column required for checks are present or not. "
If not present, then skipping the check and returning the reason."""
def check_rule(df: pd.DataFrame, rule: str, columns: list[str] | str) -> dict:
    """Run one rule."""
    if columns == "all":  # compare the whole row instead of a few columns
        rows = find_exact_duplicates(df)
    else:
        # A rule cannot run without its columns. Say so, instead of reporting 0 duplicates.
        missing = [c for c in columns if c not in df.columns]
        if missing:
            return {"rule": rule, "status": f"SKIPPED RUN, no columns: {', '.join(missing)}", "rows": None}
        rows = find_duplicates(df, columns)

    return {"rule": rule, "status": "Passed" if rows.empty else "Duplicates found", "rows": rows}

"""
Core duplication logic. 
Return the rows that match another row on all the given columns. 
Blank cells do not match each other.
"""
def find_duplicates(df: pd.DataFrame, columns: list[str]) -> pd.DataFrame:
    """Return the rows that match another row on all the given columns."""
    # Clean the columns to compare, takingonly required columns for comparison.
    # because two blanks are not a match. so skip rows with a blank in any of required column.
    keys = df[columns].apply(clean).dropna()
    return group_matching_rows(df, keys)


def find_exact_duplicates(df: pd.DataFrame) -> pd.DataFrame:
    """Return the rows that match another row on every column, exactly as typed."""
    # "Excel row" is added by the app and always differs, so it is left out too.
    # errors="ignore": a sheet does not have to contain every column in the ignore list.
    keys = df.drop(columns=["Excel row", *EXACT_MATCH_IGNORE], errors="ignore")

    # Skip completely empty rows. In the other rows two blanks count as the same value,
    # because an exact copy has the same cells empty. fillna("") makes the blanks comparable.
    keys = keys.dropna(how="all").fillna("")
    return group_matching_rows(df, keys)


def group_matching_rows(df: pd.DataFrame, keys: pd.DataFrame) -> pd.DataFrame:
    """Return the rows of df whose values in keys appear more than once, with a group number."""
    # Keep every row whose values appear more than once. skipping uniques
    keys = keys[keys.duplicated(keep=False)]

    # Take the original rows from df, only for the indexes still present in keys.
    result = df.loc[keys.index]

    # Give rows with the same key the same group number, starting at 1.
    # groups are in the order they appear in the sheet, instead of alphabetically.
    result.insert(0, "Group", keys.groupby(list(keys.columns), sort=False).ngroup() + 1)

    
    # returning and keeping the rows within a group in the same order as in the sheet.
    return result.sort_values("Group", kind="stable")
