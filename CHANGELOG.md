# Nhật Ký Thay Đổi (Changelog)

Tất cả các thay đổi đáng chú ý của dự án **VN-Index & MA Ratio Analysis** sẽ được ghi lại trong tập tin này.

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
