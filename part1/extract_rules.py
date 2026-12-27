"""Step 4: extract the rules from the procedures with the model, only if there are none yet.

The model gets the full procedures. Regular code checks its answer: is every section covered,
and does every query work. A rule that is wrong is reported to a person, and not used.
"""

import os
import re
from pathlib import Path

import pandas as pd
from dotenv import load_dotenv
from google import genai
from pydantic import ValidationError

from check_rows import (
    EXCEPTION_TYPES,
    FIELDS,
    NO_VALUE,
    THRESHOLD,
    fill_explanation,
    parse_query,
    run_query,
)
from read_input import read_all_procedures
from rule_prompt import INSTRUCTIONS, Extraction, build_input

MODEL = "gemini-helium"
ENV_FILE = Path(__file__).resolve().parent.parent / ".env"

# Extraction happens once, so accuracy matters here more than speed.
THINKING_LEVEL = "high"

# Every rule is tried on invented rows before it is used. In this one all is fine.
GOOD_ROW = {
    "source": "both",
    "order_number": "1",
    "item_code": "TST-100",
    "order_date": pd.Timestamp("2026-01-01"),
    "supplier_code": "S01",
    "supplier_approved": "קיים",
    "item_description": "פריט בדיקה",
    "ordered_quantity": 1000.0,
    "unit_price": 1.0,
    "received_quantity": 1000.0,
    "receipt_date": pd.Timestamp("2026-01-02"),
    "receipt_numbers": "GR1",
    "receipt_copies": 1.0,
    "today": pd.Timestamp("2026-01-03"),
}
# Rows that break the rules. {**A, "x": 1} copies A and replaces the value of x.
# The first two were ordered and received, and break many rules at once. One is not enough,
# because some exceptions are opposites: shortage and excess, or late and too early.
# The others are one for each remaining value of source, because a row can hold only one.
BAD_ROWS = [
    {
        **GOOD_ROW,
        "supplier_approved": "לא קיים",
        "unit_price": 99000.0,
        "received_quantity": 1.0,
        "receipt_date": pd.Timestamp("2036-01-01"),
        "receipt_copies": 9.0,
    },
    {**GOOD_ROW, "received_quantity": 99000.0, "receipt_date": pd.Timestamp("2016-01-01")},
    {**GOOD_ROW, "source": "orders_only", "today": pd.Timestamp("2056-01-01")},
    {**GOOD_ROW, "source": "item_not_ordered"},
    {**GOOD_ROW, "source": "order_not_found"},
]


class ToolError(Exception):
    """A technical problem, with a Hebrew message for the user. main.py shows it and stops."""


def explain_error(error):
    """Turn a technical error from Google's library into a short message.
    Input: the error. Output: a Hebrew text that says what happened and what to do."""
    # Without a status number the request did not reach Google, usually for lack of internet.
    status = getattr(error, "status_code", None)
    if status is None:
        return f"הפנייה ל-Google נכשלה ({type(error).__name__}). בדקו את החיבור לאינטרנט ונסו שוב."
    if status == 429:
        return "המכסה החינמית של Google נגמרה כרגע. נסו שוב בעוד דקה. אם זה חוזר, זו כנראה המכסה היומית."
    if status in (400, 401, 403):
        return f"Google דחתה את הבקשה (שגיאה {status}). בדקו שהמפתח בקובץ .env נכון."
    return f"השירות של Google לא זמין כרגע (שגיאה {status}). נסו שוב בעוד כמה דקות."


def ask_for_rules(model_input):
    """Send one request to the model.
    Input: model_input, the text of the request. Output: an Extraction (see rule_prompt.py).
    Error: ToolError if there is no key, no connection or no valid answer."""
    load_dotenv(ENV_FILE)
    if not os.getenv("GEMINI_API_KEY"):
        raise ToolError("חסר מפתח. כתבו אותו בקובץ .env, בשורה שמתחילה ב-GEMINI_API_KEY=")
    try:
        # The client must be kept in a variable, or the connection closes too early.
        client = genai.Client(api_key=os.getenv("GEMINI_API_KEY"))
        reply = client.interactions.create(
            model=MODEL,
            system_instruction=INSTRUCTIONS,
            input=model_input,
            # The model must answer in the structure of Extraction, and not in free text.
            response_format={
                "type": "text",
                "mime_type": "application/json",
                "schema": Extraction.model_json_schema(),
            },
            generation_config={"thinking_level": THINKING_LEVEL},
            store=False,
        )
    # The library does not publish its error types for this call, so every error is caught.
    except Exception as error:
        raise ToolError(explain_error(error)) from error

    try:
        return Extraction.model_validate_json(reply.output_text)
    except ValidationError as error:
        raise ToolError("התשובה מהמודל הגיעה במבנה לא תקין. הריצו שוב.") from error


def convert_threshold(text):
    """Turn the threshold that the model wrote into a number, if possible.
    Input: text. Output: "30" -> 30, a word stays a word, and an empty text -> None."""
    text = text.strip()
    if text in ("", "-"):
        return None
    try:
        number = float(text)
    except ValueError:
        return text  # a word, such as "קיים"
    # 30.0 is written as 30, so that it looks natural in the rules sheet.
    return int(number) if number.is_integer() else number


def list_sections(procedures_text):
    """List all the sections that really exist in the procedures.
    Input: the text of the procedures. Output: a list of pairs, such as ("WH-04", "3.1")."""
    sections = []
    procedure = None
    for line in procedures_text.splitlines():
        # The first line of every procedure ends with its code: "נוהל קבלת טובין WH-04".
        title = re.fullmatch(r"נוהל .* ([A-Z]+-\d+)", line.strip())
        section = re.match(r"(\d+\.\d+)\s", line.strip())
        if title:
            procedure = title.group(1)
        elif section:
            sections.append((procedure, section.group(1)))
    return sections


def validate_rule(rule):
    """Check one rule that the model wrote, and try its query on the invented rows.
    Input: a rule dictionary (see check_rows.py).
    Output: None if the rule is valid, or a Hebrew text that says what is wrong."""
    try:
        # Check that the query and the explanation are safe and use only existing fields.
        for text in [rule["query"], *re.findall(r"\{(.*?)\}", rule["explanation"])]:
            parse_query(text)
        if rule["exception_type"] not in EXCEPTION_TYPES:
            return f'סוג החריגה "{rule["exception_type"]}" לא נמצא ברשימה'
        if not {rule["order_value"], rule["receipt_value"]} <= {*FIELDS, NO_VALUE}:
            return "שדה להצגה לא קיים בטבלה"
        # A number written inside the query would ignore changes made in the rules sheet.
        if rule["threshold"] is not None and THRESHOLD not in rule["query"]:
            return "לחוק יש ערך סף, אבל השאילתה לא משתמשת בו"

        # "is not True" also catches a query that returns a number instead of True / False.
        if run_query(rule["query"], GOOD_ROW, rule["threshold"]) is not True:
            return "השאילתה לא מאשרת שורה תקינה"
        if all(run_query(rule["query"], row, rule["threshold"]) for row in BAD_ROWS):
            return "השאילתה לא מוצאת חריגה באף שורת בדיקה"
        fill_explanation(rule, GOOD_ROW)
    except ValueError as error:
        return str(error)  # written by parse_query
    except (TypeError, ZeroDivisionError) as error:
        # TypeError: for example, comparing a text with a number.
        return f"השאילתה נכשלה: {error}"
    return None


def build_rules(extraction):
    """Turn the model's rules into dictionaries, and give each one an id.
    Input: an Extraction. Output: a list of rules. The id is the procedure and the section, such as
    "WH-04-3.1". A second rule from the same section gets "-2" at the end."""
    rules, counts = [], {}
    for item in extraction.rules:
        base = f"{item.procedure}-{item.section}"
        counts[base] = counts.get(base, 0) + 1
        rule = item.model_dump()  # the fields of the object, as a dictionary
        rule["id"] = base if counts[base] == 1 else f"{base}-{counts[base]}"
        rule["threshold"] = convert_threshold(item.threshold)
        rules.append(rule)
    return rules


def check_extraction(extraction, procedures_text):
    """Check the whole answer: does every section have a decision, and is every rule valid.
    Input: an Extraction; the text of the procedures.
    Output: (valid_rules, problems). A problem is a pair: the id, and what is wrong."""
    sections = list_sections(procedures_text)
    decided = {(item.procedure, item.section) for item in extraction.sections}
    marked = {(item.procedure, item.section) for item in extraction.sections if item.is_rule}
    written = {(rule.procedure, rule.section) for rule in extraction.rules}

    problems = []
    for section in sections:
        if section not in decided:
            problems.append(("-".join(section), "לא התקבלה החלטה על הסעיף"))
        elif section in marked - written:
            problems.append(("-".join(section), "הסעיף סומן ככלל, אבל לא נכתב לו כלל"))

    valid_rules = []
    for rule in build_rules(extraction):
        exists = (rule["procedure"], rule["section"]) in sections
        problem = validate_rule(rule) if exists else "הסעיף לא קיים בנהלים"
        if problem:
            # The rejected rule itself is shown too, so that it can be examined without a new request.
            problems.append((rule["id"], f"{problem}. השאילתה: {rule['query']}. הסף: {rule['threshold']}"))
        else:
            valid_rules.append(rule)
    return valid_rules, problems


def extract_rules(procedures_folder):
    """Run the whole extraction.
    Input: the folder of the procedures. Output: (rules, problems, answer): the valid rules, what could not
    be analyzed, and the full answer of the model, with its decision about every section.
    Error: ToolError if the model gave no valid rule. ValueError if the folder has no procedures."""
    text = read_all_procedures(procedures_folder)
    extraction = ask_for_rules(build_input(text))
    rules, problems = check_extraction(extraction, text)

    if not rules:
        raise ToolError("המודל לא החזיר אף חוק תקין. הריצו שוב.")
    return rules, problems, extraction.model_dump()
