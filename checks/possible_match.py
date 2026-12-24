"""Find unique records that are probably the same person as another record.

The method is Fellegi-Sunter, the standard one for probabilistic matching. Every column gives a
pair of records points, and rare agreements give more points: few unrelated people share a phone
number, but many share a name. The total is then turned into a probability.
"""
import math

import numpy as np
import pandas as pd
from rapidfuzz.distance import OSA  # Levenshtein, but two swapped neighbouring letters are one typo

from checks.cleaning import clean
from checks.registry import POSSIBLE_MATCH as SETTINGS

LEVELS = ["same", "similar", "different"]


def find_possible_matches(df: pd.DataFrame, results: list[dict]) -> dict:
    """Compare each record that no rule found with all records. Returns one row per likely pair.

    "records" in the result is the number of unique records with at least one possible match.
    """
    columns = [c for c in SETTINGS["columns"] if c in df.columns]
    if not columns:
        return skipped(f"no columns: {', '.join(SETTINGS['columns'])}")
    if all(result["rows"] is None for result in results):
        return skipped("no rule could run")

    flagged = {row for result in results if result["rows"] is not None for row in result["rows"].index}
    uniques = df.index[~df.index.isin(flagged)]
    keys = pd.DataFrame({c: as_text(clean(df[c])) for c in columns})

    pairs = pick_pairs(keys, uniques)
    levels = pd.DataFrame({c: compare(keys[c], pairs["a"], pairs["b"]) for c in columns})

    # The points depend on how often unrelated people agree. Likely matches are not unrelated, and
    # would make a shared phone look less rare than it is. So calculate, leave out one record of
    # each likely pair, and calculate again. In tests, results hardly changed after 3 rounds.
    unrelated = uniques
    for _ in range(3):
        points = sum(
            levels[c].map(points_per_level(keys.loc[unrelated, c])).fillna(0)  # blank: no points
            for c in columns
        )
        percent = points.map(lambda total: to_percent(total, len(df)))
        likely = percent >= SETTINGS["medium_from"]  # Low is too uncertain to leave records out
        unrelated = uniques[~uniques.isin(pairs.loc[likely, "b"])]

    reported = percent >= SETTINGS["low_from"]
    pairs, levels, percent = pairs[reported], levels[reported], percent[reported]
    return {
        "rule": "possible_match",
        "status": "Possible matches found" if len(pairs) else "Passed",
        "rows": describe_pairs(df, pairs, levels, percent),
        "records": len(set(uniques) & {*pairs["a"], *pairs["b"]}),
    }


def skipped(reason: str) -> dict:
    return {"rule": "possible_match", "status": f"SKIPPED RUN, {reason}", "rows": None}


def as_text(column: pd.Series) -> pd.Series:
    """Dates become text, e.g. '1990-04-03', so that typos in them can be counted. Blanks become ''."""
    if pd.api.types.is_datetime64_any_dtype(column):
        column = column.dt.strftime("%Y-%m-%d")
    return column.astype("string").fillna("").astype(object)


def pick_pairs(keys: pd.DataFrame, uniques: pd.Index) -> pd.DataFrame:
    """Pairs with at least one identical value. "a" is a unique record, "b" is any other record.

    Comparing every record with every other one would take far too long for large sheets.
    """
    found = []
    for column in keys:
        values = keys.loc[keys[column] != "", column]  # blanks never match each other
        # A value that very many records share says little, and would create millions of pairs.
        values = values[values.map(values.value_counts()) <= SETTINGS["common_value_limit"]]
        every = pd.DataFrame({"value": values, "b": values.index})
        unique = every[every["b"].isin(uniques)].rename(columns={"b": "a"})
        found.append(unique.merge(every, on="value")[["a", "b"]])
    pairs = pd.concat(found).drop_duplicates()

    # Two unique records find each other, so keep only one of the two pairs. This also drops
    # the pairs of a record with itself.
    keep = (pairs["a"] < pairs["b"]) | ~pairs["b"].isin(uniques)
    return pairs[keep].sort_values(["a", "b"], ignore_index=True)


def compare(column: pd.Series, a, b) -> list[str | None]:
    """The level of each pair in one column: same, similar, different, or None if one is blank."""
    is_similar = similar_name if column.name == "name" else one_typo
    levels = []
    for x, y in zip(column.loc[a], column.loc[b]):
        if not x or not y:
            levels.append(None)
        elif x == y:
            levels.append("same")
        else:
            levels.append("similar" if is_similar(x, y) else "different")
    return levels


def one_typo(x: str, y: str) -> bool:
    """One character added, missing or changed, or two neighbouring characters swapped."""
    return OSA.distance(x, y, score_cutoff=1) <= 1


def similar_name(x: str, y: str) -> bool:
    """'divya rao' is similar to 'divya roa' and, with the words in another order, to 'rao divya'."""
    limit = SETTINGS["name_similarity"]
    if OSA.normalized_similarity(x, y) >= limit:
        return True
    return OSA.normalized_similarity(" ".join(sorted(x.split())), " ".join(sorted(y.split()))) >= limit


def points_per_level(column: pd.Series) -> dict[str, float]:
    """How many points a column gives if its values are the same, similar or different.

    points = log2(chance for the same person / chance for unrelated people)

    - Chance for the same person: assumed, "same_person" in config.yaml (0.75 / 0.10 / 0.15).
    - Chance for unrelated people: counted in the uploaded file by chance_agreement().

    One point means "twice as likely to be the same person", so rare agreements give more points.
    Example with 100 records, which make 4,950 pairs:
    - 50 pairs have the same name:          log2(0.75 / (50 / 4950)) = about +6
    - 1 pair has the same date of birth:    log2(0.75 / (1 / 4950))  = about +12
    - nearly all pairs differ in the name:  log2(0.15 / 0.99)        = about -3
    """
    chance = chance_agreement(column)
    return {level: math.log2(SETTINGS["same_person"][level] / chance[level]) for level in LEVELS}


def chance_agreement(column: pd.Series) -> dict[str, float]:
    """How often two unrelated records are the same, similar or different in this column.

    This is a share of all possible pairs. Example: 100 records make 100 * 99 / 2 = 4,950 pairs.
    If 50 of those pairs have the same name, the chance of "same" is 50 / 4950, or 1 in 99.

    The column should hold records of different people only, as far as known.
    """
    column = column[column != ""]
    count = len(column)
    all_pairs = max(count * (count - 1) // 2, 1)

    # A value that appears n times makes n * (n - 1) / 2 identical pairs.
    repeats = column.value_counts()
    same = (repeats * (repeats - 1) / 2).sum()

    # Similar values have to be compared one by one, so use a sample if there are many pairs.
    # The fixed seed (0) picks the same sample every time, so a file always gives the same result.
    size = SETTINGS["sample_pairs"]
    if all_pairs <= size:
        a, b = np.triu_indices(count, k=1)  # every pair once
    else:
        a, b = np.random.default_rng(0).integers(0, count, (2, size))
        a, b = a[a != b], b[a != b]
    similar = compare(column, column.index[a], column.index[b]).count("similar")

    # At least 1 pair each, because a chance of 0 would give endless points.
    same = max(same, 1) / all_pairs
    similar = max(similar, 1) / max(len(a), 1)
    return {"same": same, "similar": similar, "different": max(1 - same - similar, 1 / all_pairs)}


def to_percent(points: float, records: int) -> int:
    """Turn the total points of a pair into a probability from 0 to 99%.

    Example with 1,045 records: before comparing anything, the odds that two records are the same
    person are about 1 to 10,000. Every point doubles the odds. 14.4 points make them about 2 to 1,
    which is 67%. The levels High, Medium and Low are only labels for this percentage.
    """
    # The chance that two records picked at random are the same person, before comparing them.
    start = min(2 * SETTINGS["expected_duplicates"] / max(records - 1, 1), 0.5)
    odds = start / (1 - start) * 2**points
    return min(round(100 * odds / (1 + odds)), 99)  # never 100%, because it stays an estimate


def level_name(percent: int) -> str:
    """High, Medium or Low. The limits are in .env."""
    if percent >= SETTINGS["high_from"]:
        return "High"
    if percent >= SETTINGS["medium_from"]:
        return "Medium"
    return "Low"


def describe_pairs(
    df: pd.DataFrame, pairs: pd.DataFrame, levels: pd.DataFrame, percent: pd.Series
) -> pd.DataFrame:
    """The report lines: who the two records are, and why they may be the same person."""
    lines = pd.DataFrame({
        "Probability %": percent,
        "Level": [level_name(p) for p in percent],
    }, index=pairs.index)
    for header, column in [("Row", "Excel row"), ("Name", "name"), ("Status", "status")]:
        if column in df.columns:
            lines[f"{header} A"] = df.loc[pairs["a"], column].to_numpy()
            lines[f"{header} B"] = df.loc[pairs["b"], column].to_numpy()

    # Same: only the column names. Similar and Different: also both values, so that a reviewer
    # can compare them without looking up the rows.
    found = levels.to_dict("records")  # one dictionary per pair: column -> level
    a_rows = df.loc[pairs["a"], levels.columns].to_dict("records")  # the values as typed in the file
    b_rows = df.loc[pairs["b"], levels.columns].to_dict("records")
    lines["Same"] = [", ".join(c for c in row if row[c] == "same") for row in found]
    for level in ["similar", "different"]:
        lines[level.capitalize()] = [
            "\n".join(f"{c} A: {a[c]}\n{c} B: {b[c]}" for c in row if row[c] == level)
            for row, a, b in zip(found, a_rows, b_rows)
        ]
    return lines.sort_values("Probability %", ascending=False, kind="stable", ignore_index=True)
