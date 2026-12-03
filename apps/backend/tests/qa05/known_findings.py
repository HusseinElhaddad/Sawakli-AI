"""QA-05 known-findings registry (the reviewed alternative to xfail).

Every QA-05 check asserts the CORRECT behaviour. When the observed behaviour is wrong, the check
passes only if `known-findings.json` holds a finding with exactly that scope among its `scopes`
and whose `observed` text equals what the test saw. Then it prints ``KNOWN FAIL F<n>`` so the run
log shows the defect. Anything else fails:

* a wrong behaviour with no registered scope, or with a different observed text;
* a registered scope whose behaviour is now correct (stale: the fix must remove the scope);
* a malformed, duplicate or wildcard entry (checked by ``test_known_findings_registry.py``).

Why not ``pytest.mark.xfail``: CI fails any run with a skipped test, and pytest's JUnit XML
records an xfail as ``<skipped type="pytest.xfail">`` (QA-05 CP0 probe).
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path
from typing import Any

import pytest

REGISTRY_PATH = Path(__file__).with_name("known-findings.json")

REQUIRED_FIELDS = (
    "id",
    "title",
    "scopes",
    "expected",
    "observed",
    "severity",
    "dod",
    "owner",
    "task",
    "reason",
    "classification",
    "latent",
    "tests",
)
CLASSIFICATIONS = {"new", "known-deferred-adr-0001", "contract-drift"}
SEVERITIES = {"high", "medium", "low"}
DOD_LINES = {"DoD-1", "DoD-2", "DoD-3", "DoD-4"}
WILDCARDS = ("*", "?", "[", "]")

Scope = tuple[tuple[str, str], ...]


@dataclass(frozen=True)
class Finding:
    id: str
    title: str
    expected: str
    observed: str
    owner: str
    task: str
    reason: str
    classification: str
    tests: tuple[str, ...]


def scope_key(scope: dict[str, str]) -> Scope:
    return tuple(sorted(scope.items()))


def _scope_problems(where: str, scope: Any) -> list[str]:
    if not isinstance(scope, dict) or not scope:
        return [f"{where}: each scope must be a non-empty object"]
    problems = []
    for key, value in scope.items():
        if not isinstance(value, str) or not value.strip():
            problems.append(f"{where}: scope.{key} must be a non-empty string")
        elif any(char in value for char in WILDCARDS) or value.lower() in {"any", "all"}:
            problems.append(f"{where}: scope.{key} is a wildcard ({value!r}); scopes are exact")
    return problems


def validate(raw: Any) -> list[str]:
    """Return every problem in the registry data; an empty list means it is well formed."""
    if not isinstance(raw, dict) or not isinstance(raw.get("findings"), list):
        return ['top level must be an object with a "findings" list']
    problems: list[str] = []
    seen_ids: set[str] = set()
    seen_scopes: dict[Scope, str] = {}
    for index, entry in enumerate(raw["findings"]):
        where = f"findings[{index}]"
        if not isinstance(entry, dict):
            problems.append(f"{where}: must be an object")
            continue
        missing = [name for name in REQUIRED_FIELDS if name not in entry]
        if missing:
            problems.append(f"{where}: missing {missing}")
            continue
        extra = sorted(set(entry) - set(REQUIRED_FIELDS))
        if extra:
            problems.append(f"{where}: unknown fields {extra}")
        identifier = entry["id"]
        if not (isinstance(identifier, str) and identifier[:1] == "F" and identifier[1:].isdigit()):
            problems.append(f"{where}: id must look like F<n>, got {identifier!r}")
        elif identifier in seen_ids:
            problems.append(f"{where}: duplicate id {identifier}")
        seen_ids.add(str(identifier))
        for name in ("title", "expected", "observed", "owner", "task", "reason"):
            if not isinstance(entry[name], str) or not entry[name].strip():
                problems.append(f"{where}: {name} must be a non-empty string")
        if entry["classification"] not in CLASSIFICATIONS:
            problems.append(f"{where}: classification must be one of {sorted(CLASSIFICATIONS)}")
        if entry["severity"] not in SEVERITIES:
            problems.append(f"{where}: severity must be one of {sorted(SEVERITIES)}")
        if entry["dod"] not in DOD_LINES:
            problems.append(f"{where}: dod must be one of {sorted(DOD_LINES)}")
        if not isinstance(entry["latent"], bool):
            problems.append(f"{where}: latent must be true or false")
        tests = entry["tests"]
        if (
            not isinstance(tests, list)
            or not tests
            or not all(isinstance(t, str) and "::" in t for t in tests)
        ):
            problems.append(f"{where}: tests must be a non-empty list of 'file::test' references")
        scopes = entry["scopes"]
        if not isinstance(scopes, list) or not scopes:
            problems.append(f"{where}: scopes must be a non-empty list")
            continue
        for position, scope in enumerate(scopes):
            scope_where = f"{where}.scopes[{position}]"
            scope_problems = _scope_problems(scope_where, scope)
            problems.extend(scope_problems)
            if scope_problems:
                continue
            key = scope_key({str(k): str(v) for k, v in scope.items()})
            if key in seen_scopes:
                problems.append(f"{scope_where}: duplicate scope (also in {seen_scopes[key]})")
            seen_scopes[key] = str(identifier)
    return problems


@lru_cache(maxsize=1)
def load(path: Path = REGISTRY_PATH) -> dict[Scope, Finding]:
    raw = json.loads(path.read_text(encoding="utf-8"))
    problems = validate(raw)
    if problems:
        raise AssertionError("known-findings.json is invalid:\n  " + "\n  ".join(problems))
    registry: dict[Scope, Finding] = {}
    for entry in raw["findings"]:
        finding = Finding(
            id=entry["id"],
            title=entry["title"],
            expected=entry["expected"],
            observed=entry["observed"],
            owner=entry["owner"],
            task=entry["task"],
            reason=entry["reason"],
            classification=entry["classification"],
            tests=tuple(entry["tests"]),
        )
        for scope in entry["scopes"]:
            registry[scope_key(scope)] = finding
    return registry


#: Every scope checked in this pytest process (used to prove no registered scope goes unchecked).
CHECKED: set[Scope] = set()
#: Every KNOWN FAIL reported in this process, for the terminal summary shown in CI logs.
REPORTED: list[tuple[str, str, str, str, Scope]] = []


def check(scope: dict[str, str], *, correct: bool, observed: str) -> None:
    """Pass if behaviour is correct, or if it is wrong in exactly the registered way."""
    CHECKED.add(scope_key(scope))
    finding = load().get(scope_key(scope))
    if correct:
        if finding is not None:
            pytest.fail(
                f"STALE {finding.id}: {scope} now behaves correctly. Remove this scope from "
                f"{finding.id} in tests/qa05/known-findings.json and update the QA-05 doc."
            )
        return
    if finding is None:
        pytest.fail(f"UNREGISTERED FAILURE at {scope}: observed {observed!r}")
    if finding.observed != observed:
        pytest.fail(
            f"{finding.id} registered {finding.observed!r} at {scope}, but observed {observed!r}"
        )
    REPORTED.append((finding.id, finding.title, finding.owner, finding.task, scope_key(scope)))
    print(f"KNOWN FAIL {finding.id}: {finding.title}; owner {finding.owner}; task {finding.task}")


def unchecked_scopes(executed_tests: set[str]) -> list[str]:
    """Registered scopes never checked although every test the finding names was executed.

    A finding whose tests did not all run (a partial run, -k, a single node id) is not judged.
    """
    raw = json.loads(REGISTRY_PATH.read_text(encoding="utf-8"))
    missing = []
    for entry in raw["findings"]:
        if not all(test in executed_tests for test in entry["tests"]):
            continue
        for scope in entry["scopes"]:
            if scope_key(scope) not in CHECKED:
                missing.append(f"{entry['id']} {scope}")
    return missing
