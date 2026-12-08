def compute_user_formula(expr: str) -> object:
    """Evaluate a user-supplied arithmetic formula."""
    cleaned = expr.strip()
    return eval(cleaned)
