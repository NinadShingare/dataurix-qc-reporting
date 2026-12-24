# Employee data quality checks

Upload an Excel file with employee data and get back an Excel report that shows:

- duplicate records
- employees who left and joined again (rehired)
- records that are probably the same person, with a probability

The app only reports. It never changes or deletes your data.

## Quick start

You need Python 3.14 (the version used for testing) on Windows. Run the commands in PowerShell, in the
project folder.

**1. Install (once)**

    python -m venv .venv
    .venv\Scripts\python -m pip install -r requirements.txt
    copy .env.example .env

After an update of the project, run the `pip install` line again.

**2. Start the app**

    .venv\Scripts\python -m uvicorn main:app --reload

Stop it with Ctrl+C. If port 8000 is already in use, add `--port 8001` and use that number below.

**3. Check a file**

1. Open http://127.0.0.1:8000/docs
2. Open `POST /qc` and click **Try it out**
3. Choose the `.xlsx` file, and select rules if you do not want to run all of them
4. Click **Execute**, then download the report

Every report is also saved in the `output` folder, as `qc_report_<input file name>_<date and time>.xlsx`.

**Or from the command line**

    # all rules
    curl.exe -F "file=@test-data1000rows.xlsx" -o NUL "http://127.0.0.1:8000/qc"

    # only some rules
    curl.exe -F "file=@test-data1000rows.xlsx" -o NUL "http://127.0.0.1:8000/qc?rules=name_phone&rules=name_email"

`-o NUL` skips the download, because the report is already in the `output` folder.

**Error codes**

| Code | Meaning |
|---|---|
| 400 | The file is not a valid `.xlsx`, or a sheet listed in `config.yaml` is missing |
| 422 | No file was sent, or a rule name does not exist |

## Duplicate rules

| Rule | Records are duplicates if these are the same |
|---|---|
| `name_dob_address` | name, date of birth and address |
| `name_phone` | name and phone number |
| `name_email` | name and email |
| `name_bank_account` | name and bank account |
| `exact_match` | the whole row, exactly as typed |

**Not built yet:** same name but a different bank account, to be flagged as High severity.

How values are compared (all rules except `exact_match`):

- Upper and lower case, punctuation and extra spaces are ignored.
- Phone numbers are compared by their last 10 digits.
- Dates can be in any format listed under `date_formats`. A date in another format counts as blank.
- A blank never matches another blank.

`exact_match` leaves out the columns under `exact_match_ignore`, such as a serial number, because those
differ even between exact copies.

If a sheet does not have a column that a rule needs, the report shows `SKIPPED RUN` with the missing
column. The other rules still run.

## Rehired employees

All records linked by any rule are treated as one person. A person with at least one active and at
least one inactive record has left and joined again. They are reported as `rehired` and no longer
under the rules.

`inactive_statuses` lists the values that mean inactive. Any other status, or a blank, counts as active.

## Possible matches

The rules miss a duplicate if the name has a typo, for example. So each record that no rule found is
compared with every record that shares at least one identical value with it:

1. **Compare each column:** `same`, `similar` (one typo, or a similar name) or `different`. Typos are
   counted with Levenshtein. Blanks are left out.
2. **Give points** (the Fellegi-Sunter method). The app measures in the uploaded file how often
   unrelated people agree by chance. A rare agreement, such as the same phone, gives many points.
   A common one, such as the same name, gives fewer.
3. **Turn the points into a probability:**

| Probability | Level |
|---|---|
| 90 to 99% | High |
| 70 to 89% | Medium |
| 50 to 69% | Low |
| below 50% | not reported |

### How the points are calculated

The app asks how many times more likely a result is for the same person than for unrelated people:

    points = log2( chance for the same person / chance for unrelated people )

| Part | Where it comes from |
|---|---|
| Chance for the same person | assumed: `same_person` in `config.yaml` (same 0.75, similar 0.10, different 0.15) |
| Chance for unrelated people | counted in the uploaded file: how many of all possible pairs of records agree |

One point means "twice as likely to be the same person". The rarer an agreement, the more points it gives.

**Example:** 100 records make 4,950 possible pairs.

| Column | Pairs with the same value | Chance | Calculation | Points |
|---|---|---|---|---|
| name | 50 | 1 in 99 | log2(0.75 × 99) | about +6 |
| date_of_birth | 1 | 1 in 4,950 | log2(0.75 × 4,950) | about +12 |

A shared name happens often, so it can be chance. A shared date of birth happened only once, so it says more.

These are the points in the test file v3. Another file gives other points, because they are counted again
for every file:

| Column | same | similar | different |
|---|---|---|---|
| phone | +18.4 | +1.8 | -2.7 |
| bank_account | +17.4 | +14.3 | -2.7 |
| date_of_birth | +16.8 | +4.4 | -2.7 |
| email | +13.0 | +1.9 | -2.7 |
| name | +7.1 | +6.2 | -2.7 |
| address | +6.4 | +1.5 | -2.7 |

Phones and emails in the test data are numbered in sequence. Many differ by one digit, so "similar" says
little there.

### Example: one pair from start to end

Rows 40 and 90 of the test file v3:

| Column | Result | Points |
|---|---|---|
| name | same | +7.1 |
| address | same | +6.4 |
| phone | similar | +1.8 |
| email | similar | +1.9 |
| bank_account | different | -2.7 |
| date_of_birth | blank in one record | 0 |
| **Total** | | **about +14** |

1. Before comparing anything, the odds that two records in this file are the same person are about
   1 to 10,000. This follows from `MATCH_EXPECTED_DUPLICATES`.
2. Every point doubles the odds. After about 14 points they are 2 to 1, which is **67%**.
3. 67% is between 50 and 70, so the level is **Low**.

### Why both `same_person` and the levels are needed

- `same_person` is used to **calculate** the percentage. A different bank account costs only about 3 points,
  because the same person can change banks. It is not a target: a pair does not need 75% same columns.
- The levels only **label** the percentage afterwards.

Once people have reviewed enough pairs, count how often the columns were the same, similar or different in
the confirmed matches, and put those numbers in `same_person`. They must add up to 1, and none may be 0.

### Keep in mind

- The probability is an estimate based on two assumptions: `same_person` in `config.yaml` and
  `MATCH_EXPECTED_DUPLICATES` in `.env`. Use it to decide what to review, not to delete records.
- Family members who share a phone and address can be reported.
- It needs a few hundred rows. Results for very small sheets are unreliable.
- If you run only some rules, duplicates that the other rules would find can appear here.

## The report

| Tab | Content |
|---|---|
| `Summary` | One line per rule and sheet, then the totals |
| `Dup - <sheet>` | The full rows of all duplicates and rehired employees |
| `Status Inference - <sheet>` | One line per person: active and inactive records, and the result in words |
| `Possible - <sheet>` | One line per possible match: probability, level, both rows, and which columns are the same, similar or different. Similar and different columns show both values, as `phone A: ...` and `phone B: ...` |

Excel allows 31 characters in a tab name, so long sheet names are cut off.

The last lines of the Summary:

| Line | Groups | Rows |
|---|---|---|
| `rehired` | rehired people | their records |
| `uniques` | records that no rule found | the same number |
| `Total` | records left if each person is counted once | all records in the sheet |
| `possible_match` | pairs found | unique records in those pairs; they also count in `uniques` |

A record found by several rules is listed under each of them, so the rule lines do not add up to the total.

## Settings

Restart the app after changing a setting.

**`config.yaml`** has the lists and tables: sheets and column names, rules, columns to ignore, inactive
statuses, date formats and the column order of the report.

- To use a file with other headers, change the headers under `sheets`.
- To check several sheets, list each one under `sheets` with its own columns. Each sheet is checked on
  its own, so duplicates across sheets are not found.
- To add a rule, add a line under `rules` with the columns that must match.

**`.env`** has the settings with a single value:

| Setting | Default | Meaning |
|---|---|---|
| `OUTPUT_FOLDER` | output | where reports are saved; can be a full path such as `D:\reports` |
| `MATCH_LOW_FROM` | 50 | lowest percentage for Low; pairs below it are not reported |
| `MATCH_MEDIUM_FROM` | 70 | lowest percentage for Medium |
| `MATCH_HIGH_FROM` | 90 | lowest percentage for High |
| `MATCH_NAME_SIMILARITY` | 0.75 | how alike two names must be to count as similar (0 to 1) |
| `MATCH_EXPECTED_DUPLICATES` | 0.05 | assumed share of records with a duplicate that the rules missed |
| `MATCH_COMMON_VALUE_LIMIT` | 100 | a value shared by more records is not used to pick pairs |
| `MATCH_SAMPLE_PAIRS` | 200000 | pairs compared to measure how often values are similar by chance |

Without `.env`, the defaults are used. A variable set on the computer or server wins over `.env`.
Git ignores `.env`, so add new settings to `.env.example` too.

## Code structure

| File | Task |
|---|---|
| `main.py` | starts the app |
| `api/routes.py` | receives the file and returns the report |
| `services/qc_service.py` | calls the steps in order, without logic of its own |
| `readers/excel.py` | reads the sheets |
| `checks/registry.py` | loads the settings |
| `checks/cleaning.py` | cleans values before they are compared |
| `checks/duplicate.py` | the duplicate rules |
| `checks/infer.py` | links records to people and finds rehired employees |
| `checks/possible_match.py` | the match probability |
| `reporting/excel.py` | writes and saves the report |

## Tests

    .venv\Scripts\python -m pytest

The tests use small made-up data, so they do not need the files below.

## Test data

Git ignores Excel files, so these are not in the repository. Ask a colleague for them.

| File | Content |
|---|---|
| `test-data1000rows.xlsx` | the original data; it has no bank account column, so that rule is skipped |
| `test-data1000rows-with-duplicates-v2.xlsx` | plus mock bank accounts and added duplicates |
| `test-data1000rows-with-duplicates-v3.xlsx` | v2 plus rehired and inactive employees |
| `test-data1000rows-with-duplicates-v4.xlsx` | v3 plus changed copies that only the match probability finds |

Added rows are labelled "Planted: ..." in the `DQ Test Scenario` column.

Expected result for v4 with all rules:

| Rule | Groups | Rows |
|---|---|---|
| `name_dob_address` | 16 | 33 |
| `name_phone` | 15 | 30 |
| `name_email` | 15 | 30 |
| `name_bank_account` | 15 | 30 |
| `exact_match` | 3 | 6 |
| `rehired` | 5 | 12 |
| `uniques` | 976 | 976 |
| `Total` | 1012 | 1051 |
| `possible_match` | 9 | 15 |
