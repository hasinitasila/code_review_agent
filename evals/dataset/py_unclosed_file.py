def read_config_text(path: str) -> str:
    handle = open(path, "r", encoding="utf-8")
    data = handle.read()
    handle.close()
    return data
