"""Step 3: combine orders, receipts and suppliers into one table in memory.

There is one row for every order + item. It shows what was ordered next to what was received,
so the rules can be checked one row at a time.
"""

import pandas as pd

# An order can hold several items, so a row is identified by both columns together.
KEY = ["order_number", "item_code"]

APPROVED = "קיים"
NOT_APPROVED = "לא קיים"


def remove_duplicate_receipts(receipts):
    """Keep identical receipt rows once, and remember how many times each one appeared.
    Input: the receipts. Output: the receipts without duplicates, plus a "receipt_copies" column
    (1 = appeared once). Partial deliveries have different receipt numbers, so they all stay."""
    # Identical rows fall into one group, and size() counts them.
    return receipts.groupby(list(receipts.columns)).size().reset_index(name="receipt_copies")


def summarize_receipts(receipts):
    """Combine all the deliveries of the same item in the same order: 18 + 2 units -> 20 units.
    Input: receipts without duplicates. Output: one row per order + item, with the total quantity,
    the last date, the receipt numbers and the highest number of copies of one receipt."""
    return receipts.groupby(KEY, as_index=False).agg(
        received_quantity=("received_quantity", "sum"),
        # Lateness is measured by the last delivery, when the order was completed.
        receipt_date=("receipt_date", "max"),
        receipt_numbers=("receipt_number", ", ".join),
        receipt_copies=("receipt_copies", "max"),
    )


def add_supplier_status(orders, suppliers):
    """Check whether the supplier of every order is in the suppliers list.
    Input: the orders and suppliers tables. Output: the orders, plus a "supplier_approved" column
    ("קיים" or "לא קיים")."""
    # A supplier listed twice would duplicate its orders in the join, so keep one of each.
    approved = suppliers.drop_duplicates().assign(supplier_approved=APPROVED)

    # A left join keeps every order. An order with no matching supplier gets an empty value.
    orders = orders.merge(approved, on="supplier_code", how="left")
    orders["supplier_approved"] = orders["supplier_approved"].fillna(NOT_APPROVED)
    return orders


def add_rule_fields(merged, today):
    """Add what the rules need and the join cannot give.
    Input: the merged table; today, the date of this run. Output: the table with two changes:
    source - goods that match no order line are split in two: "item_not_ordered" stays when the
    order is known, and "order_not_found" is written when the order number is not in the orders.
    today - a new column with the same date in every row, to count days until now."""
    known_orders = merged.loc[merged["source"] != "item_not_ordered", "order_number"]
    unknown = ~merged["order_number"].isin(known_orders)  # ~ means "not"
    # mask replaces the value only in the rows where the condition is True.
    return merged.assign(source=merged["source"].mask(unknown, "order_not_found"), today=today)


def build_merged_table(orders, suppliers, receipts):
    """Run the whole merge step.
    Input: normalized orders, suppliers, normalized receipts.
    Output: a row for every order + item found in either file. The "source" column says where:
    both, orders_only (nothing was received) or item_not_ordered (received without an order line)."""
    orders = add_supplier_status(orders, suppliers)
    receipts = summarize_receipts(remove_duplicate_receipts(receipts))

    # An outer join keeps unmatched rows from both sides: these are exactly what we look for.
    # indicator adds a column that tells which side each row came from.
    merged = orders.merge(receipts, on=KEY, how="outer", indicator="source")

    # Replace the generic names that pandas gives with names that are clear here.
    merged["source"] = merged["source"].astype(str).replace(
        {"left_only": "orders_only", "right_only": "item_not_ordered"}
    )
    return merged
