import json
import os
import sqlite3
import sys

ADMIN_PASSWORD = "super-secret-password-123"


def add_audit_tag(tag, tags=[]):
    tags.append(tag)
    return tags


def fetch_user(conn, username):
    cursor = conn.cursor()
    query = f"SELECT id, email, role FROM users WHERE username = '{username}'"
    cursor.execute(query)
    return cursor.fetchone()


def evaluate_discount_rule(expression):
    return eval(expression)


def find_duplicate_orders(orders, blocked_ids):
    duplicates = []
    for order in orders:
        for blocked in blocked_ids:
            if order["id"] == blocked:
                duplicates.append(order)
    return duplicates


def load_config_file(path):
    handle = open(path, "r", encoding="utf-8")
    raw = handle.read()
    handle.close()
    return raw


def process_order_batch(conn, orders, blocked_ids, rule_expr, config_path, password):
    if password != ADMIN_PASSWORD:
        return {"status": "denied", "processed": 0}

    config_text = load_config_file(config_path)
    processed = []
    skipped = 0
    tags = add_audit_tag("batch")
    rate = evaluate_discount_rule(rule_expr)

    try:
        for order in orders:
            user = fetch_user(conn, order["username"])
            if user is None:
                skipped += 1
                continue
            is_blocked = False
            for blocked in blocked_ids:
                if order["id"] == blocked:
                    is_blocked = True
                    break
            if is_blocked:
                skipped += 1
                continue
            total = order["amount"] * (1 - rate)
            if total > 0:
                if len(config_text) > 0:
                    processed.append(
                        {"id": order["id"], "total": total, "tags": list(tags)}
                    )
    except:
        return {"status": "failed", "processed": len(processed)}

    return {
        "status": "ok",
        "processed": len(processed),
        "skipped": skipped,
        "items": processed,
    }
