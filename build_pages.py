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

    <span class="vn-info" style="margin-left:2px;" id="lbl-ma">&#x2705; &#272;&#432;&#7901;ng MA:</span>

    <label class="vn-ma-label">
      <input type="checkbox" id="cb-ma10" style="width:15px;height:15px;cursor:pointer;accent-color:#17becf;">
      <span style="color:#17becf;font-weight:700;">&#9644; MA10</span>
    </label>

    <label class="vn-ma-label">
      <input type="checkbox" id="cb-ma20" checked style="width:15px;height:15px;cursor:pointer;accent-color:#d62728;">
      <span style="color:#d62728;font-weight:700;">&#9644; MA20</span>
    </label>

    <label class="vn-ma-label">
      <input type="checkbox" id="cb-ma50" checked style="width:15px;height:15px;cursor:pointer;accent-color:#2ca02c;">
      <span style="color:#2ca02c;font-weight:700;">&#9644; MA50</span>
    </label>

    <label class="vn-ma-label">
      <input type="checkbox" id="cb-ma200" style="width:15px;height:15px;cursor:pointer;accent-color:#ff7f0e;">
      <span style="color:#ff7f0e;font-weight:700;">&#9644; MA200</span>
    </label>
  </div>

  <!-- Right: Theme toggle + Language toggle + Access time -->
  <div class="vn-ctrl-group">
    <button id="vn-theme-toggle" class="vn-btn" type="button">&#127769; Dark</button>
    <button id="vn-lang-toggle" class="vn-btn" type="button">&#127760; VI</button>
    <div id="vn-index-info" class="vn-info"></div>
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
    var p  = function (n) { return ('0' + n).slice(-2); };
    return p(v.getDate()) + '/' + p(v.getMonth() + 1) + '/' + v.getFullYear()
         + ' ' + p(v.getHours()) + ':' + p(v.getMinutes()) + ':' + p(v.getSeconds())
         + ' (UTC+7)';
  }
  var el = document.getElementById('vn-access-time');
  if (el) el.textContent = toVN(new Date());
})();

/* ── 2. Sector/Index Selector, Theme (Light/Dark), Language (VI default / EN), MA Toggles ── */
(function () {
  var currentLang = 'vi';
  var isDark = false;
  var currentGroup = 'HOSE';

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
      lblMa: '&#x2705; Đường MA:',
      titlePrefix: '📊 Độ rộng thị trường: VN-Index & Tỷ lệ cổ phiếu vượt MA',
      xAxis: 'Thời gian',
      yLeft: 'VN-Index (Điểm)',
      yRight: 'Tỷ lệ (%)',
      langBtn: '🌐 VI'
    },
    en: {
      lblGroup: 'Sector / Index:',
      lblMa: '&#x2705; Show MA lines:',
      titlePrefix: '📊 Market Breadth: VN-Index & Ratio of Stocks Above MA',
      xAxis: 'Timeline',
      yLeft: 'VN-Index (Index Points)',
      yRight: 'Percentage (%)',
      langBtn: '🌐 EN'
    }
  };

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
      var lbl = (GROUP_LABELS[g] && GROUP_LABELS[g][currentLang]) ? GROUP_LABELS[g][currentLang] : g;
      opt.textContent = lbl;
      if (g === currentGroup) opt.selected = true;
      sel.appendChild(opt);
    });
  }

  /* Nhãn legend giờ là chuỗi ngắn ("MA20 (%)", "Tín hiệu Mua"...) nên KHÔNG thể dò trace
     bằng tên gốc của plotly nữa. Mỗi trace được gắn một "role" ổn định (meta.role) và mọi
     thao tác (restyle/ẩn hiện/đổi nhóm) đều dò theo role này. */
  var KW_ROLE = {
    'STOCKS > MA10':  'ma10',
    'STOCKS > MA20':  'ma20',
    'STOCKS > MA50':  'ma50',
    'STOCKS > MA200': 'ma200',
    'PTS, LEFT AXIS': 'index',
    'BUY SIGNAL':     'buy',
    'SELL SIGNAL':    'sell'
  };

  function roleOf(trace) {
    if (trace.meta && typeof trace.meta === 'object' && trace.meta.role) return trace.meta.role;
    var up = (trace.name || '').toUpperCase();
    var m = up.match(/STOCKS > (MA\d+)/) || up.match(/^(MA\d+)\s*\(/);
    if (m) return (m[1].indexOf('MA') === 0 ? m[1] : 'MA' + m[1]).toLowerCase();
    if (/PTS, LEFT AXIS|\(ĐIỂM\)|\(PTS\)/.test(up)) return 'index';
    if (up.indexOf('BUY') !== -1 || up.indexOf('MUA') !== -1) return 'buy';
    if (up.indexOf('SELL') !== -1 || up.indexOf('BÁN') !== -1) return 'sell';
    if (up.indexOf('FOREIGN') !== -1 || up.indexOf('NGOẠI') !== -1) return 'foreign';
    return '';
  }

  /* Gắn role cho từng trace, chạy đúng một lần (trước mọi thao tác restyle/đổi tên). */
  function tagTraces(gdiv) {
    if (!gdiv || !gdiv.data || gdiv._rolesTagged) return;
    var metas = [];
    var any = false;
    gdiv.data.forEach(function (trace) {
      var r = roleOf(trace);
      var m = (trace.meta && typeof trace.meta === 'object') ? trace.meta : {};
      if (r && m.role !== r) { m = Object.assign({}, m, { role: r }); any = true; }
      metas.push(m);
    });
    if (any) Plotly.restyle(gdiv, { meta: metas });
    gdiv._rolesTagged = true;
  }

  function findTraceIndices(gdiv, kw) {
    var want = KW_ROLE[kw] || String(kw).toLowerCase();
    var indices = [];
    (gdiv.data || []).forEach(function (trace, i) {
      if (roleOf(trace) === want) indices.push(i);
    });
    return indices;
  }

  function indexLabel(groupCode) {
    var g = window.BREADTH_DATA && window.BREADTH_DATA.groups && window.BREADTH_DATA.groups[groupCode];
    return (groupCode === 'HOSE') ? 'VN-Index' : ((g && g.index_code) || groupCode);
  }

  function fmtNum(v, d) {
    return Number(v).toLocaleString('en-US', { minimumFractionDigits: d, maximumFractionDigits: d });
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

  function updateGroupChart(gdiv, groupCode) {
    if (!window.BREADTH_DATA || !window.BREADTH_DATA.groups || !window.BREADTH_DATA.groups[groupCode]) return;
    tagTraces(gdiv);
    var gData = window.BREADTH_DATA.groups[groupCode];
    var dates = window.BREADTH_DATA.dates;
    var maKeys = [
      { kw: 'STOCKS > MA10',  key: 'pct_MA10'  },
      { kw: 'STOCKS > MA20',  key: 'pct_MA20'  },
      { kw: 'STOCKS > MA50',  key: 'pct_MA50'  },
      { kw: 'STOCKS > MA200', key: 'pct_MA200' }
    ];
    maKeys.forEach(function (m) {
      var idxs = findTraceIndices(gdiv, m.kw);
      if (idxs.length > 0 && gData[m.key]) {
        Plotly.restyle(gdiv, { x: [dates], y: [gData[m.key]] }, idxs);
      }
    });

    // Điểm số CHÍNH CỦA chỉ số đang chọn (VN-Index / VN30 / VNREAL ...) thay cho đường VN-Index cố định
    var label = indexLabel(groupCode);
    var idxTrace = findTraceIndices(gdiv, 'PTS, LEFT AXIS');
    if (idxTrace.length > 0 && gData.index_points) {
      var oh = gData.index_ohlcv;
      var cd = oh ? dates.map(function (_, i) { return [oh.o[i], oh.h[i], oh.l[i], oh.v[i]]; }) : null;
      var tpl = '<b>' + label + '</b> %{y:,.2f}<br>O %{customdata[0]:,.2f} · H %{customdata[1]:,.2f} · L %{customdata[2]:,.2f}' +
                '<br>Vol %{customdata[3]:,.0f}<extra></extra>';
      Plotly.restyle(gdiv, { x: [dates], y: [gData.index_points], name: [label + ' (Pts, left axis)'],
                             customdata: [cd], hovertemplate: [tpl] }, idxTrace);
    }
    // Tín hiệu Mua/Bán đặt đúng tại điểm số của chỉ số đang chọn
    var buyT = findTraceIndices(gdiv, 'BUY SIGNAL');
    if (buyT.length > 0 && gData.buy) Plotly.restyle(gdiv, { x: [gData.buy.x], y: [gData.buy.y] }, buyT);
    var sellT = findTraceIndices(gdiv, 'SELL SIGNAL');
    if (sellT.length > 0 && gData.sell) Plotly.restyle(gdiv, { x: [gData.sell.x], y: [gData.sell.y] }, sellT);

    renderIndexInfo(groupCode);
    applyLayout(gdiv);
  }

  /* Nhãn legend ngắn, dễ quét mắt: "MA10 (%)" thay vì "Percentage of Stocks > MA10 (%, right axis)". */
  var SHORT_NAMES = {
    vi: {
      idx: '{IDX} (Điểm)',
      ma: function (k) { return k + ' (%)'; },
      buy: 'Tín hiệu Mua',
      sell: 'Tín hiệu Bán',
      foreign: 'Khối ngoại (tỷ đ)'
    },
    en: {
      idx: '{IDX} (Pts)',
      ma: function (k) { return k + ' (%)'; },
      buy: 'Buy Signal',
      sell: 'Sell Signal',
      foreign: 'Foreign Net (bn)'
    }
  };

  /* Độ dày đường: VN-Index nổi bật (2.5), các đường MA mảnh (1.4). */
  var LINE_WIDTH = { index: 2.5, ma: 1.4 };

  function restyleTraces(gdiv) {
    if (!gdiv || !gdiv.data) return;
    var sn = SHORT_NAMES[currentLang] || SHORT_NAMES.vi;
    var idxLabel = indexLabel(currentGroup);
    var names = [];
    var maWidths = [], maIdxs = [];
    var idxWidths = [], idxIdxs = [];

    gdiv.data.forEach(function (trace, i) {
      var role = roleOf(trace);
      var newName = trace.name || '';

      if (role === 'index') {
        newName = sn.idx.replace('{IDX}', idxLabel);
        idxIdxs.push(i); idxWidths.push(LINE_WIDTH.index);
      } else if (/^ma\d+$/.test(role)) {
        newName = sn.ma(role.toUpperCase());
        maIdxs.push(i); maWidths.push(LINE_WIDTH.ma);
      } else if (role === 'buy') {
        newName = sn.buy;
      } else if (role === 'sell') {
        newName = sn.sell;
      } else if (role === 'foreign') {
        newName = sn.foreign;
      }

      names.push(newName);
    });

    var changed = [];
    gdiv.data.forEach(function (t, i) {
      if (names[i] !== (t.name || '')) changed.push(i);
    });
    if (changed.length) {
      Plotly.restyle(gdiv, { name: changed.map(function (i) { return names[i]; }) }, changed);
    }
    if (idxIdxs.length) Plotly.restyle(gdiv, { 'line.width': idxWidths }, idxIdxs);
    if (maIdxs.length) Plotly.restyle(gdiv, { 'line.width': maWidths }, maIdxs);
  }

  /* Đồng bộ checkbox MA với trạng thái visible của trace (legend cũng bấm được). */
  function syncMaCheckboxes(gdiv) {
    [
      { id: 'cb-ma10',  kw: 'STOCKS > MA10'  },
      { id: 'cb-ma20',  kw: 'STOCKS > MA20'  },
      { id: 'cb-ma50',  kw: 'STOCKS > MA50'  },
      { id: 'cb-ma200', kw: 'STOCKS > MA200' }
    ].forEach(function (ma) {
      var cb = document.getElementById(ma.id);
      if (!cb) return;
      var idxs = findTraceIndices(gdiv, ma.kw);
      if (!idxs.length) return;
      cb.checked = gdiv.data[idxs[0]].visible !== 'legendonly' && gdiv.data[idxs[0]].visible !== false;
    });
  }

  /* Mặc định chỉ bật VN-Index + MA20 + MA50; MA10 / MA200 để "legendonly". */
  function applyMaVisibility(gdiv) {
    [
      { id: 'cb-ma10',  kw: 'STOCKS > MA10'  },
      { id: 'cb-ma20',  kw: 'STOCKS > MA20'  },
      { id: 'cb-ma50',  kw: 'STOCKS > MA50'  },
      { id: 'cb-ma200', kw: 'STOCKS > MA200' }
    ].forEach(function (ma) {
      var cb = document.getElementById(ma.id);
      if (!cb) return;
      var idxs = findTraceIndices(gdiv, ma.kw);
      if (idxs.length) {
        Plotly.restyle(gdiv, { visible: cb.checked ? true : 'legendonly' }, idxs);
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
      'xaxis.title.text': t.xAxis,
      'xaxis.gridcolor': grid,
      'yaxis.title.text': t.yLeft.replace(/VN-Index/g, indexLabel(currentGroup)),
      'yaxis2.title.text': t.yRight,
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
      'xaxis.tickfont.size': 12,
      'yaxis.tickfont.size': 12,
      'yaxis2.tickfont.size': 12,
      /* Bỏ logo Plotly ở góc biểu đồ cho gọn (nút zoom/về mặc định vẫn giữ). */
      'modebar.remove': ['logo'],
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
    if (lm) lm.innerHTML = t.lblMa;
    if (lb) lb.textContent = t.langBtn;
    if (tb) tb.textContent = isDark ? '☀️ Light' : '🌙 Dark';
    document.body.classList.toggle('dark-mode', isDark);
    populateGroups();
    if (gdiv) applyLayout(gdiv);
  }

  var tries = 0;
  var timer = setInterval(function () {
    var gd = document.querySelector('.js-plotly-plot');
    if (gd && gd.data && gd.data.length > 0) {
      clearInterval(timer);

      [
        { id: 'cb-ma10',  kw: 'STOCKS > MA10'  },
        { id: 'cb-ma20',  kw: 'STOCKS > MA20'  },
        { id: 'cb-ma50',  kw: 'STOCKS > MA50'  },
        { id: 'cb-ma200', kw: 'STOCKS > MA200' }
      ].forEach(function (ma) {
        var cb = document.getElementById(ma.id);
        if (!cb) return;
        cb.addEventListener('change', function () {
          var indices = findTraceIndices(gd, ma.kw);
          if (indices.length > 0) {
            Plotly.restyle(gd, { visible: [cb.checked ? true : 'legendonly'] }, indices);
          }
        });
      });

      var sel = document.getElementById('vn-group-select');
      if (sel) {
        sel.addEventListener('change', function () {
          currentGroup = sel.value;
          updateGroupChart(gd, currentGroup);
        });
      }

      var themeBtn = document.getElementById('vn-theme-toggle');
      if (themeBtn) {
        themeBtn.addEventListener('click', function () {
          isDark = !isDark;
          applyUI(gd);
        });
      }

      var langBtn = document.getElementById('vn-lang-toggle');
      if (langBtn) {
        langBtn.addEventListener('click', function () {
          currentLang = (currentLang === 'vi') ? 'en' : 'vi';
          applyUI(gd);
        });
      }

      tagTraces(gd);
      // Trạng thái ban đầu: MA10/MA200 ẩn ("legendonly") theo checkbox mặc định.
      applyMaVisibility(gd);

      // Bấm vào legend cũng bật/tắt -> cập nhật lại checkbox cho khớp.
      if (typeof gd.on === 'function') {
        gd.on('plotly_legendclick', function () {
          setTimeout(function () { syncMaCheckboxes(gd); }, 60);
        });
      }

      applyUI(gd);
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
