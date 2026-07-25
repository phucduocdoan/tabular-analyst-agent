"""Integration tests for the CSV chat API.

Ground truths:
  nhanvien.csv          : 10 rows, 2 người tên Sơn, lương cao nhất Đặng Văn Hùng 25tr
  baocao_doanhso.csv    : header bị offset 3 dòng, tháng 3 cao nhất (367tr)
  kinh_doanh_subtotal   : có subtotal rows "Tổng ...", tổng thực = 890tr
  donhang.csv           : giá trị đơn Hà Nội = 797tr (3+50+8+30 đơn vị)
"""
from __future__ import annotations

import json
from pathlib import Path

import httpx
import pytest

BASE_URL = "http://localhost:17823"
TEST_DATA = Path(__file__).resolve().parents[2] / "test_data"
TIMEOUT = 150  # LLM calls can be slow


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _parse_stream(response: httpx.Response) -> tuple[str, list[str], bool]:
    """Return (full_text, tool_names_called, had_error)."""
    text = ""
    tools: list[str] = []
    had_error = False
    for line in response.iter_lines():
        if not line.startswith("data: "):
            continue
        event = json.loads(line[6:])
        ev = event.get("event")
        if ev == "token":
            text += event.get("text", "")
        elif ev == "tool_start":
            tools.append(event.get("name", ""))
        elif ev == "error":
            had_error = True
    return text, tools, had_error


def _chat(session_id: str, message: str) -> tuple[str, list[str], bool]:
    with httpx.stream(
        "POST",
        f"{BASE_URL}/api/chat/stream",
        json={"session_id": session_id, "message": message},
        timeout=TIMEOUT,
    ) as r:
        r.raise_for_status()
        return _parse_stream(r)


# ---------------------------------------------------------------------------
# Fixtures
# ---------------------------------------------------------------------------

@pytest.fixture(scope="session", autouse=True)
def check_server():
    try:
        httpx.get(BASE_URL, timeout=5).raise_for_status()
    except Exception:
        pytest.skip(f"Server not running at {BASE_URL}")


def new_session() -> str:
    r = httpx.post(f"{BASE_URL}/api/session", timeout=10)
    r.raise_for_status()
    return r.json()["session_id"]


def upload(session_id: str, filename: str) -> None:
    path = TEST_DATA / filename
    with open(path, "rb") as f:
        r = httpx.post(
            f"{BASE_URL}/api/upload/{session_id}",
            files={"file": (filename, f, "text/csv")},
            timeout=30,
        )
    r.raise_for_status()


# ---------------------------------------------------------------------------
# TC1: Normal format — basic count + search by name
# ---------------------------------------------------------------------------

class TestNhanVien:
    @pytest.fixture(scope="class")
    def session(self):
        sid = new_session()
        upload(sid, "nhanvien.csv")
        return sid

    def test_row_count(self, session):
        text, tools, err = _chat(session, "file có bao nhiêu nhân viên?")
        assert not err
        assert "10" in text, f"Expected '10' in: {text}"

    def test_search_by_name(self, session):
        text, tools, err = _chat(session, "có ai tên Sơn không?")
        assert not err
        low = text.lower()
        assert "sơn" in low or "son" in low, f"Expected name Sơn in: {text}"
        # Phải có đúng 2 người
        assert "nguyễn văn sơn" in low or "nguyen van son" in low, f"Missing Nguyễn Văn Sơn in: {text}"
        assert "hoàng văn sơn" in low or "hoang van son" in low, f"Missing Hoàng Văn Sơn in: {text}"

    def test_max_salary(self, session):
        text, tools, err = _chat(session, "ai có lương cao nhất?")
        assert not err
        low = text.lower()
        assert "đặng văn hùng" in low or "dang van hung" in low, f"Expected Đặng Văn Hùng in: {text}"
        assert "25" in text, f"Expected '25' (25tr) in: {text}"

    def test_filter_by_department(self, session):
        text, tools, err = _chat(session, "phòng kỹ thuật có bao nhiêu người?")
        assert not err
        assert "3" in text, f"Expected '3' in: {text}"

    def test_no_ask_back(self, session):
        """Agent không được hỏi ngược user về tên file."""
        text, _, _ = _chat(session, "tổng quỹ lương là bao nhiêu?")
        low = text.lower()
        assert "vui lòng" not in low and "cho biết" not in low, f"Agent asked back: {text}"


# ---------------------------------------------------------------------------
# TC2: Header offset — báo cáo có 3 dòng metadata trước header
# ---------------------------------------------------------------------------

class TestBaoCaoDoanhSo:
    @pytest.fixture(scope="class")
    def session(self):
        sid = new_session()
        upload(sid, "baocao_doanhso.csv")
        return sid

    def test_best_month(self, session):
        text, tools, err = _chat(session, "tháng nào có doanh thu cao nhất?")
        assert not err
        assert "3" in text or "tháng 3" in text.lower(), f"Expected tháng 3 in: {text}"

    def test_month1_total(self, session):
        text, tools, err = _chat(session, "tổng doanh thu tháng 1 là bao nhiêu?")
        assert not err
        # 120+85+45 = 250,000,000
        assert "250" in text, f"Expected 250 (tr) in: {text}"

    def test_profile_called(self):
        """profile_file phải được gọi để detect header offset (fresh session)."""
        sid = new_session()
        upload(sid, "baocao_doanhso.csv")
        _, tools, err = _chat(sid, "file có bao nhiêu dòng dữ liệu?")
        assert not err
        assert "profile_file" in tools, f"profile_file not called. tools={tools}"


# ---------------------------------------------------------------------------
# TC3: Subtotal rows — agent phải bỏ dòng "Tổng ..."
# ---------------------------------------------------------------------------

class TestSubtotalRows:
    @pytest.fixture(scope="class")
    def session(self):
        sid = new_session()
        upload(sid, "kinh_doanh_subtotal.csv")
        return sid

    def test_hcm_real_revenue(self, session):
        """TP.HCM thực = 150+130+170 = 450tr, không tính dòng Tổng."""
        text, tools, err = _chat(session, "doanh thu thực của TP.HCM (không tính dòng tổng) là bao nhiêu?")
        assert not err
        assert "450" in text, f"Expected 450 in: {text}"

    def test_total_real_revenue(self, session):
        """Tổng thực = 285+450+155 = 890tr."""
        text, tools, err = _chat(session, "tổng doanh thu thực của tất cả khu vực (bỏ các dòng subtotal)?")
        assert not err
        assert "890" in text, f"Expected 890 in: {text}"

    def test_hanoi_best_month(self, session):
        text, tools, err = _chat(session, "Hà Nội tháng nào doanh thu cao nhất?")
        assert not err
        assert "3" in text or "tháng 3" in text.lower(), f"Expected tháng 3 in: {text}"


# ---------------------------------------------------------------------------
# TC4: Normal format — aggregation + filter by column value
# ---------------------------------------------------------------------------

class TestDonHang:
    @pytest.fixture(scope="class")
    def session(self):
        sid = new_session()
        upload(sid, "donhang.csv")
        return sid

    def test_hanoi_order_count(self, session):
        """Đơn Hà Nội: DH001, DH003, DH006, DH009 = 4 đơn."""
        text, tools, err = _chat(session, "có bao nhiêu đơn hàng từ Hà Nội?")
        assert not err
        assert "4" in text, f"Expected 4 in: {text}"

    def test_hanoi_total_value(self, session):
        """Giá trị Hà Nội = 3*22M + 50*6M + 8*22M + 30*8.5M = 66+300+176+255 = 797tr."""
        text, tools, err = _chat(session, "tổng giá trị (số lượng * đơn giá) các đơn hàng Hà Nội là bao nhiêu?")
        assert not err
        assert "797" in text, f"Expected 797 in: {text}"

    def test_product_search(self, session):
        text, tools, err = _chat(session, "những đơn hàng mua Laptop là những đơn nào?")
        assert not err
        low = text.lower()
        assert "dh001" in low and "dh004" in low and "dh006" in low and "dh008" in low and "dh010" in low, \
            f"Missing some Laptop orders in: {text}"

    def test_execute_python_called(self, session):
        """Aggregation phải dùng execute_python."""
        _, tools, err = _chat(session, "tổng số lượng sản phẩm đã bán?")
        assert not err
        assert "execute_python" in tools, f"execute_python not called. tools={tools}"
