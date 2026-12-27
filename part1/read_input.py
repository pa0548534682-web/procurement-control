"""Steps 1 and 2: read the input files, and write their values in one format.

The two systems name the same column differently ("קוד פריט" / "מקט") and write the same value
differently ("LMP-320" / "lmp320"). After this file everything has one name and one format.
If a column name or a cell format changes in a source file, this is the only place to update.
The input is assumed complete and valid. The only check of the values is for empty cells.
"""

import re

import pandas as pd
from docx import Document

ORDERS_SHEET = "הזמנות"
SUPPLIERS_SHEET = "ספקים"

# Source column name -> the name used everywhere in our code.
ORDER_COLUMNS = {
    "מספר הזמנה": "order_number",
    "תאריך הזמנה": "order_date",
    "קוד ספק": "supplier_code",
    "קוד פריט": "item_code",
    "תיאור": "item_description",
    "כמות שהוזמנה": "ordered_quantity",
    "מחיר יחידה מוסכם": "unit_price",
}

# A supplier is "approved" if its code is listed. Bank details are deliberately left out.
SUPPLIER_COLUMNS = {
    "קוד ספק": "supplier_code",
}

RECEIPT_COLUMNS = {
    "מס תעודה": "receipt_number",
    "הזמנה": "order_number",
    "מקט": "item_code",
    "התקבל": "received_quantity",
    "ת. קבלה": "receipt_date",
    "מחסן": "warehouse",
}

# Dates in the CSV are day.month.year. This is a fixed assumption: a CSV holds only text, so
# the code cannot know whether 04.10.26 means October 4 or April 10.
DATE_FORMAT = "%d.%m.%y"


def check_no_empty_cells(table, source_name):
    """Stop at the first empty cell. This is the only check of the input values.
    Input: table; source_name, the file or sheet name for the message. Output: nothing.
    Error: ValueError with the place of the cell, so that the user can fill it in."""
    # A cell that holds only spaces is empty too.
    empty = table.replace(r"^\s*$", pd.NA, regex=True).isna()
    bad_rows = empty.any(axis=1)
    if bad_rows.any():
        row = bad_rows.idxmax()  # the first True
        # +2: the first row in the file is the headers, and pandas counts from 0.
        raise ValueError(
            f'אחד או יותר מהנתונים חסרים. קובץ {source_name}, שורה {row + 2}, '
            f'עמודה "{empty.loc[row].idxmax()}". השלימו את הנתון והריצו מחדש'
        )


def select_columns(table, column_names, source_name):
    """Keep only the columns we need, and rename them to the shared names.
    Input: table; column_names, a dictionary of source name -> shared name; source_name, the file or
    sheet name for the error message. Output: a new table.
    Error: ValueError if a column is missing, or if a cell in these columns is empty."""
    # Headers sometimes carry invisible spaces at the edges, so trim them first.
    table = table.rename(columns=lambda name: str(name).strip())

    missing = [name for name in column_names if name not in table.columns]
    if missing:
        raise ValueError(f"בקובץ {source_name} חסרות העמודות: {', '.join(missing)}")

    table = table[list(column_names)]
    check_no_empty_cells(table, source_name)
    return table.rename(columns=column_names)


def read_orders_file(path):
    """Read the orders workbook.
    Input: the path of orders.xlsx. Output: two tables, (orders, suppliers).
    Error: ValueError if a sheet or a column is missing, or if a cell is empty."""
    # sheet_name=None reads all sheets into a dictionary: {sheet name: table}.
    sheets = pd.read_excel(path, sheet_name=None)

    if ORDERS_SHEET not in sheets or SUPPLIERS_SHEET not in sheets:
        raise ValueError(
            f'בקובץ {path.name} חסר גיליון. נדרשים שניהם: "{ORDERS_SHEET}" ו"{SUPPLIERS_SHEET}"'
        )

    orders = select_columns(
        sheets[ORDERS_SHEET], ORDER_COLUMNS, f"{path.name}, גיליון {ORDERS_SHEET}"
    )
    suppliers = select_columns(
        sheets[SUPPLIERS_SHEET], SUPPLIER_COLUMNS, f"{path.name}, גיליון {SUPPLIERS_SHEET}"
    )
    return orders, suppliers


def read_receipts_file(path):
    """Read the warehouse receipts.
    Input: the path of warehouse_receipts.csv. Output: a table in which all values are still text.
    Error: ValueError if a column is missing, or if a cell is empty."""
    # skip_blank_lines=False keeps the row numbers the same as in the file.
    # dtype=str keeps the text as written. Otherwise pandas guesses types, and may turn an
    # order number into a decimal number.
    receipts = pd.read_csv(path, dtype=str, skip_blank_lines=False)
    return select_columns(receipts, RECEIPT_COLUMNS, path.name)


def normalize_order_number(value):
    """Remove the "PO-" prefix, which only the orders file uses.
    Input: one cell. Output: the number as text ("PO-26104" -> "26104")."""
    return str(value).strip().removeprefix("PO-")


def normalize_item_code(value):
    """Write an item code in upper case, with a hyphen between the letters and the digits.
    Input: one cell. Output: the code ("lmp320" -> "LMP-320")."""
    code = str(value).strip().upper()
    # ([A-Z]+) is the letters and (\d+) the digits; \1-\2 writes them with a hyphen between.
    return re.sub(r"^([A-Z]+)(\d+)$", r"\1-\2", code)


def normalize_date(column):
    """Convert dates to one type, so that they can be compared and days can be counted.
    Input: a whole column. Real Excel dates stay as they are, and text is read by DATE_FORMAT.
    Output: a column of real dates. Error: ValueError if a value is not a date in this format."""
    return pd.to_datetime(column, format=DATE_FORMAT)


def normalize_quantity(column):
    """Convert quantities to numbers.
    Input: a whole column. Output: a column of numbers. Error: ValueError if a value is not a number."""
    return pd.to_numeric(column)


def normalize_orders(orders):
    """Normalize the order number, date, item code and quantity in the orders table.
    Input: the orders table. Output: a new table; the input is not changed."""
    # assign replaces the given columns in a copy; map runs a function on every cell.
    return orders.assign(
        order_number=orders["order_number"].map(normalize_order_number),
        order_date=normalize_date(orders["order_date"]),
        item_code=orders["item_code"].map(normalize_item_code),
        ordered_quantity=normalize_quantity(orders["ordered_quantity"]),
    )


def normalize_receipts(receipts):
    """Normalize the order number, item code, quantity and date in the receipts table.
    Input: the receipts table. Output: a new table; the input is not changed."""
    return receipts.assign(
        order_number=receipts["order_number"].map(normalize_order_number),
        item_code=receipts["item_code"].map(normalize_item_code),
        received_quantity=normalize_quantity(receipts["received_quantity"]),
        receipt_date=normalize_date(receipts["receipt_date"]),
    )


def read_document(path):
    """Read one Word file.
    Input: the path of a .docx file. Output: all its text, one paragraph per line."""
    return "\n".join(paragraph.text for paragraph in Document(path).paragraphs)


def read_all_procedures(folder):
    """Read all the procedures in a folder.
    Input: the folder path. Output: one text, with an empty line between procedures.
    Error: ValueError if there are none, so that the model never gets an empty text."""
    # "~$..." is a temporary file that Word keeps while a document is open.
    paths = sorted(path for path in folder.glob("*.docx") if not path.name.startswith("~$"))
    if not paths:
        raise ValueError(f"לא נמצאו נהלים בתיקייה {folder}")

    return "\n\n".join(read_document(path) for path in paths)
