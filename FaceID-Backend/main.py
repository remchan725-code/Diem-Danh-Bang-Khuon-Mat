from contextlib import asynccontextmanager, closing, contextmanager
import base64
import hashlib
import json
import os
import uuid
from threading import BoundedSemaphore
import numpy as np
from fastapi import FastAPI, UploadFile, File, Form, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel, Field
from typing import Literal
import psycopg2
from psycopg2 import errors as pg_errors
#Cần import thư viện psycopg2 và module errors để phân loại lỗi PostgreSQL cụ thể
 
import ai_core_client
from biometrics import KeyRing, nearest
from fastapi import Depends
from fastapi.responses import JSONResponse
from teacher_auth import Reviewer, current_reviewer
from db import (MAX_REQUESTS, close_scan_pool, cooling_down, database_deadlines,
                get_connection, scan_connection)
from teacher_auth import AdminDep, StudentDep, TeacherDep
from liveness import HeadChallenge, pad_threshold, passes_pad
 
@asynccontextmanager
async def lifespan(app):
    with database_deadlines():
        try:
            yield
        finally:
            close_scan_pool()


app = FastAPI(title="He thong diem danh - Backend API", lifespan=lifespan)


class DatabaseAdmission:
    """Reject excess work before reading frames or occupying worker threads."""
    def __init__(self, app):
        self.app = app
        self.slots = BoundedSemaphore(MAX_REQUESTS)

    async def __call__(self, scope, receive, send):
        if (scope["type"] != "http" or scope["method"] == "OPTIONS"
                or not scope["path"].startswith("/api/v1/")):
            return await self.app(scope, receive, send)
        if cooling_down() or not self.slots.acquire(blocking=False):
            response = JSONResponse({"detail": "Hệ thống đang bận. Vui lòng thử lại sau."},
                                    status_code=503, headers={"Retry-After": "2"})
            return await response(scope, receive, send)
        try:
            await self.app(scope, receive, send)
        finally:
            self.slots.release()


app.add_middleware(DatabaseAdmission)


@app.exception_handler(psycopg2.InterfaceError)
@app.exception_handler(psycopg2.OperationalError)
async def database_unavailable(request, exc):
    # No retry hint here: an interrupted write may already have committed.
    return JSONResponse({"detail": "Dịch vụ dữ liệu tạm thời gián đoạn. Hãy kiểm tra lại trạng thái."},
                        status_code=503)


@app.exception_handler(ai_core_client.InferenceBusy)
async def inference_busy(request, exc):
    return JSONResponse({"detail": str(exc)}, status_code=503, headers={"Retry-After": "1"})

_default_origins = "http://localhost:3000,http://127.0.0.1:3000,http://localhost:4173,http://127.0.0.1:4173"
_raw_origins = os.getenv("CORS_ALLOWED_ORIGINS", _default_origins)
if os.getenv("FRONTEND_ORIGIN"):
    _raw_origins = f"{_raw_origins},{os.getenv('FRONTEND_ORIGIN')}"
ALLOWED_ORIGINS = list(dict.fromkeys(
    origin.strip().rstrip("/") for origin in _raw_origins.split(",") if origin.strip()
))

app.add_middleware(
    CORSMiddleware,
    allow_origins=ALLOWED_ORIGINS,
    allow_origin_regex=os.getenv("CORS_ALLOW_ORIGIN_REGEX") or None,
    allow_credentials=True,
    allow_methods=["GET", "POST", "PUT", "DELETE", "OPTIONS"],
    allow_headers=["Authorization", "Content-Type", "X-FaceID-Platform"],
)
 
 
# Cosine distance càng nhỏ càng giống (0 = giống hệt, 2 = đối lập hoàn toàn).
# Ngưỡng 0.4 là điểm khởi đầu hợp lý cho embedding ArcFace — CẦN tinh chỉnh lại
# bằng thực nghiệm ở Giai đoạn 5 (kiểm thử) với dữ liệu khuôn mặt thật.
NGUONG_KHOP = 0.4
_mode = os.getenv("FACE_LIVENESS", "off")
if _mode not in ("off", "head_turn", "passive", "hybrid"):
    raise ValueError("FACE_LIVENESS must be off, head_turn, passive or hybrid")
head_challenge = HeadChallenge() if _mode in ("head_turn", "hybrid") else None
PAD_THRESHOLD = pad_threshold() if _mode in ("passive", "hybrid") else None
MODEL_VERSION = "insightface_buffalo_l_v1"

ANH_XA_KET_QUA = {
    "thanh_cong": "chap_nhan",
    "da_diem_danh_roi": "chap_nhan",         # vẫn là nhận diện đúng, chỉ là ghi trùng
    "khong_du_giong": "tu_choi",
    "khong_ro_danh_tinh": "tu_choi",
    "anh_mo": "tu_choi",
    "anh_loi": "tu_choi",
    "khong_dat_pad": "tu_choi",
    "khong_tim_thay_ung_vien": "khong_xac_dinh",
    "loi_tham_chieu_db": "khong_xac_dinh",   # lỗi hệ thống, không tính là 1 quyết định nhận diện thật
    "cho_xac_nhan": "khong_xac_dinh",
}
class DiemDanhRequest(BaseModel):
    mo_luc: str | None = None
    ca_hoc_id: int
    frame_base64: str
    device_id: str | None = Field(default=None, min_length=1, max_length=128)
    loai_dot: Literal["dau_gio", "cuoi_gio"] = "dau_gio"
 
def _ghi_nhat_ky_quan_tri(
    cur,
    actor_uid: str,
    hanh_dong: str,
    doi_tuong: str,
    doi_tuong_id: str,
    thong_tin: dict | None = None,
    ly_do: str | None = None,
):
    cur.execute(
        """
        INSERT INTO NhatKyQuanTri
            (nguoi_thuc_hien, hanh_dong, doi_tuong, doi_tuong_id, ly_do, thong_tin_thay_doi)
        VALUES (%s, %s, %s, %s, %s, %s::jsonb)
        """,
        (
            actor_uid,
            hanh_dong,
            doi_tuong,
            doi_tuong_id,
            ly_do,
            json.dumps(thong_tin, ensure_ascii=False) if thong_tin is not None else None,
        ),
    )


@app.post("/api/v1/dang-ky-sinh-vien")
async def dang_ky_sinh_vien(
    admin: AdminDep,
    ma_sv: str = Form(...),
    ho_ten: str = Form(...),
    lop_id: int = Form(...),
    khoa: str | None = Form(None),
    anh: list[UploadFile] = File(...),
):
    ma_sv_clean = ma_sv.strip()
    ho_ten_clean = ho_ten.strip()
    khoa_clean = khoa.strip() if khoa and khoa.strip() else None
    if (
        not ma_sv_clean
        or len(ma_sv_clean) > 50
        or any(ch.isspace() for ch in ma_sv_clean)
        or not ho_ten_clean
        or len(ho_ten_clean) > 150
        or (khoa_clean is not None and len(khoa_clean) > 50)
    ):
        raise HTTPException(400, "Mã sinh viên, họ tên hoặc khóa không hợp lệ")

    vector, vector_khuon_mat_ma_hoa, confidence, _ = await tao_template_tu_anh(anh)
    conn = get_connection()
    try:
        cur = conn.cursor()
        admin.require_active(cur)
        cur.execute(
            """
            INSERT INTO SinhVien
                (ma_sv, ho_ten, lop_id, khoa, vector_khuon_mat,
                 vector_version, vector_updated_at)
            VALUES (%s, %s, %s, %s, %s, %s, CURRENT_TIMESTAMP)
            RETURNING id
            """,
            (
                ma_sv_clean,
                ho_ten_clean,
                lop_id,
                khoa_clean,
                vector_khuon_mat_ma_hoa,
                MODEL_VERSION,
            ),
        )
        sinh_vien_id = cur.fetchone()[0]
        cur.execute(
            """
            INSERT INTO LopHoc_SinhVien (lop_id, sinh_vien_id)
            VALUES (%s, %s)
            ON CONFLICT (lop_id, sinh_vien_id) DO NOTHING
            """,
            (lop_id, sinh_vien_id),
        )
        _ghi_nhat_ky_quan_tri(
            cur,
            admin.uid,
            "THEM_SV_KHUON_MAT",
            "SinhVien",
            str(sinh_vien_id),
            {"ma_sv": ma_sv_clean, "lop_id": lop_id, "so_anh": len(anh)},
        )
        conn.commit()
    except pg_errors.UniqueViolation:
        conn.rollback()
        raise HTTPException(409, f"Mã sinh viên '{ma_sv_clean}' đã tồn tại trong hệ thống")
    except pg_errors.ForeignKeyViolation:
        conn.rollback()
        raise HTTPException(404, f"Không tìm thấy lớp học id={lop_id}")
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()

    return {"id": sinh_vien_id, "ma_sv": ma_sv_clean, "so_anh": len(anh), "confidence_trung_binh": confidence}


def _tao_anh_xem_truoc_base64(raw_bytes: bytes, max_side: int = 240) -> str | None:
    """Tạo ảnh thu nhỏ JPEG (<=240px) tạm thời để Admin/GV đối chiếu khi duyệt; xóa ngay khi duyệt/từ chối."""
    try:
        import cv2

        arr = np.frombuffer(raw_bytes, np.uint8)
        img = cv2.imdecode(arr, cv2.IMREAD_COLOR)
        if img is None:
            return None
        h, w = img.shape[:2]
        scale = min(1.0, max_side / max(h, w))
        if scale < 1.0:
            img = cv2.resize(img, (max(1, int(w * scale)), max(1, int(h * scale))))
        ok, encoded = cv2.imencode(".jpg", img, [int(cv2.IMWRITE_JPEG_QUALITY), 70])
        if not ok:
            return None
        return "data:image/jpeg;base64," + base64.b64encode(encoded.tobytes()).decode("ascii")
    except Exception:
        return None


async def tao_template_tu_anh(anh: list[UploadFile]) -> tuple[np.ndarray, bytes, float, bytes]:
    if len(anh) < 1 or len(anh) > 5:
        raise HTTPException(400, "Cần tải lên từ 1 đến 5 ảnh khuôn mặt")
    vectors, confidences = [], []
    first_raw: bytes = b""
    for image in anh:
        raw = await image.read()
        if not raw:
            raise HTTPException(400, f"Ảnh {image.filename or ''} bị rỗng")
        if not first_raw:
            first_raw = raw
        result = ai_core_client.register_face(raw)
        if result.get("error_code") in ("anh_mo", "anh_loi"):
            raise HTTPException(400, result.get("message") or "Ảnh chưa rõ")
        if result["face_count"] != 1 or not result["vector"]:
            raise HTTPException(400, f"Ảnh {image.filename or ''} phải có đúng một khuôn mặt")
        if result["confidence"] < 0.9:
            raise HTTPException(400, f"Ảnh {image.filename or ''} không đủ rõ, vui lòng chụp lại")
        vectors.append(np.asarray(result["vector"], dtype=np.float32))
        confidences.append(float(result["confidence"]))
    vector = np.mean(vectors, axis=0)
    norm = np.linalg.norm(vector)
    if not np.isfinite(norm) or norm == 0:
        raise HTTPException(400, "Không thể tạo template khuôn mặt từ các ảnh đã gửi")
    vector = (vector / norm).astype(np.float32)
    try:
        encrypted = KeyRing().seal(vector)
    except ValueError:
        raise HTTPException(503, "Không thể bảo vệ mẫu khuôn mặt") from None
    return vector, encrypted, float(np.mean(confidences)), first_raw


@app.get("/api/v1/yeu-cau-khuon-mat")
def review_photo(review: int, reviewer: Reviewer = Depends(current_reviewer)):
    with closing(get_connection()) as conn, conn, conn.cursor() as cur:
        reviewer.check_session(cur)
        cur.execute("""
            SELECT r.sinh_vien_id,r.anh_xem_truoc_base64,r.vector_khuon_mat_tam
            FROM YeuCauDangKyKhuonMat r JOIN NguoiDungHeThong u ON u.user_id=%s
            WHERE r.id=%s AND r.trang_thai='cho_duyet' AND r.tao_luc>now()-interval '14 days'
              AND u.is_active AND (u.vai_tro='dev_admin' OR (u.vai_tro='giang_vien' AND EXISTS (
                SELECT FROM PhanCongGiangVien p JOIN LopHoc_SinhVien ls USING(lop_id)
                WHERE p.giang_vien_id=u.user_id AND ls.sinh_vien_id=r.sinh_vien_id)))
            FOR SHARE OF r
        """, (reviewer.uid, review))
        row = cur.fetchone()
        if not row:
            raise HTTPException(403, "Không thể xem yêu cầu")
        try:
            ring = KeyRing()
            ring.open(row[2])
            image = ring.read_preview(row[1], row[0], row[2])
        except ValueError:
            raise HTTPException(503, "Không thể mở ảnh đối chiếu") from None
        _ghi_nhat_ky_quan_tri(cur, reviewer.uid, "XEM_ANH_DOI_CHIEU", "YeuCauDangKyKhuonMat", str(review))
        return JSONResponse({"image": image}, headers={"Cache-Control": "private, no-store"})


@app.post("/api/v1/yeu-cau-khuon-mat")
async def nop_yeu_cau_khuon_mat(
    student: StudentDep,
    sinh_vien_id: int = Form(...),
    ghi_chu: str | None = Form(None),
    anh: list[UploadFile] = File(...),
):
    """Sinh viên tự nộp 1-5 ảnh mẫu khuôn mặt vào hàng chờ duyệt (chưa kích hoạt điểm danh ngay)."""
    if sinh_vien_id != student.sinh_vien_id:
        raise HTTPException(403, "Bạn chỉ được nộp mẫu khuôn mặt cho hồ sơ của chính mình")

    vector, encrypted, confidence, first_raw = await tao_template_tu_anh(anh)
    conn = get_connection()
    try:
        cur = conn.cursor()
        sv = student.require_own_profile(cur, sinh_vien_id)
        if sv[2] and len((ghi_chu or "").strip()) < 5:
            raise HTTPException(400, "Cần ghi lý do cập nhật mẫu ít nhất 5 ký tự")
        try:
            preview_b64 = KeyRing().preview(_tao_anh_xem_truoc_base64(first_raw), sinh_vien_id, encrypted)
        except ValueError:
            raise HTTPException(400, "Không thể tạo ảnh đối chiếu") from None
        cur.execute(
            """
            INSERT INTO YeuCauDangKyKhuonMat
                (sinh_vien_id, vector_khuon_mat_tam, vector_version,
                 so_anh, confidence_trung_binh, anh_xem_truoc_base64, ghi_chu_sinh_vien, trang_thai)
            VALUES (%s, %s, %s, %s, %s, %s, %s, 'cho_duyet')
            RETURNING id, tao_luc
            """,
            (
                sinh_vien_id,
                encrypted,
                MODEL_VERSION,
                len(anh),
                round(confidence, 4),
                preview_b64,
                ghi_chu.strip() if ghi_chu and ghi_chu.strip() else None,
            ),
        )
        req_id, tao_luc = cur.fetchone()
        conn.commit()
    except pg_errors.UniqueViolation:
        conn.rollback()
        raise HTTPException(
            409,
            "Bạn đang có một yêu cầu đăng ký khuôn mặt chờ duyệt. Vui lòng đợi Quản trị viên hoặc Giảng viên xử lý.",
        )
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()

    return {
        "id": req_id,
        "sinh_vien_id": sinh_vien_id,
        "ma_sv": sv[1],
        "so_anh": len(anh),
        "confidence_trung_binh": round(confidence, 4),
        "trang_thai": "cho_duyet",
        "tao_luc": tao_luc.isoformat(),
    }


@app.get("/api/v1/sinh-vien/tra-cuu/{ma_sv}")
def tra_cuu_lop_va_ca_theo_ma_sv(ma_sv: str, teacher: TeacherDep):
    """Gọi 1 mã sinh viên -> trả về hồ sơ, danh sách lớp học phần (LopHoc_SinhVien) và ca học."""
    conn = get_connection()
    try:
        cur = conn.cursor()
        teacher.check_session(cur)
        cur.execute(
            """
            SELECT id, ma_sv, ho_ten, lop_id, khoa,
                   (vector_tho IS NOT NULL OR vector_khuon_mat IS NOT NULL) AS co_vector
            FROM SinhVien
            WHERE upper(ma_sv) = upper(%s)
            """,
            (ma_sv.strip(),),
        )
        sv = cur.fetchone()
        if sv is None:
            raise HTTPException(404, f"Không tìm thấy sinh viên có mã '{ma_sv.strip()}'")
        sv_id = sv[0]

        cur.execute(
            """
            SELECT DISTINCT l.id, l.ten_lop
            FROM LopHoc l
            LEFT JOIN LopHoc_SinhVien ls ON ls.lop_id = l.id AND ls.sinh_vien_id = %s
            WHERE (ls.sinh_vien_id IS NOT NULL OR l.id = %s) AND l.id = ANY(%s)
            ORDER BY l.ten_lop
            """,
            (sv_id, sv[3], list(teacher.classes)),
        )
        cac_lop = [{"id": r[0], "ten_lop": r[1]} for r in cur.fetchall()]
        lop_ids = [lop["id"] for lop in cac_lop]

        if not lop_ids:
            raise HTTPException(404, f"Không tìm thấy sinh viên có mã '{ma_sv.strip()}'")
        cac_ca = []
        if lop_ids:
            cur.execute(
                """
                SELECT c.id, c.lop_id, l.ten_lop, c.ngay, c.gio_bat_dau, c.gio_ket_thuc,
                       c.phong_hoc, c.hinh_thuc,
                       EXISTS (
                           SELECT 1 FROM DotDiemDanh d
                           WHERE d.ca_hoc_id = c.id AND d.trang_thai = 'mo'
                       ) AS dang_mo_diem_danh
                FROM CaHoc c
                JOIN LopHoc l ON l.id = c.lop_id
                WHERE c.lop_id = ANY(%s)
                ORDER BY c.ngay DESC, c.gio_bat_dau DESC
                LIMIT 30
                """,
                (lop_ids,),
            )
            cac_ca = [
                {
                    "ca_hoc_id": r[0],
                    "lop_id": r[1],
                    "ten_lop": r[2],
                    "ngay": str(r[3]),
                    "gio_bat_dau": str(r[4]),
                    "gio_ket_thuc": str(r[5]) if r[5] else None,
                    "phong_hoc": r[6],
                    "hinh_thuc": r[7],
                    "dang_mo_diem_danh": bool(r[8]),
                }
                for r in cur.fetchall()
            ]
        return {
            "sinh_vien": {
                "id": sv_id,
                "ma_sv": sv[1],
                "ho_ten": sv[2],
                "lop_hanh_chinh_id": sv[3] if sv[3] in lop_ids else None,
                "khoa": sv[4],
                "co_vector_khuon_mat": bool(sv[5]),
            },
            "cac_lop": cac_lop,
            "cac_ca_hoc": cac_ca,
        }
    finally:
        conn.close()


@app.put("/api/v1/sinh-vien/{sinh_vien_id}/khuon-mat")
async def cap_nhat_khuon_mat(
    sinh_vien_id: int,
    admin: AdminDep,
    anh: list[UploadFile] = File(...),
):
    vector, encrypted, confidence, _ = await tao_template_tu_anh(anh)
    conn = get_connection()
    try:
        cur = conn.cursor()
        admin.require_active(cur)
        cur.execute(
            """UPDATE SinhVien
               SET vector_tho = NULL, vector_khuon_mat = %s,
                   vector_version = %s, vector_updated_at = CURRENT_TIMESTAMP
               WHERE id = %s RETURNING id""",
            (encrypted, MODEL_VERSION, sinh_vien_id),
        )
        if cur.fetchone() is None:
            raise HTTPException(404, "Không tìm thấy sinh viên")
        _ghi_nhat_ky_quan_tri(
            cur,
            admin.uid,
            "CAP_NHAT_KHUON_MAT",
            "SinhVien",
            str(sinh_vien_id),
            {"so_anh": len(anh), "vector_version": MODEL_VERSION},
        )
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()
    return {"id": sinh_vien_id, "so_anh": len(anh), "confidence_trung_binh": confidence}


@app.delete("/api/v1/sinh-vien/{sinh_vien_id}", status_code=204)
def xoa_sinh_vien(sinh_vien_id: int, admin: AdminDep):
    conn = get_connection()
    try:
        cur = conn.cursor()
        admin.require_active(cur)
        cur.execute(
            """SELECT id, ma_sv, lop_id, user_id,
                      (vector_tho IS NOT NULL OR vector_khuon_mat IS NOT NULL) AS co_vector
               FROM SinhVien WHERE id = %s FOR UPDATE""",
            (sinh_vien_id,),
        )
        row = cur.fetchone()
        if row is None:
            raise HTTPException(404, "Không tìm thấy sinh viên")
        _, ma_sv, primary_lop_id, user_id, co_vector = row
        if user_id is not None or co_vector:
            raise HTTPException(
                409,
                "Sinh viên đã liên kết tài khoản hoặc có dữ liệu khuôn mặt; không thể xóa vật lý",
            )
        cur.execute(
            """SELECT EXISTS (
                   SELECT 1 FROM YeuCauDangKyKhuonMat WHERE sinh_vien_id = %s
                   UNION ALL
                   SELECT 1 FROM LopHoc_SinhVien WHERE sinh_vien_id = %s AND lop_id <> %s
                   UNION ALL
                   SELECT 1 FROM HangChoDiemDanh WHERE sinh_vien_id = %s
                   UNION ALL
                   SELECT 1 FROM LichSuDiemDanh WHERE sinh_vien_id = %s
                   UNION ALL
                   SELECT 1 FROM NhatKyXacThuc WHERE sinh_vien_id = %s
               )""",
            (sinh_vien_id, sinh_vien_id, primary_lop_id, sinh_vien_id, sinh_vien_id, sinh_vien_id),
        )
        if cur.fetchone()[0]:
            raise HTTPException(
                409,
                "Sinh viên đã có lớp học phần bổ sung, yêu cầu khuôn mặt hoặc dữ liệu điểm danh/xác thực; không thể xóa vật lý",
            )
        cur.execute("DELETE FROM SinhVien WHERE id = %s", (sinh_vien_id,))
        _ghi_nhat_ky_quan_tri(
            cur,
            admin.uid,
            "XOA_SV",
            "SinhVien",
            str(sinh_vien_id),
            {"ma_sv": ma_sv, "lop_truoc": primary_lop_id},
        )
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()
 
def ghi_audit_log(cur, ca_hoc_id, sinh_vien_id, ket_qua_goc, khoang_cach, ly_do=None, *, diem_song=None):
    ket_qua_chuan = ANH_XA_KET_QUA[ket_qua_goc]
    if ket_qua_chuan == "tu_choi" and (ly_do is None or not str(ly_do).strip()):
        ly_do = ket_qua_goc
    diem = round(1 - khoang_cach / 2, 4) if khoang_cach is not None else None
    cur.execute(
        """
        INSERT INTO NhatKyXacThuc
            (ca_hoc_id, sinh_vien_id, ket_qua, ly_do_tu_choi,
             diem_khuon_mat, diem_song, model_version, request_id)
        VALUES (%s, %s, %s, %s, %s, %s, %s, %s)
        """,
        (ca_hoc_id, sinh_vien_id, ket_qua_chuan, ly_do,
         diem, diem_song, MODEL_VERSION, str(uuid.uuid4())),
    )
class DiemDanhMaSVRequest(BaseModel):
    mo_luc: str | None = None
    ca_hoc_id: int
    loai_dot: Literal["dau_gio", "cuoi_gio"]
    ma_sv: str


@app.post("/api/v1/diem-danh/ma-sv")
def diem_danh_ma_sv(payload: DiemDanhMaSVRequest, teacher: TeacherDep):
    ma_sv = payload.ma_sv.strip()
    if not ma_sv:
        raise HTTPException(422, "Vui lòng nhập mã sinh viên")
    conn = get_connection()
    try:
        with conn, conn.cursor() as cur:
            teacher.require_session(cur, payload.ca_hoc_id)
            cur.execute(
                """SELECT d.id, c.lop_id, d.mo_luc FROM DotDiemDanh d
                   JOIN CaHoc c ON c.id = d.ca_hoc_id
                   WHERE d.ca_hoc_id = %s AND d.loai = %s AND d.trang_thai = 'mo'
                   FOR SHARE OF d""", (payload.ca_hoc_id, payload.loai_dot))
            dot = cur.fetchone()
            if not dot:
                raise HTTPException(409, "Lượt điểm danh chưa mở hoặc đã đóng")
            dot_id, lop_id, opened = dot
            _kiem_tra_luot(payload.mo_luc, opened)
            cur.execute(
                """SELECT s.id, s.ho_ten FROM SinhVien s WHERE upper(s.ma_sv) = upper(%s)
                   AND (s.lop_id = %s OR EXISTS (SELECT 1 FROM LopHoc_SinhVien ls
                       WHERE ls.lop_id = %s AND ls.sinh_vien_id = s.id))""",
                (ma_sv, lop_id, lop_id))
            matches = cur.fetchall()
            if not matches:
                raise HTTPException(404, "Không tìm thấy mã sinh viên trong lớp của ca học")
            if len(matches) > 1:
                raise HTTPException(409, "Mã sinh viên không duy nhất khi bỏ qua chữ hoa/thường")
            sv_id, ho_ten = matches[0]
            cur.execute(
                """INSERT INTO HangChoDiemDanh (dot_diem_danh_id, sinh_vien_id, request_id)
                   VALUES (%s, %s, %s) ON CONFLICT (dot_diem_danh_id, sinh_vien_id)
                   DO NOTHING RETURNING id""", (dot_id, sv_id, str(uuid.uuid4())))
            return {"ho_ten": ho_ten, "da_co_trong_hang_cho": cur.fetchone() is None}
    finally:
        conn.close()


class PhucHoiRequest(DiemDanhMaSVRequest):
    request_id: uuid.UUID
    sinh_vien_id: int
    mo_luc: str
    chi_kiem_tra: bool


@app.post("/api/v1/diem-danh/phuc-hoi")
def dong_bo_phuc_hoi(payload: PhucHoiRequest, teacher: TeacherDep):
    """A receipt is valid only for this request, class session, round and student."""
    request_id = str(payload.request_id)
    with _round_connection() as conn, conn.cursor() as cur:
        teacher.require_session(cur, payload.ca_hoc_id)
        cur.execute("""SELECT d.id, d.trang_thai, d.mo_luc, c.lop_id
                       FROM DotDiemDanh d JOIN CaHoc c ON c.id=d.ca_hoc_id
                       WHERE d.ca_hoc_id=%s AND d.loai=%s FOR SHARE OF d""",
                    (payload.ca_hoc_id, payload.loai_dot))
        dot = cur.fetchone()
        if not dot:
            raise HTTPException(409, "Không tìm thấy lượt đã phục hồi.")
        dot_id, state, opened, lop_id = dot
        cur.execute("""SELECT s.id FROM SinhVien s WHERE upper(s.ma_sv)=upper(%s)
                       AND (s.lop_id=%s OR EXISTS (SELECT FROM LopHoc_SinhVien ls
                           WHERE ls.lop_id=%s AND ls.sinh_vien_id=s.id)) FOR SHARE OF s""",
                    (payload.ma_sv.strip(), lop_id, lop_id))
        if cur.fetchall() != [(payload.sinh_vien_id,)]:
            raise HTTPException(409, "Không xác minh được sinh viên trong lớp.")
        key = (dot_id, payload.sinh_vien_id, request_id)

        def receipt():
            cur.execute("""SELECT request_id::text, trang_thai FROM HangChoDiemDanh
                           WHERE dot_diem_danh_id=%s AND sinh_vien_id=%s""", key[:2])
            row = cur.fetchone()
            if not row:
                return False
            if row[0] != request_id or row[1] not in ("cho_xac_nhan", "chap_nhan"):
                raise HTTPException(409, "Đã có bản ghi khác hoặc bản ghi bị từ chối. Cần đối soát.")
            return True

        result = dict(request_id=request_id, ca_hoc_id=payload.ca_hoc_id,
                      loai_dot=payload.loai_dot, sinh_vien_id=payload.sinh_vien_id)
        # A previous COMMIT may have succeeded even if the round has since closed.
        if receipt():
            return dict(result, trang_thai="da_nhan")
        if state != "mo":
            raise HTTPException(409, "Lượt đã đóng. Giữ bản ghi để đối soát.")
        _kiem_tra_luot(payload.mo_luc, opened)
        cur.execute("""SELECT CASE WHEN %s='dau_gio' THEN dau_gio ELSE cuoi_gio END
                       FROM LichSuDiemDanh WHERE ca_hoc_id=%s AND sinh_vien_id=%s""",
                    (payload.loai_dot, payload.ca_hoc_id, payload.sinh_vien_id))
        if any(recorded for recorded, in cur.fetchall()):
            raise HTTPException(409, "Sinh viên đã có lịch sử trong lượt này.")
        if payload.chi_kiem_tra:
            return dict(result, trang_thai="chua_nhan")
        cur.execute("""INSERT INTO HangChoDiemDanh (dot_diem_danh_id, sinh_vien_id, request_id)
                       VALUES (%s,%s,%s) ON CONFLICT DO NOTHING RETURNING id""", key)
        inserted = cur.fetchone() is not None
        if not inserted and not receipt():
            raise HTTPException(409, "Mã yêu cầu không khớp. Cần đối soát.")
        conn.commit()
        return dict(result, trang_thai="da_them" if inserted else "da_nhan")


def _kiem_tra_luot(expected, opened):
    version = opened.isoformat() if opened else None
    if expected is not None and expected != version:
        raise HTTPException(409, "Lượt điểm danh đã thay đổi. Hãy kiểm tra lại trước khi tiếp tục.")
    return version


def _luot_dang_mo(cur, payload):
    cur.execute(
        "SELECT id, mo_luc FROM DotDiemDanh WHERE ca_hoc_id = %s AND loai = %s AND trang_thai = 'mo' FOR SHARE",
        (payload.ca_hoc_id, payload.loai_dot),
    )
    dot = cur.fetchone()
    if not dot:
        raise HTTPException(409, "Lượt điểm danh chưa mở hoặc đã đóng")
    return dot[0], _kiem_tra_luot(payload.mo_luc, dot[1])


@app.post("/api/v1/diem-danh")
def diem_danh(payload: DiemDanhRequest, teacher: TeacherDep):
    # Từ chối trước khi gửi ảnh và kiểm tra lại nếu ca đổi lớp trong lúc AI chạy.
    try:
        with scan_connection(get_connection) as check, check.cursor() as cur:
            teacher.require_session(cur, payload.ca_hoc_id)
            # Pin even legacy requests to the opening seen before inference.
            _, payload.mo_luc = _luot_dang_mo(cur, payload)
    except psycopg2.OperationalError:
        raise HTTPException(503, "Database khong san sang") from None
    # A client session separates concurrent cameras, never grants permission.
    challenge_key = (teacher.uid, payload.ca_hoc_id, payload.loai_dot, payload.device_id, teacher.session)
    keep_challenge = False
    try:
        result = _scan_frame(payload, teacher, challenge_key)
        rows = result["ket_qua"]
        keep_challenge = len(rows) == 1 and rows[0]["ket_qua"] == "kiem_tra_song"
        return result
    finally:
        # Lost face, rejected frame or service error interrupts the sequence.
        if head_challenge and not keep_challenge:
            head_challenge.reset(challenge_key)


def _scan_frame(payload, teacher, challenge_key):
    try:
        if PAD_THRESHOLD is None:
            faces = ai_core_client.process_frame(payload.frame_base64)
        else:
            faces = ai_core_client.process_frame(payload.frame_base64, check_passive=True)
            for face in faces:
                if not face.get("error_code") and not passes_pad(face.get("pad_real"), PAD_THRESHOLD):
                    face.update(error_code="khong_dat_pad",
                                message="Chưa xác nhận được người thật. Vui lòng thử lại trực tiếp.")
    except ValueError:
        # AI trả về lỗi dữ liệu ảnh (base64 hỏng, format sai)
        raise HTTPException(status_code=400, detail="Ảnh không hợp lệ") from None
    except ai_core_client.InferenceBusy:
        raise
    except RuntimeError:
        # AI model chưa load, GPU lỗi, timeout...
        raise HTTPException(status_code=503, detail="AI service lỗi") from None
    except Exception:
        raise HTTPException(status_code=500, detail="Lỗi không xác định từ AI") from None
    if not faces:
        return {"so_mat_thay": 0, "ket_qua": []}
    try:
        with scan_connection(get_connection) as conn:
            return _record_faces(conn, payload, teacher, challenge_key, faces)
    except psycopg2.OperationalError:
        raise HTTPException(503, "Database khong san sang") from None


def _record_faces(conn, payload, teacher, challenge_key, faces):
    ket_qua = []
    try:
        cur = conn.cursor()
        teacher.require_session(cur, payload.ca_hoc_id)

        dot_diem_danh_id, opened = _luot_dang_mo(cur, payload)

        if head_challenge and len(faces) != 1:
            return {"so_mat_thay": len(faces), "ket_qua": [
                {"nhan_dien": False, "ket_qua": "nhieu_mat", "bbox": f["bbox"],
                 "message": "Mỗi lần chỉ một người đứng trước camera."} for f in faces]}

        # Thu thập tất cả vector của các khuôn mặt
        all_vectors = [np.array(face["vector"], dtype=np.float32) for face in faces
                       if not face.get("error_code")]

        match_map = {}
        if all_vectors:
            cur.execute("""
                SELECT s.id,s.ho_ten,s.vector_khuon_mat,s.vector_version
                FROM SinhVien s JOIN CaHoc c ON c.id=%s
                WHERE s.vector_khuon_mat IS NOT NULL
                  AND (s.lop_id=c.lop_id OR EXISTS (
                    SELECT FROM LopHoc_SinhVien ls WHERE ls.sinh_vien_id=s.id AND ls.lop_id=c.lop_id))
                ORDER BY s.id FOR SHARE OF s
            """, (payload.ca_hoc_id,))
            gallery = cur.fetchall()
            _ghi_nhat_ky_quan_tri(cur, teacher.uid, "DOI_CHIEU_MAU", "CaHoc",
                                  str(payload.ca_hoc_id), {"so_mau": len(gallery)})
            try:
                match_map = nearest(all_vectors, gallery, MODEL_VERSION)
            except ValueError:
                raise HTTPException(503, "Không thể mở bộ mẫu điểm danh của lớp") from None

        # ---------- Bước 3: Xử lý từng khuôn mặt ----------
        vector_index = 0
        for face in faces:
            # Only scores validated above belong to the current face's audit event.
            code = face.get("error_code")
            diem_song = (face.get("pad_real") if PAD_THRESHOLD is not None
                         and code in (None, "khong_dat_pad") else None)
            if code:
                ghi_audit_log(cur, payload.ca_hoc_id, None, code, None, diem_song=diem_song)
                ket_qua.append({"nhan_dien": False, "ket_qua": code, "bbox": face["bbox"],
                                "khoang_cach": None, "message": face.get("message")})
                continue
            vector_index += 1
            match = match_map.get(vector_index)

            if match is None:
                # Không tìm thấy ứng viên nào (DB rỗng hoặc lỗi)
                ghi_audit_log(cur, payload.ca_hoc_id, None, "khong_tim_thay_ung_vien", None,
                              diem_song=diem_song)
                ket_qua.append({
                    "nhan_dien": False,
                    "ket_qua": "khong_tim_thay_ung_vien",
                    "khoang_cach": None,
                    "bbox": face["bbox"],
                })
                continue

            sinh_vien_id, ho_ten, khoang_cach = match

            if khoang_cach > NGUONG_KHOP:
                # Có ứng viên nhưng không đủ giống
                ghi_audit_log(
                    cur,
                    payload.ca_hoc_id,
                    sinh_vien_id,
                    "khong_du_giong",
                    khoang_cach,
                    ly_do="khong_du_giong",
                    diem_song=diem_song,
                )
                ket_qua.append({
                    "nhan_dien": False,
                    "ket_qua": "khong_du_giong",
                    "khoang_cach": round(float(khoang_cach), 4),
                    "bbox": face["bbox"],
                })
                continue

            if sinh_vien_id is None:
                ghi_audit_log(cur, payload.ca_hoc_id, None, "khong_ro_danh_tinh",
                              khoang_cach, diem_song=diem_song)
                ket_qua.append({"nhan_dien": False, "ket_qua": "khong_ro_danh_tinh",
                                "bbox": face["bbox"], "message": "Trùng điểm đối sánh. Hãy thử lại."})
                continue

            if head_challenge:
                cur.execute("SELECT 1 FROM HangChoDiemDanh WHERE dot_diem_danh_id = %s AND sinh_vien_id = %s",
                            (dot_diem_danh_id, sinh_vien_id))
                if cur.fetchone():
                    ket_qua.append({"nhan_dien": True, "ket_qua": "da_vao_hang_cho",
                                    "sinh_vien_id": sinh_vien_id, "ho_ten": ho_ten,
                                    "khoang_cach": round(float(khoang_cach), 4), "bbox": face["bbox"]})
                    continue
                frame = base64.b64decode(payload.frame_base64.split(",")[-1])
                prompt = head_challenge.check(challenge_key, (dot_diem_danh_id, opened, sinh_vien_id),
                                              face.get("nose_offset"), hashlib.sha256(frame).digest())
                if prompt:
                    ket_qua.append({"nhan_dien": False, "ket_qua": "kiem_tra_song",
                                    "bbox": face["bbox"], "message": prompt})
                    continue

            # Recognition only queues a candidate; the instructor confirms the round.
            cur.execute("SAVEPOINT sp_diem_danh")
            try:
                cur.execute(
                    """
                    INSERT INTO HangChoDiemDanh (dot_diem_danh_id, sinh_vien_id, request_id)
                    VALUES (%s, %s, %s)
                    ON CONFLICT (dot_diem_danh_id, sinh_vien_id) DO NOTHING RETURNING id
                    """,
                    (dot_diem_danh_id, sinh_vien_id, str(uuid.uuid4())),
                )
                created = cur.fetchone() is not None
                cur.execute("RELEASE SAVEPOINT sp_diem_danh")
            except pg_errors.ForeignKeyViolation:
                cur.execute("ROLLBACK TO SAVEPOINT sp_diem_danh")
                cur.execute("RELEASE SAVEPOINT sp_diem_danh")
                ghi_audit_log(cur, payload.ca_hoc_id, None, "loi_tham_chieu_db", None, diem_song=diem_song)
                # sinh_vien_id hoặc ca_hoc_id không tồn tại
                ket_qua.append({
                    "nhan_dien": False,
                    "ket_qua": "loi_tham_chieu_db",
                    "khoang_cach": round(float(khoang_cach), 4),
                    "bbox": face["bbox"],
                    "loi": f"sinh_vien_id={sinh_vien_id} hoac ca_hoc_id={payload.ca_hoc_id} khong hop le",
                })
                continue
            # Quét lại không đồng nghĩa với việc giảng viên đã chốt lượt.
            ghi_audit_log(cur, payload.ca_hoc_id, sinh_vien_id, "cho_xac_nhan", khoang_cach,
                          diem_song=diem_song)
            ket_qua.append({
                "nhan_dien": True,
                "ket_qua": "cho_giang_vien_xac_nhan" if created else "da_vao_hang_cho",
                "sinh_vien_id": sinh_vien_id,
                "ho_ten": ho_ten,
                "khoang_cach": round(float(khoang_cach), 4),
                "bbox": face["bbox"],
            })

        conn.commit()

    except pg_errors.OperationalError:
        # Mất kết nối DB, timeout, server down
        if not conn.closed:
            conn.rollback()
        raise HTTPException(status_code=503, detail="Database khong san sang") from None
    except pg_errors.IntegrityError:
        # Vi phạm constraint (NOT NULL, CHECK, ...)
        conn.rollback()
        raise HTTPException(status_code=400, detail="Loi du lieu") from None
    except psycopg2.Error:
        # Lỗi PostgreSQL chung
        conn.rollback()
        raise HTTPException(status_code=500, detail="Loi database") from None
    return {"so_mat_thay": len(faces), "ket_qua": ket_qua}


def _reconcile_sessions(cur, uid):
    cur.execute("SELECT faceid_security.reconcile(%s)", (uid,))


@app.get("/api/v1/phien")
def danh_sach_phien(teacher: TeacherDep):
    with closing(get_connection()) as conn, conn, conn.cursor() as cur:
        teacher.check_session(cur)
        _reconcile_sessions(cur, teacher.uid)
        cur.execute("""SELECT id, platform, started_at, last_seen, id=%s,
                              last_seen >= now() - interval '2 minutes', last_seen <= now() - interval '24 hours'
                       FROM PhienGiangVien WHERE user_id=%s AND ended_at IS NULL
                       ORDER BY 5 DESC, last_seen DESC""", (teacher.session, teacher.uid))
        sessions = [dict(id=str(row[0]), platform=row[1], started=row[2], seen=row[3],
                         current=row[4], recent=row[5], idle=row[6]) for row in cur.fetchall()]
        cur.execute("""SELECT id, platform, started_at AS at, 'login', NULL::uuid
                       FROM PhienGiangVien WHERE user_id=%s
                       UNION ALL
                       SELECT id, platform, ended_at,
                              COALESCE(system_reason, CASE WHEN id=ended_by THEN 'logout' ELSE 'revoke' END),
                              CASE WHEN system_reason IS NULL THEN ended_by END
                       FROM PhienGiangVien WHERE user_id=%s AND ended_at IS NOT NULL
                       ORDER BY at DESC LIMIT 30""", (teacher.uid, teacher.uid))
        events = [dict(id=str(row[0]), platform=row[1], at=row[2], action=row[3], actor=row[4])
                  for row in cur.fetchall()]
        return {"sessions": sessions, "events": events}


def _close_teacher_session(teacher, target):
    with closing(get_connection()) as conn, conn, conn.cursor() as cur:
        # Lock in a fixed order even if both devices try to revoke each other.
        cur.execute("""SELECT id FROM PhienGiangVien WHERE user_id=%s AND id IN (%s,%s)
                       AND ended_at IS NULL ORDER BY id FOR UPDATE""",
                    (teacher.uid, teacher.session, target))
        active = {str(row[0]) for row in cur.fetchall()}
        if teacher.session not in active:
            raise HTTPException(401, "Phiên điểm danh đã kết thúc")
        if target not in active:
            raise HTTPException(404, "Không tìm thấy phiên đang hoạt động")
        cur.execute("UPDATE PhienGiangVien SET ended_at=now(), ended_by=%s WHERE id=%s",
                    (teacher.session, target))
        return {"closed": True}


@app.post("/api/v1/phien/dang-xuat")
def dang_xuat_phien(teacher: TeacherDep):
    return _close_teacher_session(teacher, teacher.session)


@app.post("/api/v1/phien/{session_id}/thu-hoi")
def thu_hoi_phien(session_id: uuid.UUID, teacher: TeacherDep):
    if str(session_id) == teacher.session:
        raise HTTPException(409, "Hãy dùng nút Đăng xuất trên thiết bị này")
    return _close_teacher_session(teacher, str(session_id))


@contextmanager
def _round_connection():
    # Dedicated connection. Closing discards unfinished writes. A lost COMMIT
    # reply can still mean success, so let the client reconcile before retrying.
    try:
        with closing(get_connection()) as conn:
            yield conn
    except (psycopg2.OperationalError, psycopg2.InterfaceError):
        raise HTTPException(503, "Kết nối cơ sở dữ liệu bị gián đoạn. "
                            "Hãy kiểm tra lại trạng thái đợt điểm danh.") from None


@app.get("/api/v1/ca-hoc/{ca_hoc_id}/dot-diem-danh")
def lay_trang_thai_ca(ca_hoc_id: int, teacher: TeacherDep):
    with _round_connection() as conn, conn.cursor() as cur:
        teacher.require_session(cur, ca_hoc_id)
        cur.execute("""
            SELECT d.loai, d.trang_thai, d.mo_luc, d.dong_luc,
                   (SELECT count(*) FROM HangChoDiemDanh h
                    WHERE h.dot_diem_danh_id = d.id AND h.trang_thai = 'cho_xac_nhan')
            FROM DotDiemDanh d WHERE d.ca_hoc_id = %s
        """, (ca_hoc_id,))
        rounds = {key: dict(trang_thai="chua_mo", mo_luc=None, so_cho=0)
                  for key in ("dau_gio", "cuoi_gio")}
        closed = 0
        for key, state, opened, ended, count in cur.fetchall():
            rounds[key] = dict(trang_thai=state, mo_luc=opened.isoformat() if opened else None,
                               so_cho=count)
            if state == "dong" and ended is not None:
                closed += 1
        return {"ca_hoc_id": ca_hoc_id, "da_chot": closed == 2, "cac_dot": rounds}


@app.post("/api/v1/ca-hoc/{ca_hoc_id}/dot-diem-danh/{loai}/mo")
def mo_dot_diem_danh(ca_hoc_id: int, loai: Literal["dau_gio", "cuoi_gio"], teacher: TeacherDep,
                    mo_luc: str | None = None):
    with _round_connection() as conn, conn.cursor() as cur:
        teacher.require_session(cur, ca_hoc_id, exclusive=True)
        if da_chot_ca(cur, ca_hoc_id):
            raise HTTPException(409, "Ca học đã chốt đủ hai lượt, không thể mở lại")
        if mo_luc is not None:
            # Empty string denotes a device that has never seen this round open.
            cur.execute("SELECT mo_luc FROM DotDiemDanh WHERE ca_hoc_id = %s AND loai = %s",
                        (ca_hoc_id, loai))
            previous = cur.fetchone()
            opened = previous[0] if previous else None
            if (opened.isoformat() if opened else "") != mo_luc:
                raise HTTPException(409, "Lượt đã thay đổi trên thiết bị khác. Hãy kiểm tra lại.")
        cur.execute(
            """INSERT INTO DotDiemDanh (ca_hoc_id, loai, trang_thai, mo_luc, giang_vien_id)
               VALUES (%s, %s, 'mo', CURRENT_TIMESTAMP, %s)
               ON CONFLICT (ca_hoc_id, loai) DO UPDATE
               SET trang_thai = 'mo', mo_luc = CURRENT_TIMESTAMP, dong_luc = NULL,
                   giang_vien_id = EXCLUDED.giang_vien_id
               WHERE DotDiemDanh.trang_thai = 'dong'
               RETURNING id""",
            (ca_hoc_id, loai, teacher.uid),
        )
        row = cur.fetchone()
        if row is None:
            raise HTTPException(409, "Đợt điểm danh đang mở")
        conn.commit()
        return {"id": row[0], "ca_hoc_id": ca_hoc_id, "loai": loai, "trang_thai": "mo"}


@app.get("/api/v1/ca-hoc/{ca_hoc_id}/doi-soat")
def doi_soat_ngoai_tuyen(ca_hoc_id: int, teacher: TeacherDep):
    """Read the roster and both rounds together, without uploading legacy rows."""
    with _round_connection() as conn, conn.cursor() as cur:
        teacher.require_session(cur, ca_hoc_id)
        cur.execute("SELECT lop_id, ngay, gio_bat_dau FROM CaHoc WHERE id=%s", (ca_hoc_id,))
        lop, ngay, gio = cur.fetchone()
        cur.execute("""
            SELECT s.id, s.ma_sv, r.loai, d.trang_thai, d.mo_luc, h.id IS NOT NULL,
                   CASE WHEN r.loai='dau_gio' THEN l.dau_gio ELSE l.cuoi_gio END
            FROM SinhVien s CROSS JOIN (VALUES ('dau_gio'), ('cuoi_gio')) r(loai)
            LEFT JOIN DotDiemDanh d ON d.ca_hoc_id=%s AND d.loai=r.loai
            LEFT JOIN HangChoDiemDanh h ON h.dot_diem_danh_id=d.id AND h.sinh_vien_id=s.id
            LEFT JOIN LichSuDiemDanh l ON l.ca_hoc_id=%s AND l.sinh_vien_id=s.id
            WHERE s.lop_id=%s OR EXISTS (SELECT FROM LopHoc_SinhVien ls
                WHERE ls.lop_id=%s AND ls.sinh_vien_id=s.id)
        """, (ca_hoc_id, ca_hoc_id, lop, lop))
        return dict(ca_hoc_id=ca_hoc_id, lop_id=lop, ngay=str(ngay), gio_bat_dau=str(gio),
                    rows=[dict(id=sid, ma_sv=code, loai_dot=kind, mo_luc=opened.isoformat() if state == "mo" else None,
                               hang_cho=queued, lich_su=bool(recorded))
                          for sid, code, kind, state, opened, queued, recorded in cur.fetchall()])


@app.get("/api/v1/ca-hoc/{ca_hoc_id}/dot-diem-danh/{loai}/hang-cho")
def lay_hang_cho(ca_hoc_id: int, loai: Literal["dau_gio", "cuoi_gio"], teacher: TeacherDep):
    conn = get_connection()
    try:
        cur = conn.cursor()
        teacher.require_session(cur, ca_hoc_id)
        cur.execute(
            """SELECT h.id, s.id, s.ma_sv, s.ho_ten, h.queued_at, h.trang_thai
               FROM HangChoDiemDanh h
               JOIN DotDiemDanh d ON d.id = h.dot_diem_danh_id
               JOIN SinhVien s ON s.id = h.sinh_vien_id
               WHERE d.ca_hoc_id = %s AND d.loai = %s
               ORDER BY h.queued_at""",
            (ca_hoc_id, loai),
        )
        return [{"hang_cho_id": r[0], "sinh_vien_id": r[1], "ma_sv": r[2], "ho_ten": r[3],
                 "queued_at": r[4].isoformat(), "trang_thai": r[5]} for r in cur.fetchall()]
    finally:
        conn.close()


@app.post("/api/v1/ca-hoc/{ca_hoc_id}/dot-diem-danh/{loai}/xac-nhan")
def xac_nhan_dot_diem_danh(ca_hoc_id: int, loai: Literal["dau_gio", "cuoi_gio"], teacher: TeacherDep,
                          mo_luc: str | None = None):
    with _round_connection() as conn, conn.cursor() as cur:
        # Serialize both rounds so concurrent confirmations cannot miss finalization.
        lop_id = teacher.require_session(cur, ca_hoc_id, exclusive=True)
        cur.execute(
            "SELECT id, mo_luc FROM DotDiemDanh WHERE ca_hoc_id = %s AND loai = %s AND trang_thai = 'mo' FOR UPDATE",
            (ca_hoc_id, loai),
        )
        dot = cur.fetchone()
        if dot is None:
            raise HTTPException(409, "Đợt điểm danh chưa mở hoặc đã đóng")
        _kiem_tra_luot(mo_luc, dot[1])
        dot_id = dot[0]
        cur.execute(
            """UPDATE HangChoDiemDanh SET trang_thai = 'chap_nhan', quyet_dinh_luc = CURRENT_TIMESTAMP
               WHERE dot_diem_danh_id = %s AND trang_thai = 'cho_xac_nhan'
               RETURNING sinh_vien_id""",
            (dot_id,),
        )
        sinh_vien_ids = [r[0] for r in cur.fetchall()]
        for sinh_vien_id in sinh_vien_ids:
            cur.execute(
                """INSERT INTO LichSuDiemDanh (ca_hoc_id, sinh_vien_id, trang_thai, dau_gio, dau_gio_luc,
                       cuoi_gio, cuoi_gio_luc)
                   VALUES (%s, %s, 'co_mat', %s, CASE WHEN %s = 'dau_gio' THEN CURRENT_TIMESTAMP END,
                       %s, CASE WHEN %s = 'cuoi_gio' THEN CURRENT_TIMESTAMP END)
                   ON CONFLICT (ca_hoc_id, sinh_vien_id) DO UPDATE SET
                       dau_gio = LichSuDiemDanh.dau_gio OR EXCLUDED.dau_gio,
                       dau_gio_luc = COALESCE(LichSuDiemDanh.dau_gio_luc, EXCLUDED.dau_gio_luc),
                       cuoi_gio = LichSuDiemDanh.cuoi_gio OR EXCLUDED.cuoi_gio,
                       cuoi_gio_luc = COALESCE(LichSuDiemDanh.cuoi_gio_luc, EXCLUDED.cuoi_gio_luc)""",
                (ca_hoc_id, sinh_vien_id, loai == "dau_gio", loai, loai == "cuoi_gio", loai),
            )
        cur.execute("UPDATE DotDiemDanh SET trang_thai = 'dong', dong_luc = CURRENT_TIMESTAMP WHERE id = %s", (dot_id,))
        if da_chot_ca(cur, ca_hoc_id):
            cur.execute(
                """INSERT INTO LichSuDiemDanh (ca_hoc_id, sinh_vien_id, trang_thai, thoi_gian)
                   SELECT %s, s.id, 'vang', NULL FROM SinhVien s
                   WHERE s.lop_id = %s OR EXISTS (
                       SELECT 1 FROM LopHoc_SinhVien ls
                       WHERE ls.sinh_vien_id = s.id AND ls.lop_id = %s)
                   ON CONFLICT (ca_hoc_id, sinh_vien_id) DO UPDATE SET
                       trang_thai = CASE WHEN LichSuDiemDanh.dau_gio AND LichSuDiemDanh.cuoi_gio
                                         THEN 'co_mat' ELSE 'vang' END,
                       is_synced = FALSE""", (ca_hoc_id, lop_id, lop_id))
        conn.commit()
        return {"ca_hoc_id": ca_hoc_id, "loai": loai, "xac_nhan": len(sinh_vien_ids), "trang_thai": "dong"}


@app.get("/api/v1/lop-hoc")
def danh_sach_lop_hoc(teacher: TeacherDep):
    """Cho UI đổ vào dropdown chọn lớp ở màn hình 'Bắt đầu ca'."""
    conn = get_connection()
    try:
        cur = conn.cursor()
        teacher.check_session(cur)
        cur.execute("SELECT id, ten_lop FROM LopHoc WHERE id = ANY(%s) ORDER BY ten_lop", (list(teacher.classes),))
        return [{"id": r[0], "ten_lop": r[1]} for r in cur.fetchall()]
    finally:
        conn.close()
@app.get("/api/v1/ca-hoc")
def danh_sach_ca_hoc(lop_id: int, teacher: TeacherDep):
    """Cho UI đổ vào dropdown chọn ca học, sau khi đã chọn lớp ở trên."""
    teacher.require_class(lop_id)
    conn = get_connection()
    try:
        cur = conn.cursor()
        teacher.check_session(cur)
        cur.execute(
            """
            SELECT c.id, c.ngay, c.gio_bat_dau, c.gio_ket_thuc,
                   ARRAY(SELECT d.loai FROM DotDiemDanh d
                         WHERE d.ca_hoc_id = c.id AND d.trang_thai = 'mo' ORDER BY d.loai DESC)
            FROM CaHoc c WHERE c.lop_id = %s
            ORDER BY ngay DESC, gio_bat_dau DESC
            """,
            (lop_id,),
        )
        return [
            {"id": r[0], "ngay": str(r[1]), "gio_bat_dau": str(r[2]),
             "gio_ket_thuc": str(r[3]) if r[3] else None, "luot_dang_mo": r[4]}
            for r in cur.fetchall()
        ]
    finally:
        conn.close()
def da_chot_ca(cur, ca_hoc_id: int) -> bool:
    cur.execute("""SELECT count(*) = 2 FROM DotDiemDanh
                   WHERE ca_hoc_id = %s AND trang_thai = 'dong' AND dong_luc IS NOT NULL""",
                (ca_hoc_id,))
    return cur.fetchone()[0]


@app.get("/api/v1/lop-hoc/{lop_id}/chuyen-can")
def chuyen_can(lop_id: int, teacher: TeacherDep):
    teacher.require_class(lop_id)
    conn = get_connection()
    try:
        with conn.cursor() as cur:
            teacher.check_session(cur)
            cur.execute(
                """WITH ca_da_chot AS (
                       SELECT c.id FROM CaHoc c JOIN DotDiemDanh d ON d.ca_hoc_id = c.id
                       WHERE c.lop_id = %s AND d.trang_thai = 'dong' AND d.dong_luc IS NOT NULL
                       GROUP BY c.id HAVING count(*) = 2
                   )
                   SELECT s.ma_sv, s.ho_ten, count(*),
                          count(*) FILTER (WHERE h.trang_thai = 'co_mat'),
                          count(*) FILTER (WHERE h.trang_thai = 'tre'),
                          count(*) FILTER (WHERE h.trang_thai = 'vang')
                   FROM ca_da_chot c JOIN LichSuDiemDanh h ON h.ca_hoc_id = c.id
                   JOIN SinhVien s ON s.id = h.sinh_vien_id
                   GROUP BY s.id ORDER BY s.ma_sv""", (lop_id,))
            return [{"ma_sv": ma, "ho_ten": ten, "tong": tong, "co_mat": co_mat,
                     "tre": tre, "vang": vang, "ty_le": round(100 * (tong - vang) / tong, 2)}
                    for ma, ten, tong, co_mat, tre, vang in cur.fetchall()]
    finally:
        conn.close()


@app.get("/api/v1/diem-danh/{ca_hoc_id}")
def ket_qua_diem_danh(ca_hoc_id: int, teacher: TeacherDep):
    """Cho màn hình 'Tổng kết' — danh sách đã điểm danh trong 1 ca cụ thể."""
    conn = get_connection()
    try:
        cur = conn.cursor()
        teacher.require_session(cur, ca_hoc_id)
        chot = da_chot_ca(cur, ca_hoc_id)
        cur.execute(
            """
            SELECT SinhVien.ma_sv, SinhVien.ho_ten, LichSuDiemDanh.trang_thai,
                   LichSuDiemDanh.thoi_gian, dau_gio, cuoi_gio
            FROM LichSuDiemDanh
            JOIN SinhVien ON LichSuDiemDanh.sinh_vien_id = SinhVien.id
            WHERE LichSuDiemDanh.ca_hoc_id = %s
            ORDER BY LichSuDiemDanh.thoi_gian
            """,
            (ca_hoc_id,),
        )
        danh_sach = [
            {"ma_sv": r[0], "ho_ten": r[1],
             "trang_thai": r[2] if chot or not (r[4] or r[5]) else "cho_chot",
             "thoi_gian": str(r[3]) if r[3] else None, "dau_gio": r[4], "cuoi_gio": r[5]}
            for r in cur.fetchall()
        ]
        return {"ca_hoc_id": ca_hoc_id, "da_chot": chot,
                "so_luong": len(danh_sach), "danh_sach": danh_sach}
    finally:
        conn.close()

if __name__ == "__main__":
    import uvicorn
    import pathlib
    # reload=True cần biết thư mục chứa file để watch — dùng app_dir để chạy
    # được dù terminal đang ở thư mục gốc hay cd vào FaceID-Backend
    uvicorn.run(
        "main:app",
        host=os.getenv("BACKEND_HOST", "127.0.0.1"),
        port=int(os.getenv("BACKEND_PORT", "8000")),
        reload=True,
        app_dir=str(pathlib.Path(__file__).parent),
    )
