"""
Test hồi quy cho `build_pages.py`.

Bối cảnh lỗi (12/2026): trang GitHub Pages hiện banner đỏ
    "This page contains the following errors:
     error on line 1 at column 247: Unexpected token inside entity"

Nguyên nhân: `main()` cũ dùng

    re.sub(r"<title>.*?</title>", f"<title>{PAGE_TITLE}</title>", html, count=1)

trên TOÀN BỘ file. Chart do plotly sinh ra không có <title> trong <head>, nhưng
plotly.min.js nhúng sẵn chuỗi SVG logo:

    " <title>plotly-logomark</title>", " <g id='symbol'>", ...

Regex cũ ghi đè đúng <title> nằm trong SVG đó bằng
"Market Breadth: VN-Index & MA Ratio Analysis (...)" — `&` trần làm hỏng XML của
SVG, nên trình duyệt báo lỗi ở cột 247 (đúng vị trí `<title>` trong chuỗi SVG).

Các test dưới đây khoá lại: tiêu đề chỉ được ghi trong <head>, luôn được escape,
và SVG logo của plotly phải còn nguyên.
"""
import os
import re
import sys

import pytest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

build_pages = pytest.importorskip("build_pages")

LOGO_TITLE = '" <title>plotly-logomark</title>", " <g id=\'symbol\'>",'


def _plotly_like_html():
    """HTML tối giản mô phỏng output của plotly: KHÔNG có <title> trong <head>."""
    return (
        "<html>\n"
        '<head><meta charset="utf-8" /></head>\n'
        "<body>\n"
        "    <div><script type=\"text/javascript\">"
        "window.PlotlyConfig = {MathJaxConfig: 'local'};</script>\n"
        "        <script type=\"text/javascript\">var logo={"
        "svg:[\"<svg xmlns='http://www.w3.org/2000/svg' viewBox='0 0 132 132'>\","
        + LOGO_TITLE
        + '"  <rect class=\'cls-0\' x=\'0\' y=\'0\' />",'
        '"</svg>"]};</script></div>\n'
        "</body>\n"
        "</html>\n"
    )


def test_title_only_written_into_head():
    html = build_pages.set_page_title(_plotly_like_html(), build_pages.PAGE_TITLE)

    head = html[html.index("<head"):html.index("</head>")]
    assert re.search(r"<title>[^<]*</title>", head), "phải có <title> trong <head>"
    # Ngoài <head> chỉ được còn <title> của SVG logo plotly (không bị ghi đè).
    body = html[html.index("</head>"):]
    assert re.findall(r"<title>([^<]*)</title>", body) == ["plotly-logomark"]


def test_plotly_logo_svg_title_is_preserved():
    """Đây chính là hồi quy gây banner đỏ: SVG logo plotly bị ghi đè tiêu đề."""
    html = build_pages.set_page_title(_plotly_like_html(), build_pages.PAGE_TITLE)
    assert "<title>plotly-logomark</title>" in html


def test_page_title_is_escaped():
    html = build_pages.set_page_title(_plotly_like_html(), build_pages.PAGE_TITLE)
    assert "<title>Market Breadth: VN-Index &amp; MA Ratio Analysis" in html
    head = html[html.index("<head"):html.index("</head>")]
    assert " & " not in head, "không được để `&` trần trong <head>"


def test_existing_head_title_is_updated_not_duplicated():
    src = _plotly_like_html().replace(
        "</head>", "<title>Old &amp; Stale</title></head>"
    )
    html = build_pages.set_page_title(src, build_pages.PAGE_TITLE)
    head = html[html.index("<head"):html.index("</head>")]
    assert head.count("<title>") == 1
    assert "Old" not in head


def test_escape_text_handles_ampersand_and_angle_brackets():
    assert build_pages.escape_text("VN-Index & MA10 <b>") == "VN-Index &amp; MA10 &lt;b&gt;"


def test_ensure_doctype_adds_missing_doctype():
    assert build_pages.ensure_doctype("<html><body></body></html>").startswith("<!DOCTYPE html>")


def test_ensure_doctype_is_idempotent():
    once = build_pages.ensure_doctype("<html></html>")
    assert build_pages.ensure_doctype(once) == once
    assert once.lower().count("<!doctype") == 1


def test_docs_index_has_escaped_title_and_doctype():
    """Kiểm tra trực tiếp artifact đã commit (docs/index.html) nếu có."""
    root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    path = os.path.join(root, "docs", "index.html")
    if not os.path.exists(path):
        pytest.skip("docs/index.html chưa được build")
    with open(path, encoding="utf-8", errors="replace") as fh:
        head_chunk = fh.read(200_000)
    head_chunk = head_chunk[: head_chunk.index("</head>")] if "</head>" in head_chunk else head_chunk
    assert "<!DOCTYPE html>" in head_chunk[:200]
    assert " & " not in head_chunk, "còn `&` trần trong <head> -> nguy cơ lỗi entity"
