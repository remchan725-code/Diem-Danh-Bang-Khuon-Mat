"""Kiểm tra danh tính với Supabase Auth và phân quyền vai trò từ PostgreSQL."""
import base64
import json
import os
from contextlib import closing
from dataclasses import dataclass
from typing import Annotated
from uuid import UUID

import requests
import psycopg2
from db import get_connection, scan_connection
from fastapi import Depends, Header, HTTPException
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer


def _require_live_auth(cur, uid, sid):
    cur.execute("SELECT 1 FROM auth.sessions WHERE id=%s AND user_id=%s", (sid, uid))
    if not cur.fetchone():
        raise HTTPException(401, "Phiên đăng nhập đã kết thúc")


@dataclass(frozen=True, kw_only=True)
class SessionGuard:
    session: str

    def check_session(self, cur):
        cur.execute("""SELECT auth_session FROM PhienGiangVien WHERE id=%s AND user_id=%s
                       AND ended_at IS NULL FOR SHARE""", (self.session, self.uid))
        row = cur.fetchone()
        if not row:
            raise HTTPException(401, "Phiên đăng nhập đã kết thúc")
        _require_live_auth(cur, self.uid, row[0])


@dataclass(frozen=True)
class Teacher(SessionGuard):
    uid: str
    classes: tuple[int, ...]

    def require_class(self, lop_id: int):
        if lop_id not in self.classes:
            raise HTTPException(403, "Bạn không phụ trách lớp này")

    def require_session(self, cur, ca_hoc_id: int, *, exclusive=False):
        # Giữ lớp của ca cố định trong cùng giao dịch với thao tác điểm danh.
        lock = "FOR UPDATE" if exclusive else "FOR SHARE"
        cur.execute("SELECT lop_id FROM CaHoc WHERE id = %s " + lock, (ca_hoc_id,))
        row = cur.fetchone()
        if not row:
            raise HTTPException(404, "Không tìm thấy ca học")
        self.require_class(row[0])
        self.check_session(cur)
        # Kiểm tra lại sau khi chờ AI hoặc khóa ca. Giữ phân công đến cuối giao dịch.
        cur.execute(
            """SELECT 1 FROM NguoiDungHeThong u
               JOIN PhanCongGiangVien p ON p.giang_vien_id = u.user_id
               WHERE u.user_id = %s AND u.is_active AND u.vai_tro = 'giang_vien'
                 AND p.lop_id = %s FOR SHARE OF u, p""", (self.uid, row[0]))
        if not cur.fetchone():
            raise HTTPException(403, "Phân công giảng viên không còn hiệu lực")
        return row[0]


@dataclass(frozen=True)
class Reviewer(SessionGuard):
    uid: str


@dataclass(frozen=True)
class AdminUser(Reviewer):
    def require_active(self, cur):
        """Khóa chia sẻ bản ghi quản trị viên đến cuối giao dịch để chống thu hồi quyền giữa chừng."""
        self.check_session(cur)
        cur.execute(
            """SELECT 1 FROM NguoiDungHeThong
               WHERE user_id = %s AND is_active AND vai_tro = 'dev_admin'
               FOR SHARE""",
            (self.uid,),
        )
        if not cur.fetchone():
            raise HTTPException(403, "Quyền quản trị viên không còn hiệu lực")


@dataclass(frozen=True)
class StudentUser(SessionGuard):
    uid: str
    sinh_vien_id: int
    ma_sv: str

    def require_own_profile(self, cur, sinh_vien_id: int):
        if sinh_vien_id != self.sinh_vien_id:
            raise HTTPException(403, "Bạn chỉ được thao tác trên hồ sơ của chính mình")
        self.check_session(cur)
        cur.execute(
            """SELECT s.id, s.ma_sv, (s.vector_tho IS NOT NULL OR s.vector_khuon_mat IS NOT NULL)
               FROM NguoiDungHeThong u
               JOIN SinhVien s ON s.user_id = u.user_id
               WHERE u.user_id = %s AND u.is_active AND u.vai_tro = 'sinh_vien'
                 AND s.id = %s
               FOR SHARE OF u, s""",
            (self.uid, sinh_vien_id),
        )
        row = cur.fetchone()
        if not row:
            raise HTTPException(403, "Tài khoản sinh viên không còn hiệu lực hoặc chưa liên kết hồ sơ")
        return row


def _verify_supabase_uid(auth: HTTPAuthorizationCredentials | None) -> str:
    unauthorized = HTTPException(401, "Vui lòng đăng nhập lại", headers={"WWW-Authenticate": "Bearer"})
    if not auth or not auth.credentials.isascii() or any(c.isspace() for c in auth.credentials):
        raise unauthorized
    url = os.getenv("SUPABASE_URL", "").rstrip("/")
    key = os.getenv("SUPABASE_PUBLISHABLE_KEY")
    unavailable = HTTPException(503, "Không thể xác thực với Supabase")
    if not url.startswith("https://") or not key:
        raise unavailable
    try:
        response = requests.get(
            url + "/auth/v1/user",
            headers={"apikey": key, "Authorization": "Bearer " + auth.credentials},
            timeout=5, allow_redirects=False,
        )
        if response.status_code in (401, 403):
            raise unauthorized
        if response.status_code != 200:
            raise unavailable
        user = response.json()
        return str(UUID(user["id"]))
    except (requests.RequestException, ValueError, TypeError, KeyError, AttributeError):
        raise unavailable from None


def _verified_session_id(token, uid):
    # Read only after Supabase verified this exact bearer via /auth/v1/user.
    try:
        _, payload, _ = token.split(".")
        claims = json.loads(base64.urlsafe_b64decode(payload + "=" * (-len(payload) % 4)))
        if str(UUID(claims["sub"])) != uid:
            raise ValueError
        return str(UUID(claims["session_id"]))
    except (ValueError, TypeError, KeyError, AttributeError):
        raise HTTPException(401, "Phiên đăng nhập không hợp lệ") from None


def _track_session(cur, uid, sid, platform):
    _require_live_auth(cur, uid, sid)
    cur.execute("""INSERT INTO PhienGiangVien(user_id, auth_session, platform)
                   VALUES (%s,%s,%s) ON CONFLICT (auth_session) DO NOTHING RETURNING id""",
                (uid, sid, platform))
    created = cur.fetchone()
    if created:
        return str(created[0])
    cur.execute("""UPDATE PhienGiangVien SET last_seen=now()
                   WHERE user_id=%s AND auth_session=%s AND ended_at IS NULL
                     AND last_seen < now() - interval '15 seconds'""", (uid, sid))
    cur.execute("""SELECT id FROM PhienGiangVien WHERE user_id=%s AND auth_session=%s
                   AND ended_at IS NULL""", (uid, sid))
    row = cur.fetchone()
    if not row:
        raise HTTPException(401, "Phiên điểm danh đã kết thúc")
    return str(row[0])


def current_teacher(auth: HTTPAuthorizationCredentials | None = Depends(HTTPBearer(auto_error=False)),
                    x_faceid_platform: str = Header(default="Other")):
    uid = _verify_supabase_uid(auth)
    try:
        with scan_connection(get_connection) as conn, conn.cursor() as cur:
            cur.execute(
                """SELECT p.lop_id FROM NguoiDungHeThong u
                   JOIN PhanCongGiangVien p ON p.giang_vien_id = u.user_id
                   WHERE u.user_id = %s AND u.is_active AND u.vai_tro = 'giang_vien'""",
                (uid,))
            classes = tuple(row[0] for row in cur.fetchall())
            if not classes:
                raise HTTPException(403, "Chưa có phân công lớp hợp lệ")
            sid = _verified_session_id(auth.credentials, uid)
            platform = x_faceid_platform if x_faceid_platform in ("Windows", "Linux", "macOS") else "Other"
            session = _track_session(cur, uid, sid, platform)
            conn.commit()
    except psycopg2.Error:
        raise HTTPException(503, "Không thể kiểm tra phân công giảng viên") from None
    return Teacher(uid, classes, session=session)


def _profile_session(conn, cur, uid, auth):
    sid = _verified_session_id(auth.credentials, uid)
    session = _track_session(cur, uid, sid, "FastAPI")
    conn.commit()
    return session


def current_reviewer(auth: HTTPAuthorizationCredentials | None = Depends(HTTPBearer(auto_error=False))):
    uid = _verify_supabase_uid(auth)
    try:
        with closing(get_connection()) as conn, conn.cursor() as cur:
            cur.execute("""SELECT 1 FROM NguoiDungHeThong WHERE user_id=%s AND is_active
                           AND vai_tro IN ('dev_admin','giang_vien')""", (uid,))
            if not cur.fetchone():
                raise HTTPException(403, "Không có quyền xem yêu cầu")
            return Reviewer(uid, session=_profile_session(conn, cur, uid, auth))
    except psycopg2.Error:
        raise HTTPException(503, "Không thể kiểm tra phiên duyệt") from None


def current_admin(auth: HTTPAuthorizationCredentials | None = Depends(HTTPBearer(auto_error=False))):
    uid = _verify_supabase_uid(auth)
    try:
        with closing(get_connection()) as conn, conn.cursor() as cur:
            cur.execute(
                """SELECT 1 FROM NguoiDungHeThong
                   WHERE user_id = %s AND is_active AND vai_tro = 'dev_admin'""",
                (uid,),
            )
            if cur.fetchone() is not None:
                return AdminUser(uid, session=_profile_session(conn, cur, uid, auth))
    except psycopg2.Error:
        raise HTTPException(503, "Không thể kiểm tra quyền quản trị viên") from None
    raise HTTPException(403, "Chỉ quản trị viên đang hoạt động mới được thực hiện thao tác này")


def current_student(auth: HTTPAuthorizationCredentials | None = Depends(HTTPBearer(auto_error=False))):
    uid = _verify_supabase_uid(auth)
    try:
        with closing(get_connection()) as conn, conn.cursor() as cur:
            cur.execute(
                """SELECT s.id, s.ma_sv FROM NguoiDungHeThong u
                   JOIN SinhVien s ON s.user_id = u.user_id
                   WHERE u.user_id = %s AND u.is_active AND u.vai_tro = 'sinh_vien'""",
                (uid,),
            )
            row = cur.fetchone()
            if row:
                return StudentUser(uid, row[0], row[1], session=_profile_session(conn, cur, uid, auth))
    except psycopg2.Error:
        raise HTTPException(503, "Không thể kiểm tra hồ sơ sinh viên") from None
    raise HTTPException(403, "Tài khoản sinh viên chưa được kích hoạt hoặc chưa liên kết hồ sơ")


TeacherDep = Annotated[Teacher, Depends(current_teacher)]
AdminDep = Annotated[AdminUser, Depends(current_admin)]
StudentDep = Annotated[StudentUser, Depends(current_student)]
