def append_tag(tag: str, tags: list[str] = []) -> list[str]:
    cleaned = tag.strip().lower()
    if cleaned and cleaned not in tags:
        tags.append(cleaned)
    return tags
