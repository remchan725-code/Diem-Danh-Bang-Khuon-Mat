"""Synthetic in-process API load. Only run via qa_biometrics.ps1 -AttendanceLoad."""
import base64
import argparse
import csv
import subprocess
from datetime import datetime
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
import os
import sys
from threading import Barrier, Event
from time import perf_counter, sleep
import unittest
from unittest.mock import patch

import numpy as np
import test_teacher_auth as fixture
from main import HeadChallenge, KeyRing, MODEL_VERSION


def gpu_status():
    raw = subprocess.check_output([
        "nvidia-smi", "--id=0", "--format=csv,noheader,nounits",
        "--query-gpu=temperature.gpu,memory.used,utilization.gpu,fan.speed,clocks.current.graphics",
    ], text=True, timeout=2)
    temp, memory, usage, fan, clock = raw.strip().split(",")
    return int(temp), int(memory), int(usage), fan.strip(), clock.strip()


def check_temperature(temp):
    if temp >= 78:
        raise RuntimeError(f"GPU QA stopped at {temp} C (test limit 78 C)")


def paced_rate(limit, temperature):
    check_temperature(temperature)
    if temperature >= 76:
        return min(0.5, limit)
    if temperature >= 74:
        return min(1, limit)
    if temperature >= 72:
        return min(2, limit)
    return limit


def gpu_samples(stop, process, started, stage, limit, set_rate):
    name = datetime.now().strftime("gpu-%Y%m%d-%H%M%S.csv")
    with (fixture.ROOT / "face-lab" / name).open("x", newline="") as stream:
        writer = csv.writer(stream)
        writer.writerow(["seconds", "devices", "temp_c", "vram_mib", "gpu_pct", "rss_mib", "ram_pct",
                         "fan_pct", "clock_mhz", "rate_limit"])
        print("Telemetry:", name, flush=True)
        import psutil
        while not stop.is_set():
            t, n = perf_counter()-started, stage()
            temp, memory, usage, fan, clock = gpu_status()
            rate = paced_rate(limit, temp) if temp < 78 else 0
            set_rate(rate)
            writer.writerow([round(t, 2), n, temp, memory, usage,
                             round(process.memory_info().rss/2**20, 1), psutil.virtual_memory().percent,
                             fan, clock, rate])
            stream.flush()
            check_temperature(temp)
            stop.wait(1)


class AttendanceLoad(fixture.TeacherTests):
    # Reuse only the local database and mock teacher setup, not inherited tests.
    def setUp(self):
        super().setUp()
        self.conn = self.prepare_classes()
        self.enterContext(self.client)
        self.client.headers["Authorization"] = "Bearer 1"
        self.enterContext(patch("main.PAD_THRESHOLD", .5))
        self.enterContext(patch("main.head_challenge", None))
        self.vectors = np.random.default_rng(123).normal(size=(100, 512)).astype("float32")
        self.frames = []
        self.rejections = []
        if self._testMethodName == "test_overload":
            self.frames = [base64.b64encode(bytes([i, 0, 0])).decode() for i in range(2)]
            self.rejections = [False, False]
        elif self.ai_device == "mock":
            self.enterContext(patch("main.ai_core_client.process_frame", new=self.detect))
        else:
            self.prepare_ai()
        keys = KeyRing()
        self.ids = [1]
        with self.conn, self.conn.cursor() as cur:
            cur.execute("UPDATE SinhVien SET vector_khuon_mat=%s WHERE id=1",
                        (keys.seal(self.vectors[0]),))
            for i, vector in enumerate(self.vectors[1:], 1):
                cur.execute("INSERT INTO SinhVien(ma_sv,ho_ten,lop_id,vector_khuon_mat,vector_version) "
                            "VALUES (%s,%s,1,%s,%s) RETURNING id",
                            (f"LOAD{i}", f"Fake {i}", keys.seal(vector), MODEL_VERSION))
                self.ids.append(cur.fetchone()[0])

    def prepare_ai(self):
        """One AI event loop shared by all simulated devices, no external HTTP."""
        sys.path.insert(0, str(fixture.ROOT / "tools"))
        import benchmark_ai_core as bench
        from main import ai_core_client
        if self.gpu_stress:
            check_temperature(gpu_status()[0])
        bench.check_models()
        core = bench.core
        self.enterContext(patch.dict(os.environ, FACE_DEVICE=self.ai_device,
                                     FACE_PAD_MODEL=str(core.passive.DEFAULT_PATH)))
        core.passive.configure_device(self.ai_device)
        ai = self.enterContext(fixture.TestClient(core.app))
        provider, = core.runtime_providers.resolve_providers(self.ai_device)
        self.assertEqual(core.active_provider(), provider)
        self.assertEqual(core.passive.active_provider(), provider)
        detector = core.app_ai.det_model
        self.enterContext(patch.object(detector, "detect", bench.fixed_geometry(detector.detect)))

        def local_post(url, json, timeout):
            return ai.post("/api/v1/process-frame", json=json)

        self.enterContext(patch.object(ai_core_client.httpx, "post", local_post))
        for i, frame in enumerate(bench.synthetic_frames(16)):
            if self.gpu_stress and i in (0, 8):
                check_temperature(gpu_status()[0])
            face, = ai_core_client.process_frame(frame.image_base64, check_passive=True)
            self.vectors[i] = face["vector"]
            self.frames.append(frame.image_base64)
            self.rejections.append(face["pad_real"] < .5)
        print(f"provider={provider} synthetic_frames={len(self.frames)} "
              f"below_threshold={sum(self.rejections)}", flush=True)

    def detect(self, encoded, *, check_passive):
        self.assertTrue(check_passive)
        index, step, reject = base64.b64decode(encoded)
        return [dict(vector=self.vectors[index], bbox=[0, 0, 90, 90],
                     nose_offset=(0, .3, -.3, 0)[step], pad_real=.1 if reject else .9)]

    def open_round(self, day):
        with self.conn, self.conn.cursor() as cur:
            cur.execute("INSERT INTO CaHoc(lop_id,ngay,gio_bat_dau,gio_ket_thuc) "
                        "VALUES (1,CURRENT_DATE+%s,'08:00','09:00') RETURNING id", (day,))
            self.ca = cur.fetchone()[0]
        self.path = f"/api/v1/ca-hoc/{self.ca}/dot-diem-danh/dau_gio"
        response = self.client.post(self.path + "/mo")
        self.assertEqual(response.status_code, 200, response.text)
        self.dot = response.json()["id"]

    def batch(self, pool, jobs, *, allow_busy=False):
        gate = Barrier(len(jobs), timeout=15)

        def scan(job):
            device, index, step, reject = job
            frame = (self.frames[index] if self.frames else
                     base64.b64encode(bytes([index, step, reject])).decode())
            payload = dict(device_id=f"qa-{device}", ca_hoc_id=self.ca, frame_base64=frame)
            gate.wait()
            start = perf_counter()
            response = self.client.post("/api/v1/diem-danh", json=payload)
            elapsed = perf_counter() - start
            if allow_busy and response.status_code == 503:
                self.assertEqual(response.headers.get("Retry-After"), "1")
                return "busy", elapsed
            self.assertEqual(response.status_code, 200, response.text)
            row, = response.json()["ket_qua"]
            if reject:
                self.assertEqual(row["ket_qua"], "khong_dat_pad")
            elif row["nhan_dien"]:
                self.assertEqual(row["sinh_vien_id"], self.ids[index])
            return row["ket_qua"], elapsed

        return list(pool.map(scan, jobs))

    def check_queue(self, expected):
        with self.conn, self.conn.cursor() as cur:
            cur.execute("SELECT sinh_vien_id FROM HangChoDiemDanh WHERE dot_diem_danh_id=%s",
                        (self.dot,))
            self.assertCountEqual([r[0] for r in cur.fetchall()], expected)

    def test_load(self):
        for n in (1, 4, 8, 16, 32):
            self.open_round(n)
            with ThreadPoolExecutor(n) as pool:
                # Warm-up race: all devices scan one student simultaneously.
                race = self.batch(pool, [(i, 0, 0, False) for i in range(n)])
                self.assertEqual(Counter(code for code, _ in race),
                                 Counter(cho_giang_vien_xac_nhan=1, da_vao_hang_cho=n-1))
                self.check_queue([1])
                total = max(64, n * 6)
                jobs = [(i % n, 1 + i % 99, 0, i % 5 == 0) for i in range(total)]
                results = []
                start = perf_counter()
                for k in range(0, total, n):
                    results.extend(self.batch(pool, jobs[k:k+n]))
                seconds = perf_counter() - start
            expected = {self.ids[i] for _, i, _, reject in jobs if not reject}
            rejected = sum(j[-1] for j in jobs)
            self.assertEqual(Counter(code for code, _ in results),
                             Counter(khong_dat_pad=rejected, cho_giang_vien_xac_nhan=len(expected),
                                     da_vao_hang_cho=total-rejected-len(expected)))
            self.check_queue(expected | {1})
            self.assertEqual(self.client.post(self.path + "/xac-nhan").status_code, 200)
            with self.conn, self.conn.cursor() as cur:
                cur.execute("SELECT sinh_vien_id FROM LichSuDiemDanh WHERE ca_hoc_id=%s AND dau_gio",
                            (self.ca,))
                self.assertCountEqual([r[0] for r in cur.fetchall()], expected | {1})
                cur.execute("SELECT count(*) FROM NhatKyXacThuc WHERE ca_hoc_id=%s", (self.ca,))
                self.assertEqual(cur.fetchone()[0], total+n)
            ms = np.array([t for _, t in results])*1000
            print(f"devices={n} scans={total} rps={total/seconds:.2f} "
                  f"p50={np.median(ms):.1f} p95={np.percentile(ms,95):.1f} max={ms.max():.1f} ms",
                  flush=True)

    def test_soak(self):
        import psutil
        import db
        pool = db.create_scan_pool(16, **self.scan_config(self.conn))
        self.addCleanup(pool.closeall)
        self.enterContext(patch("db._scan_pool", pool))
        process = psutil.Process()
        self.open_round(1)
        accepted = set()
        counts = Counter()
        levels = (4, 8) if self.frames and not self.gpu_stress else (8, 16)
        started = perf_counter()
        if self.gpu_stress:
            n = levels[0]
            stop = Event()
            monitor = self.enterContext(ThreadPoolExecutor(1))
            self.devices = n
            self.current_rate = paced_rate(self.rate, gpu_status()[0])
            sample = monitor.submit(gpu_samples, stop, process, started, lambda: self.devices,
                                    self.rate, lambda rate: setattr(self, "current_rate", rate))
            self.addCleanup(stop.set)
        for n in levels:
            if self.gpu_stress:
                self.devices = n
            with ThreadPoolExecutor(n) as pool:
                start = last = perf_counter()
                times = []
                done = 0
                while perf_counter() - start < self.seconds / 2:
                    batch_start = perf_counter()
                    if self.gpu_stress and sample.done():
                        sample.result()
                    offset = counts.total()
                    if self.frames:
                        indices = [(offset+i) % len(self.frames) for i in range(n)]
                        jobs = [(i, j, 0, self.rejections[j]) for i, j in enumerate(indices)]
                    else:
                        jobs = [(i, (offset+i) % 100, 0, (offset+i) % 5 == 0) for i in range(n)]
                    for job, (code, elapsed) in zip(jobs, self.batch(pool, jobs)):
                        sid = self.ids[job[1]]
                        if job[3]:
                            self.assertEqual(code, "khong_dat_pad")
                        else:
                            self.assertEqual(code, "da_vao_hang_cho" if sid in accepted
                                             else "cho_giang_vien_xac_nhan")
                            accepted.add(sid)
                        counts[code] += 1
                        times.append(elapsed*1000)
                    # Do not retain one mock call record per request for the entire run.
                    for mock in (self.auth, self.db, self.role_db):
                        mock.reset_mock()
                    if self.gpu_stress:
                        # Keep the combined rate fixed as device count changes.
                        while True:
                            if sample.done():
                                sample.result()
                            rate = self.current_rate
                            if rate == 0:
                                sample.result()
                            deadline = min(start+self.seconds/2, batch_start+n/rate)
                            delay = deadline-perf_counter()
                            if delay <= 0:
                                break
                            sleep(min(.2, delay))
                    now = perf_counter()
                    if now - last >= 60 or now - start >= self.seconds / 2:
                        print(f"t={now-started:.1f}s n={n} scans={len(times)} "
                              f"interval_rps={(len(times)-done)/(now-last):.2f} "
                              f"rps={len(times)/(now-start):.2f} p50={np.median(times):.1f} "
                              f"p95={np.percentile(times,95):.1f} max={max(times):.1f} ms "
                              f"rss={process.memory_info().rss/2**20:.1f} MiB", flush=True)
                        done, last = len(times), now
        if self.gpu_stress:
            stop.set()
            sample.result()
        self.check_queue(accepted)
        self.assertEqual(self.client.post(self.path + "/xac-nhan").status_code, 200)
        with self.conn, self.conn.cursor() as cur:
            cur.execute("SELECT sinh_vien_id FROM LichSuDiemDanh WHERE ca_hoc_id=%s AND dau_gio",
                        (self.ca,))
            self.assertCountEqual([r[0] for r in cur.fetchall()], accepted)
            cur.execute("SELECT count(*),count(*) FILTER (WHERE ly_do_tu_choi='khong_dat_pad') "
                        "FROM NhatKyXacThuc WHERE ca_hoc_id=%s", (self.ca,))
            self.assertEqual(cur.fetchone(), (counts.total(), counts['khong_dat_pad']))
        print(counts, flush=True)

    def test_overload(self):
        """Loopback HTTP burst with simulated inference, followed by an ordinary scan."""
        import db
        import httpx
        import secrets
        import socket
        import uvicorn
        from ai_service import insightface_run as core
        from main import ai_core_client
        from fastapi.responses import Response
        from threading import BoundedSemaphore

        def slow_frame(payload):
            sleep(.1)
            index = base64.b64decode(payload.image_base64)[0]
            return {"faces": [{"embedding": self.vectors[index].tolist(), "confidence": .99,
                               "bbox": [0, 0, 90, 90], "pad_real": .9}]}

        self.enterContext(patch.object(core, "_process_frame", slow_frame))
        self.enterContext(patch.object(core, "_slots", BoundedSemaphore(16)))

        self.open_round(1)
        # Do not exhaust the database before reaching the inference queue.
        connections = db.create_scan_pool(32, **self.scan_config(self.conn))
        self.addCleanup(connections.closeall)
        self.enterContext(patch("db._scan_pool", connections))
        token = secrets.token_hex(24).encode()

        async def private_app(scope, receive, send):
            if (b"x-qa-token", token) not in scope.get("headers", []):
                return await Response(status_code=403)(scope, receive, send)
            await core.app(scope, receive, send)

        sock = self.enterContext(socket.socket())
        sock.bind(("127.0.0.1", 0))
        url = f"http://127.0.0.1:{sock.getsockname()[1]}"
        server = uvicorn.Server(uvicorn.Config(private_app, lifespan="off", access_log=False,
                                               log_level="error", ws="none"))
        with ThreadPoolExecutor(1) as runner:
            future = runner.submit(server.run, sockets=[sock])
            try:
                deadline = perf_counter() + 10
                while not server.started:
                    if future.done():
                        future.result()
                        self.fail("Local AI did not start")
                    self.assertLess(perf_counter(), deadline)
                    sleep(.01)
                with httpx.Client(trust_env=False, headers={"x-qa-token": token}) as client, \
                     patch.object(ai_core_client, "AI_CORE_BASE_URL", url), \
                     patch.object(ai_core_client.httpx, "post", client.post), \
                     ThreadPoolExecutor(32) as workers:
                    first, second = [i for i, reject in enumerate(self.rejections) if not reject][:2]
                    jobs = [(i, first, 0, False) for i in range(32)]
                    results = self.batch(workers, jobs, allow_busy=True)
                    codes = Counter(code for code, _ in results)
                    print("32 concurrent scans:", codes, flush=True)
                    self.assertGreater(codes["busy"], 0)
                    self.assertEqual(codes["cho_giang_vien_xac_nhan"], 1)
                    self.assertEqual(codes["da_vao_hang_cho"], 31-codes["busy"])
                    self.check_queue([self.ids[first]])
                    with self.conn, self.conn.cursor() as cur:
                        cur.execute("SELECT count(*) FROM NhatKyXacThuc WHERE ca_hoc_id=%s", (self.ca,))
                        self.assertEqual(cur.fetchone()[0], 32-codes["busy"])
                    sleep(1)
                    recovered, = self.batch(workers, [(0, second, 0, False)])
                    self.assertEqual(recovered[0], "cho_giang_vien_xac_nhan")
                    self.check_queue([self.ids[first], self.ids[second]])
                    print(f"Recovery: {recovered[1]*1000:.1f} ms", flush=True)
            finally:
                server.should_exit = True
                future.result(timeout=15)

    def test_hybrid(self):
        self.open_round(1)
        with patch("main.head_challenge", HeadChallenge()), \
             patch("liveness.secrets.choice", return_value=1), ThreadPoolExecutor(4) as pool:
            # Fourth device fails PAD mid-sequence. The other three must finish.
            for step in range(4):
                if step:
                    sleep(.45)
                rows = self.batch(pool, [(i, i, step, i == 3 and step == 1) for i in range(4)])
                self.assertEqual([code for code, _ in rows],
                                 ["kiem_tra_song" if step < 3 else "cho_giang_vien_xac_nhan"]*3
                                 + ["khong_dat_pad" if step == 1 else "kiem_tra_song"])
                self.check_queue([] if step < 3 else self.ids[:3])


if __name__ == "__main__":
    if os.getenv("FACEID_MIGRATION_FIXTURE") != "disposable":
        raise SystemExit("Use tests/qa_biometrics.ps1 -AttendanceLoad")
    parser = argparse.ArgumentParser()
    parser.add_argument("--seconds", type=int, default=0)
    parser.add_argument("--gpu-stress", action="store_true")
    parser.add_argument("--rate", type=int, choices=range(1, 17), default=4)
    parser.add_argument("--ai-device", choices=("mock", "cpu", "dml", "cuda"), default="mock")
    args = parser.parse_args()
    if args.gpu_stress and (not args.seconds or args.ai_device not in ("cuda", "dml")):
        parser.error("GPU stress requires a GPU device and duration")
    AttendanceLoad.gpu_stress = args.gpu_stress
    AttendanceLoad.rate = args.rate
    if not 0 <= args.seconds <= 3600 or (args.ai_device != "mock" and not args.seconds):
        parser.error("Use 1..3600 seconds for a sustained run")
    AttendanceLoad.seconds = args.seconds
    AttendanceLoad.ai_device = args.ai_device
    names = ["test_soak"] if AttendanceLoad.seconds else ["test_hybrid"] + ["test_load"]*3
    if args.gpu_stress or not args.seconds:
        names.append("test_overload")
    suite = unittest.TestSuite(AttendanceLoad(name) for name in names)
    raise SystemExit(not unittest.TextTestRunner(verbosity=2).run(suite).wasSuccessful())
