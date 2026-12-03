"""
Test cho `analysis.save_pdf` - xuất PDF sau khi plotly/kaleido đổi API.

Lỗi từng gặp trên GitHub Actions: `write_image() got an unexpected keyword argument 'engine'`
(kaleido 0.2.1 không nhận `engine=...`), nên PDF không được tạo -> job send_email không có file.

LƯU Ý (sự cố 2026-12-01): workflow "Fetch Index OHLCV" chỉ cài `pandas requests pytest` (không cần
plotly để tải dữ liệu), nên `import analysis` ở đây từng làm hỏng CẢ job vì lỗi collection. Vì vậy
module này SKIP khi thiếu plotly, thay vì làm fail workflow dữ liệu.
"""
import os
import sys

import pytest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from unittest.mock import MagicMock

# `analysis` import plotly ở cấp module -> chỉ chạy test khi môi trường có plotly
pytest.importorskip("plotly", reason="workflow dữ liệu không cài plotly (xem docs/yuanta-api-migration-plan.md)")

import analysis  # noqa: E402


def _fig(raises=None):
    fig = MagicMock()
    if raises is not None:
        fig.write_image.side_effect = raises
    return fig


def test_save_pdf_works_without_engine_kwarg(tmp_path):
    fig = _fig()
    analysis.save_pdf(fig, str(tmp_path / "a.pdf"))
    kwargs = fig.write_image.call_args.kwargs
    assert "engine" not in kwargs and kwargs["format"] == "pdf"


def test_save_pdf_retries_with_engine_for_old_plotly(tmp_path):
    fig = MagicMock()
    fig.write_image.side_effect = [TypeError("unexpected keyword argument 'engine'"), None]
    analysis.save_pdf(fig, str(tmp_path / "b.pdf"))
    assert fig.write_image.call_count == 2


def test_save_pdf_explains_missing_chrome(tmp_path):
    fig = _fig(RuntimeError("Kaleido requires Google Chrome to be installed."))
    with pytest.raises(RuntimeError, match="plotly_get_chrome"):
        analysis.save_pdf(fig, str(tmp_path / "c.pdf"))


def test_send_email_skips_when_no_pdf_exists(monkeypatch, capsys):
    monkeypatch.setenv("GMAIL_USER", "a@b.c")
    monkeypatch.setenv("GMAIL_APP_PASSWORD", "x")
    monkeypatch.setenv("GMAIL_RECEIVERS", "d@e.f")
    analysis.send_email_with_pdfs(["/nonexistent/one.pdf"])
    assert "Không có file PDF nào để gửi" in capsys.readouterr().out
