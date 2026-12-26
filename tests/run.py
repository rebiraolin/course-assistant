"""Runs the tests in Docker. Needs only Docker and Python 3.9 or newer.

python tests/run.py unit           every component on its own
python tests/run.py integration    the whole system, once per search store
python tests/run.py                both
"""

import os
import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
# The project names are fixed here, because cleaning up deletes that project's data
UNIT = ["docker", "compose", "-p", "course-assistant-tests", "-f", "docker-compose.test.yml"]
# .env.example, not .env: the tests must not depend on, or use, your settings and keys
INTEGRATION = [
    "docker", "compose", "-p", "course-assistant-integration", "--env-file", ".env.example",
    "-f", "docker-compose.yml", "-f", "docker-compose.integration.yml",
]
STORES = ("test-db", "test-redis")
SETTINGS = ("LLM_PROVIDER", "LLM_FALLBACK", "INTERNAL_KEY", "INSTRUCTOR_EMAIL", "INSTRUCTOR_PASSWORD")


def run(command: list[str], **settings: str) -> tuple[bool, str]:
    """Return whether the command succeeded, and what it printed."""
    environment = {name: value for name, value in os.environ.items() if name not in SETTINGS}
    result = subprocess.run(
        command, cwd=ROOT, env={**environment, **settings}, stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT, text=True, encoding="utf-8", errors="replace",
    )
    return result.returncode == 0, result.stdout


def must_run(command: list[str], **settings: str) -> bool:
    succeeded, output = run(command, **settings)
    if not succeeded:
        print(output[-4000:])
    return succeeded


def report(name: str, succeeded: bool, output: str) -> bool:
    lines = output.strip().splitlines() or [""]
    print(f"{'PASS' if succeeded else 'FAIL'}  {name}: {lines[-1]}", flush=True)
    if not succeeded:
        print(output[-6000:])
    return succeeded


def unit() -> bool:
    _, listed = run([*UNIT, "config", "--services"])
    names = sorted(set(listed.split()) - set(STORES))
    try:
        if not must_run([*UNIT, "build"]) or not must_run([*UNIT, "up", "-d", "--wait", *STORES]):
            return False

        def test(name: str) -> tuple[bool, str]:
            return run([*UNIT, "run", "--rm", "--no-deps", "-T", name])

        with ThreadPoolExecutor(max_workers=4) as pool:
            results = list(pool.map(test, names))
        return all([report(name, *result) for name, result in zip(names, results)])
    finally:
        run([*UNIT, "down", "-v"])


def integration() -> bool:
    try:
        if not must_run([*INTEGRATION, "--profile", "test", "build"]):
            return False
        return all([integration_with(store) for store in ("qdrant", "pgvector")])
    finally:
        # Only removes the throwaway copy: it has its own project name
        run([*INTEGRATION, "--profile", "test", "down", "-v"])


def integration_with(store: str) -> bool:
    settings = {"RETRIEVER_BACKEND": store}
    if not must_run([*INTEGRATION, "up", "-d", "--wait"], **settings):
        print(run([*INTEGRATION, "logs", "--tail", "30"], **settings)[1][-6000:])
        return False
    command = [*INTEGRATION, "run", "--rm", "--no-deps", "-T", "integration"]
    return report(f"whole system with {store}", *run(command, **settings))


if __name__ == "__main__":
    suites = {"unit": unit, "integration": integration}
    chosen = sys.argv[1:] or list(suites)
    if not set(chosen) <= suites.keys():
        sys.exit(__doc__)
    sys.exit(0 if all([suites[name]() for name in chosen]) else 1)
