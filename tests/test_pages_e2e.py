"""
Teste E2E cho `docs/index.html`: nạp trang thật vào một DOM ảo (jsdom + Plotly thật) rồi
đổi nhóm ngành, kiểm tra đường chỉ số vẫn được vẽ.

Vì sao cần: lỗi 12/2026 — `Plotly.react(gd, traces, PARTIAL_LAYOUT)` làm Plotly RESET
`yaxis.domain` / `yaxis2.domain` về [0,1] ⇒ hai tầng chồng lên nhau và **đường chỉ số
biến mất** sau khi đổi nhóm (kể cả khi quay lại VN-Index). Test tĩnh không bắt được lỗi này;
phải chạy Plotly thật.

Chỉ chạy khi có `node` + `jsdom` + `@napi-rs/canvas` (cài bằng `npm i`), nếu không thì skip
để không phá CI Python.
"""
import json
import os
import re
import shutil
import subprocess
import tempfile

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DOCS = os.path.join(ROOT, "docs", "index.html")
NODE_MODULES = os.environ.get("ARENA_NODE_MODULES", "/tmp/node_modules")


def _has_deps():
    if not shutil.which("node"):
        return False
    for pkg in ("jsdom", "@napi-rs/canvas"):
        if not os.path.isdir(os.path.join(NODE_MODULES, pkg)):
            return False
    return os.path.exists(DOCS)


pytestmark = pytest.mark.skipif(
    not _has_deps(), reason="cần node + jsdom + @napi-rs/canvas để chạy E2E",
)

SCRIPT = r"""
const {JSDOM} = require(process.env.NM + '/jsdom');
const {createCanvas} = require(process.env.NM + '/@napi-rs/canvas');
const fs = require('fs');

const html = fs.readFileSync(process.env.PAGE, 'utf8');
const dom = new JSDOM(html, {
  runScripts: 'dangerously', pretendToBeVisual: true, url: 'https://x.test/',
  beforeParse(w) {
    w.URL.createObjectURL = () => 'blob:fake';
    w.URL.revokeObjectURL = () => {};
    w.HTMLCanvasElement.prototype.getContext = function (type) {
      try { const c = createCanvas(this.width || 800, this.height || 600); return c.getContext(type); }
      catch (e) { return null; }
    };
    w.ResizeObserver = class { observe() {} unobserve() {} disconnect() {} };
    w.requestAnimationFrame = (cb) => setTimeout(() => cb(Date.now()), 0);
  }
});
const w = dom.window;
const errors = [];
w.addEventListener('error', (e) => errors.push(String(e.message)));

function snapshot() {
  const gd = w.document.querySelector('.js-plotly-plot');
  if (!gd || !gd._fullLayout) return null;
  const fl = gd._fullLayout;
  const lines = [...gd.querySelectorAll('g.scatterlayer > g.trace')]
    .map((g) => { const p = g.querySelector('path.js-line'); return p && p.getAttribute('d') ? p.getAttribute('d').length : 0; });
  const idx = (gd.data || []).find((t) => /Pts|Điểm/.test(t.name || ''));
  // Ngày sớm nhất của MỌI trace -> nếu có mốc cũ hơn điểm đầu dữ liệu thì autorange trục X
  // sẽ bị kéo ngược và phần đầu đồ thị trống.
  let earliest = null;
  (gd.data || []).forEach((t) => (t.x || []).forEach((v) => {
    const d = String(v).slice(0, 10);
    if (d && (!earliest || d < earliest)) earliest = d;
  }));
  const plotLeft = fl.xaxis._offset;
  const firstPx = fl.xaxis.d2p ? (() => {
    try { return fl.xaxis.d2p(new Date(idx.x[0])); } catch (e) { return null; }
  })() : null;
  return {
    yDomain: fl.yaxis.domain, y2Domain: fl.yaxis2.domain,
    y2Range: fl.yaxis2.range,
    xRange: fl.xaxis.range.map((v) => String(v).slice(0, 10)),
    earliestX: earliest,
    dataStart: idx ? String(idx.x[0]).slice(0, 10) : null,
    firstPointPx: firstPx, plotLeft: plotLeft,
    indexPoints: idx ? idx.y.filter((v) => v !== null && v !== undefined).length : -1,
    indexLineLen: lines[0] || 0,
    names: (gd.data || []).map((t) => t.name),
    xTitle: fl.xaxis.title.text, x2Title: fl.xaxis2.title.text,
  };
}

async function hoverSnapshot(w) {
  const gd = w.document.querySelector('.js-plotly-plot');
  await w.Plotly.Fx.hover(gd, [{ curveNumber: 0, pointNumber: 700 }]);
  await new Promise((r) => setTimeout(r, 450));
  const tip = gd.querySelector('.hoverlayer');
  if (!tip) return null;
  const spans = [...tip.querySelectorAll('tspan')].map((t) => ({
    text: t.textContent.trim(), style: t.getAttribute('style') || '',
  }));
  return { spans, raw: tip.textContent || '' };
}

const out = {};
setTimeout(() => {
  out.init = snapshot();
  const sel = w.document.getElementById('vn-group-select');
  const seq = ['VNSML', 'HOSE', 'VN30', 'HOSE', 'HOSE'];
  let i = 0;
  (function step() {
    if (i >= seq.length) {
      hoverSnapshot(w).then((h) => {
        out.hover = h;
        out.errors = errors;
        console.log(JSON.stringify(out));
        process.exit(0);
      });
      return;
    }
    const g = seq[i++];
    sel.value = g;
    sel.dispatchEvent(new w.Event('change'));
    setTimeout(() => { out[g + '_' + i] = snapshot(); step(); }, 1100);
  })();
}, 2500);
"""


TIMEBAR_SCRIPT = r"""
const {JSDOM} = require(process.env.NM + '/jsdom');
const {createCanvas} = require(process.env.NM + '/@napi-rs/canvas');
const fs = require('fs');
const dom = new JSDOM(fs.readFileSync(process.env.PAGE, 'utf8'), {
  runScripts: 'dangerously', pretendToBeVisual: true, url: 'https://x.test/',
  beforeParse(w) {
    w.URL.createObjectURL = () => 'blob:fake';
    w.URL.revokeObjectURL = () => {};
    w.HTMLCanvasElement.prototype.getContext = function (type) {
      try { const c = createCanvas(1200, 800); return c.getContext(type); } catch (e) { return null; }
    };
    w.ResizeObserver = class { observe() {} unobserve() {} disconnect() {} };
    w.requestAnimationFrame = (cb) => setTimeout(() => cb(1), 0);
  }
});
const w = dom.window, D = w.document;
const errors = [];
w.addEventListener('error', (e) => errors.push(String(e.message)));
const sleep = (ms) => new Promise((r) => setTimeout(r, ms));
const ymd = (v) => {
  const d = new Date(v);
  return d.getUTCFullYear() + '-' + String(d.getUTCMonth() + 1).padStart(2, '0') + '-' + String(d.getUTCDate()).padStart(2, '0');
};
const gd = () => D.querySelector('.js-plotly-plot');
const xRange = () => (gd().layout.xaxis.range || []).map(ymd);
const activePills = () => [...D.querySelectorAll('#vn-tb-pills .vn-pill')]
  .filter((b) => b.classList.contains('is-active')).map((b) => b.textContent.trim());
const msg = () => D.getElementById('vn-tb-msg').textContent;
const pill = (label) => {
  const b = [...D.querySelectorAll('#vn-tb-pills .vn-pill')].find((x) => x.textContent.trim() === label);
  b.click();
};
const setDate = (id, v) => {
  const el = D.getElementById(id);
  el.value = v;
  el.dispatchEvent(new w.Event('change'));
};
const inputs = () => [D.getElementById('vn-tb-from').value, D.getElementById('vn-tb-to').value];

const out = { steps: {} };
setTimeout(async () => {
  out.hasBar = !!D.getElementById('vn-timebar');
  out.barInsideHeader = !!D.querySelector('#vn-topbar #vn-timebar');
  out.barBeforeChart = D.body.innerHTML.indexOf('id="vn-timebar"') < D.body.innerHTML.indexOf('id="main-content"');
  out.legacyModeSelectGone = !D.getElementById('vn-tb-mode') && !D.getElementById('vn-tb-reset');
  out.min = D.getElementById('vn-tb-from').min;
  out.max = D.getElementById('vn-tb-from').max;
  out.heights = {
    select: w.getComputedStyle(D.querySelector('.vn-select')).height,
    btn: w.getComputedStyle(D.getElementById('vn-tb-apply')).height,
    dateField: w.getComputedStyle(D.querySelector('.vn-date-field')).height,
    fontBtn: w.getComputedStyle(D.getElementById('vn-tb-apply')).fontSize,
  };
  out.defaultRange = xRange();
  out.defaultMsg = msg();
  out.accessLabelVi = D.getElementById('vn-access-label').textContent;
  out.dataLabelVi = D.getElementById('vn-data-label').textContent;
  out.dataThroughVi = D.getElementById('vn-data-through').textContent;

  // (a) pills: bấm là áp dụng ngay
  pill('3M');
  await sleep(650);
  out.steps.pill3 = { x: xRange(), inputs: inputs(), active: activePills(), msg: msg() };
  pill('1Y');
  await sleep(650);
  out.steps.pill1Y = { x: xRange(), inputs: inputs(), active: activePills() };

  // (b) tự nhập khoảng + Áp dụng
  setDate('vn-tb-from', '2024-01-01');
  setDate('vn-tb-to', '2024-06-30');
  D.getElementById('vn-tb-apply').click();
  await sleep(650);
  out.steps.typed = { x: xRange(), active: activePills(), msg: msg() };

  // (3) đã chọn Từ ngày 01/01/2024 rồi bấm [3M] -> Đến = 01/04/2024, áp dụng ngay
  pill('3M');
  await sleep(650);
  out.steps.startPlus3M = { x: xRange(), inputs: inputs(), active: activePills() };

  // Từ ngày = mốc đầu kỳ -> tính lùi từ ngày mới nhất
  setDate('vn-tb-from', out.min);
  pill('6M');
  await sleep(650);
  out.steps.defaultStart6M = { x: xRange(), inputs: inputs() };

  // Toàn bộ
  pill('Toàn bộ');
  await sleep(650);
  out.steps.all = { x: xRange(), active: activePills(), msg: msg() };

  // ngày ngược -> lỗi, không đổi khung
  const before = xRange();
  setDate('vn-tb-from', '2025-01-01');
  setDate('vn-tb-to', '2020-01-01');
  D.getElementById('vn-tb-apply').click();
  await sleep(500);
  out.steps.error = {
    unchanged: JSON.stringify(xRange()) === JSON.stringify(before),
    msg: msg(), isError: D.getElementById('vn-tb-msg').classList.contains('is-error'),
  };

  // đổi nhóm ngành -> giữ khoảng
  setDate('vn-tb-from', '2024-01-01');
  setDate('vn-tb-to', '2024-12-31');
  D.getElementById('vn-tb-apply').click();
  await sleep(500);
  const kept = xRange();
  const sel = D.getElementById('vn-group-select');
  sel.value = 'VN30'; sel.dispatchEvent(new w.Event('change'));
  await sleep(1700);
  out.steps.afterGroup = { kept: kept, now: xRange() };

  // EN + dark
  D.getElementById('vn-lang-toggle').click();
  await sleep(500);
  out.steps.en = {
    title: D.getElementById('vn-tb-title').textContent,
    from: D.getElementById('vn-tb-lbl-from').textContent,
    apply: D.getElementById('vn-tb-apply').textContent,
    all: D.querySelector('.vn-pill[data-span="all"]').textContent,
  };
  out.accessLabelEn = D.getElementById('vn-access-label').textContent;
  out.dataLabelEn = D.getElementById('vn-data-label').textContent;
  out.dataThroughEn = D.getElementById('vn-data-through').textContent;
  D.getElementById('vn-theme-toggle').click();
  await sleep(700);
  const L = gd().layout;
  const idxTrace = (gd().data || []).find((t) => /Pts|Điểm/.test(t.name || ''));
  out.steps.dark = {
    pillsBg: w.getComputedStyle(D.getElementById('vn-tb-pills')).backgroundColor,
    applyBg: w.getComputedStyle(D.getElementById('vn-tb-apply')).backgroundColor,
    bodyBg: w.getComputedStyle(D.body).backgroundColor,
    topbarBg: w.getComputedStyle(D.getElementById('vn-topbar')).backgroundColor,
    dateBg: w.getComputedStyle(D.querySelector('.vn-date-field')).backgroundColor,
    dateRadius: w.getComputedStyle(D.querySelector('.vn-date-field')).borderRadius,
    pillsRadius: w.getComputedStyle(D.getElementById('vn-tb-pills')).borderRadius,
    paper: L.paper_bgcolor, plot: L.plot_bgcolor,
    legendBg: L.legend && L.legend.bgcolor,
    legendBorder: L.legend && L.legend.bordercolor,
    legendFont: L.legend && L.legend.font && L.legend.font.color,
    xGrid: L.xaxis && L.xaxis.gridcolor,
    y2Grid: L.yaxis2 && L.yaxis2.gridcolor,
    xTick: L.xaxis && L.xaxis.tickfont && L.xaxis.tickfont.color,
    yTick: L.yaxis && L.yaxis.tickfont && L.yaxis.tickfont.color,
    titleColor: L.title && L.title.font && L.title.font.color,
    hoverBg: L.hoverlabel && L.hoverlabel.bgcolor,
    indexLine: idxTrace && idxTrace.line && idxTrace.line.color,
    indexInfoHtml: D.getElementById('vn-index-info').innerHTML,
  };
  out.accessTime = D.getElementById('vn-access-time').textContent;
  out.footerCentered = w.getComputedStyle(D.querySelector('.vn-footer')).textAlign;

  // tooltip vẫn chạy sau khi lọc
  const tip = gd().querySelector('.hoverlayer');
  await w.Plotly.Fx.hover(gd(), [{ curveNumber: 0, pointNumber: 900 }]);
  await sleep(450);
  const h = gd().querySelector('.hoverlayer .hovertext');
  out.steps.tooltip = h ? h.textContent.replace(/\s+/g, ' ').trim() : '';

  out.errors = errors;
  console.log(JSON.stringify(out));
  process.exit(0);
}, 3000);
"""


def _run_script(script_src):
    with tempfile.NamedTemporaryFile("w", suffix=".js", delete=False) as fh:
        fh.write(script_src)
        script = fh.name
    env = dict(os.environ, NM=NODE_MODULES, PAGE=DOCS)
    try:
        proc = subprocess.run(["node", script], capture_output=True, text=True, timeout=180, env=env)
    finally:
        os.unlink(script)
    lines = [ln for ln in proc.stdout.splitlines() if ln.strip().startswith("{")]
    assert lines, f"node không trả JSON:\nSTDOUT={proc.stdout[-2000:]}\nSTDERR={proc.stderr[-2000:]}"
    return json.loads(lines[-1])


@pytest.fixture(scope="module")
def timebar():
    return _run_script(TIMEBAR_SCRIPT)


def test_timebar_in_unified_header_above_chart(timebar):
    """Yêu cầu 1: bộ lọc thời gian nằm trong header điều khiển, TRÊN biểu đồ."""
    assert timebar["hasBar"]
    assert timebar["barInsideHeader"], "phải nằm trong #vn-topbar"
    assert timebar["barBeforeChart"], "phải nằm trước #main-content"
    assert timebar["legacyModeSelectGone"], "dropdown chọn chế độ + nút Xem toàn bộ cũ phải bị bỏ"


def test_timebar_controls_uniform_metrics(timebar):
    """Yêu cầu 4: đồng bộ chiều cao 32px và cỡ chữ 13px."""
    h = timebar["heights"]
    assert h["select"] == "32px" and h["btn"] == "32px" and h["dateField"] == "32px"
    assert h["fontBtn"] == "13px"
    assert timebar["footerCentered"] == "center"


def test_timebar_quick_pick_pills_apply_immediately(timebar):
    """Yêu cầu 2c: bấm 1M/3M/... áp dụng ngay, pill active được tô sáng."""
    p3 = timebar["steps"]["pill3"]
    assert p3["active"] == ["3M"]
    lo, hi = p3["x"]
    assert hi == timebar["max"], "3M phải kết thúc ở ngày mới nhất của dữ liệu"
    assert lo == timebar["steps"]["pill3"]["inputs"][0]
    assert p3["inputs"] == p3["x"], "ô ngày phải cập nhật theo pill"
    assert timebar["steps"]["pill1Y"]["active"] == ["1Y"]
    assert timebar["steps"]["pill1Y"]["x"][1] == timebar["max"]


def test_timebar_typed_range_applies(timebar):
    t = timebar["steps"]["typed"]
    assert t["x"] == ["2024-01-01", "2024-06-30"]
    assert t["active"] == []


def test_timebar_start_date_plus_quick_pick(timebar):
    """Yêu cầu 3: đã chọn Từ ngày 01/01/2024 + bấm [3M] -> Đến = 01/04/2024."""
    st = timebar["steps"]["startPlus3M"]
    assert st["x"] == ["2024-01-01", "2024-04-01"], st
    assert st["inputs"] == st["x"]
    assert st["active"] == ["3M"]


def test_timebar_default_start_counts_back_from_latest(timebar):
    """Yêu cầu 3: Từ ngày ở mặc định đầu kỳ -> tính lùi N tháng từ ngày mới nhất."""
    d = timebar["steps"]["defaultStart6M"]
    assert d["x"][1] == timebar["max"], d
    assert d["x"][0] > timebar["min"], d


def test_timebar_show_all_pill(timebar):
    a = timebar["steps"]["all"]
    assert a["active"] == ["Toàn bộ"]
    assert a["x"][0] <= timebar["min"] and a["x"][1] >= timebar["max"]
    assert timebar["min"] in a["msg"].replace("/", "-") or "\u2192" in a["msg"]


def test_timebar_rejects_reversed_dates(timebar):
    e = timebar["steps"]["error"]
    assert e["unchanged"], "ngày ngược không được đổi khung"
    assert e["isError"], "phải hiện cảnh báo đỏ"
    assert "tr" in e["msg"].lower()


def test_timebar_range_survives_group_switch(timebar):
    g = timebar["steps"]["afterGroup"]
    assert g["now"] == g["kept"], "đổi nhóm ngành phải giữ khoảng thời gian đã chọn"


def test_timebar_translates_and_themes(timebar):
    en = timebar["steps"]["en"]
    assert "Time range" in en["title"]
    assert en["apply"] == "Apply" and en["all"] == "All"
    assert en["from"].startswith("From")
    dark = timebar["steps"]["dark"]
    assert dark["pillsBg"] == "rgb(15, 23, 42)"     # --seg-bg dark #0f172a
    assert dark["applyBg"] != "rgb(37, 99, 235)"   # accent sáng hơn ở dark mode
    assert dark["bodyBg"] == "rgb(15, 23, 42)"     # --bg-main #0f172a
    assert dark["topbarBg"] == "rgb(30, 41, 59)"   # --bg-card #1e293b
    assert dark["dateBg"] == "rgb(30, 41, 59)"     # --bg-input #1e293b
    assert dark["dateRadius"] == "6px" and dark["pillsRadius"] == "6px"


def test_dark_mode_plotly_layout_has_no_white_strays(timebar):
    """Dark Mode: Plotly nền/legend/lưới/chữ + đường chỉ số phải theo slate, không nền trắng."""
    dark = timebar["steps"]["dark"]
    assert dark["paper"] == "#0f172a" and dark["plot"] == "#0f172a"
    assert dark["legendBg"] == "#1e293b", dark
    assert dark["legendBorder"] == "#334155"
    assert dark["legendFont"] == "#e2e8f0"
    assert dark["xGrid"] == "rgba(148, 163, 184, 0.12)"
    assert dark["y2Grid"] == "rgba(148, 163, 184, 0.12)"
    assert dark["xTick"] == "#cbd5e1" and dark["yTick"] == "#cbd5e1"
    assert dark["titleColor"] == "#f8fafc"
    assert dark["hoverBg"] == "#1e293b"
    assert dark["indexLine"] == "#c084fc", "đường VN-Index dark phải tím sáng"
    # trạng thái: đỏ sáng #f87171 / xanh lá #4ade80 / xám #cbd5e1 (không dùng màu light)
    html = dark["indexInfoHtml"]
    assert "#f87171" in html or "#4ade80" in html, html
    assert "#cbd5e1" in html, html


def test_tooltip_still_works_after_filtering(timebar):
    tip = timebar["steps"]["tooltip"]
    assert tip and "Vol" in tip, tip
    assert ("MA50" in tip) or ("MA200" in tip), tip


def test_access_time_day_not_truncated(timebar):
    """Hồi quy thật: pad2 cũ ('0'+15).slice(0,2) = '01' -> ngày 15 hiện thành 01."""
    from datetime import datetime, timedelta, timezone
    txt = timebar["accessTime"]
    m = re.match(r"(\d{2})/(\d{2})/(\d{4}) (\d{2}):(\d{2}):(\d{2}) \(UTC\+7\)", txt)
    assert m, txt
    vn_now = datetime.now(timezone(timedelta(hours=7)))
    assert int(m.group(1)) == vn_now.day, f"ngày hiển thị sai: {txt} (hôm nay {vn_now.day})"
    assert int(m.group(2)) == vn_now.month, f"tháng hiển thị sai: {txt}"
    assert int(m.group(3)) == vn_now.year


def test_access_label_vietnamese_and_data_through(timebar):
    """VI phải là 'Truy cập lúc:'; ngày dữ liệu mới nhất hiện ở cả VI và EN."""
    assert timebar["accessLabelVi"] == "🕐 Truy cập lúc:", timebar["accessLabelVi"]
    assert timebar["dataLabelVi"] == "📅 Dữ liệu đến:", timebar["dataLabelVi"]
    assert timebar["accessLabelEn"] == "🕐 Accessed at:", timebar["accessLabelEn"]
    assert timebar["dataLabelEn"] == "📅 Data through:", timebar["dataLabelEn"]
    # ngày dữ liệu = ngày cuối của BREADTH_DATA.dates, định dạng dd/mm/yyyy
    assert timebar["dataThroughVi"] == "03/12/2026", timebar["dataThroughVi"]
    assert timebar["dataThroughEn"] == timebar["dataThroughVi"]


def test_timebar_no_js_errors(timebar):
    assert not timebar.get("errors"), timebar.get("errors")


def _run_page():
    with tempfile.NamedTemporaryFile("w", suffix=".js", delete=False) as fh:
        fh.write(SCRIPT)
        script = fh.name
    env = dict(os.environ, NM=NODE_MODULES, PAGE=DOCS)
    try:
        proc = subprocess.run(["node", script], capture_output=True, text=True, timeout=180, env=env)
    finally:
        os.unlink(script)
    lines = [ln for ln in proc.stdout.splitlines() if ln.strip().startswith("{")]
    assert lines, f"node không trả JSON:\nSTDOUT={proc.stdout[-2000:]}\nSTDERR={proc.stderr[-2000:]}"
    return json.loads(lines[-1])


@pytest.fixture(scope="module")
def page():
    return _run_page()


def test_no_js_errors(page):
    assert not page.get("errors"), page.get("errors")


def test_index_line_visible_after_switching_groups(page):
    """Trọng tâm hồi quy: đường chỉ số phải còn sau MỌI lần đổi nhóm."""
    snaps = {k: v for k, v in page.items() if isinstance(v, dict) and "yDomain" in v}
    assert len(snaps) >= 5
    for name, s in snaps.items():
        assert s["indexPoints"] > 1000, f"{name}: mất dữ liệu chỉ số"
        assert s["indexLineLen"] > 500, f"{name}: đường chỉ số không được vẽ (path rỗng)"


def test_two_tiers_never_collapse(page):
    """yaxis.domain / yaxis2.domain phải giữ nguyên tỉ lệ ~60/40 sau khi đổi nhóm."""
    snaps = {k: v for k, v in page.items() if isinstance(v, dict) and "yDomain" in v}
    for name, s in snaps.items():
        y1, y2 = s["yDomain"], s["y2Domain"]
        assert y1[0] > 0.2, f"{name}: tầng giá bị reset domain {y1}"
        assert y2[1] < 0.6, f"{name}: tầng breadth bị reset domain {y2}"
        assert list(s["y2Range"]) == [0, 100], f"{name}: trục breadth không còn 0–100"


def test_index_title_follows_group(page):
    """Quay lại HOSE phải hiện lại VN-Index (không kẹt tên nhóm trước)."""
    snaps = {k: v for k, v in page.items() if isinstance(v, dict) and "yDomain" in v}
    names = [n for s in snaps.values() for n in s["names"] if n and ("Điểm" in n or "Pts" in n)]
    assert any("VN-Index" in n for n in names), names
    assert any("VNSML" in n for n in names), names


def test_x_axis_title_only_on_bottom_tier(page):
    for name, s in ((k, v) for k, v in page.items() if isinstance(v, dict) and "yDomain" in v):
        assert s["xTitle"] in ("", None), f"{name}: tầng trên không được có nhãn trục X"


def test_no_trace_starts_before_data_window(page):
    """Hồi quy: trace có mốc 2020 (tín hiệu Mua/Bán cũ) làm Plotly kéo trục X về quá khứ."""
    snaps = {k: v for k, v in page.items() if isinstance(v, dict) and "yDomain" in v}
    for name, s in snaps.items():
        assert s["earliestX"] >= s["dataStart"], (
            f"{name}: có dữ liệu sớm hơn điểm bắt đầu ({s['earliestX']} < {s['dataStart']}) "
            "-> trục X sẽ bị kéo ngược, đầu đồ thị trống"
        )


def test_x_range_stays_in_current_window(page):
    """Sau mỗi lần đổi nhóm, range trục X không được phình ra ngoài khoảng 2021+."""
    snaps = {k: v for k, v in page.items() if isinstance(v, dict) and "yDomain" in v}
    for name, s in snaps.items():
        lo, hi = s["xRange"]
        assert lo >= s["dataStart"][:7] + "-01" or lo >= "2021-01-01", f"{name}: range trục X lùi về {lo}"
        assert hi <= "2028-01-01", f"{name}: range trục X vượt quá xa ({hi})"


def test_first_point_rendered_at_plot_edge(page):
    """Điểm dữ liệu đầu tiên phải nằm ở mép trái vùng vẽ (không bị đẩy ra ngoài -> trống đầu)."""
    snaps = {k: v for k, v in page.items() if isinstance(v, dict) and "yDomain" in v}
    for name, s in snaps.items():
        assert s["firstPointPx"] is not None
        gap = s["firstPointPx"] - s["plotLeft"]
        assert -10 <= gap <= 25, f"{name}: điểm đầu lệch {gap:.1f}px so với mép trái vùng vẽ"


def test_tooltip_ohlc_uses_three_colors(page):
    """Tooltip phải tô 3 màu khác nhau cho O / H / L (yêu cầu UX)."""
    hover = page.get("hover")
    assert hover, "không lấy được tooltip"
    styles = " ".join(sp["style"] for sp in hover["spans"])
    for color in ("#2563eb", "#16a34a", "#dc2626"):
        assert color in styles, f"thiếu màu {color} trong tooltip"


def test_tooltip_shows_index_and_ma_ratio_together(page):
    """Yêu cầu UX: một tooltip hiện ĐỒNG THỜI điểm chỉ số và tỷ lệ % vượt MA đang bật."""
    raw = page["hover"]["raw"]
    styles = " ".join(sp["style"] for sp in page["hover"]["spans"])
    # mặc định chỉ bật MA50 + MA200 -> tooltip chỉ có 2 dòng MA
    # "> MA200" chứa "> MA20" -> loại trừ bằng ranh giới từ (sau nhãn là dấu cách)
    assert re.search(r"> MA50\b", raw) and re.search(r"> MA200\b", raw)
    assert not re.search(r"> MA10\b(?!0)", raw)
    assert not re.search(r"> MA20\b(?!0)", raw)
    assert "," in raw                                # có số điểm chỉ số
    for color in ("#2ca02c", "#ff7f0e"):
        assert color in styles, f"thiếu màu {color} cho đường MA trong tooltip"
    # Vol có màu riêng, khác O/H/L
    assert "#7c3aed" in styles


def test_tooltip_does_not_leak_markup(page):
    raw = page["hover"]["raw"]
    assert "<span" not in raw and "&nbsp;" not in raw, "markup bị render thành chữ"
    assert "O" in raw and "H" in raw and "L" in raw
