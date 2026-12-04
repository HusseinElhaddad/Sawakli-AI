"""QA-05 WS5: measure the agreed performance thresholds on a disposable database (DoD-4).

Measured, not gated: numbers are recorded for the task document; nothing here fails CI.

Usage, from the repository root, after creating a fresh migrated *_test database with the QA-00
harness (migration 0009 seeds the 90-day Nour Fashion Co. dataset):

    QA05_PERF_DATABASE_URL=postgresql+psycopg://postgres@127.0.0.1:5436/qa05_perf_test \
    python scripts/integration_harness.py fresh-db QA05_PERF_DATABASE_URL
    python scripts/qa05_measure.py --out <evidence folder>

What it measures (warm-up requests are discarded):
  P1  AI-06 run_pipeline called directly on the Nour dataset, all campaigns      N=30 (+3 warm-up)
  P2  GET campaign list / detail / metrics on the live API, sequential           N=30 each (+3)
  P3  POST /api/analysis/refresh until job_id is returned                        N=30 (+3)
  P4  refresh -> real Worker process -> SUCCESS -> /api/recommendations serves   N=10
  P5  5 concurrent users x 20 requests across dashboard and AI-output routes     1 x 100 requests
  P6  stress: 10 orgs x 3 simultaneous refresh clicks + 3 older LOW jobs, drained by two
      real Worker loops with the real pipeline; same invariants as the CI test
      (tests/qa05/scenarios.py), which runs the scenario with 3 orgs only     --p6-runs (default 1)

Run a subset with --only, e.g. `--only P6 --p6-runs 5`.

Safety: the database URL must pass the QA-00 guards (plain lowercase name ending in _test, no
query parameters, SELECT current_database() check). The API's JWT secret and the demo password
are generated at random for this run, passed only through child-process environments and never
printed or written. Output goes only to --out (raw JSON plus a markdown summary).
"""

from __future__ import annotations

import argparse
import ctypes
import json
import math
import os
import platform
import secrets
import statistics
import subprocess
import sys
import threading
import time
from collections.abc import Callable
from datetime import UTC, datetime
from pathlib import Path
from typing import Any
from uuid import UUID, uuid4

REPO = Path(__file__).resolve().parents[1]
BACKEND = REPO / "apps" / "backend"
NOUR = UUID("550e8400-e29b-41d4-a716-446655440000")
DEMO_EMAIL = "demo@nourfashion.example"
API_PORT = 8010
THRESHOLDS = {
    "P1": ("p95 < 10 s", 10.0),
    "P2": ("p95 < 500 ms", 0.5),
    "P3": ("p95 < 200 ms", 0.2),
    "P4": ("p95 <= 30 s (agreed at CP1)", 30.0),
    "P5": ("0 errors and p95 < 500 ms", 0.5),
}
ALL_MEASUREMENTS = ("P1", "P2", "P3", "P4", "P5", "P6")


def measure_p6(client: Any, orgs: int, low: int, runs: int) -> dict[str, Any]:
    """The 10-organization two-Worker stress (moved out of CI at CP1); invariants asserted."""
    if str(BACKEND) not in sys.path:
        sys.path.insert(0, str(BACKEND))
    from tests.qa05.scenarios import run_fleet_stress

    outcomes: list[dict[str, Any]] = []
    for _ in range(runs):
        started = time.perf_counter()
        try:
            result = run_fleet_stress(client, high=orgs, low=low)
            outcomes.append(
                {
                    "passed": True,
                    "drain_seconds": result["drain_seconds"],
                    "jobs": result["jobs"],
                    "wall_seconds": time.perf_counter() - started,
                }
            )
        except AssertionError as exc:  # an invariant broke: record it, never hide it
            outcomes.append(
                {
                    "passed": False,
                    "error": str(exc)[:500],
                    "wall_seconds": time.perf_counter() - started,
                }
            )
    drains = [o["drain_seconds"] for o in outcomes if o["passed"]]
    return {
        "organizations": orgs,
        "low_jobs": low,
        "runs": outcomes,
        "passed": sum(o["passed"] for o in outcomes),
        **(stats(drains) if drains else {"n": 0}),
    }


def stats(samples: list[float]) -> dict[str, float | int]:
    ordered = sorted(samples)
    rank = max(1, math.ceil(0.95 * len(ordered)))  # nearest-rank p95
    return {
        "n": len(ordered),
        "median": statistics.median(ordered),
        "p95": ordered[rank - 1],
        "max": ordered[-1],
        "mean": statistics.fmean(ordered),
    }


def environment(db_version: str) -> dict[str, Any]:
    ram_gb: float | None = None
    if sys.platform == "win32":

        class MemoryStatus(ctypes.Structure):
            _fields_ = [
                ("dwLength", ctypes.c_ulong),
                ("dwMemoryLoad", ctypes.c_ulong),
                ("ullTotalPhys", ctypes.c_ulonglong),
                ("ullAvailPhys", ctypes.c_ulonglong),
                ("ullTotalPageFile", ctypes.c_ulonglong),
                ("ullAvailPageFile", ctypes.c_ulonglong),
                ("ullTotalVirtual", ctypes.c_ulonglong),
                ("ullAvailVirtual", ctypes.c_ulonglong),
                ("sullAvailExtendedVirtual", ctypes.c_ulonglong),
            ]

        status = MemoryStatus()
        status.dwLength = ctypes.sizeof(MemoryStatus)
        if ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(status)):  # type: ignore[attr-defined]
            ram_gb = round(status.ullTotalPhys / 2**30, 1)

    def run(*command: str) -> str:
        try:
            return subprocess.run(
                command, capture_output=True, text=True, timeout=30, check=False
            ).stdout.strip()
        except OSError:
            return "unavailable"

    return {
        "measured_at": datetime.now(UTC).isoformat(timespec="seconds"),
        "commit": run("git", "-C", str(REPO), "rev-parse", "HEAD"),
        "os": platform.platform(),
        "cpu": platform.processor(),
        "logical_cpus": os.cpu_count(),
        "ram_gb": ram_gb,
        "python": platform.python_version(),
        "docker_server": run("docker", "version", "--format", "{{.Server.Version}}"),
        "postgres": db_version,
        "dataset": "Nour Fashion Co. 90-day seed (migration 0009): 4 campaigns, 360 daily rows",
    }


def guarded_url() -> Any:
    import sqlalchemy as sa

    sys.path.insert(0, str(REPO / "scripts"))
    from integration_harness import _require_disposable, _verify_connected

    url = sa.engine.make_url(os.environ["QA05_PERF_DATABASE_URL"])
    _require_disposable("QA05_PERF_DATABASE_URL", url, "_test")
    _verify_connected("QA05_PERF_DATABASE_URL", url, "_test")
    return url


def measure_p1(n: int, warmup: int) -> dict[str, Any]:
    """AI-06 run_pipeline on the Nour data, one reserved job and run per call."""
    import sqlalchemy as sa

    from sawakli.ai.contracts import PipelineRequest
    from sawakli.ai.pipeline import run_pipeline
    from sawakli.db.session import SessionLocal

    with SessionLocal() as db:
        as_of = db.scalar(
            sa.text("SELECT max(date) FROM daily_metrics WHERE organization_id=:o"), {"o": NOUR}
        )
    samples: list[float] = []
    statuses: list[str] = []
    for index in range(warmup + n):
        job_id, run_id = uuid4(), uuid4()
        with SessionLocal() as db:
            db.execute(
                sa.text(
                    "INSERT INTO jobs (id, organization_id, status, priority, created_at, "
                    "claimed_at, model_run_id, job_type) VALUES (:id, :o, 'RUNNING', 'LOW', "
                    ":created, now(), :run, 'ANALYSIS')"
                ),
                {
                    "id": job_id,
                    "o": NOUR,
                    "created": datetime.combine(as_of, datetime.min.time()),
                    "run": run_id,
                },
            )
            db.commit()
        request = PipelineRequest(
            organization_id=NOUR, job_id=job_id, model_run_id=run_id, as_of=as_of, campaign_ids=None
        )
        started = time.perf_counter()
        outcome = run_pipeline(request, cancellation=lambda: False)
        elapsed = time.perf_counter() - started
        with SessionLocal() as db:
            db.execute(sa.text("UPDATE jobs SET status='SUCCESS' WHERE id=:id"), {"id": job_id})
            db.commit()
        if index >= warmup:
            samples.append(elapsed)
            statuses.append(str(getattr(outcome.status, "value", outcome.status)))
    return {
        "as_of": str(as_of),
        "statuses": sorted(set(statuses)),
        "seconds": samples,
        **stats(samples),
    }


class Api:
    def __init__(self, env: dict[str, str]) -> None:
        self.base = f"http://127.0.0.1:{API_PORT}"
        self.process = subprocess.Popen(
            [
                sys.executable,
                "-m",
                "uvicorn",
                "sawakli.api.main:app",
                "--host",
                "127.0.0.1",
                "--port",
                str(API_PORT),
                "--log-level",
                "warning",
            ],
            cwd=BACKEND,
            env=env,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )
        import httpx

        deadline = time.monotonic() + 60
        while time.monotonic() < deadline:
            if self.process.poll() is not None:  # our server died (e.g. port in use)
                raise RuntimeError(f"API process exited with code {self.process.returncode}")
            try:
                if httpx.get(f"{self.base}/health", timeout=2).status_code == 200:
                    return
            except httpx.HTTPError:
                time.sleep(0.5)
        self.stop()
        raise RuntimeError("API did not become healthy within 60 s")

    def stop(self) -> None:
        self.process.terminate()
        try:
            self.process.wait(timeout=20)
        except subprocess.TimeoutExpired:
            self.process.kill()


def timed(call: Callable[[], Any]) -> tuple[float, Any]:
    started = time.perf_counter()
    result = call()
    return time.perf_counter() - started, result


def measure_p2(client: Any, headers: dict[str, str], n: int, warmup: int) -> dict[str, Any]:
    campaigns = client.get(f"/api/orgs/{NOUR}/campaigns", headers=headers).json()
    first = campaigns[0]["id"]
    span = {"from": "2026-05-23", "to": "2026-08-20"}
    routes = {
        "campaign list": lambda: client.get(f"/api/orgs/{NOUR}/campaigns", headers=headers),
        "campaign detail": lambda: client.get(
            f"/api/orgs/{NOUR}/campaigns/{first}", headers=headers
        ),
        "campaign metrics (90 days)": lambda: client.get(
            f"/api/orgs/{NOUR}/campaigns/{first}/metrics", params=span, headers=headers
        ),
    }
    result: dict[str, Any] = {}
    for name, call in routes.items():
        samples = []
        for index in range(warmup + n):
            elapsed, response = timed(call)
            if response.status_code != 200:
                raise RuntimeError(f"P2 {name}: HTTP {response.status_code}")
            if index >= warmup:
                samples.append(elapsed)
        result[name] = {"seconds": samples, **stats(samples)}
    return result


def measure_p3(client: Any, headers: dict[str, str], n: int, warmup: int) -> dict[str, Any]:
    import sqlalchemy as sa

    from sawakli.db.session import SessionLocal

    samples = []
    for index in range(warmup + n):
        elapsed, response = timed(
            lambda: client.post("/api/analysis/refresh", json={}, headers=headers)
        )
        if response.status_code != 202:
            raise RuntimeError(f"P3: HTTP {response.status_code}")
        with SessionLocal() as db:  # free the one-in-flight slot so the next call inserts again
            db.execute(
                sa.text("UPDATE jobs SET status='CANCELLED' WHERE id=:id"),
                {"id": response.json()["job_id"]},
            )
            db.commit()
        if index >= warmup:
            samples.append(elapsed)
    return {"seconds": samples, **stats(samples)}


def measure_p5(base: str, headers: dict[str, str], users: int, per_user: int) -> dict[str, Any]:
    import httpx

    with httpx.Client(base_url=base, timeout=30) as probe:
        first = probe.get(f"/api/orgs/{NOUR}/campaigns", headers=headers).json()[0]["id"]
    span = {"from": "2026-05-23", "to": "2026-08-20"}
    paths: list[tuple[str, dict[str, str] | None]] = [
        (f"/api/orgs/{NOUR}/campaigns", None),
        (f"/api/orgs/{NOUR}/campaigns/{first}", None),
        (f"/api/orgs/{NOUR}/campaigns/{first}/metrics", span),
        ("/api/ai/status", None),
        ("/api/forecasts", None),
        ("/api/anomalies", None),
        ("/api/recommendations", None),
        (f"/api/orgs/{NOUR}/export", span),
    ]
    barrier = threading.Barrier(users)
    samples: list[float] = []
    errors: list[str] = []
    lock = threading.Lock()

    def user(offset: int) -> None:
        with httpx.Client(base_url=base, timeout=30) as client:
            barrier.wait(timeout=60)
            for step in range(per_user):
                path, params = paths[(offset + step) % len(paths)]
                started = time.perf_counter()
                try:
                    response = client.get(path, params=params, headers=headers)
                    problem = (
                        None if response.status_code == 200 else f"HTTP {response.status_code}"
                    )
                except Exception as exc:  # noqa: BLE001 - every failure is counted, never dropped
                    problem = type(exc).__name__
                elapsed = time.perf_counter() - started
                with lock:
                    samples.append(elapsed)
                    if problem is not None:
                        errors.append(f"{path}: {problem}")

    def guarded_user(offset: int) -> None:
        try:
            user(offset)
        except Exception as exc:  # noqa: BLE001 - a dead user thread is an error, not silence
            with lock:
                errors.append(f"user {offset} aborted: {type(exc).__name__}")

    threads = [threading.Thread(target=guarded_user, args=(i,)) for i in range(users)]
    started = time.perf_counter()
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join(timeout=300)
    wall = time.perf_counter() - started
    alive = sum(thread.is_alive() for thread in threads)
    if alive:
        errors.append(f"{alive} user thread(s) still running after 300 s")
    missing = users * per_user - len(samples)
    if missing:
        errors.append(f"{missing} request(s) never completed")
    return {
        "users": users,
        "requests_per_user": per_user,
        "errors": errors,
        "error_count": len(errors),
        "wall_seconds": wall,
        "seconds": samples,
        **stats(samples),
    }


def measure_p4(client: Any, headers: dict[str, str], env: dict[str, str], n: int) -> dict[str, Any]:
    import sqlalchemy as sa

    from sawakli.db.session import SessionLocal

    worker = subprocess.Popen(
        [sys.executable, "-m", "sawakli.worker"],
        cwd=BACKEND,
        env=env,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )
    rounds: list[dict[str, Any]] = []
    try:
        for _ in range(n):
            started = time.perf_counter()
            job = client.post("/api/analysis/refresh", json={}, headers=headers).json()["job_id"]
            status = "PENDING"
            deadline = time.monotonic() + 180
            while time.monotonic() < deadline:
                status = client.get(f"/api/jobs/{job}/status", headers=headers).json()["status"]
                if status in {"SUCCESS", "FAILED", "CANCELLED", "PARTIAL_SUCCESS"}:
                    break
                time.sleep(0.25)
            served = False
            if status == "SUCCESS":
                with SessionLocal() as db:
                    run = db.scalar(
                        sa.text("SELECT model_run_id FROM jobs WHERE id=:id"), {"id": job}
                    )
                body = client.get("/api/recommendations", headers=headers).json()
                served = (body.get("run") or {}).get("id") == str(run)
            rounds.append(
                {
                    "job_status": status,
                    "served_by_api": served,
                    "seconds": time.perf_counter() - started,
                }
            )
    finally:
        worker.terminate()
        try:
            worker.wait(timeout=20)
        except subprocess.TimeoutExpired:
            worker.kill()
    samples = [r["seconds"] for r in rounds if r["job_status"] == "SUCCESS" and r["served_by_api"]]
    return {
        "rounds": rounds,
        "completed": len(samples),
        "worker_poll_interval_s": 5,
        **(stats(samples) if samples else {"n": 0}),
    }


def summary(env: dict[str, Any], results: dict[str, Any]) -> str:
    def ms(value: float) -> str:
        return f"{value * 1000:.0f} ms"

    lines = [
        "# QA-05 performance run (indicative: Windows laptop + Docker, not a benchmark server)",
        "",
        "| Item | Value |",
        "|---|---|",
        *(f"| {key} | {value} |" for key, value in env.items()),
        "",
        "| ID | Measurement | N | Median | p95 | Max | Agreed threshold | Result |",
        "|---|---|---|---|---|---|---|---|",
    ]

    def verdict(key: str, p95: float, ok_extra: bool = True) -> str:
        return "PASS" if p95 < THRESHOLDS[key][1] and ok_extra else "FAIL"

    if "P1" in results:
        p1 = results["P1"]
        lines.append(
            f"| P1 | run_pipeline, Nour, all campaigns (as of {p1['as_of']}; outcome "
            f"{', '.join(p1['statuses'])}) | {p1['n']} | {p1['median']:.2f} s | "
            f"{p1['p95']:.2f} s | {p1['max']:.2f} s | {THRESHOLDS['P1'][0]} | "
            f"{verdict('P1', p1['p95'], p1['statuses'] == ['SUCCESS'])} |"
        )
    for name, row in results.get("P2", {}).items():
        lines.append(
            f"| P2 | GET {name} | {row['n']} | {ms(row['median'])} | {ms(row['p95'])} | "
            f"{ms(row['max'])} | {THRESHOLDS['P2'][0]} | {verdict('P2', row['p95'])} |"
        )
    if "P3" in results:
        p3 = results["P3"]
        lines.append(
            f"| P3 | POST /api/analysis/refresh -> job_id | {p3['n']} | {ms(p3['median'])} | "
            f"{ms(p3['p95'])} | {ms(p3['max'])} | {THRESHOLDS['P3'][0]} | "
            f"{verdict('P3', p3['p95'])} |"
        )
    if "P4" in results:
        p4 = results["P4"]
        if p4.get("n"):
            complete = p4["completed"] == len(p4["rounds"])
            lines.append(
                f"| P4 | refresh -> Worker -> SUCCESS -> served ({p4['completed']}/"
                f"{len(p4['rounds'])} completed; Worker polls every 5 s) | {p4['n']} | "
                f"{p4['median']:.1f} s | {p4['p95']:.1f} s | {p4['max']:.1f} s | "
                f"{THRESHOLDS['P4'][0]} | "
                f"{'PASS' if p4['p95'] <= THRESHOLDS['P4'][1] and complete else 'FAIL'} |"
            )
        else:
            statuses = sorted({r["job_status"] for r in p4["rounds"]})
            lines.append(
                f"| P4 | refresh -> Worker -> served | 0 completed of {len(p4['rounds'])} "
                f"(statuses {statuses}) | - | - | - | {THRESHOLDS['P4'][0]} | FAIL |"
            )
    if "P5" in results:
        p5 = results["P5"]
        lines.append(
            f"| P5 | {p5['users']} users x {p5['requests_per_user']} requests, mixed routes "
            f"({p5['error_count']} errors) | {p5['n']} | {ms(p5['median'])} | "
            f"{ms(p5['p95'])} | {ms(p5['max'])} | {THRESHOLDS['P5'][0]} | "
            f"{verdict('P5', p5['p95'], p5['error_count'] == 0)} |"
        )
    if "P6" in results:
        p6 = results["P6"]
        runs = len(p6["runs"])
        timing = f"{p6['median']:.1f} s | - | {p6['max']:.1f} s" if p6.get("n") else "- | - | -"
        lines.append(
            f"| P6 | {p6['organizations']} orgs x 3 clicks + {p6['low_jobs']} LOW jobs, two "
            f"Worker loops ({p6['passed']}/{runs} runs passed; drain time) | {runs} | {timing} | "
            "no deadlock, each job claimed and finished once, no duplicate runs or rows | "
            f"{'PASS' if p6['passed'] == runs else 'FAIL'} |"
        )
        for index, outcome in enumerate(p6["runs"], 1):
            if not outcome["passed"]:
                lines.append(
                    f"|  | run {index} failed: {outcome['error'][:200]} |  |  |  |  |  |  |"
                )
    return "\n".join(lines) + "\n"


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n", 1)[0])
    parser.add_argument("--out", required=True, type=Path, help="evidence folder (outside repo)")
    parser.add_argument("--n", type=int, default=30)
    parser.add_argument("--n-p4", type=int, default=10)
    parser.add_argument("--warmup", type=int, default=3)
    parser.add_argument(
        "--only",
        default=",".join(ALL_MEASUREMENTS),
        help="comma-separated subset of P1..P6 (default: all)",
    )
    parser.add_argument("--p6-orgs", type=int, default=10)
    parser.add_argument("--p6-low", type=int, default=3)
    parser.add_argument("--p6-runs", type=int, default=1)
    args = parser.parse_args()
    selected = {item.strip().upper() for item in args.only.split(",") if item.strip()}
    if not selected or not selected <= set(ALL_MEASUREMENTS):
        print(f"refusing: --only must name some of {', '.join(ALL_MEASUREMENTS)}", file=sys.stderr)
        return 2
    if REPO in args.out.resolve().parents or args.out.resolve() == REPO:
        print("refusing: --out must be outside the repository", file=sys.stderr)
        return 2

    url = guarded_url()
    # One-run synthetic values: never printed, only passed to child processes.
    child_env = dict(os.environ)
    child_env.update(
        DATABASE_URL=url.render_as_string(hide_password=False),
        JWT_SECRET=secrets.token_urlsafe(32),
        SAWAKLI_DEMO_PASSWORD=secrets.token_urlsafe(16),
    )
    os.environ["DATABASE_URL"] = child_env["DATABASE_URL"]
    os.environ["JWT_SECRET"] = child_env["JWT_SECRET"]
    sys.path.insert(0, str(BACKEND / "src"))

    import httpx
    import sqlalchemy as sa

    from sawakli.db.session import SessionLocal

    seeded = subprocess.run(
        [sys.executable, "-m", "tests.fixtures.seed"],
        cwd=BACKEND,
        env=child_env,
        capture_output=True,
        text=True,
        check=False,
    )
    if seeded.returncode != 0:
        print(f"refusing: demo seed failed ({seeded.returncode})", file=sys.stderr)
        return 1
    with SessionLocal() as db:
        db_version = str(db.scalar(sa.text("SHOW server_version")))

    results: dict[str, Any] = {}
    if "P1" in selected:
        print("P1 run_pipeline ...", flush=True)
        results["P1"] = measure_p1(args.n, args.warmup)
    if selected - {"P1"}:
        print("starting API ...", flush=True)
        api = Api(child_env)
        try:
            with httpx.Client(base_url=api.base, timeout=60) as client:
                login = client.post(
                    "/api/auth/login",
                    json={"email": DEMO_EMAIL, "password": child_env["SAWAKLI_DEMO_PASSWORD"]},
                )
                if login.status_code != 200:
                    raise RuntimeError(f"demo login failed: HTTP {login.status_code}")
                headers = {"Authorization": f"Bearer {login.json()['access_token']}"}
                if "P2" in selected:
                    print("P2 ...", flush=True)
                    results["P2"] = measure_p2(client, headers, args.n, args.warmup)
                if "P3" in selected:
                    print("P3 ...", flush=True)
                    results["P3"] = measure_p3(client, headers, args.n, args.warmup)
                if "P5" in selected:
                    print("P5 ...", flush=True)
                    results["P5"] = measure_p5(api.base, headers, users=5, per_user=20)
                if "P6" in selected:  # before P4: no Worker process may run during P6
                    print(f"P6 ({args.p6_orgs}-org stress x {args.p6_runs}) ...", flush=True)
                    results["P6"] = measure_p6(client, args.p6_orgs, args.p6_low, args.p6_runs)
                if "P4" in selected:
                    print("P4 (Worker round trips) ...", flush=True)
                    results["P4"] = measure_p4(client, headers, child_env, args.n_p4)
        finally:
            api.stop()

    env = environment(db_version)
    stamp = datetime.now(UTC).strftime("%Y%m%dT%H%M%SZ")
    args.out.mkdir(parents=True, exist_ok=True)
    (args.out / f"qa05-perf-{stamp}.json").write_text(
        json.dumps({"environment": env, "results": results}, indent=2, default=str),
        encoding="utf-8",
    )
    text = summary(env, results)
    (args.out / f"qa05-perf-{stamp}.md").write_text(text, encoding="utf-8")
    print(text)
    return 0


if __name__ == "__main__":
    sys.exit(main())
