"""Step 5: check every row against every rule, with regular code and without the model.

A rule is a dictionary:
    id, threshold   - as in the rules sheet (threshold is None if there is none)
    query           - a short Python expression that is True when the row is fine
    exception_type  - one of EXCEPTION_TYPES
    order_value, receipt_value - the fields to show in the two value columns, or "-"
    explanation     - text with fields or calculations inside { }
"""

import ast
import re

import pandas as pd

NO_VALUE = "-"

# The fields that a query may use. The model gets this list with the possible values, because
# it cannot see the table.
FIELDS = {
    "source": (
        'היכן נמצאה השורה: "both" הוזמן והתקבל, "orders_only" הוזמן ולא התקבל, '
        '"item_not_ordered" התקבל, וההזמנה קיימת, אבל הפריט לא מופיע בה, '
        '"order_not_found" התקבל, ומספר ההזמנה לא קיים בקובץ ההזמנות'
    ),
    "order_number": "מספר הזמנה",
    "item_code": "קוד פריט",
    "order_date": "תאריך הזמנה",
    "supplier_code": "קוד ספק",
    "supplier_approved": 'האם הספק ברשימת הספקים המאושרים: "קיים" או "לא קיים"',
    "item_description": "תיאור הפריט",
    "ordered_quantity": "כמות שהוזמנה",
    "unit_price": "מחיר יחידה מוסכם, בשקלים",
    "received_quantity": "כמות שהתקבלה (סך כל המשלוחים)",
    "receipt_date": "תאריך קבלה (של המשלוח האחרון)",
    "receipt_numbers": "מספרי תעודות הקבלה",
    "receipt_copies": "כמה פעמים אותה תעודת קבלה מופיעה בקובץ",
    "today": "התאריך של היום",
}

# A closed list, so that the results can be filtered. A rule that fits none gets the last one.
EXCEPTION_TYPES = [
    "הזמנה לא קיימת",
    "פריט שלא הוזמן",
    "ספק לא מאושר",
    "חוסר בכמות",
    "עודף בכמות",
    "איחור באספקה",
    "הזמנה שלא סופקה",
    "קבלה לפני הזמנה",
    "תעודה כפולה",
    "אחר",
]

THRESHOLD = "threshold"

# The only parts a query may have: names, fixed values, + - * /, comparisons, and / or / not.
# The query was written by a model, so a function call, for example, is not allowed.
ALLOWED_NODES = (
    ast.Expression, ast.Name, ast.Load, ast.Constant,
    ast.BinOp, ast.Add, ast.Sub, ast.Mult, ast.Div,
    ast.UnaryOp, ast.USub, ast.Not, ast.BoolOp, ast.And, ast.Or,
    ast.Compare, ast.Eq, ast.NotEq, ast.Lt, ast.LtE, ast.Gt, ast.GtE,
)


def parse_query(query):
    """Check that a query is safe, before it is run.
    Input: the text of the query. Output: the query as a tree of parts, ready to run.
    Error: ValueError if it is not valid, or uses something that is not allowed."""
    try:
        # mode="eval" accepts one expression, and not commands such as import.
        tree = ast.parse(query.strip(), mode="eval")
    except SyntaxError:
        raise ValueError("הביטוי אינו תקין")

    for node in ast.walk(tree):
        if not isinstance(node, ALLOWED_NODES):
            raise ValueError("יש שימוש בפעולה שאינה מותרת")
        if isinstance(node, ast.Name) and node.id not in FIELDS and node.id != THRESHOLD:
            raise ValueError(f'השדה "{node.id}" לא קיים בטבלה')
    return tree


def get_fields(query):
    """Find which table fields a query uses.
    Input: the text of the query. Output: a set of field names."""
    names = {node.id for node in ast.walk(parse_query(query)) if isinstance(node, ast.Name)}
    return names - {THRESHOLD}


def to_query_value(value):
    """Prepare one cell for a query.
    Input: the value of the cell. Output: a day number if it is a date, so that subtracting two dates
    gives days, and any other value as it is."""
    if isinstance(value, pd.Timestamp):
        return value.toordinal()
    return value


def run_query(query, row, threshold):
    """Calculate a query for one row.
    Input: query, the text; row, a dictionary; threshold, the value from the rules sheet.
    Output: True / False for a rule, or a number for a calculation in an explanation."""
    values = {name: to_query_value(row[name]) for name in FIELDS}
    values[THRESHOLD] = threshold
    code = compile(parse_query(query), "query", "eval")
    # eval runs text as code. It is safe here because parse_query allowed only calculations.
    # Emptying __builtins__ also removes Python's own functions, such as open.
    return eval(code, {"__builtins__": {}}, values)


def check_rule(rule, row):
    """Check one rule on one row.
    Input: a rule; a row. Output: True if the row is an exception.
    The input files have no empty cells, so a field is empty only when the row was found in one
    file. Then a rule about that field, such as lateness of an item not received, does not apply."""
    if any(pd.isna(row[field]) for field in get_fields(rule["query"])):
        return False
    # Every query is True when the row is fine, so False means an exception.
    return not run_query(rule["query"], row, rule["threshold"])


def format_value(value):
    """Write a value for the reader.
    Input: any value. Output: text: 20.0 -> "20", a date -> "DD/MM/YYYY", and empty -> "-"."""
    if pd.isna(value):
        return NO_VALUE
    if isinstance(value, pd.Timestamp):
        return value.strftime("%d/%m/%Y")
    if isinstance(value, float):
        return f"{value:g}"  # g removes a zero after the decimal point
    return str(value)


def fill_explanation(rule, row):
    """Replace every { } in the explanation of a rule with its value for this row.
    Input: a rule; a row. Output: the full text: "הסף: {threshold}" -> "הסף: 30"."""

    def get_text(match):
        content = match.group(1).strip()
        # A single field is shown as it is, so that a date stays a date.
        if content in FIELDS:
            return format_value(row[content])
        return format_value(run_query(content, row, rule["threshold"]))

    # \{(.*?)\} finds each { } and keeps what is inside it.
    return re.sub(r"\{(.*?)\}", get_text, rule["explanation"])


def get_cell(field, row):
    """Get the value for one of the two value columns in the results.
    Input: a field name or "-"; a row. Output: the value, or "-" if there is nothing to show."""
    if field == NO_VALUE or pd.isna(row[field]):
        return NO_VALUE
    return row[field]


def check_row(row, rules):
    """Check one row against all the rules.
    Input: a row; the rules. Output: a list of exceptions, each one a row for the results sheet in
    the order of RESULTS_HEADERS. Every exception gets its own row, to allow filtering."""
    order, item = format_value(row["order_number"]), format_value(row["item_code"])
    exceptions = []
    for rule in rules:
        if check_rule(rule, row):
            exceptions.append([
                order,
                item,
                rule["exception_type"],
                get_cell(rule["order_value"], row),
                get_cell(rule["receipt_value"], row),
                rule["id"],
                fill_explanation(rule, row),
            ])

    return exceptions


def check_table(merged, rules):
    """Check all the rows against all the rules.
    Input: the merged table; the rules. Output: a list of exceptions, as rows for the results sheet."""
    exceptions = []
    # to_dict("records") turns the table into a list with one dictionary per row.
    for row in merged.to_dict("records"):
        exceptions += check_row(row, rules)
    return exceptions
