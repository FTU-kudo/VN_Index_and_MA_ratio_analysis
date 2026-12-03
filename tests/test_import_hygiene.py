"""
Chống tái phát sự cố 2026-12-01: một test import module kéo theo plotly, trong khi workflow
"Fetch Index OHLCV"/"Backfill" chỉ cài `pandas requests pytest` -> lỗi collection làm HỎNG CẢ job
lấy dữ liệu (không tải được chỉ số nào).

Quy ước: module test nào cần package "nặng" (plotly/kaleido) phải dùng `pytest.importorskip` để
tự skip khi môi trường thiếu, hoặc chuyển sang workflow có cài đủ requirements.
"""
import os
import re

TESTS_DIR = os.path.dirname(os.path.abspath(__file__))
HEAVY_ONLY_MODULES = {"analysis"}          # import ở cấp module -> kéo theo plotly
MODULE_LEVEL_IMPORT = re.compile(r"^(?:import|from)\s+([A-Za-z_][\w.]*)", re.MULTILINE)


def _module_level_imports(path: str) -> set:
    """Chỉ đọc các dòng import ở cột 0 (cấp module), bỏ qua import bên trong hàm."""
    with open(path, encoding="utf-8") as f:
        src = f.read()
    return {m.group(1).split(".")[0] for m in MODULE_LEVEL_IMPORT.finditer(src)}


def test_heavy_modules_are_guarded_by_importorskip():
    offenders = []
    for name in sorted(os.listdir(TESTS_DIR)):
        if not name.endswith(".py") or name == os.path.basename(__file__):
            continue
        path = os.path.join(TESTS_DIR, name)
        imports = _module_level_imports(path)
        if not (imports & HEAVY_ONLY_MODULES):
            continue
        with open(path, encoding="utf-8") as f:
            src = f.read()
        if "pytest.importorskip" not in src:
            offenders.append(name)
    assert not offenders, (
        f"{offenders} import module cần plotly ở cấp module nhưng không skip khi thiếu -> "
        "sẽ làm hỏng workflow dữ liệu (chỉ cài pandas/requests). Dùng pytest.importorskip('plotly')."
    )


def test_workflows_that_lack_plotly_do_not_gate_on_tests():
    """Workflow không cài plotly thì bước pytest phải `continue-on-error: true`."""
    root = os.path.dirname(TESTS_DIR)
    wf_dir = os.path.join(root, ".github", "workflows")
    problems = []
    for name in sorted(os.listdir(wf_dir)):
        if not name.endswith((".yml", ".yaml")):
            continue
        text = open(os.path.join(wf_dir, name), encoding="utf-8").read()
        if "pytest" not in text or "plotly" in text:
            continue        # không chạy test, hoặc cài đủ requirements (có plotly)
        if "continue-on-error: true" not in text:
            problems.append(name)
    assert not problems, f"{problems}: chạy pytest nhưng không cài plotly và không có continue-on-error"
