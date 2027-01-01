"""Mock API client tạm thời cho chế độ demo giao diện FaceID-Client (không cần Backend/DB thật).

Kích hoạt chủ động bằng cờ `--mock` hoặc biến môi trường `APP_MOCK=true`.
Tách biệt hoàn toàn khỏi nhận diện thật và chỉ lưu trạng thái giả lập trong RAM.
"""

from __future__ import annotations

import base64
import threading
from datetime import date, datetime, timezone

import cv2
import numpy as np

BASE_URL = "mock://demo-client"

_LOCK = threading.Lock()

_LOP_HOC = [
    {"id": 1, "ten_lop": "D21CQCN01-N (Demo)"},
    {"id": 2, "ten_lop": "D21CQCN02-N (Demo)"},
]

_TODAY = date.today().isoformat()

_CA_HOC_THEO_LOP: dict[int, list[dict]] = {
    1: [
        {"id": 101, "lop_id": 1, "ngay": _TODAY, "gio_bat_dau": "07:30:00", "gio_ket_thuc": "09:30:00"},
        {"id": 102, "lop_id": 1, "ngay": _TODAY, "gio_bat_dau": "13:30:00", "gio_ket_thuc": "15:30:00"},
    ],
    2: [
        {"id": 201, "lop_id": 2, "ngay": _TODAY, "gio_bat_dau": "09:45:00", "gio_ket_thuc": "11:45:00"},
    ],
}

_SINH_VIEN_THEO_LOP: dict[int, list[dict]] = {
    1: [
        {"id": 1, "ma_sv": "B21DCCN001", "ho_ten": "Nguyễn Hồng Nam"},
        {"id": 2, "ma_sv": "B21DCCN002", "ho_ten": "Nguyễn Minh Đức"},
        {"id": 3, "ma_sv": "B21DCCN003", "ho_ten": "Trần Thị Mai Anh"},
        {"id": 4, "ma_sv": "B21DCCN004", "ho_ten": "Lê Hoàng Phúc"},
    ],
    2: [
        {"id": 5, "ma_sv": "B21DCCN005", "ho_ten": "Phạm Gia Huy"},
        {"id": 6, "ma_sv": "B21DCCN006", "ho_ten": "Vũ Ngọc Linh"},
        {"id": 7, "ma_sv": "B21DCCN007", "ho_ten": "Đặng Quốc Bảo"},
    ],
}

# Trạng thái trong RAM cho buổi demo
_TRANG_THAI_DOT: dict[tuple[int, str], str] = {}
_DONG_LUC: dict[tuple[int, str], str] = {}
_MO_LUC: dict[tuple[int, str], str] = {}
_HANG_CHO: dict[tuple[int, str], list[dict]] = {}
_LICH_SU_DIEM_DANH: dict[int, dict[int, dict]] = {}
_BO_DEM_QUET: dict[tuple[int, str], int] = {}
_NEXT_HANG_CHO_ID = 1

try:
    _FACE_CASCADE = cv2.CascadeClassifier(
        cv2.data.haarcascades + "haarcascade_frontalface_default.xml"
    )
    if _FACE_CASCADE.empty():
        _FACE_CASCADE = None
except Exception:
    _FACE_CASCADE = None


def reset_demo_state() -> None:
    """Đặt lại trạng thái RAM (phục vụ kiểm thử đơn vị độc lập)."""
    global _NEXT_HANG_CHO_ID
    with _LOCK:
        _TRANG_THAI_DOT.clear()
        _DONG_LUC.clear()
        _MO_LUC.clear()
        _HANG_CHO.clear()
        _LICH_SU_DIEM_DANH.clear()
        _BO_DEM_QUET.clear()
        _NEXT_HANG_CHO_ID = 1


def dang_nhap(email: str, password: str) -> None:
    """Khớp giao diện với api_client ở chế độ mock demo."""
    if not email.strip() or not password:
        raise ValueError("Vui lòng nhập email và mật khẩu.")


def dang_xuat() -> None:
    """Khớp giao diện với api_client ở chế độ mock demo."""


def _tim_lop_cua_ca(ca_hoc_id: int) -> int:
    for lop_id, ds_ca in _CA_HOC_THEO_LOP.items():
        if any(ca["id"] == ca_hoc_id for ca in ds_ca):
            return lop_id
    return 1


def _da_chot_ca_locked(ca_hoc_id: int) -> bool:
    return all(
        _TRANG_THAI_DOT.get((ca_hoc_id, loai)) == "dong"
        and (ca_hoc_id, loai) in _DONG_LUC
        for loai in ("dau_gio", "cuoi_gio")
    )


def _phat_hien_bbox_tu_frame(frame_base64: str) -> list[list[int]]:
    """Dùng Haar Cascade cục bộ để bám theo khuôn mặt thật trên webcam (nếu thấy)."""
    try:
        raw = base64.b64decode(frame_base64.split(",")[-1])
        arr = np.frombuffer(raw, np.uint8)
        img = cv2.imdecode(arr, cv2.IMREAD_COLOR)
        if img is None:
            return [[180, 90, 460, 390]]

        h, w = img.shape[:2]
        if _FACE_CASCADE is not None:
            gray = cv2.cvtColor(img, cv2.COLOR_BGR2GRAY)
            faces = _FACE_CASCADE.detectMultiScale(
                gray, scaleFactor=1.15, minNeighbors=5, minSize=(70, 70)
            )
            if len(faces) > 0:
                return [
                    [int(x), int(y), int(x + fw), int(y + fh)]
                    for (x, y, fw, fh) in faces
                ]
        return [[int(w * 0.30), int(h * 0.16), int(w * 0.70), int(h * 0.82)]]
    except Exception:
        return [[180, 90, 460, 390]]


def lay_danh_sach_lop() -> list:
    return list(_LOP_HOC)


def lay_danh_sach_ca(lop_id: int) -> list:
    with _LOCK:
        active = {key for key, state in _TRANG_THAI_DOT.items() if state == "mo"}
    return [
        {
            "id": ca["id"],
            "luot_dang_mo": [key for key in ("dau_gio", "cuoi_gio") if (ca["id"], key) in active],
            "ngay": ca["ngay"],
            "gio_bat_dau": ca["gio_bat_dau"],
            "gio_ket_thuc": ca["gio_ket_thuc"],
        }
        for ca in _CA_HOC_THEO_LOP.get(lop_id, [])
    ]


def lay_trang_thai_ca(ca_hoc_id: int) -> dict:
    with _LOCK:
        rounds = {}
        for loai in ("dau_gio", "cuoi_gio"):
            key = (ca_hoc_id, loai)
            rounds[loai] = dict(trang_thai=_TRANG_THAI_DOT.get(key, "chua_mo"),
                                mo_luc=_MO_LUC.get(key),
                                so_cho=sum(h["trang_thai"] == "cho_xac_nhan" for h in _HANG_CHO.get(key, [])))
        return dict(ca_hoc_id=ca_hoc_id, da_chot=_da_chot_ca_locked(ca_hoc_id), cac_dot=rounds)


def _kiem_tra_luot(key, mo_luc):
    if mo_luc is not None and mo_luc != _MO_LUC.get(key):
        raise ValueError("Lượt điểm danh đã thay đổi.")


def mo_dot_diem_danh(ca_hoc_id: int, loai: str, giang_vien_id: str | None = None, *, mo_luc=None) -> dict:
    with _LOCK:
        key = (ca_hoc_id, loai)
        if _da_chot_ca_locked(ca_hoc_id):
            raise RuntimeError("Ca học đã chốt đủ hai lượt.")
        if mo_luc is not None and mo_luc != _MO_LUC.get(key, ""):
            raise ValueError("Lượt điểm danh đã thay đổi.")
        if _TRANG_THAI_DOT.get(key) == "mo":
            raise RuntimeError("Đợt điểm danh đang mở.")
        _TRANG_THAI_DOT[key] = "mo"
        _MO_LUC[key] = datetime.now(timezone.utc).isoformat()
        _DONG_LUC.pop(key, None)
        _HANG_CHO.setdefault(key, [])
        _BO_DEM_QUET[key] = 0
        return {
            "id": ca_hoc_id * 10 + (1 if loai == "dau_gio" else 2),
            "ca_hoc_id": ca_hoc_id,
            "loai": loai,
            "trang_thai": "mo",
        }


def gui_ma_sv(ca_hoc_id: int, loai_dot: str, ma_sv: str, mo_luc=None) -> dict:
    global _NEXT_HANG_CHO_ID

    ma_chuan = ma_sv.strip()
    if not ma_chuan:
        raise ValueError("Vui lòng nhập mã sinh viên")

    with _LOCK:
        key = (ca_hoc_id, loai_dot)
        _kiem_tra_luot(key, mo_luc)
        if _TRANG_THAI_DOT.get(key) != "mo":
            raise ValueError("Lượt điểm danh chưa mở hoặc đã đóng")

        lop_id = _tim_lop_cua_ca(ca_hoc_id)
        ds_sv = _SINH_VIEN_THEO_LOP.get(lop_id, [])
        sv = next((item for item in ds_sv if item["ma_sv"].upper() == ma_chuan.upper()), None)
        if sv is None:
            raise ValueError("Không tìm thấy mã sinh viên trong lớp của ca học")

        hang_cho = _HANG_CHO.setdefault(key, [])
        if any(item["sinh_vien_id"] == sv["id"] for item in hang_cho):
            return {"ho_ten": sv["ho_ten"], "da_co_trong_hang_cho": True}

        hang_cho.append(
            {
                "hang_cho_id": _NEXT_HANG_CHO_ID,
                "sinh_vien_id": sv["id"],
                "ma_sv": sv["ma_sv"],
                "ho_ten": sv["ho_ten"],
                "queued_at": datetime.now(timezone.utc).isoformat(),
                "trang_thai": "cho_xac_nhan",
            }
        )
        _NEXT_HANG_CHO_ID += 1
        return {"ho_ten": sv["ho_ten"], "da_co_trong_hang_cho": False}


def goi_diem_danh(ca_hoc_id: int, frame_base64: str, loai_dot: str = "dau_gio", mo_luc=None) -> dict:
    global _NEXT_HANG_CHO_ID

    with _LOCK:
        key = (ca_hoc_id, loai_dot)
        _kiem_tra_luot(key, mo_luc)
        if _TRANG_THAI_DOT.get(key) != "mo":
            ten_dot = "đầu giờ" if loai_dot == "dau_gio" else "cuối giờ"
            raise RuntimeError(
                f"Đợt điểm danh {ten_dot} chưa mở — bấm 'Mở lượt điểm danh' để bắt đầu nhận diện."
            )

        bboxes = _phat_hien_bbox_tu_frame(frame_base64)
        lop_id = _tim_lop_cua_ca(ca_hoc_id)
        ds_sv = _SINH_VIEN_THEO_LOP.get(lop_id, [])
        hang_cho = _HANG_CHO.setdefault(key, [])
        da_trong_hang_cho = {item["sinh_vien_id"] for item in hang_cho}

        step = _BO_DEM_QUET.get(key, 0)
        _BO_DEM_QUET[key] = step + 1

        ket_qua = []
        for idx, bbox in enumerate(bboxes):
            chua_vao = [sv for sv in ds_sv if sv["id"] not in da_trong_hang_cho]

            # Sau khi quét đủ sinh viên lớp, mô phỏng 1 khung hình người lạ bị từ chối (khung đỏ)
            if not chua_vao and step % 3 == 0 and idx == 0:
                ket_qua.append(
                    {
                        "nhan_dien": False,
                        "ket_qua": "khong_du_giong",
                        "khoang_cach": 0.9412,
                        "bbox": bbox,
                    }
                )
                continue

            if chua_vao:
                sv = chua_vao[0]
                da_trong_hang_cho.add(sv["id"])
                hang_cho.append(
                    {
                        "hang_cho_id": _NEXT_HANG_CHO_ID,
                        "sinh_vien_id": sv["id"],
                        "ma_sv": sv["ma_sv"],
                        "ho_ten": sv["ho_ten"],
                        "queued_at": datetime.now(timezone.utc).isoformat(),
                        "trang_thai": "cho_xac_nhan",
                    }
                )
                _NEXT_HANG_CHO_ID += 1
                trang_thai_kq = "cho_giang_vien_xac_nhan"
            else:
                sv = ds_sv[(step + idx) % len(ds_sv)]
                trang_thai_kq = "da_vao_hang_cho"

            khoang_cach = round(0.082 + (sv["id"] % 5) * 0.014, 4)
            ket_qua.append(
                {
                    "nhan_dien": True,
                    "ket_qua": trang_thai_kq,
                    "sinh_vien_id": sv["id"],
                    "ho_ten": sv["ho_ten"],
                    "khoang_cach": khoang_cach,
                    "bbox": bbox,
                }
            )

        return {"so_mat_thay": len(bboxes), "ket_qua": ket_qua}


def lay_hang_cho_diem_danh(ca_hoc_id: int, loai: str) -> list:
    with _LOCK:
        return [dict(item) for item in _HANG_CHO.get((ca_hoc_id, loai), [])]


def xac_nhan_dot_diem_danh(ca_hoc_id: int, loai: str, mo_luc=None) -> dict:
    with _LOCK:
        key = (ca_hoc_id, loai)
        _kiem_tra_luot(key, mo_luc)
        if _TRANG_THAI_DOT.get(key) != "mo":
            raise RuntimeError("Đợt điểm danh chưa mở hoặc đã đóng.")

        hang_cho = _HANG_CHO.get(key, [])
        cho_xac_nhan = [item for item in hang_cho if item["trang_thai"] == "cho_xac_nhan"]
        now_str = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        lich_su_ca = _LICH_SU_DIEM_DANH.setdefault(ca_hoc_id, {})

        for item in cho_xac_nhan:
            item["trang_thai"] = "chap_nhan"
            sv_id = item["sinh_vien_id"]
            record = lich_su_ca.get(sv_id)
            if record is None:
                lich_su_ca[sv_id] = {
                    "ma_sv": item["ma_sv"],
                    "ho_ten": item["ho_ten"],
                    "dau_gio": loai == "dau_gio",
                    "cuoi_gio": loai == "cuoi_gio",
                    "trang_thai": "co_mat",
                    "thoi_gian": now_str,
                }
            else:
                if loai == "dau_gio":
                    record["dau_gio"] = True
                if loai == "cuoi_gio":
                    record["cuoi_gio"] = True
                record["thoi_gian"] = now_str

        _TRANG_THAI_DOT[key] = "dong"
        _DONG_LUC[key] = now_str

        # Khi chốt đủ cả 2 lượt: chỉ 1–1 tính co_mat; 1–0, 0–1, 0–0 tính vang (gồm SV chưa gửi mã).
        if _da_chot_ca_locked(ca_hoc_id):
            lop_id = _tim_lop_cua_ca(ca_hoc_id)
            for sv in _SINH_VIEN_THEO_LOP.get(lop_id, []):
                record = lich_su_ca.get(sv["id"])
                if record is None:
                    lich_su_ca[sv["id"]] = {
                        "ma_sv": sv["ma_sv"],
                        "ho_ten": sv["ho_ten"],
                        "dau_gio": False,
                        "cuoi_gio": False,
                        "trang_thai": "vang",
                        "thoi_gian": None,
                    }
                else:
                    record["trang_thai"] = (
                        "co_mat" if record["dau_gio"] and record["cuoi_gio"] else "vang"
                    )

        return {
            "ca_hoc_id": ca_hoc_id,
            "loai": loai,
            "xac_nhan": len(cho_xac_nhan),
            "trang_thai": "dong",
        }


def chuyen_can(lop_id: int) -> list:
    with _LOCK:
        ca_da_chot = [
            ca["id"]
            for ca in _CA_HOC_THEO_LOP.get(lop_id, [])
            if _da_chot_ca_locked(ca["id"])
        ]
        if not ca_da_chot:
            return []

        thong_ke: dict[int, dict] = {}
        for ca_id in ca_da_chot:
            for sv_id, rec in _LICH_SU_DIEM_DANH.get(ca_id, {}).items():
                entry = thong_ke.setdefault(
                    sv_id,
                    {
                        "ma_sv": rec["ma_sv"],
                        "ho_ten": rec["ho_ten"],
                        "tong": 0,
                        "co_mat": 0,
                        "tre": 0,
                        "vang": 0,
                    },
                )
                entry["tong"] += 1
                if rec["trang_thai"] in ("co_mat", "tre", "vang"):
                    entry[rec["trang_thai"]] += 1

        ket_qua = []
        for entry in sorted(thong_ke.values(), key=lambda x: x["ma_sv"]):
            tong = entry["tong"]
            vang = entry["vang"]
            ket_qua.append(
                {
                    **entry,
                    "ty_le": round(100 * (tong - vang) / tong, 2),
                }
            )
        return ket_qua


def lay_ket_qua_diem_danh(ca_hoc_id: int) -> dict:
    with _LOCK:
        chot = _da_chot_ca_locked(ca_hoc_id)
        lich_su_ca = _LICH_SU_DIEM_DANH.get(ca_hoc_id, {})
        danh_sach = []
        for record in lich_su_ca.values():
            dau_gio = bool(record.get("dau_gio"))
            cuoi_gio = bool(record.get("cuoi_gio"))
            trang_thai = (
                record["trang_thai"]
                if chot or not (dau_gio or cuoi_gio)
                else "cho_chot"
            )
            danh_sach.append(
                {
                    "ma_sv": record["ma_sv"],
                    "ho_ten": record["ho_ten"],
                    "trang_thai": trang_thai,
                    "thoi_gian": record.get("thoi_gian"),
                    "dau_gio": dau_gio,
                    "cuoi_gio": cuoi_gio,
                }
            )
        return {
            "ca_hoc_id": ca_hoc_id,
            "da_chot": chot,
            "so_luong": len(danh_sach),
            "danh_sach": danh_sach,
        }


def tai_cache_offline(lop_id: int, ten_lop: str = "") -> dict:
    """Trả dữ liệu cache giả lập (ca học + vector 512-D đơn vị) cho demo chế độ ngoại tuyến."""
    lop_name = ten_lop or next((l["ten_lop"] for l in _LOP_HOC if l["id"] == lop_id), f"Lớp {lop_id}")
    sessions = [
        {
            "ca_hoc_id": str(ca["id"]),
            "lop_id": str(lop_id),
            "ten_lop": lop_name,
            "ngay": ca["ngay"],
            "gio_bat_dau": ca["gio_bat_dau"],
            "gio_ket_thuc": ca.get("gio_ket_thuc"),
        }
        for ca in _CA_HOC_THEO_LOP.get(lop_id, [])
    ]
    students = []
    for idx, sv in enumerate(_SINH_VIEN_THEO_LOP.get(lop_id, [])):
        vec = np.zeros(512, dtype=np.float32)
        vec[idx % 512] = 1.0
        students.append(
            {
                "sinh_vien_id": str(sv["id"]),
                "ma_sv": sv["ma_sv"],
                "ho_ten": sv["ho_ten"],
                "embedding": vec.tolist(),
                "vector_version": "insightface_buffalo_l_v1",
            }
        )
    return {
        "sessions": sessions,
        "students": students,
        "has_vectors": bool(students),
        "note": f"Đã tải cache demo: {len(sessions)} ca học và {len(students)} mẫu SV mã hóa vào SQLite.",
    }
