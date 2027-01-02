import pytest

from datos import passages

REPORT = """
<ix:header><p>hidden</p></ix:header>
<table><tr><td>Item 1A.</td><td>Risk Factors</td><td>12</td></tr></table>
<div><span>ITEM&#160;1A. RISK FACTORS</span></div>
<p>We depend on a few customers.</p>
<table><tr><td><div>Data Center</div></td><td><div>$</div></td><td>10</td></tr><tr><td>Gaming</td><td>2</td></tr></table>
"""


def test_sections_come_from_the_body_and_rows_stay_whole():
    cover, risks = passages.split(REPORT)
    assert cover == ("Cover", "Item 1A. Risk Factors 12")
    assert risks == ("Item 1A", "ITEM 1A. RISK FACTORS\nWe depend on a few customers.\nData Center $ 10\nGaming 2")


def test_long_text_is_split_between_paragraphs():
    html = "".join(f"<p>{'word ' * 200}{i}</p>" for i in range(3))
    texts = [text for _, text in passages.split(html)]
    assert [text.split()[-1] for text in texts] == ["0", "1", "2"]


def test_a_table_cut_in_two_repeats_its_years_and_unit():
    rows = "".join(f"<tr><td>Line {'word ' * 20}</td><td>{i},000</td></tr>" for i in range(1, 31))
    html = f"<table><tr><td>Year Ended Jan 25, 2026</td></tr><tr><td>(In millions)</td></tr>{rows}</table>"
    texts = [text for _, text in passages.split(html)]
    assert len(texts) > 1
    assert all(text.startswith("Year Ended Jan 25, 2026\n(In millions)\nLine") for text in texts)


def test_two_tables_in_a_row_do_not_share_the_header():
    first = "<table><tr><td>2026</td></tr><tr><td>Sales</td><td>1,000</td></tr></table>"
    second = f"<table><tr><td>Notes {'word ' * 299}</td><td>5</td></tr></table>"
    assert passages.split(first + second)[1][1].startswith("Notes")


@pytest.mark.parametrize("body, reason", [(b"%PDF-1.7", "PDF"), (b"PK", "not an HTML"), (b"<html><body>", None)])
def test_only_html_is_read(body, reason):
    result = passages.unsupported(body)
    assert result is None if reason is None else reason in result


def test_a_figure_lost_in_the_extraction_is_reported():
    figures = [("ventas", 215_938_000_000), ("inventario", 21_403_000_000)]
    assert passages.missing_figures(figures, [("Item 7", "Revenue $ 215,938 $ 130,497")]) == [figures[1]]


def test_images_are_counted_once():
    html = "".join("<" + f'img src="{name}">' for name in ("logo.jpg", "logo.jpg", "chart.jpg"))
    assert passages.images(html) == 2


def test_dates_with_slashes_are_part_of_the_header():
    lines = [("1/31/2021 1/30/2022", 1), ("NVIDIA Corporation $ 100.00 $ 175.98", 1)]
    assert passages.headers(lines) == {1: ["1/31/2021 1/30/2022"]}
