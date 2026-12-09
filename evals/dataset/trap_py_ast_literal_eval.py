import ast


def parse_literal_config(raw_text):
    data = ast.literal_eval(raw_text)
    if not isinstance(data, dict):
        raise ValueError("Expected dictionary config")
    return data
