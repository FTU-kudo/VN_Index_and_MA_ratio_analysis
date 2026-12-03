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
function xRange() {
  const gd = D.querySelector('.js-plotly-plot');
  return (gd.layout.xaxis.range || []).map(ymd);
}
async function apply() { D.getElementById('vn-tb-apply').click(); await sleep(500); }

const out = { steps: {} };
setTimeout(async () => {
  out.hasBar = !!D.getElementById('vn-timebar');
  out.min = D.getElementById('vn-tb-from').min;
  out.max = D.getElementById('vn-tb-from').max;
  out.defaultRange = xRange();

  // (1) từ ngày -> đến ngày
  D.getElementById('vn-tb-from').value = '2020-01-01';
  D.getElementById('vn-tb-to').value = '2025-12-31';
  await apply();
  out.steps.range = { x: xRange(), msg: D.getElementById('vn-tb-msg').textContent };

  // (2) từ ngày + 3 tháng
  const mode = D.getElementById('vn-tb-mode');
  mode.value = 'span'; mode.dispatchEvent(new w.Event('change'));
  await sleep(350);
  out.steps.spanDisplay = {
    span: w.getComputedStyle(D.querySelector('.vn-tb-when-span')).display,
    range: w.getComputedStyle(D.querySelector('.vn-tb-when-range')).display,
  };
  D.getElementById('vn-tb-start').value = '2024-01-15';
  D.getElementById('vn-tb-span').value = '3';
  await apply();
  out.steps.span3 = { x: xRange(), msg: D.getElementById('vn-tb-msg').textContent };

  // đổi N -> áp dụng ngay
  const sp = D.getElementById('vn-tb-span'); sp.value = '12'; sp.dispatchEvent(new w.Event('change'));
  await sleep(500);
  out.steps.span12 = { x: xRange(), msg: D.getElementById('vn-tb-msg').textContent };

  // đổi nhóm ngành -> giữ khoảng thời gian
  const sel = D.getElementById('vn-group-select');
  sel.value = 'VN30'; sel.dispatchEvent(new w.Event('change'));
  await sleep(1600);
  out.steps.afterGroup = { x: xRange(), msg: D.getElementById('vn-tb-msg').textContent };

  // ngày ngược -> báo lỗi, không đổi khung
  mode.value = 'range'; mode.dispatchEvent(new w.Event('change')); await sleep(300);
  D.getElementById('vn-tb-from').value = '2025-01-01';
  D.getElementById('vn-tb-to').value = '2020-01-01';
  await apply();
  out.steps.error = { x: xRange(), msg: D.getElementById('vn-tb-msg').textContent };

  // xem toàn bộ
  D.getElementById('vn-tb-reset').click(); await sleep(600);
  out.steps.reset = { x: xRange(), msg: D.getElementById('vn-tb-msg').textContent };

  // EN
  D.getElementById('vn-lang-toggle').click(); await sleep(500);
  out.steps.en = {
    title: D.getElementById('vn-tb-title').textContent,
    apply: D.getElementById('vn-tb-apply').textContent,
  };
  out.accessTime = D.getElementById('vn-access-time').textContent;

  // tooltip vẫn chạy sau khi lọc
  D.getElementById('vn-tb-from').value = '2024-01-01';
  D.getElementById('vn-tb-to').value = '2024-12-31';
  D.getElementById('vn-tb-apply').click(); await sleep(600);
  const gd = D.querySelector('.js-plotly-plot');
  await w.Plotly.Fx.hover(gd, [{ curveNumber: 0, pointNumber: 900 }]);
  await sleep(450);
  const tip = gd.querySelector('.hoverlayer .hovertext');
  out.steps.tooltip = tip ? tip.textContent.replace(/\s+/g, ' ').trim() : '';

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


def test_timebar_present_with_data_bounds(timebar):
    assert timebar["hasBar"]
    assert timebar["min"] and timebar["max"] and timebar["min"] < timebar["max"]


def test_timebar_from_to_range(timebar):
    lo, hi = timebar["steps"]["range"]["x"]
    assert lo >= timebar["min"], "ngày bắt đầu phải được kẹp trong dữ liệu"
    assert hi == "2025-12-31"
    assert "→" in timebar["steps"]["range"]["msg"]


def test_timebar_from_date_plus_n_months(timebar):
    lo, hi = timebar["steps"]["span3"]["x"]
    assert lo == "2024-01-15"
    assert hi == "2024-04-15", f"+3 tháng phải đúng, đo được {hi}"
    lo12, hi12 = timebar["steps"]["span12"]["x"]
    assert hi12 == "2025-01-15", f"+12 tháng phải đúng, đo được {hi12}"


def test_timebar_switches_fields_by_mode(timebar):
    assert timebar["steps"]["spanDisplay"]["span"] != "none"
    assert timebar["steps"]["spanDisplay"]["range"] == "none"


def test_timebar_range_survives_group_switch(timebar):
    assert timebar["steps"]["afterGroup"]["x"] == timebar["steps"]["span12"]["x"],         "đổi nhóm ngành không được làm mất khoảng thời gian đã chọn"


def test_timebar_rejects_reversed_dates(timebar):
    assert timebar["steps"]["error"]["x"] == timebar["steps"]["afterGroup"]["x"]
    assert "tr" in timebar["steps"]["error"]["msg"].lower()


def test_timebar_reset_shows_all(timebar):
    lo, hi = timebar["steps"]["reset"]["x"]
    assert lo <= timebar["min"] and hi >= timebar["max"]
    assert timebar["steps"]["reset"]["msg"] == ""


def test_timebar_translates_to_english(timebar):
    assert "Time range" in timebar["steps"]["en"]["title"]
    assert timebar["steps"]["en"]["apply"] == "Apply"


def test_tooltip_still_works_after_filtering(timebar):
    tip = timebar["steps"]["tooltip"]
    assert tip and ("Vol" in tip), tip
    assert ">" + " MA50" in tip or ">" + " MA200" in tip, tip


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
