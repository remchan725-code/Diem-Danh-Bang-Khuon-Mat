"""Interactive Windows backup. Accept credentials only inside the local masked form."""
import os
from pathlib import Path
import sys
from datetime import datetime
import tkinter as tk
from tkinter import ttk

import psycopg2
from recovery_drill import PROJECT, cloud_backup, restore, unseal


def prompt(path):
    window = tk.Tk()
    window.title("FaceID · Sao lưu Supabase")
    window.attributes("-topmost", True)
    frame = ttk.Frame(window, padding=22)
    frame.grid()
    ttk.Label(frame, text="Sao lưu và khôi phục thử", font=("Segoe UI", 15, "bold")).grid(sticky="w")
    ttk.Label(frame, text=f"{PROJECT} · Tokyo · Chỉ đọc Cloud", padding=(0, 8)).grid(sticky="w")
    entries = []
    for label in ("Mật khẩu database Supabase (postgres)",
                  "Mật khẩu riêng cho bản sao (ít nhất 20 ký tự)",
                  "Nhập lại mật khẩu bản sao"):
        ttk.Label(frame, text=label).grid(sticky="w")
        entry = ttk.Entry(frame, width=56, show="*", exportselection=False)
        entry.grid(sticky="we", pady=(4, 12))
        entries.append(entry)
    ttk.Label(frame, wraplength=410, text=f"Lưu riêng mật khẩu bản sao để mở lại sau này. Không dùng khóa Fernet.\n\nTệp mã hóa trên máy\n{path}").grid(sticky="w")
    status = ttk.Label(frame, foreground="#b42318", wraplength=410)
    status.grid(sticky="w", pady=8)
    result = []
    def confirm(event=None):
        password, secret, repeat = (entry.get() for entry in entries)
        if not password or len(secret.strip()) < 20 or secret == password or secret != repeat:
            status.configure(text="Kiểm tra đủ 3 ô, hai mật khẩu phải khác nhau và phần nhập lại phải khớp.")
            return
        result.extend((password, secret))
        window.destroy()
    buttons = ttk.Frame(frame)
    buttons.grid(sticky="e")
    ttk.Button(buttons, text="Hủy", command=window.destroy).pack(side="left", padx=8)
    ttk.Button(buttons, text="Sao lưu và thử", command=confirm).pack(side="left")
    window.bind("<Return>", confirm)
    window.bind("<Escape>", lambda _: window.destroy())
    entries[0].focus_set()
    window.mainloop()
    return result


def main():
    if any(k in os.environ for k in ("PGHOSTADDR", "PGSERVICE", "PGOPTIONS", "PGSSLKEY", "PGSSLCERT")):
        sys.exit("Conflicting PG settings")
    path = Path(os.environ["LOCALAPPDATA"]) / "FaceID" / "Backups" / datetime.now().strftime("supabase-%Y%m%d-%H%M%S.enc")
    print("Waiting for private input", flush=True)
    values = prompt(path)
    if not values:
        sys.exit("Cancelled")
    password, secret = values
    values.clear()
    path.parent.mkdir(parents=True, exist_ok=True)
    print("Reading snapshot", flush=True)
    try:
        cloud_backup(path, secret, password, "aws-0")
    finally:
        del password
    print("Archive saved:", path.name, path.stat().st_size, flush=True)
    manifest, _ = unseal(path, secret)
    print("Archive authenticated, tables:", len(manifest["tables"]), flush=True)
    restore(path, secret)


if __name__ == "__main__":
    try:
        main()
    except psycopg2.Error as exc:
        category = next((k for k in ["authentication failed", "certificate verify failed",
                        "permission denied", "unsupported startup parameter", "timeout"]
                        if k in str(exc).lower()), "database error")
        sys.exit(f"Stopped: {category} {exc.pgcode or ''}")
    except Exception as exc:
        detail = str(exc) if type(exc) is RuntimeError and str(exc).startswith(("pg_dump.exe ", "pg_restore.exe ", "docker ")) else ""
        sys.exit(f"Stopped: {type(exc).__name__} {detail}")
