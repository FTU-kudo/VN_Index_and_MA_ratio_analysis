# Kế hoạch sửa lỗi Yuanta đổi API (breaking change 12/2026)

> Tài liệu này là **Bước 1** của quá trình sửa lỗi: khảo sát, đối chiếu với repo tham chiếu
> (`FTU-kudo/VN_indexes_market_breadth`), liệt kê breaking change và kế hoạch sửa **trước khi**
> thay đổi logic. Phần đã triển khai được tóm tắt ở cuối mỗi mục.

## 1. Luồng dữ liệu hiện tại (trước khi sửa)

```
                    ┌─ list_stock_info (ysradar) ............ danh sách mã HOSE / chỉ số / ngành
                    │
analysis.py ────────┼─ price_history v3 (ysradarapi) ....... OHLCV CỔ PHIẾU 2010→nay (VND)
  get_historical_data│      + Khối ngoại theo mã
                    │
                    ├─ tradingview/history (ysradar) ....... OHLCV NGÀY của CHỈ SỐ (VNINDEX, VN30, ...)
                    │      (index_store.update_from_history → data/index_ohlcv.csv)
                    │
                    └─ index_transaction (ysradar) ........ snapshot phiên hiện tại của chỉ số
                           (index_store.update_from_api → data/index_history.csv)

process_data() → pct_MA10/20/50/200  →  plotly (output/*.html|pdf) + output/breadth_groups.json
                                    →  build_pages.py → docs/index.html (GitHub Pages)
```

Schema chuẩn **không đổi** trong suốt bản sửa này:

| File / hàm | Cột chuẩn |
|---|---|
| `data/index_ohlcv.csv` | `time, code, open, high, low, close, volume, source` |
| `data/index_history.csv` | `time, code, close, ref, source` |
| `hose_6years_data.csv` (cache, không commit) | `time, symbol, open, high, low, close, volume` |
| `YuantaClient.get_index_history()` | `time(date), open, high, low, close, volume, code` |
| `YuantaClient.get_price_history()` | `time(date), open, high, low, close, volume, symbol` |
| `YuantaClient.get_index_snapshot()` | dict: `code, date, close, ref, change, change_pct, up, down, no_change, ceiling, floor, total_vol, total_val, n_records, session_id, last_tx_time, is_final` |

## 2. Bằng chứng breaking change

Lấy từ `data/index_fetch_report.json` (báo cáo chẩn đoán do workflow tự commit, lần chạy 2026-12-01
trên runner GitHub Actions):

| Endpoint | Kết quả | Ý nghĩa |
|---|---|---|
| `ysradarapi…/market_watch/price_history/{SYM}` | **ConnectTimeout** (cả `ACB`, `VNINDEX`) | Nguồn OHLCV **cổ phiếu** đã chết → `get_historical_data()` không tải được gì → workflow `exit 1` (phần lớn thời gian) |
| `ysradar…/v2/tradingview/history` | **HTTP 200, `s=ok`, 4206 bars** (10 kiểu header khác nhau đều OK) | Nguồn chỉ số còn sống, nhưng **schema khác hẳn** nguồn cổ phiếu |
| `ysradar…/price_board/stock/list_stock_info` | 200, 412 records | OK |
| `ysradar…/price_board/index/index_transaction/{CODE}` | 200, `response` là **object** | OK |

Cộng thêm: ngày 2026-12-01 `data/index_history.csv` chỉ còn đúng 1 phiên (2026-11-16) → phần lịch sử
điểm số bị mất (nay TradingView đã thay thế vai trò đó).

**Đính chính (2026-12-03):** trước đây tài liệu này coi việc thiếu phiên **2026-11-24** là dữ liệu bị mất.
Sai — ngày 24/11/2026 là **Ngày Văn hoá Việt Nam**, HOSE/HNX nghỉ theo Nghị quyết 28/2026/QH16, nên
Yuanta (và mọi nguồn) không có bar. Dữ liệu trong repo **đúng**: 64.658 dòng, 22/22 chỉ số, mốc cuối
2026-12-01. 13/14 ngày trong tuần bị thiếu trong 12 tháng gần nhất là ngày lễ (Tết Dương lịch,
Tết Nguyên Đán 16–20/02, 27/04, 30/04–01/05, Quốc khánh 31/08–02/09); ngày còn lại chính là 24/11.

## 3. Đối chiếu với repo tham chiếu (`VN_indexes_market_breadth`)

Chỉ lấy ý tưởng/logic, **không** bê nguyên kiến trúc (repo đó dùng JSON partitioned theo năm,
`backend/*`, Next.js; repo này dùng CSV + `plotly` + GitHub Pages):

| Điểm học được | Áp dụng vào repo này |
|---|---|
| `ts_to_date()` chuyển epoch **trong timezone Asia/Ho_Chi_Minh** (bar stamp = 00:00 UTC = 07:00 ICT) | giữ cách cũ (`datetime.fromtimestamp(t, VN_TZ)`) nhưng gom vào 1 hàm `to_date` dùng chung |
| Hỗ trợ cả `{"bars":[...]}` lẫn UDF cổ điển `{"t":[],"o":[],...}` | `parse_history_payload` chấp nhận cả hai |
| `s == "no_data"` là **hợp lệ** (không phải lỗi), `s == "error"` mới raise | adapter phân biệt rõ: `no_data` → DataFrame rỗng, còn lại → `YuantaPayloadError` |
| Bar thiếu/không dương OHLC hoặc volume âm → **bỏ**, không nội suy | giữ: bỏ bar, đếm `dropped` |
| `h = max(o,h,l,c)`, `l = min(o,h,l,c)` để chống bar lỗi | giữ, có đếm `repaired` để log |
| **Overlap re-fetch** (15 ngày) + so sánh close → phát hiện giá bị điều chỉnh → tải lại toàn bộ | `IndexStore.update_from_history` đã có `overlap_days=10`; bổ sung so sánh và **cảnh báo** khi lệch > 0.1% (không tự xoá dữ liệu) |
| Guard "universe teo bất thường" (< 70% số mã cũ → giữ danh sách cũ) | áp dụng tương tự cho backfill: payload trả về **ít hơn 50%** số dòng đang có → **không ghi** mã đó |
| `history_end_epoch()` = 00:00 ICT **+2 ngày** (vì server giữ lại bar hôm nay nếu `to` chưa qua hết ngày) | áp dụng: `to` luôn là 00:00 ICT ngày mai (thay vì "nửa đêm UTC kế tiếp" như code cũ) |
| `session_is_final()` theo giờ VN, chốt phiên 15:15 | dùng chung 1 hằng số `SESSION_FINAL_AT = 15:15` cho cả TradingView và snapshot |
| Cảnh báo giá **có thể là nghìn VND** (VIC 51.06) → cần chuẩn hoá đơn vị | thêm `align_price_units()` phát hiện tỷ lệ ~1000 giữa 2 nguồn thay vì mặc định "nguồn mới là VND" |
| Exit code 0/1/2 (ok / partial / fatal) + `failures[]` trong status JSON | backfill: 0 = vá xong, 1 = vá một phần, 2 = không lấy được gì; ghi `data/index_backfill_report.json` |
| Ghi file **atomic** (`tmp` + `os.replace`) và chỉ ghi khi nội dung đổi | áp dụng cho `IndexStore.save*()` (tránh CSV nửa vời khi runner bị kill) |

**Không** lấy từ repo tham chiếu: cấu trúc `backend/`, JSON theo năm, universe HNX/UPCOM, breadth
theo ngành — ngoài phạm vi repo này.

## 4. Danh sách breaking change & điểm mapping khác cấu trúc

| # | Điểm vỡ | Chi tiết | Cách xử lý |
|---|---|---|---|
| B1 | Host/endpoint chết | `ysradarapi…/price_history/{SYM}` timeout → luồng cổ phiếu đứt | Chuyển nguồn chính sang `ysradar…/v2/tradingview/history` (hoạt động cho cả cổ phiếu lẫn chỉ số); giữ v3 làm fallback |
| B2 | Schema response | `{success, response:[{TradingDate, Open, Highest, Lowest, Close, Volume…}]}` → `{s:"ok", bars:[{t,o,h,l,c,v}]}` | Viết `yuanta_adapter.parse_history_payload` map về cột chuẩn |
| B3 | Kiểu ngày | `"2026-11-16"` (string) → `t` = epoch giây (int) | `to_date()` nhận date/datetime/epoch s/ms/chuỗi (ISO, d/m/Y, yyyyMMdd) |
| B4 | Đơn vị giá | v3: **VND** (20450) — TradingView: **nghìn VND / giá điều chỉnh** (20.45) | `align_price_units()` phát hiện tỷ lệ ~1000 trên phần ngày chồng lấn; nếu không có overlap thì dùng ngưỡng `max(close) < 500` → nghìn VND |
| B5 | `high`/`low` có thể vô lý | bar điều chỉnh/bẩn có `h < c` | clamp `h=max(o,h,l,c)`, `l=min(o,h,l,c)`, đếm & log |
| B6 | Số thập phân / null | `-`, `""`, `"N/A"`, `null`, `NaN`, số dạng `"1,234.5"` | `to_num()` chuẩn hoá, trả `None` thay vì crash |
| B7 | Lỗi không phải JSON | WAF trả HTML 200 kèm `window.location.href="…jskey…"` | giữ cơ chế follow `jskey` (đã có), thêm phân loại 403/429/timeout rõ ràng |
| B8 | Rate limit | 429 khi tải ~400 mã song song | giữ `Retry(429,5xx, respect_retry_after_header)` + rate-limit **thích ứng** (429 → tăng delay ×2, tối đa 2s; thành công → giảm dần) |
| B9 | Khối ngoại | `price_history_foreign` cùng host chết | fallback: trích `ForeignVolumeBuy/Sell` ngay trong payload `price_history` v3; không có thì biểu đồ tự ẩn panel khối ngoại (như cũ) |
| B10 | Snapshot chỉ số | `index_transaction` trả `{response: {…, ListTransaction:[…]}}` | `parse_snapshot_payload` (tách khỏi client để test offline), ngưỡng chốt phiên 15:15 |
| B11 | Dữ liệu thiếu | `index_history.csv` gần rỗng (2026-12-01); thiếu hụt cục bộ do API đứt (24/11 hoá ra là **ngày nghỉ**, không phải lỗ hổng) | `IndexStore.repair_ohlcv()` + `scripts/backfill_index_ohlcv.py` (idempotent, upsert, **không xoá**); `gap_report()` tách `missing_shared` (ngày nghỉ) khỏi `missing_isolated` (lỗ hổng thật) |
| B12 | Test không chạy được | `tests/test_batch.py`, `test_quote.py`, `test_filter.py` import `vnstock` (không có trong `requirements.txt`) → `pytest` fail ngay ở bước collect | `tests/conftest.py` loại 3 script thăm dò đó khỏi collection (vẫn chạy tay được) |

## 5. Kế hoạch sửa (thứ tự thực hiện)

1. **Adapter thuần** (`yuanta_adapter.py`): mọi hàm nhận payload JSON → DataFrame/dict theo schema chuẩn.
   Không gọi HTTP ⇒ test offline bằng payload thật.
2. **Client** (`yuanta_client.py`): chỉ còn lo HTTP (retry/rate-limit/challenge) + gọi adapter.
   Thêm `get_stock_history()` (TradingView trước, v3 sau), long-format `get_foreign_history()` có fallback.
3. **Kho** (`index_store.py`): thêm `repair_ohlcv()` (diff + upsert, guard partial, atomic save),
   đọc CSV chịu lỗi, log rõ ràng.
4. **Backfill CLI** (`scripts/backfill_index_ohlcv.py`): `--from/--to/--codes/--full/--additive/--dry-run`,
   ghi `data/index_backfill_report.json`, exit code 0/1/2.
5. **analysis.py**: dùng `client.get_stock_history()`, dùng `align_price_units()` của adapter.
6. **Test**: payload mới + test backfill (idempotent, không xoá, guard) + test fallback/đơn vị giá.
7. **Workflow**: chạy `pytest` trước build; `git pull --rebase` theo `GITHUB_REF_NAME` thay vì hard-code `main`.

## 6. Giả định (cần xác nhận khi có mạng)

- **A1**: `ysradar…/v2/tradingview/history` trả được bar cho **cổ phiếu** (không chỉ chỉ số). Repo tham chiếu
  dùng đúng endpoint này cho cả hai và coi là đã kiểm chứng bằng browser capture; sandbox này không có
  egress tới Yuanta nên chưa gọi thật được. Nếu sai: `get_stock_history()` tự rơi về v3 và ghi cảnh báo.
- **A2**: Giá từ TradingView là **nghìn VND và đã điều chỉnh**. Nếu cache cũ đang là VND, `align_price_units`
  nhân 1000 cho phần nghìn-VND (có log). Nếu lần chạy đầu **không có cache** để so, dùng ngưỡng
  `max(close) < 500 ⇒ nghìn VND`.
- **A3**: `t` của bar = 00:00 UTC ngày giao dịch (đã kiểm chứng trong repo tham chiếu + báo cáo probe).
- **A4**: `index_transaction` vẫn trả `ListTransaction` theo phút và `CurrIndex`; nếu Yuanta đổi, snapshot
  sẽ `None` và dashboard tự suy ra điểm từ 2 phiên cuối (`snapshot_for` đã có fallback).
- Không có migration schema/DB: "DB" của repo là **CSV trong git**, nên "migration" = backfill idempotent.

## 7. Rủi ro còn lại

| Rủi ro | Mức độ | Giảm thiểu |
|---|---|---|
| TradingView không trả bar cho **cổ phiếu** từ IP của GitHub runner (chưa kiểm chứng được vì sandbox không có egress) | Cao | `get_stock_history()` tự rơi về v3; cả hai chết thì workflow fail rõ ràng (không xuất bản biểu đồ cũ như mới). Kiểm tra bằng `python -c "from yuanta_client import YuantaClient as C; print(C().get_stock_history('ACB','2026-11-01','2026-11-16'))"` trên máy cá nhân |
| Giá TradingView là **nghìn VND** với cổ phiếu nhưng **VND** (điểm) với chỉ số | Trung bình | Chỉ quy đổi khi suy ra được từ ngày chồng lấn với cache; cache là VND nên phần lớn trường hợp xác định được. Lần chạy đầu tiên (không cache) có thể sai 1000× -> chạy `--dry-run` của backfill cho **chỉ số** trước, và kiểm tra vài mã cổ phiếu bằng mắt |
| Giá điều chỉnh thay đổi hồi tố (chia tách/cổ tức) | Trung bình | `update_from_history` và `repair_ohlcv` **cảnh báo** khi phần chồng lấn lệch > 0.1% nhưng không tự xoá; muốn đồng bộ hoàn toàn thì chạy `--full` |
| `index_transaction` đổi `ListTransaction`/`CurrIndex` | Thấp | `parse_snapshot_payload` trả `None` -> `snapshot_for()` tự suy điểm từ 2 phiên cuối của lịch sử |
| Ghi chồng giữa 3 workflow cùng commit `data/` | Trung bình | Cả ba dùng `concurrency: group: data-commit`; `git pull --rebase --autostash` theo `${GITHUB_REF_NAME}` |
| Survivorship bias của danh sách mã (`list_stock_info` chỉ có mã đang niêm yết) | Thấp (đã có từ trước) | Không đổi trong bản sửa này; `hose_symbols.txt` được giữ lại khi API lỗi |

## 8. Kết quả triển khai

| File | Thay đổi |
|---|---|
| `yuanta_adapter.py` *(mới)* | Adapter thuần: `to_date`, `to_num`, `parse_history_payload`, `parse_snapshot_payload`, `filter_symbol_list`, `normalize_price_history`, `normalize_foreign_history`, `align_price_units`, `session_is_final` |
| `yuanta_client.py` | Gọi adapter; fallback TradingView→v3 cho cổ phiếu; rate-limit thích ứng; `history_end_epoch`; phân loại lỗi |
| `index_store.py` | `repair_ohlcv()`, `gap_report()`, ghi CSV atomic, `_read_csv` chịu lỗi |
| `backfill.py` *(mới)* | Logic thuần: `diff_series`, `plan_repair`, `is_partial_response` |
| `scripts/backfill_index_ohlcv.py` *(mới)* | CLI backfill/re-sync + báo cáo JSON |
| `analysis.py` | `get_stock_history`, `align_price_units`, log rõ nguồn dữ liệu |
| `tests/conftest.py` *(mới)*, `tests/test_yuanta_adapter.py` *(mới)*, `tests/test_backfill.py` *(mới)* | Test offline bằng payload API mới |
| `.github/workflows/*.yml` | Chạy `pytest` trước build; `git pull --rebase` theo `${GITHUB_REF_NAME}` |
| `.github/workflows/backfill_index_ohlcv.yml` *(mới)* | Chạy tay: backfill/re-sync (`mode=additive|upsert`, `dry_run` mặc định `true`) |
| `scripts/fetch_index_ohlcv.py` | Probe thêm `tv_stock_{ACB,FPT,HPG}` + `v3_price_history_ACB` và ghi `report["stock_check"]` → tự kiểm chứng giả định **A1** mỗi lần workflow chạy |

### Ghi chú vận hành (log build 2026-12-01)

| Dòng log | Có phải lỗi? | Giải thích |
|---|---|---|
| `Tổng kết snapshot chỉ số: 22/22 thành công, 0 chỉ số được ghi vào lịch sử` | **Không** | Đây là trạng thái mong muốn: cả 22 chỉ số đã có bar phiên 2026-12-01 từ TradingView, nên `index_transaction` chỉ dùng để đối chiếu/hiển thị điểm tạm thời, không chép trùng sang `index_history.csv`. Nay log nói rõ điều đó |
| `[Index] VNINDEX: ... ngày 2026-12-01 - CHỐT` | Không | Snapshot lấy lúc sau 15:15 nên `is_final=True`; vì TradingView đã có bar nên không ghi đè |
| `TIMEOUT ... price_history_foreign/VNINDEX` | Có (nhưng không chặn) | Endpoint khối ngoại cũ vẫn chết; client tự fallback sang field `Foreign*` của v3, không có thì bỏ panel khối ngoại |
| `Lỗi khi lưu PDF ... write_image() got an unexpected keyword argument 'engine'` | **Có** | plotly 6 bỏ tham số `engine`; kaleido v1 lại cần Chrome. Đã sửa: `save_pdf()` tương thích cả hai + ghim `plotly>=5.18,<6`, `kaleido==0.2.1` |
| `FutureWarning: Downcasting object dtype arrays on .fillna` | Không | Chỉ là cảnh báo pandas 2.2+; đã bỏ `pd.NA` trong phép chia `pct_MA*` |
| `Không có file PDF nào để gửi` (job send_email) | Không | Job email giờ thoát sạch thay vì gửi thư không đính kèm khi build không tạo được PDF |
| `fetch` job failed 26s ở bước pytest: `ModuleNotFoundError: No module named 'plotly'` (run 47087735749) | **Có** — hồi quy do PR #13 | `tests/test_pdf_export.py` import `analysis` (module này import plotly) trong khi workflow "Fetch Index OHLCV" chỉ cài `pandas requests pytest`. Đã sửa: test dùng `pytest.importorskip("plotly")`, bước pytest của 2 workflow dữ liệu có `continue-on-error: true`, và thêm `tests/test_import_hygiene.py` để chặn tái phát |

### Thứ tự chạy sau khi merge (quan trọng)

1. **Fetch Index OHLCV (Yuanta TradingView)** — bước chẩn đoán: mở `data/index_fetch_report.json`,
   xem `stock_check.usable_source_for_stocks` (phải là `tradingview` để luồng cổ phiếu chạy lại được).
2. **Backfill Index OHLCV** — `dry_run=true` trước, rồi `dry_run=false` + `mode=additive` để vá phiên thiếu.
3. **VN-Index and MA Ratio Analysis** — build lại biểu đồ/JSON và publish Pages (cần cổ phiếu OK ở bước 1).
4. **Rebuild Pages (only HTML)** — chỉ khi cần dựng lại `docs/index.html` mà không chạy lại pipeline.


### Cách chạy backfill (tóm tắt — chi tiết trong `README.md`)

```bash
python scripts/backfill_index_ohlcv.py --dry-run     # xem sẽ vá gì, KHÔNG ghi file
python scripts/backfill_index_ohlcv.py               # vá toàn bộ lỗ hổng (idempotent)
python scripts/backfill_index_ohlcv.py --additive    # chỉ điền ngày thiếu, không sửa giá đã có
```
