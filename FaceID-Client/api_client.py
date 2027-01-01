import requests
import os
from threading import Lock
from time import monotonic
from urllib.parse import urlsplit
from uuid import uuid4
 
BASE_URL = os.getenv("BACKEND_API_BASE_URL", "http://127.0.0.1:8000").rstrip("/")


_lock = Lock()
_scan_session = uuid4().hex
_access = _refresh = None
_expires = 0


def _token(grant, payload):
    global _access, _refresh, _expires
    url = os.getenv("SUPABASE_URL", "").rstrip("/")
    key = os.getenv("SUPABASE_PUBLISHABLE_KEY")
    if not url.startswith("https://") or not key:
        raise ValueError("Kiểm tra SUPABASE_URL và SUPABASE_PUBLISHABLE_KEY")
    try:
        response = requests.post(
            url + "/auth/v1/token", params={"grant_type": grant},
            headers={"apikey": key}, json=payload, timeout=8, allow_redirects=False,
        )
        if response.status_code != 200:
            raise RuntimeError("Đăng nhập thất bại hoặc phiên đã hết hạn. Vui lòng đăng nhập lại.")
        data = response.json()
        _expires = monotonic() + int(data["expires_in"]) - 60
        _access, _refresh = data["access_token"], data["refresh_token"]
    except (requests.RequestException, ValueError, TypeError, KeyError):
        raise RuntimeError("Không thể kết nối dịch vụ xác thực") from None


def dang_nhap(email, password):
    with _lock:
        _token("password", {"email": email.strip(), "password": password})


def dang_xuat():
    """Xóa phiên trên máy điểm danh khi chuyển người dùng."""
    global _access, _refresh, _expires
    with _lock:
        _access = _refresh = None
        _expires = 0


def _api(method, url, **kwargs):
    target = urlsplit(BASE_URL)
    if target.scheme != "https" and target.hostname not in ("localhost", "127.0.0.1", "::1"):
        raise ValueError("Backend ngoài máy local phải dùng HTTPS")
    with _lock:
        if not _access:
            raise RuntimeError("Cần đăng nhập giảng viên")
        if monotonic() >= _expires:
            _token("refresh_token", {"refresh_token": _refresh})
        headers = {"Authorization": "Bearer " + _access}
    response = requests.request(method, url, headers=headers, allow_redirects=False, **kwargs)
    if response.status_code in (401, 403, 503):
        raise RuntimeError({401: "Phiên hết hạn, vui lòng đăng nhập lại",
                            403: "Kiểm tra vai trò và phân công lớp",
                            503: "Dịch vụ tạm thời không khả dụng"}[response.status_code])
    return response


def lay_danh_sach_lop() -> list:
    r = _api("GET", f"{BASE_URL}/api/v1/lop-hoc", timeout=5)
    r.raise_for_status()
    return r.json()
 
def lay_danh_sach_ca(lop_id: int) -> list:
    r = _api("GET", f"{BASE_URL}/api/v1/ca-hoc", params={"lop_id": lop_id}, timeout=5)
    r.raise_for_status()
    return r.json()
 
 
def goi_diem_danh(ca_hoc_id: int, frame_base64: str, loai_dot: str = "dau_gio") -> dict:
    r = _api("POST",
        f"{BASE_URL}/api/v1/diem-danh",
        json={"ca_hoc_id": ca_hoc_id, "frame_base64": frame_base64, "loai_dot": loai_dot,
              "device_id": _scan_session},
        timeout=5,
    )
    r.raise_for_status()
    return r.json()


def gui_ma_sv(ca_hoc_id: int, loai_dot: str, ma_sv: str) -> dict:
    r = _api("POST", f"{BASE_URL}/api/v1/diem-danh/ma-sv",
                      json={"ca_hoc_id": ca_hoc_id, "loai_dot": loai_dot, "ma_sv": ma_sv},
                      timeout=5)
    if r.status_code in (404, 409, 422):
        raise ValueError(r.json().get("detail", "Yêu cầu không hợp lệ"))
    r.raise_for_status()
    return r.json()


def mo_dot_diem_danh(ca_hoc_id: int, loai: str) -> dict:
    r = _api("POST",
        f"{BASE_URL}/api/v1/ca-hoc/{ca_hoc_id}/dot-diem-danh/{loai}/mo",
        timeout=5,
    )
    r.raise_for_status()
    return r.json()

def lay_hang_cho_diem_danh(ca_hoc_id: int, loai: str) -> list:
    r = _api("GET",
        f"{BASE_URL}/api/v1/ca-hoc/{ca_hoc_id}/dot-diem-danh/{loai}/hang-cho",
        timeout=5,
    )
    r.raise_for_status()
    return r.json()


def xac_nhan_dot_diem_danh(ca_hoc_id: int, loai: str) -> dict:
    r = _api("POST",
        f"{BASE_URL}/api/v1/ca-hoc/{ca_hoc_id}/dot-diem-danh/{loai}/xac-nhan",
        timeout=5,
    )
    r.raise_for_status()
    return r.json()
 
 
def chuyen_can(lop_id: int) -> list:
    response = _api("GET", f"{BASE_URL}/api/v1/lop-hoc/{lop_id}/chuyen-can", timeout=10)
    response.raise_for_status()
    return response.json()


def lay_ket_qua_diem_danh(ca_hoc_id: int) -> dict:
    r = _api("GET", f"{BASE_URL}/api/v1/diem-danh/{ca_hoc_id}", timeout=5)
    r.raise_for_status()
    return r.json()


def tai_cache_offline(lop_id: int, ten_lop: str = "") -> dict:
    """Tải danh sách ca (và mẫu khuôn mặt nếu Backend hỗ trợ endpoint /offline-cache)."""
    sessions = [
        {
            "ca_hoc_id": str(ca["id"]),
            "lop_id": str(lop_id),
            "ten_lop": ten_lop or ca.get("ten_lop", ""),
            "ngay": str(ca["ngay"]),
            "gio_bat_dau": str(ca["gio_bat_dau"]),
            "gio_ket_thuc": str(ca["gio_ket_thuc"]) if ca.get("gio_ket_thuc") else None,
        }
        for ca in lay_danh_sach_ca(lop_id)
    ]
    students: list[dict] = []
    has_vectors = False
    note = (
        f"Đã lưu {len(sessions)} ca học cho chế độ Nhập mã SV ngoại tuyến. "
        "Backend hiện chưa mở endpoint tải mẫu khuôn mặt (/offline-cache)."
    )
    try:
        resp = _api("GET", f"{BASE_URL}/api/v1/lop-hoc/{lop_id}/offline-cache", timeout=8)
        if resp.status_code == 200:
            payload = resp.json()
            students = list(payload.get("students") or [])
            if payload.get("sessions"):
                sessions = [
                    {
                        "ca_hoc_id": str(ca["id"]),
                        "lop_id": str(lop_id),
                        "ten_lop": ten_lop or ca.get("ten_lop", ""),
                        "ngay": str(ca["ngay"]),
                        "gio_bat_dau": str(ca["gio_bat_dau"]),
                        "gio_ket_thuc": str(ca["gio_ket_thuc"]) if ca.get("gio_ket_thuc") else None,
                    }
                    for ca in payload["sessions"]
                ]
            has_vectors = bool(students)
            note = f"Đã tải {len(sessions)} ca học và {len(students)} mẫu khuôn mặt mã hóa vào SQLite."
    except Exception:
        # Không chặn luồng tải ca học khi endpoint khuôn mặt offline chưa bật trên server.
        pass
    return {"sessions": sessions, "students": students, "has_vectors": has_vectors, "note": note}
 
