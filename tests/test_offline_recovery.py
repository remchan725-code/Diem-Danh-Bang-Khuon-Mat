import os
import sys
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import Mock, patch
import requests
from cryptography.fernet import Fernet

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "FaceID-Client"))
import api_client
from local_attendance_core import CachedSession, LocalAttendanceStore, default_database_path, sync_pending_attendance
from offline_recovery import review, restore


class RecoveryTests(unittest.TestCase):
    def setUp(self):
        root = self.enterContext(TemporaryDirectory())
        self.enterContext(patch.dict(os.environ, LOCALAPPDATA=root))
        self.scope = ("session", "a" * 64)
        self.key = Fernet.generate_key()
        self.store = LocalAttendanceStore(default_database_path(owner=self.scope[1]), self.key)
        self.path = Path(root) / "DiemDanhBangKhuonMat" / "attendance.sqlite3"
        self.old = LocalAttendanceStore(self.path, self.key)
        self.old.replace_session_cache([CachedSession("1", "2", "2027-01-02", "08:00")])
        self.old.record_attendance_by_code("1", "qa1")
        self.original = self.path.read_bytes()
        self.student = dict(id=11, ma_sv="QA1", loai_dot="dau_gio", hang_cho=False, lich_su=False,
                            mo_luc="2027-01-02T08:00:00+07:00")
        self.snapshot = dict(ca_hoc_id=1, lop_id=2, ngay="2027-01-02", gio_bat_dau="08:00:00",
                             rows=[self.student])

    def choices(self):
        return review(self.store, self.scope, 1, self.snapshot)[0]

    def apply(self, selected):
        restore(self.store, self.scope, selected, self.snapshot, lambda: self.scope)

    def test_copy_once_across_accounts(self):
        selected, = self.choices()
        self.assertFalse((self.path.parent / "recovery.sqlite3").exists())
        self.assertEqual(self.store.get_pending_attendance(), [])
        self.apply(selected)
        saved, = self.store.get_pending_attendance()
        self.assertEqual(saved["request_id"], selected.request)
        self.assertEqual(saved["thoi_gian"], selected.timestamp)
        self.assertEqual(saved["ma_sv"], "QA1")
        with self.assertRaises(ValueError):
            self.apply(selected)
        other = ("other", "b" * 64)
        second = LocalAttendanceStore(default_database_path(owner=other[1]), self.key)
        self.assertEqual(review(second, other, 1, self.snapshot)[0], [])
        self.assertEqual(self.path.read_bytes(), self.original)

    def prepare_sync(self):
        selected, = self.choices()
        self.apply(selected)
        self.store = LocalAttendanceStore(self.store.database_path, self.key)
        self.enterContext(patch.multiple(api_client, _access="qa", _expires=float("inf"),
                                         BASE_URL="http://127.0.0.1"))
        self.request = self.enterContext(patch.object(api_client.requests, "request"))
        self.key_fields = dict(request_id=selected.request, ca_hoc_id=1, loai_dot="dau_gio", sinh_vien_id=11)
        saved, = self.store.get_pending_attendance()
        self.assertEqual(saved["recovered_opened"], selected.opened)

    def reply(self, status, **changes):
        response = Mock(status_code=200)
        response.json.return_value = dict(self.key_fields, trang_thai=status, **changes)
        return response

    def sync(self):
        manual = Mock()
        result = sync_pending_attendance(self.store, manual, recover_fn=api_client.dong_bo_phuc_hoi,
                                         stop_on=(api_client.SessionEnded, api_client.SessionChanged))
        manual.assert_not_called()
        return result

    def test_lost_ack_reads_receipt_instead_of_replaying(self):
        self.prepare_sync()
        self.request.side_effect = [self.reply("chua_nhan"), requests.Timeout(), self.reply("da_nhan")]
        result = self.sync()
        self.assertEqual((result["con_cho"], result["da_nhan_truoc"]), (0, 1))
        bodies = [call.kwargs["json"] for call in self.request.call_args_list]
        self.assertEqual([b["chi_kiem_tra"] for b in bodies], [True, False, True])
        for body in bodies:
            self.assertEqual(body["mo_luc"], self.student["mo_luc"])
            self.assertEqual(body["request_id"], self.key_fields["request_id"])

    def test_recovery_check_only_never_writes(self):
        from sync_exceptions import reconcile
        self.prepare_sync()
        row, = self.store.get_pending_attendance()
        self.request.side_effect = [self.reply("chua_nhan"), self.reply("da_nhan")]
        self.assertFalse(reconcile(row)[1])
        self.assertTrue(reconcile(row)[1])
        self.assertTrue(all(c.kwargs["json"]["chi_kiem_tra"] for c in self.request.call_args_list))

    def test_hold_survives_restart_and_prevents_batch_send(self):
        self.prepare_sync()
        row, = self.store.get_pending_attendance()
        self.store.record_sync_event(row, "Tạm giữ", "Kiểm tra", "Chờ xác minh", held=True)
        self.store = LocalAttendanceStore(self.store.database_path, self.key)
        with self.assertRaises(ValueError):
            self.store.record_sync_event(row, "Cũ", "stale", synced=True)
        self.assertEqual(self.sync()["tam_giu"], 1)
        self.request.assert_not_called()
        self.assertEqual(self.store.sync_history()[0]["reason"], "Chờ xác minh")
        other = LocalAttendanceStore(default_database_path(owner="b" * 64), self.key)
        self.assertEqual(other.sync_history(), [])

    def test_manual_conflict_does_not_resend_or_guess_receipt(self):
        from sync_exceptions import reconcile
        row, = self.old.get_pending_attendance()
        self.student["hang_cho"] = True
        with patch.object(api_client, "doi_soat_ngoai_tuyen", return_value=self.snapshot), \
             patch.object(api_client, "gui_ma_sv") as send:
            self.assertFalse(reconcile(row, retry=True)[1])
            self.old.record_sync_event(row, "Lỗi", "Chưa rõ kết quả")
            result = sync_pending_attendance(self.old, send, recheck_fn=reconcile)
            self.assertEqual(result["tam_giu"], 1)
            self.assertTrue(self.old.get_pending_attendance()[0]["held"])
            send.assert_not_called()

    def test_unknown_delivery_stays_pending_until_next_check(self):
        self.prepare_sync()
        self.request.side_effect = [self.reply("chua_nhan"), Mock(status_code=503),
                                    self.reply("chua_nhan"), self.reply("da_nhan")]
        self.assertEqual(self.sync()["con_cho"], 1)
        self.assertEqual(self.sync()["con_cho"], 0)
        self.assertEqual(self.request.call_count, 4)

    def test_wrong_receipt_and_changed_round_do_not_mark_synced(self):
        self.prepare_sync()
        conflict = Mock(status_code=409)
        conflict.json.return_value = {"detail": "reopened"}
        self.request.side_effect = [self.reply("da_nhan", sinh_vien_id=13), self.reply("chua_nhan"),
                                    conflict, self.reply("chua_nhan"), self.reply("da_them")]
        self.assertEqual(self.sync()["con_cho"], 1)
        self.assertEqual(self.sync()["con_cho"], 1)
        self.assertEqual(self.sync()["con_cho"], 0)
        self.assertEqual(self.request.call_count, 5)

    def test_old_claim_without_round_never_falls_back_to_manual(self):
        self.prepare_sync()
        with self.store._connect() as db:
            db.execute("DROP TABLE recovery_rounds")
        self.store = LocalAttendanceStore(self.store.database_path, self.key)
        self.assertEqual(self.sync()["con_cho"], 1)
        self.request.assert_not_called()

    def test_changed_scope_rolls_back_both_files(self):
        selected, = self.choices()
        with self.assertRaises(ValueError):
            restore(self.store, self.scope, selected, self.snapshot, lambda: None)
        self.assertEqual(self.store.get_pending_attendance(), [])
        self.apply(selected)

    def test_simultaneous_claims_from_two_accounts(self):
        from concurrent.futures import ThreadPoolExecutor
        from threading import Barrier

        selected, = self.choices()
        other = ("other", "b" * 64)
        second = LocalAttendanceStore(default_database_path(owner=other[1]), self.key)
        barrier = Barrier(2, timeout=5)

        def simultaneous_review(*args):
            result = review(*args)
            barrier.wait()
            return result

        def attempt(store, scope):
            try:
                restore(store, scope, selected, self.snapshot, lambda: scope)
                return True
            except ValueError as exc:
                self.assertIn("đã được phục hồi", str(exc))
                return False

        with patch("offline_recovery.review", simultaneous_review), ThreadPoolExecutor(2) as pool:
            tasks = [pool.submit(attempt, self.store, self.scope), pool.submit(attempt, second, other)]
            self.assertEqual(sum(task.result() for task in tasks), 1)
        self.assertEqual(self.store.cache_summary()["pending"] + second.cache_summary()["pending"], 1)
        self.assertEqual(self.path.read_bytes(), self.original)

    def test_recheck_queue_history_reopen_and_schedule(self):
        selected, = self.choices()
        for field, value in [("hang_cho", True), ("lich_su", True), ("mo_luc", None),
                             ("mo_luc", "reopened"), ("ma_sv", "QA2"), ("id", 12)]:
            with patch.dict(self.student, {field: value}), self.assertRaises(ValueError):
                self.apply(selected)
        with patch.dict(self.snapshot, lop_id=3):
            self.assertEqual(self.choices(), [])
        with patch.dict(self.snapshot, rows=[self.student, self.student]):
            self.assertEqual(self.choices(), [])
        self.assertEqual(self.store.get_pending_attendance(), [])
        self.assertEqual(self.path.read_bytes(), self.original)

    def test_already_synced_in_personal_store(self):
        self.store.record_attendance("1", "11", ma_sv="QA1")
        self.store.mark_attendance_synced([self.store.get_pending_attendance()[0]["request_id"]])
        self.assertEqual(self.choices(), [])

    def test_two_legacy_ids_for_same_code_are_ambiguous(self):
        self.old.record_attendance("1", "11", ma_sv="QA1")
        self.assertEqual(self.choices(), [])

    def test_legacy_missing_round_is_not_migrated(self):
        with self.old._connect() as db:
            db.execute("ALTER TABLE local_attendance RENAME COLUMN loai_dot TO old_kind")
        before = self.path.read_bytes()
        self.assertEqual(self.choices(), [])
        self.assertEqual(self.path.read_bytes(), before)

    def test_missing_file_not_created(self):
        self.path.rename(self.path.with_suffix(".bak"))
        self.assertEqual(self.choices(), [])
        self.assertFalse(self.path.exists())

    def test_source_changed_while_confirming(self):
        selected, = self.choices()
        self.old.mark_attendance_synced([selected.request])
        with self.assertRaises(ValueError):
            self.apply(selected)
        self.assertEqual(self.store.cache_summary()["pending"], 0)

