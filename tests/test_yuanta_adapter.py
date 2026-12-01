"""
Test offline cho adapter API mới của Yuanta.

Payload dưới đây chép từ báo cáo chẩn đoán thật (`data/index_fetch_report.json`, lần chạy 2026-12-01)
và từ body của `tradingview/history` + `index_transaction` mà client nhận được:
  * TradingView (`s=ok, bars=[{t,o,h,l,c,v}]`) - nguồn CHÍNH sau khi Yuanta đổi API.
  * v3 `price_history` (`success/response`, PascalCase, giá VND) - nguồn cũ nay timeout.
  * v3 `index_transaction` (`response` là object) - snapshot phiên.
"""
import math
from datetime import date, datetime, timedelta

import pandas as pd
import pytest

import yuanta_adapter as A


# ------------------------------------------------------------------ payload mẫu
TV_VNINDEX = {"s": "ok", "bars": [
    {"t": 1794182400, "o": 1728.27, "h": 1728.27, "l": 1701.9, "c": 1714.32, "v": 678512401},
    {"t": 1794268800, "o": 1725.64, "h": 1743.07, "l": 1714.32, "c": 1743.07, "v": 876999156},
    {"t": 1794355200, "o": 1742.67, "h": 1751.57, "l": 1734.25, "c": 1746.9, "v": 680426042},
]}
TV_UDF = {"s": "ok", "t": [1794182400, 1794268800], "o": [1728.27, 1725.64], "h": [1728.27, 1743.07],
          "l": [1701.9, 1714.32], "c": [1714.32, 1743.07], "v": [678512401, 876999156]}
V3_PRICE = pd.DataFrame([
    {"TradingDate": "2026-11-16", "PerChange": 0.49, "Close": 20450, "Open": 20350, "Highest": 20450,
     "Lowest": 20300, "Volume": 6816000, "Value": 138922610000,
     "ForeignVolumeBuy": 1945600, "ForeignVolumeSell": 3785000},
    {"TradingDate": "2026-11-13", "PerChange": -0.25, "Close": 20350, "Open": 20350, "Highest": 20500,
     "Lowest": 20300, "Volume": 10119400, "ForeignVolumeBuy": 4286600, "ForeignVolumeSell": 4153900},
])
V3_STOCK_LIST = {"success": True, "response": [
    {"StockCode": "AAA", "Exchange": "HSX", "SymbolType": "ST"},
    {"StockCode": "AAM", "Exchange": "HSX", "SymbolType": "ST"},
    {"StockCode": "E1VFVN30", "Exchange": "HSX", "SymbolType": "ETF"},
    {"StockCode": "CACB2601", "Exchange": "HSX", "SymbolType": "CW"},
    {"StockCode": "ABC", "Exchange": "HNX", "SymbolType": "ST"},
]}


def _snapshot(day: datetime, close=3276.85, ref=3233.6):
    t0 = int(day.replace(hour=9, minute=0, second=55).timestamp())
    return {"success": True, "response": {
        "IndexCode": "VNREAL", "IndexName": "VNREAL", "RefIndex": ref, "CurrIndex": close,
        "Up": 13, "NoChange": 4, "Down": 27, "Ceiling": 0, "Floor": 0,
        "TotalVolTrade": 70163985, "TotalValTrade": 1684126779240, "TotalRecords": 3,
        "CurrTradingSessionID": "99",
        "ListTransaction": [{"Index": close - 47.42, "Volume": 0, "UnixTime": t0 + 60 * i} for i in range(3)],
    }}


# ------------------------------------------------------------------ số & ngày
@pytest.mark.parametrize("raw,expected", [
    ("1,234.5", 1234.5), ("1.234,5", 1234.5), ("20450", 20450.0), (20.45, 20.45),
    (None, None), ("-", None), ("N/A", None), ("", None), (float("nan"), None),
    (float("inf"), None), ("abc", None), (True, None), (" 1 234 ", 1234.0),
])
def test_to_num_handles_messy_numbers(raw, expected):
    got = A.to_num(raw)
    if expected is None:
        assert got is None
    else:
        assert got == pytest.approx(expected)


def test_to_date_accepts_epoch_seconds_ms_and_strings():
    assert A.to_date(1262563200) == date(2010, 1, 4)          # bar TradingView (00:00 UTC)
    assert A.to_date(1794182400) == date(2026, 11, 9)
    assert A.to_date(1794182400_000) == date(2026, 11, 9)     # mili-giây
    assert A.to_date("2026-11-16") == date(2026, 11, 16)      # v3 cũ
    assert A.to_date("16/11/2026") == date(2026, 11, 16)
    assert A.to_date("20261116") == date(2026, 11, 16)
    assert A.to_date("2026-11-16T00:00:00Z") == date(2026, 11, 16)
    assert A.to_date(None) is None and A.to_date("-") is None and A.to_date("") is None


def test_history_end_epoch_is_vn_midnight_in_the_future():
    now = datetime(2026, 12, 1, 16, 0, tzinfo=A.VN_TZ)
    end = A.history_end_epoch(now)
    end_dt = datetime.fromtimestamp(end, A.VN_TZ)
    assert (end_dt.hour, end_dt.minute) == (0, 0)
    assert end_dt.date() == date(2026, 12, 3)      # +2 ngày: server chỉ trả bar hôm nay khi `to` đã qua hết ngày


def test_session_is_final_after_close_and_on_weekend():
    assert A.session_is_final(datetime(2026, 12, 1, 14, 0, tzinfo=A.VN_TZ)) is False
    assert A.session_is_final(datetime(2026, 12, 1, 15, 30, tzinfo=A.VN_TZ)) is True
    assert A.session_is_final(datetime(2026, 12, 5, 9, 0, tzinfo=A.VN_TZ)) is True   # thứ Bảy


# ------------------------------------------------------------------ lịch sử
def test_parse_history_bars_returns_standard_schema():
    r = A.parse_history_payload(TV_VNINDEX, "vnindex")
    assert list(r.frame.columns) == A.HISTORY_COLUMNS
    assert r.frame["close"].tolist() == [1714.32, 1743.07, 1746.9]
    assert str(r.frame["time"].iloc[0]) == "2026-11-09"
    assert (r.frame["code"] == "VNINDEX").all()
    assert r.stats["dropped"] == 0 and r.stats["shape"] == "bars"


def test_parse_history_classic_udf_layout():
    r = A.parse_history_payload(TV_UDF, "VNINDEX")
    assert len(r.frame) == 2 and r.stats["shape"] == "udf"
    assert r.frame["volume"].tolist() == [678512401, 876999156]


def test_parse_history_no_data_is_valid_empty():
    r = A.parse_history_payload({"s": "no_data"}, "XYZ")
    assert r.frame.empty and r.stats["status"] == "no_data"


def test_parse_history_error_status_raises():
    with pytest.raises(A.YuantaPayloadError):
        A.parse_history_payload({"s": "error", "errmsg": "boom"}, "XYZ")
    with pytest.raises(A.YuantaPayloadError):
        A.parse_history_payload("<html>blocked</html>", "XYZ")


def test_bad_bars_are_dropped_not_fatal_and_high_low_repaired():
    payload = {"s": "ok", "bars": [
        {"t": 1794182400, "o": 10, "h": 12, "l": 9, "c": 11, "v": 100},
        {"t": 1794268800, "o": 10, "h": 5, "l": 20, "c": 11, "v": -5},     # h<l: bar bẩn
        {"t": 1794355200, "o": 10, "h": 12, "l": 9, "c": None, "v": 100},  # thiếu close -> bỏ
        {"t": None, "o": 10, "h": 12, "l": 9, "c": 11, "v": 100},          # thiếu ngày -> bỏ
        {"t": 1794441600, "o": None, "h": None, "l": None, "c": 11, "v": 100},   # chỉ có close
        {"t": 1794182400, "o": 10, "h": 12, "l": 9, "c": 11.5, "v": 100},  # trùng ngày -> giữ bản cuối
    ]}
    r = A.parse_history_payload(payload, "ACB")
    assert r.stats["dropped"] == 2 and r.stats["duplicates"] == 1
    assert r.stats["bad_volume"] == 1 and r.stats["repaired"] == 1 and r.stats["missing_ohlc"] == 3
    assert r.frame["close"].tolist() == [11.5, 11.0, 11.0]
    # Bar bẩn (h < l) được kẹp về [min, max] của (o,h,l,c) = [5, 20]; volume âm -> 0
    bad = r.frame[r.frame["time"] == date(2026, 11, 10)].iloc[0]
    assert bad["high"] == 20 and bad["low"] == 5 and bad["volume"] == 0


def test_row_with_only_close_is_kept_with_ohlc_from_close():
    r = A.parse_history_payload({"s": "ok", "bars": [{"t": 1794182400, "c": 20.5}]}, "ACB")
    row = r.frame.iloc[0]
    assert (row["open"], row["high"], row["low"], row["close"]) == (20.5, 20.5, 20.5, 20.5)


# ------------------------------------------------------------------ v3 & danh sách mã
def test_normalize_v3_price_history_sorted_and_clipped():
    df = A.normalize_price_history(V3_PRICE, "acb")
    assert df["time"].tolist() == [date(2026, 11, 13), date(2026, 11, 16)]   # API trả mới nhất trước
    assert df["symbol"].unique().tolist() == ["ACB"]
    assert df["close"].tolist() == [20350.0, 20450.0]
    assert (df["high"] >= df[["open", "close", "low"]].max(axis=1)).all()


def test_normalize_v3_foreign_and_fallback_from_price_history():
    foreign = A.foreign_from_price_history(V3_PRICE, "ACB")
    assert list(foreign.columns) == A.FOREIGN_COLUMNS
    row = foreign[foreign["time"] == date(2026, 11, 16)].iloc[0]
    assert row["foreign_net_vol"] == 1945600 - 3785000


def test_filter_symbol_list_drops_etf_warrant_and_other_exchange():
    import yuanta_adapter

    records = yuanta_adapter.extract_records(V3_STOCK_LIST)
    assert yuanta_adapter.filter_symbol_list(records, exchange_only=True) == ["AAA", "AAM"]


def test_extract_records_handles_error_and_empty():
    assert A.extract_records({"success": True, "response": []}) == []
    assert A.extract_records({"success": False}) == []
    assert A.extract_records("garbage") == []
    assert A.extract_records({"success": True, "response": {"a": 1}}) == []


# ------------------------------------------------------------------ snapshot
def test_snapshot_past_day_is_final():
    day = datetime(2026, 11, 28, 14, 0, tzinfo=A.VN_TZ)
    snap = A.parse_snapshot_payload(_snapshot(day), "vnreal", now=datetime(2026, 12, 1, 10, 0, tzinfo=A.VN_TZ))
    assert snap["code"] == "VNREAL" and snap["close"] == 3276.85 and snap["ref"] == 3233.6
    assert snap["change"] == 43.25 and snap["change_pct"] == 1.34
    assert snap["is_final"] is True and snap["date"] == "2026-11-28"


def test_snapshot_today_before_1515_is_provisional():
    now = datetime(2026, 12, 1, 10, 30, tzinfo=A.VN_TZ)
    snap = A.parse_snapshot_payload(_snapshot(now), "VNREAL", now=now)
    assert snap["is_final"] is False


def test_snapshot_invalid_payloads_return_none():
    assert A.parse_snapshot_payload({"success": True, "response": []}, "VNINDEX") is None
    assert A.parse_snapshot_payload({"success": True, "response": {"CurrIndex": None}}, "VNINDEX") is None
    assert A.parse_snapshot_payload(None, "VNINDEX") is None


# ------------------------------------------------------------------ đơn vị giá
def _cached(closes, symbol="ACB"):
    return pd.DataFrame({
        "symbol": [symbol] * len(closes), "time": [date(2026, 11, 10 + i) for i in range(len(closes))],
        "open": closes, "high": closes, "low": closes, "close": closes,
    })


def test_align_price_units_scales_cache_when_ratio_is_1000():
    # Cache cũ lưu nghìn VND (20.45) trong khi nguồn mới trả VND (20450)
    cached = _cached([20.0, 20.45])
    new = pd.DataFrame({"symbol": ["ACB"] * 2, "time": [date(2026, 11, 10), date(2026, 11, 11)],
                        "close": [20000.0, 20450.0]})
    out, info = A.align_price_units(cached, new)
    assert info["method"] == "overlap_ratio" and 900 <= info["ratio"] <= 1100
    assert out["close"].tolist() == [20000.0, 20450.0]
    assert cached["close"].tolist() == [20.0, 20.45]      # input không bị sửa tại chỗ


def test_align_price_units_no_scaling_when_already_vnd():
    cached = _cached([20000.0, 20450.0])
    new = pd.DataFrame({"symbol": ["ACB"], "time": [date(2026, 11, 10)], "close": [20100.0]})
    out, info = A.align_price_units(cached, new)
    assert info["method"] == "none" and out["close"].tolist() == [20000.0, 20450.0]


def test_align_price_units_heuristic_without_overlap():
    cached = _cached([20.0, 20.45])       # nghìn VND
    new = pd.DataFrame({"symbol": ["ACB"], "time": [date(2026, 12, 1)], "close": [21000.0]})
    out, info = A.align_price_units(cached, new)
    assert info["method"] == "heuristic" and out["close"].iloc[0] == 20000.0


def test_infer_price_unit():
    assert A.infer_price_unit(_cached([20.0, 20.45])) == 1000.0
    assert A.infer_price_unit(_cached([20000.0])) == 1.0
    assert A.infer_price_unit(pd.DataFrame()) == 1.0


# ------------------------------------------------------------------ chống bot
def test_challenge_url_only_follows_yuanta_jskey_links():
    href = "https://ysradar.yuanta.com.vn/v2/tradingview/history?symbol=VNINDEX&jskey=abc"
    assert A.challenge_url(f'<script>window.location.href="{href}";</script>') == href
    assert A.challenge_url('{"s": "ok", "bars": []}') is None
    assert A.challenge_url(f'<script>window.location.href="https://evil.example.com/?jskey=x";</script>') is None
    assert A.challenge_url("x" * 5000) is None
