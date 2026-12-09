import os


def match_pairs(left, right):
    matches = []
    for x in left:
        for y in right:
            if x == y:
                matches.append((x, y))
    return matches


def is_active(flag):
    if flag == True:
        return "yes"
    return "no"
