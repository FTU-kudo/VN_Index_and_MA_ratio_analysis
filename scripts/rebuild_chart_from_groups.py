"""
rebuild_chart_from_groups.py
============================
Dựng lại `output/market_breadth_chart.html` (biểu đồ 2 tầng) **hoàn toàn offline**, chỉ dùng
các artifact đã commit:

  - `output/breadth_groups.json`  : tỷ lệ % cổ phiếu > MA10/20/50/200 của từng nhóm + điểm chỉ số
  - `data/index_ohlcv.csv`        : OHLCV các chỉ số (VNINDEX, VN30, VNREAL, ...)

Vì sao cần: file giá từng cổ phiếu (`*.csv`) bị gitignore nên không thể chạy `analysis.py --build`
trong CI/không có mạng Yuanta. Workflow "Rebuild Pages (only HTML)" chỉ chạy `build_pages.py`,
tức là nó tái sử dụng đúng file HTML nguồn này. Nếu file nguồn còn là phiên bản 1 tầng (cũ) thì
trang sẽ không có tầng breadth riêng và JS (đặt `yaxis2.range = [0, 100]`) sẽ làm hỏng trục giá.

Cách dùng (sau đó chạy `python build_pages.py` để ra docs/index.html):

    python scripts/rebuild_chart_from_groups.py            # dựng lại chart nguồn
    python build_pages.py                                  # -> docs/index.html

Ghi chú: đây là bản dựng *hiển thị*. Giá trị pct_MA chính xác (đã áp ngưỡng mẫu tối thiểu
`analysis.min_valid_sample`) chỉ được tính lại khi workflow dữ liệu chạy với CSV cổ phiếu đầy đủ.
"""

from __future__ import annotations

import json
import os
import sys
from pathlib import Path

import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from analysis import plot_market_breadth  # noqa: E402

GROUPS_JSON = Path("output/breadth_groups.json")
INDEX_OHLCV = Path("data/index_ohlcv.csv")
OUT_HTML = Path("output/market_breadth_chart.html")

MA_KEYS = ["pct_MA10", "pct_MA20", "pct_MA50", "pct_MA200"]


def _to_num(series):
    """None -> NaN để giữ đúng khoảng trống, không biến thành 0."""
    return pd.to_numeric(pd.Series(series, dtype="object"), errors="coerce")


def build_stats(dates, group, foreign):
    """Dựng DataFrame daily_stats cho một nhóm, tái tạo tín hiệu Mua/Bán như `process_data`."""
    stats = pd.DataFrame({"time": pd.to_datetime(pd.Series(dates)).dt.date})
    for k in MA_KEYS:
        stats[k] = _to_num(group.get(k, [None] * len(dates))).to_numpy()

    # Giao cắt MA20 vs MA50 (dùng shift(1) để chống look-ahead bias — giống analysis.process_data)
    prev20 = stats["pct_MA20"].shift(1)
    prev50 = stats["pct_MA50"].shift(1)
    cross_up = (prev20 <= prev50) & (stats["pct_MA20"] > stats["pct_MA50"])
    cross_dn = (prev20 >= prev50) & (stats["pct_MA20"] < stats["pct_MA50"])

    stats["foreign_net_val"] = _to_num(foreign).fillna(0.0).to_numpy()
    has_foreign = bool((stats["foreign_net_val"] != 0).any())
    stats["breadth_buy_cross"] = (cross_up & ((~has_foreign) | (stats["foreign_net_val"] >= 0))).fillna(False)
    stats["breadth_sell_cross"] = (cross_dn & ((~has_foreign) | (stats["foreign_net_val"] <= 0))).fillna(False)
    return stats


def build_vnindex(dates, code="VNINDEX"):
    """Điểm chỉ số căn theo trục ngày của biểu đồ + OHLCV để hover."""
    if not INDEX_OHLCV.exists():
        return pd.DataFrame(columns=["time", "VNINDEX"])
    ohlcv = pd.read_csv(INDEX_OHLCV, parse_dates=["time"])
    ohlcv = ohlcv[ohlcv["code"] == code].copy()
    if ohlcv.empty:
        return pd.DataFrame(columns=["time", "VNINDEX"])
    ohlcv["time"] = ohlcv["time"].dt.date
    chart_dates = pd.DataFrame({"time": pd.to_datetime(pd.Series(dates)).dt.date})
    merged = chart_dates.merge(
        ohlcv[["time", "close", "open", "high", "low", "volume"]].drop_duplicates("time"),
        on="time", how="left",
    )
    merged = merged.rename(columns={
        "close": "VNINDEX", "open": "idx_open", "high": "idx_high",
        "low": "idx_low", "volume": "idx_volume",
    })
    return merged


def main(group_code: str = "HOSE") -> int:
    if not GROUPS_JSON.exists():
        print(f"LỖI: thiếu {GROUPS_JSON}", file=sys.stderr)
        return 1

    with open(GROUPS_JSON, encoding="utf-8") as fh:
        payload = json.load(fh)

    groups = payload.get("groups") or {}
    group = groups.get(group_code)
    if not group:
        print(f"LỖI: không có nhóm {group_code} trong {GROUPS_JSON}", file=sys.stderr)
        return 1

    dates = payload["dates"]
    foreign = payload.get("foreign_net_val") or [0.0] * len(dates)

    stats = build_stats(dates, group, foreign)
    vnindex = build_vnindex(dates)

    os.makedirs(OUT_HTML.parent, exist_ok=True)
    plot_market_breadth(
        stats,
        vnindex,
        MA_KEYS,
        "MA lines (MA10, MA20, MA50, MA200)",
        str(OUT_HTML),
        plot_start_date=dates[0],
        foreign_df=None,       # đã nhúng foreign_net_val vào stats
    )
    print(f"Đã dựng lại {OUT_HTML} ({OUT_HTML.stat().st_size:,} bytes) từ {GROUPS_JSON}")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1] if len(sys.argv) > 1 else "HOSE"))
