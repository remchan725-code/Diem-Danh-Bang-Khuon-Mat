"""Run only from npm run test:mixed against its disposable PostgreSQL."""
import base64
import os
import sys
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from pathlib import Path
from queue import Queue
from threading import Barrier, Event, local
from time import perf_counter, sleep
from unittest.mock import Mock, patch
from uuid import uuid4

import numpy as np
import psycopg2
from cryptography.fernet import Fernet
from fastapi.testclient import TestClient

if __name__ != "__main__" or not __debug__ or len(sys.argv) != 2 or not os.getenv("DB_PASSWORD"):
    raise SystemExit("Use npm run test:mixed with assertions enabled")
os.environ.update(DB_HOST="127.0.0.1", DB_PORT=str(int(sys.argv[1])), DB_NAME="postgres",
                  DB_USER="postgres", DB_SSLMODE="disable", FACE_SCAN_POOL_SIZE="8",
                  FACE_DB_MAX_REQUESTS="8", FACE_DB_STATEMENT_MS="2000", FACE_DB_IO_MS="4000",
                  FERNET_KEY=Fernet.generate_key().decode())
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "FaceID-Backend"))
import main
import teacher_auth
import db
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "FaceID-Client"))
import api_client

uid = str(uuid4())
tokens = [str(uuid4()) for _ in range(8)]
vectors = np.random.default_rng(123).normal(size=(80, 512)).astype("float32")


def detect(encoded, *, check_passive):
    assert check_passive
    index, reject = base64.b64decode(encoded)
    return [dict(vector=vectors[index], bbox=[0, 0, 90, 90],
                 nose_offset=0, pad_real=.1 if reject else .9)]


teacher_auth._verify_supabase_uid = lambda auth: uid
teacher_auth._verified_session_id = lambda token, owner: token
main.ai_core_client.process_frame = detect
main.head_challenge = None
main.PAD_THRESHOLD = .5


def connect():
    conn = psycopg2.connect(**db.DB_CONFIG, connect_timeout=5)
    conn.autocommit = True
    return conn


def seed(cur):
    cur.execute("SELECT count(*) FROM phiengiangvien WHERE platform='load'")
    assert cur.fetchone() == (200000,)
    for setting in ("fsync", "synchronous_commit"):
        cur.execute("SHOW " + setting)
        assert cur.fetchone() == ("on",)
    cur.execute("""
        CREATE TABLE NguoiDungHeThong(user_id uuid PRIMARY KEY, vai_tro text, is_active boolean);
        CREATE TABLE PhanCongGiangVien(giang_vien_id uuid, lop_id int);
        CREATE TABLE NhatKyQuanTri(nguoi_thuc_hien uuid,hanh_dong text,doi_tuong text,
                                  doi_tuong_id text,ly_do text,thong_tin_thay_doi jsonb);
        INSERT INTO LopHoc(ten_lop) VALUES ('QA');
        INSERT INTO NguoiDungHeThong VALUES (%s,'giang_vien',true);
        INSERT INTO PhanCongGiangVien VALUES (%s,1);
        INSERT INTO CaHoc(lop_id,ngay,gio_bat_dau,gio_ket_thuc)
        SELECT 1,current_date+i,'08:00','09:00' FROM generate_series(1,6) i
    """, (uid, uid))
    cur.executemany("INSERT INTO auth.sessions VALUES (%s,%s)", [(t, uid) for t in tokens])
    ring = main.KeyRing()
    cur.executemany("INSERT INTO SinhVien(ma_sv,ho_ten,lop_id,vector_khuon_mat,vector_version) "
                    "VALUES (%s,%s,1,%s,%s)",
                    [(f"QA{i}", f"Fake {i}", ring.seal(v), main.MODEL_VERSION)
                     for i, v in enumerate(vectors)])
    cur.execute("SELECT faceid_security.maintain()")
    assert cur.fetchone() == ("ok",)
    cur.execute("SELECT report->>'closed' FROM faceid_security.maintenance")
    assert cur.fetchone() == ("1000",)


def headers(i):
    return {"Authorization": "Bearer " + tokens[i % 8]}


def change(ca, action, expected=200):
    response = client.post(f"/api/v1/ca-hoc/{ca}/dot-diem-danh/dau_gio/{action}", headers=headers(0))
    assert response.status_code == expected, (response.status_code, response.text)
    return response.json()


def scan(ca, i, gate=None, duplicate=False, loai="dau_gio"):
    reject = i % 5 == 0
    payload = dict(device_id=f"qa-{i % 8}", ca_hoc_id=ca, loai_dot=loai,
                   frame_base64=base64.b64encode(bytes([i, reject])).decode())
    if gate:
        gate.wait()
    start = perf_counter()
    response = client.post("/api/v1/diem-danh", json=payload, headers=headers(i))
    end = perf_counter()
    assert response.status_code == 200, (response.status_code, response.text)
    row, = response.json()["ket_qua"]
    if reject:
        assert row["ket_qua"] == "khong_dat_pad", row
    else:
        assert row["ket_qua"] == ("da_vao_hang_cho" if duplicate else "cho_giang_vien_xac_nhan"), row
        assert row["sinh_vien_id"] == i + 1
    return start, end


def maintain(ready, stop):
    intervals = []
    with closing(connect()) as conn, conn.cursor() as cur:
        cur.execute("SET ROLE faceid_maintenance")
        while not stop.is_set():
            start = perf_counter()
            ready.set()
            cur.execute("SELECT faceid_security.maintain()")
            assert cur.fetchone() == ("ok",)
            intervals.append((start, perf_counter()))
    return intervals


def confirm(cur, ca, dot, expected):
    cur.execute("SELECT sinh_vien_id FROM HangChoDiemDanh WHERE dot_diem_danh_id=%s "
                "AND trang_thai='cho_xac_nhan' ORDER BY 1", (dot,))
    assert [r[0] for r in cur] == expected
    assert change(ca, "xac-nhan")["xac_nhan"] == len(expected)
    cur.execute("SELECT sinh_vien_id FROM LichSuDiemDanh WHERE ca_hoc_id=%s AND dau_gio ORDER BY 1", (ca,))
    assert [r[0] for r in cur] == expected


def benchmark(cur):
    samples = {False: [], True: []}
    for ca in range(1, 6):
        dot = change(ca, "mo")["id"]
        mixed = ca in (3, 4)
        ready, stop = Event(), Event()
        if mixed:
            task = workers.submit(maintain, ready, stop)
        scans = []
        try:
            if mixed:
                assert ready.wait(10)
            for offset in range(0, 80, 8):
                gate = Barrier(8, timeout=15)
                scans.extend(workers.map(lambda i: scan(ca, i, gate), range(offset, offset + 8)))
        finally:
            stop.set()
        runs = task.result() if mixed else []
        overlap = sum(any(a < end and b > start for a, b in runs) for start, end in scans)
        assert not mixed or overlap > 0
        confirm(cur, ca, dot, [i + 1 for i in range(80) if i % 5])
        print(f"ca={ca} maintenance={len(runs)} overlap={overlap}/80")
        if ca != 1:
            samples[mixed].append(scans)
    for mixed, batches in samples.items():
        duration = sum(max(b for a, b in batch) - min(a for a, b in batch) for batch in batches)
        ms = [1000 * (b - a) for batch in batches for a, b in batch]
        p50, p95 = np.percentile(ms, [50, 95])
        print(f"mixed={mixed} n={len(ms)} p50={p50:.2f}ms p95={p95:.2f}ms rate={len(ms)/duration:.2f}/s")


def snapshot(cur):
    data = {}
    for table in ("dotdiemdanh", "hangchodiemdanh", "lichsudiemdanh", "nhatkyxacthuc"):
        cur.execute(f"SELECT * FROM {table} ORDER BY id")
        data[table] = cur.fetchall()
    cur.execute("SELECT count(*),count(ended_at) FROM phiengiangvien WHERE platform='load'")
    assert cur.fetchone() == (200000, 199000)
    cur.execute("SELECT count(*) FROM phiengiangvien WHERE user_id=%s AND ended_at IS NULL", (uid,))
    assert cur.fetchone() == (8,)
    return data


def probe(i):
    return client.get("/api/v1/lop-hoc", headers=headers(i)).status_code


def test_close_failure(cur):
    path = "/api/v1/ca-hoc/6/dot-diem-danh"

    def state():
        response = client.get(path, headers=headers(0))
        response.raise_for_status()
        return response.json()["cac_dot"]["cuoi_gio"]

    client.post(path + "/cuoi_gio/mo", headers=headers(0)).raise_for_status()
    scan(6, 1, loai="cuoi_gio")
    before = state()
    assert before["trang_thai"] == "mo" and before["so_cho"] == 1
    original = snapshot(cur)

    def finish():
        return client.post(path + "/cuoi_gio/xac-nhan", headers=headers(0),
                           params={"mo_luc": before["mo_luc"]})

    # Stop only our own blocked confirmation after it updated the queue.
    with closing(connect()) as blocker, blocker.cursor() as lock:
        blocker.autocommit = False
        lock.execute("LOCK TABLE LichSuDiemDanh IN SHARE MODE")
        pending = workers.submit(finish)
        for _ in range(200):
            cur.execute("""SELECT pid FROM pg_locks WHERE NOT granted
                           AND relation='lichsudiemdanh'::regclass
                           AND %s = ANY(pg_blocking_pids(pid))""", (blocker.get_backend_pid(),))
            blocked = cur.fetchall()
            if blocked:
                break
            sleep(.025)
        assert len(blocked) == 1, blocked
        cur.execute("SELECT pg_terminate_backend(%s)", blocked[0])
        assert cur.fetchone() == (True,)
        assert pending.result(timeout=5).status_code == 503
    assert state() == before and snapshot(cur) == original

    # Model a missing acknowledgement after a real successful COMMIT.
    real = main.get_connection()
    proxy = Mock(wraps=real)

    def lost_reply():
        real.commit()
        real.close()
        raise psycopg2.OperationalError("simulated lost reply")

    proxy.commit.side_effect = lost_reply
    with patch.object(main, "get_connection", return_value=proxy) as opened:
        assert finish().status_code == 503
        opened.assert_called_once()
        proxy.commit.assert_called_once()
    after = state()
    assert after == dict(before, trang_thai="dong", so_cho=0)
    committed = snapshot(cur)
    assert finish().status_code == 409
    assert snapshot(cur) == committed
    cur.execute("""SELECT count(*), count(DISTINCT sinh_vien_id),
                   count(*) FILTER (WHERE cuoi_gio AND sinh_vien_id=2),
                   count(*) FILTER (WHERE trang_thai='vang')
                   FROM LichSuDiemDanh WHERE ca_hoc_id=6""")
    assert cur.fetchone() == (80, 80, 1, 79)
    print("Close OK: interrupted transaction rolled back, lost reply reconciled, no duplicate")


def test_outage(cur):
    saved = snapshot(cur)
    with db.scan_connection(db.get_connection) as conn, conn.cursor() as query:
        start = perf_counter()
        try:
            query.execute("SELECT pg_sleep(10)")
        except psycopg2.errors.QueryCanceled:
            elapsed = perf_counter() - start
            assert 1.8 <= elapsed < 4, elapsed
            print(f"SQL timeout={elapsed:.2f}s")
        else:
            raise AssertionError("statement timeout not applied")
    assert probe(0) == 200 and not db.cooling_down()
    print("PAUSE", flush=True)
    assert input() == "PAUSED"
    start = perf_counter()
    try:
        gate = Barrier(32, timeout=10)

        def burst(i):
            gate.wait()
            tick = perf_counter()
            response = client.get("/api/v1/lop-hoc", headers=headers(i))
            assert response.status_code == 503, response.status_code
            return response.headers.get("Retry-After"), perf_counter() - tick

        with ThreadPoolExecutor(32) as load:
            results = list(load.map(burst, range(32)))
        rejected = [t for hint, t in results if hint == "2"]
        timed_out = [t for hint, t in results if not hint]
        print(f"busy={len(rejected)} fast_max={max(rejected, default=0):.3f}s "
              f"timeout={len(timed_out)} max={max(t for _,t in results):.2f}s")
        assert len(rejected) == 24 and max(rejected) < 3, results
        assert len(timed_out) == 8 and 3.8 <= min(timed_out) <= max(timed_out) < 7
        assert db.cooling_down()
        with patch.object(db._scan_pool, "getconn", side_effect=AssertionError("unexpected reconnect")):
            assert list(workers.map(probe, range(8))) == [503] * 8
        sleep(2.2)
        assert not db.cooling_down()
        # Several callers contend for new pool connections. Only the first
        # should enter libpq before the cooldown trips again.
        tick = perf_counter()
        assert list(workers.map(probe, range(8))) == [503] * 8
        elapsed = perf_counter() - tick
        assert db.cooling_down() and elapsed < 7, elapsed
        print(f"8 stalled reconnects bounded in {elapsed:.2f}s")
    finally:
        print("RESUME", flush=True)
        assert input() == "READY"
    print(f"outage={perf_counter()-start:.2f}s")
    resumed = perf_counter()
    while db.cooling_down() and perf_counter() - resumed < 3:
        sleep(.05)
    # Route the real desktop GET retry policy to TestClient, keeping the
    # fixture's eight logins. No external server, manual batches or sleeps.
    attempts = [[] for _ in range(32)]
    busy = Queue()
    device = local()

    def transport(method, url, **kwargs):
        assert method == "GET" and url == "http://127.0.0.1/api/v1/lop-hoc"
        i = device.index
        start = perf_counter()
        response = client.get("/api/v1/lop-hoc", headers=headers(i))
        attempts[i].append((response.status_code, start, perf_counter()))
        if response.status_code == 503:
            assert response.headers.get("Retry-After") == "2"
            busy.put(i)
        return response

    with (patch.multiple(api_client, BASE_URL="http://127.0.0.1", _access="qa", _expires=float("inf")),
          patch.object(api_client.requests, "request", transport),
          ThreadPoolExecutor(32) as load):
        gate = Barrier(32, timeout=10)

        def reconnect(i):
            device.index = i
            gate.wait()
            return api_client.lay_danh_sach_lop()

        with closing(connect()) as blocker, blocker.cursor() as lock:
            blocker.autocommit = False
            lock.execute("LOCK TABLE PhanCongGiangVien IN ACCESS EXCLUSIVE MODE")
            pending = [load.submit(reconnect, i) for i in range(32)]
            assert len({busy.get(timeout=5) for _ in range(24)}) == 24
        for future in pending:
            assert future.result(timeout=10)[0]["ten_lop"] == "QA"
    delays = []
    for calls in attempts:
        codes = [code for code, _, _ in calls]
        assert codes in ([200], [503, 200]), codes
        if len(calls) == 2:
            delays.append(calls[1][1] - calls[0][2])
    assert len(delays) == 24 and min(delays) >= 2 and max(delays) - min(delays) > .1
    assert snapshot(cur) == saved
    print(f"32/32 reads OK after {perf_counter()-resumed:.2f}s, 24 automatic retries "
          f"after {min(delays):.3f}..{max(delays):.3f}s, attendance unchanged")


with TestClient(main.app) as client, ThreadPoolExecutor(9) as workers:
    with closing(connect()) as conn, conn.cursor() as cur:
        seed(cur)
        benchmark(cur)
        dot = change(6, "mo")["id"]
        scan(6, 1)
        saved = snapshot(cur)
        assert len(saved["lichsudiemdanh"]) == 320
        assert len(saved["hangchodiemdanh"]) == 321
        orphan = str(uuid4())
        cur.execute("INSERT INTO phiengiangvien(user_id,auth_session,platform) "
                    "VALUES(gen_random_uuid(),%s,'QA')", (orphan,))
        # Keep the orphan locked until the crash, even if cron wakes early.
        conn.autocommit = False
        cur.execute("SELECT id FROM phiengiangvien WHERE auth_session=%s FOR UPDATE", (orphan,))
        with closing(connect()) as scheduler, scheduler.cursor() as job:
            job.execute("SELECT cron.alter_job(jobid, active := true) FROM cron.job "
                        "WHERE jobname='faceid-security-maintenance'")
        cur.execute("INSERT INTO LopHoc(ten_lop) VALUES ('rollback')")
        started = perf_counter()
        print("RESTART", flush=True)
        assert input() == "READY"
    print(f"restart={perf_counter()-started:.2f}s")
    with closing(connect()) as conn, conn.cursor() as cur:
        pool = db._scan_pool
        with patch.object(pool, "putconn", wraps=pool.putconn) as returned:
            codes = list(workers.map(probe, range(8)))
        discarded = sum(call.kwargs.get("close", False) for call in returned.call_args_list)
        print(f"read={codes} discarded={discarded} recovered={perf_counter()-started:.2f}s")
        assert codes == [200] * 8 and discarded == 8
        assert snapshot(cur) == saved
        cur.execute("SELECT count(*) FROM LopHoc")
        assert cur.fetchone() == (1,)
        scan(6, 1, duplicate=True)
        scan(6, 2)
        confirm(cur, 6, dot, [2, 3])
        change(6, "xac-nhan", 409)
        cur.execute("SELECT count(*) FROM LichSuDiemDanh")
        assert cur.fetchone() == (322,)
        for _ in range(100):
            cur.execute("SELECT success_at > pg_postmaster_start_time() FROM faceid_security.maintenance "
                        "WHERE EXISTS (SELECT FROM cron.job_run_details WHERE status='succeeded' "
                        "AND start_time > pg_postmaster_start_time())")
            if cur.fetchone() == (True,):
                break
            sleep(.2)
        else:
            raise AssertionError("cron did not recover")
        cur.execute("SELECT system_reason,ended_at > pg_postmaster_start_time() "
                    "FROM phiengiangvien WHERE auth_session=%s", (orphan,))
        assert cur.fetchall() == [("auth_end", True)]
        print("Recovery OK: history, pending scan, audit, rollback, duplicate, sessions, cron")
        test_close_failure(cur)
        test_outage(cur)

