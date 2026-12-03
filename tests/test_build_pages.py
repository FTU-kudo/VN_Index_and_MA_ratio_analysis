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


# ── Responsive / UI-UX (12/2026) ───────────────────────────────────────────────
# Bối cảnh: thiếu <meta name="viewport"> khiến mobile/tablet render ở layout ~980px
# rồi thu nhỏ cả trang; và legend đặt y=-0.22 đè lên nhãn trục X "Thời gian".

def _built():
    return build_pages.set_page_title(_plotly_like_html(), build_pages.PAGE_TITLE)


def test_viewport_meta_is_injected_into_head():
    html = build_pages.ensure_head_meta(_built())
    head = html[html.index("<head"):html.index("</head>")]
    assert 'name="viewport"' in head
    assert "width=device-width, initial-scale=1.0" in head


def test_viewport_meta_is_idempotent():
    once = build_pages.ensure_head_meta(_built())
    twice = build_pages.ensure_head_meta(once)
    head = twice[twice.index("<head"):twice.index("</head>")]
    assert head.count('name="viewport"') == 1


def test_viewport_meta_not_added_outside_head():
    html = build_pages.ensure_head_meta(_built())
    assert html[html.index("</head>"):].count('name="viewport"') == 0


def test_css_has_no_page_shrinking_hacks():
    css = build_pages.STYLE_BLOCK
    assert "transform: scale" not in css, "transform: scale làm thu nhỏ toàn trang"
    assert "width: 1920" not in css
    assert "overflow-x: hidden" in css
    # body không còn height:100vh + overflow:hidden (cắt nội dung trên mobile)
    assert "height: 100vh" not in css


def test_css_chart_height_is_responsive():
    css = build_pages.STYLE_BLOCK
    assert "clamp(520px, 65vh, 900px)" in css, "biểu đồ phải co giãn theo viewport"


def test_css_min_font_sizes():
    css = build_pages.STYLE_BLOCK
    assert "font-size: 14px" in css           # text nền
    assert "font-size: 13.5px" in css          # control
    assert "font-size: 11.5px" not in css, "chữ footer 11.5px quá nhỏ"
    assert "@media (max-width: 860px)" in css  # có breakpoint mobile


def test_topbar_uses_flex_wrap_and_short_labels():
    tb = build_pages.TOP_BAR
    assert "vn-ctrl-group" in tb
    assert "vn-ma-label" in tb, "checkbox MA nên dùng class thay vì inline style"


def test_default_visible_ma_is_50_and_200():
    """Mặc định trên biểu đồ: chỉ bật > MA50 và > MA200 (yêu cầu 1.4.0)."""
    tb = build_pages.TOP_BAR
    for cb_id, should_be_checked in (
        ("cb-ma10", False), ("cb-ma20", False),
        ("cb-ma50", True), ("cb-ma200", True),
    ):
        seg = tb[tb.index(f'id="{cb_id}"'):]
        seg = seg[: seg.index(">")]
        assert ("checked" in seg) is should_be_checked, cb_id


def test_legend_is_above_plot_not_over_xaxis_title():
    js = build_pages.BOTTOM_SNIPPET
    assert "'legend.yanchor': 'bottom'" in js
    assert "'legend.y': 1.02" in js
    assert "'legend.orientation': 'h'" in js
    assert "-0.22" not in js, "legend.y âm sẽ đè lên nhãn trục X"
    assert "'margin.b': 64" in js
    assert "'xaxis.automargin': true" in js


def test_legend_and_tick_fonts_at_least_12px():
    js = build_pages.BOTTOM_SNIPPET
    assert "'legend.font.size': 13" in js
    assert "'xaxis.tickfont.size': 12" in js
    assert "'yaxis.tickfont.size': 12" in js


def test_short_legend_labels_and_line_widths():
    js = build_pages.BOTTOM_SNIPPET
    assert "var SHORT_NAMES" in js
    assert "'> ' + k + ' (%)'" in js      # nhãn "> MA20 (%)"
    assert "index: 2.5" in js             # đường chỉ số đậm
    assert "ma: 1.6" in js                # đường MA mảnh


def test_docs_index_is_responsive():
    root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    path = os.path.join(root, "docs", "index.html")
    if not os.path.exists(path):
        pytest.skip("docs/index.html chưa được build")
    with open(path, encoding="utf-8", errors="replace") as fh:
        head_chunk = fh.read(200_000)
    head_chunk = head_chunk[: head_chunk.index("</head>")]
    assert 'name="viewport"' in head_chunk
    assert "transform: scale" not in head_chunk
    assert "clamp(520px, 65vh, 900px)" in head_chunk


# ── Hồi quy: đổi nhóm ngành làm biến mất đường chỉ số (12/2026) ────────────────
# Nguyên nhân: `Plotly.react(gd, traces, PARTIAL_LAYOUT)` — Plotly RESET mọi thuộc tính
# layout không được truyền vào, nên `yaxis.domain` / `yaxis2.domain` quay về [0,1]:
# hai tầng chồng lên nhau, tầng giá bị chính tầng breadth che và đường chỉ số biến mất.
# Bài học: layout truyền cho `react()` phải dựng TỪ layout hiện tại.

def test_js_clones_current_layout_before_react():
    js = build_pages.BOTTOM_SNIPPET
    assert "function cloneLayout(gdiv)" in js
    assert "JSON.parse(JSON.stringify(src))" in js, "phải sao chép layout hiện tại"
    assert "var layout = cloneLayout(gdiv);" in js, "react() phải dùng layout đầy đủ"
    # Không được còn layout rút gọn chỉ có vài khoá
    assert "var layout = {\n      uirevision:" not in js


def test_js_layout_keeps_two_tier_domains():
    js = build_pages.BOTTOM_SNIPPET
    # có dự phòng khôi phục domain 60/40 và luôn ghim range 0–100 cho tầng breadth
    assert "[0.418, 1.0]" in js
    assert "[0.0, 0.388]" in js
    assert "out.yaxis2.range = [0, 100]" in js


def test_js_react_layout_preserves_axis_domains():
    js = build_pages.BOTTOM_SNIPPET
    i = js.index("var layout = cloneLayout(gdiv);")
    block = js[i:i + 1600]
    # các khoá quan trọng phải được gán lại bằng Object.assign (không xoá domain/legend/margin)
    for key in ("layout.title = Object.assign", "layout.xaxis = Object.assign",
                "layout.xaxis2 = Object.assign", "layout.yaxis = Object.assign",
                "layout.yaxis2 = Object.assign"):
        assert key in block, key


def test_apply_layout_sets_x_titles_per_tier():
    js = build_pages.BOTTOM_SNIPPET
    assert "'xaxis.title.text': ''" in js, "tầng trên không có nhãn trục X"
    assert "'xaxis2.title.text': t.xAxis" in js, "chỉ tầng dưới có nhãn trục X"
