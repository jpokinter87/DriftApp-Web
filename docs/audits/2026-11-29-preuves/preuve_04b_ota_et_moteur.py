"""Preuves Phase 3 (suite) — Conflit stash update_driftapp.sh, jog pendant tracking, rejeu IPC, concurrence."""

import json
from pathlib import Path
import subprocess
import tempfile
import threading

from services.ipc_manager import IpcManager
import services.ipc_manager as ipc_mod

print("=== 1. UPDATE_DRIFTAPP.SH: git show :1: EXTRAIT LE PRÉ-PULL (PAS UPSTREAM) ===")
with tempfile.TemporaryDirectory() as td:
    base = Path(td)
    upstream = base / "upstream.git"
    local = base / "local"
    subprocess.run(["git", "init", "-q", "--bare", "-b", "main", str(upstream)], check=True)
    subprocess.run(["git", "clone", "-q", str(upstream), str(local)], check=True)
    subprocess.run(["git", "config", "user.email", "t@t"], cwd=local, check=True)
    subprocess.run(["git", "config", "user.name", "t"], cwd=local, check=True)
    (local / "f.txt").write_text("V1_BASE\n")
    subprocess.run(["git", "add", "f.txt"], cwd=local, check=True)
    subprocess.run(["git", "commit", "-q", "-m", "v1"], cwd=local, check=True)
    subprocess.run(["git", "push", "-q", "origin", "main"], cwd=local, check=True)
    other = base / "other"
    subprocess.run(["git", "clone", "-q", str(upstream), str(other)], check=True)
    subprocess.run(["git", "config", "user.email", "t@t"], cwd=other, check=True)
    subprocess.run(["git", "config", "user.name", "t"], cwd=other, check=True)
    (other / "f.txt").write_text("V2_UPSTREAM\n")
    subprocess.run(["git", "commit", "-aq", "-m", "v2"], cwd=other, check=True)
    subprocess.run(["git", "push", "-q", "origin", "main"], cwd=other, check=True)
    (local / "f.txt").write_text("V_LOCAL_USER\n")
    subprocess.run(["git", "stash", "push", "-q"], cwd=local, check=True)
    subprocess.run(["git", "pull", "-q", "--ff-only", "origin", "main"], cwd=local, check=True)
    subprocess.run(["git", "stash", "pop", "-q"], cwd=local, capture_output=True)
    s1 = subprocess.run(
        ["git", "show", ":1:f.txt"], cwd=local, capture_output=True, text=True
    ).stdout.strip()
    s2 = subprocess.run(
        ["git", "show", ":2:f.txt"], cwd=local, capture_output=True, text=True
    ).stdout.strip()
    print(
        f"git show :1:f.txt (update_driftapp.sh:240) = {s1!r} | git show :2:f.txt (vrai upstream) = {s2!r}"
    )

print("\n=== 2. REJEU COMMANDE RÉSIDUELLE AU DÉMARRAGE DE MotorService (IpcManager) ===")
with tempfile.TemporaryDirectory() as td:
    tdp = Path(td)
    old_cmd, old_st = ipc_mod.COMMAND_FILE, ipc_mod.STATUS_FILE
    try:
        ipc_mod.COMMAND_FILE = tdp / "motor_command.json"
        ipc_mod.STATUS_FILE = tdp / "motor_status.json"
        ipc_mod.COMMAND_FILE.write_text(
            json.dumps({"id": "old-crash-1", "command": "goto", "angle": 180})
        )
        fresh_ipc = IpcManager()
        replayed = fresh_ipc.read_command()
        print(f"Nouvelle instance IpcManager() lit vieille commande : {replayed}")
    finally:
        ipc_mod.COMMAND_FILE, ipc_mod.STATUS_FILE = old_cmd, old_st

print("\n=== 3. CONCURRENCE write_status SUR motor_status.tmp FIXE ===")
with tempfile.TemporaryDirectory() as td:
    tdp = Path(td)
    old_cmd, old_st = ipc_mod.COMMAND_FILE, ipc_mod.STATUS_FILE
    errors = []
    try:
        ipc_mod.COMMAND_FILE = tdp / "motor_command.json"
        ipc_mod.STATUS_FILE = tdp / "motor_status.json"
        ipc = IpcManager()
        shared = {"status": "moving", "position": 0.0}

        def writer(wid):
            for i in range(80):
                try:
                    shared[f"k{wid}_{i % 3}"] = i
                    ipc.write_status(shared)
                    shared.pop(f"k{wid}_{(i + 1) % 3}", None)
                except Exception as e:
                    errors.append(f"{type(e).__name__}: {e}")

        t1 = threading.Thread(target=writer, args=(1,))
        t2 = threading.Thread(target=writer, args=(2,))
        t1.start()
        t2.start()
        t1.join()
        t2.join()
        print(
            f"Erreurs levées sur 2 threads concurrents (80 iters) : count={len(errors)} exemples={errors[:3]}"
        )
    finally:
        ipc_mod.COMMAND_FILE, ipc_mod.STATUS_FILE = old_cmd, old_st
