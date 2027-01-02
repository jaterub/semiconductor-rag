"""Check the figures of an answer: each one is in a quote, or the code can calculate it from the quotes."""

import re
from math import isclose

NUMBER = re.compile(r"(?:(?<=[^\w.,])|^)\d+(?:[.,]\d+)*")
OPERATIONS = {
    "share": lambda a, b: a / b * 100,
    "change": lambda a, b: (a / b - 1) * 100,
    "sum": lambda a, b: a + b,
    "difference": lambda a, b: a - b,
}


def readings(number):
    """Return the possible [(value, decimals)]: 193.737 and 193,737 change meaning with the language."""
    found = []
    if re.fullmatch(r"\d+|\d{1,3}([.,]\d{3})+", number):
        found.append((float(re.sub(r"[.,]", "", number)), 0))
    marks = re.findall(r"[.,]", number)
    if len(marks) == 1 or len(set(marks)) == 2:
        last = max(number.rfind("."), number.rfind(","))
        whole, decimals = number[:last], number[last + 1:]
        found.append((float(re.sub(r"[.,]", "", whole) + "." + decimals), len(decimals)))
    return found


def values(text):
    return [value for number in NUMBER.findall(text) for value, _ in readings(number)]


def contains(pool, value):
    return any(isclose(value, other) for other in pool)


def unsupported(text, quotes, calculations=(), context=""):
    """Return the figures of the text without proof. Years can also come from the context: question, passage, date."""
    pool, results = values(" ".join(quotes)), []
    for item in calculations:
        a, b = item["a"], item["b"]
        if contains(pool, a) and contains(pool, b) and (b or item["operation"] in ("sum", "difference")):
            calculate = OPERATIONS[item["operation"]]
            result = calculate(a, b)
            results.append(abs(result))
            pool.append(result)
    years = set(re.findall(r"\b(?:19|20)\d\d\b", context))

    def proven(number):
        return number in years or any(
            contains(pool, value) or any(abs(value - result) <= 0.5 * 10**-decimals + 1e-9 for result in results)
            for value, decimals in readings(number)
        )

    return [number for number in NUMBER.findall(text) if not proven(number)]
