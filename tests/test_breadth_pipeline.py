"""
Test cho pipeline Market Breadth sau khi nâng cấp biểu đồ 2 tầng (12/2026).

Ba nhóm lỗi được khoá lại:

1. `.fillna(0.0)` biến ngày chưa có dữ liệu thành **0%** -> biểu đồ vẽ gai nhọn 0%↔100%
   và trục Y co giãn loạn xạ khi đổi nhóm ngành. Nay phải là **NaN/null**.
2. Đường giá (chỉ số) và đường breadth vẽ chung một hệ trục -> rối. Nay tách 2 tầng
   `shared_xaxes=True`, tầng breadth cố định `range: [0, 100]` + 3 mốc 20/50/80%.
3. Checkbox `> MA*` phải điều khiển đúng trace, ghi nhớ lựa chọn khi đổi nhóm ngành,
   và mặc định chỉ bật `> MA50` + `> MA200`.
"""
import html
import os
import sys

import tempfile

import pandas as pd
import pytest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

plotly = pytest.importorskip("plotly")
pytest.importorskip("pandas")

import analysis  # noqa: E402
import build_pages  # noqa: E402


def test_full_history_fetch_bypasses_cache_cursor_and_default_fetch_keeps_overlap():
    assert analysis.history_fetch_start("2010-01-01", "2026-12-03", force_full=True) == "2010-01-01"
    assert analysis.history_fetch_start("2010-01-01", "2026-12-03", force_full=False) == "2026-11-19"
    assert analysis.history_fetch_start("2010-01-01", None, force_full=False) == "2010-01-01"


def test_full_history_coverage_report_records_per_symbol(tmp_path):
    import json
    rows = pd.DataFrame({
        "symbol": ["AAA", "AAA", "BBB"],
        "time": [pd.Timestamp("2010-01-04").date(), pd.Timestamp("2010-01-05").date(),
                 pd.Timestamp("2014-01-24").date()],
    })
    path = tmp_path / "coverage.json"
    fetched = {
        "AAA": {"rows": 2, "first": "2010-01-04", "last": "2010-01-05", "status": "ok"},
        "BBB": {"rows": 0, "first": None, "last": None, "status": "no_data"},
        "CCC": {"rows": 0, "first": None, "last": None, "status": "no_data"},
    }
    report = analysis.write_stock_history_coverage(
        rows, ["AAA", "BBB", "CCC"], "2010-01-01", fetch_coverage=fetched, output_json=str(path))
    persisted = json.loads(path.read_text(encoding="utf-8"))
    assert report["overall_first"] == "2010-01-04"
    assert report["overall_last"] == "2014-01-24"
    assert report["symbols_with_history"] == 2
    assert report["symbols_fetched_this_run"] == 1
    assert report["fetch_first"] == "2010-01-04"
    assert report["symbols_without_history"] == ["CCC"]
    assert persisted["per_symbol"]["AAA"]["rows"] == 2
    assert persisted["per_symbol"]["AAA"]["fetch"]["status"] == "ok"
    assert persisted["fetch_without_data"]["BBB"]["status"] == "no_data"
    assert "currently returned constituent list" in persisted["universe_note"]


# ── 1. Dữ liệu: NaN thay vì 0 ─────────────────────────────────────────────────

def _panel(extra_late_symbol=True):
    """10 mã × 260 phiên; 2 mã chỉ xuất hiện ở cuối -> mẫu nhỏ ở đầu kỳ."""
    dates = pd.date_range("2024-01-01", periods=260).date
    rows = []
    for sym in "ABCDEFGH":
        for i, day in enumerate(dates):
            rows.append({"symbol": sym, "time": day, "close": 100 + i, "volume": 1000})
    if extra_late_symbol:
        for sym in ("X", "Y"):
            for i, day in enumerate(dates):
                if i < 200:
                    continue
                rows.append({"symbol": sym, "time": day, "close": 120 + i, "volume": 1000})
    return pd.DataFrame(rows)


def test_breadth_uses_nan_not_zero_when_no_valid_ma():
    stats = analysis.process_data(_panel())
    head = stats.head(9)          # 9 phiên đầu chưa đủ 10 phiên để có MA10
    assert head["pct_MA10"].isna().all(), "phiên chưa có MA hợp lệ phải là NaN, không phải 0"
    assert not (stats["pct_MA10"] == 0).any(), "không được có 0% giả do fillna"


def test_min_valid_sample_threshold():
    # nhóm nhỏ: tối thiểu 3 mã; nhóm lớn: 5% số mã
    assert analysis.min_valid_sample(0) == 3
    assert analysis.min_valid_sample(5) == 3
    assert analysis.min_valid_sample(17) == 3
    assert analysis.min_valid_sample(400) == 20


def test_small_sample_days_are_nulled():
    """Ngày chỉ có 1-2 mã hợp lệ không được sinh 0%/100%."""
    rows = []
    dates = pd.date_range("2024-01-01", periods=240).date
    for sym in "ABC":
        for i, day in enumerate(dates):
            rows.append({"symbol": sym, "time": day, "close": 100 + i, "volume": 1000})
    for sym in "DEFGHIJ":            # 7 mã chỉ có từ phiên 200
        for i, day in enumerate(dates):
            if i < 200:
                continue
            rows.append({"symbol": sym, "time": day, "close": 90 + i, "volume": 1000})
    stats = analysis.process_data(pd.DataFrame(rows))
    first = stats.iloc[9]            # A,B,C đã có MA10, các mã khác chưa -> mẫu = 3 (đạt ngưỡng)
    assert pd.notna(first["pct_MA10"])
    # pct_MA200 chỉ có mẫu = 0 ở đầu kỳ
    assert stats["pct_MA200"].head(199).isna().all()


def test_pct_within_0_100():
    stats = analysis.process_data(_panel())
    for w in (10, 20, 50, 200):
        s = stats[f"pct_MA{w}"].dropna()
        if len(s):
            assert s.between(0, 100).all()


# ── 2. Biểu đồ 2 tầng ────────────────────────────────────────────────────────

def _figure(with_foreign=False):
    """Dựng Figure trực tiếp (không ghi file) để kiểm tra cấu trúc layout."""
    dates = pd.date_range("2024-01-01", periods=60).date
    stats = pd.DataFrame({
        "time": dates, "pct_MA10": [50.0] * 60, "pct_MA20": [55.0] * 60,
        "pct_MA50": [60.0] * 60, "pct_MA200": [float("nan")] * 60,
        "breadth_buy_cross": [False] * 60, "breadth_sell_cross": [False] * 60,
    })
    vn = pd.DataFrame({"time": dates, "VNINDEX": [1500.0] * 60})
    foreign = pd.DataFrame({"time": dates, "foreign_net_val": [1.0] * 60}) if with_foreign else None

    captured = {}

    class _Stop(Exception):
        pass

    original = plotly.graph_objects.Figure.write_html

    def fake(self, *a, **k):
        captured["fig"] = self
        raise _Stop()

    plotly.graph_objects.Figure.write_html = fake
    try:
        analysis.plot_market_breadth(
            stats, vn, ["pct_MA10", "pct_MA20", "pct_MA50", "pct_MA200"],
            "MA lines", os.path.join(tempfile.gettempdir(), "never.html"),
            plot_start_date="2024-01-01", foreign_df=foreign,
        )
    except _Stop:
        pass
    finally:
        plotly.graph_objects.Figure.write_html = original
    return captured.get("fig")


def test_chart_has_two_tiers_with_shared_x():
    fig = _figure()
    assert fig is not None
    y1 = fig.layout.yaxis.domain
    y2 = fig.layout.yaxis2.domain
    assert y1[0] >= y2[1], "hai tầng phải tách rời nhau (không chồng)"
    assert y1[1] == 1.0 and y2[0] == 0.0
    # tầng trên chiếm ~60% chiều cao
    assert 0.55 <= (y1[1] - y1[0]) <= 0.65
    assert 0.35 <= (y2[1] - y2[0]) <= 0.45
    # dùng chung trục X
    assert fig.layout.xaxis.matches == "x2"


def test_breadth_axis_fixed_0_100():
    fig = _figure()
    assert list(fig.layout.yaxis2.range) == [0, 100]
    assert "%" in fig.layout.yaxis2.ticksuffix


def test_reference_lines_20_50_80():
    fig = _figure()
    levels = [s.y0 for s in fig.layout.shapes if s.line.dash == "dash"]
    assert levels == [20, 50, 80], "phải có 3 đường tham chiếu 20/50/80%"
    assert all(s.yref == "y2" for s in fig.layout.shapes), "phải vẽ ở tầng breadth"


def test_connectgaps_disabled():
    fig = _figure()
    assert all(t.connectgaps is False for t in fig.data)


def test_uirevision_set():
    fig = _figure()
    assert fig.layout.uirevision == "breadth"


def test_index_and_breadth_on_different_tiers():
    """Đường chỉ số ở tầng 1 (y), các đường > MA ở tầng 2 (y2) — không đè lên nhau."""
    fig = _figure()
    tiers = {}
    for t in fig.data:
        nm = t.name or ""
        if "> MA" in nm:
            tiers[nm] = t.yaxis
        elif "Pts" in nm or "Index" in nm:
            tiers[nm] = t.yaxis
    assert tiers, "không tìm thấy trace"
    index_traces = [k for k in tiers if "MA" not in k]
    ma_traces = [k for k in tiers if "MA" in k]
    assert all(tiers[k] in (None, "y") for k in index_traces)
    assert all(tiers[k] == "y2" for k in ma_traces)


def test_nan_series_kept_as_null():
    """pct_MA200 toàn NaN phải được ghi thành `null` trong JSON, KHÔNG thành 0."""
    import json

    fig = _figure()
    ma200 = [t for t in fig.data if t.name and "MA200" in t.name][0]
    arr = json.loads(fig.to_json())["data"]
    idx = [i for i, t in enumerate(fig.data) if t.name and "MA200" in t.name][0]
    assert all(v is None for v in arr[idx]["y"]), "NaN phải serialize thành null"
    assert len(ma200.y) == 60


def test_ma_legend_labels_use_gt_ma():
    fig = _figure()
    names = [t.name for t in fig.data]
    for w in (10, 20, 50, 200):
        assert f"> MA{w} (%)" in names, f"thiếu nhãn > MA{w} (%)"


# ── 3. Thanh công cụ + runtime JS ────────────────────────────────────────────

def test_toolbar_label_and_checkbox_text():
    tb = build_pages.TOP_BAR
    assert "T&#7927; l&#7879; &gt; MA:" in tb          # "Tỷ lệ > MA:"
    for w in (10, 20, 50, 200):
        assert f"&gt; MA{w}" in tb


def test_default_checked_is_ma50_ma200():
    tb = build_pages.TOP_BAR
    for cid, checked in (("cb-ma10", False), ("cb-ma20", False),
                         ("cb-ma50", True), ("cb-ma200", True)):
        seg = tb[tb.index(f'id="{cid}"'):]
        seg = seg[: seg.index(">")]
        assert ("checked" in seg) is checked, cid


def test_js_remembers_ma_visibility_across_groups():
    js = build_pages.BOTTOM_SNIPPET
    assert "var maVisible" in js
    assert "maVisible[m.role] = !!cb.checked" in js
    # đổi nhóm phải dùng Plotly.react + uirevision
    assert "Plotly.react(" in js
    assert "layout.uirevision = 'breadth'" in js


def test_js_cleans_null_values_and_connectgaps():
    js = build_pages.BOTTOM_SNIPPET
    assert "connectgaps: false" in js
    assert "isNaN(v)) ? null : v" in js


def test_js_short_ma_labels_use_gt():
    js = build_pages.BOTTOM_SNIPPET
    assert "'> ' + k + ' (%)'" in js


def test_role_of_does_not_confuse_buy_signal_with_ma():
    """`Tín hiệu Mua (MA20>MA50 ...)` từng bị nhận nhầm là đường MA50."""
    js = build_pages.BOTTOM_SNIPPET
    i_buy = js.index("up.indexOf('BUY')")
    i_ma = js.index("m = up.match(/STOCKS")
    assert i_buy < i_ma, "phải xét BUY/SELL trước quy tắc MA"


def test_docs_index_has_two_tier_chart():
    root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    path = os.path.join(root, "docs", "index.html")
    if not os.path.exists(path):
        pytest.skip("docs/index.html chưa được build")
    with open(path, encoding="utf-8", errors="replace") as fh:
        html = fh.read()
    assert '"range":[0,100]' in html
    assert "&gt; MA50" in html
    assert "Plotly.react(" in html


# ── 4. Script dựng lại chart offline ─────────────────────────────────────────

def test_rebuild_script_keeps_gaps_as_nan():
    sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "scripts"))
    rebuild = pytest.importorskip("rebuild_chart_from_groups")
    dates = ["2024-01-01", "2024-01-02", "2024-01-03"]
    group = {"pct_MA10": [None, 60.0, 70.0], "pct_MA20": [None, 50.0, 55.0],
             "pct_MA50": [None, 40.0, 45.0], "pct_MA200": [None, None, 30.0]}
    stats = rebuild.build_stats(dates, group, [0.0, 0.0, 0.0])
    assert pd.isna(stats["pct_MA10"].iloc[0]), "None phải thành NaN, không phải 0"
    assert stats["pct_MA10"].iloc[1] == 60.0
    assert stats["pct_MA200"].isna().sum() == 2
    assert not stats["breadth_buy_cross"].iloc[0], "phiên thiếu dữ liệu không được sinh tín hiệu"


def test_rebuild_script_computes_crosses():
    sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "scripts"))
    rebuild = pytest.importorskip("rebuild_chart_from_groups")
    dates = ["2024-01-0%d" % i for i in range(1, 5)]
    group = {"pct_MA10": [0] * 4, "pct_MA20": [40.0, 45.0, 55.0, 50.0],
             "pct_MA50": [50.0, 50.0, 50.0, 55.0], "pct_MA200": [0] * 4}
    stats = rebuild.build_stats(dates, group, [0.0] * 4)
    assert bool(stats["breadth_buy_cross"].iloc[2]) is True     # MA20 vượt lên trên MA50
    assert bool(stats["breadth_sell_cross"].iloc[3]) is True    # MA20 rơi xuống dưới MA50


# ── 5. Hồi quy 12/2026: đổi nhóm ngành làm TRỐNG phần đầu đồ thị ───────────────
# Nguyên nhân: tín hiệu Mua/Bán được tính trên toàn lịch sử nên có mốc từ 2020, trong khi
# biểu đồ chỉ vẽ từ plot_start (2021-06-25). Khi đổi nhóm, Plotly autorange trục X bị các
# mốc 2020 kéo ngược -> range phình từ 2021-03-17 ra 2020-02-15 và phần đầu đồ thị trống.

def test_breadth_signals_clamped_to_plot_start():
    stats = pd.DataFrame({
        "time": pd.to_datetime(["2020-07-22", "2021-06-25", "2021-08-02"]).date,
        "breadth_buy_cross": [True, True, False],
        "breadth_sell_cross": [False, False, True],
    })
    idx = pd.Series({pd.Timestamp("2020-07-22").date(): 900.0,
                     pd.Timestamp("2021-06-25").date(): 1400.0,
                     pd.Timestamp("2021-08-02").date(): 1500.0})
    buy, sell = analysis._breadth_signals(
        stats, idx, pd.Series(dtype=float), False, start_date=pd.Timestamp("2021-06-25").date())
    assert "2020-07-22" not in buy["x"], "tín hiệu trước plot_start phải bị cắt"
    assert buy["x"] == ["2021-06-25"]
    assert sell["x"] == ["2021-08-02"]


def test_js_clamps_signal_dates():
    js = build_pages.BOTTOM_SNIPPET
    assert "function clampSignals(pack, dates)" in js
    assert "if (d >= lo && d <= hi)" in js
    assert "var buyPack = clampSignals(gData.buy, dates);" in js
    assert "var sellPack = clampSignals(gData.sell, dates);" in js


def test_all_group_signals_inside_chart_window():
    """Dữ liệu đã build: không tín hiệu nào nằm ngoài khoảng ngày của biểu đồ."""
    import json
    root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    path = os.path.join(root, "output", "breadth_groups.json")
    if not os.path.exists(path):
        pytest.skip("chưa có breadth_groups.json")
    with open(path, encoding="utf-8") as fh:
        d = json.load(fh)
    lo, hi = d["dates"][0], d["dates"][-1]
    bad = [(g, k, t) for g in d["groups"] for k in ("buy", "sell")
           for t in (d["groups"][g][k].get("x") or []) if not (lo <= t <= hi)]
    assert not bad, f"tín hiệu ngoài khoảng {lo}..{hi}: {bad[:5]}"


def test_reference_lines_annotated_inside_plot():
    """Nhãn 20/50/80% phải neo theo `x2 domain` (không lấn ra ngoài đè nhãn trục phải)."""
    fig = _figure()
    texts = [a.text for a in fig.layout.annotations]
    for level in ("20%", "50%", "80%"):
        assert level in texts
    for a in fig.layout.annotations:
        if a.text in ("20%", "50%", "80%"):
            assert a.xref == "x2 domain"
            assert a.xanchor == "left"


# ── 6. Tooltip O / H / L tô 3 màu ─────────────────────────────────────────────

def test_ohlc_hover_colors_are_distinct():
    assert len(set(analysis.HOVER_OHLC_COLORS.values())) == 3, "O, H, L phải 3 màu khác nhau"
    for label in ("O", "H", "L"):
        assert label in analysis.HOVER_OHLC_COLORS


def test_index_hover_template_has_colored_ohlc():
    """`INDEX_HOVER.format()` phải sinh ra <span style="color:..."> cho từng mức giá.

    Lưu ý: template dùng `str.format` nên `%{{customdata[0]}}` -> `%{customdata[0]}`.
    """
    tpl = analysis.INDEX_HOVER.format(label="VN-Index")
    for label, color in analysis.HOVER_OHLC_COLORS.items():
        assert f'color:{color}' in tpl, f"thiếu màu cho {label}"
    # đúng 1 dấu ngoặc nhọn trong placeholder Plotly
    assert "%{customdata[0]:,.2f}" in tpl
    assert "{{" not in tpl and "}}" not in tpl
    assert "%{y:,.2f}" in tpl and "%{customdata[3]:,.0f}" in tpl


def test_chart_traces_use_colored_hover(tmp_path=None):
    fig = _figure()
    idx = [t for t in fig.data if t.hovertemplate and "customdata[0]" in t.hovertemplate][0]
    for color in analysis.HOVER_OHLC_COLORS.values():
        assert color in idx.hovertemplate


def test_runtime_template_colors_ohlc():
    """Template dùng khi đổi nhóm ngành (build_pages) cũng phải tô màu O/H/L."""
    js = build_pages.BOTTOM_SNIPPET
    assert "OHLC_COLORS = { o: '#2563eb', h: '#16a34a', l: '#dc2626' }" in js
    assert "ohlcRow" in js and "<b>O</b>" in js and "<b>H</b>" in js and "<b>L</b>" in js
    # màu phải khớp nguồn Python
    for color in analysis.HOVER_OHLC_COLORS.values():
        assert color in js


# ── 7. Tooltip gộp: chỉ số + O/H/L + MA Ratio trong MỘT bảng ──────────────────
# Yêu cầu: "xem kết quả chỉ số và kết quả MA Ratio cùng một lúc".

def _index_trace(fig):
    return [t for t in fig.data if "customdata[3]" in (t.hovertemplate or "")
            and "Vol" in (t.hovertemplate or "")][0]


def test_index_customdata_has_ma_ratio_columns():
    """customdata LUÔN đủ 8 cột [O,H,L,Vol,+4 tỷ lệ MA], kể cả khi tooltip chỉ in 2 MA."""
    idx = _index_trace(_figure())
    assert idx.customdata is not None
    assert len(idx.customdata[0]) == 8


def test_index_tooltip_shows_only_default_ma_ratios():
    """Mặc định chỉ in > MA50 + > MA200 (khớp checkbox mặc định), KHÔNG in cả 4."""
    plain = html.unescape(_index_trace(_figure()).hovertemplate)
    # "> MA200" chứa "> MA20" -> phải khớp tới thẻ đóng </b> của nhãn
    assert "> MA50</b>" in plain and "> MA200</b>" in plain
    assert "> MA10</b>" not in plain and "> MA20</b>" not in plain
    # vị trí cột phải theo MA_HOVER_ORDER, không theo thứ tự đang bật
    assert "customdata[6]" in plain and "customdata[7]" in plain


def test_hover_ma_row_uses_line_colors():
    row = analysis.hover_ma_row(
        ["pct_MA10", "pct_MA20", "pct_MA50", "pct_MA200"], analysis.MA_LINE_COLORS)
    for color in analysis.MA_LINE_COLORS.values():
        assert color in row
    assert row.count("%{customdata[") == 4


def test_hover_ma_row_subset_keeps_column_positions():
    """Ẩn MA10/MA20 mà in MA50 => vẫn phải trỏ customdata[6], không phải [4]."""
    row = analysis.hover_ma_row(["pct_MA200"], analysis.MA_LINE_COLORS)
    assert "customdata[7]" in row
    assert "customdata[4]" not in row


def test_vol_has_its_own_colour():
    """Vol phải có màu nổi bật riêng, khác O/H/L và khác 4 màu MA."""
    used = list(analysis.HOVER_OHLC_COLORS.values()) + list(analysis.MA_LINE_COLORS.values())
    assert analysis.HOVER_VOL_COLOR.lower() not in [c.lower() for c in used]
    assert analysis.HOVER_VOL_COLOR in _index_trace(_figure()).hovertemplate
    assert analysis.HOVER_VOL_COLOR in build_pages.BOTTOM_SNIPPET


def test_runtime_tooltip_respects_checkbox_state():
    js = build_pages.BOTTOM_SNIPPET
    assert "MA_CD_KEYS = ['pct_MA10', 'pct_MA20', 'pct_MA50', 'pct_MA200']" in js
    assert "var MA_HOVER = [" in js
    # chỉ in MA đang bật
    assert "MA_HOVER.filter(function (m) { return state[m.role]; })" in js
    # cột customdata lấy theo vị trí cố định trong MA_HOVER
    assert "4 + MA_HOVER.indexOf(m)" in js
    # bấm checkbox / legend phải dựng lại tooltip
    assert "function refreshIndexHover" in js
    assert js.count("refreshIndexHover(") >= 4
    for color in analysis.MA_LINE_COLORS.values():
        assert color in js


def test_hover_hint_banner_present():
    tb = build_pages.TOP_BAR
    assert 'id="vn-hover-hint"' in tb
    assert 'id="vn-hint-text"' in tb
    assert "hoverHint" in build_pages.BOTTOM_SNIPPET


# ── 8. Thanh chọn khoảng thời gian (task bar dưới biểu đồ) ─────────────────────
# Yêu cầu: (1) "từ ngày → đến ngày"; (2) "từ ngày + xem trong N tháng".

def test_timebar_moved_into_unified_header():
    """Thanh thời gian phải nằm TRONG #vn-topbar (hàng 2), không còn ở đáy biểu đồ."""
    assert not hasattr(build_pages, "TIME_BAR"), "TIME_BAR (thanh dưới biểu đồ) phải bị xoá"
    assert "{TIME_TOOLBAR}" in build_pages.TOP_BAR
    assert 'id="vn-timebar"' in build_pages.TIME_TOOLBAR
    assert 'class="vn-topbar-row"' in build_pages.TOP_BAR

    doc = open("docs/index.html", encoding="utf-8").read()
    i_topbar = doc.index('id="vn-topbar"')
    i_timebar = doc.index('id="vn-timebar"')
    i_main = doc.index('id="main-content"')
    i_footer = doc.index('class="vn-footer"')
    assert i_topbar < i_timebar < i_main < i_footer, \
        "thanh thời gian phải nằm trong header, TRƯỚC biểu đồ"
    assert doc.count('id="vn-timebar"') == 1


def test_timebar_has_quick_pick_pills():
    tb = build_pages.TIME_TOOLBAR
    assert 'id="vn-tb-pills"' in tb
    for span in ("1", "3", "6", "12", "36", "all"):
        assert f'data-span="{span}"' in tb, f"thiếu pill {span}"
    # nhãn hiển thị đúng như thiết kế
    for label in ("1M", "3M", "6M", "1Y", "3Y"):
        assert f">{label}</button>" in tb
    assert not any(x in tb for x in ('vn-tb-mode', 'vn-tb-span"', 'vn-tb-start"', 'vn-tb-reset"')), \
        "dropdown chọn chế độ + ô 'xem trong N tháng' cũ phải bị bỏ"


def test_timebar_controls_share_height_and_font():
    css = build_pages.STYLE_BLOCK
    assert ".vn-select, .vn-btn, .vn-input { height: 32px; font-size: 13px; }" in css
    assert ".vn-pills" in css and ".vn-pill.is-active" in css
    assert ".vn-date-field" in css
    assert "var(--accent)" in css and "var(--seg-bg)" in css
    # biến màu phải có ở cả 2 theme
    assert css.count("--accent:") == 2 and css.count("--seg-bg:") == 2


def test_timebar_js_applies_quick_picks_immediately():
    js = build_pages.BOTTOM_SNIPPET
    assert "function applySpanPill(gdiv, span)" in js
    assert "function minusMonths(" in js and "function addMonths(" in js
    # pill tự áp dụng, không cần bấm Áp dụng
    assert "applySpanPill(gdiv, btn.getAttribute('data-span'))" in js
    # pill -> tô sáng
    assert "function syncPills()" in js and "classList.toggle('is-active'" in js
    # gõ tay thì cần Áp dụng
    assert "function applyTypedRange(gdiv)" in js
    # pill trùng khoảng tự nhập vẫn được tô sáng
    assert "function matchSpan(lo, hi)" in js


def test_timebar_filters_by_axis_range():
    """Lọc bằng `xaxis.range` để zoom/pan + tooltip vẫn hoạt động, không cắt dữ liệu."""
    js = build_pages.BOTTOM_SNIPPET
    assert "function applyTimeRange(gdiv, lo, hi)" in js
    assert "'xaxis.range'" in js and "'xaxis2.range'" in js
    assert "reapplyTimeRange(gdiv)" in js        # giữ khoảng khi đổi nhóm ngành
    assert "syncTimebarUI();" in js               # đổi ngôn ngữ
    assert "e.key === 'Enter'" in js              # Enter = Áp dụng


def test_timebar_i18n_labels_present():
    js = build_pages.BOTTOM_SNIPPET
    for key in ("tbTitle", "tbAll", "tbFrom", "tbTo", "tbApply",
                "tbErrOrder", "tbShowing"):
        assert js.count(key + ":") == 2, f"{key} phải có ở cả vi và en"


def test_design_tokens_cover_light_and_dark():
    """Design tokens --bg-main/--bg-card/--bg-input/--border-color/--text-primary/--text-muted
    phải có ở cả 2 theme, dark theo slate (#0f172a / #1e293b / #334155)."""
    css = build_pages.STYLE_BLOCK
    for token in ("--bg-main:", "--bg-card:", "--bg-input:", "--border-color:",
                  "--text-primary:", "--text-muted:"):
        assert css.count(token) == 2, f"{token} phải có ở cả light và dark"
    dark = css.split("body.dark-mode", 1)[1]
    assert "--bg-main: #0f172a" in dark
    assert "--bg-card: #1e293b" in dark
    assert "--bg-input: #1e293b" in dark
    assert "--border-color: #334155" in dark
    assert "--text-primary: #f8fafc" in dark
    assert "--text-muted: #cbd5e1" in dark
    assert "--text-footer: #94a3b8" in dark
    # controls dùng token mới + bo góc 6px
    assert "background: var(--bg-input)" in css
    assert "background: var(--bg-main)" in css
    assert "background: var(--bg-card)" in css
    assert ".vn-pills" in css and "border-radius: 6px" in css
    assert ".vn-date-field" in css


def test_plotly_dark_mode_relayout_keys():
    """applyLayout phải relayout nền/legend/lưới/chữ + màu đường chỉ số theo theme."""
    js = build_pages.BOTTOM_SNIPPET
    for key in ("'paper_bgcolor': th.bg", "'plot_bgcolor': th.bg",
                "'legend.bgcolor': th.legendBg", "'legend.font.color': th.legendText",
                "'legend.bordercolor': th.legendBorder",
                "'xaxis.gridcolor': th.grid", "'xaxis2.gridcolor': th.grid",
                "'yaxis2.gridcolor': th.grid",
                "'xaxis.tickfont.color': th.axis", "'yaxis.tickfont.color': th.axis",
                "'yaxis2.tickfont.color': th.axis",
                "'title.font.color': th.title",
                "'hoverlabel.bgcolor': th.card"):
        assert key in js, f"thiếu relayout {key}"
    # dark palette: nền slate, legend tối, lưới mờ, chỉ số tím sáng, trạng thái sáng
    for color in ("#0f172a", "#1e293b", "#334155", "#e2e8f0", "#cbd5e1", "#f8fafc",
                  "rgba(148, 163, 184, 0.12)", "#c084fc", "#4ade80", "#f87171", "#94a3b8"):
        assert color in js, f"thiếu màu dark {color}"
    assert "'line.color': idxColors" in js or '"line.color"' in js or "'line.color'" in js
    assert "theme().indexLine" in js
    # đổi theme phải vẽ lại tooltip + trạng thái
    assert "refreshIndexHover(gdiv);" in js
    assert "renderIndexInfo(currentGroup);" in js


def test_access_label_and_data_through_present():
    """VI: 'Truy cập lúc:' (không còn 'Accessed at:'); cả VI/EN đều hiện ngày dữ liệu mới nhất."""
    tb = build_pages.TOP_BAR
    assert 'id="vn-access-label"' in tb
    assert 'id="vn-data-through"' in tb
    assert 'id="vn-data-label"' in tb
    # mặc định tiếng Việt
    assert 'Truy c' in tb and 'D' in tb  # entity-encoded, kiểm tra chi tiết ở E2E
    js = build_pages.BOTTOM_SNIPPET
    assert "accessLabel: '🕐 Truy cập lúc:'" in js
    assert "accessLabel: '🕐 Accessed at:'" in js
    assert "dataThroughLabel: '📅 Dữ liệu đến:'" in js
    assert "dataThroughLabel: '📅 Data through:'" in js
    assert "function renderDataThrough()" in js
    assert "BREADTH_DATA.dates" in js
    assert "vn-data-through" in js
    assert "vn-access-label" in js and "vn-data-label" in js


def test_js_date_padding_does_not_truncate():
    """Hồi quy: ('0'+15).slice(0,2) === '01' -> ngày 15 thành 01 (bug của cả 'Accessed at').

    Phải pad bằng `slice(-2)` ở MỌI chỗ (đồng hồ truy cập + thanh thời gian).
    """
    js = build_pages.BOTTOM_SNIPPET
    code = js.split("<script>", 1)[-1]      # bỏ phần comment HTML/JS phía trên
    assert ".slice(0, 2)" not in code, "pad2 dùng slice(0, 2) sẽ cắt cụt ngày/tháng > 9"
    assert code.count(".slice(-2)") >= 2
