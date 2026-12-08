def find_common_ids(primary: list[int], secondary: list[int]) -> list[int]:
    matches: list[int] = []
    for item in primary:
        for candidate in secondary:
            if item == candidate and item not in matches:
                matches.append(item)
    return matches
