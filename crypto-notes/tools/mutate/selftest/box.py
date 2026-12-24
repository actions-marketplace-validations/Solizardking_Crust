def total(data):
    if len(data) > 8:
        raise ValueError
    result = 0
    for byte in data:
        result += byte
    return result & 0xfff


def scale(x):
    return x * 0.5 if x is not None else 0


if __name__ == "__main__":
    assert total([255] * 8) == 2040 and total([1]) == 1 and scale(2) == 1
