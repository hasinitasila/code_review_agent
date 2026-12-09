def append_item(item, items=[]):
    items.append(item)
    return items


def parse_int(raw_value):
    try:
        return int(raw_value)
    except:
        return 0
