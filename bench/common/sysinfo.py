"""Write bench/results/environment.json (hardware, OS, versions, git SHA). No secrets."""
import json, os, platform, subprocess, sys, datetime, importlib.metadata as md
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]


def _run(cmd, cwd=None):
    try:
        return subprocess.check_output(cmd, cwd=cwd, text=True, stderr=subprocess.DEVNULL, timeout=20).strip()
    except Exception:
        return None


def _ver(pkg):
    try:
        return md.version(pkg)
    except Exception:
        return None


def collect():
    cpu_count = os.cpu_count()
    mem_gb = None
    try:
        import ctypes

        class MS(ctypes.Structure):
            _fields_ = [("l", ctypes.c_ulong), ("m", ctypes.c_ulong), ("total", ctypes.c_ulonglong),
                        ("a", ctypes.c_ulonglong), ("tp", ctypes.c_ulonglong), ("ap", ctypes.c_ulonglong),
                        ("tv", ctypes.c_ulonglong), ("av", ctypes.c_ulonglong), ("e", ctypes.c_ulonglong)]
        ms = MS(); ms.l = ctypes.sizeof(MS)
        ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(ms))
        mem_gb = round(ms.total / 2**30, 1)
    except Exception:
        try:
            mem_gb = round(os.sysconf("SC_PAGE_SIZE") * os.sysconf("SC_PHYS_PAGES") / 2**30, 1)
        except Exception:
            pass
    return {
        "generated_at_utc": datetime.datetime.now(datetime.timezone.utc).isoformat(),
        "git_sha": _run(["git", "rev-parse", "HEAD"], cwd=ROOT),
        "git_branch": _run(["git", "rev-parse", "--abbrev-ref", "HEAD"], cwd=ROOT),
        "os": platform.platform(),
        "machine": platform.machine(),
        "processor": platform.processor(),
        "cpu_logical_cores": cpu_count,
        "ram_gb": mem_gb,
        "python": sys.version.split()[0],
        "node": _run(["node", "--version"]),
        "docker": _run(["docker", "--version"]),
        "postgres_image": "postgres:16-alpine",
        "redis_image": "redis:7-alpine",
        "packages": {p: _ver(p) for p in ["litellm", "sqlalchemy", "asyncpg", "scikit-learn", "pydantic", "pytest"]},
        "note": "Single laptop; load generator, gateway, DB and Redis are co-located.",
    }


if __name__ == "__main__":
    out_dir = ROOT / "bench" / "results"
    out_dir.mkdir(exist_ok=True)
    out = out_dir / "environment.json"
    out.write_text(json.dumps(collect(), indent=2))
    print(f"wrote {out}")
