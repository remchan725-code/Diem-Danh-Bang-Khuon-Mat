import base64
import os
import sqlite3
import uuid
from contextlib import closing, contextmanager
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Callable, Generator, Protocol, Sequence

import cv2
import numpy as np
from cryptography.fernet import Fernet


MODEL_NAME = "buffalo_l"
MODEL_VERSION = "insightface_buffalo_l_v1"
VECTOR_DIMENSION = 512
DEFAULT_COSINE_DISTANCE_THRESHOLD = 0.4
VALID_ROUNDS = ("dau_gio", "cuoi_gio")
TIE_EPSILON = 1e-6
MIN_LIGHT = float(os.getenv("FACE_MIN_LIGHT", "40"))
MAX_LIGHT = float(os.getenv("FACE_MAX_LIGHT", "220"))
MIN_SHARPNESS = float(os.getenv("FACE_MIN_SHARPNESS", "35"))
GPU_PROVIDER_ORDER = (
    "CUDAExecutionProvider",
    "ROCMExecutionProvider",
    "DmlExecutionProvider",
    "CoreMLExecutionProvider",
)


@dataclass(frozen=True)
class ExtractedFace:
    embedding: np.ndarray
    bbox: list[int]
    confidence: float


@dataclass(frozen=True)
class CachedStudent:
    sinh_vien_id: str
    ma_sv: str
    ho_ten: str
    embedding: Sequence[float] | np.ndarray
    vector_version: str


@dataclass(frozen=True)
class CachedSession:
    ca_hoc_id: str
    lop_id: str
    ngay: str
    gio_bat_dau: str
    gio_ket_thuc: str | None = None
    ten_lop: str = ""


class FaceExtractor(Protocol):
    def extract(self, image: np.ndarray) -> list[ExtractedFace]:
        ...


def offline_root() -> Path:
    app_data = os.getenv("LOCALAPPDATA")
    base_path = Path(app_data) if app_data else Path.home() / ".local" / "share"
    return base_path / "DiemDanhBangKhuonMat"


def default_database_path(*, owner: str) -> Path:
    if owner != "demo" and (len(owner) != 64 or any(c not in "0123456789abcdef" for c in owner)):
        raise ValueError("Mã kho ngoại tuyến không hợp lệ.")
    return offline_root() / "accounts" / owner / "attendance.sqlite3"


def _normalize_round(loai_dot: str) -> str:
    value = str(loai_dot or "dau_gio").strip()
    if value not in VALID_ROUNDS:
        raise ValueError(f"Loại lượt không hợp lệ: {loai_dot}. Chỉ hỗ trợ {VALID_ROUNDS}.")
    return value


def _validated_embedding(embedding: Sequence[float] | np.ndarray) -> np.ndarray:
    vector = np.asarray(embedding, dtype=np.float32)
    if vector.shape != (VECTOR_DIMENSION,):
        raise ValueError(f"Embedding phải có đúng {VECTOR_DIMENSION} chiều.")
    if not np.all(np.isfinite(vector)):
        raise ValueError("Embedding chứa giá trị không hợp lệ.")

    norm = float(np.linalg.norm(vector))
    if norm == 0:
        raise ValueError("Embedding không được là vector zero.")
    return vector / norm


def _quality_error(image: np.ndarray, bbox: Sequence[int]) -> tuple[str, str] | None:
    h, w = image.shape[:2]
    x1, y1, x2, y2 = map(int, bbox)
    crop = image[max(0, y1):max(0, min(y2, h)), max(0, x1):max(0, min(x2, w))]
    if min(crop.shape[:2]) < 2:
        return "anh_loi", "Vùng khuôn mặt không hợp lệ"
    gray = cv2.cvtColor(crop, cv2.COLOR_BGR2GRAY)
    light = float(gray.mean())
    if light < MIN_LIGHT:
        return "anh_loi", "Khuôn mặt thiếu sáng"
    if light > MAX_LIGHT:
        return "anh_loi", "Khuôn mặt quá sáng"
    interp = cv2.INTER_AREA if min(gray.shape) > 112 else cv2.INTER_LINEAR
    resized = cv2.resize(gray, (112, 112), interpolation=interp)
    if float(cv2.Laplacian(resized, cv2.CV_64F).var()) < MIN_SHARPNESS:
        return "anh_mo", "Ảnh mờ, vui lòng giữ yên và lấy nét lại"
    return None


def _select_onnx_providers(device: str | None = None) -> list[str]:
    import onnxruntime as ort

    preload = getattr(ort, "preload_dlls", None)
    if callable(preload):
        try:
            preload()
        except Exception:
            pass
    available = list(ort.get_available_providers())
    mode = (device or os.getenv("FACE_DEVICE", "auto")).strip().lower() or "auto"
    if mode == "cpu":
        return ["CPUExecutionProvider"]
    gpus = [p for p in GPU_PROVIDER_ORDER if p in available]
    if mode == "gpu":
        if not gpus:
            raise RuntimeError("Không tìm thấy GPU provider (CUDA / DirectML / ROCm).")
        return gpus
    return [*gpus, "CPUExecutionProvider"]


class InsightFaceExtractor:
    def __init__(self, device: str | None = None) -> None:
        from insightface.app import FaceAnalysis

        providers = _select_onnx_providers(device)
        if not providers:
            raise RuntimeError("Không tìm thấy ONNX Runtime provider phù hợp.")

        self._use_gpu = providers[0] in GPU_PROVIDER_ORDER
        self._app = FaceAnalysis(
            name=MODEL_NAME,
            allowed_modules=["detection", "recognition"],
            providers=providers,
        )
        self._app.prepare(ctx_id=0 if self._use_gpu else -1, det_size=(640, 640))

    def extract(self, image: np.ndarray) -> list[ExtractedFace]:
        if not isinstance(image, np.ndarray) or image.ndim != 3:
            raise ValueError("Frame phải là ảnh màu dạng NumPy array.")

        results = []
        for face in self._app.get(image):
            results.append(
                ExtractedFace(
                    embedding=np.asarray(face.embedding, dtype=np.float32),
                    bbox=np.asarray(face.bbox, dtype=np.int32).tolist(),
                    confidence=float(face.det_score),
                )
            )
        return results


class LocalAttendanceStore:
    def __init__(
        self,
        database_path: str | Path,
        encryption_key: bytes | str | None = None,
    ) -> None:
        key = encryption_key or os.getenv("LOCAL_FERNET_KEY")
        if not key:
            raise RuntimeError(
                "Cần cấu hình LOCAL_FERNET_KEY để mã hóa vector cache trên thiết bị."
            )
        if isinstance(key, str):
            key = key.encode("ascii")

        self._fernet = Fernet(key)
        self.database_path = Path(database_path)
        self.database_path.parent.mkdir(parents=True, exist_ok=True)
        self._initialize()

    @contextmanager
    def _connect(self) -> Generator[sqlite3.Connection, None, None]:
        connection = sqlite3.connect(self.database_path, timeout=10)
        connection.row_factory = sqlite3.Row
        try:
            yield connection
            connection.commit()
        except Exception:
            connection.rollback()
            raise
        finally:
            connection.close()

    def _initialize(self) -> None:
        with self._connect() as connection:
            connection.executescript(
                """
                CREATE TABLE IF NOT EXISTS cached_students (
                    sinh_vien_id TEXT PRIMARY KEY,
                    ma_sv TEXT NOT NULL,
                    ho_ten TEXT NOT NULL,
                    embedding_encrypted BLOB NOT NULL,
                    vector_version TEXT NOT NULL,
                    updated_at TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS cached_sessions (
                    ca_hoc_id TEXT PRIMARY KEY,
                    lop_id TEXT NOT NULL,
                    ngay TEXT NOT NULL,
                    gio_bat_dau TEXT NOT NULL,
                    gio_ket_thuc TEXT,
                    ten_lop TEXT NOT NULL DEFAULT ''
                );

                CREATE TABLE IF NOT EXISTS local_attendance (
                    id INTEGER PRIMARY KEY,
                    request_id TEXT NOT NULL UNIQUE,
                    ca_hoc_id TEXT NOT NULL,
                    loai_dot TEXT NOT NULL DEFAULT 'dau_gio'
                        CHECK (loai_dot IN ('dau_gio', 'cuoi_gio')),
                    sinh_vien_id TEXT NOT NULL,
                    ma_sv TEXT,
                    thoi_gian TEXT NOT NULL,
                    trang_thai TEXT NOT NULL CHECK (trang_thai = 'co_mat'),
                    sync_status TEXT NOT NULL DEFAULT 'pending'
                        CHECK (sync_status IN ('pending', 'synced')),
                    UNIQUE (ca_hoc_id, loai_dot, sinh_vien_id)
                );

                CREATE TABLE IF NOT EXISTS recovery_rounds (
                    request_id TEXT PRIMARY KEY,
                    student_id INTEGER NOT NULL,
                    opened TEXT NOT NULL
                );
                CREATE TABLE IF NOT EXISTS sync_events (
                    id INTEGER PRIMARY KEY,
                    request_id TEXT NOT NULL,
                    action TEXT NOT NULL,
                    detail TEXT NOT NULL,
                    reason TEXT NOT NULL,
                    held INTEGER NOT NULL,
                    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
                );
                CREATE INDEX IF NOT EXISTS sync_event_request ON sync_events(request_id, id);
                """
            )
            # Nâng cấp schema cũ (từ tháng 11/2026) nếu đã có file SQLite trước đó.
            session_cols = {
                row["name"]
                for row in connection.execute("PRAGMA table_info(cached_sessions)").fetchall()
            }
            if "ten_lop" not in session_cols:
                connection.execute(
                    "ALTER TABLE cached_sessions ADD COLUMN ten_lop TEXT NOT NULL DEFAULT ''"
                )

            att_cols = {
                row["name"]
                for row in connection.execute("PRAGMA table_info(local_attendance)").fetchall()
            }
            if "loai_dot" not in att_cols or "ma_sv" not in att_cols:
                connection.executescript(
                    """
                    CREATE TABLE local_attendance_v2 (
                        id INTEGER PRIMARY KEY,
                        request_id TEXT NOT NULL UNIQUE,
                        ca_hoc_id TEXT NOT NULL,
                        loai_dot TEXT NOT NULL DEFAULT 'dau_gio'
                            CHECK (loai_dot IN ('dau_gio', 'cuoi_gio')),
                        sinh_vien_id TEXT NOT NULL,
                        ma_sv TEXT,
                        thoi_gian TEXT NOT NULL,
                        trang_thai TEXT NOT NULL CHECK (trang_thai = 'co_mat'),
                        sync_status TEXT NOT NULL DEFAULT 'pending'
                            CHECK (sync_status IN ('pending', 'synced')),
                        UNIQUE (ca_hoc_id, loai_dot, sinh_vien_id)
                    );
                    INSERT INTO local_attendance_v2
                        (id, request_id, ca_hoc_id, loai_dot, sinh_vien_id, ma_sv, thoi_gian, trang_thai, sync_status)
                    SELECT id, request_id, ca_hoc_id, 'dau_gio', sinh_vien_id, NULL, thoi_gian, trang_thai, sync_status
                    FROM local_attendance;
                    DROP TABLE local_attendance;
                    ALTER TABLE local_attendance_v2 RENAME TO local_attendance;
                    """
                )

    def replace_student_cache(self, students: Sequence[CachedStudent]) -> None:
        prepared = []
        student_ids = set()
        updated_at = datetime.now(timezone.utc).isoformat()

        for student in students:
            if student.sinh_vien_id in student_ids:
                raise ValueError(f"Trùng sinh_vien_id trong cache: {student.sinh_vien_id}")
            if student.vector_version != MODEL_VERSION:
                raise ValueError(
                    f"Vector của {student.ma_sv} không tương thích "
                    f"(cần {MODEL_VERSION}, nhận {student.vector_version})."
                )
            vector = _validated_embedding(student.embedding)
            student_ids.add(student.sinh_vien_id)
            prepared.append(
                (
                    student.sinh_vien_id,
                    student.ma_sv,
                    student.ho_ten,
                    self._fernet.encrypt(vector.tobytes()),
                    student.vector_version,
                    updated_at,
                )
            )

        with self._connect() as connection:
            connection.execute("DELETE FROM cached_students")
            connection.executemany(
                """
                INSERT INTO cached_students
                    (sinh_vien_id, ma_sv, ho_ten, embedding_encrypted,
                     vector_version, updated_at)
                VALUES (?, ?, ?, ?, ?, ?)
                """,
                prepared,
            )

    def get_cached_students(self) -> list[CachedStudent]:
        with self._connect() as connection:
            rows = connection.execute(
                """
                SELECT sinh_vien_id, ma_sv, ho_ten, embedding_encrypted, vector_version
                FROM cached_students
                ORDER BY ma_sv
                """
            ).fetchall()

        students = []
        for row in rows:
            if row["vector_version"] != MODEL_VERSION:
                raise ValueError(
                    f"Cache của {row['ma_sv']} không tương thích "
                    f"(cần {MODEL_VERSION}, nhận {row['vector_version']})."
                )
            raw_embedding = self._fernet.decrypt(bytes(row["embedding_encrypted"]))
            embedding = np.frombuffer(raw_embedding, dtype=np.float32).copy()
            students.append(
                CachedStudent(
                    sinh_vien_id=row["sinh_vien_id"],
                    ma_sv=row["ma_sv"],
                    ho_ten=row["ho_ten"],
                    embedding=embedding,
                    vector_version=row["vector_version"],
                )
            )
        return students

    def replace_session_cache(self, sessions: Sequence[CachedSession]) -> None:
        prepared = [
            (
                session.ca_hoc_id,
                session.lop_id,
                session.ngay,
                session.gio_bat_dau,
                session.gio_ket_thuc,
                session.ten_lop,
            )
            for session in sessions
        ]
        if len({item[0] for item in prepared}) != len(prepared):
            raise ValueError("Danh sách ca học cache có ca_hoc_id bị trùng.")

        with self._connect() as connection:
            connection.execute("DELETE FROM cached_sessions")
            connection.executemany(
                """
                INSERT INTO cached_sessions
                    (ca_hoc_id, lop_id, ngay, gio_bat_dau, gio_ket_thuc, ten_lop)
                VALUES (?, ?, ?, ?, ?, ?)
                """,
                prepared,
            )

    def get_cached_sessions(self) -> list[dict]:
        with self._connect() as connection:
            rows = connection.execute(
                """
                SELECT ca_hoc_id, lop_id, ngay, gio_bat_dau, gio_ket_thuc, ten_lop
                FROM cached_sessions
                ORDER BY ngay DESC, gio_bat_dau DESC
                """
            ).fetchall()
        return [dict(row) for row in rows]

    def has_cached_session(self, ca_hoc_id: str) -> bool:
        with self._connect() as connection:
            row = connection.execute(
                "SELECT 1 FROM cached_sessions WHERE ca_hoc_id = ?",
                (str(ca_hoc_id),),
            ).fetchone()
        return row is not None

    def clear_biometric_cache(self) -> None:
        """Xóa sạch vector khuôn mặt và danh sách ca tạm trên thiết bị (giữ bản ghi chờ đồng bộ)."""
        with self._connect() as connection:
            connection.execute("DELETE FROM cached_students")
            connection.execute("DELETE FROM cached_sessions")

    def cache_summary(self) -> dict[str, int]:
        with self._connect() as connection:
            sessions = connection.execute("SELECT COUNT(*) FROM cached_sessions").fetchone()[0]
            students = connection.execute("SELECT COUNT(*) FROM cached_students").fetchone()[0]
            pending = connection.execute(
                "SELECT COUNT(*) FROM local_attendance WHERE sync_status = 'pending'"
            ).fetchone()[0]
        return {"sessions": int(sessions), "students": int(students), "pending": int(pending)}

    def record_attendance(
        self,
        ca_hoc_id: str,
        sinh_vien_id: str,
        loai_dot: str = "dau_gio",
        ma_sv: str | None = None,
    ) -> bool:
        round_type = _normalize_round(loai_dot)
        with self._connect() as connection:
            cursor = connection.execute(
                """
                INSERT INTO local_attendance
                    (request_id, ca_hoc_id, loai_dot, sinh_vien_id, ma_sv, thoi_gian, trang_thai)
                VALUES (?, ?, ?, ?, ?, ?, 'co_mat')
                ON CONFLICT (ca_hoc_id, loai_dot, sinh_vien_id) DO NOTHING
                """,
                (
                    str(uuid.uuid4()),
                    str(ca_hoc_id),
                    round_type,
                    str(sinh_vien_id),
                    ma_sv.strip() if ma_sv else None,
                    datetime.now(timezone.utc).isoformat(),
                ),
            )
        return cursor.rowcount == 1

    def record_attendance_by_code(
        self,
        ca_hoc_id: str | int,
        ma_sv: str,
        loai_dot: str = "dau_gio",
    ) -> dict:
        """Ghi nhận điểm danh ngoại tuyến bằng mã sinh viên vào SQLite (hỗ trợ cả khi chưa cache vector)."""
        session_id = str(ca_hoc_id)
        if not self.has_cached_session(session_id):
            raise ValueError(f"Ca học {session_id} chưa được cache trên thiết bị.")
        round_type = _normalize_round(loai_dot)
        code = ma_sv.strip()
        if not code:
            raise ValueError("Vui lòng nhập mã sinh viên.")

        with self._connect() as connection:
            matched = connection.execute(
                """
                SELECT sinh_vien_id, ma_sv, ho_ten
                FROM cached_students
                WHERE lower(ma_sv) = lower(?)
                LIMIT 1
                """,
                (code,),
            ).fetchone()

        if matched is not None:
            sinh_vien_id = matched["sinh_vien_id"]
            stored_code = matched["ma_sv"]
            ho_ten = matched["ho_ten"]
        else:
            sinh_vien_id = f"code:{code.upper()}"
            stored_code = code
            ho_ten = code

        created = self.record_attendance(
            session_id, sinh_vien_id, loai_dot=round_type, ma_sv=stored_code
        )
        return {
            "sinh_vien_id": sinh_vien_id,
            "ma_sv": stored_code,
            "ho_ten": ho_ten,
            "loai_dot": round_type,
            "da_co_trong_hang_cho": not created,
        }

    def get_attendance(self, ca_hoc_id: str | int, loai_dot: str | None = None) -> list[dict]:
        params: list = [str(ca_hoc_id)]
        where_dot = ""
        if loai_dot is not None:
            where_dot = " AND a.loai_dot = ?"
            params.append(_normalize_round(loai_dot))
        with self._connect() as connection:
            rows = connection.execute(
                f"""
                SELECT a.request_id, a.ca_hoc_id, a.loai_dot, a.sinh_vien_id, a.thoi_gian,
                       a.trang_thai, a.sync_status,
                       COALESCE(a.ma_sv, s.ma_sv) AS ma_sv,
                       COALESCE(s.ho_ten, a.ma_sv, a.sinh_vien_id) AS ho_ten
                FROM local_attendance a
                LEFT JOIN cached_students s ON s.sinh_vien_id = a.sinh_vien_id
                WHERE a.ca_hoc_id = ?{where_dot}
                ORDER BY a.thoi_gian
                """,
                params,
            ).fetchall()
        return [dict(row) for row in rows]

    def get_pending_attendance(self, ca_hoc_id: str | int | None = None) -> list[dict]:
        params: list = []
        where_session = ""
        if ca_hoc_id is not None:
            where_session = " AND a.ca_hoc_id = ?"
            params.append(str(ca_hoc_id))
        with self._connect() as connection:
            rows = connection.execute(
                f"""
                SELECT a.request_id, a.ca_hoc_id, a.loai_dot, a.sinh_vien_id,
                       r.student_id AS recovered_student, r.opened AS recovered_opened,
                       e.id AS event_id, e.detail AS detail, COALESCE(e.held, 0) AS held,
                       COALESCE(a.ma_sv, s.ma_sv) AS ma_sv,
                       COALESCE(s.ho_ten, a.ma_sv, a.sinh_vien_id) AS ho_ten,
                       a.thoi_gian, a.trang_thai, a.sync_status
                FROM local_attendance a
                LEFT JOIN cached_students s ON s.sinh_vien_id = a.sinh_vien_id
                LEFT JOIN recovery_rounds r ON r.request_id = a.request_id
                LEFT JOIN sync_events e ON e.id = (
                    SELECT max(id) FROM sync_events WHERE request_id = a.request_id
                )
                WHERE a.sync_status = 'pending'{where_session}
                ORDER BY a.thoi_gian
                """,
                params,
            ).fetchall()
        pending = [dict(row) for row in rows]
        # 11.21 recorded only the claim. Never substitute the currently open round.
        ledger = offline_root() / "recovery.sqlite3"
        if (pending and self.database_path.parent.parent == offline_root() / "accounts"
                and self.database_path.parent.name != "demo" and ledger.is_file()):
            with closing(sqlite3.connect(ledger.as_uri() + "?mode=ro", uri=True)) as claims:
                for row in pending:
                    if row["recovered_opened"] is None and claims.execute(
                        "SELECT 1 FROM claims WHERE request_id=?", (row["request_id"],)
                    ).fetchone():
                        row["legacy_claim"] = True
        return pending

    def sync_history(self, request_id=None):
        with self._connect() as db:
            return [dict(row) for row in db.execute("""
                SELECT e.*, a.ca_hoc_id, a.loai_dot, a.ma_sv FROM sync_events e
                JOIN local_attendance a ON a.request_id=e.request_id
                WHERE ? IS NULL OR e.request_id=? ORDER BY e.id DESC
            """, (request_id, request_id))]

    def record_sync_event(self, row, action, detail, reason="", *, synced=False, held=None):
        with self._connect() as db:
            db.execute("BEGIN IMMEDIATE")
            current = db.execute("""
                SELECT (SELECT max(id) FROM sync_events WHERE request_id=a.request_id)
                FROM local_attendance a WHERE request_id=? AND sync_status='pending'
            """, (row["request_id"],)).fetchone()
            if current is None or current[0] != row.get("event_id"):
                raise ValueError("Bản ghi đã thay đổi. Hãy tải lại danh sách.")
            if synced:
                db.execute("UPDATE local_attendance SET sync_status='synced' WHERE request_id=?",
                           (row["request_id"],))
            cursor = db.execute("""INSERT INTO sync_events(request_id, action, detail, reason, held)
                                VALUES (?,?,?,?,?)""", (row["request_id"], action, detail, reason,
                                                       row.get("held", 0) if held is None else held))
            return cursor.lastrowid

    def mark_attendance_synced(self, request_ids: Sequence[str]) -> None:
        if not request_ids:
            return
        placeholders = ",".join("?" for _ in request_ids)
        with self._connect() as connection:
            connection.execute(
                f"""
                UPDATE local_attendance
                SET sync_status = 'synced'
                WHERE request_id IN ({placeholders})
                """,
                list(request_ids),
            )


def sync_error_message(exc):
    # Do not persist raw transport exceptions, URLs or response bodies.
    text = str(exc).lower()
    for markers, detail in (
        (("thiếu thời điểm",), "Thiếu thời điểm mở lượt. Cần đối soát thủ công."),
        (("từ chối", "bản ghi khác"), "Có bản ghi khác hoặc bản ghi bị từ chối. Cần đối soát."),
        (("đã có lịch sử",), "Sinh viên đã có lịch sử trong lượt này."),
        (("đã thay đổi", "đã đóng", "chưa mở", "không tìm thấy lượt"), "Lượt chưa mở, đã đóng hoặc đã thay đổi."),
        (("sinh viên",), "Không xác minh được sinh viên trong lớp."),
        (("không khớp",), "Thông tin đối chiếu không khớp. Giữ bản ghi để kiểm tra."),
    ):
        if any(marker in text for marker in markers):
            return detail
    return "Chưa xác nhận được kết quả. Kiểm tra kết nối và đối soát lại."


def sync_pending_attendance(
    store: LocalAttendanceStore,
    gui_ma_fn: Callable[[int, str, str], dict],
    ca_hoc_id: str | int | None = None,
    stop_on: tuple[type[Exception], ...] = (),
    recover_fn: Callable[[dict], str] | None = None,
    recheck_fn: Callable | None = None,
) -> dict:
    """Đẩy các bản ghi ngoại tuyến đang chờ vào HangChoDiemDanh thông qua endpoint gửi mã SV."""
    pending = store.get_pending_attendance(ca_hoc_id=ca_hoc_id)
    synced = 0
    confirmed = 0
    held = 0
    errors: list[str] = []

    for row in pending:
        if row.get("held"):
            held += 1
            continue
        dot_label = "Đầu giờ" if row["loai_dot"] == "dau_gio" else "Cuối giờ"
        ma_sv = (row.get("ma_sv") or "").strip()
        if not ma_sv:
            store.record_sync_event(row, "Lỗi", "Thiếu mã sinh viên.")
            errors.append(
                f"Ca #{row['ca_hoc_id']} ({dot_label}): thiếu mã sinh viên cho bản ghi {row['sinh_vien_id']}"
            )
            continue
        try:
            session_int = int(row["ca_hoc_id"])
        except (TypeError, ValueError):
            store.record_sync_event(row, "Lỗi", "Mã ca không hợp lệ.")
            errors.append(f"Ca '{row['ca_hoc_id']}' ({dot_label}) - {ma_sv}: mã ca không hợp lệ")
            continue
        try:
            if row.get("legacy_claim"):
                raise ValueError("Bản phục hồi cũ thiếu thời điểm mở lượt. Cần đối soát thủ công.")
            if row.get("recovered_opened") is not None:
                if not recover_fn:
                    raise ValueError("Chưa hỗ trợ đồng bộ bản ghi phục hồi.")
                status = recover_fn(row)
                if status not in ("da_them", "da_nhan"):
                    raise ValueError("Chưa xác nhận được bản ghi phục hồi.")
                confirmed += int(status == "da_nhan")
            elif row.get("event_id") and recheck_fn:
                detail, accepted = recheck_fn(row, retry=True)
                if not accepted:
                    store.record_sync_event(row, "Cần đối soát", detail, held=True)
                    held += 1
                    errors.append(f"Ca #{session_int} ({dot_label}) - {ma_sv}: {detail}")
                    continue
            else:
                gui_ma_fn(session_int, row["loai_dot"], ma_sv)
        except stop_on:
            raise
        except Exception as exc:
            detail = sync_error_message(exc)
            store.record_sync_event(row, "Lỗi", detail)
            errors.append(f"Ca #{session_int} ({dot_label}) - {ma_sv}: {detail}")
            continue
        if row.get("event_id"):
            store.record_sync_event(row, "Đồng bộ", "Máy chủ đã nhận.", synced=True)
        else:
            store.mark_attendance_synced([row["request_id"]])
        synced += 1

    return {
        "tong": len(pending),
        "thanh_cong": synced,
        "da_nhan_truoc": confirmed,
        "tam_giu": held,
        "loi": errors,
        "con_cho": store.cache_summary()["pending"],
    }


class LocalAttendanceCore:
    def __init__(
        self,
        store: LocalAttendanceStore,
        extractor: FaceExtractor | None = None,
        distance_threshold: float = DEFAULT_COSINE_DISTANCE_THRESHOLD,
    ) -> None:
        if not 0 <= distance_threshold <= 2:
            raise ValueError("Ngưỡng cosine distance phải nằm trong khoảng 0..2.")
        self.store = store
        self._extractor = extractor
        self.distance_threshold = distance_threshold
        self._students: list[CachedStudent] = []
        self.reload_student_cache()

    def reload_student_cache(self) -> None:
        self._students = self.store.get_cached_students()

    def _get_extractor(self) -> FaceExtractor:
        if self._extractor is None:
            self._extractor = InsightFaceExtractor()
        return self._extractor

    def process_frame(
        self,
        ca_hoc_id: str | int,
        image: np.ndarray,
        loai_dot: str = "dau_gio",
        check_quality: bool = False,
    ) -> dict:
        session_id = str(ca_hoc_id)
        round_type = _normalize_round(loai_dot)
        if not self.store.has_cached_session(session_id):
            raise ValueError(f"Ca học {session_id} chưa được cache trên thiết bị.")

        faces = self._get_extractor().extract(image)
        results = []

        for face in faces:
            if check_quality:
                q_err = _quality_error(image, face.bbox)
                if q_err is not None:
                    results.append(
                        {
                            "nhan_dien": False,
                            "ket_qua": q_err[0],
                            "message": q_err[1],
                            "khoang_cach": None,
                            "bbox": face.bbox,
                        }
                    )
                    continue

            embedding = _validated_embedding(face.embedding)
            result = {
                "nhan_dien": False,
                "ket_qua": "khong_tim_thay_ung_vien",
                "khoang_cach": None,
                "bbox": face.bbox,
            }

            if self._students:
                distances = [
                    max(
                        0.0,
                        min(
                            2.0,
                            1.0 - float(np.dot(embedding, _validated_embedding(student.embedding))),
                        ),
                    )
                    for student in self._students
                ]
                order = np.argsort(distances)
                best_index = int(order[0])
                distance = distances[best_index]
                student = self._students[best_index]
                result["khoang_cach"] = round(distance, 4)

                tied = (
                    len(order) > 1
                    and distance <= self.distance_threshold
                    and abs(distances[int(order[1])] - distance) <= TIE_EPSILON
                )
                if tied:
                    result.update(
                        {
                            "ket_qua": "khong_ro_danh_tinh",
                            "message": "Trùng điểm đối sánh. Hãy thử lại.",
                        }
                    )
                elif distance <= self.distance_threshold:
                    was_recorded = self.store.record_attendance(
                        session_id,
                        student.sinh_vien_id,
                        loai_dot=round_type,
                        ma_sv=student.ma_sv,
                    )
                    result.update(
                        {
                            "nhan_dien": True,
                            "ket_qua": "thanh_cong" if was_recorded else "da_diem_danh_roi",
                            "sinh_vien_id": student.sinh_vien_id,
                            "ma_sv": student.ma_sv,
                            "ho_ten": student.ho_ten,
                        }
                    )
                else:
                    result["ket_qua"] = "khong_du_giong"

            results.append(result)

        return {"so_mat_thay": len(faces), "ket_qua": results}

    def process_frame_base64(
        self,
        ca_hoc_id: str | int,
        frame_base64: str,
        loai_dot: str = "dau_gio",
        check_quality: bool = True,
    ) -> dict:
        encoded = frame_base64.split(",")[-1]
        raw = base64.b64decode(encoded)
        img = cv2.imdecode(np.frombuffer(raw, np.uint8), cv2.IMREAD_COLOR)
        if img is None:
            raise ValueError("Ảnh không hợp lệ")
        return self.process_frame(
            ca_hoc_id, img, loai_dot=loai_dot, check_quality=check_quality
        )
