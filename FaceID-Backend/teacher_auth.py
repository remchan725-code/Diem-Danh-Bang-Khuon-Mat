"""Kiểm tra danh tính với Supabase Auth và phân quyền theo ca học."""
import os
from contextlib import closing
from dataclasses import dataclass
from typing import Annotated
from uuid import UUID

import requests
import psycopg2
from db import get_connection
from fastapi import Depends, HTTPException
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer


@dataclass(frozen=True)
class Teacher:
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
        # Kiểm tra lại sau khi chờ AI hoặc khóa ca. Giữ phân công đến cuối giao dịch.
        cur.execute(
            """SELECT 1 FROM NguoiDungHeThong u
               JOIN PhanCongGiangVien p ON p.giang_vien_id = u.user_id
               WHERE u.user_id = %s AND u.is_active AND u.vai_tro = 'giang_vien'
                 AND p.lop_id = %s FOR SHARE OF u, p""", (self.uid, row[0]))
        if not cur.fetchone():
            raise HTTPException(403, "Phân công giảng viên không còn hiệu lực")
        return row[0]


def current_teacher(auth: HTTPAuthorizationCredentials | None = Depends(HTTPBearer(auto_error=False))):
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
        uid = str(UUID(user["id"]))
    except (requests.RequestException, ValueError, TypeError, KeyError, AttributeError):
        raise unavailable from None

    try:
        with closing(get_connection()) as conn, conn.cursor() as cur:
            cur.execute(
                """SELECT p.lop_id FROM NguoiDungHeThong u
                   JOIN PhanCongGiangVien p ON p.giang_vien_id = u.user_id
                   WHERE u.user_id = %s AND u.is_active AND u.vai_tro = 'giang_vien'""",
                (uid,))
            classes = tuple(row[0] for row in cur.fetchall())
    except psycopg2.Error:
        raise HTTPException(503, "Không thể kiểm tra phân công giảng viên") from None
    if not classes:
        raise HTTPException(403, "Chưa có phân công lớp hợp lệ")
    return Teacher(uid, classes)


TeacherDep = Annotated[Teacher, Depends(current_teacher)]
