import sys
import sqlite3
import tempfile
import unittest
from pathlib import Path

import numpy as np
from cryptography.fernet import Fernet

sys.path.insert(
    0, str(Path(__file__).resolve().parents[1] / "FaceID-Client")
)

from local_attendance_core import (  # pyright: ignore[reportMissingImports]
    MODEL_VERSION,
    CachedStudent,
    CachedSession,
    ExtractedFace,
    LocalAttendanceCore,
    LocalAttendanceStore,
    sync_pending_attendance,
)


class FakeExtractor:
    def __init__(self, faces):
        self.faces = faces
        self.last_image_shape = None

    def extract(self, image):
        self.last_image_shape = image.shape
        return self.faces


class LocalAttendanceCoreTests(unittest.TestCase):
    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory()
        self.database_path = Path(self.temp_dir.name) / "attendance.sqlite3"
        self.key = Fernet.generate_key()
        self.store = LocalAttendanceStore(self.database_path, self.key)
        self.student_vector = np.zeros(512, dtype=np.float32)
        self.student_vector[0] = 1.0
        self.store.replace_student_cache(
            [
                CachedStudent(
                    sinh_vien_id="student-1",
                    ma_sv="SV001",
                    ho_ten="Nguyen Van A",
                    embedding=self.student_vector,
                    vector_version=MODEL_VERSION,
                )
            ]
        )
        self.store.replace_session_cache(
            [CachedSession("12", "class-1", "2026-11-12", "08:00")]
        )

    def tearDown(self):
        self.temp_dir.cleanup()

    def test_match_records_one_pending_attendance(self):
        core = LocalAttendanceCore(
            self.store,
            FakeExtractor(
                [ExtractedFace(self.student_vector, [1, 2, 30, 40], 0.99)]
            ),
        )

        result = core.process_frame(12, np.zeros((48, 48, 3), dtype=np.uint8))

        self.assertEqual(result["ket_qua"][0]["ket_qua"], "thanh_cong")
        self.assertEqual(result["ket_qua"][0]["ma_sv"], "SV001")
        pending = self.store.get_pending_attendance()
        self.assertEqual(len(pending), 1)
        self.assertEqual(pending[0]["ca_hoc_id"], "12")
        self.assertEqual(pending[0]["trang_thai"], "co_mat")

    def test_duplicate_match_does_not_create_second_attendance(self):
        core = LocalAttendanceCore(
            self.store,
            FakeExtractor(
                [ExtractedFace(self.student_vector, [1, 2, 30, 40], 0.99)]
            ),
        )

        first = core.process_frame(12, np.zeros((48, 48, 3)))
        second = core.process_frame(12, np.zeros((48, 48, 3)))

        self.assertEqual(first["ket_qua"][0]["ket_qua"], "thanh_cong")
        self.assertEqual(second["ket_qua"][0]["ket_qua"], "da_diem_danh_roi")
        self.assertEqual(len(self.store.get_pending_attendance()), 1)

    def test_stranger_is_not_recorded(self):
        stranger_vector = np.zeros(512, dtype=np.float32)
        stranger_vector[1] = 1.0
        core = LocalAttendanceCore(
            self.store,
            FakeExtractor(
                [ExtractedFace(stranger_vector, [1, 2, 30, 40], 0.99)]
            ),
        )

        result = core.process_frame(12, np.zeros((48, 48, 3)))

        self.assertEqual(result["ket_qua"][0]["ket_qua"], "khong_du_giong")
        self.assertFalse(result["ket_qua"][0]["nhan_dien"])
        self.assertEqual(self.store.get_pending_attendance(), [])

    def test_incompatible_vector_version_is_rejected_without_clearing_cache(self):
        with self.assertRaises(ValueError):
            self.store.replace_student_cache(
                [
                    CachedStudent(
                        sinh_vien_id="student-2",
                        ma_sv="SV002",
                        ho_ten="Nguyen Van B",
                        embedding=self.student_vector,
                        vector_version="different-model",
                    )
                ]
            )

        self.assertEqual(
            [student.ma_sv for student in self.store.get_cached_students()],
            ["SV001"],
        )

    def test_uncached_session_is_rejected(self):
        core = LocalAttendanceCore(
            self.store,
            FakeExtractor(
                [ExtractedFace(self.student_vector, [1, 2, 30, 40], 0.99)]
            ),
        )

        with self.assertRaisesRegex(ValueError, "chưa được cache"):
            core.process_frame(99, np.zeros((48, 48, 3)))

        self.assertEqual(self.store.get_pending_attendance(), [])

    def test_existing_cache_with_old_version_is_rejected(self):
        connection = sqlite3.connect(self.database_path)
        try:
            connection.execute(
                "UPDATE cached_students SET vector_version = ?",
                ("old-model-version",),
            )
            connection.commit()
        finally:
            connection.close()

        with self.assertRaisesRegex(ValueError, "không tương thích"):
            self.store.get_cached_students()

    def test_two_rounds_dau_gio_and_cuoi_gio_are_recorded_independently(self):
        core = LocalAttendanceCore(
            self.store,
            FakeExtractor(
                [ExtractedFace(self.student_vector, [1, 2, 30, 40], 0.99)]
            ),
        )
        r1 = core.process_frame(12, np.zeros((48, 48, 3)), loai_dot="dau_gio")
        r2 = core.process_frame(12, np.zeros((48, 48, 3)), loai_dot="cuoi_gio")
        r3 = core.process_frame(12, np.zeros((48, 48, 3)), loai_dot="cuoi_gio")

        self.assertEqual(r1["ket_qua"][0]["ket_qua"], "thanh_cong")
        self.assertEqual(r2["ket_qua"][0]["ket_qua"], "thanh_cong")
        self.assertEqual(r3["ket_qua"][0]["ket_qua"], "da_diem_danh_roi")
        pending = self.store.get_pending_attendance()
        self.assertEqual(len(pending), 2)
        self.assertEqual({p["loai_dot"] for p in pending}, {"dau_gio", "cuoi_gio"})

    def test_legacy_sqlite_schema_migrates_safely_to_two_rounds(self):
        legacy_path = Path(self.temp_dir.name) / "legacy.sqlite3"
        conn = sqlite3.connect(legacy_path)
        try:
            conn.executescript(
                """
                CREATE TABLE cached_students (
                    sinh_vien_id TEXT PRIMARY KEY, ma_sv TEXT NOT NULL, ho_ten TEXT NOT NULL,
                    embedding_encrypted BLOB NOT NULL, vector_version TEXT NOT NULL, updated_at TEXT NOT NULL
                );
                CREATE TABLE cached_sessions (
                    ca_hoc_id TEXT PRIMARY KEY, lop_id TEXT NOT NULL, ngay TEXT NOT NULL,
                    gio_bat_dau TEXT NOT NULL, gio_ket_thuc TEXT
                );
                CREATE TABLE local_attendance (
                    id INTEGER PRIMARY KEY, request_id TEXT NOT NULL UNIQUE, ca_hoc_id TEXT NOT NULL,
                    sinh_vien_id TEXT NOT NULL, thoi_gian TEXT NOT NULL,
                    trang_thai TEXT NOT NULL CHECK (trang_thai = 'co_mat'),
                    sync_status TEXT NOT NULL DEFAULT 'pending' CHECK (sync_status IN ('pending', 'synced')),
                    UNIQUE (ca_hoc_id, sinh_vien_id)
                );
                INSERT INTO cached_sessions VALUES ('12', '1', '2026-11-12', '08:00', NULL);
                INSERT INTO local_attendance (request_id, ca_hoc_id, sinh_vien_id, thoi_gian, trang_thai)
                VALUES ('req-old-1', '12', 'student-1', '2026-11-12T08:05:00Z', 'co_mat');
                """
            )
            conn.commit()
        finally:
            conn.close()

        upgraded = LocalAttendanceStore(legacy_path, self.key)
        self.assertTrue(upgraded.record_attendance("12", "student-1", loai_dot="cuoi_gio", ma_sv="SV001"))
        self.assertFalse(upgraded.record_attendance("12", "student-1", loai_dot="dau_gio", ma_sv="SV001"))
        self.assertEqual(len(upgraded.get_pending_attendance()), 2)

    def test_record_attendance_by_code_works_with_and_without_biometric_cache(self):
        hit = self.store.record_attendance_by_code(12, "sv001", loai_dot="dau_gio")
        self.assertEqual(hit["ho_ten"], "Nguyen Van A")
        self.assertFalse(hit["da_co_trong_hang_cho"])
        dup = self.store.record_attendance_by_code(12, "SV001", loai_dot="dau_gio")
        self.assertTrue(dup["da_co_trong_hang_cho"])

        # Student not in biometric cache still records cleanly by student code.
        fallback = self.store.record_attendance_by_code(12, "SV999", loai_dot="cuoi_gio")
        self.assertEqual(fallback["ma_sv"], "SV999")
        self.assertFalse(fallback["da_co_trong_hang_cho"])
        self.assertEqual(len(self.store.get_pending_attendance()), 2)

    def test_tied_face_match_is_rejected_as_khong_ro_danh_tinh(self):
        self.store.replace_student_cache(
            [
                CachedStudent("s1", "SV001", "An", self.student_vector, MODEL_VERSION),
                CachedStudent("s2", "SV002", "Binh", self.student_vector, MODEL_VERSION),
            ]
        )
        core = LocalAttendanceCore(
            self.store,
            FakeExtractor([ExtractedFace(self.student_vector, [1, 2, 30, 40], 0.99)]),
        )
        result = core.process_frame(12, np.zeros((48, 48, 3)))
        self.assertFalse(result["ket_qua"][0]["nhan_dien"])
        self.assertEqual(result["ket_qua"][0]["ket_qua"], "khong_ro_danh_tinh")
        self.assertEqual(self.store.get_pending_attendance(), [])

    def test_sync_pending_attendance_marks_synced_and_preserves_failed_rows(self):
        self.store.record_attendance_by_code(12, "SV001", loai_dot="dau_gio")
        self.store.record_attendance_by_code(12, "SV002", loai_dot="cuoi_gio")
        sent = []

        def fake_send(ca_id, loai_dot, ma_sv):
            if loai_dot == "cuoi_gio":
                raise ValueError("Lượt cuối giờ chưa mở")
            sent.append((ca_id, loai_dot, ma_sv))
            return {"ho_ten": "Nguyen Van A", "da_co_trong_hang_cho": False}

        summary = sync_pending_attendance(self.store, fake_send)
        self.assertEqual(summary["tong"], 2)
        self.assertEqual(summary["thanh_cong"], 1)
        self.assertEqual(len(summary["loi"]), 1)
        self.assertEqual(summary["con_cho"], 1)
        self.assertEqual(sent, [(12, "dau_gio", "SV001")])

    def test_clear_biometric_cache_removes_vectors_but_keeps_pending_attendance(self):
        self.store.record_attendance_by_code(12, "SV001", loai_dot="dau_gio")
        self.store.clear_biometric_cache()
        summary = self.store.cache_summary()
        self.assertEqual(summary["students"], 0)
        self.assertEqual(summary["sessions"], 0)
        self.assertEqual(summary["pending"], 1)


if __name__ == "__main__":
    unittest.main()
