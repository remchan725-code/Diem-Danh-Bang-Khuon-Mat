"""Kiểm tra danh tính với Supabase Auth và phân quyền theo ca học."""
import os
from dataclasses import dataclass
from typing import Annotated
from uuid import UUID

import requests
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
        meta = user.get("app_metadata")
    except (requests.RequestException, ValueError, TypeError, KeyError, AttributeError):
        raise unavailable from None

    # user_metadata có thể do người dùng tự sửa.
    if not isinstance(meta, dict) or meta.get("vai_tro") != "giang_vien" or meta.get("is_active") is not True:
        raise HTTPException(403, "Cần tài khoản giảng viên đang hoạt động")
    classes = meta.get("lop_ids")
    if not isinstance(classes, list) or not classes or not all(type(i) is int and 0 < i <= 2147483647 for i in classes):
        raise HTTPException(403, "Chưa có phân công lớp hợp lệ")
    return Teacher(uid, tuple(classes))


TeacherDep = Annotated[Teacher, Depends(current_teacher)]
