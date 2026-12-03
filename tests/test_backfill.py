"""
Test offline cho cơ chế backfill / re-sync (`IndexStore.repair_ohlcv`, `gap_report`) và
đường fallback của client (TradingView -> v3 price_history).

Trọng tâm: KHÔNG được làm mất dữ liệu cũ, phải idempotent, và chịu được payload thiếu.
"""
import json
import os
import sys
from datetime import date, datetime, timedelta
from unittest.mock import MagicMock

import pandas as pd
import pytest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from index_store import IndexStore  # noqa: E402
from yuanta_client import VN_TZ, YuantaClient  # noqa: E402


def _bars(days, start_close=1700.0):
    """Bar TradingView cho `days` (date) -> payload {"s":"ok","bars":[...]}."""
    from yuanta_adapter import vn_midnight_epoch

    return {"s": "ok", "bars": [
        {"t": vn_midnight_epoch(d), "o": start_close + i, "h": start_close + i + 5,
         "l": start_close + i - 5, "c": start_close + i, "v": 1000 + i}
        for i, d in enumerate(days)
    ]}


def _stub_client(payload=None, by_symbol=None, empty_for=()):
    """Client giả: trả payload theo mã, không gọi mạng."""
    c = YuantaClient(rate_limit_delay=0)

    def fake_get_index_history(code, from_date="2010-01-01", to_date=None):
        if code in empty_for:
            return pd.DataFrame(columns=["time", "open", "high", "low", "close", "volume", "code"])
        body = (by_symbol or {}).get(code, payload)
        if body is None:
            return pd.DataFrame(columns=["time", "open", "high", "low", "close", "volume", "code"])
        import yuanta_adapter as A
        return A.parse_history_payload(body, code).frame

    c.get_index_history = MagicMock(side_effect=fake_get_index_history)
    return c


DAYS = [date(2026, 11, 20), date(2026, 11, 23), date(2026, 11, 24), date(2026, 11, 25)]


# ------------------------------------------------------------------ gap_report
def test_gap_report_separates_market_holidays_from_real_gaps(tmp_path):
    """Ngày mà NHIỀU mã cùng thiếu = ngày nghỉ/halt (vd 24/11/2026 - Ngày Văn hoá Việt Nam);
    ngày chỉ một mã thiếu mới là lỗ hổng THẬT cần backfill."""
    st = IndexStore(str(tmp_path / "h.csv"), str(tmp_path / "o.csv"))
    rows = []
    # VNINDEX (mốc chuẩn) có 24/11; VN30 & VNREAL cùng thiếu 24/11 -> ngày "dùng chung"
    # VN30 thiếu thêm 25/11 mà 2 mã kia có -> lỗ hổng lẻ của riêng VN30
    for d in (date(2026, 11, 20), date(2026, 11, 23), date(2026, 11, 24),
              date(2026, 11, 25), date(2026, 11, 26)):
        rows.append({"time": d, "code": "VNINDEX", "open": 1.0, "high": 1.0, "low": 1.0,
                     "close": 1.0, "volume": 1.0, "source": "x"})
    for code in ("VN30", "VNREAL"):
        for d in (date(2026, 11, 20), date(2026, 11, 23), date(2026, 11, 25), date(2026, 11, 26)):
            if code == "VN30" and d == date(2026, 11, 25):
                continue
            rows.append({"time": d, "code": code, "open": 1.0, "high": 1.0, "low": 1.0,
                         "close": 1.0, "volume": 1.0, "source": "x"})
    st.upsert_ohlcv(pd.DataFrame(rows))
    rep = st.gap_report(["VNINDEX", "VN30", "VNREAL"])
    assert rep["VN30"]["missing_shared"] == ["2026-11-24"]        # 2/3 mã thiếu -> ngày nghỉ
    assert rep["VN30"]["missing_isolated"] == ["2026-11-25"]      # 1/3 mã thiếu -> lỗ hổng thật
    assert rep["VNREAL"]["missing_isolated"] == []
    assert rep["VNINDEX"]["missing_count"] == 0


def test_gap_report_lists_missing_sessions_against_vnindex(tmp_path):
    st = IndexStore(str(tmp_path / "h.csv"), str(tmp_path / "o.csv"))
    rows = pd.DataFrame({
        "time": DAYS * 2,
        "code": ["VNINDEX"] * 4 + ["VN30"] * 4,
        "open": 1.0, "high": 1.0, "low": 1.0, "close": 1.0, "volume": 1.0,
        "source": "yuanta_tradingview",
    })
    st.upsert_ohlcv(rows[rows["code"] == "VNINDEX"])
    # VN30 thiếu một phiên mà VNINDEX có (mô phỏng lỗ hổng đồng bộ)
    st.upsert_ohlcv(rows[(rows["code"] == "VN30") & (rows["time"] != date(2026, 11, 24))])

    rep = st.gap_report(["VNINDEX", "VN30"])
    assert rep["VNINDEX"]["missing_count"] == 0
    assert rep["VN30"]["missing_dates"] == ["2026-11-24"]
    assert rep["VN30"]["n_rows"] == 3
    assert rep["VN30"]["missing_isolated"] == ["2026-11-24"]   # thiếu lẻ tẻ = lỗ hổng thật
    assert rep["VN30"]["missing_shared"] == []


# ------------------------------------------------------------------ repair_ohlcv
def test_repair_fills_missing_session_and_is_idempotent(tmp_path):
    st = IndexStore(str(tmp_path / "h.csv"), str(tmp_path / "o.csv"))
    existing = pd.DataFrame({
        "time": [d for d in DAYS if d != date(2026, 11, 24)], "code": "VNINDEX",
        "open": 1700.0, "high": 1705.0, "low": 1695.0, "close": 1701.0, "volume": 1000.0,
        "source": "yuanta_tradingview",
    })
    st.upsert_ohlcv(existing)
    st.save_ohlcv()

    client = _stub_client(_bars(DAYS))
    res = st.repair_ohlcv(client, ["VNINDEX"], from_date="2026-11-20")
    assert res["VNINDEX"]["added"] == 1 and res["VNINDEX"]["status"] == "ok"
    assert len(st.ohl[st.ohl["code"] == "VNINDEX"]) == 4
    assert os.path.exists(str(tmp_path / "o.csv"))

    # Chạy lần 2 trên kho đã tải từ đĩa -> không thêm gì, không đổi giá
    st2 = IndexStore(str(tmp_path / "h.csv"), str(tmp_path / "o.csv"))
    before = st2.ohl.copy()
    res2 = st2.repair_ohlcv(_stub_client(_bars(DAYS)), ["VNINDEX"], from_date="2026-11-20")
    assert res2["VNINDEX"]["added"] == 0
    assert st2.ohl.equals(before)


def test_repair_never_deletes_dates_older_than_source_window(tmp_path):
    """Nguồn chỉ trả 30 ngày gần nhất vẫn không được làm mất lịch sử 2010->nay."""
    st = IndexStore(str(tmp_path / "h.csv"), str(tmp_path / "o.csv"))
    old = pd.DataFrame({"time": [date(2015, 1, 5), date(2015, 1, 6), date(2026, 11, 20)],
                        "code": "VNINDEX", "open": 1.0, "high": 1.0, "low": 1.0,
                        "close": 500.0, "volume": 1.0, "source": "yuanta_tradingview"})
    st.upsert_ohlcv(old)
    st.repair_ohlcv(_stub_client(_bars([date(2026, 11, 20), date(2026, 11, 23)])), ["VNINDEX"],
                    from_date="2015-01-05")
    times = set(st.ohl["time"])
    assert date(2015, 1, 5) in times and date(2015, 1, 6) in times      # dữ liệu cũ còn nguyên
    assert date(2026, 11, 23) in times                                  # phiên mới được thêm


def test_repair_additive_keeps_existing_prices(tmp_path):
    st = IndexStore(str(tmp_path / "h.csv"), str(tmp_path / "o.csv"))
    st.upsert_ohlcv(pd.DataFrame({"time": DAYS[:2], "code": "VNINDEX", "open": 1.0, "high": 1.0,
                                  "low": 1.0, "close": 9999.0, "volume": 1.0, "source": "old"}))
    res = st.repair_ohlcv(_stub_client(_bars(DAYS)), ["VNINDEX"], additive_only=True, from_date="2026-11-20")
    assert res["VNINDEX"]["added"] == 2 and res["VNINDEX"]["updated"] == 0
    kept = st.ohl[(st.ohl["code"] == "VNINDEX") & (st.ohl["time"] == DAYS[0])]["close"].iloc[0]
    assert kept == 9999.0            # --additive: không sửa giá đã có


def test_repair_upsert_mode_reports_price_updates(tmp_path):
    st = IndexStore(str(tmp_path / "h.csv"), str(tmp_path / "o.csv"))
    st.upsert_ohlcv(pd.DataFrame({"time": DAYS[:2], "code": "VNINDEX", "open": 1.0, "high": 1.0,
                                  "low": 1.0, "close": 1000.0, "volume": 1.0, "source": "old"}))
    res = st.repair_ohlcv(_stub_client(_bars(DAYS)), ["VNINDEX"], from_date="2026-11-20")
    assert res["VNINDEX"]["updated"] == 2           # cả 2 phiên đổi giá
    assert res["VNINDEX"]["added"] == 2


def test_repair_skips_partial_payload_to_avoid_data_loss(tmp_path):
    """API trả ít hơn 50% số dòng đang có (bị cắt) -> không ghi, chỉ báo partial_payload."""
    st = IndexStore(str(tmp_path / "h.csv"), str(tmp_path / "o.csv"))
    many = [date(2026, 9, 1) + timedelta(days=i) for i in range(60)]
    st.upsert_ohlcv(pd.DataFrame({"time": many, "code": "VNINDEX", "open": 1.0, "high": 1.0,
                                  "low": 1.0, "close": 1.0, "volume": 1.0, "source": "old"}))
    before = st.ohl.copy()
    res = st.repair_ohlcv(_stub_client(_bars(DAYS)), ["VNINDEX"], from_date="2026-09-01")
    assert res["VNINDEX"]["status"] == "partial_payload" and res["VNINDEX"]["added"] == 0
    assert st.ohl.equals(before)


def test_repair_dry_run_writes_nothing(tmp_path):
    path = str(tmp_path / "o.csv")
    st = IndexStore(str(tmp_path / "h.csv"), path)
    res = st.repair_ohlcv(_stub_client(_bars(DAYS)), ["VNINDEX"], dry_run=True)
    assert res["VNINDEX"]["status"] == "dry_run"
    assert not os.path.exists(path)


def test_repair_handles_one_failing_symbol_without_touching_others(tmp_path):
    st = IndexStore(str(tmp_path / "h.csv"), str(tmp_path / "o.csv"))
    client = _stub_client(by_symbol={"VNINDEX": _bars(DAYS)}, empty_for=("VN30",))
    res = st.repair_ohlcv(client, ["VNINDEX", "VN30"], from_date="2026-11-20")
    assert res["VN30"]["status"] == "no_data" and res["VNINDEX"]["added"] == 4
    assert len(st.ohl[st.ohl["code"] == "VN30"]) == 0


# ------------------------------------------------------------------ client fallback
def _resp(payload, status=200, text=None):
    r = MagicMock()
    r.status_code = status
    r.raise_for_status.return_value = None
    r.json.return_value = payload
    r.text = text if text is not None else json.dumps(payload)
    r.content = r.text.encode()
    r.url = "https://x"
    r.headers = {"Content-Type": "application/json"}
    return r


def test_client_falls_back_to_v3_when_tradingview_has_no_data():
    """TradingView `no_data` -> client thử v3 price_history (nguồn dự phòng) rồi mới bỏ cuộc."""
    v3 = {"success": True, "response": [{"TradingDate": "2026-11-16", "Close": 20450, "Open": 20350,
                                         "Highest": 20450, "Lowest": 20300, "Volume": 6816000}]}
    c = YuantaClient(rate_limit_delay=0)
    c.session = MagicMock()
    c.session.get.side_effect = [_resp({"s": "no_data"}), _resp(v3)]
    df = c.get_stock_history("ACB", "2026-11-01", "2026-11-16")
    assert len(df) == 1 and df["close"].iloc[0] == 20450 and df["symbol"].iloc[0] == "ACB"
    assert c.source_usage.get("price_history_v3") == 1


def test_client_prefers_tradingview_when_available():
    tv = {"s": "ok", "bars": [{"t": 1794182400, "o": 20.0, "h": 20.5, "l": 19.9, "c": 20.45, "v": 1000}]}
    c = YuantaClient(rate_limit_delay=0)
    c.session = MagicMock()
    c.session.get.return_value = _resp(tv)
    df = c.get_stock_history("ACB", "2026-11-01", "2026-11-16")
    assert df["close"].iloc[0] == 20.45 and c.session.get.call_count == 1
    assert c.source_usage.get("tradingview") == 1


def test_client_records_429_and_backs_off(capsys):
    c = YuantaClient(rate_limit_delay=0)
    err = MagicMock()
    err.status_code = 429
    err.raise_for_status.side_effect = __import__("requests").exceptions.HTTPError(response=err)
    err.text = "Too Many Requests"
    c.session = MagicMock()
    c.session.get.return_value = err
    assert c.get_index_symbols("HOSE") == []
    assert c.rate_limited >= 1 and c.rate_limit_delay > 0
    assert "GIỚI HẠN" in capsys.readouterr().out


def test_client_foreign_falls_back_to_v3_fields(monkeypatch):
    """Endpoint price_history_foreign chết -> suy ra khối ngoại từ ForeignVolumeBuy/Sell của v3."""
    v3 = {"success": True, "response": [
        {"TradingDate": "2026-11-16", "Close": 20450, "Volume": 6816000,
         "ForeignVolumeBuy": 1945600, "ForeignVolumeSell": 3785000},
        {"TradingDate": "2026-11-13", "Close": 20350, "Volume": 10119400,
         "ForeignVolumeBuy": 4286600, "ForeignVolumeSell": 4153900}]}
    c = YuantaClient(rate_limit_delay=0)
    c.session = MagicMock()
    c.session.get.side_effect = [_resp({"success": False, "response": []}), _resp(v3)]
    df = c.get_foreign_history("ACB", "2026-11-01", "2026-11-16")
    assert df["foreign_net_vol"].tolist() == [4286600 - 4153900, 1945600 - 3785000]
    assert c.source_usage.get("price_history_v3_foreign") == 1


# ------------------------------------------------------------------ CLI backfill
def test_backfill_cli_dry_run_then_apply(tmp_path, monkeypatch, capsys):
    """CLI: --dry-run không ghi, chạy thật thì vá và ghi báo cáo JSON; chạy lại không đổi gì."""
    sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "scripts"))
    import backfill_index_ohlcv as cli

    store_path = str(tmp_path / "o.csv")
    st = IndexStore(str(tmp_path / "h.csv"), store_path)
    st.upsert_ohlcv(pd.DataFrame({"time": DAYS[:2], "code": "VNINDEX", "open": 1.0, "high": 1.0,
                                  "low": 1.0, "close": 1000.0, "volume": 1.0, "source": "old"}))
    st.save_ohlcv()
    monkeypatch.setattr(cli, "YuantaClient", lambda **kw: _stub_client(_bars(DAYS)))
    report = str(tmp_path / "report.json")

    assert cli.main(["--codes", "VNINDEX", "--from", "2026-11-20", "--ohlcv", store_path,
                     "--report", report, "--dry-run"]) == 0
    assert not os.path.exists(report)

    assert cli.main(["--codes", "VNINDEX", "--from", "2026-11-20", "--ohlcv", store_path,
                     "--report", report]) == 0
    data = json.loads(open(report, encoding="utf-8").read())
    assert data["summary"]["added"] == 2 and data["mode"] == "upsert"
    assert data["per_code"]["VNINDEX"]["added"] == 2
    assert len(pd.read_csv(store_path)) == 4

    # Idempotent: chạy lại trên kho đầy đủ -> không thêm, vẫn exit 0
    assert cli.main(["--codes", "VNINDEX", "--from", "2026-11-20", "--ohlcv", store_path,
                     "--report", report]) == 0
    assert len(pd.read_csv(store_path)) == 4
    out = capsys.readouterr().out
    assert "idempotent" in out
