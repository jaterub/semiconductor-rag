"""Check the figures, dates and names with digits of an answer against its quotes and passages.

Reports are written in English and answers can be in Spanish, so the same text changes meaning: 193.737 is a thousand
times bigger in Spanish, and a billion is "mil millones", not "billón". Every figure is read in its language first.
"""

import re
import unicodedata
from collections import namedtuple

Figure = namedtuple("Figure", "raw number precision scale percent money")
SCALES = {
    "mil millones": 1e9, "millardo": 1e9, "millardos": 1e9, "billon": 1e12, "billones": 1e12, "millon": 1e6,
    "millones": 1e6, "mil": 1e3, "thousand": 1e3, "million": 1e6, "billion": 1e9, "trillion": 1e12, "bn": 1e9,
    "m": 1e6, "k": 1e3,
}
MONTHS = {
    name: number
    for names in ("enero febrero marzo abril mayo junio julio agosto septiembre octubre noviembre diciembre",
                  "january february march april may june july august september october november december",
                  "jan feb mar apr may jun jul aug sep oct nov dec")
    for number, name in enumerate(names.split(), 1)
}
MONTH = f"({'|'.join(sorted(MONTHS, key=len, reverse=True))})"
NUMBER = r"\d+(?:[.,]\d+)*"
FIGURE = re.compile(
    rf"(?P<before>(?:us)?\$ ?|€ ?)?(?<![\w.,])(?P<number>{NUMBER})"
    r"(?: ?(?P<scale>mil millones|millardos?|billones|billon|millones|millon|mil|thousand|million|billion|trillion|bn)\b"
    r"|(?: (?=[mk] ?(?:us|\$|€|eur)))?(?P<letter>[mk])\b)?(?P<percent> ?%)?(?P<after> ?(?:de )?(?:us\$|\$|€|usd\b|eur\b|dolares|dollars|euros))?")
LABEL = re.compile(r"(?:fy ?)?(?:19|20)\d\d[ -]?[qt][1-4]|[qth][1-4]|[1-4][qth]|\d+\.?(?:o|a|er)|\d+(?:st|nd|rd|th)")
OPERATIONS = {
    "share": lambda a, b: a / b * 100,
    "change": lambda a, b: (a / b - 1) * 100,
    "sum": lambda a, b: a + b,
    "difference": lambda a, b: a - b,
}


def simple(text):
    """Lower case, without accents, with one kind of space and dash, and % instead of its name."""
    text = re.sub("[\u2010-\u2015\u2212]", "-", text)
    text = "".join(c for c in unicodedata.normalize("NFKD", text) if not unicodedata.combining(c)).lower()
    return re.sub(r"\b(?:por ciento|percent|per cent)\b", "%", " ".join(text.split()))


def language(text):
    words = re.findall(r"[a-z]+", simple(text))
    english = sum(word in ("the", "of", "and", "in", "was", "is", "to", "from") for word in words)
    spanish = sum(word in ("el", "la", "los", "las", "de", "en", "un", "una", "y", "del") for word in words)
    return "en" if english > spanish else "es"


def read(number, lang):
    """'193.737' -> (193737, 0) in Spanish and (193.737, 3) in English."""
    marks = re.findall(r"[.,]", number)
    last = re.split(r"[.,]", number)[-1]
    if not marks:
        return float(number), 0
    thousands = "." if lang == "es" else ","
    one = len(set(marks)) == 1
    if one and (len(marks) > 1 or (len(last) == 3 and marks[0] == thousands and number[0] != "0")):
        return float(re.sub(r"[.,]", "", number)), 0
    return float(re.sub(r"[.,]", "", number[:-len(last)]) + "." + last), len(last)


def figures(text, lang):
    """Return every figure. In '12 y 22 %' the first one takes the unit of the second."""
    found, next_start = [], None
    for match in reversed(list(FIGURE.finditer(text))):
        value, decimals = read(match["number"], lang)
        scale = SCALES.get(match["scale"] or match["letter"])
        percent, money = bool(match["percent"]), bool(match["before"] or match["after"])
        between = text[match.end():next_start] if found else ""
        if found and not (scale or percent) and re.fullmatch(r" ?(?:-|,|y|e|o|a|and|or|to) ?(?:el |un |the )?", between):
            scale, percent = found[-1].scale, found[-1].percent
        found.append(Figure(match.group().strip(), value, 0.5 * 10**-decimals, scale, percent, money))
        next_start = match.start()
    return found[::-1]


def near(figure, value, factor=1):
    """Same value, or a correct rounding of it when the figure has at least two digits."""
    gap = abs(figure.number * factor - value)
    rounded = figure.number >= 10 or figure.precision < 0.5
    return gap <= 1e-9 * abs(value) or (rounded and gap < figure.precision * factor * (1 - 1e-9))


def amount(quote):
    """Value of a figure of a report. The tables of these reports are in millions."""
    table = quote.money or (quote.number >= 1000 and not 1900 <= quote.number <= 2100)
    return quote.number * (quote.scale or (1e6 if table else 1))


def proves(quote, figure):
    """True if the figure of the quote is the figure of the answer, with its unit."""
    if figure.percent or quote.percent:
        return figure.percent and (quote.percent or not (quote.scale or quote.money)) and near(figure, quote.number)
    if figure.scale:
        return (quote.scale is not None or amount(quote) >= 1e6) and near(figure, amount(quote), figure.scale)
    if figure.money or figure.number >= 1e6:
        small = quote.scale is None and figure.number < 1000 and near(figure, quote.number)
        return small or near(figure, amount(quote))
    return quote.scale is None and near(figure, quote.number)


def calculate(quotes, item):
    """Return the results of a calculation between two figures of the quotes with the same kind of unit."""
    def sources(number):
        return [q for q in quotes if number in (q.number, amount(q), amount(q) / 1e6)]

    results = []
    for a in sources(item["a"]):
        for b in sources(item["b"]):
            first, second = (a.number, b.number) if a.percent else (amount(a), amount(b))
            ratio = item["operation"] in ("share", "change")
            if a.percent != b.percent or (ratio and not second):
                continue
            value = abs(OPERATIONS[item["operation"]](first, second))
            if ratio or a.percent:
                results.append(Figure("", value, 0, None, True, False))
            else:
                scale = a.scale or (1e6 if amount(a) != a.number else None)
                results.append(Figure("", value / (scale or 1), 0, scale, False, a.money))
    return results


def dates(text, lang):
    """Return ([(raw, year, month, day)], the text without them)."""
    found = []

    def take(pattern, order):
        nonlocal text

        def keep(match):
            part = dict(zip(order, match.groups(), strict=True))
            month = MONTHS.get(part["m"]) or int(part["m"])
            day, year = (int(part[key]) if part.get(key) else None for key in "dy")
            found.append((match.group(), year, month, day))
            return " ; "

        text = re.sub(pattern, keep, text)

    take(r"\b(\d{4})-(\d\d)-(\d\d)\b", "ymd")
    take(r"\b(\d{1,2})[/.-](\d{1,2})[/.-](\d{4})\b", "dmy" if lang == "es" else "mdy")
    take(rf"\b(\d{{1,2}})(?: de)? {MONTH}\b\.?(?:,? (?:del? )?(\d{{4}})\b)?", "dmy")
    take(rf"\b{MONTH}\b\.? (\d{{1,2}})(?:st|nd|rd|th)?\b(?:,? (\d{{4}})\b)?", "mdy")
    take(rf"\b{MONTH}\b\.?(?: del?)? (\d{{4}})\b", "my")
    return found, text


def same_date(date, known):
    return any(date[2] == k[2] and (date[1] in (None, k[1])) and (date[3] in (None, k[3])) for k in known)


def unsupported(answer, quotes, calculations=(), context="", question=""):
    """Return what the answer says without proof. The context is the text and the date of the cited passages."""
    lang, context, question = language(answer), simple(context), simple(question)
    text = re.sub(r"(?<![\d.,])\d{1,3}(?: \d{3})+(?![\d.,]?\d)", lambda m: m.group().replace(" ", ""), simple(answer))
    source = [figure for quote in quotes for figure in figures(simple(quote), "en")]
    for item in calculations:
        source += calculate(source, item)
    known = dates(context, "en")[0]
    found, text = dates(text, lang)
    missing = [date[0] for date in found if not same_date(date, known)]
    years = set(re.findall(r"(?:19|20)\d\d", f"{context} {question}"))

    def word(match):
        """Names such as HBM4, 5G or 10-K must be in the passages or in the question."""
        chunk = match.group()
        if not re.search(r"[a-z]", chunk) or not re.search(r"\d", chunk) or re.fullmatch(rf"{NUMBER}(?:bn|m|k)", chunk):
            return chunk
        fiscal = re.fullmatch(r"fy(?:20)?(\d\d)", chunk)
        if fiscal:
            return f"20{fiscal[1]}"
        if not LABEL.fullmatch(chunk) and not re.search(rf"(?<!\w){re.escape(chunk)}(?!\w)", f"{context} {question}"):
            missing.append(chunk)
        return ";"

    text = re.sub(r"\b((?:19|20)\d\d) ?[/-] ?(?:20)?(\d\d)\b", r"\1 ; 20\2", text)
    text = re.sub(r"\w+(?:[.,-]\w+)*", word, text)
    missing += re.findall(r"[a-z]+ ?%", text)
    for figure in figures(text, lang):
        year = re.fullmatch(r"(?:19|20)\d\d", figure.raw) and figure.raw in years
        if not year and not any(proves(quote, figure) for quote in source):
            missing.append(figure.raw)
    return missing


def mentions(text, fact):
    """True if the text says this fact, written as in the report: a date, a figure or a word."""
    lang, fact = language(text), simple(fact)
    expected = dates(fact, "en")[0]
    found, rest = dates(simple(text), lang)
    if expected:
        return any(same_date(expected[0], [date]) for date in found)
    values = figures(fact, "en")
    if values and not re.search(r"[a-z]\d", fact):
        return any(proves(values[0], figure) for figure in figures(rest, lang))
    return fact in simple(text)
