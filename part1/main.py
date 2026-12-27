"""Part 1: compare purchase orders with warehouse receipts. Run: python part1/main.py

The first run extracts the rules from the procedures with the model. The next runs use the
rules and thresholds in results.xlsx, without the model.
"""

import sys ## Allows finishing the program with a message.
from pathlib import Path ##  Working with file paths

import pandas as pd

## Bringing in functions from our files
from check_rows import NO_VALUE, check_table
from extract_rules import ToolError, extract_rules
from merge import add_rule_fields, build_merged_table
from read_input import normalize_orders, normalize_receipts, read_orders_file, read_receipts_file
from results_file import NOT_CHECKED, has_rules, load_rules, save_rules, write_results

# The project folder is two levels above this file, so the script works from any folder.
PROJECT_DIR = Path(__file__).resolve().parent.parent
INPUT_DIR = PROJECT_DIR / "assignment_materials (2)"
RESULTS_PATH = PROJECT_DIR / "results.xlsx"
QUERIES_PATH = PROJECT_DIR / "rule_queries.json"


def load_merged_table(input_dir):
    """Read, normalize and merge the input files.
    Input: input_dir, the folder with orders.xlsx and warehouse_receipts.csv.
    Output: the merged table, with the fields that the rules need."""
    orders, suppliers = read_orders_file(input_dir / "orders.xlsx")
    receipts = read_receipts_file(input_dir / "warehouse_receipts.csv")

    merged = build_merged_table(normalize_orders(orders), suppliers, normalize_receipts(receipts))
    # normalize() removes the time of day, so that only whole days are counted.
    return add_rule_fields(merged, pd.Timestamp.today().normalize())


def check_file_is_closed(path):
    """Check at the start that results.xlsx is not open in Excel, so no model call is wasted.
    Input: the path of the file. Output: nothing. Error: PermissionError if it is open."""
    if path.exists():
        # "r+b" opens the file for writing without changing it.
        with open(path, "r+b"):
            pass


def get_rules():
    """Return the rules. If there are none yet, extract them with the model and save them first.
    Input: nothing. Output: (rules, problems), always loaded from the saved files."""
    if not has_rules(RESULTS_PATH):
        print("מחלץ את החוקים מהנהלים. זה יכול לקחת כמה דקות...")
        save_rules(RESULTS_PATH, QUERIES_PATH, *extract_rules(INPUT_DIR / "procedures"))
    return load_rules(RESULTS_PATH, QUERIES_PATH)


def main():
    """Run all the steps in order, write the results and print a short summary.
    Input and output: nothing. An error that the user can fix ends the run with a Hebrew message."""
    try:
        check_file_is_closed(RESULTS_PATH)
        merged = load_merged_table(INPUT_DIR)
        rules, problems = get_rules()
    # Problems the user can fix get a short message instead of a technical traceback.
    except FileNotFoundError as error:
        # Python's own message is in English, so we write one from the path of the missing file.
        missing_file = Path(error.filename)
        sys.exit(f"שגיאה: הקובץ {missing_file.name} לא נמצא בתיקייה {missing_file.parent.name}")
    except PermissionError:
        sys.exit(f"שגיאה: הקובץ {RESULTS_PATH.name} פתוח. סגרו אותו והריצו שוב")
    except (ValueError, ToolError) as error:
        # The message was already written where the problem was found.
        sys.exit(f"שגיאה: {error}")

    exceptions = check_table(merged, rules)
    # Rules that could not be analyzed are listed at the end of the results sheet.
    not_checked = [
        [NO_VALUE, NO_VALUE, NOT_CHECKED, NO_VALUE, NO_VALUE, rule_id, f"הכלל לא ניתן לניתוח: {problem}"]
        for rule_id, problem in problems
    ]
    write_results(RESULTS_PATH, exceptions, not_checked)

    print(f"שורות שנבדקו: {len(merged)}, לפי {len(rules)} חוקים")
    print(f"חריגות: {len(exceptions)}")
    print(f"חוקים שלא נבדקו: {len(not_checked)}")
    print(f"התוצאות נשמרו בקובץ {RESULTS_PATH.name}")


# Runs only when this file is started directly, and not when another file imports it.
if __name__ == "__main__":
    main()
