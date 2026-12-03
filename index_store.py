"""
Kho điểm số các chỉ số (VNINDEX, VN30, VNREAL, ...)
----------------------------------------------------
Hai file, mỗi file do MỘT workflow sở hữu (tránh xung đột commit):

  data/index_ohlcv.csv     OHLCV ngày đầy đủ từ Yuanta TradingView (2010 -> nay).
                           Do workflow "Fetch Index OHLCV" cập nhật.
                           Cột: time, code, open, high, low, close, volume, source

  data/index_history.csv   Điểm đóng cửa từng ngày lấy từ index_transaction (snapshot) hoặc nạp tay (vnstock/CSV).
                           Do workflow chính "VN-Index and MA Ratio Analysis" cập nhật.
                           Cột: time, code, close, ref, source

`series()` / `ohlcv_series()` ghép cả hai: OHLCV là nguồn chính, history chỉ lấp các ngày chưa có trong OHLCV,
rồi thêm điểm TẠM THỜI của phiên đang diễn ra (không bao giờ ghi vào file).

Ghi file luôn ATOMIC (ghi .tmp rồi os.replace) để runner bị kill giữa chừng không để lại CSV hỏng.
`repair_ohlcv()` là cơ chế backfill: chỉ UPSERT, không bao giờ xoá dòng đã có.
"""
from __future__ import annotations

import math
import os
import tempfile
from datetime import datetime, timedelta
from typing import Dict, Iterable, List, Optional, Tuple

import pandas as pd

import yuanta_adapter as adapter
from yuanta_client import GROUP_TO_INDEX_CODE, VN_TZ, YuantaClient

HISTORY_CSV = "data/index_history.csv"
OHLCV_CSV = "data/index_ohlcv.csv"
COLUMNS = ["time", "code", "close", "ref", "source"]
OHLCV_COLUMNS = ["time", "code", "open", "high", "low", "close", "volume", "source"]
SNAPSHOT_SOURCE = "yuanta_index_transaction"
TV_SOURCE = "yuanta_tradingview"
BACKFILL_SOURCE = "yuanta_backfill"
MIN_ROWS_FOR_INCREMENTAL = 30      # ít hơn ngưỡng này -> coi như chưa có lịch sử, tải đủ từ 2010
# Mốc bắt đầu ghi nhận đã xác minh/nêu rõ cho các chỉ số ra đời sau 2010.
# Các mã chưa có trong map vẫn query từ 2010; Yuanta trả về bar đầu tiên thực sự ghi nhận.
INDEX_FIRST_RECORDED_DATE = {
    "VN100": "2014-01-24",  # ngày cơ sở/lần đầu ghi nhận theo mốc do người dùng cung cấp
}
MAX_CONSECUTIVE_FAILS = 3          # cầu chì: 3 mã liên tiếp lỗi -> dừng, tránh gọi vô ích 22 lần
# Ngưỡng lệch giá giữa lần tải trước và lần này (dấu hiệu giá bị điều chỉnh) -> cảnh báo, KHÔNG tự xoá.
ADJUSTMENT_TOL = 1e-3


def group_index_code(group: str) -> str:
    """HOSE -> VNINDEX; các nhóm còn lại dùng chính mã nhóm (VN30, VNREAL, ...)."""
    g = str(group).strip().upper()
    return GROUP_TO_INDEX_CODE.get(g, g)


def _read_csv(path: str, columns) -> pd.DataFrame:
    """
    Đọc CSV kho; file thiếu/hỏng -> DataFrame rỗng đúng cột (không để pipeline chết vì CSV rác).
    Dòng có time không hợp lệ bị loại (và đếm trong log của nơi gọi).
    """
    if not os.path.exists(path):
        return pd.DataFrame(columns=columns)
    try:
        df = pd.read_csv(path)
    except Exception as exc:  # noqa: BLE001 - CSV hỏng thì bắt đầu lại từ rỗng thay vì crash
        print(f"[IndexStore] Không đọc được {path} ({type(exc).__name__}: {exc}) -> coi như rỗng.")
        return pd.DataFrame(columns=columns)
    for c in columns:
        if c not in df.columns:
            df[c] = None
    times = [adapter.to_date(t) for t in df["time"]]
    df["time"] = times
    df = df[df["time"].notna()]
    df["code"] = df["code"].astype(str).str.upper()
    for c in ("open", "high", "low", "close", "volume"):
        if c in df.columns:
            df[c] = pd.to_numeric(df[c], errors="coerce")
    return df[columns].drop_duplicates(["time", "code"], keep="last").reset_index(drop=True)


def _write_csv_atomic(df: pd.DataFrame, path: str) -> None:
    """Ghi CSV qua file tạm + os.replace: không bao giờ để lại file ghi dở."""
    os.makedirs(os.path.dirname(path) or ".", exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=os.path.dirname(path) or ".", suffix=".tmp")
    os.close(fd)
    try:
        df.to_csv(tmp, index=False)
        os.replace(tmp, path)
    finally:
        if os.path.exists(tmp):
            os.unlink(tmp)


class IndexStore:
    def __init__(self, path: str = HISTORY_CSV, ohlcv_path: str = OHLCV_CSV):
        self.path = path
        self.ohlcv_path = ohlcv_path
        self.df = _read_csv(path, COLUMNS)
        self.ohl = _read_csv(ohlcv_path, OHLCV_COLUMNS)
        self.snapshots: Dict[str, dict] = {}
        self.provisional: Dict[str, dict] = {}   # điểm của phiên đang diễn ra (chưa ghi vào lịch sử)
        self.stats: Dict[str, dict] = {}         # thống kê lần cập nhật để in log / ghi báo cáo
        self._ohl_dirty = False
        self._dirty = False

    # ------------------------------------------------------------------ ghi
    def upsert(self, rows: pd.DataFrame) -> None:
        """Ghi điểm đóng cửa (snapshot / nạp tay) vào file history. Idempotent theo (time, code)."""
        if rows is None or rows.empty:
            return
        rows = rows.copy()
        rows["time"] = [adapter.to_date(t) for t in rows["time"]]
        rows = rows[rows["time"].notna()]
        if "ref" not in rows:
            rows["ref"] = None
        if "source" not in rows:
            rows["source"] = "import"
        merged = pd.concat([self.df, rows[COLUMNS]], ignore_index=True)
        self.df = merged.drop_duplicates(["time", "code"], keep="last").sort_values(["code", "time"]).reset_index(drop=True)
        self._dirty = True

    def upsert_ohlcv(self, rows: pd.DataFrame) -> None:
        """Ghi OHLCV chỉ số. Idempotent theo (time, code); KHÔNG xoá ngày cũ."""
        if rows is None or rows.empty:
            return
        rows = rows.copy()
        rows["time"] = [adapter.to_date(t) for t in rows["time"]]
        rows = rows[rows["time"].notna()]
        if "source" not in rows:
            rows["source"] = TV_SOURCE
        merged = pd.concat([self.ohl, rows[OHLCV_COLUMNS]], ignore_index=True)
        self.ohl = merged.drop_duplicates(["time", "code"], keep="last").sort_values(["code", "time"]).reset_index(drop=True)
        self._ohl_dirty = True

    def save(self) -> None:
        if self._dirty and not self.df.empty:
            _write_csv_atomic(self.df.sort_values(["code", "time"]), self.path)
            self._dirty = False

    def save_ohlcv(self) -> None:
        if self._ohl_dirty and not self.ohl.empty:
            _write_csv_atomic(self.ohl.sort_values(["code", "time"]), self.ohlcv_path)
            self._ohl_dirty = False

    # ------------------------------------------------------- nguồn chính: TradingView
    def update_from_history(self, client: YuantaClient, codes: Iterable[str], full_from: str = "2010-01-01",
                            overlap_days: int = 10, force_full: bool = False) -> Dict[str, dict]:
        """
        Tải OHLCV ngày từ Yuanta TradingView. Mã chưa có đủ lịch sử trong index_ohlcv.csv -> tải đủ từ `full_from`;
        ngược lại chỉ tải bù từ (ngày cuối - overlap_days) để vá phiên bị sửa/bị lỡ.

        Nếu phần ngày chồng lấn lệch giá > ADJUSTMENT_TOL (giá bị điều chỉnh) -> chỉ CẢNH BÁO và
        vẫn upsert (giá mới thắng ở các ngày chồng lấn). Không xoá lịch sử.

        Bar của HÔM NAY trước 15:15 (UTC+7) là điểm tạm thời: hiển thị nhưng không ghi vào file.
        """
        now = datetime.now(VN_TZ)
        today, closed = now.date(), adapter.session_is_final(now)
        full_flag = force_full or os.getenv("INDEX_FULL_REFRESH") == "1"
        code_list = list(dict.fromkeys(str(c).upper() for c in codes))
        ok = fails_in_row = 0
        for code in code_list:
            if fails_in_row >= MAX_CONSECUTIVE_FAILS:
                print(f"  [IndexHist] Dừng sớm: {fails_in_row} mã liên tiếp lỗi -> endpoint TradingView không dùng được từ môi trường này.")
                self.stats[code] = {"fetched": 0, "skipped": "circuit_breaker"}
                continue
            have = self.ohl[self.ohl["code"] == code]
            need_full = full_flag or len(have) < MIN_ROWS_FOR_INCREMENTAL
            if need_full:
                # Với các chỉ số có mốc ra đời đã biết, không hỏi dữ liệu trước ngày đó.
                # Các mã khác bắt đầu từ 2010; API lịch sử chỉ trả những phiên đã ghi nhận,
                # nên chỉ số ra đời muộn tự nhiên bắt đầu từ ngày có bar đầu tiên.
                inception = INDEX_FIRST_RECORDED_DATE.get(code)
                start = max(full_from, inception) if inception else full_from
            else:
                start = (max(have["time"]) - timedelta(days=overlap_days)).strftime("%Y-%m-%d")
            h = client.get_index_history(code, start)
            if h.empty:
                fails_in_row += 1
                print(f"  [IndexHist] {code}: không có dữ liệu lịch sử (từ {start}).")
                self.stats[code] = {"fetched": 0, "from": start}
                continue
            fails_in_row = 0
            ok += 1

            # Đối chiếu phần chồng lấn để phát hiện giá bị điều chỉnh (chỉ cảnh báo)
            overlap = self._overlap_mismatch(code, h)
            if overlap is not None:
                print(f"  [CẢNH BÁO] {code}: {overlap['n']} phiên chồng lấn lệch giá tới {overlap['max_diff']:.2%} "
                      f"(giá điều chỉnh?) - vẫn upsert, KHÔNG xoá dữ liệu cũ.")

            live = h[(h["time"] == today) & (not closed)]
            if not live.empty:
                self.provisional[code] = {"date": today, "close": float(live["close"].iloc[-1])}
            h = h.drop(live.index)
            self.upsert_ohlcv(h.assign(source=TV_SOURCE)[OHLCV_COLUMNS])
            self.stats[code] = {
                "fetched": len(h), "from": start,
                "first": str(h["time"].min()) if len(h) else None, "last": str(h["time"].max()) if len(h) else None,
            }
            if overlap:
                self.stats[code]["overlap_mismatch"] = overlap
            print(f"  [IndexHist] {code}: +{len(h)} phiên (từ {start}) | {h['time'].min()} -> {h['time'].max()} | điểm cuối {h['close'].iloc[-1] if len(h) else 'n/a'}"
                  + (" | + điểm tạm thời hôm nay" if not live.empty else ""))
        print(f"Tổng kết OHLCV chỉ số: {ok}/{len(code_list)} mã tải được.")
        if ok == 0:
            print("[CẢNH BÁO] KHÔNG tải được OHLCV của chỉ số nào từ Yuanta TradingView - dùng các file CSV hiện có (nếu có).")
        self.save_ohlcv()
        return self.stats

    def _overlap_mismatch(self, code: str, new_rows: pd.DataFrame) -> Optional[dict]:
        """So sánh close của các ngày chồng lấn; trả dict mô tả nếu có lệch đáng kể, ngược lại None."""
        old = self.ohl[self.ohl["code"] == code][["time", "close"]]
        if old.empty:
            return None
        m = old.merge(new_rows[["time", "close"]], on="time", suffixes=("_old", "_new"))
        m = m[(m["close_old"] > 0) & (m["close_new"] > 0)]
        if m.empty:
            return None
        diff = (m["close_new"] / m["close_old"] - 1).abs()
        if float(diff.max()) <= ADJUSTMENT_TOL:
            return None
        worst = m.loc[diff.idxmax()]
        return {"n": int((diff > ADJUSTMENT_TOL).sum()), "max_diff": float(diff.max()),
                "date": str(worst["time"]), "old": float(worst["close_old"]), "new": float(worst["close_new"])}

    # -------------------------------------------------- backfill / re-sync (idempotent)
    def gap_report(self, codes: Optional[Iterable[str]] = None, from_date: Optional[str] = None) -> Dict[str, dict]:
        """
        Liệt kê lỗ hổng của từng mã so với lịch giao dịch của VNINDEX (mốc chuẩn):
        {code: {"first","last","n_rows","missing_dates":[...],"missing_count",
                "missing_shared": [...], "missing_isolated": [...]}}

        Lưu ý: ngày mà NHIỀU mã cùng thiếu thường là ngày sàn đóng cửa (lễ/halt) chứ không phải dữ liệu
        bị mất - vd **24/11/2026 là Ngày Văn hoá Việt Nam**, HOSE/HNX nghỉ nên Yuanta cũng không có bar.
        Vì vậy mỗi ngày thiếu được phân loại:
          * `missing_shared`   : thiếu ở >= 50% số mã đang xét -> nhiều khả năng là ngày nghỉ (tham khảo)
          * `missing_isolated` : chỉ một vài mã thiếu -> lỗ hổng THẬT cần backfill
        """
        codes = [str(c).upper() for c in (codes or self.ohl["code"].unique())]
        floor = adapter.to_date(from_date) if from_date else None
        bench = self.ohl[self.ohl["code"] == group_index_code("HOSE")]["time"]
        calendar = sorted(set(bench if not bench.empty else self.ohl["time"]))
        if floor:
            calendar = [d for d in calendar if d >= floor]

        per_code: Dict[str, set] = {}
        report: Dict[str, dict] = {}
        for code in codes:
            have = set(self.ohl[self.ohl["code"] == code]["time"])
            per_code[code] = have
            if not have:
                report[code] = {"first": None, "last": None, "n_rows": 0,
                                "missing_dates": [str(d) for d in calendar], "missing_count": len(calendar)}
                continue
            first, last = min(have), max(have)
            expected = [d for d in calendar if first <= d <= last]
            missing = [d for d in expected if d not in have]
            report[code] = {"first": str(first), "last": str(last), "n_rows": len(have),
                            "missing_dates": [str(d) for d in missing], "missing_count": len(missing)}

        # Đếm số mã thiếu cho từng ngày -> ngày "dùng chung" (nghỉ) tách khỏi ngày thiếu lẻ tẻ
        absence: Dict[str, int] = {}
        for code in report:
            for d in report[code]["missing_dates"]:
                absence[d] = absence.get(d, 0) + 1
        threshold = max(2, math.ceil(len(codes) / 2))
        for rep in report.values():
            rep["missing_shared"] = [d for d in rep["missing_dates"] if absence.get(d, 0) >= threshold]
            rep["missing_isolated"] = [d for d in rep["missing_dates"] if absence.get(d, 0) < threshold]
        return report

    def repair_ohlcv(
        self,
        client: YuantaClient,
        codes: Iterable[str],
        from_date: str = "2010-01-01",
        to_date: Optional[str] = None,
        additive_only: bool = False,
        min_ratio: float = 0.5,
        dry_run: bool = False,
    ) -> Dict[str, dict]:
        """
        Backfill / re-sync OHLCV chỉ số từ nguồn mới (TradingView) - **idempotent và không phá dữ liệu**:

          * `additive_only=True`: CHỈ điền ngày còn thiếu, giữ nguyên mọi giá đã có (dùng khi nghi ngờ
            nguồn mới trả giá khác đơn vị/khác điều chỉnh).
          * mặc định: upsert (nguồn mới thắng ở các ngày trùng) nhưng **không xoá** ngày nào.
          * guard `min_ratio`: nếu API trả về ít hơn `min_ratio` số dòng đang có (payload bị cắt/partial)
            thì KHÔNG ghi mã đó -> tránh biến một sự cố API thành mất dữ liệu.
          * `dry_run=True`: chỉ tính toán và báo cáo, không ghi file.

        Trả về {code: {"before","fetched","added","updated","unchanged","status",...}}.
        """
        to_date = to_date or datetime.now(VN_TZ).strftime("%Y-%m-%d")
        results: Dict[str, dict] = {}
        changed = False
        for code in [str(c).upper() for c in codes]:
            existing = self.ohl[self.ohl["code"] == code]
            before = len(existing)
            fetch_from = from_date
            if before and adapter.to_date(from_date) is not None and min(existing["time"]) > adapter.to_date(from_date):
                fetch_from = from_date          # vẫn xin từ from_date để lấp phần đầu bị thiếu
            df = client.get_index_history(code, fetch_from, to_date)
            res = {"before": before, "fetched": int(len(df)), "added": 0, "updated": 0,
                   "unchanged": 0, "status": "skipped"}
            if df.empty:
                res["status"] = "no_data"
                print(f"  [Backfill] {code}: nguồn không trả dữ liệu ({fetch_from} -> {to_date}). Giữ nguyên {before} dòng.")
                results[code] = res
                continue
            if before and len(df) < before * min_ratio:
                res["status"] = "partial_payload"
                print(f"  [Backfill] {code}: payload chỉ có {len(df)} dòng < {min_ratio:.0%} của {before} dòng đang có "
                      f"-> BỎ QUA để không làm mất dữ liệu.")
                results[code] = res
                continue

            rows = df.assign(code=code, source=BACKFILL_SOURCE)[OHLCV_COLUMNS].copy()
            rows["time"] = [adapter.to_date(t) for t in rows["time"]]
            rows = rows[rows["time"].notna()]

            old = existing.set_index("time")
            new_idx = rows.set_index("time")
            added = new_idx.index.difference(old.index)
            common = new_idx.index.intersection(old.index)
            updated = 0
            if additive_only:
                rows_to_write = rows[rows["time"].isin(added)]
            else:
                if len(common):
                    old_c = pd.to_numeric(old.loc[common, "close"], errors="coerce")
                    new_c = pd.to_numeric(new_idx.loc[common, "close"], errors="coerce")
                    updated = int((((new_c - old_c).abs() / old_c.replace(0, pd.NA)) > ADJUSTMENT_TOL).sum())
                rows_to_write = rows

            res.update({"added": int(len(added)), "updated": updated,
                        "unchanged": int(len(common) - updated if not additive_only else len(common)),
                        "status": "ok" if len(rows_to_write) else "up_to_date"})
            if dry_run:
                res["status"] = "dry_run"
            elif not rows_to_write.empty:
                self.upsert_ohlcv(rows_to_write)
                changed = True
            print(f"  [Backfill] {code}: tải {len(df)} phiên | +{res['added']} ngày mới | "
                  f"{res['updated']} giá thay đổi | {res['unchanged']} không đổi | tổng {before} -> "
                  f"{len(self.ohl[self.ohl['code'] == code])}")
            results[code] = res

        if changed and not dry_run:
            self.save_ohlcv()
        return results

    # ------------------------------------------------------- bổ sung: snapshot phiên hiện tại
    def update_from_api(self, client: YuantaClient, codes: Iterable[str]) -> Dict[str, dict]:
        """
        Lấy snapshot mới nhất của từng mã chỉ số (chỉ để HIỂN THỊ: điểm tạm thời, tăng/giảm trong phiên).

        Chỉ GHI vào index_history.csv khi phiên đã chốt (is_final) VÀ ngày đó chưa có trong OHLCV:
          * 0 dòng được ghi KHÔNG phải lỗi - nghĩa là TradingView đã có bar của phiên đó cho mọi chỉ số
            (trường hợp bình thường sau khi sửa API), nên không cần chép trùng sang file history.
          * Nếu có ngày TradingView còn thiếu, câu "N chỉ số được ghi" sẽ > 0 và các dòng đó được đối
            chiếu với `ref` của index_transaction để phát hiện lệch nguồn.
        """
        rows = []
        skipped_existing: List[str] = []
        code_list = list(dict.fromkeys(str(c).upper() for c in codes))
        for code in code_list:
            snap = client.get_index_snapshot(code)
            if not snap:
                print(f"  [Index] {code}: không lấy được snapshot.")
                continue
            self.snapshots[code] = snap
            tag = "CHỐT" if snap["is_final"] else "TẠM THỜI (chưa ghi vào lịch sử)"
            print(f"  [Index] {code}: {snap['close']} (tham chiếu {snap['ref']}, {snap['change_pct']}%) ngày {snap['date']} - {tag}")
            if snap["is_final"]:
                d = adapter.to_date(snap["date"])
                ex = self.ohl[(self.ohl["code"] == code) & (self.ohl["time"] == d)]
                if ex.empty:
                    rows.append({"time": snap["date"], "code": code, "close": snap["close"], "ref": snap["ref"], "source": SNAPSHOT_SOURCE})
                else:  # đã có OHLCV từ TradingView -> chỉ đối chiếu, không ghi đè
                    skipped_existing.append(code)
                    diff = abs(float(ex["close"].iloc[-1]) - snap["close"]) / snap["close"]
                    if diff > 0.001:
                        print(f"  [CẢNH BÁO] {code} {snap['date']}: TradingView={ex['close'].iloc[-1]} khác index_transaction={snap['close']} ({diff:.2%}). Giữ TradingView.")

        if rows:
            print(f"Tổng kết snapshot chỉ số: {len(self.snapshots)}/{len(code_list)} thành công, "
                  f"{len(rows)} chỉ số được ghi vào lịch sử (các mã còn lại TradingView còn thiếu ngày này).")
        else:
            print(f"Tổng kết snapshot chỉ số: {len(self.snapshots)}/{len(code_list)} thành công, 0 chỉ số cần ghi vào lịch sử "
                  f"- bình thường: {len(skipped_existing)} mã đã có bar của phiên này từ TradingView "
                  f"(không chép trùng, không ghi đè).")
        if not self.snapshots:
            print("[CẢNH BÁO] KHÔNG lấy được snapshot của chỉ số nào -> web sẽ không có điểm số. "
                  "Xem các dòng [YuantaClient] phía trên (HTTP status / body không phải JSON).")
        if rows:
            self.upsert(pd.DataFrame(rows))
        self.save()
        return self.snapshots

    # ------------------------------------------------------------------ đọc
    def ohlcv_series(self, code: str) -> pd.DataFrame:
        """
        [time, open, high, low, close, volume] của một mã. OHLCV (TradingView) là nguồn chính;
        ngày nào chưa có OHLCV thì lấy `close` từ history (open/high/low/volume để trống);
        cuối cùng thêm điểm tạm thời của phiên đang diễn ra.
        """
        code = str(code).upper()
        cols = ["time", "open", "high", "low", "close", "volume"]
        out = self.ohl[self.ohl["code"] == code][cols].copy()
        hist = self.df[self.df["code"] == code][["time", "close"]]
        hist = hist[~hist["time"].isin(set(out["time"]))]
        if not hist.empty:
            out = pd.concat([out, hist.reindex(columns=cols)], ignore_index=True)
        live = self.provisional.get(code)
        snap = self.snapshots.get(code)
        if live is None and snap and not snap["is_final"]:
            live = {"date": adapter.to_date(snap["date"]), "close": snap["close"]}
        if live:
            out = out[out["time"] != live["date"]]
            out = pd.concat([out, pd.DataFrame({"time": [live["date"]], "close": [live["close"]]}).reindex(columns=cols)], ignore_index=True)
        for c in cols[1:]:
            out[c] = pd.to_numeric(out[c], errors="coerce")
        return out.sort_values("time").reset_index(drop=True)

    def series(self, code: str) -> pd.DataFrame:
        """Chuỗi điểm đóng cửa [time, close]."""
        return self.ohlcv_series(code)[["time", "close"]]

    def snapshot_for(self, code: str) -> Optional[dict]:
        """Snapshot để hiển thị: ưu tiên index_transaction (có tăng/giảm); nếu lỗi thì suy ra từ 2 phiên cuối của lịch sử."""
        code = str(code).upper()
        if code in self.snapshots:
            return self.snapshots[code]
        ser = self.series(code)
        if ser.empty:
            return None
        last = ser.iloc[-1]
        prev = float(ser.iloc[-2]["close"]) if len(ser) > 1 else None
        close = float(last["close"])
        live = self.provisional.get(code)
        return {
            "code": code, "date": last["time"].strftime("%Y-%m-%d"), "close": round(close, 2),
            "ref": round(prev, 2) if prev else None,
            "change": round(close - prev, 2) if prev else None,
            "change_pct": round((close - prev) / prev * 100, 2) if prev else None,
            "up": None, "down": None, "no_change": None, "ceiling": None, "floor": None,
            "is_final": live is None, "derived": True,
        }
