import requests
import os
import sys
from contextvars import ContextVar
from threading import Lock
from time import monotonic, sleep
from read_retry import ReadBackoff, ReadUnavailable, retry_after
from urllib.parse import urlsplit
from uuid import UUID, uuid4
from hashlib import sha256
 
BASE_URL = os.getenv("BACKEND_API_BASE_URL", "http://127.0.0.1:8000").rstrip("/")


_lock = Lock()
_scan_session = uuid4().hex
_task_session = ContextVar("faceid_task_session", default=None)
_access = _refresh = None
_owner = None
_expires = 0
_platform = {"win32": "Windows", "darwin": "macOS", "linux": "Linux"}.get(sys.platform, "Other")


class SessionEnded(RuntimeError):
    def __init__(self, status):
        self.session = _scan_session
        super().__init__("Phiên đã hết hạn. Vui lòng đăng nhập lại." if status == 401 else
                         "Bạn không còn quyền truy cập. Hãy kiểm tra phân công lớp và đăng nhập lại.")

    def is_current(self):
        return self.session == _scan_session


def _clear_credentials():
    global _access, _refresh, _expires, _owner
    _owner = None
    _access = _refresh = None
    _expires = 0


def _token(grant, payload):
    global _access, _refresh, _expires, _owner
    url = os.getenv("SUPABASE_URL", "").rstrip("/")
    key = os.getenv("SUPABASE_PUBLISHABLE_KEY")
    if not url.startswith("https://") or not key:
        raise ValueError("Kiểm tra SUPABASE_URL và SUPABASE_PUBLISHABLE_KEY")
    try:
        response = requests.post(
            url + "/auth/v1/token", params={"grant_type": grant},
            headers={"apikey": key}, json=payload, timeout=8, allow_redirects=False,
        )
        if grant == "refresh_token" and response.status_code in (400, 401, 403):
            _clear_credentials()
            raise SessionEnded(401)
        if response.status_code == 429 or response.status_code >= 500:
            raise RuntimeError("Dịch vụ xác thực tạm thời không khả dụng")
        if response.status_code != 200:
            raise RuntimeError("Đăng nhập thất bại hoặc phiên đã hết hạn. Vui lòng đăng nhập lại.")
        data = response.json()
        access, refresh = data["access_token"], data["refresh_token"]
        if not all(isinstance(value, str) and value for value in (access, refresh)):
            raise ValueError
        # Only the Auth response can select an offline store. Never use typed email.
        user = data.get("user")
        try:
            uid = UUID(str(user.get("id"))) if isinstance(user, dict) else None
        except ValueError:
            uid = None
        owner = sha256(f"{url}\n{uid}".encode()).hexdigest() if uid and uid.int else None
        if grant == "refresh_token" and owner != _owner:
            _clear_credentials()
            raise SessionEnded(401)
        _expires = monotonic() + int(data["expires_in"]) - 60
        _owner = owner
        _access, _refresh = access, refresh
    except (requests.RequestException, ValueError, TypeError, KeyError):
        raise RuntimeError("Không thể kết nối dịch vụ xác thực") from None


def dang_nhap(email, password):
    global _scan_session
    with _lock:
        _scan_session = uuid4().hex
        _clear_credentials()
        _token("password", {"email": email.strip(), "password": password})


def dang_xuat():
    """Xóa phiên trên máy điểm danh khi chuyển người dùng."""
    global _scan_session
    with _lock:
        _scan_session = uuid4().hex
        _clear_credentials()


class RoundConflict(ValueError):
    """Another request has already changed the selected round."""


class RoundOutcomeUnknown(RuntimeError):
    """A write may have reached the server. Read the current state before retrying."""

    def __init__(self, seconds=0):
        super().__init__("Chưa xác nhận được kết quả thao tác.")
        self.seconds = seconds


class ScanBusy(RuntimeError):
    def __init__(self, seconds):
        super().__init__("Máy chủ nhận diện đang bận.")
        self.seconds = seconds


def session_key():
    return _scan_session if _access else None


def offline_scope():
    return (_scan_session, _owner) if _access and _owner else None


class SessionChanged(RuntimeError):
    """An old task must stop without ending the new login."""


def bind_session(fn):
    """Pin all requests in one background task, including offline batches."""
    key = _scan_session

    def run(*args, **kwargs):
        token = _task_session.set(key)
        try:
            return fn(*args, **kwargs)
        finally:
            _task_session.reset(token)
    return run


def logout_request():
    """Capture only this login for the best-effort notification after local sign-out."""
    target = urlsplit(BASE_URL)
    if not _access or (target.scheme != "https" and target.hostname not in ("localhost", "127.0.0.1", "::1")):
        return None
    headers = {"Authorization": "Bearer " + _access, "X-FaceID-Platform": _platform}
    def notify():
        result = requests.post(f"{BASE_URL}/api/v1/phien/dang-xuat", headers=headers,
                               timeout=5, allow_redirects=False)
        if result.status_code != 200:
            raise RuntimeError("Chưa xác nhận đăng xuất trên máy chủ")
    return notify


def devices(key, revoke=None):
    if revoke:
        result = _api("POST", f"{BASE_URL}/api/v1/phien/{revoke}/thu-hoi", expected=key, timeout=5)
        result.raise_for_status()
    result = _api("GET", f"{BASE_URL}/api/v1/phien", expected=key, timeout=5)
    result.raise_for_status()
    return result.json()


def _api(method, url, expected=None, **kwargs):
    # Periodic reads use Qt timers. Never block a timer or repeat a write here.
    if method != "GET" or url.endswith(("/dot-diem-danh", "/phien")):
        return _request(method, url, expected, **kwargs)
    session = _scan_session if expected is None else expected
    backoff = ReadBackoff()
    while True:
        try:
            return _request(method, url, session, **kwargs)
        except ReadUnavailable as exc:
            # One bounded retry for a foreground read running in an API worker.
            if backoff.failures or exc.seconds > 2:
                raise
            sleep(backoff.delay_ms(exc) / 1000)


def _request(method, url, expected=None, **kwargs):
    round_write = method == "POST" and url.endswith(("/mo", "/xac-nhan"))
    target = urlsplit(BASE_URL)
    if target.scheme != "https" and target.hostname not in ("localhost", "127.0.0.1", "::1"):
        raise ValueError("Backend ngoài máy local phải dùng HTTPS")
    with _lock:
        if _task_session.get() not in (None, _scan_session):
            raise SessionChanged("Tác vụ thuộc phiên đăng nhập cũ")
        if expected is not None and expected != _scan_session:
            raise SessionChanged("Phiên đăng nhập đã thay đổi")
        if not _access:
            raise SessionEnded(401)
        if monotonic() >= _expires:
            _token("refresh_token", {"refresh_token": _refresh})
        session, access = _scan_session, _access
        headers = {"Authorization": "Bearer " + access, "X-FaceID-Platform": _platform}
    try:
        response = requests.request(method, url, headers=headers, allow_redirects=False, **kwargs)
    except (requests.Timeout, requests.ConnectionError, requests.exceptions.ChunkedEncodingError) as exc:
        if method == "GET":
            raise ReadUnavailable() from exc
        if round_write:
            raise RoundOutcomeUnknown() from exc
        if method == "POST" and url == f"{BASE_URL}/api/v1/diem-danh/ma-sv":
            raise RuntimeError("Chưa nhận được phản hồi. Hãy kiểm tra mã sinh viên trong hàng chờ trước khi gửi lại.") from exc
        raise
    with _lock:
        if session != _scan_session or not _access:
            raise SessionChanged("Yêu cầu thuộc phiên đăng nhập cũ")
        if response.status_code in (401, 403):
            if response.status_code == 401 and access != _access:
                raise RuntimeError("Phiên vừa được làm mới. Vui lòng kiểm tra lại trạng thái.")
            _clear_credentials()
            raise SessionEnded(response.status_code)
    if method == "GET" and response.status_code in (408, 429, 502, 503, 504):
        raise ReadUnavailable(retry_after(response.headers.get("Retry-After")))
    if round_write and (response.status_code == 429 or response.status_code >= 500):
        raise RoundOutcomeUnknown(retry_after(response.headers.get("Retry-After")))
    if response.status_code == 503 and url == f"{BASE_URL}/api/v1/diem-danh":
        delay = response.headers.get("Retry-After", "").strip()
        if delay.isascii() and delay.isdecimal() and len(delay) <= 3:
            raise ScanBusy(max(1, int(delay)))
    if response.status_code == 409:
        if round_write:
            raise RoundConflict(response.json().get("detail", "Trạng thái lượt đã thay đổi"))
        raise ValueError(response.json().get("detail", "Trạng thái lượt đã thay đổi"))
    if response.status_code == 503:
        raise RuntimeError("Dịch vụ tạm thời không khả dụng")
    return response


def lay_danh_sach_lop() -> list:
    r = _api("GET", f"{BASE_URL}/api/v1/lop-hoc", timeout=5)
    r.raise_for_status()
    return r.json()
 
def lay_danh_sach_ca(lop_id: int) -> list:
    r = _api("GET", f"{BASE_URL}/api/v1/ca-hoc", params={"lop_id": lop_id}, timeout=5)
    r.raise_for_status()
    return r.json()
 
 
def doi_soat_ngoai_tuyen(ca_hoc_id: int) -> dict:
    r = _api("GET", f"{BASE_URL}/api/v1/ca-hoc/{ca_hoc_id}/doi-soat", timeout=5)
    r.raise_for_status()
    return r.json()


def lay_trang_thai_ca(ca_hoc_id: int) -> dict:
    r = _api("GET", f"{BASE_URL}/api/v1/ca-hoc/{ca_hoc_id}/dot-diem-danh", timeout=5)
    r.raise_for_status()
    return r.json()


def goi_diem_danh(ca_hoc_id: int, frame_base64: str, loai_dot: str = "dau_gio", mo_luc=None) -> dict:
    r = _api("POST",
        f"{BASE_URL}/api/v1/diem-danh",
        json={"ca_hoc_id": ca_hoc_id, "frame_base64": frame_base64, "loai_dot": loai_dot,
              "device_id": _scan_session, "mo_luc": mo_luc},
        timeout=5,
    )
    r.raise_for_status()
    return r.json()


def dong_bo_phuc_hoi(row: dict, *, check_only=False) -> str:
    """Check before writing. On ambiguous delivery only request a receipt."""
    key = dict(request_id=row["request_id"], ca_hoc_id=int(row["ca_hoc_id"]),
               loai_dot=row["loai_dot"], sinh_vien_id=row["recovered_student"])
    url = f"{BASE_URL}/api/v1/diem-danh/phuc-hoi"

    def call(check):
        payload = dict(key, ma_sv=row["ma_sv"], mo_luc=row["recovered_opened"], chi_kiem_tra=check)
        response = _api("POST", url, json=payload, timeout=5)
        response.raise_for_status()
        receipt = response.json()
        allowed = ("da_nhan", "chua_nhan") if check else ("da_nhan", "da_them")
        if (response.status_code != 200 or not isinstance(receipt, dict)
                or any(receipt.get(k) != v for k, v in key.items())
                or receipt.get("trang_thai") not in allowed):
            raise ValueError("Phản hồi không khớp bản ghi phục hồi.")
        return receipt["trang_thai"]

    if call(True) == "da_nhan":
        return "da_nhan"
    if check_only:
        return "chua_nhan"
    try:
        return call(False)
    except (SessionEnded, SessionChanged):
        raise
    except (requests.RequestException, RuntimeError) as exc:
        if isinstance(exc, requests.HTTPError) and exc.response is not None and 400 <= exc.response.status_code < 500:
            raise
        if call(True) == "da_nhan":
            return "da_nhan"
        raise ValueError("Chưa xác nhận được kết quả. Bản ghi vẫn chờ đồng bộ.") from exc


def gui_ma_sv(ca_hoc_id: int, loai_dot: str, ma_sv: str, mo_luc=None) -> dict:
    r = _api("POST", f"{BASE_URL}/api/v1/diem-danh/ma-sv",
                      json={"ca_hoc_id": ca_hoc_id, "loai_dot": loai_dot, "ma_sv": ma_sv, "mo_luc": mo_luc},
                      timeout=5)
    if r.status_code in (404, 422):
        raise ValueError(r.json().get("detail", "Yêu cầu không hợp lệ"))
    r.raise_for_status()
    return r.json()


def mo_dot_diem_danh(ca_hoc_id: int, loai: str, mo_luc=None) -> dict:
    r = _api("POST",
        f"{BASE_URL}/api/v1/ca-hoc/{ca_hoc_id}/dot-diem-danh/{loai}/mo",
        params={"mo_luc": mo_luc},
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


def xac_nhan_dot_diem_danh(ca_hoc_id: int, loai: str, mo_luc=None) -> dict:
    r = _api("POST",
        f"{BASE_URL}/api/v1/ca-hoc/{ca_hoc_id}/dot-diem-danh/{loai}/xac-nhan",
        params={"mo_luc": mo_luc},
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
    except SessionEnded:
        raise
    except Exception:
        # Không chặn luồng tải ca học khi endpoint khuôn mặt offline chưa bật trên server.
        pass
    return {"sessions": sessions, "students": students, "has_vectors": has_vectors, "note": note}
 
