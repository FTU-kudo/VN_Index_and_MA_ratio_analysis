import argparse
import copy
import json
import os
import smtplib
import sys
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime
from email.mime.application import MIMEApplication
from email.mime.multipart import MIMEMultipart
from email.mime.text import MIMEText
from zoneinfo import ZoneInfo

import numpy as np
import pandas as pd
import plotly.graph_objects as plotly_go
from plotly.subplots import make_subplots

import yuanta_adapter as adapter
from index_store import IndexStore, group_index_code
from yuanta_client import FALLBACK_HOSE_SYMBOLS, INDEX_GROUPS, YuantaClient

if sys.platform == "win32":
    sys.stdout.reconfigure(encoding="utf-8")

# Nạp cấu hình từ file .env (nếu có)
try:
    from dotenv import load_dotenv
    load_dotenv()
except ImportError:
    pass


def _load_symbols_file(path: str):
    if not os.path.exists(path):
        return []
    with open(path, "r", encoding="utf-8") as f:
        raw = [line.strip().upper() for line in f if line.strip() and not line.startswith("#")]
    return sorted({s for s in raw if len(s) == 3 and s.isalpha()})


def get_hose_symbols(
    client: YuantaClient | None = None,
    symbols_file: str = "hose_symbols.txt",
    cache_csv: str = "hose_6years_data.csv",
):
    """
    Lấy danh sách cổ phiếu HOSE hợp lệ (3 ký tự chữ cái viết hoa). Thứ tự ưu tiên:
      1. Yuanta API (list_stock_info?exchange=HSX)  -> thành công thì lưu lại vào hose_symbols.txt
      2. hose_symbols.txt (snapshot của lần chạy thành công gần nhất)
      3. Các mã đang có trong cache CSV (tránh tụt từ ~400 mã xuống 60 mã khi API danh sách lỗi)
      4. FALLBACK_HOSE_SYMBOLS (60 mã thanh khoản cao)
    """
    print("Bước 1: Lấy danh sách cổ phiếu HOSE...")
    if client is not None:
        for code in ("HOSE", "VNALL"):
            symbols = client.get_index_symbols(code)
            if symbols:
                print(f"Đã lấy {len(symbols)} mã HOSE từ Yuanta API (index_code={code}).")
                if code == "HOSE":
                    try:
                        with open(symbols_file, "w", encoding="utf-8") as f:
                            f.write(f"# Auto-generated {datetime.now(ZoneInfo('Asia/Ho_Chi_Minh')):%Y-%m-%d} from Yuanta list_stock_info?exchange=HSX\n")
                            f.write("\n".join(symbols) + "\n")
                    except OSError as e:
                        print("Không ghi được hose_symbols.txt:", e)
                return symbols

    symbols = _load_symbols_file(symbols_file)
    if symbols:
        print(f"[CẢNH BÁO] API danh sách mã lỗi -> dùng {len(symbols)} mã từ {symbols_file}.")
        return symbols

    if os.path.exists(cache_csv):
        try:
            cached = pd.read_csv(cache_csv, usecols=["symbol"])
            symbols = sorted({str(s).upper() for s in cached["symbol"].dropna().unique() if len(str(s)) == 3 and str(s).isalpha()})
            if symbols:
                print(f"[CẢNH BÁO] API danh sách mã lỗi -> dùng {len(symbols)} mã đang có trong cache CSV.")
                return symbols
        except Exception as e:
            print("Không đọc được symbol từ cache CSV:", e)

    print(f"[CẢNH BÁO] Sử dụng danh sách mặc định ({len(FALLBACK_HOSE_SYMBOLS)} mã HOSE thanh khoản cao).")
    return sorted(FALLBACK_HOSE_SYMBOLS)


def _align_price_units(cached_df: pd.DataFrame, new_df: pd.DataFrame) -> pd.DataFrame:
    """
    Cache cũ (thời vnstock/v3: nghìn VND, vd 20.45) vs nguồn TradingView mới (VND hoặc nghìn VND tuỳ mã).
    Nếu để lẫn, MA200 sẽ sai hoàn toàn. Logic phát hiện nằm trong `yuanta_adapter.align_price_units`
    (so sánh phần ngày chồng lấn; không có overlap thì dùng ngưỡng giá < 500 => nghìn VND).
    """
    aligned, info = adapter.align_price_units(cached_df, new_df)
    if info.get("scaled_symbols"):
        print(f"[CẢNH BÁO] Cache lưu giá theo nghìn VND (phát hiện qua {info['method']}, "
              f"tỷ lệ API/cache ≈ {info['ratio']:.0f}). Đã nhân x1000 để đồng nhất đơn vị "
              f"cho {len(info['scaled_symbols'])} mã.")
    return aligned


def _to_vnd(new_df: pd.DataFrame, cached_df: pd.DataFrame | None) -> tuple[pd.DataFrame, str]:
    """
    Quy đổi giá của nguồn mới về VND (đơn vị của dữ liệu lịch sử trong repo).

    Quy tắc:
      1. Cache cũ có sẵn -> suy đơn vị của cache. Nếu cache là VND và nguồn mới là nghìn VND thì nhân 1000.
         (nhận biết bằng tỷ lệ close_old / close_new ≈ 1000 trên các ngày chồng lấn).
      2. Không có cache -> chỉ coi là nghìn VND khi TOÀN BỘ giá của nguồn < 500 (chỉ số, hoặc cache trống).
         Cổ phiếu lẻ bị bỏ qua, tránh nhân 1000 cho cổ phiếu giá thấp.
    """
    if new_df.empty:
        return new_df, "không có dữ liệu"
    out = new_df.copy()
    if cached_df is not None and not cached_df.empty:
        old_unit = adapter.infer_price_unit(cached_df)      # 1.0 = cache VND, 1000.0 = cache nghìn VND
        merged = out[["symbol", "time", "close"]].merge(
            cached_df[["symbol", "time", "close"]], on=["symbol", "time"], how="inner", suffixes=("", "_old")
        )
        merged = merged[(merged["close_old"] > 0) & (merged["close"] > 0)]
        if not merged.empty:
            ratio = float((merged["close_old"] / merged["close"]).median())
            if old_unit == 1.0 and 900 <= ratio <= 1100:
                for c in ("open", "high", "low", "close"):
                    out[c] = pd.to_numeric(out[c], errors="coerce") * 1000.0
                return out, f"nhân 1000 (tỷ lệ cache/nguồn ≈ {ratio:.0f})"
            if old_unit == 1000.0 and 0.0009 <= ratio <= 0.0011:
                for c in ("open", "high", "low", "close"):
                    out[c] = pd.to_numeric(out[c], errors="coerce") * 1000.0
                return out, f"nhân 1000 (cache là nghìn VND, tỷ lệ ≈ {ratio:.3f})"
            return out, f"giữ nguyên (tỷ lệ cache/nguồn ≈ {ratio:.2f})"
    if adapter.infer_price_unit(out) == 1000.0:
        for c in ("open", "high", "low", "close"):
            out[c] = pd.to_numeric(out[c], errors="coerce") * 1000.0
        return out, "nhân 1000 (không có cache để so; mọi giá < 500 => nghìn VND)"
    return out, "giữ nguyên (VND)"


def save_pdf(fig, pdf_file: str, width: int = 1200, height: int = 850) -> None:
    """
    Xuất PDF qua kaleido, tương thích cả plotly cũ và mới:
      * plotly < 6 (kaleido 0.x): KHÔNG truyền `engine` (kaleido 0.2.1 không nhận tham số này -> TypeError).
      * plotly >= 6 (kaleido >= 1): yêu cầu Chrome/Chromium. Nếu thiếu, báo lỗi rõ ràng kèm cách cài
        (`plotly_get_chrome -y`) để workflow không chết im lặng.
    """
    try:
        fig.write_image(pdf_file, format="pdf", width=width, height=height)
    except TypeError:
        # plotly cũ hơn nhận `engine="kaleido"`; thử lại một lần để không mất PDF trên môi trường cũ
        try:
            fig.write_image(pdf_file, format="pdf", width=width, height=height, engine="kaleido")
        except Exception as exc:
            raise RuntimeError(f"kaleido không dùng được: {exc}") from exc
    except RuntimeError as exc:
        if "Chrome" in str(exc):
            raise RuntimeError(
                "Kaleido v1 cần Chrome để xuất PDF. Cài bằng `plotly_get_chrome -y` "
                "(hoặc thêm bước đó vào workflow) là xong."
            ) from exc
        raise


def history_fetch_start(start_date: str, cached_last_date=None, force_full: bool = False) -> str:
    """Chọn ngày bắt đầu fetch: full refresh bỏ qua cache cursor; bình thường tải bù 14 ngày."""
    if cached_last_date is not None and not force_full:
        return (pd.to_datetime(cached_last_date) - pd.Timedelta(days=14)).strftime("%Y-%m-%d")
    return str(start_date)


def get_historical_data(client: YuantaClient, symbols, start_date: str, end_date: str,
                        max_workers: int = 5, force_full: bool = False,
                        fetch_coverage: dict | None = None):
    """
    Tải dữ liệu OHLCV từ Yuanta API kết hợp cache CSV cục bộ.
    `force_full=True` bỏ qua incremental cursor và tải lại mọi mã từ start_date, nhưng vẫn
    merge/upsert với cache cũ (không xoá dữ liệu của mã không còn trong danh sách hiện tại).
    """
    csv_file = "hose_6years_data.csv"
    cached_df = None
    fetch_start = start_date

    if os.path.exists(csv_file):
        try:
            cached_df = pd.read_csv(csv_file)
            cached_df["time"] = pd.to_datetime(cached_df["time"]).dt.date
            last_date = cached_df["time"].max()
            fetch_start = history_fetch_start(start_date, last_date, force_full=force_full)
            if force_full:
                print(f"Đã có cache đến {last_date}; full refresh mọi mã từ {fetch_start} (sẽ merge, không xoá cache).")
            else:
                print(f"Đã có cache đến {last_date}. Chỉ tải bổ sung từ {fetch_start}...")
        except Exception as e:
            print("Lỗi khi đọc file CSV cache, sẽ tải lại toàn bộ:", e)
            cached_df = None

    print(f"Bước 2: Tải dữ liệu OHLCV từ Yuanta API ({fetch_start} -> {end_date})...")
    all_data = []
    total = len(symbols)
    completed = 0

    with ThreadPoolExecutor(max_workers=max_workers) as executor:
        # Nguồn CHÍNH là TradingView (`get_stock_history`); v3 price_history đã timeout từ 12/2026
        # và được dùng làm fallback tự động bên trong client.
        future_to_sym = {
            executor.submit(client.get_stock_history, sym, fetch_start, end_date): sym
            for sym in symbols
        }
        for future in as_completed(future_to_sym):
            sym = future_to_sym[future]
            completed += 1
            try:
                df = future.result()
                if df is not None and not df.empty:
                    all_data.append(df)
                    if fetch_coverage is not None:
                        fetch_coverage[sym] = {
                            "rows": int(len(df)), "first": str(min(df["time"])), "last": str(max(df["time"])),
                            "status": "ok",
                        }
                elif fetch_coverage is not None:
                    fetch_coverage[sym] = {"rows": 0, "first": None, "last": None, "status": "no_data"}
            except Exception as e:
                if fetch_coverage is not None:
                    fetch_coverage[sym] = {"rows": 0, "first": None, "last": None,
                                           "status": f"error: {type(e).__name__}"}
                print(f"Lỗi khi tải dữ liệu mã {sym}: {e}")

            if completed % 10 == 0 or completed == total:
                print(f"Đã tải {completed}/{total} mã cổ phiếu...")

    print(
        f"Tổng kết tải giá: {len(all_data)}/{total} mã có dữ liệu | "
        f"request lỗi={client.failed_requests} | JSON rỗng={client.empty_payloads} | "
        f"bị giới hạn={client.rate_limited} | payload sai schema={client.parse_errors} | "
        f"bar bị loại={client.dropped_bars} | nguồn={client.source_usage}"
    )
    if not all_data:
        # Khi không có cache, API phải trả ít nhất một mã; nếu cache tồn tại, lỗi fetch không được
        # âm thầm xuất bản lại chart cũ như thể vừa cập nhật thành công.
        print("LỖI NGHIÊM TRỌNG: Không tải được dữ liệu mới từ Yuanta API (xem các dòng [YuantaClient] phía trên).")
        sys.exit(1)

    new_df = pd.concat(all_data, ignore_index=True)
    new_df["time"] = [adapter.to_date(t) for t in new_df["time"]]
    new_df = new_df[new_df["time"].notna()]
    # Nguồn TradingView có thể trả giá theo nghìn VND trong khi v3 trả VND. QUAN TRỌNG: chỉ quy đổi
    # theo ngày (không theo cả mã) - hàng xóm của một mã là chính mã đó ở ngày khác. Suy đơn vị từ
    # cache VND cũ rồi áp cho dòng mới của cùng ngày: tránh trường hợp cổ phiếu giá thấp (VOS ~3.200đ)
    # bị hiểu nhầm là nghìn VND rồi bị nhân 1000.
    new_df, unit_info = _to_vnd(new_df, cached_df)
    print(f"[Đơn vị giá] nguồn mới -> VND ({unit_info})")

    if cached_df is not None:
        cached_df = _align_price_units(cached_df, new_df)
        full_df = pd.concat([cached_df, new_df], ignore_index=True)
    else:
        full_df = new_df

    # Loại bỏ trùng lặp (giữ dữ liệu mới nhất cho mỗi symbol+ngày), sắp xếp lại để chống look-ahead bias
    full_df = full_df.drop_duplicates(subset=["symbol", "time"], keep="last")
    full_df = full_df.sort_values(by=["symbol", "time"]).reset_index(drop=True)

    print(f"Lưu dữ liệu ra file {csv_file} (tổng {len(full_df)} dòng, từ {full_df['time'].min()} đến {full_df['time'].max()})...")
    full_df.to_csv(csv_file, index=False)
    return full_df


# Tỷ lệ breadth chỉ có ý nghĩa khi mẫu đủ lớn. Với một phiên mà chỉ 1-2 mã có MA hợp lệ,
# tỷ lệ 0% / 100% chỉ là nhiễu và tạo "gai nhọn" trên biểu đồ -> coi là thiếu dữ liệu (NaN).
MIN_SAMPLE_RATIO = 0.05     # tối thiểu 5% số mã của nhóm ...
MIN_SAMPLE_ABS = 3          # ... và không bao giờ dưới 3 mã


def min_valid_sample(n_codes: int) -> int:
    """Số mã tối thiểu phải có MA hợp lệ để một phiên được coi là có dữ liệu."""
    return max(MIN_SAMPLE_ABS, int(round(MIN_SAMPLE_RATIO * max(int(n_codes), 0))))


def process_data(full_df: pd.DataFrame) -> pd.DataFrame:
    """
    Tính toán các đường MA và Tỷ lệ Market Breadth.
    - Sắp xếp theo ['symbol', 'time'] trước khi rolling để đảm bảo không có look-ahead bias.
    - Lọc các phiên có volume > 0 khi tính Market Breadth để loại bỏ nhiễu từ cổ phiếu mất thanh khoản.
    - Phiên chưa có mã hợp lệ (nhóm mới thành lập / mẫu quá nhỏ) -> pct_MA* = NaN, KHÔNG phải 0,
      để biểu đồ cắt khoảng trống thay vì vẽ gai nhọn 0%-100%.
    """
    print("Bước 3 & 4: Tính toán các chỉ số MA và Tỷ lệ Market Breadth...")
    full_df = full_df.sort_values(by=["symbol", "time"]).reset_index(drop=True)

    # Tính các đường MA (backward-looking, min_periods=window mặc định)
    for w in (10, 20, 50, 200):
        full_df[f"MA{w}"] = full_df.groupby("symbol")["close"].transform(lambda x, win=w: x.rolling(win).mean())
        full_df[f">MA{w}"] = (full_df["close"] > full_df[f"MA{w}"]) & (full_df["volume"] > 0)

    # Chỉ tính trên các mã có giao dịch (volume > 0) và đã đủ dữ liệu tính MA
    active_df = full_df[full_df["volume"] > 0].copy()
    if active_df.empty:
        active_df = full_df.copy()

    daily_stats = active_df.groupby("time").agg(
        total_stocks=("symbol", "count"),
        valid_ma10=("MA10", lambda x: x.notna().sum()),
        valid_ma20=("MA20", lambda x: x.notna().sum()),
        valid_ma50=("MA50", lambda x: x.notna().sum()),
        valid_ma200=("MA200", lambda x: x.notna().sum()),
        gt_ma10=(">MA10", "sum"),
        gt_ma20=(">MA20", "sum"),
        gt_ma50=(">MA50", "sum"),
        gt_ma200=(">MA200", "sum"),
    ).reset_index()

    # Ngưỡng mẫu tối thiểu theo số mã thực có trong nhóm (không dùng số mã khai báo).
    n_codes = int(full_df["symbol"].nunique())
    min_valid = min_valid_sample(n_codes)

    for w in (10, 20, 50, 200):
        # Tính bằng float thay vì pd.NA để tránh FutureWarning "Downcasting object dtype" của pandas 2.2+
        valid = pd.to_numeric(daily_stats[f"valid_ma{w}"], errors="coerce")
        denom = valid.where(valid >= min_valid).replace(0, float("nan"))
        # KHÔNG fillna(0.0): ngày chưa có mã hợp lệ (nhóm mới thành lập như VNDIAMOND) hoặc mẫu
        # quá nhỏ phải là NaN để biểu đồ cắt khoảng trống thay vì vẽ gai nhọn 0%/100%.
        daily_stats[f"pct_MA{w}"] = pd.to_numeric(daily_stats[f"gt_ma{w}"], errors="coerce") / denom * 100

    # Tính tín hiệu giao cắt MA20 vs MA50 (dùng shift(1) để chống look-ahead bias)
    daily_stats = daily_stats.sort_values("time").reset_index(drop=True)
    # NaN khi so sánh sẽ ra False -> không sinh tín hiệu giả ở vùng thiếu dữ liệu (đúng ý muốn).
    prev_ma20 = daily_stats["pct_MA20"].shift(1)
    prev_ma50 = daily_stats["pct_MA50"].shift(1)

    daily_stats["breadth_buy_cross"] = (prev_ma20 <= prev_ma50) & (daily_stats["pct_MA20"] > daily_stats["pct_MA50"])
    daily_stats["breadth_sell_cross"] = (prev_ma20 >= prev_ma50) & (daily_stats["pct_MA20"] < daily_stats["pct_MA50"])

    return daily_stats


#: Màu các đường tỷ lệ % cổ phiếu vượt MA (dùng cả cho đường vẽ và chấm màu trong tooltip).
MA_LINE_COLORS = {
    "pct_MA10": "#17becf",     # cyan (đậm hơn "cyan" cho dễ đọc trên nền trắng)
    "pct_MA20": "#d62728",     # đỏ
    "pct_MA50": "#2ca02c",     # xanh lá
    "pct_MA200": "#ff7f0e",    # cam
}

# 3 màu cho O / H / L trong tooltip (style="color:..." được Plotly cho phép trong text).
# O/H/L là 3 mức giá rất dễ nhầm với nhau -> tô màu để đọc nhanh.
HOVER_O_COLOR = "#2563eb"      # xanh dương
HOVER_H_COLOR = "#16a34a"      # xanh lá
HOVER_L_COLOR = "#dc2626"      # đỏ

#: Bảng màu O/H/L — dùng cho test và để ghi tài liệu (tooltip luôn đi kèm nhãn O/H/L
#: nên người xem không cần bảng chú giải riêng).
HOVER_OHLC_COLORS = {"O": HOVER_O_COLOR, "H": HOVER_H_COLOR, "L": HOVER_L_COLOR}

#: Màu khối lượng trong tooltip — tím đậm, tách hẳn khỏi O/H/L và khỏi 4 màu đường MA.
HOVER_VOL_COLOR = "#7c3aed"

#: Thứ tự chuẩn của 4 tỷ lệ > MA (dùng chung cho customdata 8 cột và template JS trong build_pages).
MA_HOVER_ORDER = ("pct_MA10", "pct_MA20", "pct_MA50", "pct_MA200")


def hover_ma_row(ma_keys, colors, names=None) -> str:
    """Dòng tỷ lệ % cổ phiếu > từng MA, lấy từ customdata[4..] — hiện CÙNG tooltip với giá.

    Nhờ vậy rê chuột vào đường chỉ số là thấy đồng thời điểm số, O/H/L và MA Ratio
    của đúng ngày đó, không phải nhìn hai tooltip ở hai tầng khác nhau.

    `ma_keys` chỉ nên chứa các MA người dùng đang bật (checkbox) — tooltip sẽ chỉ hiện
    đúng những chỉ số được chọn. Chỉ số cột customdata lấy theo `MA_HOVER_ORDER` (vị trí
    cố định), KHÔNG theo thứ tự của `ma_keys`, để ẩn MA nào cũng không lệch số liệu.
    """
    names = names or [k.replace("pct_", "") for k in ma_keys]
    parts = []
    for key, name in zip(ma_keys, names):
        if key not in MA_HOVER_ORDER:
            continue
        color = colors.get(key, "#888888")
        parts.append(
            f'<span style="color:{color}">●</span> <b>&gt; {name}</b> '
            f'%{{customdata[{4 + MA_HOVER_ORDER.index(key)}]:.1f}}%'
        )
    return "<br>".join(parts)


def hover_ohlc_row() -> str:
    """Dòng O / H / L tô 3 màu, ở dạng template Plotly ĐÃ escape cho `str.format`.

    Lưu ý: `INDEX_HOVER.format(label=...)` sẽ hiểu `{{`/`}}` là `{`/`}` — nên ở đây phải
    viết `%{{customdata[0]:,.2f}}` để sau `.format()` còn đúng `%{customdata[0]:,.2f}`.
    """
    o = f'<span style="color:{HOVER_O_COLOR}"><b>O</b> %{{{{customdata[0]:,.2f}}}}</span>'
    h = f'<span style="color:{HOVER_H_COLOR}"><b>H</b> %{{{{customdata[1]:,.2f}}}}</span>'
    lo = f'<span style="color:{HOVER_L_COLOR}"><b>L</b> %{{{{customdata[2]:,.2f}}}}</span>'
    return f"{o} &nbsp;·&nbsp; {h} &nbsp;·&nbsp; {lo}"


#: Mặc định công khai của tooltip = chỉ bật > MA50 + > MA200 (khớp checkbox mặc định trên trang).
MA_HOVER_DEFAULT = ("pct_MA50", "pct_MA200")

INDEX_HOVER = (
    "<b>{label}</b> %{{y:,.2f}}<br>" + hover_ohlc_row() +
    "<br>" +
    f'<span style="color:{HOVER_VOL_COLOR}"><b>Vol</b>'
    " %{{customdata[3]:,.0f}}</span>" +
    "<extra></extra>"
)


def _breadth_signals(stats: pd.DataFrame, index_by_time: pd.Series, foreign_by_time: pd.Series, has_foreign: bool,
                     start_date=None):
    """Điểm Mua/Bán: MA20 cắt MA50 (breadth) + bộ lọc dòng tiền ngoại toàn thị trường (nếu có). Đặt tại điểm số của chỉ số.

    `start_date` (tuỳ chọn): cắt bỏ các tín hiệu TRƯỚC ngày bắt đầu vẽ.

    Vì sao quan trọng: tín hiệu Mua/Bán được tính trên toàn bộ lịch sử (MA200 cần 200 phiên),
    nên có thể có mốc từ 2020 trong khi biểu đồ chỉ vẽ từ 2021-06-25. Khi đổi nhóm ngành,
    Plotly tính lại `autorange` cho trục X và bị các mốc 2020 đó kéo ngược về quá khứ
    (đo được range 2021-03-17 -> 2020-02-15) => **phần đầu đồ thị trống**.
    """
    df = stats[["time", "breadth_buy_cross", "breadth_sell_cross"]].copy()
    if start_date is not None:
        # so sánh bằng pd.Timestamp để không lỗi datetime64 vs date
        df = df[df["time"].apply(lambda t: pd.Timestamp(t)) >= pd.Timestamp(start_date)]
    df["idx"] = df["time"].map(index_by_time)
    df["fn"] = df["time"].map(foreign_by_time).fillna(0.0)
    df = df.dropna(subset=["idx"])
    buy = df[df["breadth_buy_cross"] & ((not has_foreign) | (df["fn"] >= 0))]
    sell = df[df["breadth_sell_cross"] & ((not has_foreign) | (df["fn"] <= 0))]
    pack = lambda d: {"x": [t.strftime("%Y-%m-%d") for t in d["time"]], "y": [round(float(v), 2) for v in d["idx"]]}
    return pack(buy), pack(sell)


def export_all_groups_json(
    client: YuantaClient,
    full_df: pd.DataFrame,
    store: IndexStore,
    foreign_df: pd.DataFrame | None,
    plot_start_date: str = "2021-06-25",
    output_json: str = "output/breadth_groups.json",
):
    """
    Tính MA Ratio (MA10/20/50/200) + điểm số CHÍNH CỦA TỪNG CHỈ SỐ (VNINDEX, VN30, VNREAL...) cho mọi nhóm
    trong INDEX_GROUPS và xuất JSON để build_pages.py nhúng vào GitHub Pages.
    """
    print("Bước 5b: Tính toán MA Ratio + điểm số chỉ số cho tất cả các nhóm...")
    plot_start = pd.to_datetime(plot_start_date).date()
    hose_stats = process_data(full_df)
    base_dates = sorted(t for t in hose_stats["time"].unique() if t >= plot_start)
    if not base_dates:
        return
    base = pd.DataFrame({"time": base_dates})

    if foreign_df is not None and not foreign_df.empty:
        fmap = foreign_df.drop_duplicates("time").set_index("time")["foreign_net_val"]
    else:
        fmap = pd.Series(dtype=float)
    foreign_vals = base["time"].map(fmap).fillna(0.0)
    has_foreign = bool((foreign_vals != 0).any())

    def _points(code: str):
        ser = store.series(code)
        m = base.merge(ser, on="time", how="left")
        return m["close"], ser

    def _ohlcv(code: str):
        """open/high/low/volume căn theo trục ngày của biểu đồ (None nếu ngày đó chưa có OHLCV)."""
        m = base.merge(store.ohlcv_series(code), on="time", how="left")
        r = lambda col, nd: [round(float(v), nd) if pd.notna(v) else None for v in m[col]]
        return {"o": r("open", 2), "h": r("high", 2), "l": r("low", 2), "v": [int(v) if pd.notna(v) else None for v in m["volume"]]}

    hose_idx, _ = _points(group_index_code("HOSE"))
    payload = {
        "dates": [d.strftime("%Y-%m-%d") for d in base["time"]],
        "vnindex": [round(float(v), 2) if pd.notna(v) else None for v in hose_idx],
        "foreign_net_val": [round(float(v), 2) for v in foreign_vals],
        "generated_at": datetime.now(ZoneInfo("Asia/Ho_Chi_Minh")).strftime("%Y-%m-%d %H:%M:%S"),
        "groups": {},
    }

    for grp in INDEX_GROUPS:
        syms = sorted(full_df["symbol"].unique().tolist()) if grp == "HOSE" else client.get_index_symbols(grp)
        if not syms:
            continue
        sub_df = full_df[full_df["symbol"].isin(syms)]
        if sub_df.empty:
            continue

        stats = process_data(sub_df)
        merged = pd.merge(base[["time"]], stats, on="time", how="left")
        code = group_index_code(grp)
        pts, ser = _points(code)
        buy, sell = _breadth_signals(
            stats, ser.set_index("time")["close"] if not ser.empty else pd.Series(dtype=float),
            fmap, has_foreign, start_date=plot_start,
        )
        r2 = lambda col: [round(float(v), 2) if pd.notna(v) else None for v in merged[col]]
        r0 = lambda col: [int(v) if pd.notna(v) else None for v in merged[col]]
        payload["groups"][grp] = {
            "count": len(syms),
            "index_code": code,
            "index_points": [round(float(v), 2) if pd.notna(v) else None for v in pts],
            "index_snapshot": store.snapshot_for(code),
            "index_ohlcv": _ohlcv(code),
            "pct_MA10": r2("pct_MA10"), "pct_MA20": r2("pct_MA20"),
            "pct_MA50": r2("pct_MA50"), "pct_MA200": r2("pct_MA200"),
            # số mã có MA hợp lệ từng phiên (mẫu số của tỷ lệ) — để kiểm chứng/audit
            "valid_MA10": r0("valid_ma10"), "valid_MA20": r0("valid_ma20"),
            "valid_MA50": r0("valid_ma50"), "valid_MA200": r0("valid_ma200"),
            "min_valid_sample": min_valid_sample(len(syms)),
            "buy": buy, "sell": sell,
        }
        n_pts = int(pd.Series(pts).notna().sum())
        print(f"  + {grp}: {len(syms)} mã | chỉ số {code}: {n_pts} điểm lịch sử")

    os.makedirs(os.path.dirname(output_json) or ".", exist_ok=True)
    with open(output_json, "w", encoding="utf-8") as f:
        json.dump(payload, f, ensure_ascii=False)
    print(f"Đã xuất dữ liệu các nhóm ngành ra {output_json}")


def write_stock_history_coverage(full_df: pd.DataFrame, symbols, start_date: str,
                                 fetch_coverage: dict | None = None,
                                 output_json: str = "output/full_history_coverage.json") -> dict:
    """Ghi manifest nhỏ kiểm chứng mã nào có lịch sử và phạm vi ngày thực tế trong cache."""
    expected = sorted({str(s).upper() for s in symbols})
    per_symbol = {}
    if full_df is not None and not full_df.empty:
        for code, group in full_df.groupby("symbol"):
            per_symbol[str(code).upper()] = {
                "rows": int(len(group)),
                "first": str(min(group["time"])),
                "last": str(max(group["time"])),
            }
    report = {
        "generated_at": datetime.now(ZoneInfo("Asia/Ho_Chi_Minh")).strftime("%Y-%m-%d %H:%M:%S"),
        "requested_from": start_date,
        "requested_symbols": len(expected),
        "symbols_with_history": sum(1 for code in expected if code in per_symbol),
        "symbols_without_history": [code for code in expected if code not in per_symbol],
        "symbols_fetched_this_run": sum(1 for code in expected if (fetch_coverage or {}).get(code, {}).get("rows", 0) > 0),
        "fetch_first": min((v["first"] for v in (fetch_coverage or {}).values() if v.get("first")), default=None),
        "fetch_last": max((v["last"] for v in (fetch_coverage or {}).values() if v.get("last")), default=None),
        "overall_first": min((v["first"] for v in per_symbol.values()), default=None),
        "overall_last": max((v["last"] for v in per_symbol.values()), default=None),
        "per_symbol": {code: {
            **per_symbol[code],
            "fetch": (fetch_coverage or {}).get(code, {"rows": 0, "first": None, "last": None, "status": "not_requested"}),
        } for code in expected if code in per_symbol},
        "fetch_without_data": {code: (fetch_coverage or {}).get(code, {"status": "not_requested"})
                               for code in expected if (fetch_coverage or {}).get(code, {}).get("rows", 0) == 0},
        "universe_note": "Historical breadth uses the currently returned constituent list; historical membership snapshots are not available in this pipeline.",
    }
    os.makedirs(os.path.dirname(output_json) or ".", exist_ok=True)
    with open(output_json, "w", encoding="utf-8") as f:
        json.dump(report, f, ensure_ascii=False, indent=2)
    print(f"Đã ghi coverage report: {output_json} ({report['symbols_with_history']}/{len(expected)} mã; "
          f"{report['overall_first']} -> {report['overall_last']})")
    return report


def get_vnindex(store: IndexStore) -> pd.DataFrame:
    """VN-Index từ kho (OHLCV TradingView + snapshot) -> [time, VNINDEX, idx_open, idx_high, idx_low, idx_volume]."""
    ser = store.ohlcv_series(group_index_code("HOSE"))
    if ser.empty:
        print("[CẢNH BÁO] Chưa có điểm VN-Index nào (TradingView/index_transaction đều lỗi và kho rỗng).")
        return pd.DataFrame(columns=["time", "VNINDEX"])
    print(f"VN-Index: {len(ser)} phiên trong kho, từ {ser['time'].min()} đến {ser['time'].max()}, điểm gần nhất {ser['close'].iloc[-1]}.")
    return ser.rename(columns={"close": "VNINDEX", "open": "idx_open", "high": "idx_high", "low": "idx_low", "volume": "idx_volume"})


def get_vnindex_foreign(client: YuantaClient, start_date: str, end_date: str) -> pd.DataFrame:
    """Lấy dữ liệu giao dịch Khối ngoại của VNINDEX từ Yuanta API (dữ liệu từ 2025 - hiện tại)."""
    print("Lấy dữ liệu dòng tiền Khối ngoại VNINDEX từ Yuanta API...")
    foreign_start = max(str(start_date), "2025-01-01")     # so sánh chuỗi ISO (YYYY-MM-DD) là đúng thứ tự
    if foreign_start > str(end_date):
        return pd.DataFrame()
    df = client.get_foreign_history("VNINDEX", foreign_start, end_date)
    if df.empty:
        print("[CẢNH BÁO] Không có dữ liệu khối ngoại VNINDEX (endpoint price_history_foreign lỗi/timeout "
              "và payload v3 không có field Foreign*) -> biểu đồ bỏ panel khối ngoại, các phần còn lại vẫn đúng.")
        return pd.DataFrame()
    return df[["time", "foreign_net_val", "foreign_net_vol"]]


def plot_market_breadth(
    daily_stats: pd.DataFrame,
    vnindex_df: pd.DataFrame,
    ma_lines,
    ma_label: str,
    output_file: str,
    plot_start_date: str = "2021-06-25",
    foreign_df: pd.DataFrame | None = None,
):
    title = f"📊 Market Breadth: VN-Index, {ma_label} & Foreign Flow"
    print(f"Vẽ biểu đồ và lưu ra file HTML/PDF: {output_file}...")

    # Nền là trục ngày của breadth; điểm VN-Index thiếu -> để trống (KHÔNG loại bỏ ngày breadth)
    df = pd.merge(daily_stats, vnindex_df, on="time", how="left")
    if "VNINDEX" not in df.columns:
        df["VNINDEX"] = float("nan")
    if foreign_df is not None and not foreign_df.empty:
        df = pd.merge(df, foreign_df, on="time", how="left")
    else:
        df["foreign_net_val"] = 0.0

    df["foreign_net_val"] = df["foreign_net_val"].fillna(0.0)
    has_foreign = (df["foreign_net_val"] != 0).any()

    plot_start = pd.to_datetime(plot_start_date).date()
    df = df[df["time"] >= plot_start].sort_values("time").reset_index(drop=True)

    # ── Bố cục 2 tầng, dùng chung trục X ─────────────────────────────────────────────
    # Tầng 1 (60%): chỉ số của nhóm đang xem (VN-Index, VNDIAMOND...) + điểm Mua/Bán.
    # Tầng 2 (40%): chỉ các đường tỷ lệ cổ phiếu vượt MA, trục Y cố định 0–100%,
    #               kèm 3 đường tham chiếu 20 / 50 / 80%.
    # Trước đây vẽ chung 1 hệ trục với secondary_y nên đường giá và đường breadth
    # đè lên nhau, rất khó đọc.
    n_rows = 3 if has_foreign else 2
    row_heights = [0.55, 0.30, 0.15] if has_foreign else [0.60, 0.40]
    fig = make_subplots(
        rows=n_rows,
        cols=1,
        shared_xaxes=True,
        vertical_spacing=0.03,
        row_heights=row_heights,
    )

    # ── Tầng 1: đường chỉ số ───────────────────────────────────────────────────────
    colors = dict(MA_LINE_COLORS)

    # customdata: [O, H, L, Vol, % > MA10, % > MA20, % > MA50, % > MA200]
    # -> tooltip của đường chỉ số hiện ĐỒNG THỜI điểm số, O/H/L và toàn bộ MA Ratio.
    cd_cols = ["idx_open", "idx_high", "idx_low", "idx_volume"] if all(
        c in df.columns for c in ("idx_open", "idx_high", "idx_low", "idx_volume")) else []
    # Customdata LUÔN đủ 8 cột (ổn định vị trí); tooltip chỉ in các MA mặc định đang bật.
    hover_ma = [m for m in ("pct_MA10", "pct_MA20", "pct_MA50", "pct_MA200") if m in df.columns]
    cd_parts = ([df[cd_cols].to_numpy()] if cd_cols else
                [pd.DataFrame({c: [None] * len(df) for c in ("O", "H", "L", "V")}).to_numpy()])
    cd_parts += [df[[m]].to_numpy() for m in hover_ma]
    customdata = np.hstack(cd_parts)

    # Tooltip mặc định chỉ in các MA đang bật (MA50 + MA200); build_pages.py dựng lại đúng
    # theo checkbox người dùng chọn, nên ở đây không cần (và không nên) in cả 4.
    hover_ma_shown = [m for m in hover_ma if m in MA_HOVER_DEFAULT]
    index_hover = INDEX_HOVER.format(label="VN-Index") + (
        ("<br>" + hover_ma_row(hover_ma_shown, colors)) if hover_ma_shown else ""
    )

    fig.add_trace(
        plotly_go.Scatter(
            x=df["time"],
            y=df["VNINDEX"],
            name="VN-Index (Pts, left axis)",
            customdata=customdata,
            hovertemplate=index_hover,
            mode="lines" if df["VNINDEX"].notna().sum() > 30 else "lines+markers",
            line=dict(color="purple", width=2.5),
            # Plotly chỉ cắt khoảng trống (thay vì nối tắt) khi connectgaps=False.
            connectgaps=False,
        ),
        row=1,
        col=1,
    )

    # ── Tầng 1: tín hiệu Mua/Bán ───────────────────────────────────────────────────
    has_idx = df["VNINDEX"].notna()
    buy_signals = df[has_idx & df["breadth_buy_cross"] & ((~has_foreign) | (df["foreign_net_val"] >= 0))]
    sell_signals = df[has_idx & df["breadth_sell_cross"] & ((~has_foreign) | (df["foreign_net_val"] <= 0))]

    # Luôn thêm trace (kể cả rỗng) để trang web cập nhật được khi đổi nhóm.
    fig.add_trace(
        plotly_go.Scatter(
            x=buy_signals["time"],
            y=buy_signals["VNINDEX"],
            mode="markers",
            name="Tín hiệu Mua (MA20>MA50, ngoại ≥ 0)",
            marker=dict(symbol="triangle-up", size=10, color="green"),
            connectgaps=False,
        ),
        row=1,
        col=1,
    )
    fig.add_trace(
        plotly_go.Scatter(
            x=sell_signals["time"],
            y=sell_signals["VNINDEX"],
            mode="markers",
            name="Tín hiệu Bán (MA20<MA50, ngoại ≤ 0)",
            marker=dict(symbol="triangle-down", size=10, color="crimson"),
            connectgaps=False,
        ),
        row=1,
        col=1,
    )

    # ── Tầng 2: tỷ lệ % cổ phiếu vượt MA ──────────────────────────────────────────
    for ma in ma_lines:
        fig.add_trace(
            plotly_go.Scatter(
                x=df["time"],
                # NaN -> None: Plotly/V8 ghi thẳng "null" vào JSON (NaN sẽ thành 0).
                y=[None if pd.isna(v) else float(v) for v in df[ma]],
                name=f"> {ma.replace('pct_', '')} (%)",
                line=dict(color=colors[ma], width=1.6),
                connectgaps=False,      # ngày chưa có dữ liệu -> cắt, không vẽ 0%
                # `<extra></extra>` = không hiện tên trace ở cột phải, để tooltip unified
                # gộp được cả tầng giá và tầng breadth trong CÙNG một bảng.
                hovertemplate=f"<span style=\"color:{colors[ma]}\">●</span> %{{y:.1f}}%<extra></extra>",
            ),
            row=2,
            col=1,
        )

    # Đường tham chiếu quá bán / trung tính / quá mua.
    # KHÔNG dùng `annotation_position="right"`: với subplot plotly đặt nhãn lấn ra ngoài
    # khung, đè lên nhãn trục Y bên phải (trước đây hiện thành "-8 / -5 / -2" rất khó hiểu).
    for level in (20, 50, 80):
        fig.add_hline(
            y=level,
            line=dict(color="rgba(120,120,120,0.45)", width=1, dash="dash"),
            row=2, col=1,
        )
        fig.add_annotation(
            x=1.0, y=level, xref="x2 domain", yref="y2",
            text=f"{level}%", showarrow=False,
            xanchor="left", yanchor="middle", xshift=4,
            font=dict(size=10, color="rgba(120,120,120,0.95)"),
            bgcolor="rgba(255,255,255,0.0)",
        )

    if has_foreign:
        bar_colors = ["green" if v >= 0 else "red" for v in df["foreign_net_val"]]
        fig.add_trace(
            plotly_go.Bar(
                x=df["time"],
                y=df["foreign_net_val"],
                name="Foreign Net Value",
                marker_color=bar_colors,
                opacity=0.75,
            ),
            row=3,
            col=1,
        )
        fig.update_yaxes(title_text="Foreign Net Val", row=3, col=1)

    # Legend đặt TRÊN vùng vẽ (y=1.02) để không bao giờ đè lên nhãn trục X "Thời gian".
    fig.update_layout(
        title=dict(text=title, x=0.01, xanchor="left", font=dict(size=18)),
        font=dict(family="Inter, Roboto, Arial, sans-serif", size=13, color="#222222"),
        legend=dict(
            orientation="h",
            yanchor="bottom", y=1.02,
            xanchor="left", x=0,
            font=dict(size=13),
            itemwidth=30,
            bgcolor="rgba(255,255,255,0.85)",
            bordercolor="rgba(0,0,0,0.08)",
            borderwidth=1,
        ),
        # "x unified": một bảng tooltip cho cả ngày. Tỷ lệ > MA được nhúng ngay vào
        # customdata của trace chỉ số (xem MA_HOVER_KEYS) nên rê vào đường giá là thấy
        # ĐỒNG THỜI chỉ số + O/H/L + % cổ phiếu vượt từng MA.
        hovermode="x unified",
        template="plotly_white",
        margin=dict(l=8, r=8, t=96, b=64),
        # Giữ nguyên zoom/pan khi đổi nhóm -> không bị "giật" khung hình.
        uirevision="breadth",
    )
    fig.update_xaxes(automargin=True, tickfont=dict(size=12), title_font=dict(size=13))
    fig.update_yaxes(automargin=True, tickfont=dict(size=12), title_font=dict(size=13))

    fig.update_yaxes(title_text="VN-Index (Points)", row=1, col=1, showgrid=False)
    fig.update_yaxes(title_text="> MA (%)", row=2, col=1, range=[0, 100],
                     ticksuffix="%", showgrid=True, gridcolor="gray",
                     gridwidth=0.5, griddash="dot")
    fig.update_xaxes(title_text="Timeline", row=n_rows, col=1)

    os.makedirs(os.path.dirname(output_file) or ".", exist_ok=True)
    fig.write_html(output_file, auto_open=False, config={"responsive": True, "displaylogo": False})
    print(f"Đã lưu HTML (không credit): {output_file}")

    fig_pdf = copy.deepcopy(fig)
    current_time_str = datetime.now(ZoneInfo("Asia/Ho_Chi_Minh")).strftime("%Y-%m-%d %H:%M:%S")
    credit_text = "© Bản quyền thuộc về FTU-Kudo"
    fig_pdf.add_annotation(
        text=f"{credit_text} | Ngày cập nhật: {current_time_str}",
        xref="paper",
        yref="paper",
        x=1.0,
        y=-0.22,
        showarrow=False,
        font=dict(size=12, color="gray"),
        xanchor="right",
        yanchor="top",
    )

    pdf_file = output_file.replace(".html", ".pdf")
    try:
        save_pdf(fig_pdf, pdf_file)
        print(f"Đã lưu PDF (có credit): {pdf_file}")
    except Exception as e:
        print(f"Lỗi khi lưu PDF: {type(e).__name__}: {e}")


def send_email_with_pdfs(pdf_files):
    sender = os.getenv("GMAIL_USER")
    password = os.getenv("GMAIL_APP_PASSWORD")
    receivers_raw = os.getenv("GMAIL_RECEIVERS") or os.getenv("GMAIL_RECEIVER")

    if not sender or not password or not receivers_raw:
        print("Không tìm thấy cấu hình Gmail trong biến môi trường. Bỏ qua gửi email.")
        return

    receivers = [r.strip() for r in receivers_raw.split(",") if r.strip()]
    if not receivers:
        print("Danh sách người nhận trống. Bỏ qua gửi email.")
        return

    print(f"Đang gửi email đính kèm biểu đồ tới {len(receivers)} người nhận (qua BCC)...")
    try:
        msg = MIMEMultipart()
        msg["From"] = sender
        msg["To"] = sender
        msg["Subject"] = "Báo cáo phân tích Tương quan giữa VN-Index và Tỷ lệ mã cổ phiếu vượt các đường MA (Yuanta Data)"

        body = (
            "Xin chào Quý khách,\n\n"
            "Đây là báo cáo phân tích tương quan giữa VN-Index, Tỷ lệ mã vượt các đường MA (MA10, MA20, MA50, MA200) "
            "và Dòng tiền Khối ngoại (dữ liệu từ Yuanta Securities).\n"
            "Xin Quý khách vui lòng xem các file PDF đính kèm.\n\n"
            "Trân trọng,\nFTU-Kudo."
        )
        msg.attach(MIMEText(body, "plain", "utf-8"))

        existing = [f for f in pdf_files if os.path.exists(f)]
        if not existing:
            print("Không có file PDF nào để gửi (build trước đó không tạo được PDF). Bỏ qua gửi email.")
            return
        for file in existing:
            if os.path.exists(file):
                with open(file, "rb") as f:
                    part = MIMEApplication(f.read(), Name=os.path.basename(file))
                part["Content-Disposition"] = f'attachment; filename="{os.path.basename(file)}"'
                msg.attach(part)

        server = smtplib.SMTP_SSL("smtp.gmail.com", 465)
        server.login(sender, password)
        server.sendmail(sender, [sender] + receivers, msg.as_string())
        server.quit()
        print(f"Đã gửi email thành công tới {len(receivers)} người nhận!")
    except Exception as e:
        print(f"Lỗi khi gửi email: {e}")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="VN-Index & MA Ratio Analysis Pipeline (Yuanta API)")
    parser.add_argument("--build", action="store_true", help="Chỉ tải dữ liệu, tính toán & vẽ biểu đồ")
    parser.add_argument("--full-history", action="store_true",
                        help="Tải lại OHLCV cổ phiếu từ 2010, vẽ toàn bộ lịch sử và ghi coverage report")
    parser.add_argument("--send-email", action="store_true", help="Chỉ gửi email với các PDF đã có sẵn")
    parser.add_argument(
        "--index-group",
        type=str,
        default="HOSE",
        help=f"Bộ lọc chỉ số/ngành (mặc định: HOSE). Hỗ trợ: {', '.join(INDEX_GROUPS)}",
    )
    args = parser.parse_args()

    no_flag = not (args.build or args.send_email)
    run_build = args.build or no_flag
    run_send = args.send_email or no_flag

    # Mặc định hiển thị toàn bộ lịch sử có trong cache. --full-history bắt buộc tải lại
    # từng mã từ 2010 thay vì chỉ lấy phần incremental sau ngày cuối cache.
    fetch_start_date = "2010-01-01"
    plot_start_date = "2010-01-01"
    end_date = datetime.now(ZoneInfo("Asia/Ho_Chi_Minh")).strftime("%Y-%m-%d")

    pdf_files = [
        "output/market_breadth_chart.pdf",
        "output/market_breadth_chart_ma10_ma20.pdf",
        "output/market_breadth_chart_ma50_ma200.pdf",
    ]

    if run_build:
        client = YuantaClient()
        group_code = args.index_group.strip().upper()
        if group_code == "HOSE":
            symbols = get_hose_symbols(client)
        else:
            symbols = client.get_index_symbols(group_code)
            if not symbols:
                print(f"Không lấy được danh sách mã cho nhóm {group_code}, fallback sang HOSE.")
                symbols = get_hose_symbols(client)

        if symbols:
            fetch_coverage = {} if args.full_history else None
            df = get_historical_data(client, symbols, fetch_start_date, end_date,
                                     force_full=args.full_history, fetch_coverage=fetch_coverage)
            if args.full_history:
                write_stock_history_coverage(df, symbols, fetch_start_date, fetch_coverage=fetch_coverage)
            if not df.empty:
                # Lọc dữ liệu đúng theo nhóm chỉ số/ngành đang chọn (nếu dùng cache chung)
                df_group = df[df["symbol"].isin(symbols)].copy()
                stats = process_data(df_group if not df_group.empty else df)
                print("Bước 4b: Lấy điểm số các chỉ số từ Yuanta index_transaction...")
                store = IndexStore()
                index_codes = [group_index_code(g) for g in INDEX_GROUPS]
                store.update_from_history(client, index_codes)   # nguồn chính: lịch sử ngày của mọi chỉ số
                store.update_from_api(client, index_codes)       # bổ sung: tăng/giảm phiên hiện tại + đối chiếu
                vnindex = get_vnindex(store)
                foreign_df = get_vnindex_foreign(client, fetch_start_date, end_date)

                print("Bước 5: Vẽ biểu đồ và lưu ra file HTML/PDF...")
                plot_market_breadth(
                    stats,
                    vnindex,
                    ["pct_MA10", "pct_MA20", "pct_MA50", "pct_MA200"],
                    "MA lines (MA10, MA20, MA50, MA200)",
                    "output/market_breadth_chart.html",
                    plot_start_date=plot_start_date,
                    foreign_df=foreign_df,
                )
                plot_market_breadth(
                    stats,
                    vnindex,
                    ["pct_MA10", "pct_MA20"],
                    "MA10 và MA20",
                    "output/market_breadth_chart_ma10_ma20.html",
                    plot_start_date=plot_start_date,
                    foreign_df=foreign_df,
                )
                plot_market_breadth(
                    stats,
                    vnindex,
                    ["pct_MA50", "pct_MA200"],
                    "MA50 và MA200",
                    "output/market_breadth_chart_ma50_ma200.html",
                    plot_start_date=plot_start_date,
                    foreign_df=foreign_df,
                )
                export_all_groups_json(
                    client,
                    df,
                    store,
                    foreign_df,
                    plot_start_date=plot_start_date,
                )
                print("Hoàn thành bước build!")
            else:
                print("LỖI NGHIÊM TRỌNG: Dữ liệu cổ phiếu trống.")
                sys.exit(1)
        else:
            print("LỖI NGHIÊM TRỌNG: Không có danh sách cổ phiếu hợp lệ.")
            sys.exit(1)

    if run_send:
        send_email_with_pdfs(pdf_files)
        print("Hoàn thành bước gửi email!")
