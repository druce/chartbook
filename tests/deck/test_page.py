import asyncio
import re
from datetime import date

import choreographer
import plotly.graph_objects as go
import pandas as pd
import pytest
from plotly.offline import get_plotlyjs

from chartbook_deck import charts, page
from chartbook_deck.commentary import Commentary


def slide(n, title="Core PCE inflation", takeaway="Core PCE is 3.4%"):
    return page.Slide(
        id=f"s{n}", section="Inflation", title=title, takeaway=takeaway,
        stats=[("Latest", "3.4%")], figures=[go.Figure(go.Scatter(y=[1, 2]))],
    )


@pytest.fixture
def html():
    return page.render([slide(1), slide(2), slide(3)], date(2026, 12, 26))


def test_deck_is_offline_and_navigable(html):
    ours = html.replace(get_plotlyjs(), "")  # the embedded library mentions its own CDN in a string
    assert len(ours) < len(html), "Plotly must be embedded"
    assert not re.search(r"""(src|href)=["']?(https?:)?//|@import|url\(""", ours)
    assert html.count("<section") == 3 and "ArrowRight" in html


def test_text_cannot_break_out_of_the_page():
    fig = go.Figure(go.Scatter(y=[1], name="</script><b>x"))
    s = slide(1, takeaway="S&P <500>")
    s.figures = [fig]
    html = page.render([s], date(2026, 12, 26))
    assert "S&amp;P &lt;500&gt;" in html
    assert "</script><b>x" not in html


def test_export_writes_one_png_per_figure(tmp_path):
    figs = {"a": go.Figure(go.Scatter(y=[1, 2])), "b": go.Figure(go.Bar(y=[1, 2]))}
    paths = page.export_images(figs, tmp_path)
    assert sorted(p.name for p in paths) == ["a.png", "b.png"]
    assert all(p.read_bytes()[:4] == b"\x89PNG" for p in paths)


def test_dated_charts_export(tmp_path):
    # Kaleido cannot serialize pandas Timestamps, and write_images hides the error
    s = pd.Series([1.0, 2.0, 3.0], index=pd.date_range("2026-01-01", periods=3, freq="MS"))
    fig = charts.build("T", charts.Panel({"A": s}, "line", "percent"), source="S", asof="Mar 2026")
    assert page.export_images({"dated": fig}, tmp_path)[0].exists()


def test_missing_image_is_an_error_even_if_an_old_one_exists(tmp_path, monkeypatch):
    (tmp_path / "a.png").write_bytes(b"from last month")
    monkeypatch.setattr(page.pio, "write_images", lambda *a, **k: None)
    with pytest.raises(RuntimeError, match="a.png"):
        page.export_images({"a": go.Figure()}, tmp_path)


def test_no_half_working_print_layout(html):
    # charts on hidden slides have no size, so a print layout of the whole deck came out unreadable
    ours = html.replace(get_plotlyjs(), "")
    assert "@media print" not in ours and "beforeprint" not in ours


def test_one_accent_on_every_page(html):
    ours = html.replace(get_plotlyjs(), "")
    assert re.findall(r"--accent:\s*([^;}\"]+)", ours) == ["#257de0"]


def test_charts_refit_when_the_window_is_resized(tmp_path):
    path = tmp_path / "deck.html"
    path.write_text(page.render([slide(1)], date(2026, 12, 26)))
    sizes = "(()=>{const p=document.querySelector('section.on .plot');return [p.offsetWidth,p.querySelector('svg').clientWidth]})()"

    async def widths():
        async with choreographer.Browser(headless=True) as browser:
            tab = await browser.create_tab(path.as_uri())
            for width, height in ((800, 600), (1280, 720)):
                await tab.send_command("Emulation.setDeviceMetricsOverride", dict(width=width, height=height, deviceScaleFactor=1, mobile=False))
                await asyncio.sleep(2)
            return (await tab.send_command("Runtime.evaluate", dict(expression=sizes, returnByValue=True)))["result"]["result"]["value"]

    box, drawn = asyncio.run(widths())
    assert box > 900 and abs(box - drawn) <= 1


def test_navigation_and_links_use_slide_ids():
    title = page.Slide("section-prices", "prices", "Prices", "", kind="title", text=Commentary("Prices rose", [("Core rose", "s1"), ("No slide", None)], "claude", "Dec 26, 2026"),
                       links=[("Core PCE", "s1")])
    one = slide(1)
    one.section = "prices"
    html = page.render([title, one], date(2026, 12, 26), {"prices": ("Prices and pay", "Prices")}).replace(get_plotlyjs(), "")
    nav = re.search(r"<nav.*?</nav>", html, re.S)[0]
    assert 'href="#section-prices"' in nav and ">Prices<" in nav and "Prices and pay" in html
    assert html.count('href="#s1"') == 2 and "Written by Claude from data to Dec 26, 2026" in html


def test_commentary_markup_is_shown_as_text():
    title = page.Slide("t", "x", "T", "", kind="title", text=Commentary("<b>Up</b>", [("<i>x</i>", None)], "computed", "Dec 26, 2026"))
    html = page.render([title], date(2026, 12, 26))
    assert "&lt;b&gt;Up" in html and "&lt;i&gt;x" in html and "Computed from the data" in html
