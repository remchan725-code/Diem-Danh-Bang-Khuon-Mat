"""FaceID 10.2. Read-only source, restore only to a newly created Docker instance."""
import argparse
import base64
from contextlib import contextmanager, closing
import hashlib
import json
import os
from pathlib import Path
import re
import secrets
import subprocess
import sys
import time

from cryptography.fernet import Fernet, InvalidToken
from cryptography.hazmat.primitives.kdf.scrypt import Scrypt
import psycopg2
from psycopg2 import sql
from pgvector.psycopg2 import register_vector

from migrate_biometrics import ROOT, snapshot

PROJECT = "vvholtqyeyvvgcjyfsqq"
PG = Path(r"C:\Program Files\PostgreSQL\18\bin")
IMAGE = "pgvector/pgvector@sha256:5b07d56d9dff59b4dcfa6bb385f1870c9c4a2f30389bab4444e8d361e0739061"
SCHEMAS = ("auth", "public", "face_private", "faceid_private")
MAGIC = b"FaceID-db-v1\n"


def command(*args, data=b"", settings=None):
    env = {k: v for k, v in os.environ.items()
           if not k.upper().startswith(("PG", "FERNET_", "FACE_", "DATABASE_URL"))}
    if settings:
        env.update({("PGDATABASE" if k == "dbname" else "PG" + k.upper()): str(v)
                    for k, v in settings.items()})
    result = subprocess.run(args, input=data, capture_output=True, env=env, timeout=180)
    if result.returncode:
        # Never emit stderr, which can contain SQL, passwords or COPY rows.
        reasons = (b"permission denied", b"invalid snapshot", b"does not exist",
                   b"unsupported startup parameter", b"already exists",
                   b"password authentication failed", b"certificate verify failed",
                   b"connection refused", b"could not connect", b"timed out")
        reason = next((s.decode() for s in reasons if s in result.stderr.lower()), "failed")
        raise RuntimeError(Path(args[0]).name + " " + reason)
    return result.stdout


@contextmanager
def temporary_db(fixture=False):
    endpoint = command("docker", "context", "inspect", "--format",
                       "{{.Endpoints.docker.Host}}").decode().strip()
    if os.getenv("DOCKER_HOST") or not endpoint.startswith(("npipe:////./pipe/", "unix:///")):
        raise RuntimeError("Local Docker required")
    password = secrets.token_urlsafe(32)
    mount = ["-v", str(ROOT / "FaceID-Database") + ":/schema:ro"] if fixture else []
    cid = command("docker", "run", "--pull=never", "--rm", "-d", *mount,
                  "--tmpfs", "/var/lib/postgresql/data", "-p", "127.0.0.1::5432",
                  "-e", "POSTGRES_PASSWORD=" + password, IMAGE,
                  "-c", "log_min_error_statement=panic", "-c", "log_statement=none").decode().strip()
    if not re.fullmatch("[0-9a-f]{64}", cid):
        raise RuntimeError("Invalid Docker ID")
    try:
        port = command("docker", "port", cid, "5432").decode().strip().split(":")[-1]
        local = dict(host="127.0.0.1", port=int(port), user="postgres", dbname="postgres",
                     password=password, connect_timeout=3, sslmode="disable")
        for _ in range(60):
            try:
                psycopg2.connect(**local).close()
                break
            except psycopg2.OperationalError:
                time.sleep(.5)
        else:
            raise RuntimeError("Docker startup failed")
        if fixture:
            command("docker", "exec", "-i", cid, "psql", "-Xq", "-U", "postgres",
                    "-v", "ON_ERROR_STOP=1", data=br"""
CREATE ROLE anon; CREATE ROLE authenticated;
CREATE SCHEMA auth;
CREATE TABLE auth.users(id uuid primary key,email text,email_confirmed_at timestamptz,
                        deleted_at timestamptz,banned_until timestamptz);
CREATE FUNCTION auth.uid() RETURNS uuid LANGUAGE sql STABLE AS $$ SELECT NULL::uuid $$;
\i /schema/schema_postgres.sql
\i /schema/migration_admin_from_8.psql
\i /schema/face_submit.sql
INSERT INTO auth.users(id,email) VALUES(gen_random_uuid(),'sample@example.invalid');
""")
        yield local
    finally:
        command("docker", "stop", "-t", "2", cid)


def inventory(cur):
    cur.execute("SET LOCAL TIME ZONE 'UTC'")
    cur.execute("SET LOCAL search_path = pg_catalog")
    cur.execute("""SELECT schemaname,tablename,rowsecurity FROM pg_tables
                   WHERE schemaname IN %s ORDER BY 1,2""", (SCHEMAS,))
    tables = {}
    for schema, name, rls in cur.fetchall():
        cur.execute(sql.SQL("""SELECT sha256(convert_to(to_jsonb(t)::text,'UTF8')) AS digest
                            FROM {} t ORDER BY digest""").format(sql.Identifier(schema, name)))
        digest = hashlib.sha256()
        for row in cur:
            digest.update(row[0])
        tables[schema + "." + name] = [cur.rowcount, digest.hexdigest(), rls]
    if not {"auth.users", "public.sinhvien", "public.yeucaudangkykhuonmat",
            "face_private.gateway"} <= tables.keys():
        raise ValueError("Unexpected source")
    cur.execute("""SELECT schemaname,tablename,policyname,cmd,roles,qual,with_check
                   FROM pg_policies WHERE schemaname IN %s ORDER BY 1,2,3""", (SCHEMAS,))
    policies = cur.fetchall()
    cur.execute("""SELECT n.nspname, p.proname, pg_get_functiondef(p.oid)
                   FROM pg_proc p JOIN pg_namespace n ON n.oid=p.pronamespace
                   WHERE n.nspname IN %s AND p.prokind IN ('f','p')
                   AND NOT EXISTS (SELECT FROM pg_depend d WHERE d.classid='pg_proc'::regclass
                                   AND d.objid=p.oid AND d.deptype='e')""", (SCHEMAS,))
    routines = sorted(cur.fetchall())
    cur.execute("""SELECT n.nspname,c.relname,k.conname,pg_get_constraintdef(k.oid)
                   FROM pg_constraint k JOIN pg_class c ON c.oid=k.conrelid
                   JOIN pg_namespace n ON n.oid=c.relnamespace WHERE n.nspname IN %s""", (SCHEMAS,))
    constraints = sorted(cur.fetchall())
    cur.execute("""SELECT schemaname,sequencename,last_value FROM pg_sequences
                   WHERE schemaname IN %s ORDER BY 1,2""", (SCHEMAS,))
    structure = (policies, routines, constraints, cur.fetchall())
    return dict(tables=tables, structure=hashlib.sha256(repr(structure).encode()).hexdigest())


def vault(secret, salt):
    key = Scrypt(salt=salt, length=32, n=2**17, r=8, p=1).derive(secret.encode())
    return Fernet(base64.urlsafe_b64encode(key))


def backup(source, path, secret):
    path = path.resolve()
    if ROOT in path.parents or len(secret) < 20 or secret in (source["password"], os.getenv("FERNET_KEY")):
        raise ValueError("Use separate credentials and a location outside Git")
    readonly = dict(source, options="-c default_transaction_read_only=on")
    with closing(psycopg2.connect(**readonly)) as conn, conn.cursor() as cur:
        conn.set_session(isolation_level="REPEATABLE READ", readonly=True)
        cur.execute("SELECT pg_export_snapshot()")
        token = cur.fetchone()[0]
        manifest = inventory(cur)
        archive = command(PG / "pg_dump.exe", "-w", "-Fc", "--snapshot", token,
                          "--lock-wait-timeout=10s", settings=readonly)
    if not archive.startswith(b"PGDMP"):
        raise ValueError("Archive missing")
    salt = os.urandom(16)
    payload = json.dumps(manifest).encode() + b"\n" + archive
    encrypted = MAGIC + salt + vault(secret, salt).encrypt(payload)
    with path.open("xb") as f:
        f.write(encrypted)
        f.flush()
        os.fsync(f.fileno())
    if path.read_bytes() != encrypted:
        raise IOError("Backup write failed")


def unseal(path, secret):
    blob = path.read_bytes()
    if not blob.startswith(MAGIC):
        raise ValueError("Unknown format")
    body = blob[len(MAGIC):]
    manifest, archive = vault(secret, body[:16]).decrypt(body[16:]).split(b"\n", 1)
    return json.loads(manifest), archive


def check_key(cur, key):
    register_vector(cur)
    records = snapshot(cur)
    if not records or any(row["raw"] is None for row in records):
        raise ValueError("Missing reference vector")
    # Verify this exact key independently of any fallback keys in the application.
    primary = Fernet(key)
    for row in records:
        raw = primary.decrypt(bytes.fromhex(row["cipher"]))
        if raw.hex() != row["raw"]:
            raise ValueError("Vector mismatch")
    return len(records)


def restore(path, secret, key=None, prepare=False, drill=False):
    expected, archive = unseal(path, secret)
    with temporary_db() as local:
        with closing(psycopg2.connect(**local)) as conn, conn.cursor() as cur:
            cur.execute("""CREATE SCHEMA extensions; CREATE SCHEMA auth; CREATE SCHEMA face_private; CREATE SCHEMA faceid_private;
                CREATE EXTENSION vector;
                CREATE EXTENSION pgcrypto SCHEMA extensions;
                CREATE EXTENSION "uuid-ossp" SCHEMA extensions;
                CREATE ROLE anon; CREATE ROLE authenticated; CREATE ROLE authenticator;
                CREATE ROLE service_role; CREATE ROLE dashboard_user;
                CREATE ROLE supabase_admin; CREATE ROLE supabase_auth_admin;
                CREATE ROLE supabase_storage_admin; CREATE ROLE supabase_realtime_admin;
                CREATE ROLE supabase_read_only_user;""")
            conn.commit()
        command(PG / "pg_restore.exe", "-w", "-d", "postgres", "--single-transaction",
                "--no-owner", *["--schema=" + s for s in SCHEMAS], data=archive, settings=local)
        with closing(psycopg2.connect(**local)) as conn, conn.cursor() as cur:
            if inventory(cur) != expected:
                raise ValueError("Restore mismatch")
            print("Restore verified. Tables:", len(expected["tables"]))
            cur.execute("SET LOCAL search_path = public, extensions")
            if key:
                print("Fernet verified. Samples:", check_key(cur, key))
            else:
                print("Fernet NOT verified.")
            if prepare or drill:
                register_vector(cur)
                body = challenge(snapshot(cur), archive)
                if drill:
                    test_probe(body, key)
                else:
                    print("Probe PIN (not a verification):", hashlib.sha256(body).hexdigest())


def rehearse():
    from tempfile import TemporaryDirectory
    import numpy as np

    key = Fernet.generate_key()
    secret = secrets.token_urlsafe(32)
    vector = np.ones(512, dtype="<f4")
    cipher = Fernet(key).encrypt(vector.tobytes())
    with TemporaryDirectory() as folder:
        path = Path(folder) / "drill.enc"
        with temporary_db(fixture=True) as source:
            with closing(psycopg2.connect(**source)) as conn, conn.cursor() as cur:
                register_vector(conn)
                cur.execute("INSERT INTO lophoc(ten_lop) VALUES ('QA')")
                cur.execute("""INSERT INTO sinhvien(ma_sv,ho_ten,lop_id,vector_tho,vector_khuon_mat,vector_version)
                    VALUES('QA','QA',1,%s,%s,'insightface_buffalo_l_v1')""", (vector, cipher))
                cur.execute("""INSERT INTO yeucaudangkykhuonmat(sinh_vien_id,vector_tho_tam,
                    vector_khuon_mat_tam,vector_version) VALUES(1,%s,%s,'insightface_buffalo_l_v1')""",
                            (vector, cipher))
                conn.commit()
                try:
                    check_key(cur, Fernet.generate_key())
                except InvalidToken:
                    print("Wrong Fernet key rejected")
                else:
                    raise AssertionError
            backup(source, path, secret)
        restore(path, secret, key, drill=True)
        for password in (secrets.token_urlsafe(32), secret):
            if password == secret:
                damaged = bytearray(path.read_bytes())
                damaged[-20] ^= 1
                path.write_bytes(damaged)
            try:
                unseal(path, password)
            except InvalidToken:
                continue
            raise AssertionError
        print("Wrong backup password and damaged file rejected")


def challenge(records, archive):
    from fernet_probe import LIMIT

    nonce = hashlib.sha256(archive).digest()
    if not records or any(not row["raw"] for row in records):
        raise ValueError("No reference for probe")
    samples = [[bytes.fromhex(row["cipher"]).decode("ascii"),
                hashlib.sha256(nonce + bytes.fromhex(row["raw"])).hexdigest()]
               for row in records]
    body = json.dumps(dict(nonce=nonce.hex(), samples=samples), separators=(",", ":")).encode()
    if len(body) > LIMIT:
        raise ValueError("Probe too large")
    return body


def test_probe(body, key):
    import fernet_probe
    from fastapi.testclient import TestClient
    from unittest.mock import patch

    pin = hashlib.sha256(body).hexdigest()
    with patch.object(fernet_probe, "PIN", pin), patch.dict(os.environ, FERNET_KEY=key.decode()):
        with TestClient(fernet_probe.app) as client:
            result = client.post("/api/check", content=body)
            if result.status_code != 204 or result.content or "no-store" not in result.headers["cache-control"]:
                raise AssertionError
            if client.post("/api/check", content=body + b" ").status_code != 404:
                raise AssertionError
            os.environ["FERNET_KEY"] = Fernet.generate_key().decode()
            if client.post("/api/check", content=body).status_code != 404:
                raise AssertionError
    print("Local Vercel probe verified, wrong key and altered request blocked")


@contextmanager
def cloud_ca(path=None):
    if path:
        yield path
        return
    from tempfile import TemporaryDirectory
    from urllib.request import urlopen
    from cryptography import x509
    from cryptography.hazmat.primitives import hashes

    url = "https://supabase-downloads.s3-ap-southeast-1.amazonaws.com/prod/ssl/prod-ca-2021.crt"
    with urlopen(url, timeout=12) as response:
        cert = x509.load_pem_x509_certificate(response.read(16384))
    if cert.fingerprint(hashes.SHA256()).hex() != "807025ad50d4ed219d2c9c7d299c004f824eb00cf7f65afef607d07b72e6cafa":
        raise ValueError("Check Supabase CA")
    from cryptography.hazmat.primitives.serialization import Encoding
    with TemporaryDirectory() as folder:
        root = Path(folder) / "supabase.crt"
        root.write_bytes(cert.public_bytes(Encoding.PEM))
        yield root


def cloud_backup(path, secret, password, pool, ca=None):
    if not password or pool not in (None, "aws-0", "aws-1"):
        raise ValueError("Invalid connection")
    host = (pool + "-ap-northeast-1.pooler.supabase.com" if pool
            else "db." + PROJECT + ".supabase.co")
    with cloud_ca(ca) as root:
        source = dict(host=host, user="postgres." + PROJECT if pool else "postgres",
                      port=5432, dbname="postgres", connect_timeout=12, sslmode="verify-full",
                      sslrootcert=str(root), password=password)
        backup(source, path, secret)


def main():
    import getpass
    import warnings

    if any(k in os.environ for k in ("PGHOSTADDR", "PGSERVICE", "PGOPTIONS", "PGSSLKEY", "PGSSLCERT")):
        raise RuntimeError("Conflicting PostgreSQL environment")

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=("rehearse", "backup", "restore"), nargs="?", default="rehearse")
    parser.add_argument("--file", type=Path)
    parser.add_argument("--ca", type=Path)
    parser.add_argument("--pool", choices=("aws-0", "aws-1"))
    parser.add_argument("--check-key", action="store_true")
    parser.add_argument("--prepare-pin", action="store_true")
    args = parser.parse_args()
    if args.action == "rehearse":
        return rehearse()
    if not args.file or not sys.stdin.isatty():
        parser.error("Use an interactive terminal and --file outside the project")
    warnings.simplefilter("error", getpass.GetPassWarning)
    secret = getpass.getpass("Independent backup passphrase (20+ characters): ")
    if args.action == "backup":
        if secret != getpass.getpass("Confirm backup passphrase: "):
            raise ValueError("Mismatch")
        cloud_backup(args.file, secret, getpass.getpass("Supabase database password: "),
                     args.pool, args.ca)
        print("Encrypted backup written. Testing restore.")
    key = getpass.getpass("Original Fernet key: ") if args.check_key else None
    if args.check_key and (not key or key == secret):
        raise ValueError("Invalid key")
    restore(args.file, secret, key, prepare=args.prepare_pin)


if __name__ == "__main__":
    try:
        main()
    except Exception as exc:
        sys.exit("STOP: " + type(exc).__name__ + ". Verification incomplete. Do not migrate.")


