"""
Backfill / re-sync OHLCV các chỉ số vào `data/index_ohlcv.csv` (idempotent, không xoá dữ liệu).

Vì sao cần: Yuanta đổi API (12/2026) làm luồng đồng bộ đứt -> một số phiên có thể bị mất khỏi
`data/index_ohlcv.csv`. Script này vá lại đúng những phiên còn thiếu từ nguồn mới
(`ysradar…/v2/tradingview/history`), dựa trên chính lịch giao dịch của VNINDEX làm mốc.

Lưu ý về ngày nghỉ: ngày mà NHIỀU mã cùng thiếu là ngày sàn đóng cửa (lễ/halt) - ví dụ
**24/11/2026 là Ngày Văn hoá Việt Nam**, HOSE/HNX nghỉ nên không phải dữ liệu bị mất.
`gap_report()` tách các ngày đó vào `missing_shared` (chỉ để tham khảo) và chỉ coi
`missing_isolated` là lỗ hổng thật.

Ba chế độ:
  (mặc định)   upsert: bổ sung ngày thiếu + cập nhật giá ở các ngày đã có (nguồn mới thắng),
               KHÔNG bao giờ xoá ngày/dòng nào. Dùng khi chắc nguồn mới đúng đơn vị giá.
  --additive   CHỈ điền ngày thiếu, giữ nguyên 100% giá đã có. An toàn nhất khi mới chuyển nguồn.
  --full       tải lại toàn bộ từ --from (2010) cho các mã được chọn.

An toàn dữ liệu:
  * payload trả về ít hơn 50% số dòng đang có (API bị cắt/chặn) -> BỎ QUA mã đó, không ghi.
  * --dry-run: chỉ in kế hoạch, không ghi file.
  * ghi bằng file tạm + os.replace (không để lại CSV dở dang nếu bị kill).
  * báo cáo JSON: data/index_backfill_report.json (commit được, đọc lại không cần log).

Mã thoát: 0 = vá xong, 1 = vá một phần (có mã lỗi/partial), 2 = không lấy được gì.

Cách dùng
  python scripts/backfill_index_ohlcv.py --dry-run          # xem sẽ vá gì
  python scripts/backfill_index_ohlcv.py --additive         # chỉ điền ngày thiếu
  python scripts/backfill_index_ohlcv.py                    # upsert đầy đủ
  python scripts/backfill_index_ohlcv.py --codes VNINDEX,VN30 --from 2026-01-01
  python scripts/backfill_index_ohlcv.py --full --from 2010-01-01
"""
from __future__ import annotations

import argparse
import json
import os
import sys
from datetime import datetime

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import pandas as pd  # noqa: E402

from index_store import OHLCV_CSV, IndexStore, group_index_code  # noqa: E402
from yuanta_client import INDEX_GROUPS, VN_TZ, YuantaClient  # noqa: E402

REPORT_JSON = "data/index_backfill_report.json"


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="Backfill OHLCV chỉ số từ nguồn Yuanta TradingView (idempotent)")
    ap.add_argument("--from", dest="from_date", default="2010-01-01", help="Ngày bắt đầu tải (mặc định 2010-01-01)")
    ap.add_argument("--to", dest="to_date", default=None, help="Ngày kết thúc (mặc định hôm nay, giờ VN)")
    ap.add_argument("--codes", default="", help="Danh sách mã, cách nhau bởi dấu phẩy (mặc định: mọi nhóm trong INDEX_GROUPS)")
    ap.add_argument("--additive", action="store_true", help="Chỉ điền ngày thiếu, không sửa giá đã có")
    ap.add_argument("--full", action="store_true",
                    help="Tải lại từ --from (mặc định: chỉ xin từ phiên đầu tiên đang có trong kho)")
    ap.add_argument("--dry-run", action="store_true", help="Chỉ in kế hoạch, không ghi file")
    ap.add_argument("--min-rows", type=float, default=0.5,
                    help="Bỏ qua mã nếu API trả ít hơn tỷ lệ này so với số dòng đang có (mặc định 0.5)")
    ap.add_argument("--report", default=REPORT_JSON, help="Đường dẫn báo cáo JSON")
    ap.add_argument("--ohlcv", default=OHLCV_CSV, help="File OHLCV đích (mặc định data/index_ohlcv.csv)")
    args = ap.parse_args(argv)

    codes = ([c.strip().upper() for c in args.codes.split(",") if c.strip()]
             or sorted({group_index_code(g) for g in INDEX_GROUPS}))
    store = IndexStore(ohlcv_path=args.ohlcv)
    # Mặc định chỉ xin từ phiên đầu tiên đang có trong kho (nhanh, đủ để vá lỗ hổng phía sau);
    # --full thì xin lại từ --from (2010) để soát cả phần đầu bị thiếu của một mã mới.
    if args.full:
        from_date = args.from_date
    else:
        firsts = [d for d in (store.ohl.loc[store.ohl["code"] == c, "time"].min() for c in codes)
                  if d is not None and not pd.isna(d)]
        from_date = str(min(firsts)) if firsts else args.from_date
    print(f"Kho hiện tại: {len(store.ohl)} dòng, {store.ohl['code'].nunique()} mã -> {args.ohlcv}")

    # 1) Báo cáo lỗ hổng TRƯỚC khi vá (mốc so sánh). Lưu ý: báo cáo này so với lịch của VNINDEX
    #    nên KHÔNG thấy được ngày mà toàn bộ thị trường cùng thiếu (lỗi nguồn/nghỉ lễ) -> nguồn
    #    chuẩn để phát hiện là chính API (số "phiên mới" ở phần tổng kết bên dưới).
    gaps_before = store.gap_report(codes, from_date=from_date)
    total_missing = sum(v["missing_count"] for v in gaps_before.values())
    print(f"Lỗ hổng trước khi vá: {total_missing} phiên thiếu trên {len(codes)} mã.")
    for code in codes:
        g = gaps_before[code]
        if g["missing_count"]:
            preview = ", ".join(g["missing_dates"][:5]) + (" ..." if g["missing_count"] > 5 else "")
            print(f"  - {code}: thiếu {g['missing_count']} phiên (vd {preview})")

    client = YuantaClient(rate_limit_delay=0.2)
    results = store.repair_ohlcv(
        client, codes,
        from_date=from_date, to_date=args.to_date,
        additive_only=args.additive, dry_run=args.dry_run, min_ratio=args.min_rows,
    )

    gaps_after = store.gap_report(codes, from_date=from_date)
    remaining = sum(v["missing_count"] for v in gaps_after.values())
    failed = [c for c, r in results.items() if r["status"] in ("no_data", "partial_payload")]
    added = sum(r["added"] for r in results.values())
    updated = sum(r["updated"] for r in results.values())

    report = {
        "generated_at": datetime.now(VN_TZ).strftime("%Y-%m-%d %H:%M:%S %z"),
        "mode": "dry_run" if args.dry_run else ("additive" if args.additive else "upsert"),
        "from": from_date, "to": args.to_date or datetime.now(VN_TZ).strftime("%Y-%m-%d"),
        "codes": codes,
        "summary": {
            "rows_before": int(len(store.ohl)), "added": added, "price_updated": updated,
            "missing_before": total_missing, "missing_after": remaining,
            "failed": failed,
            "client": {"failed_requests": client.failed_requests, "rate_limited": client.rate_limited,
                       "parse_errors": client.parse_errors, "dropped_bars": client.dropped_bars,
                       "sources": client.source_usage},
        },
        "per_code": results,
        "gaps_before": gaps_before,
        "gaps_after": gaps_after,
    }
    if not args.dry_run:
        os.makedirs(os.path.dirname(args.report) or ".", exist_ok=True)
        with open(args.report, "w", encoding="utf-8") as f:
            json.dump(report, f, ensure_ascii=False, indent=2, default=str)

    print(f"\nTổng kết: +{added} phiên mới | {updated} phiên đổi giá | còn thiếu {remaining} "
          f"(trước {total_missing}) | mã lỗi/partial: {failed or 'không có'}")
    print(f"Kho sau khi vá: {len(store.ohl)} dòng -> {args.ohlcv}"
          + (" (dry-run: chưa ghi)" if args.dry_run else f" | báo cáo: {args.report}"))

    if added == 0 and updated == 0 and not failed:
        print("Không có gì cần vá - kho đã khớp với nguồn (idempotent: chạy lại vẫn không đổi).")
        return 0
    if len(failed) == len(codes):
        print("[LỖI] Không mã nào lấy được dữ liệu từ nguồn mới - kiểm tra mạng/chặn IP, "
              "hoặc đổi host bằng cách chạy từ máy cá nhân. Dữ liệu cũ KHÔNG bị thay đổi.")
        return 2
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
