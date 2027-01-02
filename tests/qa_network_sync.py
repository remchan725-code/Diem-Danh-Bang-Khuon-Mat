"""Two offscreen clients, one loopback FastAPI server. Run via qa_biometrics.ps1 -NetworkSync."""
import asyncio
from math import ceil
import multiprocessing as mp
import os
import secrets
import socket
import sys
import unittest
from pathlib import Path
from threading import Event, Thread
from time import monotonic, sleep


def device(pipe, url, token, alternate=None):
    os.environ.update(QT_QPA_PLATFORM="offscreen", APP_MOCK="false", NO_PROXY="127.0.0.1",
                      BACKEND_API_BASE_URL=url)
    sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "FaceID-Client"))
    import main_window as ui
    from PyQt6.QtTest import QTest

    # Only the identity provider is simulated. Class lists and attendance use HTTP.
    def login(email, password):
        key = alternate if email == "other@example.invalid" else token
        ui.api_client._scan_session = secrets.token_hex(16)
        ui.api_client._access = key + "." + str(secrets.randbits(64))
        ui.api_client._expires = float("inf")
    ui.api_client.dang_nhap = login
    login(None, None)
    app = ui.QApplication([])
    window = ui.CuaSoChinh(debug=False)
    window.show()
    window._start_monitor()
    window.chuyen_man_hinh("diem_danh_live", 1, None)
    live = window.man_diem_danh
    while True:
        QTest.qWait(10)
        if not pipe.poll():
            continue
        command = pipe.recv()
        if command == "stop":
            window.close()
            while window._co_tac_vu_dang_chay():
                QTest.qWait(10)
            app.quit()
            return
        if command == "crash":
            os._exit(0)  # discard this disposable child without Qt cleanup
        if command == "devices":
            window.mo_phien()
        elif command == "revoke":
            from unittest.mock import patch
            dialog = window.phien
            dialog.devices.setCurrentIndex(1)
            with patch.object(ui.QMessageBox, "question", return_value=ui.QMessageBox.StandardButton.Yes):
                dialog.revoke.click()
        elif command == "logout":
            live.nut_dang_xuat.click()
        elif command in ("login", "other"):
            window.vai_tro.hien(1)
            window.vai_tro.email.setText("other@example.invalid" if command == "other" else "qa@example.invalid")
            window.vai_tro.password.setText("qa")
            window.vai_tro.submit.click()
        elif command == "resume":
            window.man_bat_dau.nut_bat_dau.click()
        elif command == "switch":
            window.chuyen_man_hinh("diem_danh_live", 2, None)
        elif command == "refresh":
            live.dong_bo_ca()
        elif command == "open":
            live.nut_mo_dot.click()
        elif command == "submit":
            live.ma_sv.setText("QA1")
            live.nut_gui_ma.click()
        elif command == "confirm":
            live.nut_xac_nhan.click()
        elif command == "last":
            live.combo_dot.setCurrentIndex(1)
        pipe.send(dict(status=live._status, ready=live.nut_gui_ma.isEnabled(),
                       age=monotonic() - window._last_verified,
                       monitor=window._monitor.isActive(), fields_clear=not live.ma_sv.text() and not live.nhan_ket_qua.text(),
                       classes=[window.man_bat_dau.combo_lop.itemData(i)
                                for i in range(window.man_bat_dau.combo_lop.count())],
                       pending=bool(live._pending_action), retry=live._read_retry.isActive(),
                       failures=live._read_backoff.failures, reading=live._status_worker is not None,
                       devices=window.phien.devices.count(), checking=window._device_worker is not None,
                       events=window.phien.history.count(),
                       reason=window.vai_tro.error.text(), polling=live._timer.isActive(),
                       signed_out=ui.api_client._access is None and live.ca_hoc_id is None,
                       selected=live.loai_dot, session=window.man_bat_dau.combo_ca.currentText(),
                       confirm=live.nut_xac_nhan.isEnabled(), start=live.nut_mo_dot.isEnabled(),
                       busy=live.co_tac_vu_dang_chay(), timer=live._timer.interval(),
                       connection=live.nhan_ket_noi.text(),
                       message=live.nhan_ket_qua.text(), banner=live.nhan_trang_thai.text()))


class NetworkSync(unittest.TestCase):
    def start_device(self, url, token, alternate=None):
        ctx = mp.get_context("spawn")
        parent, child = ctx.Pipe()
        proc = ctx.Process(target=device, args=(child, url, token, alternate))
        proc.start()
        child.close()

        def shutdown():
            try:
                if proc.is_alive():
                    parent.send("stop")
                    proc.join(8)
            finally:
                parent.close()
                if proc.is_alive():
                    proc.terminate()
                    proc.join(3)
                self.assertEqual(proc.exitcode, 0)

        self.addCleanup(shutdown)

        def request(command="read"):
            parent.send(command)
            if command == "crash":
                proc.join(5)
                self.assertEqual(proc.exitcode, 0)
                return
            self.assertTrue(parent.poll(10), "Qt client did not respond")
            return parent.recv()
        return request

    def until(self, read, predicate, label, since=None, timeout=10):
        start = monotonic() if since is None else since
        while True:
            state = read()
            elapsed = monotonic() - start
            self.assertLess(elapsed, timeout, (label, state))
            if predicate(state):
                print(f"{label}: {elapsed:.3f}s", flush=True)
                return state
            sleep(.04)

    def serve(self, network):
        import uvicorn
        sock = self.enterContext(socket.socket())
        sock.bind(("127.0.0.1", 0))
        server = uvicorn.Server(uvicorn.Config(network, lifespan="off", ws="none",
                                               access_log=False, log_level="error"))
        thread = Thread(target=server.run, kwargs={"sockets": [sock]}, daemon=True)
        thread.start()

        def stop_server():
            server.should_exit = True
            thread.join(8)
            self.assertFalse(thread.is_alive())

        self.addCleanup(stop_server)
        deadline = monotonic() + 10
        while not server.started:
            self.assertLess(monotonic(), deadline)
            sleep(.02)
        return f"http://127.0.0.1:{sock.getsockname()[1]}"

    def prepare(self):
        import test_teacher_auth as fixture

        env = os.environ
        self.assertEqual(env.get("FACEID_MIGRATION_FIXTURE"), "disposable")
        db = fixture.TeacherTests()
        self.addCleanup(db.doCleanups)
        db.setUp()
        conn = db.prepare_classes()
        with conn, conn.cursor() as cur:
            cur.execute("INSERT INTO PhanCongGiangVien VALUES (%s,1)", (fixture.identity(2)["id"],))
        return conn, fixture.main.app

    def test_flapping(self):
        """Repeat outages against a real pending row, then leave during reconciliation."""
        from fastapi.responses import Response
        conn, backend = self.prepare()
        keys = [secrets.token_hex(24) for _ in range(2)]
        auth = [b"Bearer " + key.encode() for key in keys]
        plans = [None, None]
        writes, missing_replies = [], []
        lose_next = Event()
        status_path = "/api/v1/ca-hoc/1/dot-diem-danh"

        async def network(scope, receive, send):
            headers = dict(scope["headers"])
            bearer, _, login_id = headers.get(b"authorization", b"").partition(b".")
            if bearer not in auth or not login_id.isdigit():
                return await Response(status_code=403)(scope, receive, send)
            index = auth.index(bearer)
            headers[b"authorization"] = f"Bearer {int(login_id)*100+index+1}".encode()
            scope = dict(scope, headers=list(headers.items()))
            path = scope["path"]
            plan = plans[index]
            if scope["method"] == "GET" and path == status_path and plan is not None:
                plan["requests"].append(monotonic())
                if plan["errors"]:
                    code = plan["errors"].pop(0)
                    if code == 0:
                        await asyncio.sleep(5.5)  # exceeds the five-second client timeout
                        return await Response(status_code=504)(scope, receive, send)
                    await asyncio.sleep(.05 + .05 * index)
                    if not plan["errors"]:
                        plan["restored"] = monotonic()
                    hint = {"Retry-After": "2"} if code == 429 else {}
                    return await Response(status_code=code, headers=hint)(scope, receive, send)
                await asyncio.sleep(plan["latency"])
            if scope["method"] == "POST" and (
                    path.startswith("/api/v1/ca-hoc/") or path.endswith("/ma-sv")):
                writes.append((index, path.rsplit("/", 1)[-1]))
                if lose_next.is_set():
                    lose_next.clear()
                    # Forward to PostgreSQL, then replace only the committed reply.
                    async def discard(message):
                        if message["type"] == "http.response.start":
                            missing_replies.append(message["status"])
                    await backend(scope, receive, discard)
                    return await Response(status_code=503, headers={"Retry-After": "2"})(scope, receive, send)
            await backend(scope, receive, send)

        def snapshot():
            with conn, conn.cursor() as cur:
                rows = []
                for table in ("dotdiemdanh", "hangchodiemdanh", "lichsudiemdanh", "nhatkyxacthuc"):
                    cur.execute(f"SELECT * FROM {table} ORDER BY id")
                    rows.append(cur.fetchall())
                return rows

        url = self.serve(network)
        devices = [self.start_device(url, key) for key in keys]
        a, b = devices
        self.until(a, lambda s: s["start"], "initial")
        a("open")
        self.until(b, lambda s: s["ready"], "open")
        b("submit")

        def queued(s):
            return s["ready"] and s["status"]["cac_dot"]["dau_gio"]["so_cho"] == 1

        for read in devices:
            self.until(read, queued, "one queued")
        saved = snapshot()
        self.assertEqual(len(saved[1]), 1)
        self.assertFalse(saved[2])
        times, totals, retries = [], [], 0
        scenarios = [(503,), (429,), (504,), (503, 503), (0, 503),
                     (429,), (504,), (503, 429), (503,), (504, 503)]
        for cycle, errors in enumerate(scenarios, 1):
            for i, read in enumerate(devices):
                plans[i] = dict(requests=[], errors=list(errors), latency=.1 * ((cycle+i) % 4))
                read("refresh")  # one initial read, subsequent attempts come only from Qt
            waiting = {0, 1}
            paused = set()
            deadline = monotonic() + 20
            while waiting:
                self.assertLess(monotonic(), deadline, (cycle, waiting, plans))
                for i in list(waiting):
                    state = devices[i]()
                    plan = plans[i]
                    if state["retry"]:
                        paused.add(i)
                        self.assertFalse(state["start"] or state["confirm"] or state["ready"])
                    if i in paused and queued(state):
                        self.assertFalse(state["failures"] or state["retry"])
                        attempts = plan["requests"]
                        self.assertEqual(len(attempts), len(errors) + 1)
                        retries += len(attempts) - 1
                        if errors[-1] == 429:
                            self.assertGreaterEqual(attempts[-1] - plan["restored"], 2)
                        observed = monotonic()
                        times.append(observed - plan["restored"])
                        totals.append(observed - attempts[0])
                        plans[i] = None
                        waiting.remove(i)
                sleep(.03)
            self.assertEqual(snapshot(), saved)
            print(f"cycle={cycle} errors={errors} recovery_s={times[-2]:.3f},{times[-1]:.3f}", flush=True)
        # Nearest rank, one observation per device and cycle.
        rank = ceil(.95 * len(times)) - 1
        print(f"recovered={len(times)}/{2*len(scenarios)} retries={retries} "
              f"p95={sorted(times)[rank]:.3f}s max={max(times):.3f}s "
              f"end_to_end_p95={sorted(totals)[rank]:.3f}s max_total={max(totals):.3f}s", flush=True)

        # B switches classes after the server committed but before the next GET.
        lose_next.set()
        b("confirm")
        def pending(state):
            return state["pending"] and state["retry"]

        self.until(b, pending, "unconfirmed close")
        b("switch")
        switched = self.until(b, lambda s: s["status"] and s["status"]["ca_hoc_id"] == 2, "switch")
        self.assertFalse(switched["pending"] or switched["retry"] or switched["ready"])
        self.until(a, lambda s: s["status"] and s["status"]["cac_dot"]["dau_gio"]["trang_thai"] == "dong",
                   "peer verifies close")
        # A logs out during an unknown open, then obtains authoritative state on login.
        a("last")
        lose_next.set()
        a("open")
        self.until(a, pending, "unconfirmed open")
        signed_out = a("logout")
        self.assertTrue(signed_out["signed_out"])
        self.assertFalse(signed_out["pending"] or signed_out["retry"] or signed_out["polling"])
        a("login")
        self.until(a, lambda s: bool(s["session"]), "login after unknown write")
        a("resume")
        restored = self.until(a, lambda s: s["ready"] and s["selected"] == "cuoi_gio", "restored last")
        self.assertFalse(restored["pending"])
        self.assertEqual(restored["status"]["ca_hoc_id"], 1)
        self.assertEqual(b()["status"]["ca_hoc_id"], 2)
        self.assertEqual(missing_replies, [200, 200])
        self.assertEqual(writes, [(0, "mo"), (1, "ma-sv"), (1, "xac-nhan"), (0, "mo")])
        with conn, conn.cursor() as cur:
            cur.execute("SELECT trang_thai FROM HangChoDiemDanh")
            self.assertEqual(cur.fetchall(), [("chap_nhan",)])
            cur.execute("SELECT ca_hoc_id, dau_gio, cuoi_gio FROM LichSuDiemDanh")
            self.assertEqual(cur.fetchall(), [(1, True, False)])

    def test_long_outage(self):
        """Two sessions of teacher 1 lose contact. Only one reconnects before expiry."""
        from fastapi.responses import Response
        import test_teacher_auth as fixture

        conn, backend = self.prepare()
        with conn, conn.cursor() as cur:
            cur.execute("DELETE FROM PhanCongGiangVien WHERE giang_vien_id=%s AND lop_id=1",
                        (fixture.identity(2)["id"],))
        keys = [secrets.token_hex(24) for _ in range(3)]
        auth = [b"Bearer " + key.encode() for key in keys]
        offline = [Event(), Event(), Event()]
        denied, writes = [], []

        async def network(scope, receive, send):
            headers = dict(scope["headers"])
            bearer, _, login_id = headers.get(b"authorization", b"").partition(b".")
            if bearer not in auth or not login_id.isdigit():
                return await Response(status_code=401)(scope, receive, send)
            index = auth.index(bearer)
            if offline[index].is_set():
                return await Response(status_code=503)(scope, receive, send)
            uid = 2 if index == 2 else 1
            headers[b"authorization"] = f"Bearer {int(login_id)*100+uid}".encode()
            if scope["method"] == "POST":
                writes.append((index, scope["path"].split("/")[-1]))

            async def observe(message):
                if message["type"] == "http.response.start" and message["status"] == 403:
                    denied.append(index)
                await send(message)
            await backend(dict(scope, headers=list(headers.items())), receive, observe)

        url = self.serve(network)
        a, b = [self.start_device(url, key, keys[2]) for key in keys[:2]]
        self.until(a, lambda s: s["start"] and s["devices"], "verified teacher 1")
        a("open")
        self.until(a, lambda s: s["ready"], "open before outage")
        a("submit")
        for read in (a, b):
            self.until(read, lambda s: s["devices"] and s["ready"] and
                       s["status"]["cac_dot"]["dau_gio"]["so_cho"] == 1, "pending before outage")
        start = monotonic()
        for i, read in enumerate((a, b)):
            offline[i].set()
            read("refresh")
            stale = self.until(read, lambda s: s["retry"], "paused during outage")
            self.assertFalse(stale["ready"] or stale["confirm"] or stale["start"])
        with conn, conn.cursor() as cur:
            cur.execute("DELETE FROM PhanCongGiangVien WHERE giang_vien_id=%s", (fixture.identity(1)["id"],))
            self.assertEqual(cur.rowcount, 1)
        offline[1].clear()
        revoked = self.until(b, lambda s: s["signed_out"], "revoked while disconnected")
        self.assertIn(1, denied)
        self.assertIn("không còn quyền", revoked["reason"])
        self.assertLess(revoked["age"], 60)
        while True:
            state = a()
            self.assertFalse(state["ready"] or state["confirm"] or state["start"])
            if state["signed_out"]:
                break
            self.assertLess(monotonic() - start, 64)
            sleep(.1)
        self.assertIn("60 giây", state["reason"])
        self.assertTrue(60 <= state["age"] < 62, state)
        for ended in (state, revoked):
            self.assertTrue(ended["fields_clear"])
            self.assertFalse(any(ended[k] for k in ("monitor", "polling", "status", "devices",
                                                     "events", "pending", "retry", "classes")))
        # Keep the outage itself longer than a minute, independent of last verification.
        sleep(max(0, 61 - (monotonic() - start)))
        offline[0].clear()
        self.assertTrue(a()["signed_out"])
        print(f"outage={monotonic()-start:.2f}s signed_out_age={state['age']:.3f}s", flush=True)
        a("other")
        new = self.until(a, lambda s: s["session"] and s["devices"], "teacher 2 login")
        self.assertEqual(new["classes"], [2])
        a("resume")
        fresh = self.until(a, lambda s: s["status"], "teacher 2 session")
        self.assertEqual(fresh["status"]["ca_hoc_id"], 2)
        self.assertEqual(fresh["status"]["cac_dot"]["dau_gio"]["so_cho"], 0)
        self.assertFalse(fresh["ready"] or fresh["pending"])
        self.assertEqual(writes, [(0, "mo"), (0, "ma-sv")])
        with conn, conn.cursor() as cur:
            cur.execute("SELECT sinh_vien_id, trang_thai FROM HangChoDiemDanh")
            self.assertEqual(cur.fetchall(), [(1, "cho_xac_nhan")])
            cur.execute("SELECT count(*) FROM LichSuDiemDanh")
            self.assertEqual(cur.fetchone(), (0,))

    def test_network_sync(self):
        from fastapi.responses import Response
        import test_teacher_auth as fixture
        conn, backend = self.prepare()
        keys = [secrets.token_hex(24) for _ in range(3)]
        auth = [b"Bearer " + key.encode() for key in keys]
        slow, offline, dropped, timed_out = Event(), Event(), Event(), Event()
        submissions = []
        writes = {"mo": [], "xac-nhan": []}
        block_reads = {key: Event() for key in auth}
        deferred = {}
        retry_times = {}
        racing = Event()
        expired = Event()
        arrivals, outcomes = {}, {}

        async def network(scope, receive, send):
            headers = dict(scope["headers"])
            bearer, _, login_id = headers.get(b"authorization", b"").partition(b".")
            if bearer not in auth or not login_id.isdigit():
                return await Response(status_code=403)(scope, receive, send)
            if bearer == auth[1] and expired.is_set():
                return await Response(status_code=401)(scope, receive, send)
            uid = 2 if bearer == auth[1] else 1
            headers[b"authorization"] = f"Bearer {int(login_id)*100+uid}".encode()
            scope = dict(scope, headers=list(headers.items()))
            if scope["method"] == "GET" and scope["path"].endswith("/dot-diem-danh"):
                if bearer in deferred:
                    retry_times[bearer] = monotonic() - deferred.pop(bearer)
                if block_reads[bearer].is_set():
                    deferred[bearer] = monotonic()
                    return await Response(status_code=503, headers={"Retry-After": "2"})(scope, receive, send)
            if racing.is_set() and scope["method"] == "POST" and "/dau_gio/" in scope["path"]:
                action = scope["path"].split("/")[-1]
                # Release both requests together, regardless of Qt scheduling.
                if action not in arrivals:
                    arrivals[action] = asyncio.Event()
                    await asyncio.wait_for(arrivals[action].wait(), 4)
                else:
                    arrivals[action].set()

                async def capture(message):
                    if message["type"] == "http.response.start":
                        outcomes.setdefault(action, []).append((auth.index(bearer), message["status"]))
                    await send(message)
                return await backend(scope, receive, capture)
            if scope["method"] == "POST" and "/cuoi_gio/" in scope["path"]:
                action = scope["path"].split("/")[-1]
                writes[action].append(bearer)
                if len(writes[action]) == 1:
                    # No write reached the app, but the client cannot know this.
                    await asyncio.sleep(5.5)
                    return await Response(status_code=503)(scope, receive, send)

                async def lose_write_reply(message):
                    if message["type"] == "http.response.start" and message["status"] == 200:
                        block_reads[bearer].set()
                        await asyncio.sleep(5.5)
                    await send(message)
                return await backend(scope, receive, lose_write_reply)
            if bearer == auth[1]:
                if offline.is_set():
                    timed_out.set()
                    await asyncio.sleep(5.5)  # exceeds requests' five-second read timeout
                    return await Response(status_code=503)(scope, receive, send)
                if slow.is_set():
                    await asyncio.sleep(1.2)
                if scope["path"].endswith("/ma-sv"):
                    submissions.append(monotonic())
                    if len(submissions) == 1:
                        async def lose_response(message):
                            if message["type"] == "http.response.start" and message["status"] == 200:
                                dropped.set()
                                await asyncio.sleep(5.5)
                            await send(message)
                        return await backend(scope, receive, lose_response)
            await backend(scope, receive, send)

        url = self.serve(network)
        a, b, other = [self.start_device(url, key) for key in keys]
        for read in (a, b):
            initial = self.until(read, lambda s: s["start"], "initial")
            self.assertEqual(initial["timer"], 3000)

        self.until(other, lambda s: s["start"], "second session for teacher A")
        a("devices")
        self.until(a, lambda s: s["devices"] == 2 and not s["checking"], "device list")
        a("revoke")
        self.until(a, lambda s: s["devices"] == 1 and s["events"] == 3, "revocation logged")
        removed = self.until(other, lambda s: s["signed_out"], "remote sign out")
        self.assertFalse(removed["polling"])
        self.assertFalse(a()["signed_out"])
        self.assertEqual(b()["devices"], 1)

        slow.set()
        opened = monotonic()
        a("open")
        self.until(b, lambda s: s["ready"], "open with 1.2s delay", opened)
        slow.clear()
        sent = monotonic()
        b("submit")
        self.assertTrue(dropped.wait(3))
        def queued(s):
            return s["status"] and s["status"]["cac_dot"]["dau_gio"]["so_cho"] == 1
        self.until(a, queued, "queue visible on A after submit", sent)
        lost = self.until(b, lambda s: not s["busy"] and queued(s), "B updated after lost reply", sent)
        self.assertIn("kiểm tra mã sinh viên trong hàng chờ", lost["message"])
        self.assertEqual(len(submissions), 1)
        self.assertTrue(b("logout")["signed_out"])
        b("login")
        self.until(b, lambda s: "Đang mở đầu giờ" in s["session"], "open session after login")
        b("resume")
        self.until(b, lambda s: queued(s) and s["ready"], "queue after login")
        b("crash")
        b = self.start_device(url, keys[1])
        self.until(b, lambda s: queued(s) and s["ready"], "queue after process restart")
        for event, reason in (("expired", "hết hạn"), ("revoked", "không còn quyền")):
            if event == "expired":
                expired.set()
            else:
                with conn, conn.cursor() as cur:
                    cur.execute("DELETE FROM PhanCongGiangVien WHERE lop_id=1 AND giang_vien_id=%s",
                                (fixture.identity(2)["id"],))
            stopped = self.until(b, lambda s: s["signed_out"], event + " sign out")
            self.assertIn(reason, stopped["reason"])
            self.assertFalse(stopped["polling"] or stopped["ready"] or stopped["confirm"])
            self.assertIsNone(stopped["status"])
            self.assertTrue(queued(a()))
            if event == "expired":
                expired.clear()
            else:
                with conn, conn.cursor() as cur:
                    cur.execute("INSERT INTO PhanCongGiangVien VALUES (%s,1)", (fixture.identity(2)["id"],))
            b("login")
            self.until(b, lambda s: "Đang mở đầu giờ" in s["session"], "new login")
            b("resume")
            self.until(b, lambda s: queued(s) and s["ready"], "queue restored")
        b("submit")
        self.until(b, lambda s: "Đã có" in s["message"], "explicit duplicate")
        outage = monotonic()
        offline.set()
        self.assertTrue(timed_out.wait(6))
        a("confirm")
        self.until(a, lambda s: s["start"], "A closed")
        paused = self.until(b, lambda s: "Tạm dừng" in s["banner"], "B paused after outage", outage)
        self.assertFalse(paused["ready"] or paused["confirm"] or paused["start"])
        self.assertIn("Dữ liệu có thể đã cũ", paused["connection"])
        self.assertIn("Đồng bộ gần nhất", paused["connection"])
        self.assertFalse(b("submit")["busy"])
        restored = monotonic()
        offline.clear()
        recovered = self.until(b, lambda s: s["start"], "B recovery after reconnect", restored)
        self.assertEqual(recovered["status"]["cac_dot"]["dau_gio"]["trang_thai"], "dong")
        self.assertFalse(recovered["ready"])
        racing.set()
        for command, action, button in (("open", "mo", "ready"), ("confirm", "xac-nhan", "start")):
            a(command)
            b(command)
            states = [self.until(read, lambda s: s[button], "concurrent " + command) for read in (a, b)]
            self.assertEqual(states[0]["status"], states[1]["status"])
            self.assertEqual(sum("Thao tác bị từ chối" in s["message"] for s in states), 1)
            # Only A and B are racing. The third process has been signed out.
            self.assertCountEqual([index for index, code in outcomes[action]], [0, 1])
            self.assertCountEqual([code for key, code in outcomes[action]], [200, 409])
        racing.clear()
        a("last")
        b("last")
        for actor, peer, key, cmd, action, button in (
            (a, b, auth[0], "open", "mo", "start"),
            (b, a, auth[1], "confirm", "xac-nhan", "confirm"),
        ):
            self.until(actor, lambda s: s[button], f"{cmd} available")
            actor(cmd)
            self.until(actor, lambda s: s[button] and "Chưa xác nhận được" in s["message"],
                       f"{cmd} lost before write")
            self.assertEqual(writes[action], [key])
            actor(cmd)
            self.assertTrue(block_reads[key].wait(3))
            self.until(peer, lambda s: s["ready"] if cmd == "open" else
                       s["status"] and s["status"]["da_chot"], f"{cmd} visible to peer")
            pending = self.until(actor, lambda s: "Tạm dừng" in s["banner"] and
                                 "Đang kiểm tra lại" in s["message"], f"{cmd} lost after write")
            self.assertFalse(pending["start"] or pending["ready"] or pending["confirm"])
            self.assertFalse(actor(cmd)["busy"])
            block_reads[key].clear()
            synced = self.until(actor, lambda s: "Đã đối chiếu" in s["message"],
                                f"{cmd} recovery after reconnect")
            self.assertNotIn("Chưa xác nhận được", synced["message"])
            self.assertIn("Đã kết nối", synced["connection"])
            self.assertGreaterEqual(retry_times[key], 2)
            print(f"{cmd} GET after Retry-After: {retry_times[key]:.3f}s")
            self.assertEqual(writes[action], [key, key])
        for read in (a, b):
            final = read()
            self.assertTrue(final["status"]["da_chot"])
            self.assertFalse(final["ready"] or final["confirm"] or final["start"])
        self.assertEqual(len(submissions), 2)
        self.assertTrue(a("logout")["signed_out"])
        a("login")
        self.until(a, lambda s: bool(s["session"]), "session after finalization")
        a("resume")
        self.until(a, lambda s: s["status"] and s["status"]["da_chot"], "restored closed session")
        with conn, conn.cursor() as cur:
            cur.execute("SELECT trang_thai FROM HangChoDiemDanh")
            self.assertEqual(cur.fetchall(), [("chap_nhan",)])
            cur.execute("SELECT dau_gio, cuoi_gio FROM LichSuDiemDanh WHERE ca_hoc_id=1")
            self.assertEqual(cur.fetchall(), [(True, False)])


if __name__ == "__main__":
    unittest.main()
