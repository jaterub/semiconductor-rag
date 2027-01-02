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
