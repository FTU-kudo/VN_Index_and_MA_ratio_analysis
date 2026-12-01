"""
Adapter chuyển payload API Yuanta về schema chuẩn của repo
----------------------------------------------------------
Yuanta đổi API (12/2026): endpoint OHLCV cổ phiếu cũ `ysradarapi…/market_watch/price_history/{SYMBOL}`
(v3, trả `{success, response:[{TradingDate, Open, Highest, Lowest, Close, Volume…}]}`, giá VND) bị timeout,
trong khi endpoint TradingView `ysradar…/v2/tradingview/history` (trả `{s:"ok", bars:[{t,o,h,l,c,v}]}`,
`t` = epoch giây, thường là giá nghìn VND đã điều chỉnh) vẫn chạy tốt cho cả chỉ số lẫn cổ phiếu.

Module này là **lớp chuyển đổi thuần** (không gọi HTTP, không đọc/ghi file) để:
  * map cả hai định dạng về cùng một schema: time, open, high, low, close, volume, <code|symbol>
  * chuẩn hoá ngày (YYYY-MM-DD / ISO / epoch giây / epoch mili-giây), số (null, "-", "1,234.5", "1.234,5")
  * bỏ bar hỏng (OHLC thiếu/<=0) thay vì crash, sửa high/low vô lý (h >= max(o,c), l <= min(o,c))
  * phát hiện lệch đơn vị giá (VND vs nghìn VND) giữa cache cũ và nguồn mới
  * parse snapshot `index_transaction` và lọc danh sách mã

Nhờ vậy `yuanta_client.py` chỉ còn lo HTTP, `index_store.py` chỉ còn lo lưu trữ, và toàn bộ logic
mapping test được offline bằng payload thật (tests/test_yuanta_adapter.py).
"""
from __future__ import annotations

import math
import re
from urllib.parse import urlparse
from dataclasses import dataclass, field
from datetime import date, datetime, time as dtime, timedelta, timezone
from typing import Any, Dict, Iterable, List, Optional, Sequence, Tuple

import pandas as pd

VN_TZ = timezone(timedelta(hours=7))
# Giờ chốt phiên: bar/điểm của HÔM NAY trước mốc này là tạm thời, không được ghi vào lịch sử.
SESSION_FINAL_AT = dtime(15, 15)
PRICE_COLUMNS = ("open", "high", "low", "close")
HISTORY_COLUMNS = ["time", "open", "high", "low", "close", "volume", "code"]
FOREIGN_COLUMNS = [
    "time", "symbol",
    "foreign_buy_vol", "foreign_sell_vol", "foreign_net_vol",
    "foreign_buy_val", "foreign_sell_val", "foreign_net_val",
]
PRICE_UNIT_THRESHOLD = 500.0        # close lớn nhất < 500 => giá tính theo nghìn VND
PRICE_UNIT_RATIO_RANGE = (900.0, 1100.0)   # tỷ lệ API/cache nằm trong khoảng này => cache là nghìn VND

# Key phổ biến của response Yuanta / TradingView (không phân biệt hoa-thường khi đọc)
_RECORD_KEYS = ("response", "data", "items", "records", "result", "results", "list", "rows")
_CHALLENGE_HREF_RE = re.compile(r'window\.location\.href\s*=\s*["\']([^"\']+)["\']')
_NA_TOKENS = {"", "-", "--", "n/a", "na", "null", "none", "nan", "undefined"}


class YuantaPayloadError(ValueError):
    """Payload không đúng định dạng mong đợi (khác với 'no_data' - là trạng thái hợp lệ)."""


# --------------------------------------------------------------------- số & ngày
def to_num(value: Any) -> Optional[float]:
    """
    Chuyển giá trị bất kỳ về float, trả None cho null/'-'/'N/A'/NaN/inf.
    Hiểu cả '1,234.5' (phân cách nghìn) và '1.234,5' (thập phân kiểu VN).
    Không bao giờ raise -> API trả rác thì cột thành NaN chứ pipeline không chết.
    """
    if value is None or isinstance(value, bool):
        return None
    if isinstance(value, (int, float)):
        f = float(value)
        return f if math.isfinite(f) else None
    s = str(value).strip().replace("\u00a0", "").replace(" ", "")
    if s.lower() in _NA_TOKENS:
        return None
    if "," in s and "." in s:
        s = s.replace(".", "").replace(",", ".") if s.rfind(",") > s.rfind(".") else s.replace(",", "")
    elif "," in s:
        head, _, tail = s.partition(",")
        # '1,234' (nghìn) vs '1,5' (thập phân)
        s = s.replace(",", ".") if len(tail) != 3 or head in ("", "0") else s.replace(",", "")
    try:
        f = float(s)
    except ValueError:
        return None
    return f if math.isfinite(f) else None


def _epoch_unit(value: float) -> str:
    """Đoán đơn vị epoch: mili-giây (> 1e11) hay giây."""
    return "ms" if abs(value) > 1e11 else "s"


def to_date(value: Any, tz: timezone = VN_TZ) -> Optional[date]:
    """
    Chuyển về `datetime.date` theo giờ Việt Nam. Nhận:
      * date/datetime (datetime có tz -> đổi sang giờ VN trước khi lấy ngày)
      * epoch giây hoặc mili-giây (bar TradingView = 00:00 UTC của ngày giao dịch)
      * chuỗi 'YYYY-MM-DD', ISO datetime, 'YYYYMMDD', 'DD/MM/YYYY'
    Trả None nếu không hiểu -> dòng đó bị loại (và được đếm trong stats).
    """
    if value is None or isinstance(value, bool):
        return None
    if isinstance(value, datetime):
        return (value.astimezone(tz) if value.tzinfo else value).date()
    if isinstance(value, date):
        return value
    if isinstance(value, (int, float)):
        if not math.isfinite(float(value)) or float(value) <= 0:
            return None
        try:
            return datetime.fromtimestamp(float(value) / (1000.0 if _epoch_unit(float(value)) == "ms" else 1.0), tz).date()
        except (OverflowError, OSError, ValueError):
            return None
    s = str(value).strip()
    if not s or s.lower() in _NA_TOKENS:
        return None
    if re.fullmatch(r"\d{4}-\d{2}-\d{2}", s):
        try:
            return datetime.strptime(s, "%Y-%m-%d").date()
        except ValueError:
            return None
    if re.fullmatch(r"\d{8}", s) and s[:2] in ("19", "20"):
        try:
            return datetime.strptime(s, "%Y%m%d").date()
        except ValueError:
            return None
    if re.fullmatch(r"-?\d+(\.\d+)?", s):          # epoch dạng chuỗi
        return to_date(float(s), tz)
    for fmt in ("%d/%m/%Y", "%d-%m-%Y", "%Y/%m/%d"):
        try:
            return datetime.strptime(s, fmt).date()
        except ValueError:
            continue
    parsed = pd.to_datetime(s, errors="coerce")
    if parsed is pd.NaT or pd.isna(parsed):
        return None
    dt = parsed.to_pydatetime()
    return (dt.astimezone(tz) if dt.tzinfo else dt).date()


def vn_midnight_epoch(d: date, tz: timezone = VN_TZ) -> int:
    """Epoch giây của 00:00 giờ VN ngày `d`."""
    return int(datetime(d.year, d.month, d.day, tzinfo=tz).timestamp())


def history_end_epoch(now: Optional[datetime] = None, tz: timezone = VN_TZ) -> int:
    """
    Giá trị `to` cho endpoint TradingView: 00:00 giờ VN **hai ngày sau** hôm nay.
    Lý do: server giữ lại bar của chính ngày hôm nay nếu `to` chưa vượt qua hết ngày đó
    (browser gửi `to` ở tương lai thì nhận được bar hôm nay, runner thì không).
    Xin dư về tương lai là vô hại - bar chưa chốt sẽ bị loại ở bước lưu.
    """
    d = (now or datetime.now(tz)).astimezone(tz).date()
    return vn_midnight_epoch(d + timedelta(days=2), tz)


def session_is_final(now: Optional[datetime] = None, tz: timezone = VN_TZ) -> bool:
    """Phiên đã chốt chưa: cuối tuần hoặc đã qua 15:15 giờ VN."""
    now = (now or datetime.now(tz)).astimezone(tz)
    return now.weekday() >= 5 or now.time() >= SESSION_FINAL_AT


# ------------------------------------------------------- trích list[dict] từ payload
def extract_records(payload: Any, _depth: int = 0) -> List[Dict[str, Any]]:
    """
    Trích danh sách bản ghi (list[dict]) từ JSON của Yuanta.
    Định dạng thực tế: {"success": true, "response": [ {...}, {...} ]}
    Tìm đệ quy theo các key phổ biến, cuối cùng quét mọi value dạng list[dict].
    """
    if _depth > 4:
        return []
    if isinstance(payload, list):
        return [x for x in payload if isinstance(x, dict)]
    if isinstance(payload, dict):
        for key in _RECORD_KEYS:
            if key in payload:
                found = extract_records(payload[key], _depth + 1)
                if found:
                    return found
        for val in payload.values():
            if isinstance(val, (list, dict)):
                found = extract_records(val, _depth + 1)
                if found:
                    return found
    return []


def pick(item: Dict[str, Any], *names: str) -> Any:
    """Lấy giá trị theo tên key KHÔNG phân biệt hoa/thường (API trả PascalCase: StockCode, RefIndex...)."""
    lowered = {str(k).lower(): v for k, v in item.items()}
    for n in names:
        if n.lower() in lowered and lowered[n.lower()] not in (None, ""):
            return lowered[n.lower()]
    return None


def filter_symbol_list(records: Iterable[Dict[str, Any]], exchange_only: bool = False) -> List[str]:
    """
    Lọc danh sách mã cổ phiếu thường (3 ký tự chữ) từ `list_stock_info`.
    Loại chứng quyền (CW), ETF, trái phiếu... theo `SymbolType`; nếu là toàn sàn thì loại mã khác sàn.
    """
    symbols: List[str] = []
    for item in records:
        if not isinstance(item, dict):
            continue
        sym = pick(item, "StockCode", "symbol", "stock_code", "code", "ticker")
        if not sym:
            continue
        sym_type = pick(item, "SymbolType")
        if sym_type is not None and str(sym_type).strip().upper() != "ST":
            continue
        exch = pick(item, "Exchange")
        if exchange_only and exch is not None and str(exch).strip().upper() not in ("HSX", "HOSE"):
            continue
        sym_str = str(sym).strip().upper()
        if len(sym_str) == 3 and sym_str.isalpha():
            symbols.append(sym_str)
    return sorted(set(symbols))


# ------------------------------------------------------------------ OHLCV lịch sử
@dataclass
class ParseResult:
    """Kết quả parse + thống kê để log/báo cáo (không ném lỗi vì một vài bar hỏng)."""
    frame: pd.DataFrame
    stats: Dict[str, Any] = field(default_factory=dict)


def empty_history(name_col: str = "code") -> pd.DataFrame:
    return pd.DataFrame({c: pd.Series(dtype="object" if c in ("time", name_col) else "float64")
                         for c in ["time", "open", "high", "low", "close", "volume", name_col]})


def _rows_from_payload(payload: Dict[str, Any]) -> Tuple[List[Dict[str, Any]], str]:
    """Tách list bar từ payload TradingView: dạng `bars:[{t,o,h,l,c,v}]` hoặc UDF `{t:[],o:[],...}`."""
    bars = payload.get("bars")
    if isinstance(bars, list):
        return [b for b in bars if isinstance(b, dict)], "bars"
    if isinstance(payload.get("t"), list):
        keys = ("t", "o", "h", "l", "c", "v")
        available = [k for k in keys if isinstance(payload.get(k), list)]
        if "t" not in available:
            return [], "udf"
        length = len(payload["t"])
        rows = []
        for i in range(length):
            rows.append({k: (payload[k][i] if i < len(payload[k]) else None) for k in available})
        return rows, "udf"
    return [], "unknown"


def parse_history_payload(
    payload: Any,
    code: str,
    name_col: str = "code",
    tz: timezone = VN_TZ,
    round_to: int = 4,
) -> ParseResult:
    """
    Payload `tradingview/history` -> DataFrame chuẩn [time, open, high, low, close, volume, <name_col>].

    Quy tắc (theo repo tham chiếu `VN_indexes_market_breadth`):
      * `s == "no_data"` là HỢP LỆ -> frame rỗng, không raise.
      * `s` khác "ok" -> `YuantaPayloadError` để tầng trên quyết định fallback.
      * bar thiếu close / close <= 0 -> BỎ (không nội suy), đếm vào `stats["dropped"]`.
      * thiếu open/high/low -> suy ra từ close (open=close, high=max, low=min), đếm `stats["missing_ohlc"]`
        (Yuanta trả bar điều chỉnh chỉ có `c` cho một số mã/chỉ số).
      * volume thiếu/âm -> 0.0, đếm `stats["bad_volume"]`.
      * high/low vô lý -> kẹp về max/min của (o,h,l,c), đếm `stats["repaired"]`.
      * trùng ngày -> giữ bản ghi cuối, đếm `stats["duplicates"]`.
    """
    stats: Dict[str, Any] = {"status": None, "shape": None, "n_raw": 0, "dropped": 0, "missing_ohlc": 0,
                             "repaired": 0, "bad_volume": 0, "duplicates": 0}
    sym = str(code).strip().upper()
    if not isinstance(payload, dict):
        raise YuantaPayloadError(f"history {sym}: payload không phải object ({type(payload).__name__})")

    status = payload.get("s")
    stats["status"] = status
    if status == "no_data":
        return ParseResult(empty_history(name_col), stats)
    if status != "ok":
        raise YuantaPayloadError(f"history {sym}: status {status!r} {payload.get('errmsg', '')}".strip())

    rows, shape = _rows_from_payload(payload)
    stats["shape"] = shape
    stats["n_raw"] = len(rows)
    if not rows:
        return ParseResult(empty_history(name_col), stats)

    records: Dict[date, Dict[str, Any]] = {}
    for bar in rows:
        d = to_date(pick(bar, "t", "time", "date", "tradingdate", "trading_date", "datetime"), tz)
        # Gọi riêng từng nhóm: `pick` trả key đầu tiên khớp nên không được gộp "o" với "open"
        o = to_num(pick(bar, "o", "open", "openprice", "open_price"))
        h = to_num(pick(bar, "h", "high", "highest", "highprice", "high_price"))
        l = to_num(pick(bar, "l", "low", "lowest", "lowprice", "low_price"))
        c = to_num(pick(bar, "c", "close", "closeprice", "close_price", "matchprice"))
        v = to_num(pick(bar, "v", "volume", "totalvolume", "total_volume", "vol", "matchvolume"))
        if d is None or c is None or c <= 0:
            stats["dropped"] += 1
            continue
        if o is None or o <= 0:
            o = c
            stats["missing_ohlc"] += 1
        if h is None or h <= 0:
            h = max(o, c)
            stats["missing_ohlc"] += 1
        if l is None or l <= 0:
            l = min(o, c)
            stats["missing_ohlc"] += 1
        if v is None or v < 0:
            v = 0.0
            stats["bad_volume"] += 1
        hi, lo = max(o, h, l, c), min(o, h, l, c)
        if hi != h or lo != l:
            stats["repaired"] += 1
        if d in records:
            stats["duplicates"] += 1
        records[d] = {
            "time": d,
            "open": round(o, round_to), "high": round(hi, round_to),
            "low": round(lo, round_to), "close": round(c, round_to),
            "volume": v, name_col: sym,
        }

    if not records:
        return ParseResult(empty_history(name_col), stats)
    frame = pd.DataFrame([records[d] for d in sorted(records)])[["time", "open", "high", "low", "close", "volume", name_col]]
    frame = frame.sort_values("time").reset_index(drop=True)
    stats["first"], stats["last"] = str(frame["time"].iloc[0]), str(frame["time"].iloc[-1])
    return ParseResult(frame, stats)


# ------------------------------------------------- bảng v3 (cổ phiếu) -> schema chuẩn
def normalize_price_history(df: pd.DataFrame, symbol: str, round_to: int = 4) -> pd.DataFrame:
    """
    Bảng phẳng từ v3 `price_history/{SYMBOL}` (TradingDate, Open, Highest, Lowest, Close, Volume…)
    -> DataFrame chuẩn [time, open, high, low, close, volume, symbol].
    """
    if df is None or df.empty:
        return pd.DataFrame(columns=["time", "open", "high", "low", "close", "volume", "symbol"])
    lower = {str(c).lower(): c for c in df.columns}

    def col(*names: str) -> Optional[str]:
        for n in names:
            if n in lower:
                return lower[n]
        return None

    date_c, close_c = col("tradingdate", "trading_date", "date", "time", "datetime", "t", "ngay"), col("close", "closeprice", "close_price", "adjclose", "c")
    if date_c is None or close_c is None:
        return pd.DataFrame(columns=["time", "open", "high", "low", "close", "volume", "symbol"])

    out = pd.DataFrame({
        "time": [to_date(v) for v in df[date_c]],
        "open": [to_num(v) for v in df[col("open", "openprice", "open_price", "o")]] if col("open", "openprice", "open_price", "o") else None,
        "high": [to_num(v) for v in df[col("high", "highest", "highprice", "h")]] if col("high", "highest", "highprice", "h") else None,
        "low": [to_num(v) for v in df[col("low", "lowest", "lowprice", "l")]] if col("low", "lowest", "lowprice", "l") else None,
        "close": [to_num(v) for v in df[close_c]],
        "volume": [to_num(v) for v in df[col("volume", "totalvolume", "total_volume", "vol", "matchvolume")]] if col("volume", "totalvolume", "vol") else 0.0,
    })
    out = out.dropna(subset=["time", "close"])
    out = out[out["close"] > 0]
    if out.empty:
        return pd.DataFrame(columns=["time", "open", "high", "low", "close", "volume", "symbol"])
    # Thiếu open/high/low -> dùng close (không để NaN làm hỏng MA/chart)
    for c in ("open", "high", "low"):
        if c not in out or out[c].isna().all():
            out[c] = out["close"]
        else:
            out[c] = out[c].fillna(out["close"])
    out["volume"] = out["volume"].fillna(0.0).clip(lower=0)
    out["high"] = out[["open", "high", "low", "close"]].max(axis=1).round(round_to)
    out["low"] = out[["open", "high", "low", "close"]].min(axis=1).round(round_to)
    out["open"], out["close"] = out["open"].round(round_to), out["close"].round(round_to)
    out["symbol"] = str(symbol).strip().upper()
    out = out.sort_values("time").drop_duplicates(subset=["time"], keep="last").reset_index(drop=True)
    return out[["time", "open", "high", "low", "close", "volume", "symbol"]]


# ------------------------------------------------------------------- khối ngoại
_FOREIGN_FIELDS = {
    "foreign_buy_vol": ("foreignbuyvol", "foreignvolumebuy", "foreign_buy_vol", "buyvol", "buy_vol", "f_buy_vol"),
    "foreign_sell_vol": ("foreignsellvol", "foreignvolumesell", "foreign_sell_vol", "sellvol", "sell_vol", "f_sell_vol"),
    "foreign_net_vol": ("foreignnetvol", "foreignvolumenet", "foreign_net_vol", "netvol", "net_vol", "f_net_vol"),
    "foreign_buy_val": ("foreignbuyval", "foreignvaluebuy", "foreignbuyvalue", "foreign_buy_val", "buyval", "buy_val", "f_buy_val"),
    "foreign_sell_val": ("foreignsellval", "foreignvaluesell", "foreignsellvalue", "foreign_sell_val", "sellval", "sell_val", "f_sell_val"),
    "foreign_net_val": ("foreignnetval", "foreignvaluenet", "foreignnetvalue", "foreign_net_val", "netval", "net_val", "f_net_val"),
}


def normalize_foreign_history(df: pd.DataFrame, symbol: str) -> pd.DataFrame:
    """
    Bảng khối ngoại (từ `price_history_foreign` hoặc suy ra từ field FT* của `price_history`)
    -> [time, symbol, foreign_buy_vol, foreign_sell_vol, foreign_net_vol,
        foreign_buy_val, foreign_sell_val, foreign_net_val].
    Tự tính net = buy - sell nếu API chỉ trả buy/sell.
    """
    if df is None or df.empty:
        return pd.DataFrame(columns=FOREIGN_COLUMNS)
    lower = {str(c).lower(): c for c in df.columns}
    date_c = next((lower[n] for n in ("tradingdate", "trading_date", "date", "time") if n in lower), None)
    if date_c is None:
        return pd.DataFrame(columns=FOREIGN_COLUMNS)

    out = pd.DataFrame({"time": [to_date(v) for v in df[date_c]]})
    for target, cands in _FOREIGN_FIELDS.items():
        src = next((lower[c] for c in cands if c in lower), None)
        out[target] = [to_num(v) for v in df[src]] if src else 0.0
    out = out.dropna(subset=["time"])
    if out.empty:
        return pd.DataFrame(columns=FOREIGN_COLUMNS)

    for c in _FOREIGN_FIELDS:
        out[c] = out[c].fillna(0.0)
    # Tự tính net nếu API chỉ trả buy & sell
    if (out["foreign_net_vol"] == 0).all() and (out["foreign_buy_vol"].ne(0).any() or out["foreign_sell_vol"].ne(0).any()):
        out["foreign_net_vol"] = out["foreign_buy_vol"] - out["foreign_sell_vol"]
    if (out["foreign_net_val"] == 0).all() and (out["foreign_buy_val"].ne(0).any() or out["foreign_sell_val"].ne(0).any()):
        out["foreign_net_val"] = out["foreign_buy_val"] - out["foreign_sell_val"]
    out["symbol"] = str(symbol).strip().upper()
    return (out.sort_values("time").drop_duplicates(subset=["time"], keep="last")
               .reset_index(drop=True)[FOREIGN_COLUMNS])


def foreign_from_price_history(df: pd.DataFrame, symbol: str) -> pd.DataFrame:
    """
    Fallback khi `price_history_foreign` không dùng được: v3 `price_history` đã có sẵn
    ForeignVolumeBuy / ForeignVolumeSell (+ ForeignValueBuy/Sell nếu có) cho từng phiên.
    Mọi field thiếu coi là 0 -> net = buy - sell.
    """
    if df is None or df.empty:
        return pd.DataFrame(columns=FOREIGN_COLUMNS)
    alias = pd.DataFrame(index=df.index)
    lower = {str(c).lower(): c for c in df.columns}
    date_src = next((lower[c] for c in ("tradingdate", "trading_date", "date", "time", "datetime", "t") if c in lower), None)
    alias["TradingDate"] = df[date_src] if date_src else None
    for target, cands in _FOREIGN_FIELDS.items():
        src = next((lower[c] for c in cands if c in lower), None)
        alias[target] = df[src] if src else 0.0
    return normalize_foreign_history(alias, symbol)


# ------------------------------------------------------------------- snapshot chỉ số
def parse_snapshot_payload(
    payload: Any,
    code: str,
    now: Optional[datetime] = None,
    tz: timezone = VN_TZ,
) -> Optional[Dict[str, Any]]:
    """
    Payload `index_transaction/{CODE}` ->
      {code, date, close, ref, change, change_pct, up, down, no_change, ceiling, floor,
       total_vol, total_val, n_records, session_id, last_tx_time, is_final}
    `is_final` = phiên đã chốt (ngày trước đó, hoặc hôm nay đã qua 15:15 giờ VN).
    Trả None nếu không có `response` dạng object hoặc `CurrIndex` không hợp lệ.
    """
    body = payload.get("response") if isinstance(payload, dict) else None
    if not isinstance(body, dict) or not body:
        return None

    txs = [t for t in (body.get("ListTransaction") or []) if isinstance(t, dict)]
    last_tx = max(txs, key=lambda t: to_num(t.get("UnixTime")) or 0) if txs else None
    last_dt = None
    if last_tx and to_num(last_tx.get("UnixTime")):
        try:
            last_dt = datetime.fromtimestamp(float(last_tx["UnixTime"]), tz)
        except (OverflowError, OSError, ValueError):
            last_dt = None

    close = to_num(pick(body, "CurrIndex", "CurrentIndex", "CloseIndex"))
    if not close and last_tx:
        close = to_num(last_tx.get("Index"))
    ref = to_num(pick(body, "RefIndex", "ReferenceIndex"))
    if not close or close <= 0:
        return None

    now = (now or datetime.now(tz)).astimezone(tz)
    session_date = (last_dt or now).date()
    is_final = session_date < now.date() or (session_date == now.date() and now.time() >= SESSION_FINAL_AT)
    change = (close - ref) if ref else None
    return {
        "code": str(pick(body, "IndexCode") or code).upper(),
        "date": session_date.strftime("%Y-%m-%d"),
        "close": round(close, 2),
        "ref": round(ref, 2) if ref else None,
        "change": round(change, 2) if change is not None else None,
        "change_pct": round(change / ref * 100, 2) if ref else None,
        "up": to_num(pick(body, "Up", "UpCount")),
        "down": to_num(pick(body, "Down", "DownCount")),
        "no_change": to_num(pick(body, "NoChange", "NoChangeCount")),
        "ceiling": to_num(pick(body, "Ceiling")),
        "floor": to_num(pick(body, "Floor")),
        "total_vol": to_num(pick(body, "TotalVolTrade")),
        "total_val": to_num(pick(body, "TotalValTrade")),
        "n_records": len(txs),
        "session_id": str(pick(body, "CurrTradingSessionID") or ""),
        "last_tx_time": last_dt.strftime("%H:%M:%S") if last_dt else None,
        "is_final": bool(is_final),
    }


# ----------------------------------------------------------------- đơn vị giá
def infer_price_unit(df: pd.DataFrame, symbol: Optional[str] = None) -> float:
    """
    Đoán đơn vị giá của một bảng: trả 1000.0 nếu giá có vẻ là **nghìn VND** (đã điều chỉnh),
    ngược lại 1.0 (VND). Chỉ dùng khi không có ngày chồng lấn để so sánh trực tiếp.
    """
    if df is None or df.empty or "close" not in df.columns:
        return 1.0
    sub = df if symbol is None else df[df["symbol"] == str(symbol).strip().upper()]
    if sub.empty:
        return 1.0
    closes = pd.to_numeric(sub["close"], errors="coerce").dropna()
    closes = closes[closes > 0]
    if closes.empty:
        return 1.0
    return 1000.0 if float(closes.max()) < PRICE_UNIT_THRESHOLD else 1.0


def align_price_units(
    cached_df: pd.DataFrame,
    new_df: pd.DataFrame,
    price_cols: Sequence[str] = PRICE_COLUMNS,
) -> Tuple[pd.DataFrame, Dict[str, Any]]:
    """
    Đồng nhất đơn vị giá giữa cache cũ (vnstock/v3: nghìn VND hoặc VND) và nguồn mới (TradingView).

    Ưu tiên so sánh trên các ngày chồng lấn: nếu close_new / close_old ≈ 1000 => cache là nghìn VND,
    nhân 1000 cho cache. Không có ngày chồng lấn thì dùng ngưỡng `infer_price_unit` theo từng mã.
    KHÔNG bao giờ xoá hay ghi đè dữ liệu: chỉ nhân hệ số trên bản sao trong bộ nhớ.
    Trả về (df_đã_chuẩn_hoá, info) với info = {ratio, scaled_symbols, method}.
    """
    info: Dict[str, Any] = {"ratio": None, "scaled_symbols": [], "method": "none"}
    if cached_df is None or cached_df.empty or new_df is None or new_df.empty:
        return cached_df, info
    if not {"symbol", "time", "close"}.issubset(cached_df.columns) or not {"symbol", "time", "close"}.issubset(new_df.columns):
        return cached_df, info

    key = ["symbol", "time"]
    merged = cached_df[key + ["close"]].merge(new_df[key + ["close"]], on=key, suffixes=("_old", "_new"))
    merged = merged[(merged["close_old"] > 0) & (merged["close_new"] > 0)]

    out = cached_df
    if not merged.empty:
        ratio = float((merged["close_new"] / merged["close_old"]).median())
        info["ratio"] = ratio
        lo, hi = PRICE_UNIT_RATIO_RANGE
        if lo <= ratio <= hi:
            info["method"] = "overlap_ratio"
            out = cached_df.copy()
            for c in price_cols:
                if c in out.columns:
                    out[c] = pd.to_numeric(out[c], errors="coerce") * 1000.0
            info["scaled_symbols"] = sorted(out["symbol"].dropna().unique().tolist())
        return out, info

    # Không chồng lấn: so sánh theo từng mã giữa hai nguồn
    old_unit = infer_price_unit(cached_df)
    if old_unit == 1.0:
        return cached_df, info
    new_unit = infer_price_unit(new_df)
    if new_unit != 1.0:
        return cached_df, info
    out = cached_df.copy()
    for c in price_cols:
        if c in out.columns:
            out[c] = pd.to_numeric(out[c], errors="coerce") * 1000.0
    info["method"] = "heuristic"
    info["scaled_symbols"] = sorted(out["symbol"].dropna().unique().tolist())
    return out, info


def challenge_url(body: Any, max_hops_body: int = 2000) -> Optional[str]:
    """
    Nếu `body` là trang chống bot của Yuanta ("Attention Required") chứa
    `window.location.href="https://<yuanta>/?...jskey=..."` thì trả URL cần gọi tiếp, ngược lại None.

    Chỉ chấp nhận HTTPS trên miền yuanta.com.vn và **phải** có `jskey` -> không bị lợi dụng để
    chuyển hướng ra ngoài. (Chỉ áp dụng cho body rất ngắn; JSON bình thường bị loại ngay từ đầu.)
    """
    if not isinstance(body, str) or not body or len(body) > max_hops_body or "jskey=" not in body:
        return None
    m = _CHALLENGE_HREF_RE.search(body)
    if not m:
        return None
    href = m.group(1).replace("\\/", "/")
    host = (urlparse(href).hostname or "").lower()
    if not (host == "yuanta.com.vn" or host.endswith(".yuanta.com.vn")):
        return None
    return href if "jskey=" in href else None
