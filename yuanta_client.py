"""
Yuanta Securities Market Data Client (v3 endpoints + TradingView)
-----------------------------------------------------------------
Nguồn dữ liệu, sau khi Yuanta đổi API (12/2026):

1. Lịch sử OHLCV ngày (CHỈ SỐ **và** CỔ PHIẾU) — nguồn CHÍNH:
   https://ysradar.yuanta.com.vn/v2/tradingview/history?symbol=...&resolution=1D&from=...&to=...
   -> {"s": "ok", "bars": [{"t": epoch_giây, "o","h","l","c","v"}]}
   (định dạng TradingView; `t` = 00:00 UTC của ngày giao dịch)

2. Lịch sử OHLCV cổ phiếu — nguồn DỰ PHÒNG (v3, đã bị timeout từ 12/2026 nhưng vẫn giữ):
   https://ysradarapi.yuanta.com.vn/api/v3/market_data/market_watch/price_history/{SYMBOL}?from_date=..&to_date=..
   -> {"success": true, "response": [{"TradingDate","Open","Highest","Lowest","Close","Volume",...}]}

3. Giao dịch khối ngoại: `price_history_foreign/{SYMBOL}` (nếu chết -> suy ra từ field Foreign* của v3)

4. Snapshot phiên hiện tại của chỉ số (tăng/giảm, khớp lệnh theo phút):
   https://ysradar.yuanta.com.vn/api/v3/market_data/price_board/index/index_transaction/{CODE}

Toàn bộ việc map JSON -> schema chuẩn nằm trong `yuanta_adapter.py` để test offline được; lớp này
chỉ lo HTTP (retry/backoff, rate limit thích ứng, trang chống bot jskey, fallback giữa các nguồn).
"""

from __future__ import annotations

import logging
import threading
import time
from datetime import datetime, timedelta, timezone
from typing import Any, Dict, List, Optional
from urllib.parse import urlparse

import pandas as pd
import requests
from requests.adapters import HTTPAdapter
from urllib3.util.retry import Retry

import yuanta_adapter as adapter
from yuanta_adapter import (
    FOREIGN_COLUMNS,
    VN_TZ,
    YuantaPayloadError,
    challenge_url as _challenge_url,
    extract_records,
    filter_symbol_list,
    foreign_from_price_history,
    history_end_epoch,
    normalize_foreign_history,
    normalize_price_history,
    parse_history_payload,
    parse_snapshot_payload,
    pick,
    to_date,
)

logger = logging.getLogger(__name__)

BASE_URL = "https://ysradarapi.yuanta.com.vn/api/v3/market_data/market_watch"
PRICE_HISTORY_URL = f"{BASE_URL}/price_history/{{symbol}}"
FOREIGN_HISTORY_URL = f"{BASE_URL}/price_history_foreign/{{symbol}}"
LIST_STOCK_INFO_URL = "https://ysradar.yuanta.com.vn/api/v3/market_data/price_board/stock/list_stock_info"
# Host dự phòng (CHƯA được xác minh): cùng path nhưng trên host `ysradarapi`.
LIST_STOCK_INFO_URLS = [
    LIST_STOCK_INFO_URL,
    "https://ysradarapi.yuanta.com.vn/api/v3/market_data/price_board/stock/list_stock_info",
]

# Snapshot phiên hiện tại của một chỉ số (điểm số, tham chiếu, tăng/giảm, khớp lệnh theo phút):
INDEX_TRANSACTION_URL = "https://ysradar.yuanta.com.vn/api/v3/market_data/price_board/index/index_transaction/{code}"
INDEX_TRANSACTION_URLS = [
    INDEX_TRANSACTION_URL,
    "https://ysradarapi.yuanta.com.vn/api/v3/market_data/price_board/index/index_transaction/{code}",
]

# Lịch sử điểm số HÀNG NGÀY của mọi chỉ số **và cổ phiếu** (VNINDEX, VN30, VNREAL, ACB, ...) - định dạng TradingView:
#   {"s": "ok", "bars": [{"t": epoch_giây, "o","h","l","c","v"}, ...]}
TRADINGVIEW_HISTORY_URL = "https://ysradar.yuanta.com.vn/v2/tradingview/history"
TRADINGVIEW_HISTORY_URLS = [
    TRADINGVIEW_HISTORY_URL,
    "https://ysradarapi.yuanta.com.vn/v2/tradingview/history",
]

# Nhóm -> mã chỉ số dùng cho index_transaction (HOSE = toàn sàn = VNINDEX)
GROUP_TO_INDEX_CODE = {"HOSE": "VNINDEX", "HSX": "VNINDEX"}

# Danh sách các bộ lọc chỉ số & nhóm ngành trên VN-Index / HOSE
INDEX_GROUPS = [
    "HOSE",         # Toàn bộ ~400 mã HOSE (VN-Index)
    "VN30",
    "VN100",
    "VNALL",
    "VNMID",
    "VNSML",
    "VNDIAMOND",
    "VNSI",
    "VNX50",
    "VNXALL",
    "VNCOND",       # Hàng tiêu dùng không thiết yếu
    "VNCONS",       # Hàng tiêu dùng thiết yếu
    "VNENE",        # Năng lượng
    "VNFIN",        # Tài chính
    "VNFINLEAD",    # Tài chính dẫn đầu
    "VNFINSELECT",  # Tài chính chọn lọc
    "VNHEAL",       # Chăm sóc sức khỏe
    "VNIND",        # Công nghiệp
    "VNIT",         # Công nghệ thông tin
    "VNMAT",        # Nguyên vật liệu
    "VNREAL",       # Bất động sản
    "VNUTI",        # Tiện ích
]

# Header giống một lần mở URL trực tiếp trên trình duyệt:
# KHÔNG có Origin/Referer. Hồ sơ "with_origin" chỉ dùng làm phương án dự phòng.
DEFAULT_HEADERS = {
    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0.0.0 Safari/537.36",
    "Accept": "application/json, text/plain, */*",
    "Accept-Language": "vi-VN,vi;q=0.9,en-US;q=0.8,en;q=0.7",
}
ORIGIN_HEADERS = {
    "Origin": "https://ysradar.yuanta.com.vn",
    "Referer": "https://ysradar.yuanta.com.vn/",
}

# Danh sách fallback các mã thanh khoản cao trên HOSE (VN30 + Midcap tiêu biểu)
# Dùng khi không có file hose_symbols.txt hoặc không thể fetch danh sách sàn
FALLBACK_HOSE_SYMBOLS = [
    "ACB", "BCM", "BID", "BVH", "CTG", "FPT", "GAS", "GVR", "HDB", "HPG",
    "MBB", "MSN", "MWG", "PLX", "POW", "SAB", "SHB", "SSB", "SSI", "STB",
    "TCB", "TPB", "VCB", "VHM", "VIB", "VIC", "VJC", "VNM", "VPB", "VRE",
    "DGC", "DIG", "DXG", "EIB", "FRT", "GMD", "HCM", "HDG", "HSG", "KBC",
    "KDH", "LPB", "NLG", "NT2", "OCB", "PDR", "PNJ", "PVD", "REE", "SBT",
    "VCI", "VND", "VTP", "DPM", "DCM", "GEX", "KDC", "PC1", "PHR", "VGC",
]

MAX_CHALLENGE_HOPS = 2

# Rate limit thích ứng: gặp 429 thì giãn cách ×2 (tối đa RATE_LIMIT_MAX), sau mỗi request thành công thì giảm dần.
RATE_LIMIT_MAX = 2.0
BACKOFF_SIGNALS = (429, 503)


def _build_session(retries: int = 3, backoff_factor: float = 0.8) -> requests.Session:
    """Khởi tạo requests.Session với cơ chế Retry (exponential backoff) cho lỗi mạng/429/5xx."""
    session = requests.Session()
    retry_strategy = Retry(
        total=retries,
        backoff_factor=backoff_factor,
        status_forcelist=[429, 500, 502, 503, 504],
        allowed_methods=["GET"],
        respect_retry_after_header=True,
        raise_on_status=False,
    )
    adapter_ = HTTPAdapter(max_retries=retry_strategy, pool_connections=20, pool_maxsize=20)
    session.mount("https://", adapter_)
    session.mount("http://", adapter_)
    session.headers.update(DEFAULT_HEADERS)
    return session


# Yuanta đặt lớp chống bot phía trước API: với một số IP (vd. máy chủ GitHub Actions) nó trả HTTP 200 + một trang HTML
# rất ngắn "Attention Required" chỉ chứa  window.location.href="<cùng URL>&jskey=<token>"  - trình duyệt chạy JS và tự
# gọi lại URL đó nên bạn thấy JSON, còn requests thì dừng ở trang này (-> "Expecting value: line 1 column 1").
def challenge_url(text: str) -> Optional[str]:
    """Trả về URL chuyển hướng (có jskey) nếu `text` là trang chống bot của Yuanta, ngược lại None."""
    return _challenge_url(text, max_hops_body=2000)


def _validate_date(date_str: str) -> str:
    """Đảm bảo định dạng ngày chuẩn YYYY-MM-DD."""
    d = to_date(date_str)
    if d is None:
        raise ValueError(f"Ngày không hợp lệ: {date_str!r} (cần YYYY-MM-DD)")
    return d.strftime("%Y-%m-%d")


def _extract_records(payload: Any, _depth: int = 0) -> List[Dict[str, Any]]:
    """Giữ tên cũ cho tương thích (tests / scripts cũ) - logic nằm trong yuanta_adapter."""
    return extract_records(payload, _depth)


def _pick(item: Dict[str, Any], *names: str) -> Any:
    """Giữ tên cũ cho tương thích - logic nằm trong yuanta_adapter."""
    return pick(item, *names)


class YuantaClient:
    """Client giao tiếp với hệ thống API Yuanta Securities."""

    def __init__(self, timeout: tuple[int, int] = (5, 20), rate_limit_delay: float = 0.05):
        self.session = _build_session()
        self.timeout = timeout
        self.base_rate_limit_delay = rate_limit_delay
        self.rate_limit_delay = rate_limit_delay
        self._lock = threading.Lock()
        self.history_url = TRADINGVIEW_HISTORY_URL   # có thể đổi bởi scripts/fetch_index_ohlcv.py nếu probe tìm ra URL/host chạy được
        self.failed_requests = 0        # số request lỗi mạng/HTTP/không phải JSON
        self.empty_payloads = 0         # số request trả JSON hợp lệ nhưng không có bản ghi
        self.challenges_followed = 0    # số lần phải đi theo trang chống bot
        self.rate_limited = 0           # số lần gặp 429/503 -> đã giãn cách
        self.parse_errors = 0           # số payload không parse được (schema lạ)
        self.dropped_bars = 0           # số bar bị loại vì hỏng (ngày/OHLC không hợp lệ)
        self.source_usage: Dict[str, int] = {}   # thống kê nguồn đã dùng: tradingview / price_history_v3

    # ------------------------------------------------------------------ hạ tầng
    def _count(self, attr: str, amount: int = 1) -> None:
        with self._lock:
            setattr(self, attr, getattr(self, attr) + amount)

    def _use_source(self, name: str) -> None:
        with self._lock:
            self.source_usage[name] = self.source_usage.get(name, 0) + 1

    def _throttle(self, status: Optional[int] = None) -> None:
        """
        Giãn cách giữa các request. Gặp 429/503 thì tăng gấp đôi (tối đa RATE_LIMIT_MAX);
        request thành công thì giảm dần về mức gốc -> không làm chậm cả lượt chạy chỉ vì vài lần bị chặn.
        """
        code = status if isinstance(status, int) else None
        with self._lock:
            if code in BACKOFF_SIGNALS:
                self.rate_limit_delay = min(max(self.rate_limit_delay * 2, 0.2), RATE_LIMIT_MAX)
            elif code is not None and code < 400:
                self.rate_limit_delay = max(self.base_rate_limit_delay, self.rate_limit_delay * 0.9)
            delay = self.rate_limit_delay
        if delay > 0:
            time.sleep(delay)

    def _get_json(self, url: str, params: Dict[str, Any], extra_headers: Optional[Dict[str, str]] = None,
                  timeout: Optional[tuple] = None) -> Any:
        """
        GET -> JSON, tự đi theo trang chống bot jskey. Trả None cho mọi lỗi mạng/HTTP/không-JSON
        (đã đếm vào `failed_requests` + in lý do) để tầng trên quyết định fallback.
        """
        status = None
        resp = None
        try:
            resp = self.session.get(url, params=params, headers=extra_headers, timeout=timeout or self.timeout)
            status = resp.status_code          # gán TRƯỚC raise_for_status: finally cần mã lỗi để backoff
            resp.raise_for_status()
            for _ in range(MAX_CHALLENGE_HOPS):
                href = challenge_url(resp.text)
                if not href:
                    break
                self._count("challenges_followed")
                if self.challenges_followed == 1:
                    print("[YuantaClient] Gặp trang chống bot (jskey) -> tự chuyển hướng theo JS như trình duyệt.")
                resp = self.session.get(href, headers=extra_headers, timeout=timeout or self.timeout)
                resp.raise_for_status()
                status = resp.status_code
        except requests.exceptions.Timeout:
            self._count("failed_requests")
            print(f"[YuantaClient] TIMEOUT khi gọi {url} params={params}")
            return None
        except requests.exceptions.HTTPError as exc:
            self._count("failed_requests")
            code = exc.response.status_code if exc.response is not None else None
            body = (exc.response.text[:150].replace("\n", " ") if exc.response is not None else "")
            if code in BACKOFF_SIGNALS:
                self._count("rate_limited")
                print(f"[YuantaClient] BỊ GIỚI HẠN (HTTP {code}) tại {url} -> giãn cách request tiếp theo.")
            else:
                print(f"[YuantaClient] HTTP {code} khi gọi {url} params={params}: {body}")
            return None
        except requests.exceptions.RequestException as exc:
            self._count("failed_requests")
            print(f"[YuantaClient] Lỗi kết nối khi gọi {url}: {exc}")
            return None
        finally:
            self._throttle(status)

        # Parse JSON RIÊNG để phân biệt "lỗi mạng" với "server trả body rỗng/HTML" (WAF, chặn IP, geo-block...)
        try:
            return resp.json()
        except ValueError:
            self._count("failed_requests")
            body = resp.text[:150].replace("\n", " ")
            print(
                f"[YuantaClient] Body KHÔNG phải JSON | url={resp.url} | HTTP {resp.status_code} | "
                f"content-type={resp.headers.get('Content-Type')} | len={len(resp.content)} | body[:150]={body!r}"
            )
            return None

    # ------------------------------------------------------------------ danh sách mã
    def get_index_symbols(self, index_code: str) -> List[str]:
        """
        Lấy danh sách mã cổ phiếu thuộc một sàn/chỉ số/nhóm ngành từ Yuanta API:
        - Toàn sàn HOSE (HSX): ?exchange=HSX
        - Chỉ số / nhóm ngành: ?index_code={INDEX_CODE}
        Thử lần lượt: host chính -> host dự phòng, header kiểu trình duyệt -> header có Origin/Referer.
        """
        code = str(index_code).strip().upper()
        is_exchange = code in ("HOSE", "HSX")
        params = {"exchange": "HSX"} if is_exchange else {"index_code": code}

        records: List[Dict[str, Any]] = []
        for url in LIST_STOCK_INFO_URLS:
            for extra in (None, ORIGIN_HEADERS):
                payload = self._get_json(url, params, extra_headers=extra)
                records = extract_records(payload)
                if records:
                    break
                if payload is not None:
                    self._count("empty_payloads")
                    print(f"[YuantaClient] JSON hợp lệ nhưng không có bản ghi cho {code} (params={params}). Sample: {str(payload)[:200]}")
            if records:
                break
        if not records:
            return []
        return filter_symbol_list(records, exchange_only=is_exchange)

    def get_all_index_groups(self, groups: Optional[List[str]] = None) -> Dict[str, List[str]]:
        """Lấy danh sách mã cổ phiếu cho toàn bộ các bộ lọc chỉ số & nhóm ngành."""
        target_groups = groups or INDEX_GROUPS
        result: Dict[str, List[str]] = {}
        for grp in target_groups:
            syms = self.get_index_symbols(grp)
            if syms:
                result[grp] = syms
        return result

    # ------------------------------------------------------------------ lịch sử OHLCV
    def _history_from_tradingview(self, symbol: str, from_date: str, to_date_str: Optional[str]) -> pd.DataFrame:
        """
        Nguồn CHÍNH: TradingView UDF của Yuanta (`{"s":"ok","bars":[...]}`).
        `to` luôn là 00:00 giờ VN của ngày mai (history_end_epoch) để server không giữ lại bar hôm nay.
        """
        start = adapter.to_date(_validate_date(from_date))
        if start is None:
            return pd.DataFrame()
        from_ts = adapter.vn_midnight_epoch(start)
        to_ts = (adapter.vn_midnight_epoch(adapter.to_date(_validate_date(to_date_str))) + 86400
                 if to_date_str else history_end_epoch())
        params = {"symbol": symbol, "resolution": "1D", "from": from_ts, "to": to_ts, "limit": 100000}

        for url in (self.history_url, *[u for u in TRADINGVIEW_HISTORY_URLS if u != self.history_url]):
            payload = None
            for extra in (None, ORIGIN_HEADERS):
                payload = self._get_json(url, params, extra_headers=extra, timeout=(10, 90))
                if isinstance(payload, dict) and payload.get("s") in ("ok", "no_data"):
                    break
            if not isinstance(payload, dict):
                continue
            try:
                result = parse_history_payload(payload, symbol, name_col="code")
            except YuantaPayloadError as exc:
                self._count("parse_errors")
                print(f"[YuantaClient] tradingview/history {symbol}: {exc}")
                continue
            self._count("dropped_bars", result.stats.get("dropped", 0))
            if not result.frame.empty:
                self._use_source("tradingview")
                return result.frame
            if result.stats.get("status") == "no_data":
                return result.frame     # hợp lệ: mã chưa có dữ liệu trong khoảng này
            self._count("empty_payloads")
            print(f"[YuantaClient] tradingview/history {symbol}: s=ok nhưng 0 bar hợp lệ ({result.stats})")
        return pd.DataFrame()

    def _history_from_v3(self, symbol: str, from_date: str, to_date_str: str, chunk_days: int = 365) -> pd.DataFrame:
        """
        Nguồn DỰ PHÒNG: v3 `price_history/{SYMBOL}` (đã bị timeout từ 12/2026, giữ lại để tự phục hồi
        nếu Yuanta bật lại). Tự chia khoảng `chunk_days` để tránh giới hạn số bản ghi/request.
        Trả DataFrame cột [time, open, high, low, close, volume, symbol].
        """
        start_dt = adapter.to_date(_validate_date(from_date))
        end_dt = adapter.to_date(_validate_date(to_date_str))
        if start_dt is None or end_dt is None or start_dt > end_dt:
            return pd.DataFrame()
        url = PRICE_HISTORY_URL.format(symbol=symbol)
        dfs: List[pd.DataFrame] = []
        cur_start = start_dt
        while cur_start <= end_dt:
            cur_end = min(cur_start + timedelta(days=chunk_days - 1), end_dt)
            payload = self._get_json(url, {"from_date": cur_start.strftime("%Y-%m-%d"),
                                           "to_date": cur_end.strftime("%Y-%m-%d")})
            records = extract_records(payload)
            if records:
                chunk = normalize_price_history(pd.DataFrame(records), symbol)
                if not chunk.empty:
                    dfs.append(chunk)
            cur_start = cur_end + timedelta(days=1)
        if not dfs:
            return pd.DataFrame()
        self._use_source("price_history_v3")
        return (pd.concat(dfs, ignore_index=True).sort_values("time")
                  .drop_duplicates(subset=["time"], keep="last").reset_index(drop=True))

    def get_index_history(self, code: str, from_date: str = "2010-01-01", to_date: Optional[str] = None) -> pd.DataFrame:
        """
        Lấy lịch sử điểm số HÀNG NGÀY của một chỉ số từ endpoint TradingView của Yuanta (từ 2010 hoặc từ ngày
        chỉ số đó ra đời). Trả về DataFrame [time(date), open, high, low, close, volume, code].
        1 request lấy toàn bộ lịch sử (limit=100000), không cần chia khoảng.
        """
        code = str(code).strip().upper()
        df = self._history_from_tradingview(code, from_date, to_date)
        if not df.empty:
            return df
        # Chỉ số không có ở dạng v3 (price_history chỉ dành cho cổ phiếu) -> trả rỗng để IndexStore báo cáo.
        print(f"[YuantaClient] {code}: không lấy được lịch sử chỉ số từ TradingView (từ {from_date}).")
        return pd.DataFrame(columns=adapter.HISTORY_COLUMNS)

    def get_stock_history(self, symbol: str, from_date: str, to_date: str,
                          prefer_v3: bool = False) -> pd.DataFrame:
        """
        Lấy OHLCV lịch sử của MỘT cổ phiếu, đã chuẩn hoá về [time, open, high, low, close, volume, symbol].

        Thứ tự nguồn: TradingView (đang chạy) -> v3 `price_history` (dự phòng, đã timeout từ 12/2026).
        `prefer_v3=True` đảo thứ tự (dùng khi cần cột khối ngoại/giá VND gốc).
        """
        sym = str(symbol).strip().upper()
        sources = [("v3", lambda: self._history_from_v3(sym, from_date, to_date)),
                   ("tv", lambda: self._history_from_tradingview(sym, from_date, to_date))]
        if not prefer_v3:
            sources.reverse()
        for name, fetch in sources:
            df = fetch()
            if df is None or df.empty:
                continue
            df = df.copy()
            if "symbol" not in df.columns:
                df["symbol"] = sym
            cols = ["time", "open", "high", "low", "close", "volume", "symbol"]
            for c in cols:
                if c not in df.columns:
                    df[c] = 0.0 if c in ("open", "high", "low", "volume") else None
            df["time"] = [adapter.to_date(t) for t in df["time"]]
            df = df.dropna(subset=["time"]).sort_values("time")
            return df.drop_duplicates(subset=["time"], keep="last").reset_index(drop=True)[cols]
        return pd.DataFrame(columns=["time", "open", "high", "low", "close", "volume", "symbol"])

    def get_price_history(self, symbol: str, from_date: str, to_date: str,
                          chunk_days: int = 365) -> pd.DataFrame:
        """
        Tương thích ngược: trước đây chỉ có v3. Nay ưu tiên TradingView (endpoint v3 đã chết),
        tự rơi về v3 nếu TradingView không trả dữ liệu.
        """
        return self.get_stock_history(symbol, from_date, to_date)

    # ------------------------------------------------------------------ khối ngoại
    def get_foreign_history(self, symbol: str, from_date: str, to_date: str) -> pd.DataFrame:
        """
        Lấy dữ liệu giao dịch Nhà đầu tư nước ngoài chi tiết.
        Nguồn 1: `price_history_foreign/{SYMBOL}`.
        Nguồn 2 (fallback): các field ForeignVolumeBuy/Sell trong v3 `price_history` - vẫn trả được
        khối lượng mua/bán (không có giá trị giao dịch) sau khi endpoint foreign chết.
        Chuẩn hoá về: [time, symbol, foreign_buy_vol, foreign_sell_vol, foreign_net_vol,
                       foreign_buy_val, foreign_sell_val, foreign_net_val]
        """
        sym = str(symbol).strip().upper()
        start, end = _validate_date(from_date), _validate_date(to_date)

        payload = self._get_json(FOREIGN_HISTORY_URL.format(symbol=sym), {"from_date": start, "to_date": end})
        records = extract_records(payload)
        if records:
            df = normalize_foreign_history(pd.DataFrame(records), sym)
            if not df.empty:
                self._use_source("price_history_foreign")
                return df

        # Fallback: xin v3 price_history một lần, suy ra khối ngoại từ field Foreign*
        raw = self._get_json(PRICE_HISTORY_URL.format(symbol=sym), {"from_date": start, "to_date": end})
        records = extract_records(raw)
        if not records:
            return pd.DataFrame(columns=FOREIGN_COLUMNS)
        df = foreign_from_price_history(pd.DataFrame(records), sym)
        if not df.empty:
            self._use_source("price_history_v3_foreign")
            if (df[["foreign_net_vol", "foreign_net_val"]] == 0).all().all():
                self._count("empty_payloads")
                print(f"[YuantaClient] Khối ngoại {sym}: payload không có field Foreign* -> bỏ qua panel khối ngoại.")
                return pd.DataFrame(columns=FOREIGN_COLUMNS)
        return df

    # ------------------------------------------------------------------ snapshot chỉ số
    def get_index_snapshot(self, code: str) -> Optional[Dict[str, Any]]:
        """
        Lấy điểm số chỉ số của phiên GẦN NHẤT từ endpoint index_transaction/{code}
        (VNINDEX, VN30, VNREAL, ...). Endpoint này chỉ có dữ liệu trong phiên (từng phút),
        KHÔNG có lịch sử nhiều ngày -> lịch sử phải được tích luỹ bằng index_store.py.

        Trả về dict: code, date, close (CurrIndex), ref, change, change_pct, up, down, no_change,
        ceiling, floor, total_vol, total_val, n_records, session_id, last_tx_time, is_final.
        """
        code = str(code).strip().upper()
        for url_tpl in INDEX_TRANSACTION_URLS:
            url = url_tpl.format(code=code)
            for extra in (None, ORIGIN_HEADERS):
                payload = self._get_json(url, {}, extra_headers=extra)
                if not isinstance(payload, dict):
                    continue
                snap = parse_snapshot_payload(payload, code)
                if snap:
                    self._use_source("index_transaction")
                    return snap
                body = payload.get("response")
                if isinstance(body, dict) and body:
                    self._count("parse_errors")
                    print(f"[YuantaClient] index_transaction/{code}: CurrIndex không hợp lệ. Sample: {str(payload)[:200]}")
                else:
                    self._count("empty_payloads")
                    print(f"[YuantaClient] index_transaction/{code}: không có 'response' dạng object. Sample: {str(payload)[:200]}")
        return None
