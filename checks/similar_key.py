"""Find possible duplicates by comparing one short string per record.

The string is a few characters of each column, joined together. Example: name "Divya Rao",
date of birth "1990-04-03" and phone "9800004567" become "divy" + "19900403" + "4567".

Two records are a possible duplicate if their whole strings are alike enough (Levenshtein: the
share of characters that stay the same). One changed phone number only lowers the score a little.
"""
import numpy as np
import pandas as pd
from rapidfuzz import process
from rapidfuzz.distance import Levenshtein

from checks.cleaning import clean
from checks.registry import SIMILAR_KEY as SETTINGS

CHUNK = 500  # strings compared with their group in one go, to limit the memory used


def run_key_check(df: pd.DataFrame, found: pd.Index, rules: list[str] | None = None) -> dict | None:
    """Compare the records that no rule found with all records. None if this check was not chosen.

    found: the rows that the other rules already reported.
    "records" in the result is the number of not yet reported records with a possible duplicate.
    """
    if rules and "similar_key" not in rules:
        return None

    keys, left_out = make_keys(df)
    if keys.shape[1] < SETTINGS["min_filled"] or not keys.columns.intersection(SETTINGS["compare_if_same"]).size:
        status = f"SKIPPED RUN, needs {SETTINGS['min_filled']} columns with varying values, one of them " \
                 f"from: {', '.join(SETTINGS['compare_if_same'])}"
        return {"status": status, "rows": None, "records": None, "left_out": left_out}

    pairs = find_pairs(keys)
    pairs = pairs[~(pairs["a"].isin(found) & pairs["b"].isin(found))]  # both already reported
    rows = describe_pairs(df, keys, pairs)
    records = pd.Index(pairs["a"]).union(pairs["b"]).difference(found)
    status = "Possible duplicates found" if len(pairs) else "Passed"
    return {"status": status, "rows": rows, "records": len(records), "left_out": left_out}


def make_keys(df: pd.DataFrame) -> tuple[pd.DataFrame, list[str]]:
    """One column per piece of the string, and the names of the columns that were left out."""
    keys, left_out = pd.DataFrame(index=df.index), []
    for column, length in SETTINGS["columns"].items():
        if column not in df.columns:
            continue
        # Clean first, then keep only letters and digits: 1990-04-03 -> 19900403
        text = clean(df[column]).astype("string").str.replace(r"[\W_]", "", regex=True)
        piece = text.str[:length] if length > 0 else text.str[length:]  # negative: from the end
        if hardly_varies(piece):
            left_out.append(column)
        else:
            keys[column] = piece
    return keys, left_out


def hardly_varies(piece: pd.Series) -> bool:
    """True if more than half of the records have the same piece, such as "demo" for DEMO-EMP-0001.

    Such a piece says nothing about who the person is. Sheets with only a few records are not
    checked, because there a duplicate can already fill half of the sheet.
    """
    counts = piece.value_counts()  # leaves out blanks
    return counts.sum() >= 20 and counts.iloc[0] > counts.sum() / 2


def join_pieces(keys: pd.DataFrame, separator: str = "") -> pd.Series:
    """The pieces of each record as one string. A blank adds nothing."""
    first, *others = [keys[column].fillna("") for column in keys.columns]
    return first.str.cat(others, sep=separator)


def find_pairs(keys: pd.DataFrame) -> pd.DataFrame:
    """All pairs of rows (a, b) whose strings are alike enough, with their score from 0 to 1.

    Comparing every row with every other row would take a day for a million rows. So only rows
    with the same piece in at least one of the compare_if_same columns are compared.
    """
    # With only a few filled pieces, different people can look alike, so leave those records out.
    keys = keys[keys.notna().sum(axis=1) >= SETTINGS["min_filled"]]
    strings = join_pieces(keys).to_numpy(object)
    limit = SETTINGS["min_similarity"] / 100

    found = [np.empty((0, 3))]
    for column in keys.columns.intersection(SETTINGS["compare_if_same"]):
        for rows in keys.groupby(column).indices.values():  # leaves out blanks
            for start in range(0, len(rows) - 1, CHUNK):
                # Rows before start were already compared with these ones.
                left, right = rows[start:start + CHUNK], rows[start:]
                scores = process.cdist(
                    strings[left], strings[right], dtype=np.float64,
                    scorer=Levenshtein.normalized_similarity, score_cutoff=limit,  # below it: 0
                )
                a, b = np.nonzero(np.triu(scores, k=1))  # each pair once, no row with itself
                found.append(np.column_stack([left[a], right[b], scores[a, b]]))

    pairs = pd.DataFrame(np.concatenate(found), columns=["a", "b", "score"])
    pairs = pairs.drop_duplicates(["a", "b"]).sort_values(["a", "b"])  # found through two columns
    for side in "ab":
        pairs[side] = keys.index[pairs[side].astype(int)]  # position -> row label
    return pairs


def describe_pairs(df: pd.DataFrame, keys: pd.DataFrame, pairs: pd.DataFrame) -> pd.DataFrame:
    """One line per pair: how alike they are, who the two records are, and both strings."""
    pairs = pairs.sort_values("score", ascending=False, kind="stable")
    key_a, key_b = (keys.loc[pairs[side]].reset_index(drop=True) for side in "ab")
    same = (key_a == key_b).fillna(False).to_numpy(bool)

    table = pd.DataFrame({
        "Alike %": (pairs["score"] * 100).round().astype(int).to_numpy(),
        "Same": [", ".join(keys.columns[line]) for line in same],
    })
    # Rows A and B, then the same columns for both records next to each other.
    shown = {"Row": "Excel row", "Name": "name", "Employee ID": "employee_id", "Status": "status"}
    for header, column in shown.items():
        if column in df.columns:
            table[f"{header} A"] = df.loc[pairs["a"], column].to_numpy()
            table[f"{header} B"] = df.loc[pairs["b"], column].to_numpy()
    # The | only makes the strings easier to read. They are compared without it.
    table["String A"], table["String B"] = join_pieces(key_a, "|"), join_pieces(key_b, "|")
    return table
