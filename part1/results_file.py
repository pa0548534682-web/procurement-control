"""Step 6: read and write results.xlsx and rule_queries.json.

The rules sheet holds what the user sees and may change. rule_queries.json holds what only the
code needs, such as the queries. Both keep the same creation time, to show that they match.
"""

import json
from datetime import datetime

import pandas as pd
from openpyxl import Workbook, load_workbook
from openpyxl.styles import Font

RULES_SHEET = "חוקים"
RESULTS_SHEET = "תוצאות"

# The heading of the last part of the results sheet: rules that could not be used.
NOT_CHECKED = "לא נבדק"

# Shown in the rules sheet when a rule has no threshold.
NO_THRESHOLD = "-"

# These are the fields that the assignment asks for, and no others.
RULES_HEADERS = ["מזהה", "תיאור", "ערך סף", "נוהל", "סעיף"]
RESULTS_HEADERS = [
    "הזמנה",
    "פריט",
    "סוג החריגה",
    "ערך בהזמנות",
    "ערך בקבלות",
    "מזהה החוק",
    "הסבר",
]

COLUMN_WIDTH = 20


def write_headers(sheet, headers):
    """Write a bold header row, and set the sheet to be read from right to left.
    Input: a sheet; the list of headers. Output: nothing, the sheet itself is changed."""
    sheet.append(headers)
    for cell in sheet[1]:  # sheet[1] is the first row; Excel rows start at 1, not 0.
        cell.font = Font(bold=True)
        sheet.column_dimensions[cell.column_letter].width = COLUMN_WIDTH
    sheet.sheet_view.rightToLeft = True
    sheet.freeze_panes = "A2"  # Keep the headers visible while scrolling.


def create_results_file(path, rules, created):
    """Create a new results.xlsx with the rules and an empty results sheet. Replaces an old file.
    Input: path; rules; created, the creation time to write in the file. Output: nothing."""
    workbook = Workbook()
    workbook.properties.created = created
    # A new workbook starts with one empty sheet, so we rename it instead of adding one.
    rules_sheet = workbook.active
    rules_sheet.title = RULES_SHEET
    write_headers(rules_sheet, RULES_HEADERS)
    for rule in rules:
        threshold = NO_THRESHOLD if rule["threshold"] is None else rule["threshold"]
        rules_sheet.append(
            [rule["id"], rule["description"], threshold, rule["procedure"], rule["section"]]
        )
    write_headers(workbook.create_sheet(RESULTS_SHEET), RESULTS_HEADERS)
    workbook.save(path)


def write_results(path, exceptions, not_checked):
    """Replace the contents of the results sheet. The rules sheet is not touched.
    Input: path; exceptions, the rows from check_table; not_checked, a row for every rule that
    could not be used. Output: nothing."""
    workbook = load_workbook(path)
    sheet = workbook[RESULTS_SHEET]
    # Remove the results of the previous run and keep the header row.
    sheet.delete_rows(2, sheet.max_row)

    for row in exceptions:
        sheet.append(row)
    # The filter covers only the exceptions, so filtering never mixes in the part below.
    sheet.auto_filter.ref = f"A1:G{len(exceptions) + 1}"

    if not_checked:
        sheet.append([])
        sheet.append([NOT_CHECKED])
        sheet.cell(sheet.max_row, 1).font = Font(bold=True)
        for row in not_checked:
            sheet.append(row)

    # Show dates without a time of day.
    for row in sheet.iter_rows(min_row=2):
        for cell in row:
            if isinstance(cell.value, pd.Timestamp):
                cell.number_format = "DD/MM/YYYY"
    workbook.save(path)


def has_rules(results_path):
    """Check whether the rules were already extracted.
    Input: the path of results.xlsx. Output: True if it exists and has at least one rule."""
    if not results_path.exists():
        return False
    workbook = load_workbook(results_path)
    return RULES_SHEET in workbook.sheetnames and workbook[RULES_SHEET].max_row > 1


def save_rules(results_path, queries_path, rules, problems, answer):
    """Save a new extraction in a new results.xlsx and a new rule_queries.json.
    Input: the two paths, and the three outputs of extract_rules. Output: nothing."""
    # Excel keeps the creation time without fractions of a second.
    created = datetime.now().replace(microsecond=0)
    create_results_file(results_path, rules, created)
    content = {
        "created": created.isoformat(),
        "rules": rules,
        "problems": problems,
        # Kept in full, so that a rejected rule can be examined without a new request.
        "model_answer": answer,
    }
    # ensure_ascii=False keeps the Hebrew readable in the file.
    queries_path.write_text(json.dumps(content, ensure_ascii=False, indent=2), encoding="utf-8")


def read_threshold(rule, value):
    """Check the threshold that is written in the rules sheet.
    Input: the rule as it was extracted; the value from the sheet. Output: the value to use.
    Error: ValueError if a number was replaced by something that is not a number."""
    if value in (None, NO_THRESHOLD):
        value = None
    was_number = isinstance(rule["threshold"], (int, float))
    is_number = isinstance(value, (int, float))
    if was_number != is_number:
        raise ValueError(f'ערך הסף של החוק {rule["id"]} בגיליון "{RULES_SHEET}" אינו תקין: {value}')
    return value


def load_rules(results_path, queries_path):
    """Load the last extraction, with the thresholds that are now in the rules sheet.
    Input: the two paths. Output: (rules, problems). A rule that was deleted from the sheet is not
    used. A rule that was added by hand has no query, so it is returned as a problem.
    Error: ValueError if the two files are not from the same extraction."""
    workbook = load_workbook(results_path)
    created = workbook.properties.created.isoformat()
    content = json.loads(queries_path.read_text(encoding="utf-8")) if queries_path.exists() else {}
    if content.get("created") != created:
        raise ValueError(
            f"הקבצים {results_path.name} ו-{queries_path.name} לא נוצרו באותה הרצה. "
            f"כדי לחלץ את החוקים מחדש, מחקו את {results_path.name}. ספים ששונו בו יימחקו"
        )

    # Column A holds the rule id, and column C holds the threshold.
    rows = workbook[RULES_SHEET].iter_rows(min_row=2, values_only=True)
    thresholds = {row[0]: row[2] for row in rows if row[0]}

    rules = [
        {**rule, "threshold": read_threshold(rule, thresholds[rule["id"]])}
        for rule in content["rules"]
        if rule["id"] in thresholds
    ]
    known_ids = {rule["id"] for rule in content["rules"]}
    added = [(rule_id, "החוק נוסף ידנית לגיליון, ואין לו שאילתה") for rule_id in thresholds if rule_id not in known_ids]
    return rules, content["problems"] + added
