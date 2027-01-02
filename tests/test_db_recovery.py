import sys
import unittest
from pathlib import Path
from unittest.mock import MagicMock, patch

import psycopg2

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "FaceID-Backend"))
import db


class RecoveryTests(unittest.TestCase):
    def setUp(self):
        self.pool = MagicMock(maxconn=2)
        self.enterContext(patch.object(db, "_scan_pool", self.pool))

    def test_dead_handles_before_live_connection(self):
        stale, closed, live = (MagicMock(closed=0) for _ in range(3))
        stale.cursor.return_value.__enter__.return_value.execute.side_effect = psycopg2.OperationalError()
        closed.cursor.side_effect = psycopg2.InterfaceError()
        self.pool.getconn.side_effect = [stale, closed, live]
        with db.scan_connection(None) as conn:
            self.assertIs(conn, live)
        self.assertEqual([c.kwargs["close"] for c in self.pool.putconn.call_args_list],
                         [True, True, False])

    def test_outage_has_finite_budget(self):
        self.pool.getconn.return_value.cursor.side_effect = psycopg2.OperationalError()
        with self.assertRaises(psycopg2.OperationalError):
            with db.scan_connection(None):
                self.fail("unavailable connection handed to caller")
        self.assertEqual(self.pool.getconn.call_count, 3)
        self.assertEqual(self.pool.putconn.call_count, 3)

    def test_pool_exhaustion_does_not_open_extra_connections(self):
        self.pool.getconn.side_effect = db.PoolError()
        with self.assertRaises(psycopg2.OperationalError):
            with db.scan_connection(None):
                self.fail("pool bypassed")
        self.pool.getconn.assert_called_once()
        self.pool.putconn.assert_not_called()

    def test_no_replay_on_commit_failure(self):
        conn = self.pool.getconn.return_value
        conn.commit.side_effect = psycopg2.OperationalError()
        with self.assertRaises(psycopg2.OperationalError):
            with db.scan_connection(None) as active:
                active.closed = 1
                active.commit()
        self.pool.getconn.assert_called_once()
        conn.commit.assert_called_once()
        self.pool.putconn.assert_called_once_with(conn, close=True)

    def test_cooldown_stops_before_pool_checkout(self):
        with patch.object(db, "_retry_at", float("inf")):
            with self.assertRaises(db.DatabaseStalled):
                with db.scan_connection(None):
                    self.fail("cooldown bypassed")
        self.pool.getconn.assert_not_called()

    def test_failed_rollback_releases_slot(self):
        conn = self.pool.getconn.return_value
        conn.closed = 0
        conn.rollback.side_effect = db.DatabaseStalled()
        with self.assertRaises(db.DatabaseStalled):
            with db.scan_connection(None):
                pass
        self.pool.putconn.assert_called_once_with(conn, close=True)

    def test_io_deadline_discards_without_retry(self):
        conn = self.pool.getconn.return_value
        conn.cursor.side_effect = db.DatabaseStalled()
        with self.assertRaises(db.DatabaseStalled):
            with db.scan_connection(None):
                self.fail("stalled handle handed to caller")
        self.pool.getconn.assert_called_once()
        self.pool.putconn.assert_called_once_with(conn, close=True)

    def test_database_options_keep_schema(self):
        config = db._timeouts({"options": "-c search_path=qa,public"})
        self.assertEqual(config["options"], f"-c search_path=qa,public -c statement_timeout={db.SQL_MS}")

    def test_callback_restored_after_shutdown(self):
        previous = db.extensions.get_wait_callback()
        with db.database_deadlines():
            self.assertIs(db.extensions.get_wait_callback(), db._wait)
        self.assertIs(db.extensions.get_wait_callback(), previous)
