# TODO - VN-Index & MA Ratio website (GitHub Pages)

- [x] Confirm GitHub Pages publishing source/directory (use `/website` as Pages root).
- [ ] Ensure `website/data/market_breadth_daily.json` is produced with real VNINDEX values.
- [x] Add GitHub Pages workflow (`.github/workflows/pages.yml`).
- [ ] Test locally by serving `website/` and verifying the JSON fetch path.



## Sau khi Yuanta đổi API (12/2026)
- [x] Adapter `yuanta_adapter.py` cho payload TradingView + fallback v3.
- [x] `scripts/backfill_index_ohlcv.py` (idempotent, không xoá dữ liệu) + workflow chạy tay.
- [x] Unit test offline bằng payload thật (`python -m pytest tests -q` → 76 passed).
- [x] Tự động kiểm chứng giả định A1: probe `tv_stock_*` + `stock_check` trong `data/index_fetch_report.json` (workflow Fetch Index OHLCV).
- [ ] Chạy workflow theo thứ tự: Fetch Index OHLCV → Backfill (dry-run → additive) → VN-Index and MA Ratio Analysis → Rebuild Pages.
- [x] Xác nhận 24/11/2026 là ngày nghỉ (Ngày Văn hoá Việt Nam) → dữ liệu chỉ số KHÔNG thiếu phiên nào.
- [ ] Chạy backfill `--dry-run` để xác nhận `missing_isolated` rỗng (không có lỗ hổng thật).
