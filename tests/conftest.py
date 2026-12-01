"""
Cấu hình pytest cho repo.

`tests/test_batch.py`, `test_quote.py`, `test_filter.py` là các script thăm dò API vnstock thời đầu
(in đủ thứ ra stdout, import `vnstock` không có trong requirements.txt). Chúng từng làm `pytest tests`
fail ngay ở bước collect -> không ai chạy được test thật. Vẫn chạy tay được:
    python tests/test_quote.py
"""
import os
import sys

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

collect_ignore = [
    os.path.join(ROOT, "tests", "test_batch.py"),
    os.path.join(ROOT, "tests", "test_filter.py"),
    os.path.join(ROOT, "tests", "test_quote.py"),
]


@pytest.fixture()
def tmp_store(tmp_path):
    """IndexStore trỏ vào thư mục tạm -> không bao giờ chạm data/ thật của repo."""
    from index_store import IndexStore

    def _make(name: str = "index") -> IndexStore:
        return IndexStore(str(tmp_path / f"{name}.csv"), str(tmp_path / f"{name}_ohlcv.csv"))

    return _make
