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
  ③ Footer: "📅 Data published at: ... (UTC+7) — © FTU-Kudo"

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
    --bg-page: #ffffff;
    --bg-bar: #f7f7f7;
    --bg-footer: #fafafa;
    --border-color: #dddddd;
    --text-main: #222222;
    --text-muted: #555555;
    --text-footer: #888888;
    --control-bg: #ffffff;
    --control-border: #cccccc;
  }
  body.dark-mode {
    --bg-page: #111827;
    --bg-bar: #1f2937;
    --bg-footer: #1f2937;
    --border-color: #374151;
    --text-main: #f3f4f6;
    --text-muted: #d1d5db;
    --text-footer: #9ca3af;
    --control-bg: #374151;
    --control-border: #4b5563;
  }
  * { box-sizing: border-box; }
  /* Khoá trục ngang: không cho trang rộng hơn viewport (nguyên nhân "thu nhỏ toàn trang"). */
  html, body {
    margin: 0; padding: 0; width: 100%; max-width: 100%;
    overflow-x: hidden; overflow-y: auto;
    background: var(--bg-page); color: var(--text-main);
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
    padding: 10px 16px; background: var(--bg-bar);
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
    background: var(--control-bg); color: var(--text-main);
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
    background: var(--bg-footer); border-top: 1px solid var(--border-color);
  }
  @media (max-width: 860px) {
    #vn-topbar { padding: 8px 12px; font-size: 13px; gap: 8px 12px; }
    .vn-select, .vn-btn { font-size: 13px; }
    .vn-ma-label { font-size: 13px; }
    #main-content { padding: 0; }
    #main-content .js-plotly-plot,
    #main-content .plotly-graph-div { height: clamp(520px, 70vh, 820px) !important; }
  }
  @media (max-width: 520px) {
    .vn-info, .vn-muted { white-space: normal !important; }
    .vn-select { max-width: 100%; }
  }
</style>
"""

TOP_BAR = """\
<div id="vn-topbar">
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
      &#128336;&nbsp;Accessed at:&nbsp;<strong><span id="vn-access-time">&#8211;</span></strong>
    </div>
  </div>
</div>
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
    var p  = function (n) { return ('0' + n).slice(0, 2); };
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

  /* Trạng thái hiển thị của từng đường > MA, GHI NHỚ khi đổi nhóm ngành.
     Mặc định: chỉ bật > MA50 và > MA200. */
  var maVisible = { ma10: false, ma20: false, ma50: true, ma200: true };

  /* ── Tooltip của trace chỉ số: O / H / L + Vol + các MA Ratio đang bật ──────────────
     Một nguồn duy nhất cho cả lúc đổi nhóm (updateGroupChart) lẫn lúc bấm checkbox
     (refreshIndexHover) -> không thể lệch nhau. customdata luôn 8 cột theo thứ tự
     [O, H, L, Vol, pct_MA10, pct_MA20, pct_MA50, pct_MA200] nên ẩn MA nào cũng đúng. */
  var OHLC_COLORS = { o: '#2563eb', h: '#16a34a', l: '#dc2626' };
  /* Vol: tím đậm — nổi bật, không trùng màu O/H/L và không trùng 4 màu đường MA. */
  var VOL_COLOR = '#7c3aed';
  var ohlcRow = '<span style="color:' + OHLC_COLORS.o + '"><b>O</b> %{customdata[0]:,.2f}</span>' +
                ' &nbsp;·&nbsp; <span style="color:' + OHLC_COLORS.h + '"><b>H</b> %{customdata[1]:,.2f}</span>' +
                ' &nbsp;·&nbsp; <span style="color:' + OHLC_COLORS.l + '"><b>L</b> %{customdata[2]:,.2f}</span>';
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
    return '<b>' + lab + '</b> %{y:,.2f}<br>' + ohlcRow +
           '<br><span style="color:' + VOL_COLOR + '"><b>Vol</b> %{customdata[3]:,.0f}</span>' +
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
      hoverHint: 'Rê chuột để xem chỉ số + MA Ratio'
    },
    en: {
      lblGroup: 'Sector / Index:',
      lblMa: 'Share > MA:',
      titlePrefix: '📊 Market Breadth: VN-Index & Ratio of Stocks Above MA',
      xAxis: 'Timeline',
      yLeft: 'VN-Index (Index Points)',
      yRight: 'Stocks above MA (%)',
      langBtn: '🌐 EN',
      hoverHint: 'Hover to see index + MA ratio'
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

  function renderIndexInfo(groupCode) {
    var el = document.getElementById('vn-index-info');
    if (!el) return;
    var g = window.BREADTH_DATA && window.BREADTH_DATA.groups && window.BREADTH_DATA.groups[groupCode];
    var s = g && g.index_snapshot;
    if (!s) {
      var has = g && g.index_points && g.index_points.some(function (v) { return v !== null; });
      el.style.color = '#b45309';
      el.textContent = has ? '' : ('⚠ Chưa có điểm số ' + indexLabel(groupCode) + ' (API chỉ số lỗi và lịch sử chưa được nạp)');
      return;
    }
    var up = s.change_pct >= 0;
    var color = up ? '#16a34a' : '#dc2626';
    var d = s.date.split('-');
    var txt = indexLabel(groupCode) + ' ' + fmtNum(s.close, 2) + ' ' + (up ? '▲ +' : '▼ ') +
      fmtNum(s.change, 2) + ' (' + (up ? '+' : '') + fmtNum(s.change_pct, 2) + '%)';
    if (s.up != null && s.down != null) txt += ' · ' + s.up + '↑ ' + (s.no_change || 0) + '= ' + s.down + '↓';
    txt += ' · ' + d[2] + '/' + d[1] + '/' + d[0] + (s.is_final ? '' : ' (tạm thời)');
    el.style.color = color;
    el.textContent = txt;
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
        line: Object.assign({}, traces[i].line, { width: LINE_WIDTH.index }),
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
      font: Object.assign({}, (layout.title || {}).font, { color: isDark ? '#f3f4f6' : '#222222' })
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
    if (ii.length) Plotly.restyle(gdiv, { 'line.width': iw }, ii);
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
    var bg = isDark ? '#111827' : '#ffffff';
    var fg = isDark ? '#f3f4f6' : '#222222';
    var grid = isDark ? '#374151' : '#cccccc';
    Plotly.relayout(gdiv, {
      'title.text': t.titlePrefix.replace(/VN-Index/g, indexLabel(currentGroup)) + ' — ' + grpName,
      'title.font.color': fg,
      'title.font.size': 18,
      'title.x': 0.01,
      'title.xanchor': 'left',
      'paper_bgcolor': bg,
      'plot_bgcolor': bg,
      'font.color': fg,
      'font.size': 13,
      /* shared_xaxes: chỉ tầng dưới cùng hiện nhãn trục X */
      'xaxis.title.text': '',
      'xaxis.gridcolor': grid,
      'xaxis2.title.text': t.xAxis,
      'xaxis2.gridcolor': grid,
      'yaxis.title.text': t.yLeft.replace(/VN-Index/g, indexLabel(currentGroup)),
      'yaxis2.title.text': t.yRight,
      'yaxis2.range': [0, 100],
      'yaxis2.gridcolor': grid,
      /* Legend nằm TRÊN vùng vẽ, không bao giờ đè lên nhãn trục X. */
      'legend.orientation': 'h',
      'legend.yanchor': 'bottom',
      'legend.y': 1.02,
      'legend.xanchor': 'left',
      'legend.x': 0,
      'legend.font.size': 13,
      'legend.itemwidth': 30,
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
    tagTraces(gdiv);
    restyleTraces(gdiv);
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
    document.body.classList.toggle('dark-mode', isDark);
    populateGroups();
    if (gdiv) applyLayout(gdiv);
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

    # 2. Wrap chart inside #main-content and inject TOP_BAR
    html = re.sub(r"(<body[^>]*>)", lambda m: f"{m.group(1)}\n{TOP_BAR}\n<div id=\"main-content\">", html, count=1)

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
