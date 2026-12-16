"""Run only the image's worker. The supervisor is outside the maintenance boot."""
import os
from pathlib import Path
import shutil
import signal
import subprocess
import time

from evidence import STATE, WORKER, read, require, save

ENV = ["env", "-i", "LC_ALL=C", "HOME=/root", "PATH=/usr/sbin:/usr/bin:/sbin:/bin",
       "HANDTOP_UPDATE_NO_POWER_ACTION=1", "HANDTOP_UPDATE_CHROOT=1"]


def interrupt(process, root):
    # The one direct child of unshare is PID 1 inside the nested namespace.
    # Pin that exact process and verify its root before stopping it. The kernel
    # reaps the entire boot (including apt's separate sessions) on PID 1 exit.
    pid = process.pid
    child, = Path(f"/proc/{pid}/task/{pid}/children").read_text().split()
    fd = os.pidfd_open(int(child))
    try:
        require(os.path.samefile(f"/proc/{child}/root", root), "unexpected maintenance root")
        require(Path(f"/proc/{child}/status").read_text().split("NSpid:")[1]
                .splitlines()[0].split()[-1] == "1", "expected a private PID namespace")
        signal.pidfd_send_signal(fd, signal.SIGKILL)
    finally:
        os.close(fd)
    require(process.wait(timeout=60) != 0, "interrupted boot succeeded unexpectedly")


def apply(root, folder, label, plan, gen, cut=False):
    cmd = ["unshare", "--net", "--pid", "--fork", "--kill-child", "--mount",
           "--mount-proc=" + str(root / "proc"), "chroot", root, *ENV]
    marker = root / "run/keyring.cut"
    if cut:
        require(not marker.exists(), "stale interruption marker")
        shutil.copyfile(folder.parent / "cut.so", root / "run/cut.so")
        cmd += ["LD_PRELOAD=/run/cut.so", "HANDTOP_CUT=/run/keyring.cut"]
    cmd += ["/" + WORKER, "apply"]
    print(label, "offline apply", plan["id"], gen, flush=True)
    start = time.monotonic()
    next_report = start + 30
    with subprocess.Popen(cmd) as p:
        try:
            while p.poll() is None:
                if cut and marker.is_file() and marker.stat().st_size:
                    interrupt(p, root)
                    print("Interrupted after handtop-keyring installed", flush=True)
                    return
                now = time.monotonic()
                require(now - start < 7200, "maintenance timeout")
                if now >= next_report:
                    print(label, "apply still running", round(now - start), "s", flush=True)
                    next_report = now + 30
                time.sleep(0.2 if cut else 1)
        finally:
            if p.poll() is None:
                p.kill()  # --kill-child tears down this private boot on timeout too
                p.wait(timeout=60)
    require(not cut, "apply ended without a confirmed keyring interruption")
    result = read(root / STATE / "last-result.json")
    save(folder / (label + "-result.json"), result)
    require(p.returncode == 0 and result["ok"] and result["final"]
            and (result["plan"], result["gen"]) == (plan["id"], gen)
            and not os.path.lexists(root / "system-update"), f"{label} failed: {result}")
