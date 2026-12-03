"""
build_pages.py
==============
Post-processes output/market_breadth_chart.html (+ output/breadth_groups.json)
→ docs/index.html for GitHub Pages deployment.

Features:
  ① Browser tab title
  ② Top control bar:
       - Sector / Index group selector (HOSE, VN30, VN100, VNREAL, VNFIN, ...)
       - Checkboxes to show/hide MA10 / MA20 / MA50 / MA200
       - Light / Dark mode toggle
       - Language toggle: Tiếng Việt (mặc định) / English
       - User access time (UTC+7, computed in browser via JavaScript)
  ③ Unified control header, hàng 2: bộ lọc thời gian kiểu dashboard
     — pills 1M/3M/6M/1Y/3Y/Toàn bộ + ô Từ ngày/Đến ngày + Áp dụng
  ④ Footer: "📅 Data published at: ... (UTC+7) — © FTU-Kudo"

Usage:
    python build_pages.py
"""

import json
import re
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

SRC = Path("output/market_breadth_chart.html")
GROUPS_JSON = Path("output/breadth_groups.json")
DEST = Path("docs/index.html")
VN = timezone(timedelta(hours=7))

PAGE_TITLE = (
    "Market Breadth: VN-Index & MA Ratio Analysis "
    "(MA10, MA20, MA50, MA200)"
)

STYLE_BLOCK = """\
<style>
  :root {
    --bg-main: #ffffff;
    --bg-card: #f7f7f7;
    --bg-input: #ffffff;
    --bg-page: #ffffff;
    --bg-bar: #f7f7f7;
    --bg-footer: #fafafa;
    --border-color: #dddddd;
    --text-main: #222222;
    --text-primary: #222222;
    --text-muted: #555555;
    --text-footer: #888888;
    --control-bg: #ffffff;
    --control-border: #cccccc;
    --seg-bg: #eef1f5;
    --seg-hover: #e2e7ee;
    --accent: #2563eb;
    --accent-hover: #1d4ed8;
  }
  body.dark-mode {
    --bg-main: #0f172a;
    --bg-card: #1e293b;
    --bg-input: #1e293b;
    --bg-page: #0f172a;
    --bg-bar: #1e293b;
    --bg-footer: #1e293b;
    --border-color: #334155;
    --text-main: #f8fafc;
    --text-primary: #f8fafc;
    --text-muted: #cbd5e1;
    --text-footer: #94a3b8;
    --control-bg: #1e293b;
    --control-border: #334155;
    --seg-bg: #0f172a;
    --seg-hover: #273244;
    --accent: #3b82f6;
    --accent-hover: #60a5fa;
  }
  * { box-sizing: border-box; }
  /* Khoá trục ngang: không cho trang rộng hơn viewport (nguyên nhân "thu nhỏ toàn trang"). */
  html, body {
    margin: 0; padding: 0; width: 100%; max-width: 100%;
    overflow-x: hidden; overflow-y: auto;
    background: var(--bg-main); color: var(--text-primary);
    -webkit-text-size-adjust: 100%; text-size-adjust: 100%;
    transition: background 0.2s, color 0.2s;
  }
  html { height: 100%; }
  body {
    min-height: 100%;
    display: flex; flex-direction: column;
    font-family: -apple-system, BlinkMacSystemFont, 'Segoe UI', Arial, sans-serif;
    font-size: 14px; line-height: 1.45;
  }
  #vn-topbar {
    flex-shrink: 0;
    display: flex; justify-content: space-between; align-items: center;
    padding: 10px 16px; background: var(--bg-card);
    border-bottom: 1px solid var(--border-color);
    font-size: 14px; flex-wrap: wrap; gap: 10px 16px;
  }
  .vn-ctrl-group {
    display: flex; align-items: center; gap: 10px 14px;
    flex-wrap: wrap; min-width: 0; max-width: 100%;
  }
  .vn-select, .vn-btn {
    padding: 5px 11px; border-radius: 6px;
    border: 1px solid var(--control-border);
    background: var(--bg-input); color: var(--text-primary);
    font-family: inherit; font-size: 13.5px; line-height: 1.3; cursor: pointer;
    max-width: 100%;
  }
  .vn-select { max-width: min(46vw, 340px); }
  .vn-btn:hover { opacity: 0.85; }
  .vn-ma-label {
    display: flex; align-items: center; gap: 4px;
    cursor: pointer; user-select: none; font-size: 13.5px; white-space: nowrap;
  }
  .vn-info { font-size: 13.5px; font-weight: 600; }
  .vn-input {
    padding: 4px 8px; border-radius: 6px;
    border: 1px solid var(--control-border);
    background: var(--bg-input); color: var(--text-primary);
    font-family: inherit; font-size: 13.5px; line-height: 1.3;
    max-width: 100%;
  }
  body.dark-mode .vn-input { color-scheme: dark; }
  /* ── Unified control header: hàng 1 (chọn nhóm/MA + trạng thái), hàng 2 (thời gian) ── */
  #vn-topbar { flex-direction: column; align-items: stretch; gap: 8px; padding: 8px 16px 9px; }
  .vn-topbar-row {
    display: flex; justify-content: space-between; align-items: center;
    flex-wrap: wrap; gap: 8px 16px; min-width: 0;
  }
  /* Chiều cao + cỡ chữ đồng bộ cho MỌI control (select / button / input ngày). */
  .vn-select, .vn-btn, .vn-input { height: 32px; font-size: 13px; }
  .vn-btn { display: inline-flex; align-items: center; justify-content: center; }
  #vn-timebar {
    display: flex; justify-content: space-between; align-items: center;
    flex-wrap: wrap; gap: 8px 12px;
    padding-top: 8px; border-top: 1px solid var(--border-color);
    font-size: 13px; min-width: 0;
  }
  .vn-tb-main {
    display: flex; align-items: center; gap: 8px 10px;
    flex-wrap: wrap; min-width: 0;
  }
  .vn-tb-title {
    display: inline-flex; align-items: center; gap: 5px;
    font-size: 13px; font-weight: 600; color: var(--text-primary); white-space: nowrap;
  }
  /* Nhóm nút chọn nhanh — segmented control giống TradingView */
  .vn-pills {
    display: inline-flex; align-items: center; gap: 2px; padding: 2px;
    background: var(--seg-bg); border: 1px solid var(--control-border);
    border-radius: 6px; height: 32px;
  }
  .vn-pill {
    height: 26px; padding: 0 10px; border: 0; border-radius: 6px;
    background: transparent; color: var(--text-muted);
    font-family: inherit; font-size: 12.5px; font-weight: 600;
    line-height: 1; cursor: pointer; white-space: nowrap;
    transition: background 0.15s, color 0.15s, box-shadow 0.15s;
  }
  .vn-pill:hover { background: var(--seg-hover); color: var(--text-main); }
  .vn-pill.is-active {
    background: var(--bg-input); color: var(--accent);
    box-shadow: 0 1px 2px rgba(0, 0, 0, 0.14);
  }
  .vn-pill:focus-visible, .vn-btn:focus-visible, .vn-input:focus-visible,
  .vn-select:focus-visible { outline: 2px solid var(--accent); outline-offset: 1px; }
  /* Ô ngày: khung bo tròn chứa nhãn nhỏ + input date không viền bên trong */
  .vn-date-field {
    display: inline-flex; align-items: center; gap: 6px; height: 32px;
    padding: 0 8px; border: 1px solid var(--control-border);
    border-radius: 6px; background: var(--bg-input);
    font-size: 13px; white-space: nowrap;
  }
  .vn-date-field > span { color: var(--text-muted); font-size: 12.5px; }
  .vn-date-field input[type="date"] {
    height: 28px; padding: 0; border: 0; background: transparent;
    color: var(--text-primary); font-family: inherit; font-size: 13px;
    width: 122px; max-width: 100%; cursor: pointer;
  }
  .vn-date-field input[type="date"]::-webkit-calendar-picker-indicator {
    cursor: pointer; opacity: 0.65;
  }
  body.dark-mode .vn-date-field input[type="date"] { color-scheme: dark; }
  body.dark-mode .vn-date-field input[type="date"]::-webkit-calendar-picker-indicator {
    filter: invert(1);
  }
  .vn-btn-primary {
    background: var(--accent); border-color: var(--accent);
    color: #ffffff; font-weight: 600;
  }
  .vn-btn-primary:hover { background: var(--accent-hover); border-color: var(--accent-hover); opacity: 1; }
  #vn-tb-msg { font-size: 12.5px; color: var(--text-footer); white-space: nowrap; min-width: 0; }
  #vn-tb-msg.is-error { color: #dc2626; font-weight: 600; }
  body.dark-mode #vn-tb-msg.is-error { color: #f87171; }
  .vn-muted { color: var(--text-muted); font-size: 13px; }
  #main-content {
    flex: 1 1 auto; min-width: 0; width: 100%; max-width: 100%;
    padding: 4px 8px 0;
  }
  /* Biểu đồ tự co giãn: cao 65vh nhưng không thấp hơn 520px và không cao quá 900px. */
  #main-content .js-plotly-plot,
  #main-content .plotly-graph-div {
    width: 100% !important;
    height: clamp(520px, 65vh, 900px) !important;
  }
  .vn-footer {
    flex-shrink: 0; text-align: center; padding: 10px 12px 16px;
    font-size: 13px; color: var(--text-footer);
    background: var(--bg-card); border-top: 1px solid var(--border-color);
  }
  @media (max-width: 860px) {
    #vn-topbar { padding: 8px 12px; font-size: 13px; gap: 8px 12px; }
    .vn-pill { padding: 0 8px; font-size: 12px; }
    .vn-select, .vn-btn { font-size: 13px; }
    .vn-ma-label { font-size: 13px; }
    #main-content { padding: 0; }
    #main-content .js-plotly-plot,
    #main-content .plotly-graph-div { height: clamp(520px, 70vh, 820px) !important; }
  }
  @media (max-width: 520px) {
    .vn-info, .vn-muted, #vn-tb-msg { white-space: normal !important; }
    .vn-select { max-width: 100%; }
  }
</style>
"""

TIME_TOOLBAR = """\
  <!-- Hàng 2: bộ lọc thời gian (pills + khoảng ngày + Áp dụng) -->
  <div id="vn-timebar" class="vn-topbar-row" role="group" aria-labelledby="vn-tb-title">
    <div class="vn-tb-main">
      <span class="vn-tb-title" id="vn-tb-title">&#9201;&#65039; Kho&#7843;ng th&#7901;i gian</span>

      <!-- a) Chọn nhanh: tính lùi N tháng từ ngày mới nhất của dữ liệu -->
      <div class="vn-pills" id="vn-tb-pills" role="group">
        <button type="button" class="vn-pill" data-span="1"  title="1 th&#225;ng">1M</button>
        <button type="button" class="vn-pill" data-span="3"  title="3 th&#225;ng">3M</button>
        <button type="button" class="vn-pill" data-span="6"  title="6 th&#225;ng">6M</button>
        <button type="button" class="vn-pill" data-span="12" title="12 th&#225;ng">1Y</button>
        <button type="button" class="vn-pill" data-span="36" title="36 th&#225;ng">3Y</button>
        <button type="button" class="vn-pill" data-span="all">To&#224;n b&#7897;</button>
      </div>

      <!-- b) Cụm chọn ngày trực tiếp -->
      <label class="vn-date-field" for="vn-tb-from">
        <span id="vn-tb-lbl-from">T&#7915; ng&#224;y:</span>
        <input type="date" id="vn-tb-from">
      </label>
      <label class="vn-date-field" for="vn-tb-to">
        <span id="vn-tb-lbl-to">&#272;&#7871;n ng&#224;y:</span>
        <input type="date" id="vn-tb-to">
      </label>

      <!-- c) Áp dụng: chỉ cần khi tự nhập ngày; bấm pill là áp dụng ngay -->
      <button id="vn-tb-apply" class="vn-btn vn-btn-primary" type="button">&#193;p d&#7909;ng</button>
    </div>

    <div id="vn-tb-msg" role="status" aria-live="polite"></div>
  </div>
"""

TOP_BAR = """\
<div id="vn-topbar">
 <div class="vn-topbar-row">
  <!-- Left: Sector/Index selector + MA checkboxes -->
  <div class="vn-ctrl-group">
    <label for="vn-group-select" class="vn-info" id="lbl-group">Nh&#243;m ng&#224;nh:</label>
    <select id="vn-group-select" class="vn-select"></select>

    <span class="vn-info" style="margin-left:2px;" id="lbl-ma">T&#7927; l&#7879; &gt; MA:</span>

    <label class="vn-ma-label" title="T&#7927; l&#7879; % c&#7893; phi&#7871;u c&#243; gi&#225; &#273;&#243;ng c&#7917;a &gt; MA10">
      <input type="checkbox" id="cb-ma10" style="width:15px;height:15px;cursor:pointer;accent-color:#17becf;">
      <span style="color:#17becf;font-weight:700;">&gt; MA10</span>
    </label>

    <label class="vn-ma-label" title="T&#7927; l&#7879; % c&#7893; phi&#7871;u c&#243; gi&#225; &#273;&#243;ng c&#7917;a &gt; MA20">
      <input type="checkbox" id="cb-ma20" style="width:15px;height:15px;cursor:pointer;accent-color:#d62728;">
      <span style="color:#d62728;font-weight:700;">&gt; MA20</span>
    </label>

    <label class="vn-ma-label" title="T&#7927; l&#7879; % c&#7893; phi&#7871;u c&#243; gi&#225; &#273;&#243;ng c&#7917;a &gt; MA50">
      <input type="checkbox" id="cb-ma50" checked style="width:15px;height:15px;cursor:pointer;accent-color:#2ca02c;">
      <span style="color:#2ca02c;font-weight:700;">&gt; MA50</span>
    </label>

    <label class="vn-ma-label" title="T&#7927; l&#7879; % c&#7893; phi&#7871;u c&#243; gi&#225; &#273;&#243;ng c&#7917;a &gt; MA200">
      <input type="checkbox" id="cb-ma200" checked style="width:15px;height:15px;cursor:pointer;accent-color:#ff7f0e;">
      <span style="color:#ff7f0e;font-weight:700;">&gt; MA200</span>
    </label>
  </div>

  <!-- Right: Theme toggle + Language toggle + Access time -->
  <div class="vn-ctrl-group">
    <button id="vn-theme-toggle" class="vn-btn" type="button">&#127769; Dark</button>
    <button id="vn-lang-toggle" class="vn-btn" type="button">&#127760; VI</button>
    <div id="vn-index-info" class="vn-info"></div>
    <div class="vn-muted vn-hint" id="vn-hover-hint"
         title="R&#234; chu&#7897;t l&#234;n bi&#7875;u &#273;&#7891;: m&#7897;t tooltip hi&#7879;n c&#7843; &#273;i&#7875;m ch&#7881; s&#7889; v&#224; t&#7927; l&#7879; % v&#432;&#7907;t t&#7915;ng MA">
      &#128161;&nbsp;<span id="vn-hint-text">R&#234; chu&#7897;t &#273;&#7875; xem ch&#7881; s&#7889; + MA Ratio</span>
    </div>
    <div class="vn-muted">
      <span id="vn-access-label">&#128336;&nbsp;Truy c&#7853;p l&#250;c:</span>&nbsp;<strong><span id="vn-access-time">&#8211;</span></strong>&nbsp;&middot;&nbsp;<span id="vn-data-label">&#128197;&nbsp;D&#7919; li&#7879;u &#273;&#7871;n:</span>&nbsp;<strong><span id="vn-data-through">&#8211;</span></strong>
    </div>
  </div>
 </div>
{TIME_TOOLBAR}</div>
"""

BOTTOM_SNIPPET = """\
<!-- ── Injected by build_pages.py ── -->
<div class="vn-footer">
  &#128197;&nbsp;Data published at:&nbsp;<strong>{published}</strong>&nbsp;(UTC+7)
  &nbsp;&mdash;&nbsp;&#169;&nbsp;FTU-Kudo
</div>

<script>
window.BREADTH_DATA = {groups_json};

/* ── 1. Access time in UTC+7 ── */
(function () {
  function toVN(d) {
    var ms = d.getTime() + d.getTimezoneOffset() * 60000 + 7 * 3600000;
    var v  = new Date(ms);
    /* Pad bằng 2 ký tự CUỐI: lấy 2 ký tự đầu thì '015' -> '01' (bug ngày 15 thành 01). */
    var p  = function (n) { return ('0' + n).slice(-2); };
    return p(v.getDate()) + '/' + p(v.getMonth() + 1) + '/' + v.getFullYear()
         + ' ' + p(v.getHours()) + ':' + p(v.getMinutes()) + ':' + p(v.getSeconds())
         + ' (UTC+7)';
  }
  var el = document.getElementById('vn-access-time');
  if (el) el.textContent = toVN(new Date());
})();

/* ── 2. Controls: group selector, theme, language, MA toggles ─────────────────── */
(function () {
  var currentLang = 'vi';
  var isDark = false;
  var currentGroup = 'HOSE';

  /* Bảng màu Light/Dark dùng chung cho CSS variables, Plotly layout (relayout),
     màu đường chỉ số, tooltip O/H/L/Vol và thanh trạng thái. Dark theo slate:
     nền #0f172a, card/input #1e293b, viền #334155, chữ #f8fafc/#cbd5e1/#94a3b8. */
  var THEME = {
    light: {
      bg: '#ffffff', card: '#f7f7f7', input: '#ffffff', border: '#dddddd',
      textPrimary: '#222222', textMuted: '#555555', textFooter: '#888888',
      axis: '#222222', title: '#222222',
      legendBg: 'rgba(255,255,255,0.85)', legendBorder: 'rgba(0,0,0,0.08)', legendText: '#222222',
      grid: '#cccccc', indexLine: '#7c3aed',
      up: '#16a34a', down: '#dc2626', warn: '#b45309',
      ohlc: { o: '#2563eb', h: '#16a34a', l: '#dc2626' }, vol: '#7c3aed'
    },
    dark: {
      bg: '#0f172a', card: '#1e293b', input: '#1e293b', border: '#334155',
      textPrimary: '#f8fafc', textMuted: '#cbd5e1', textFooter: '#94a3b8',
      axis: '#cbd5e1', title: '#f8fafc',
      legendBg: '#1e293b', legendBorder: '#334155', legendText: '#e2e8f0',
      grid: 'rgba(148, 163, 184, 0.12)', indexLine: '#c084fc',
      up: '#4ade80', down: '#f87171', warn: '#fbbf24',
      ohlc: { o: '#60a5fa', h: '#4ade80', l: '#f87171' }, vol: '#c084fc'
    }
  };
  function theme() { return isDark ? THEME.dark : THEME.light; }

  /* Trạng thái hiển thị của từng đường > MA, GHI NHỚ khi đổi nhóm ngành.
     Mặc định: chỉ bật > MA50 và > MA200. */
  var maVisible = { ma10: false, ma20: false, ma50: true, ma200: true };

  /* ── Tooltip của trace chỉ số: O / H / L + Vol + các MA Ratio đang bật ──────────────
     Một nguồn duy nhất cho cả lúc đổi nhóm (updateGroupChart) lẫn lúc bấm checkbox
     (refreshIndexHover) -> không thể lệch nhau. customdata luôn 8 cột theo thứ tự
     [O, H, L, Vol, pct_MA10, pct_MA20, pct_MA50, pct_MA200] nên ẩn MA nào cũng đúng. */
  var OHLC_COLORS = { o: '#2563eb', h: '#16a34a', l: '#dc2626' };
  var OHLC_COLORS_DARK = { o: '#60a5fa', h: '#4ade80', l: '#f87171' };
  /* Vol: tím đậm — nổi bật, không trùng màu O/H/L và không trùng 4 màu đường MA. */
  var VOL_COLOR = '#7c3aed';
  var VOL_COLOR_DARK = '#c084fc';
  function ohlcColors() { return isDark ? OHLC_COLORS_DARK : OHLC_COLORS; }
  function volColor() { return isDark ? VOL_COLOR_DARK : VOL_COLOR; }
  function ohlcRow() {
    var c = ohlcColors();
    return '<span style="color:' + c.o + '"><b>O</b> %{customdata[0]:,.2f}</span>' +
           ' &nbsp;·&nbsp; <span style="color:' + c.h + '"><b>H</b> %{customdata[1]:,.2f}</span>' +
           ' &nbsp;·&nbsp; <span style="color:' + c.l + '"><b>L</b> %{customdata[2]:,.2f}</span>';
  }
  /* Dòng MA Ratio — màu khớp các đường ở tầng dưới. */
  var MA_HOVER = [
    { key: 'pct_MA10', role: 'ma10', name: '> MA10', color: '#17becf' },
    { key: 'pct_MA20', role: 'ma20', name: '> MA20', color: '#d62728' },
    { key: 'pct_MA50', role: 'ma50', name: '> MA50', color: '#2ca02c' },
    { key: 'pct_MA200', role: 'ma200', name: '> MA200', color: '#ff7f0e' }
  ];
  /* CHỈ in những MA người dùng đang bật (checkbox) -> "chỉ hiện thông số mình muốn". */
  function maRowFor(state) {
    return MA_HOVER.filter(function (m) { return state[m.role]; }).map(function (m) {
      return '<span style="color:' + m.color + '">●</span> <b>' + m.name + '</b>' +
             ' %{customdata[' + (4 + MA_HOVER.indexOf(m)) + ']:.1f}%';
    }).join('<br>');
  }
  function indexHoverTpl(state, lab) {
    var tail = maRowFor(state);
    return '<b>' + lab + '</b> %{y:,.2f}<br>' + ohlcRow() +
           '<br><span style="color:' + volColor() + '"><b>Vol</b> %{customdata[3]:,.0f}</span>' +
           (tail ? '<br>' + tail : '') + '<extra></extra>';
  }

  /* Biểu đồ 2 tầng đã dựng sẵn trong HTML nguồn (analysis.py):
       Tầng 1 (60%): chỉ số nhóm + tín hiệu Mua/Bán
       Tầng 2 (40%): các đường > MA (%), trục Y cố định 0–100% + mốc 20/50/80%  */

  var GROUP_LABELS = {
    HOSE:        { vi: 'HOSE (VN-Index ~400 mã)', en: 'HOSE (VN-Index ~400 stocks)' },
    VN30:        { vi: 'VN30 (Vốn hóa lớn)', en: 'VN30 (Large Cap)' },
    VN100:       { vi: 'VN100', en: 'VN100' },
    VNALL:       { vi: 'VNALL (Toàn bộ HOSE)', en: 'VNALL (All Share)' },
    VNMID:       { vi: 'VNMID (Vốn hóa vừa)', en: 'VNMID (Mid Cap)' },
    VNSML:       { vi: 'VNSML (Vốn hóa nhỏ)', en: 'VNSML (Small Cap)' },
    VNDIAMOND:   { vi: 'VNDIAMOND', en: 'VNDIAMOND' },
    VNSI:        { vi: 'VNSI (Phát triển bền vững)', en: 'VNSI (Sustainability)' },
    VNX50:       { vi: 'VNX50', en: 'VNX50' },
    VNXALL:      { vi: 'VNXALL', en: 'VNXALL' },
    VNCOND:      { vi: 'VNCOND (Hàng tiêu dùng không thiết yếu)', en: 'VNCOND (Consumer Discretionary)' },
    VNCONS:      { vi: 'VNCONS (Hàng tiêu dùng thiết yếu)', en: 'VNCONS (Consumer Staples)' },
    VNENE:       { vi: 'VNENE (Năng lượng)', en: 'VNENE (Energy)' },
    VNFIN:       { vi: 'VNFIN (Tài chính)', en: 'VNFIN (Financials)' },
    VNFINLEAD:   { vi: 'VNFINLEAD (Tài chính dẫn đầu)', en: 'VNFINLEAD (Leading Financials)' },
    VNFINSELECT: { vi: 'VNFINSELECT (Tài chính chọn lọc)', en: 'VNFINSELECT (Select Financials)' },
    VNHEAL:      { vi: 'VNHEAL (Chăm sóc sức khỏe)', en: 'VNHEAL (Health Care)' },
    VNIND:       { vi: 'VNIND (Công nghiệp)', en: 'VNIND (Industrials)' },
    VNIT:        { vi: 'VNIT (Công nghệ thông tin)', en: 'VNIT (Information Tech)' },
    VNMAT:       { vi: 'VNMAT (Nguyên vật liệu)', en: 'VNMAT (Materials)' },
    VNREAL:      { vi: 'VNREAL (Bất động sản)', en: 'VNREAL (Real Estate)' },
    VNUTI:       { vi: 'VNUTI (Tiện ích)', en: 'VNUTI (Utilities)' }
  };

  var I18N = {
    vi: {
      lblGroup: 'Nhóm ngành:',
      lblMa: 'Tỷ lệ > MA:',
      titlePrefix: '📊 Độ rộng thị trường: VN-Index & Tỷ lệ cổ phiếu vượt MA',
      xAxis: 'Thời gian',
      yLeft: 'VN-Index (Điểm)',
      yRight: 'Tỷ lệ cổ phiếu > MA (%)',
      langBtn: '🌐 VI',
      hoverHint: 'Rê chuột để xem chỉ số + MA Ratio',
      accessLabel: '🕐 Truy cập lúc:',
      dataThroughLabel: '📅 Dữ liệu đến:',
      tbTitle: '⏱️ Khoảng thời gian',
      tbAll: 'Toàn bộ',
      tbFrom: 'Từ ngày:',
      tbTo: 'Đến ngày:',
      tbApply: 'Áp dụng',
      tbErrOrder: 'Ngày bắt đầu phải trước ngày kết thúc.',
      tbErrEmpty: 'Hãy chọn đủ ngày.',
      tbErrNoData: 'Khoảng này không có dữ liệu.',
      tbShowing: 'Đang xem:'
    },
    en: {
      lblGroup: 'Sector / Index:',
      lblMa: 'Share > MA:',
      titlePrefix: '📊 Market Breadth: VN-Index & Ratio of Stocks Above MA',
      xAxis: 'Timeline',
      yLeft: 'VN-Index (Index Points)',
      yRight: 'Stocks above MA (%)',
      langBtn: '🌐 EN',
      hoverHint: 'Hover to see index + MA ratio',
      accessLabel: '🕐 Accessed at:',
      dataThroughLabel: '📅 Data through:',
      tbTitle: '⏱️ Time range',
      tbAll: 'All',
      tbFrom: 'From:',
      tbTo: 'To:',
      tbApply: 'Apply',
      tbErrOrder: 'Start date must be before end date.',
      tbErrEmpty: 'Please pick both dates.',
      tbErrNoData: 'No data in this range.',
      tbShowing: 'Showing:'
    }
  };

  /* Nhãn legend ngắn, chuẩn thuật ngữ: "> MA20 (%)" = % cổ phiếu có giá đóng cửa > MA20. */
  var SHORT_NAMES = {
    vi: {
      idx: '{IDX} (Điểm)',
      ma: function (k) { return '> ' + k + ' (%)'; },
      buy: 'Tín hiệu Mua',
      sell: 'Tín hiệu Bán',
      foreign: 'Khối ngoại (tỷ đ)'
    },
    en: {
      idx: '{IDX} (Pts)',
      ma: function (k) { return '> ' + k + ' (%)'; },
      buy: 'Buy Signal',
      sell: 'Sell Signal',
      foreign: 'Foreign Net (bn)'
    }
  };

  var LINE_WIDTH = { index: 2.5, ma: 1.6 };

  var MA_TRACES = [
    { role: 'ma10',  id: 'cb-ma10',  key: 'pct_MA10'  },
    { role: 'ma20',  id: 'cb-ma20',  key: 'pct_MA20'  },
    { role: 'ma50',  id: 'cb-ma50',  key: 'pct_MA50'  },
    { role: 'ma200', id: 'cb-ma200', key: 'pct_MA200' }
  ];

  /* ── Dò trace theo meta.role ổn định (không phụ thuộc nhãn hiển thị) ────────── */
  function roleOf(trace) {
    if (trace.meta && typeof trace.meta === 'object' && trace.meta.role) return trace.meta.role;
    var up = (trace.name || '').toUpperCase();
    var m;

    /* Thứ tự QUAN TRỌNG: tín hiệu Mua/Bán có chứa chuỗi kiểu "MA20>MA50" nên phải xét
       TRƯỚC quy tắc MA, nếu không trace "Tín hiệu Mua" sẽ bị nhận nhầm là đường MA50. */
    if (up.indexOf('PTS, LEFT AXIS') !== -1) return 'index';
    if (/\(\s*(ĐIỂM|PTS)\s*\)/.test(up)) return 'index';
    if (up.indexOf('BUY') !== -1 || up.indexOf('MUA') !== -1) return 'buy';
    if (up.indexOf('SELL') !== -1 || up.indexOf('BÁN') !== -1) return 'sell';
    if (up.indexOf('FOREIGN') !== -1 || up.indexOf('NGOẠI') !== -1) return 'foreign';

    /* Định dạng mới: "> MA50 (%)" ; định dạng cũ: "PERCENTAGE OF STOCKS > MA50 (%, ...)" */
    m = up.match(/^\s*>?\s*(MA\d+)\s*\(/);
    if (m) return m[1].toLowerCase();
    m = up.match(/STOCKS\s*>\s*(MA\d+)/);
    if (m) return m[1].toLowerCase();
    return '';
  }

  function indicesFor(gdiv, role) {
    var out = [];
    (gdiv.data || []).forEach(function (t, i) { if (roleOf(t) === role) out.push(i); });
    return out;
  }

  function tagTraces(gdiv) {
    if (!gdiv || !gdiv.data || gdiv._rolesTagged) return;
    var metas = [], any = false;
    gdiv.data.forEach(function (trace) {
      var r = roleOf(trace);
      var m = (trace.meta && typeof trace.meta === 'object') ? trace.meta : {};
      if (r && m.role !== r) { m = Object.assign({}, m, { role: r }); any = true; }
      metas.push(m);
    });
    if (any) Plotly.restyle(gdiv, { meta: metas });
    gdiv._rolesTagged = true;
  }

  function populateGroups() {
    var sel = document.getElementById('vn-group-select');
    if (!sel) return;
    var groups = (window.BREADTH_DATA && window.BREADTH_DATA.groups)
      ? Object.keys(window.BREADTH_DATA.groups)
      : Object.keys(GROUP_LABELS);
    sel.innerHTML = '';
    groups.forEach(function (g) {
      var opt = document.createElement('option');
      opt.value = g;
      opt.textContent = (GROUP_LABELS[g] && GROUP_LABELS[g][currentLang]) ? GROUP_LABELS[g][currentLang] : g;
      if (g === currentGroup) opt.selected = true;
      sel.appendChild(opt);
    });
  }

  function indexLabel(groupCode) {
    var g = window.BREADTH_DATA && window.BREADTH_DATA.groups && window.BREADTH_DATA.groups[groupCode];
    return (groupCode === 'HOSE') ? 'VN-Index' : ((g && g.index_code) || groupCode);
  }

  function fmtNum(v, d) {
    return Number(v).toLocaleString('en-US', { minimumFractionDigits: d, maximumFractionDigits: d });
  }

  /* Chuỗi ngày (YYYY-MM-DD) -> mốc ms, để Plotly nhận đúng trục thời gian. */
  function toTimes(dates) {
    return (dates || []).map(function (d) { return d + 'T00:00:00'; });
  }

  /* Ngày dữ liệu mới nhất = ngày cuối của BREADTH_DATA.dates (định dạng dd/mm/yyyy).
     Hiển thị cạnh "Truy cập lúc" để người dùng biết dữ liệu cập nhật đến ngày nào. */
  function renderDataThrough() {
    var el = document.getElementById('vn-data-through');
    if (!el) return;
    var dates = (window.BREADTH_DATA && window.BREADTH_DATA.dates) || [];
    var last = dates.length ? dates[dates.length - 1] : null;
    if (!last) { el.textContent = '–'; return; }
    var p = String(last).split('-');
    el.textContent = (p.length === 3) ? (p[2] + '/' + p[1] + '/' + p[0]) : String(last);
  }

  function renderIndexInfo(groupCode) {
    var el = document.getElementById('vn-index-info');
    if (!el) return;
    var g = window.BREADTH_DATA && window.BREADTH_DATA.groups && window.BREADTH_DATA.groups[groupCode];
    var s = g && g.index_snapshot;
    if (!s) {
      var has = g && g.index_points && g.index_points.some(function (v) { return v !== null; });
      el.style.color = theme().warn;
      el.textContent = has ? '' : ('⚠ Chưa có điểm số ' + indexLabel(groupCode) + ' (API chỉ số lỗi và lịch sử chưa được nạp)');
      return;
    }
    var th = theme();
    var up = s.change_pct >= 0;
    var color = up ? th.up : th.down;
    var d = s.date.split('-');
    var txt = '<span style="color:' + color + '">' + indexLabel(groupCode) + ' ' + fmtNum(s.close, 2) + ' ' +
      (up ? '▲ +' : '▼ ') + fmtNum(s.change, 2) + ' (' + (up ? '+' : '') + fmtNum(s.change_pct, 2) + '%)</span>';
    if (s.up != null && s.down != null) {
      txt += ' · <span style="color:' + th.up + '">' + s.up + '↑</span> ' +
             '<span style="color:' + th.textMuted + '">' + (s.no_change || 0) + '=</span> ' +
             '<span style="color:' + th.down + '">' + s.down + '↓</span>';
    }
    txt += ' · <span style="color:' + th.textMuted + '">' + d[2] + '/' + d[1] + '/' + d[0] +
      (s.is_final ? '' : ' (tạm thời)') + '</span>';
    el.style.color = color;
    el.innerHTML = txt;
  }

  /* Cắt bỏ tín hiệu Mua/Bán nằm NGOÀI khoảng ngày của biểu đồ.
     Nếu còn mốc cũ (vd 2020) trong trace, Plotly sẽ kéo `autorange` trục X về quá khứ
     và phần đầu đồ thị trống sau khi đổi nhóm ngành. */
  function clampSignals(pack, dates) {
    if (!pack || !pack.x || !pack.x.length) return { x: [], y: [] };
    var lo = dates[0], hi = dates[dates.length - 1];
    var xs = [], ys = [];
    for (var i = 0; i < pack.x.length; i++) {
      var d = pack.x[i];
      if (d >= lo && d <= hi) { xs.push(d + 'T00:00:00'); ys.push(pack.y[i]); }
    }
    return { x: xs, y: ys };
  }

  /* ── Layout nền cho Plotly.react ───────────────────────────────────────────────
     Plotly.react() với một layout KHÔNG đầy đủ sẽ RESET mọi thuộc tính không được
     truyền vào: yaxis.domain / yaxis2.domain về [0,1] -> 2 tầng chồng lên nhau và
     đường chỉ số biến mất. Vì vậy phải dựng layout từ layout hiện tại của biểu đồ. */
  var AXIS_KEYS = ['xaxis', 'xaxis2', 'yaxis', 'yaxis2', 'yaxis3'];

  function cloneLayout(gdiv) {
    var src = (gdiv && gdiv.layout) || {};
    var out = {};
    try { out = JSON.parse(JSON.stringify(src)); } catch (e) { out = {}; }

    /* Dự phòng: nếu vì lý do nào đó layout hiện tại thiếu domain 2 tầng, khôi phục
       đúng tỉ lệ 60/40 (khớp với analysis.plot_market_breadth). */
    var hasTwoTiers = out.yaxis2 && Array.isArray(out.yaxis2.domain) &&
      out.yaxis2.domain[1] < 1 && out.yaxis && out.yaxis.domain[0] > 0.2;
    if (!hasTwoTiers) {
      out.yaxis = Object.assign({}, out.yaxis, { domain: [0.418, 1.0] });
      out.yaxis2 = Object.assign({}, out.yaxis2, { domain: [0.0, 0.388] });
    }
    /* Phải XOÁ CẢ range, autorange VÀ type của trục thời gian.
       Plotly.react không tự tính lại range khi `type: "date"` + `autorange: true` đã nằm
       trong layout: nó giữ nguyên range cũ (đo được: đổi nhóm làm range phình từ
       2021-03-17 ra 2020-02-15, rộng thêm ~4 tháng mỗi lần) -> đầu đồ thị trống.
       Xoá hết thì Plotly dựng lại trục từ dữ liệu mới. */
    AXIS_KEYS.forEach(function (k) {
      if (!out[k]) return;
      delete out[k].autorange;
      delete out[k].type;
      delete out[k].range;
      delete out[k].calendar;
    });
    /* `type` cũng có thể nằm ở cấp layout (plotly 5 ghi layout.xaxis.type) */
    AXIS_KEYS.forEach(function (k) {
      if (out[k] && out[k].title) out[k].title = Object.assign({}, out[k].title);
    });
    if (out.yaxis2) {
      out.yaxis2.range = [0, 100];
      out.yaxis2.autorange = false;
      out.yaxis2.type = 'linear';
    }
    /* Trục thời gian: bắt đầu lại từ dữ liệu (autorange thật) */
    if (out.xaxis) out.xaxis.autorange = true;
    if (out.xaxis2) out.xaxis2.autorange = true;

    /* Bỏ uirevision cũ của từng trục: uirevision cố định ở cấp layout là đủ,
       uirevision riêng của trục sẽ khoá luôn autorange -> trục không cập nhật theo nhóm mới. */
    AXIS_KEYS.forEach(function (k) { if (out[k]) delete out[k].uirevision; });
    return out;
  }

  /* ── Đổi nhóm ngành: cập nhật bằng Plotly.react (mượt, không nhấp nháy) ─────── */
  function updateGroupChart(gdiv, groupCode) {
    if (!window.BREADTH_DATA || !window.BREADTH_DATA.groups || !window.BREADTH_DATA.groups[groupCode]) return;
    tagTraces(gdiv);

    var gData = window.BREADTH_DATA.groups[groupCode];
    var dates = window.BREADTH_DATA.dates;
    var times = toTimes(dates);
    var label = indexLabel(groupCode);

    /* Dữ liệu thiếu (None trong JSON) phải thành null -> Plotly cắt khoảng trống,
       không vẽ gai nhọn 0% ở đầu/cuối kỳ của nhóm mới thành lập. */
    var clean = function (arr) {
      return (arr || dates.map(function () { return null; })).map(function (v) {
        return (v === null || v === undefined || isNaN(v)) ? null : v;
      });
    };

    var maY = {
      pct_MA10: clean(gData.pct_MA10), pct_MA20: clean(gData.pct_MA20),
      pct_MA50: clean(gData.pct_MA50), pct_MA200: clean(gData.pct_MA200)
    };

    /* Cập nhật từng trace theo role, gộp 1 lần react ở cuối. */
    var traces = gdiv.data.map(function (t) { return t; });

    var maIdx = {}, idxIdx = [], buyIdx = [], sellIdx = [];
    (gdiv.data || []).forEach(function (t, i) {
      var r = roleOf(t);
      if (r === 'index') idxIdx.push(i);
      else if (r === 'buy') buyIdx.push(i);
      else if (r === 'sell') sellIdx.push(i);
      else if (/^ma\d+$/.test(r)) maIdx[r] = i;
    });

    Object.keys(maIdx).forEach(function (role) {
      var key = maVisible.hasOwnProperty(role) ? ('pct_' + role.toUpperCase()) : null;
      if (!key) return;
      var t = traces[maIdx[role]];
      traces[maIdx[role]] = Object.assign({}, t, {
        x: times, y: maY[key],
        name: (SHORT_NAMES[currentLang] || SHORT_NAMES.vi).ma(role.toUpperCase()),
        meta: Object.assign({}, t.meta, { role: role }),
        connectgaps: false,
        visible: maVisible[role] ? true : 'legendonly'
      });
    });

    var idxOHLCV = gData.index_ohlcv;
    /* customdata: [O, H, L, Vol, % > MA10, % > MA20, % > MA50, % > MA200]
       -> tooltip đường chỉ số hiện ĐỒNG THỜI điểm số + O/H/L + Vol + các MA Ratio
       người dùng đang bật. Luôn đủ 8 cột để ẩn MA nào cũng không lệch vị trí dữ liệu. */
    var MA_CD_KEYS = ['pct_MA10', 'pct_MA20', 'pct_MA50', 'pct_MA200'];
    var cd = dates.map(function (_, i) {
      var row = idxOHLCV
        ? [idxOHLCV.o[i], idxOHLCV.h[i], idxOHLCV.l[i], idxOHLCV.v[i]]
        : [null, null, null, null];
      MA_CD_KEYS.forEach(function (k) {
        var arr = gData[k];
        row.push(arr && arr[i] !== undefined ? arr[i] : null);
      });
      return row;
    });
    var idxTpl = indexHoverTpl(maVisible, label);
    idxIdx.forEach(function (i) {
      traces[i] = Object.assign({}, traces[i], {
        x: times, y: clean(gData.index_points),
        customdata: cd, hovertemplate: idxTpl,
        name: (SHORT_NAMES[currentLang] || SHORT_NAMES.vi).idx.replace('{IDX}', label),
        line: Object.assign({}, traces[i].line, { width: LINE_WIDTH.index, color: theme().indexLine }),
        connectgaps: false
      });
    });
    var buyPack = clampSignals(gData.buy, dates);
    if (buyIdx.length) {
      buyIdx.forEach(function (i) {
        traces[i] = Object.assign({}, traces[i], { x: buyPack.x, y: buyPack.y });
      });
    }
    var sellPack = clampSignals(gData.sell, dates);
    if (sellIdx.length) {
      sellIdx.forEach(function (i) {
        traces[i] = Object.assign({}, traces[i], { x: sellPack.x, y: sellPack.y });
      });
    }

    /* Layout dựng từ layout HIỆN TẠI -> giữ domain 2 tầng, màu nền, margin, legend... */
    var layout = cloneLayout(gdiv);
    var grpName = (GROUP_LABELS[groupCode] && GROUP_LABELS[groupCode][currentLang]) || groupCode;

    layout.uirevision = 'breadth';      /* cố định -> giữ zoom khi đổi nhóm */
    layout.title = Object.assign({}, layout.title, {
      text: (I18N[currentLang].titlePrefix || '').replace(/VN-Index/g, label) + ' — ' + grpName,
      font: Object.assign({}, (layout.title || {}).font, { color: theme().title })
    });
    layout.xaxis = Object.assign({}, layout.xaxis, { title: { text: '' } });
    layout.xaxis2 = Object.assign({}, layout.xaxis2, { title: { text: I18N[currentLang].xAxis } });
    layout.yaxis = Object.assign({}, layout.yaxis, {
      title: { text: I18N[currentLang].yLeft.replace(/VN-Index/g, label) }
    });
    layout.yaxis2 = Object.assign({}, layout.yaxis2, {
      title: { text: I18N[currentLang].yRight }, range: [0, 100]
    });

    Plotly.react(gdiv, traces, layout, { responsive: true, displaylogo: false });

    syncMaCheckboxes(gdiv);
    renderIndexInfo(groupCode);
    reapplyTimeRange(gdiv);   /* giữ đúng khoảng thời gian người dùng đã chọn */
  }

  /* ── Bộ lọc thời gian (hàng 2 của header điều khiển) ────────────────────────────
     Một nguồn trạng thái duy nhất cho cả 3 cách thao tác:
       • pills 1M / 3M / 6M / 1Y / 3Y / Toàn bộ  -> tính lùi N tháng tính từ ngày
         MỚI NHẤT của dữ liệu, áp dụng NGAY (không cần bấm Áp dụng);
       • tự nhập "Từ ngày" / "Đến ngày" -> bấm Áp dụng (hoặc Enter);
       • đang có "Từ ngày" > mốc mặc định đầu kỳ + bấm 1 pill -> cộng N tháng vào
         "Từ ngày" đó để điền "Đến ngày" (01/01/2020 + 3M -> 01/04/2020).
     Không cắt dữ liệu: chỉ đặt `xaxis.range` (và mirror sang xaxis2 vì matches: 'x2')
     nên zoom/pan bằng chuột + tooltip + đổi nhóm ngành vẫn hoạt động bình thường. */
  var DATA_START = null, DATA_END = null;
  var currentRange = null;          /* {lo, hi} dạng 'YYYY-MM-DD', null = toàn bộ */
  var activeSpan = null;            /* số tháng của pill đang bật, 'all' hoặc null */
  var lastAutoFrom = null;          /* giá trị ô "Từ ngày" do CODE ghi ra (không phải người dùng) */

  /* '0' + 15 = '015' -> phải lấy 2 ký tự CUỐI ('15'); lấy 2 ký tự đầu sẽ ra '01' (bug). */
  function pad2(n) { return ('0' + n).slice(-2); }

  /* 'YYYY-MM-DD' + số tháng (giữ ngày, tự kẹp cuối tháng: 31/01 + 1M -> 28/02) */
  function addMonths(iso, months) {
    var p = iso.split('-');
    var y = +p[0], m = +p[1] - 1, d = +p[2];
    var ny = y + Math.floor((m + months) / 12);
    var nm = ((m + months) % 12 + 12) % 12;
    var last = new Date(ny, nm + 1, 0).getDate();
    return ny + '-' + pad2(nm + 1) + '-' + pad2(Math.min(d, last));
  }

  /* 'YYYY-MM-DD' - số tháng (dùng cho pills: lùi từ ngày mới nhất) */
  function minusMonths(iso, months) { return addMonths(iso, -months); }

  /* Kẹp một ngày vào khoảng dữ liệu thật -> không bao giờ ra khung trống. */
  function clampDate(iso) {
    if (!iso) return iso;
    if (DATA_START && iso < DATA_START) return DATA_START;
    if (DATA_END && iso > DATA_END) return DATA_END;
    return iso;
  }

  function initDataBounds() {
    var d = (window.BREADTH_DATA && window.BREADTH_DATA.dates) || [];
    if (!d.length) return;
    DATA_START = d[0];
    DATA_END = d[d.length - 1];
  }

  function fmtVN(iso) {
    var p = iso.split('-');
    return p[2] + '/' + p[1] + '/' + p[0];
  }

  function setMsg(text, isError) {
    var el = document.getElementById('vn-tb-msg');
    if (!el) return;
    el.textContent = text || '';
    el.classList.toggle('is-error', !!isError);
  }

  /* Nhãn VI/EN cho toolbar thời gian (gọi lại mỗi lần đổi ngôn ngữ). */
  function syncTimebarUI() {
    var t = I18N[currentLang] || I18N.vi;
    var set = function (id, txt) { var el = document.getElementById(id); if (el) el.textContent = txt; };
    set('vn-tb-title', t.tbTitle);
    set('vn-tb-lbl-from', t.tbFrom);
    set('vn-tb-lbl-to', t.tbTo);
    set('vn-tb-apply', t.tbApply);

    var allBtn = document.querySelector('#vn-tb-pills .vn-pill[data-span="all"]');
    if (allBtn && t.tbAll) allBtn.textContent = t.tbAll;

    ['vn-tb-from', 'vn-tb-to'].forEach(function (id) {
      var el = document.getElementById(id);
      if (!el) return;
      if (DATA_START) el.min = DATA_START;
      if (DATA_END) el.max = DATA_END;
    });
    syncPills();
    showRangeMsg();
  }

  /* Tô sáng pill đang có hiệu lực (null = không pill nào). */
  function syncPills() {
    var pills = document.querySelectorAll('#vn-tb-pills .vn-pill');
    for (var i = 0; i < pills.length; i++) {
      var v = pills[i].getAttribute('data-span');
      var on = (activeSpan !== null) && (v === String(activeSpan));
      pills[i].classList.toggle('is-active', on);
      pills[i].setAttribute('aria-pressed', on ? 'true' : 'false');
    }
  }

  function showRangeMsg(override, isError) {
    if (override || isError) { setMsg(override, isError); return; }
    var t = I18N[currentLang] || I18N.vi;
    var r = currentRange;
    if (!r) {
      /* "Toàn bộ": vẫn hiện khoảng dữ liệu để chỗ bên phải không bị trống. */
      if (!DATA_START || !DATA_END) { setMsg(''); return; }
      r = { lo: DATA_START, hi: DATA_END };
    }
    setMsg(t.tbShowing + ' ' + fmtVN(r.lo) + ' → ' + fmtVN(r.hi));
  }

  /* Đặt khoảng thời gian lên trục X. lo/hi = null -> xem toàn bộ dữ liệu. */
  function applyTimeRange(gdiv, lo, hi) {
    if (!gdiv) return;
    initDataBounds();
    var relayout = {};
    if (lo && hi) {
      /* Plotly hiểu chuỗi ngày theo giờ ĐỊA PHƯƠNG của máy người xem -> mốc bị lệch
         nửa ngày ở múi giờ âm. Dùng mốc UTC tính sẵn (ms) cho chắc chắn. */
      relayout['xaxis.range'] = [Date.parse(lo + 'T00:00:00Z'), Date.parse(hi + 'T00:00:00Z')];
      relayout['xaxis2.range'] = relayout['xaxis.range'];
      relayout['xaxis.autorange'] = false;
      relayout['xaxis2.autorange'] = false;
    } else {
      /* autorange trên trục date: Plotly tự bao trọn dữ liệu của cả 2 tầng. */
      relayout['xaxis.autorange'] = true;
      relayout['xaxis2.autorange'] = true;
    }
    currentRange = (lo && hi) ? { lo: lo, hi: hi } : null;
    Plotly.relayout(gdiv, relayout);
    showRangeMsg();
  }

  /* Điền 2 ô ngày theo khoảng đang xem. force=true -> ghi đè cả khi đã có giá trị. */
  function fillDateInputs(gdiv, force) {
    initDataBounds();
    if (!DATA_START) return;
    var r = currentRange || rangeFromAxis(gdiv) || { lo: DATA_START, hi: DATA_END };
    var from = document.getElementById('vn-tb-from');
    var to = document.getElementById('vn-tb-to');
    if (from && (force || !from.value)) { from.value = clampDate(r.lo); lastAutoFrom = from.value; }
    if (to && (force || !to.value)) to.value = clampDate(r.hi);
  }

  /* Đảo ngược range hiện tại của Plotly -> điền lại ô ngày, để bấm "Áp dụng" lần nữa
     không làm nhảy khung sau khi người dùng đã zoom bằng chuột. */
  function rangeFromAxis(gdiv) {
    var ax = gdiv && gdiv.layout && gdiv.layout.xaxis;
    if (!ax || !ax.range || ax.range.length < 2) return null;
    var toIso = function (v) {
      var d = (v instanceof Date) ? v : new Date(v);
      return d.getUTCFullYear() + '-' + pad2(d.getUTCMonth() + 1) + '-' + pad2(d.getUTCDate());
    };
    return { lo: toIso(ax.range[0]), hi: toIso(ax.range[1]) };
  }

  /* Áp dụng khoảng người dùng tự nhập trong 2 ô ngày. */
  function applyTypedRange(gdiv) {
    var t = I18N[currentLang] || I18N.vi;
    var from = document.getElementById('vn-tb-from');
    var to = document.getElementById('vn-tb-to');
    var lo = from ? from.value : '';
    var hi = to ? to.value : '';
    if (!lo || !hi) { showRangeMsg(t.tbErrEmpty, true); return false; }
    if (lo > hi) { showRangeMsg(t.tbErrOrder, true); return false; }
    lo = clampDate(lo);
    hi = clampDate(hi);
    /* Tự nhập tay: pill vẫn được tô sáng nếu khoảng nhập TRÙNG đúng khoảng của pill đó. */
    activeSpan = matchSpan(lo, hi);
    syncPills();
    if (from) from.value = lo;
    if (to) to.value = hi;
    applyTimeRange(gdiv, lo, hi);
    return true;
  }

  /* Khoảng (lo, hi) có trùng đúng khoảng của một pill không -> để tô sáng lại. */
  function matchSpan(lo, hi) {
    if (!DATA_START) return null;
    if (lo === DATA_START && hi === DATA_END) return 'all';
    var spans = [1, 3, 6, 12, 36];
    for (var i = 0; i < spans.length; i++) {
      if (addMonths(lo, spans[i]) === hi) return spans[i];
    }
    return null;
  }

  /* Bấm pill nhanh: N tháng -> tính lùi từ ngày mới nhất; 'all' -> xem toàn bộ. */
  function applySpanPill(gdiv, span) {
    initDataBounds();
    applyTimeRange(gdiv, null, null);       /* xoá cảnh báo cũ + reset khung */
    if (!DATA_START) return;

    if (span === 'all') {
      activeSpan = 'all';
      fillDateInputs(gdiv, true);
      showRangeMsg();
      syncPills();
      return;
    }

    var months = parseInt(span, 10) || 3;

    /* Điều kiện 3 trong yêu cầu: người dùng đã chọn RIÊNG một "Từ ngày" cụ thể
       (khác mốc đầu kỳ) -> cộng N tháng vào chính ngày đó thay vì tính lùi từ cuối kỳ.
       Điều kiện này tính lại mỗi lần bấm pill vì afterApplying ta reset ô ngày. */
    var fromEl = document.getElementById('vn-tb-from');
    var typedFrom = fromEl ? fromEl.value : '';
    /* "Tự chọn" = khác mốc đầu kỳ VÀ khác giá trị do code vừa điền (kể cả khi người
       dùng chọn một ngày TRƯỚC vùng dữ liệu, vd 01/01/2020). */
    var userPickedStart = !!typedFrom && !!DATA_START &&
      typedFrom !== DATA_START && typedFrom !== lastAutoFrom;

    var lo, hi;
    if (userPickedStart) {
      /* Cộng N tháng vào "Từ ngày" người dùng chọn, rồi mới kẹp vào dữ liệu; kẹp xong
         nếu khoảng bị rỗng (mốc nằm trước vùng dữ liệu) thì tính N tháng từ mốc đã kẹp. */
      lo = clampDate(typedFrom);
      hi = clampDate(addMonths(typedFrom, months));
      if (hi <= lo) hi = clampDate(addMonths(lo, months));
    } else {
      hi = DATA_END;
      lo = clampDate(minusMonths(DATA_END, months));
    }
    activeSpan = months;
    applyTimeRange(gdiv, lo, hi);
    fillDateInputs(gdiv, true);
    syncPills();
  }

  /* Sau khi đổi nhóm ngành: Plotly.react dựng lại trục X theo dữ liệu mới, nên phải
     áp lại khoảng người dùng đã chọn (nếu có) để không bị "nhảy" về toàn bộ. */
  function reapplyTimeRange(gdiv) {
    if (!currentRange) return;
    applyTimeRange(gdiv, currentRange.lo, currentRange.hi);
  }

  function restyleTraces(gdiv) {
    if (!gdiv || !gdiv.data) return;
    var sn = SHORT_NAMES[currentLang] || SHORT_NAMES.vi;
    var idxLabel = indexLabel(currentGroup);
    var names = [];
    gdiv.data.forEach(function (t) {
      var role = roleOf(t);
      var nm = t.name || '';
      if (role === 'index') nm = sn.idx.replace('{IDX}', idxLabel);
      else if (/^ma\d+$/.test(role)) nm = sn.ma(role.toUpperCase());
      else if (role === 'buy') nm = sn.buy;
      else if (role === 'sell') nm = sn.sell;
      else if (role === 'foreign') nm = sn.foreign;
      names.push(nm);
    });
    var changed = [];
    gdiv.data.forEach(function (t, i) { if (names[i] !== (t.name || '')) changed.push(i); });
    if (changed.length) {
      Plotly.restyle(gdiv, { name: changed.map(function (i) { return names[i]; }) }, changed);
    }
    var mi = [], mw = [], ii = [], iw = [];
    gdiv.data.forEach(function (t, i) {
      var role = roleOf(t);
      if (/^ma\d+$/.test(role)) { mi.push(i); mw.push(LINE_WIDTH.ma); }
      else if (role === 'index') { ii.push(i); iw.push(LINE_WIDTH.index); }
    });
    if (mi.length) Plotly.restyle(gdiv, { 'line.width': mw }, mi);
    if (ii.length) {
      var idxColors = ii.map(function () { return theme().indexLine; });
      Plotly.restyle(gdiv, { 'line.width': iw, 'line.color': idxColors }, ii);
    }
  }

  function syncMaCheckboxes(gdiv) {
    MA_TRACES.forEach(function (m) {
      var cb = document.getElementById(m.id);
      if (cb) cb.checked = !!maVisible[m.role];
    });
  }

  /* Tooltip của trace chỉ số chỉ in những MA đang bật (checkbox).
     Cần chạy lại mỗi khi đổi checkbox/legend, và sau mỗi lần đổi nhóm (updateGroupChart
     dựng lại hovertemplate). */
  function refreshIndexHover(gdiv) {
    if (!gdiv || !gdiv.data) return;
    var idx = indicesFor(gdiv, 'index');
    if (!idx.length) return;
    var state = { ma10: !!maVisible.ma10, ma20: !!maVisible.ma20,
                  ma50: !!maVisible.ma50, ma200: !!maVisible.ma200 };
    Plotly.restyle(gdiv, { hovertemplate: indexHoverTpl(state, indexLabel(currentGroup)) }, idx);
  }

  /* Áp trạng thái ẩn/hiện đã ghi nhớ cho mọi trace > MA. */
  function applyMaVisibility(gdiv) {
    if (!gdiv || !gdiv.data) return;
    MA_TRACES.forEach(function (m) {
      var idx = indicesFor(gdiv, m.role);
      if (idx.length) {
        Plotly.restyle(gdiv, { visible: maVisible[m.role] ? true : 'legendonly' }, idx);
      }
    });
  }

  function applyLayout(gdiv) {
    var t = I18N[currentLang];
    var grpName = (GROUP_LABELS[currentGroup] && GROUP_LABELS[currentGroup][currentLang]) || currentGroup;
    var th = theme();
    Plotly.relayout(gdiv, {
      'title.text': t.titlePrefix.replace(/VN-Index/g, indexLabel(currentGroup)) + ' — ' + grpName,
      'title.font.color': th.title,
      'title.font.size': 18,
      'title.x': 0.01,
      'title.xanchor': 'left',
      /* Nền biểu đồ đồng bộ nền trang: light trắng, dark slate #0f172a. */
      'paper_bgcolor': th.bg,
      'plot_bgcolor': th.bg,
      'font.color': th.axis,
      'font.size': 13,
      /* shared_xaxes: chỉ tầng dưới cùng hiện nhãn trục X */
      'xaxis.title.text': '',
      'xaxis.gridcolor': th.grid,
      'xaxis.tickfont.color': th.axis,
      'xaxis.title.font.color': th.axis,
      'xaxis.linecolor': th.border,
      'xaxis.zerolinecolor': th.border,
      'xaxis2.title.text': t.xAxis,
      'xaxis2.gridcolor': th.grid,
      'xaxis2.tickfont.color': th.axis,
      'xaxis2.title.font.color': th.axis,
      'xaxis2.linecolor': th.border,
      'xaxis2.zerolinecolor': th.border,
      'yaxis.title.text': t.yLeft.replace(/VN-Index/g, indexLabel(currentGroup)),
      'yaxis.tickfont.color': th.axis,
      'yaxis.title.font.color': th.axis,
      'yaxis.linecolor': th.border,
      'yaxis.zerolinecolor': th.border,
      'yaxis2.title.text': t.yRight,
      'yaxis2.range': [0, 100],
      'yaxis2.gridcolor': th.grid,
      'yaxis2.tickfont.color': th.axis,
      'yaxis2.title.font.color': th.axis,
      'yaxis2.linecolor': th.border,
      'yaxis2.zerolinecolor': th.border,
      /* Legend: dark dùng nền #1e293b + viền #334155 + chữ #e2e8f0 (không còn nền trắng). */
      'legend.orientation': 'h',
      'legend.yanchor': 'bottom',
      'legend.y': 1.02,
      'legend.xanchor': 'left',
      'legend.x': 0,
      'legend.font.size': 13,
      'legend.font.color': th.legendText,
      'legend.bgcolor': th.legendBg,
      'legend.bordercolor': th.legendBorder,
      'legend.borderwidth': 1,
      'legend.itemwidth': 30,
      /* Tooltip hover: dark dùng card tối, không để nền trắng lạc lõng. */
      'hoverlabel.bgcolor': th.card,
      'hoverlabel.bordercolor': th.border,
      'hoverlabel.font.color': th.textPrimary,
      'margin.t': 96,
      'margin.b': 64,
      'margin.l': 8,
      'margin.r': 8,
      'xaxis.automargin': true,
      'yaxis.automargin': true,
      'yaxis2.automargin': true,
      /* Tooltip gộp cả 2 tầng: rê ở tầng giá hay tầng breadth đều thấy cùng một bảng. */
      'hovermode': 'x unified',
      'xaxis.tickfont.size': 12,
      'yaxis.tickfont.size': 12,
      'yaxis2.tickfont.size': 12,
      'modebar.remove': ['logo']
    });
    /* Tầng khối ngoại (nếu có): đồng bộ lưới/chữ trục Y thứ ba. */
    if (gdiv.layout && gdiv.layout.yaxis3) {
      Plotly.relayout(gdiv, {
        'yaxis3.gridcolor': th.grid,
        'yaxis3.tickfont.color': th.axis,
        'yaxis3.title.font.color': th.axis,
        'yaxis3.linecolor': th.border,
        'yaxis3.zerolinecolor': th.border
      });
    }
    tagTraces(gdiv);
    restyleTraces(gdiv);
    refreshIndexHover(gdiv);
    syncMaCheckboxes(gdiv);
  }

  function applyUI(gdiv) {
    var t = I18N[currentLang];
    var lg = document.getElementById('lbl-group');
    var lm = document.getElementById('lbl-ma');
    var lb = document.getElementById('vn-lang-toggle');
    var tb = document.getElementById('vn-theme-toggle');
    if (lg) lg.textContent = t.lblGroup;
    if (lm) lm.textContent = t.lblMa;
    if (lb) lb.textContent = t.langBtn;
    if (tb) tb.textContent = isDark ? '☀️ Light' : '🌙 Dark';
    var hint = document.getElementById('vn-hint-text');
    if (hint && t.hoverHint) hint.textContent = t.hoverHint;
    var al = document.getElementById('vn-access-label');
    if (al && t.accessLabel) al.textContent = t.accessLabel;
    var dl = document.getElementById('vn-data-label');
    if (dl && t.dataThroughLabel) dl.textContent = t.dataThroughLabel;
    renderDataThrough();
    document.body.classList.toggle('dark-mode', isDark);
    populateGroups();
    syncTimebarUI();
    if (gdiv) applyLayout(gdiv);
    renderIndexInfo(currentGroup);
  }

  function bindMaCheckbox(gdiv, m) {
    var cb = document.getElementById(m.id);
    if (!cb) return;
    cb.addEventListener('change', function () {
      maVisible[m.role] = !!cb.checked;           // ghi nhớ lựa chọn
      var idx = indicesFor(gdiv, m.role);
      if (idx.length) {
        Plotly.restyle(gdiv, { visible: cb.checked ? true : 'legendonly' }, idx);
      }
      refreshIndexHover(gdiv);
    });
  }

  /* ── Sự kiện bộ lọc thời gian ────────────────────────────────────────────────── */
  function bindTimebar(gdiv) {
    if (!document.getElementById('vn-timebar')) return;
    initDataBounds();
    syncTimebarUI();
    fillDateInputs(gdiv, false);
    showRangeMsg();

    /* a) Pills: áp dụng NGAY, không cần bấm Áp dụng */
    var pills = document.querySelectorAll('#vn-tb-pills .vn-pill');
    for (var i = 0; i < pills.length; i++) {
      (function (btn) {
        btn.addEventListener('click', function () {
          applySpanPill(gdiv, btn.getAttribute('data-span'));
        });
      })(pills[i]);
    }

    /* b) Tự nhập ngày -> nút Áp dụng / Enter */
    var apply = document.getElementById('vn-tb-apply');
    if (apply) {
      apply.addEventListener('click', function () { applyTypedRange(gdiv); });
    }
    ['vn-tb-from', 'vn-tb-to'].forEach(function (id) {
      var el = document.getElementById(id);
      if (!el) return;
      el.addEventListener('keydown', function (e) {
        if (e.key === 'Enter') { e.preventDefault(); applyTypedRange(gdiv); }
      });
      el.addEventListener('change', function () {
        /* Khoảng vừa bị sửa tay -> pill đang bật không còn khớp nữa, bỏ tô sáng. */
        if (activeSpan !== null) { activeSpan = null; syncPills(); }
      });
    });
  }

  var tries = 0;
  var timer = setInterval(function () {
    var gd = document.querySelector('.js-plotly-plot');
    if (gd && gd.data && gd.data.length > 0) {
      clearInterval(timer);
      tagTraces(gd);

      MA_TRACES.forEach(function (m) { bindMaCheckbox(gd, m); });

      var sel = document.getElementById('vn-group-select');
      if (sel) {
        sel.addEventListener('change', function () {
          currentGroup = sel.value;
          updateGroupChart(gd, currentGroup);
        });
      }

      var themeBtn = document.getElementById('vn-theme-toggle');
      if (themeBtn) {
        themeBtn.addEventListener('click', function () { isDark = !isDark; applyUI(gd); });
      }

      var langBtn = document.getElementById('vn-lang-toggle');
      if (langBtn) {
        langBtn.addEventListener('click', function () {
          currentLang = (currentLang === 'vi') ? 'en' : 'vi';
          applyUI(gd);
        });
      }

      /* Bấm legend cũng bật/tắt -> đồng bộ lại checkbox + trạng thái ghi nhớ. */
      if (typeof gd.on === 'function') {
        gd.on('plotly_legendclick', function () {
          setTimeout(function () {
            MA_TRACES.forEach(function (m) {
              var idx = indicesFor(gd, m.role);
              if (!idx.length) return;
              maVisible[m.role] = gd.data[idx[0]].visible !== 'legendonly' && gd.data[idx[0]].visible !== false;
              var cb = document.getElementById(m.id);
              if (cb) cb.checked = maVisible[m.role];
            });
            refreshIndexHover(gd);
          }, 60);
        });
      }

      bindTimebar(gd);
      applyMaVisibility(gd);
      applyUI(gd);
      refreshIndexHover(gd);
      renderIndexInfo(currentGroup);
    } else if (++tries >= 100) {
      clearInterval(timer);
    }
  }, 100);
})();
</script>
"""


def escape_text(text):
    """Escape `&`, `<`, `>` để chèn an toàn vào HTML (tránh `&` trần trong <title>)."""
    return (
        text.replace("&", "&amp;")
        .replace("<", "&lt;")
        .replace(">", "&gt;")
    )


def _head_span(html):
    """Trả về (start, end) của phần nội dung <head>...</head>; (-1, -1) nếu không có."""
    m = re.search(r"<head[^>]*>", html, flags=re.IGNORECASE)
    if not m:
        return -1, -1
    close = re.search(r"</head\s*>", html[m.end():], flags=re.IGNORECASE)
    if not close:
        return m.end(), m.end()
    return m.end(), m.end() + close.start()


def set_page_title(html, title):
    """Ghi <title> vào DUY NHẤT <head>.

    Lỗi cũ: `re.sub(r"<title>.*?</title>", ..., count=1)` chạy trên toàn file. Chart do
    plotly sinh ra không có <title> trong <head>, nhưng plotly.min.js có sẵn một chuỗi
    SVG logo `" <title>plotly-logomark</title>", ...`. Regex cũ vì thế ghi đè chính
    <title> nằm trong SVG đó bằng một chuỗi chứa `&` trần
    ("...VN-Index & MA Ratio Analysis..."), làm hỏng XML của SVG → trình duyệt hiện
    banner đỏ "error on line 1 at column 247: Unexpected token inside entity".

    Ở đây chỉ thay <title> nằm trong <head>, và luôn escape nội dung.
    """
    safe = escape_text(title)
    tag = f"<title>{safe}</title>"

    start, end = _head_span(html)
    if start < 0:
        # Không có <head>: chèn ngay sau <html> (hoặc đầu file).
        if re.search(r"<html[^>]*>", html, flags=re.IGNORECASE):
            return re.sub(r"(<html[^>]*>)", lambda m: f"{m.group(1)}\n<head>\n{tag}", html, count=1)
        return f"{tag}\n{html}"

    head = html[start:end]
    if re.search(r"<title\b", head, flags=re.IGNORECASE):
        head = re.sub(r"<title\b[^>]*>.*?</title\s*>", tag, head, count=1, flags=re.IGNORECASE | re.DOTALL)
    else:
        head = f"\n{tag}{head}"
    return html[:start] + head + html[end:]


VIEWPORT_META = '<meta name="viewport" content="width=device-width, initial-scale=1.0" />'


def ensure_head_meta(html, meta=VIEWPORT_META):
    """Bảo đảm `<meta name="viewport">` có trong <head> (idempotent).

    Thiếu viewport -> mobile/tablet render ở layout ~980px rồi thu nhỏ cả trang,
    chữ điều khiển và biểu đồ bị bé tí.
    """
    start, end = _head_span(html)
    if start < 0:
        return html
    head = html[start:end]
    key = 'name="viewport"'
    if key in head.lower() or key in head:
        return html
    return html[:start] + "\n" + meta + html[start:]


def ensure_doctype(html):
    """Thêm <!DOCTYPE html> nếu thiếu (plotly sinh ra `<html>` trần)."""
    stripped = html.lstrip("\ufeff \t\r\n")
    if stripped[:15].lower().startswith("<!doctype html"):
        return html
    return "<!DOCTYPE html>\n" + stripped


def main():
    if not SRC.exists():
        print(f"ERROR: {SRC} not found. Run 'python analysis.py --build' first.", file=sys.stderr)
        sys.exit(1)

    html = SRC.read_text(encoding="utf-8")

    # 1. Inject / update <title> and STYLE_BLOCK in <head>
    html = set_page_title(html, PAGE_TITLE)
    html = ensure_head_meta(html)
    html = html.replace("</head>", f"{STYLE_BLOCK}\n</head>", 1)

    # 2. Wrap chart inside #main-content and inject TOP_BAR (header hợp nhất: nhóm/MA + thời gian)
    top_bar = TOP_BAR.replace("{TIME_TOOLBAR}", TIME_TOOLBAR)
    html = re.sub(r"(<body[^>]*>)", lambda m: f"{m.group(1)}\n{top_bar}\n<div id=\"main-content\">", html, count=1)

    # 3. Load groups JSON if available
    if not GROUPS_JSON.exists():
        # Trước đây ghi "null" -> trang mất toàn bộ nhóm ngành và đường chỉ số. Giờ từ chối ghi đè.
        print(f"LỖI: thiếu {GROUPS_JSON}. KHÔNG ghi đè {DEST} bằng dữ liệu rỗng. "
              "Hãy chạy workflow 'VN-Index and MA Ratio Analysis' (nó tạo và commit file này).")
        sys.exit(1)
    groups_json_str = GROUPS_JSON.read_text(encoding="utf-8")

    published_str = datetime.now(VN).strftime("%d/%m/%Y %H:%M:%S")
    bottom = (
        BOTTOM_SNIPPET
        .replace("{published}", published_str)
        .replace("{groups_json}", groups_json_str)
    )

    html = re.sub(r"</body>", lambda _: f"</div>\n{bottom}\n</body>", html, count=1)

    # 4. Chuẩn hoá doctype (trang thiếu doctype -> trình duyệt ở quirks mode)
    html = ensure_doctype(html)

    DEST.parent.mkdir(parents=True, exist_ok=True)
    DEST.write_text(html, encoding="utf-8")
    print(f"Successfully built {DEST} ({len(html):,} bytes)")


if __name__ == "__main__":
    main()
