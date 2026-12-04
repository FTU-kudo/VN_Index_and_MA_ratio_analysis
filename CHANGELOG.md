# Nhật Ký Thay Đổi (Changelog)

Tất cả các thay đổi đáng chú ý của dự án **VN-Index & MA Ratio Analysis** sẽ được ghi lại trong tập tin này.

## [2.0.0] - 04/12/2026 — Backfill toàn bộ lịch sử Market Breadth từ 2010

### 📈 Hiển thị lịch sử cổ phiếu và MA Ratio đầy đủ hơn
- Nguyên nhân web chỉ hiển thị từ 06/2021: workflow index backfill chỉ tải lịch sử chỉ số;
  stock cache được lấy từ 06/2020 và chart bị cắt cứng từ 06/2021.
- Thêm `analysis.py --full-history`: bỏ qua cursor cache, yêu cầu TradingView tải tất cả mã HOSE
  từ `2010-01-01`, rồi merge/upsert với cache; không xoá dữ liệu mã cũ.
- Mặc định build và mọi nhóm chuyển điểm bắt đầu đồ thị sang `2010-01-01`; các lần build hằng ngày
  tiếp tục incremental nhưng không cắt chart trở lại năm 2021.
- Thêm workflow thủ công `.github/workflows/full_market_breadth_history.yml`: main-only,
  xác nhận `yes`, cache dùng chung, test, timeout 180 phút, rebuild GitHub Pages + PDF,
  lưu coverage report từng mã, kiểm tra dữ liệu gần 2010 và >=80% mã có lịch sử trước khi publish,
  upload stock cache artifact 30 ngày.
- README phân biệt rõ workflow lịch sử chỉ số và workflow lịch sử cổ phiếu/MA Ratio; ghi chú giới hạn
  historical universe (dùng danh sách constituents hiện tại, chưa có snapshot thành viên lịch sử).

### 🧪 Test
- +2 test chọn fetch start cho full/incremental mode và ghi coverage report theo mã.
- Test suite: **161 passed, 26 skipped** (skips là test cần nguồn/network hoặc dependency kiểm thử tùy chọn).

## [1.9.0] - 04/12/2026 — Workflow backfill toàn bộ lịch sử chỉ số (2010 → hiện tại)

### 📚 Historical OHLCV full backfill
- Thêm workflow thủ công `.github/workflows/full_index_history.yml`, yêu cầu xác nhận rõ `yes`
  và chỉ chạy khi dispatch trên `main`; timeout 90 phút, khóa chung `data-commit`.
- Chạy `scripts/fetch_index_ohlcv.py --full` cho toàn bộ mã chỉ số/nhóm được cấu hình; upsert
  không xoá dòng cũ, ghi atomically, commit CSV + fetch report.
- Báo cáo từng mã gồm ngày yêu cầu, ngày bar đầu tiên thực tế, ngày cuối, số dòng và tình trạng.
- Full refresh VN100 bắt đầu từ ngày cơ sở `2014-01-24` theo thông tin người dùng cung cấp;
  các mã khác yêu cầu từ `2010-01-01` và Yuanta trả về lịch sử từ bar được ghi nhận đầu tiên.
- README có hướng dẫn chạy Action tối nay và kiểm tra kết quả ngày mai.

### 🧪 Test
- +2 test start date (VN100 inception; các mã khác giữ mốc sàn 2010; ngày override sau inception vẫn được tôn trọng).
- Test suite đầy đủ sẽ chạy trước khi merge.

## [1.8.0] - 04/12/2026 — Nhãn "Truy cập lúc" + ngày dữ liệu mới nhất

### 🕐 Nhãn thời gian truy cập
- Tiếng Việt: `🕐 Accessed at:` → **`🕐 Truy cập lúc:`** (theo yêu cầu).
- Tiếng Anh giữ nguyên `🕐 Accessed at:`.
- Nhãn có `id="vn-access-label"` và được đồng bộ trong `applyUI()` mỗi khi đổi VI/EN
  (trước đây nhãn nằm cứng trong HTML nên đổi ngôn ngữ vẫn hiện tiếng Anh).

### 📅 Ngày dữ liệu mới nhất
- Thêm ngay cạnh thời gian truy cập: **`📅 Dữ liệu đến: 03/12/2026`** (VI) /
  **`📅 Data through: 03/12/2026`** (EN).
- Giá trị lấy từ ngày cuối của `BREADTH_DATA.dates` (ngày giao dịch mới nhất trong
  dữ liệu biểu đồ), định dạng `dd/mm/yyyy`, qua `renderDataThrough()`; không phụ thuộc
  nhóm ngành đang chọn nên đổi HOSE/VN30/... vẫn hiện đúng ngày dữ liệu.
- Ví dụ header: `🕐 Truy cập lúc: 04/12/2026 01:21:17 (UTC+7) · 📅 Dữ liệu đến: 03/12/2026`.

### 🧪 Test
- Pipeline: +1 test (nhãn + `renderDataThrough` + i18n 2 ngôn ngữ).
- E2E: +1 test chạy jsdom/Plotly thật (VI `Truy cập lúc:`/`Dữ liệu đến: 03/12/2026`,
  EN `Accessed at:`/`Data through: 03/12/2026`, đổi ngôn ngữ qua lại vẫn đúng).
- Tổng: **183 passed**.

## [1.7.0] - 03/12/2026 — Nâng cấp toàn diện Dark Mode + đồng bộ Design Tokens

### 🌙 Dark Mode Plotly (không còn nền trắng lạc lõng)
`applyLayout()` nay relayout toàn bộ theo bảng màu `THEME` mỗi khi đổi Light/Dark:

- `paper_bgcolor` / `plot_bgcolor`: light `#ffffff`, dark `#0f172a` (đồng bộ nền trang).
- Legend: dark `bgcolor #1e293b`, `bordercolor #334155`, `font.color #e2e8f0`
  (trước đây giữ `rgba(255,255,255,0.85)` của bản light nên hiện hộp trắng trên nền tối).
- Lưới: dark `rgba(148, 163, 184, 0.12)` cho `xaxis`, `xaxis2`, `yaxis2` (và `yaxis3` nếu có tầng khối ngoại).
- Chữ trục/tiêu đề: dark `#cbd5e1` (tick + axis title), tiêu đề `#f8fafc`; viền trục `#334155`.
- Tooltip hover: `hoverlabel.bgcolor #1e293b`, viền `#334155`, chữ `#f8fafc`.
- Đường VN-Index: light `#7c3aed`, dark `#c084fc` (tím sáng, nổi trên nền slate);
  đổi nhóm ngành vẫn giữ màu theo theme hiện tại.
- Tooltip O/H/L/Vol theo theme: dark `O #60a5fa · H #4ade80 · L #f87171 · Vol #c084fc`
  (light giữ `O #2563eb · H #16a34a · L #dc2626 · Vol #7c3aed`); đổi theme tự dựng lại hovertemplate.
- Thanh trạng thái: dark `#4ade80` (tăng) / `#f87171` (giảm) / `#cbd5e1` (không đổi, ngày),
  cảnh báo `#fbbf24`; light giữ `#16a34a` / `#dc2626` / `#555555`.

### 🎨 Design Tokens (CSS Variables)
Thêm `--bg-main`, `--bg-card`, `--bg-input`, `--text-primary` (giữ alias cũ `--bg-page`,
`--bg-bar`, `--text-main` để tương thích) và dùng cho nền trang, header, footer, dropdown,
ô ngày, nút bấm. Dark theo slate: `--bg-main #0f172a`, `--bg-card/--bg-input #1e293b`,
`--border-color #334155`, `--text-primary #f8fafc`, `--text-muted #cbd5e1`,
`--text-footer #94a3b8`. Mọi control cao **32px**, bo góc **6px** (pills + date field
đổi từ 8px → 6px cho đồng nhất).

### ⏱️ Bộ lọc thời gian (giữ nguyên từ [1.6.0])
Vẫn nằm ở hàng 2 của header điều khiển trên cùng (không còn thanh dưới đáy):
pills `1M/3M/6M/1Y/3Y/Toàn bộ` áp dụng ngay, ô `Từ ngày`/`Đến ngày` + `Áp dụng`,
logic “Từ ngày tự chọn + pill N → Đến = Từ + N tháng”, mặc định lùi từ ngày mới nhất.
Đã kiểm chứng lại cùng Dark Mode (đổi nhóm trong dark vẫn giữ khoảng + legend tối).

### 🧪 Test
- Pipeline: +2 test (design tokens 2 theme, Plotly relayout keys + palette dark).
- E2E: snapshot Dark Mode trong jsdom (paper/plot `#0f172a`, legend `#1e293b/#334155/#e2e8f0`,
  grid `rgba(148,163,184,0.12)`, tick `#cbd5e1`, title `#f8fafc`, index line `#c084fc`,
  body/topbar/date bg theo token, radius 6px).
- Tổng: **181 passed**.

## [1.6.0] - 01/12/2026 — Thiết kế lại bộ lọc thời gian: Unified Control Header

### 🎨 Giao diện mới
Bộ lọc thời gian được **đưa lên header điều khiển trên cùng** (hàng 2, ngay dưới hàng
"Nhóm ngành / Tỷ lệ > MA") và **xoá hoàn toàn thanh ở đáy biểu đồ**:

```
Nhóm ngành: [HOSE …]  Tỷ lệ > MA: ☐>MA10 ☐>MA20 ☑>MA50 ☑>MA200      🌙 Dark  🌐 VI  VN-Index 1,649.74 …
─────────────────────────────────────────────────────────────────────────────────────────────
⏱️ Khoảng thời gian  [1M][3M][6M][1Y][3Y][Toàn bộ]   Từ ngày:[25/06/2021] Đến ngày:[03/12/2026]  [Áp dụng]   Đang xem: …
```

- **Bỏ dropdown chọn chế độ** rườm rà, thay bằng **segmented pills** `1M · 3M · 6M · 1Y · 3Y ·
  Toàn bộ` — pill đang bật có nền trắng + chữ màu accent + đổ bóng nhẹ (kiểu TradingView).
- **Ô ngày dạng field gọn**: khung bo 8px, nhãn nhỏ `Từ ngày:` / `Đến ngày:` nằm trong khung,
  input date không viền bên trong, icon lịch đảo màu ở dark mode.
- **Đồng bộ số đo**: mọi `.vn-select` / `.vn-btn` / `.vn-date-field` cao **32px**, chữ **13px**;
  pills 26px chữ 12.5px; `gap` 8–10px; bo góc 8px; accent `#2563eb` (light) / `#3b82f6` (dark).
- Footer `Data published at…` giữ nguyên, căn giữa ở đáy trang.

### 🧠 Logic thông minh (yêu cầu 3)
| Thao tác | Kết quả |
|---|---|
| Chọn **Từ ngày** + **Đến ngày** rồi bấm **Áp dụng** (hoặc Enter) | lọc đúng khoảng đó |
| Đã chọn **Từ ngày = 01/01/2024** rồi bấm **[3M]** | tự điền **Đến ngày = 01/04/2024** và vẽ lại **ngay**, không cần Áp dụng |
| **Từ ngày** còn ở mặc định đầu kỳ rồi bấm **[6M]** | tính **lùi 6 tháng từ ngày mới nhất** của dữ liệu |
| Bấm pill | áp dụng ngay + pill được tô sáng; nhập tay thì pill bỏ sáng |
| Nhập khoảng trùng đúng khoảng một pill | pill đó **được tô sáng lại** (`matchSpan`) |
| Ngày ngược / thiếu | cảnh báo đỏ, khung **không** đổi |

- Ngày ngoài vùng dữ liệu được **kẹp** (01/01/2020 → 25/06/2021) và nếu khoảng bị rỗng sau khi kẹp
  thì tự tính `Đến ngày = Từ ngày + N tháng` từ mốc đã kẹp.
- Vẫn lọc bằng `xaxis.range` (không cắt dữ liệu) ⇒ zoom/pan, tooltip gộp, tín hiệu Mua/Bán,
  checkbox MA, đổi nhóm ngành (giữ nguyên khoảng) đều chạy như trước.

### ♿ Khả năng truy cập
`role="group"` + `aria-labelledby`, `aria-pressed` cho pill, `role="status" aria-live="polite"`
cho dòng trạng thái, `:focus-visible` viền accent cho mọi control.

### 🧪 Test
- Pipeline: thay 4 test cũ bằng 6 test mới (TIME_BAR đã bị xoá, toolbar nằm trong header và
  TRƯỚC biểu đồ, đủ 6 pill, số đo CSS đồng bộ, pill áp dụng ngay, i18n 2 ngôn ngữ).
- E2E: 12 test chạy Plotly thật, gồm đúng 3 kịch bản trong yêu cầu + dark/EN + ngày ngược.
- Tổng: **178 passed**.

## [1.5.0] - 01/12/2026 — Thanh chọn khoảng thời gian (time-range task bar)

### ✨ Tính năng mới
Thêm **thanh "⏱️ Khoảng thời gian"** ngay dưới biểu đồ, trên footer, với 2 chế độ:

| Chế độ | Cách dùng | Ví dụ |
|---|---|---|
| **Từ ngày → đến ngày** | chọn 2 mốc rồi bấm **Áp dụng** | 01/01/2020 → 31/12/2025 |
| **Từ ngày + xem trong N tháng** | chọn ngày bắt đầu + 1M/3M/6M/12M/24M/60M | 01/01/2020, xem 3 tháng → 01/04/2020 |

- Nút **Xem toàn bộ** trả về đúng khoảng dữ liệu thật.
- **Enter** trong ô ngày = bấm Áp dụng; đổi N ở chế độ 2 tháng là áp dụng ngay.
- Dòng trạng thái "Đang xem: 15/01/2024 → 15/04/2024"; ngày ngược/sai hiện cảnh báo đỏ và
  **không** đổi khung.
- Ngày được **kẹp trong khoảng dữ liệu thật** (`min`/`max` của ô date) nên không bao giờ ra khung trống.
- Nhãn tự đổi VI/EN; tông màu theo light/dark mode như các control khác.

### 🔧 Kỹ thuật
- Lọc bằng **`xaxis.range` + `xaxis2.range`** (không cắt dữ liệu) ⇒ zoom/pan bằng chuột, tooltip
  gộp chỉ số + MA Ratio và mọi tính năng cũ **vẫn hoạt động** trong khoảng đã chọn.
- Dùng **mốc UTC (ms)** thay cho chuỗi ngày: Plotly hiểu chuỗi ngày theo giờ địa phương người xem
  nên ở múi giờ âm sẽ lệch nửa ngày.
- `reapplyTimeRange()` chạy sau mỗi lần đổi nhóm ngành — vì `Plotly.react` dựng lại trục X theo
  dữ liệu mới, nếu không áp lại thì khung bị "nhảy" về toàn bộ.
- `addMonths()` tự kẹp cuối tháng (31/01 + 1M → 28/02).

### 🐞 Bug có sẵn được sửa luôn
Hàm pad ngày giờ dùng `('0' + n).slice(0, 2)` — với `n = 15` ra **`'01'`**. Vì vậy đồng hồ
"Accessed at" hiển thị **sai ngày/tháng** với mọi giá trị > 9 (đo được: ngày 15 hiện thành `01`,
tháng 12 thành `01`). Đổi sang `slice(-2)` ở cả 2 chỗ, và thêm test so với ngày thật của máy.

### 🧪 Test
- +6 test pipeline (HTML đủ 2 chế độ, CSS ẩn/hiện đúng nhóm ô, thanh nằm giữa biểu đồ và footer,
  lọc bằng `xaxis.range`, i18n đủ 2 ngôn ngữ, pad ngày không cắt cụt).
- +11 test E2E chạy Plotly thật: from→to, "từ ngày + 3M/12M", đổi chế độ, giữ khoảng khi đổi nhóm,
  chặn ngày ngược, Xem toàn bộ, EN, tooltip vẫn chạy sau khi lọc, đồng hồ truy cập đúng ngày.
- Tổng: **175 passed**.

## [1.4.5] - 01/12/2026 — Tooltip chỉ hiện MA đang bật + Vol có màu riêng

### ✨ Thay đổi
**1. Tooltip "chỉ hiện thông số mình muốn".** Bảng hover của đường chỉ số nay chỉ in những
tỷ lệ `> MA` đang được **tích checkbox** ở thanh trên — bỏ tick `> MA10`/`> MA20` thì hai dòng
đó biến khỏi tooltip ngay, không phải rê mắt bỏ qua.

- Mặc định (MA50 + MA200 bật) tooltip chỉ có 2 dòng MA, đúng như ảnh chụp.
- Ẩn **hết** MA thì tooltip vẫn giữ chỉ số + O/H/L + Vol (không còn dòng MA nào, không có dòng trống).
- Bấm thẳng vào legend cũng cập nhật tooltip theo.
- Rê chuột tầng 2 vẫn dùng được như trước; đổi nhóm ngành vẫn giữ lựa chọn checkbox **và** tooltip
  đúng theo lựa chọn đó.

**2. Vol có màu nổi bật riêng.** Khối lượng trước đây cùng màu chữ với O/H/L. Nay `Vol` tô
**tím `#7c3aed`** + in đậm — nổi bật, không trùng 3 màu O/H/L (`#2563eb`, `#16a34a`, `#dc2626`)
và không trùng 4 màu đường MA.

### 🔧 Kỹ thuật
- `customdata` của trace chỉ số **giữ nguyên 8 cột** theo thứ tự cố định
  `[O, H, L, Vol, pct_MA10, pct_MA20, pct_MA50, pct_MA200]`. Khi in, cột được tra theo
  `MA_HOVER_ORDER` (`analysis.py`) / `MA_HOVER.indexOf(m)` (`build_pages.py`) — nhờ vậy ẩn MA nào
  cũng **không lệch số liệu** (test khoá lại: chỉ in MA200 vẫn phải trỏ `customdata[7]`).
- Một nguồn duy nhất cho template: `analysis.INDEX_HOVER` + `hover_ma_row()` lúc build chart, và
  `indexHoverTpl()` / `maRowFor()` trong `build_pages.BOTTOM_SNIPPET` lúc runtime (đổi nhóm,
  bấm checkbox, bấm legend) — trước đây template nằm trong closure của `updateGroupChart` nên
  không cập nhật được khi bấm checkbox.
- `MA_HOVER_DEFAULT = ("pct_MA50", "pct_MA200")` khớp đúng trạng thái checkbox mặc định.

### 🧪 Test
- +3 test pipeline: tooltip mặc định chỉ in MA50/MA200, ẩn MA vẫn giữ đúng vị trí cột customdata,
  `HOVER_VOL_COLOR` khác toàn bộ màu O/H/L & MA và có mặt ở cả Python lẫn JS.
- Sửa 3 test cũ vốn giả định "tooltip luôn in cả 4 MA".
- Kiểm chứng bằng jsdom: mặc định (2 dòng MA) → bật cả 4 → tắt còn MA20+MA200 → đổi nhóm VN30
  (lựa chọn được giữ) → tắt hết MA → chỉ bật MA10 → dark mode + EN. Không lộ markup, không dòng trống.
- Tổng: **158 passed**.

## [1.4.4] - 01/12/2026 — Một tooltip hiện cả chỉ số và MA Ratio

### ✨ Thay đổi
Trước đây muốn so chỉ số với tỷ lệ cổ phiếu vượt MA của **cùng một phiên**, phải rê chuột hai lần
(tầng trên một tooltip, tầng dưới một tooltip). Nay **một lần rê chuột là đủ**: bảng hover của
đường chỉ số được nhúng thêm 4 dòng tỷ lệ MA.

```
VN-Index 1.276,60
O 1.259,02 · H 1.278,39 · L 1.259,02
Vol 944.444.595
● > MA10  38.9%
● > MA20  37.2%
● > MA50  56.9%
● > MA200 63.9%
```

- Cấu trúc 2 tầng subplot **giữ nguyên**; tooltip riêng của tầng MA vẫn hoạt động như cũ.
- Cách làm: mở rộng `customdata` của trace chỉ số từ 4 lên **8 cột** —
  `[O, H, L, Vol, pct_MA10, pct_MA20, pct_MA50, pct_MA200]` — rồi nối thêm 4 dòng vào
  `hovertemplate`. Không dùng `layout.hoversubplots` (không gộp được 2 tầng trong thực tế).
- Màu chấm `●` khớp màu đường ở tầng dưới: MA10 `#17becf`, MA20 `#d62728`, MA50 `#2ca02c`,
  MA200 `#ff7f0e` (khai báo một chỗ: `analysis.MA_LINE_COLORS`, đối chiếu với `MA_HOVER` bên JS).
- Đổi nhóm ngành / index: `build_pages.py` dựng lại `customdata` 8 cột tại runtime nên tooltip
  gộp vẫn đúng sau khi đổi nhóm.
- Thêm dòng gợi ý nhỏ cạnh "Accessed at": *"Rê chuột để xem chỉ số + MA Ratio"* (đổi VI/EN theo
  ngôn ngữ đang chọn) để người dùng biết tính năng này tồn tại.

### 🧪 Test
- `tests/test_breadth_pipeline.py` +5: `customdata` đủ 8 cột, template có đủ 4 nhãn `> MA*`,
  `hover_ma_row()` sinh đúng 4 dòng và đúng màu, template JS runtime khớp màu Python, có banner gợi ý.
- `tests/test_pages_e2e.py` +1: hover thật → một tooltip chứa **đồng thời** điểm chỉ số và cả 4 tỷ lệ MA.
- Tổng: **156 passed**. Kiểm chứng thêm bằng jsdom trên `docs/index.html`: tooltip gộp đúng ở cả
  HOSE và VN30 (sau khi đổi nhóm), đủ 3 màu O/H/L + 4 màu MA.

## [1.4.3] - 04/12/2026 — Tooltip: tô 3 màu cho O / H / L

### 🎨 Thay đổi
Trong tooltip của đường chỉ số, ba mức giá **O / H / L** trước đây cùng một màu nên rất dễ đọc
nhầm. Nay mỗi mức có màu riêng và in đậm:

| | Màu | Mã |
|---|---|---|
| **O** (Open) | xanh dương | `#2563eb` |
| **H** (High) | xanh lá | `#16a34a` |
| **L** (Low) | đỏ | `#dc2626` |

- Áp dụng ở **hai nơi** để không lệch nhau: `analysis.INDEX_HOVER` (lúc build chart) và
  template trong `build_pages.py` (dùng khi đổi nhóm ngành).
- Màu khai báo một chỗ: `analysis.HOVER_OHLC_COLORS`, có test so khớp với bản JS.
- Dùng `<span style="color:...">` — Plotly cho phép trong text; đã kiểm chứng tooltip render
  thành `<tspan style="fill:#2563eb">…` chứ không lộ markup ra ngoài.
- Thêm khoảng trắng `&nbsp;` quanh dấu `·` cho dễ đọc.

### 🧪 Test
- `tests/test_breadth_pipeline.py` +4: 3 màu phải khác nhau, template `INDEX_HOVER` có đủ màu và
  placeholder đúng (không lỗi `{{`/`}}` của `str.format`), trace trong figure có màu, template
  runtime trong JS khớp màu với Python.
- `tests/test_pages_e2e.py` +2: hover thật vào biểu đồ rồi kiểm tra `<tspan>` có đủ 3 mã màu và
  **không** lộ markup (`<span`, `&nbsp;`) ra text.
- Tổng: **150 passed**.

## [1.4.2] - 04/12/2026 — SỬA GẤP: đổi nhóm ngành làm TRỐNG phần đầu đồ thị

### 🐞 Triệu chứng
Mở trang xem VN-Index bình thường. Chuyển sang VN30 (hoặc nhóm khác) thì **phần đầu đồ thị
(2021 → đầu 2022) trống trơn**, chỉ còn sót vài điểm tín hiệu lẻ. Quay lại VN-Index cũng bị y vậy.

### 🔎 Nguyên nhân
`_breadth_signals()` tính tín hiệu Mua/Bán trên **toàn bộ lịch sử** (MA200 cần 200 phiên), nên
sinh ra các mốc **trước** ngày bắt đầu vẽ, ví dụ `2020-07-22`, `2020-09-07`, trong khi dữ liệu
biểu đồ bắt đầu `2021-06-25`.

Khi đổi nhóm, `Plotly.react()` tính lại `autorange` trục X từ **tất cả** trace. Hai trace tín hiệu
kéo trục X về 2020, và đo được mỗi lần đổi nhóm làm range phình thêm ~4 tháng:

| | range trục X |
|---|---|
| Lần đầu (HOSE) | `2021-03-17 … 2027-04-10` |
| Sau khi chọn VN30 | `2020-02-15 … 2027-05-09` ❌ |
| Quay lại HOSE | `2020-02-16 … 2027-05-05` ❌ |

Trục Y không bị vì `range` của nó do `autorange` dữ liệu thật quyết định. Vì vậy **phần đầu đồ
thị trống** đúng như ảnh chụp — dữ liệu không mất, chỉ là khung nhìn bị kéo về 2020.

### ✅ Sửa (3 lớp)
1. **Nguồn dữ liệu** — `_breadth_signals(..., start_date=plot_start)`: cắt mọi tín hiệu trước
   `plot_start_date`. Đã cắt **530 điểm** tín hiệu ngoài khoảng trong `output/breadth_groups.json`
   (còn 3818 điểm, tất cả nằm trong 2021-06-25 → 2026-12-03).
2. **Runtime** — `clampSignals(pack, dates)` trong `build_pages.py`: lọc lại tín hiệu theo khoảng
   ngày hiện tại trước khi đưa vào `Plotly.react()` (phòng dữ liệu cũ còn sót).
3. **Layout** — `cloneLayout()` xoá `range`/`autorange`/`type`/`calendar` của trục thời gian để
   Plotly dựng lại trục từ dữ liệu mới; `yaxis2` vẫn ghim `[0, 100]`.

### 🎨 Sửa thêm (thấy trong ảnh chụp)
Nhãn `20% / 50% / 80%` của đường tham chiếu bị Plotly đặt lấn ra ngoài khung, đè lên nhãn trục Y
bên phải và hiển thị thành `-8 / -5 / -2`. Nay dùng `add_annotation(xref="x2 domain", ...)` nên
nhãn nằm gọn mép phải vùng vẽ của tầng breadth.

### 🧪 Test
- `tests/test_pages_e2e.py` +3 test (E2E bằng jsdom + Plotly thật):
  `earliestX >= dataStart` (không trace nào sớm hơn cửa sổ dữ liệu), range trục X không lùi về
  trước 2021, và **điểm đầu tiên phải vẽ ở mép trái vùng vẽ** (lệch −10…+25px).
  Đã kiểm chứng ngược: tái tạo bug ⇒ 3 test **FAIL** (`assert 89.53 <= 25`).
- `tests/test_breadth_pipeline.py` +4 test (clamp tín hiệu, JS clamp, audit JSON, annotation).
- Tổng: **144 passed**.

## [1.4.1] - 04/12/2026 — SỬA GẤP: đổi nhóm ngành làm biến mất đường chỉ số

### 🐞 Triệu chứng
Chọn một nhóm khác (VN30, VNSML, VNDIAMOND…) thì **đường chỉ số biến mất hoàn toàn**; quay lại
HOSE/VN-Index cũng không hiện lại. Trang chỉ còn các đường `> MA`.

### 🔎 Nguyên nhân
`updateGroupChart()` gọi:

```js
Plotly.react(gdiv, traces, { uirevision, 'title.text', 'xaxis.title.text', ... });
```

`Plotly.react()` **RESET toàn bộ layout** về đúng những gì được truyền vào. Vì layout truyền
vào chỉ có vài khoá, `yaxis.domain` và `yaxis2.domain` bị đưa về `[0, 1]` ⇒ hai tầng chồng
lên nhau, tầng giá bị tầng breadth che và đường chỉ số (cùng nhãn trục, phạm vi trục) biến mất.
Đo được trước khi sửa: `yaxis.domain [0,1]`, `yaxis2.domain [0,1]` (đúng phải là `[0.418, 1]`
và `[0, 0.388]`). Bug nằm ở `react()` chứ không phải ở dữ liệu.

### ✅ Sửa
- Thêm `cloneLayout(gdiv)`: **sao chép layout hiện tại** (`JSON.parse(JSON.stringify(gdiv.layout))`)
  rồi chỉ ghi đè `title`, `xaxis/xaxis2/yaxis/yaxis2.title`, `yaxis2.range`, `uirevision`.
  Không còn thuộc tính nào (domain, margin, legend, màu nền, `ticksuffix`…) bị mất.
- Dự phòng: nếu layout hiện tại thiếu domain 2 tầng, khôi phục đúng `[0.418, 1]` / `[0, 0.388]`.
- Bỏ `autorange`/`range` cũ của các trục trước khi react để trục Y tự co giãn theo dữ liệu nhóm mới;
  riêng `yaxis2` luôn ghim `[0, 100]`.
- `applyLayout()` tách nhãn trục X: tầng trên `''`, `xaxis2` (tầng dưới) mới có nhãn
  ⇒ hết cảnh "Thời gian" chồng "Timeline".
- `analysis.py`: bỏ `xaxis_title="Timeline"` (áp cho mọi tầng) và đặt nhãn chỉ ở tầng cuối.

### 🧪 Test mới
- `tests/test_pages_e2e.py`: nạp **trang thật** vào jsdom + Plotly thật (cần `npm i jsdom @napi-rs/canvas`),
  đổi nhóm `VNSML → HOSE → VN30 → HOSE`, rồi kiểm tra: không lỗi JS, domain 2 tầng còn nguyên,
  `yaxis2.range == [0,100]`, và **path SVG của đường chỉ số không rỗng** (> 500 ký tự).
  Test này đã được kiểm chứng là **fail** khi tái tạo lại bug ⇒ chặn được hồi quy.
- 4 test tĩnh nữa trong `tests/test_build_pages.py` (phải dùng `cloneLayout`, giữ domain, gán lại
  title qua `Object.assign`).
- Tổng: **150 passed** (xem 1.4.3).

## [1.4.0] - 03/12/2026 — Biểu đồ 2 tầng, hết giật khi đổi nhóm ngành, breadth chính xác hơn

### 📊 Tách biểu đồ thành 2 tầng (dùng chung trục X)
- `plot_market_breadth()` dựng `make_subplots(rows=2, shared_xaxes=True, row_heights=[0.60, 0.40])`:
  - **Tầng 1 (60%)**: chỉ đường chỉ số của nhóm (VN-Index, VNDIAMOND, VNREAL…) + điểm Tín hiệu Mua/Bán.
  - **Tầng 2 (40%)**: chỉ các đường `> MA10/20/50/200 (%)`, trục Y **cố định `range: [0, 100]`**,
    kèm 3 đường tham chiếu nét đứt mờ ở **20% / 50% / 80%** (`add_hline`, có nhãn ở mép phải).
- Đường giá và đường breadth không còn chồng lên nhau; bỏ hoàn toàn `secondary_y` của panel breadth.
- Nếu có dữ liệu khối ngoại: 3 tầng `[0.55, 0.30, 0.15]`.

### 🐛 Sửa lỗi "giật / gai nhọn" khi đổi nhóm ngành
- **Nguyên nhân gốc**: `process_data()` dùng `.fillna(0.0)` cho `pct_MA*`. Ở nhóm mới thành lập
  (VNDIAMOND, VNIT…) hoặc phiên mà vài mã chưa đủ 200 phiên, tỷ lệ bị gán **0%** → biểu đồ vẽ
  gai nhọn 0%↔100% và co giãn trục Y loạn xạ.
- Nay trả **`NaN`** (JSON `null`) và đặt `connectgaps: false` → Plotly cắt khoảng trống, đường bắt
  đầu đúng phiên có dữ liệu thật.
- Thêm **ngưỡng mẫu tối thiểu** `min_valid_sample(n) = max(3, round(0.05 * n))`: phiên chỉ có 1-2 mã
  hợp lệ không còn tạo 0%/100% giả.
- `build_pages.py` làm sạch dữ liệu (`null`/`undefined`/`NaN` → `null`) trước khi đẩy vào Plotly.
- Đổi nhóm dùng **`Plotly.react()`** (không `restyle`/`relayout` từng lệnh) và **`uirevision: "breadth"`**
  cố định → giữ nguyên mức zoom/pan, không nhấp nháy khung hình.
- Sửa lỗi nhận dạng trace: `"Tín hiệu Mua (MA20>MA50…)"` từng bị nhận nhầm là đường MA50
  (`roleOf()` nay xét tín hiệu Mua/Bán **trước** quy tắc MA). Lỗi này làm hỏng cả ẩn/hiện MA lẫn đổi nhóm.

### 🏷️ Nhãn chuẩn thuật ngữ
- Legend + tooltip: `> MA10 (%)`, `> MA20 (%)`, `> MA50 (%)`, `> MA200 (%)` (đúng nghĩa "% cổ phiếu
  có giá đóng cửa lớn hơn MA"), tooltip dạng `> MA50  62.3%`.
- Thanh công cụ: nhóm checkbox đổi thành **`Tỷ lệ > MA:`** với `> MA10`, `> MA20`, `> MA50`, `> MA200`
  (bản EN: `Share > MA:`), có `title` giải thích khi rê chuột.
- Trục Y tầng 2: `Tỷ lệ cổ phiếu > MA (%)` / `Stocks above MA (%)`.

### ☑️ Checkbox ↔ biểu đồ
- Tick/bỏ tick đặt trực tiếp `visible: true | "legendonly"` cho đúng trace.
- Lựa chọn được **ghi nhớ trong `maVisible`** nên đổi sang nhóm ngành khác không bị reset.
- Mặc định bật sẵn **`> MA50` và `> MA200`**; `> MA10`, `> MA20` để người dùng tự bật.
- Bấm vào legend cũng đồng bộ ngược lại checkbox.

### 🛠️ Dựng lại trang khi không có CSV cổ phiếu
- File giá từng cổ phiếu (`*.csv`) bị gitignore nên không thể chạy `analysis.py --build` offline.
  Thêm `scripts/rebuild_chart_from_groups.py`: dựng lại `output/market_breadth_chart.html` (2 tầng)
  chỉ từ `output/breadth_groups.json` + `data/index_ohlcv.csv` (tái tạo cả tín hiệu Mua/Bán).
- Workflow **Rebuild Pages (only HTML)** nay chạy script này trước `build_pages.py`, để lần rebuild
  nào cũng ra đúng bố cục 2 tầng (nếu file nguồn còn 1 tầng, JS đặt `yaxis2.range = [0,100]`
  sẽ làm hỏng trục giá của tầng trên).

### ✅ Test
- `tests/test_breadth_pipeline.py` (mới, 21 test): NaN thay vì 0, serialize `null`, ngưỡng mẫu tối
  thiểu, cấu trúc 2 tầng (domain tách rời ~60/40, `xaxis.matches == "x2"`), `yaxis2.range [0,100]`,
  3 đường tham chiếu ở đúng tầng breadth, `connectgaps`, `uirevision`, nhãn `> MA…`, mặc định
  MA50/MA200, ghi nhớ trạng thái, và script dựng lại chart.
- Tổng: **132 passed** (xem 1.4.1: +5 test).

## [1.3.0] - 03/12/2026 — Sửa lỗi UI/UX: responsive + legend đè nhãn trục X

### 🔧 Responsive / thu nhỏ trang
- Thêm `<meta name="viewport" content="width=device-width, initial-scale=1.0">` vào `<head>`
  (`ensure_head_meta()`). Trước đây thiếu meta này nên mobile/tablet render ở layout ~980px
  rồi **thu nhỏ toàn trang**, chữ điều khiển và biểu đồ bé tí.
- Bỏ `height: 100vh; overflow: hidden` trên `html, body` (cắt nội dung trên màn hình thấp);
  thêm `width/max-width: 100%`, `overflow-x: hidden`, `text-size-adjust: 100%`.
- Thanh filter: `flex-wrap: wrap` + `gap: 10px 16px`, control dùng `max-width`, bỏ
  `white-space: nowrap` cứng ở màn hình ≤520px; thêm breakpoint 860px và 520px.
- Chuẩn hoá cỡ chữ: body 14px, control 13.5px, footer 13px (trước là 11.5px), tiêu đề biểu đồ 18px.
- Không có `transform: scale(...)` hay fixed width lớn trong code (đã kiểm tra, có test chặn).

### 📊 Legend đè lên nhãn trục X
- `legend`: `orientation: "h"`, `yanchor: "bottom"`, `y: 1.02`, `xanchor: "left"`, `x: 0`
  → legend nằm **trên** vùng vẽ, không bao giờ đè lên `xaxis.title` ("Thời gian").
- `margin`: `t: 96` (chừa chỗ legend), `b: 64`; bật `automargin: true` cho `xaxis`, `yaxis`, `yaxis2`.
- Cỡ chữ: `legend.font.size: 13`, `xaxis/yaxis/yaxis2.tickfont.size: 12`, `font.size: 13`.
- Áp dụng ở cả nguồn (`analysis.py` lúc build chart) và runtime (`build_pages.py` `applyLayout`).

### 🎨 Trải nghiệm đọc biểu đồ
- Chiều cao biểu đồ: `clamp(520px, 65vh, 900px)` (mobile: `clamp(520px, 70vh, 820px)`), đã có
  `responsive: true` trong config.
- Legend rút gọn: `VN-Index (Điểm)`, `MA10 (%)` … `MA200 (%)`, `Tín hiệu Mua`, `Tín hiệu Bán`,
  `Khối ngoại (tỷ đ)` (bản EN tương ứng) — thay cho
  `Percentage of Stocks > MA10 (%, right axis)`.
- Đường VN-Index `width: 2.5`, các đường MA `width: 1.4`.
- Mặc định chỉ bật **VN-Index + MA20 + MA50**; MA10 / MA200 ở trạng thái `legendonly`
  (checkbox tương ứng bỏ tick). Bấm legend hay checkbox đều đồng bộ hai chiều.
- Gỡ logo Plotly khỏi modebar (`modebar.remove: ['logo']`).
- Đổi tên trace giờ dò theo `meta.role` ổn định (`tagTraces`) thay vì so khớp chuỗi tên,
  nên việc đổi nhóm / đổi ngôn ngữ không còn phụ thuộc nhãn hiển thị.

### ✅ Test
- `tests/test_build_pages.py`: +12 test (viewport idempotent & chỉ trong `<head>`, không
  `transform: scale`, chiều cao `clamp`, cỡ chữ tối thiểu, checkbox MA mặc định, vị trí legend,
  font legend/tick ≥12px, nhãn ngắn + độ dày đường, artifact `docs/index.html`).
- Tổng: **107 passed**.

## [1.2.4] - 03/12/2026 — Sửa banner đỏ "Unexpected token inside entity" trên trang GitHub Pages

- **Triệu chứng**: https://ftu-kudo.github.io/VN_Index_and_MA_ratio_analysis/ hiện hộp đỏ
  *"This page contains the following errors: error on line 1 at column 247: Unexpected token inside entity"*,
  tab trình duyệt không có tiêu đề.
- **Nguyên nhân**: `build_pages.py` chạy `re.sub(r"<title>.*?</title>", ...)` trên **toàn bộ file**.
  Chart do plotly sinh ra không có `<title>` trong `<head>`, nhưng plotly.min.js nhúng sẵn chuỗi SVG logo
  `" <title>plotly-logomark</title>", ...`. Regex cũ vì thế ghi đè chính `<title>` của SVG bằng
  `Market Breadth: VN-Index & MA Ratio Analysis (...)` — **`&` trần** làm hỏng XML của SVG, và cột 247
  chính là vị trí `<title>` trong chuỗi SVG đó. Trình duyệt parse SVG lỗi → hiện banner.
- **Sửa**: thêm `set_page_title()` chỉ thay `<title>` nằm trong `<head>` và luôn escape HTML
  (`&` → `&amp;`); thêm `ensure_doctype()` bù `<!DOCTYPE html>` (trang trước đây ở quirks mode);
  `escape_text()` dùng chung.
- **Test hồi quy**: `tests/test_build_pages.py` (8 test) khoá lại: tiêu đề chỉ ghi trong `<head>`,
  luôn escape, `<title>plotly-logomark</title>` của logo phải còn nguyên, doctype có mặt.
- Build lại `docs/index.html` (7.128.270 bytes). Tổng test: **95 passed**.

## [1.2.3] - 03/12/2026 — Đính chính: 24/11/2026 là ngày nghỉ, không phải dữ liệu mất

- Xác nhận 24/11/2026 là **Ngày Văn hoá Việt Nam** (Nghị quyết 28/2026/QH16) → HOSE/HNX đóng cửa,
  Yuanta không có bar. Báo cáo fetch ngày 01/12 (`fetched: 9` cho 17/11→30/11) là **đúng**.
- `IndexStore.gap_report()`: mỗi ngày thiếu được tách thành `missing_shared` (nhiều mã cùng thiếu =
  ngày nghỉ/halt, chỉ để tham khảo) và `missing_isolated` (chỉ vài mã thiếu = lỗ hổng thật cần backfill).
- Sửa lại tài liệu/docstring từng nói 24/11 là "phiên bị mất".

## [1.2.2] - 01/12/2026 — Sửa hồi quy làm hỏng workflow "Fetch Index OHLCV"

- Workflow dữ liệu fail ở bước pytest (`ModuleNotFoundError: plotly`): `tests/test_pdf_export.py`
  import `analysis` → kéo theo plotly, trong khi workflow chỉ cài `pandas requests pytest`. Nay test
  dùng `pytest.importorskip("plotly")`.
- Bước pytest của **Fetch Index OHLCV** và **Backfill Index OHLCV** chuyển sang `continue-on-error: true`:
  test không bao giờ được chặn việc lấy/khôi phục dữ liệu. Job build (đã cài đủ requirements) vẫn giữ
  test làm cổng chất lượng.
- Thêm `tests/test_import_hygiene.py`: chặn module test import package nặng mà không `importorskip`,
  và chặn workflow chạy pytest khi thiếu plotly mà không có `continue-on-error`.

## [1.2.1] - 01/12/2026 — Sửa lỗi xuất PDF + log gây hiểu nhầm

- **PDF không được tạo** (`write_image() got an unexpected keyword argument 'engine'`): thêm `save_pdf()`
  tương thích plotly 5 & 6, ghim `plotly>=5.18,<6` + `kaleido==0.2.1`, và báo rõ khi kaleido v1 thiếu Chrome.
- **Log "0 chỉ số được ghi vào lịch sử"** gây hiểu nhầm là lỗi: nay nói rõ 0 dòng là bình thường khi
  TradingView đã có bar của phiên đó (không chép trùng, không ghi đè).
- `send_email_with_pdfs`: không gửi thư rỗng khi build không tạo được PDF.
- Bỏ `FutureWarning` downcasting trong `process_data` (pandas 2.2+).
- `get_vnindex_foreign`: so sánh ngày dạng chuỗi ISO + log rõ khi thiếu dữ liệu khối ngoại.

## [1.2.0] - 01/12/2026 — Sửa lỗi Yuanta đổi API

### 🐛 Sửa lỗi
- **Luồng đồng bộ dữ liệu bị gián đoạn**: Yuanta ngừng endpoint `ysradarapi…/market_watch/price_history/{SYMBOL}`
  (ConnectTimeout trên GitHub Actions) và chuyển sang `ysradar…/v2/tradingview/history`
  (`{s:"ok", bars:[{t,o,h,l,c,v}]}`). Thêm `yuanta_adapter.py` map payload mới về schema cũ; client
  tự fallback TradingView → v3 cho cổ phiếu và `price_history` → field `Foreign*` cho khối ngoại.
- **Dữ liệu bị thiếu**: thêm `IndexStore.repair_ohlcv()` + `scripts/backfill_index_ohlcv.py`
  (idempotent, upsert, không bao giờ xoá dòng cũ) và workflow `backfill_index_ohlcv.yml`.
  *(Đính chính: phiên 2026-11-24 từng bị coi là "bị mất" nhưng thực ra là **Ngày Văn hoá Việt Nam** —
  sàn nghỉ, xem [1.2.3].)*
- **Đơn vị giá**: nguồn mới trả nghìn VND cho cổ phiếu → tự phát hiện qua ngày chồng lấn và quy đổi về VND
  (trước đây chỉ chuyển được khi cache ở nghìn VND).
- **`git pull --rebase origin main`** hard-code trong workflow → dùng `${GITHUB_REF_NAME}`.
- `pytest tests` không chạy được (3 script thăm dò `vnstock` fail ở bước collect) → `tests/conftest.py`.

### ⚙️ Khác
- Rate limit thích ứng (429/503 → giãn cách ×2, tối đa 2s) + thống kê `rate_limited` / `parse_errors` / `dropped_bars`.
- Ghi CSV kho atomic (tmp + `os.replace`).
- Workflow chạy `python -m pytest tests -q` trước khi build.

## [1.1.1] - 11/03/2026

- Cập nhật tài liệu cho `vnstock_data` v3.0.0 và tinh chỉnh các hướng dẫn hành vi cho AI Agent.

## [1.1.0] - 02/02/2026

### 🚀 Tính Năng & Cải Tiến

- **Tích hợp Quy trình "Vibe Coding"**: Cập nhật kỹ năng `vnstock-solution-architect` để hỗ trợ tối đa phong cách làm việc "Vibe Coding".
  - Định nghĩa 3 nhóm người dùng rõ ràng: **Người Khám Phá (Explorer)**, **Nhà Phân Tích (Analyst)**, **Chuyên Gia (Expert)**.
  - Triển khai quy trình hỗ trợ 3 giai đoạn: **Khởi tạo** -> **Tinh chỉnh** -> **Gỡ lỗi**.
  - Thêm "Bản đồ hệ sinh thái" để AI chọn đúng thư viện (`vnstock` bản mã nguồn mở miễn phí với `vnstock_data` bản tài trợ).
- **Cải thiện điều hướng AI**:
  - Cập nhật các file hướng dẫn `AGENTS.md`, `CLAUDE.md`, và `GEMINI.md` để tự động trỏ tới tài liệu `setup-and-debug` khi gặp lỗi.
  - Cập nhật câu lệnh copy các file quan trọng vào thư mục dự án của người dùng
  - Bổ sung hướng dẫn xử lý lỗi cụ thể, ưu tiên tham chiếu tài liệu gỡ lỗi thay vì tự đoán.

### 📚 Tài Liệu

- **Module Thiết lập & Gỡ lỗi mới**: Thêm thư mục `docs/setup-and-debug/` vào cấu trúc tài liệu chính trong `README.md` và hướng dẫn cho Agent.
- **Bảng tham chiếu**: Cập nhật bảng "Tra cứu tài liệu" trong tất cả các file hướng dẫn để bao gồm mục Thiết lập & Gỡ lỗi.

### ⚙️ Hệ Thống & Cấu Hình

- Cập nhật `.gitignore` để loại trừ chính xác các file kỹ năng của agent không cần thiết.
- Đồng bộ thông tin phiên bản (v1.1) trên toàn bộ hệ thống tài liệu.

## [1.0.9] - 31/01/2026

### 📚 Tài Liệu

- **Cập nhật vnstock-data**: Làm mới tài liệu cho các module dữ liệu nâng cao trong thư mục `docs/vnstock-data`.
- **Demo Quickstart**: Bổ sung hình ảnh minh họa giao diện Colab vào notebook hướng dẫn nhanh để người dùng dễ hình dung.
- **Sửa lỗi README**: Điều chỉnh đường dẫn lệnh copy trong hướng dẫn cài đặt để khớp với cấu trúc thư mục thực tế.
