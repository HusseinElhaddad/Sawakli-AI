"""QA-05: the known-findings registry is well formed and every rule of the pattern holds."""

from __future__ import annotations

import ast
import copy
import json
from pathlib import Path
from typing import Any

import pytest

from tests.qa05 import known_findings

BACKEND = Path(__file__).resolve().parents[2]


def _raw() -> dict[str, Any]:
    data: dict[str, Any] = json.loads(known_findings.REGISTRY_PATH.read_text(encoding="utf-8"))
    return data


def test_registry_is_valid() -> None:
    assert known_findings.validate(_raw()) == []
    assert known_findings.load()  # positive control: it actually holds findings


def test_every_finding_names_an_existing_test() -> None:
    for entry in _raw()["findings"]:
        for reference in entry["tests"]:
            file_part, test_name = reference.split("::", 1)
            source = (BACKEND / file_part).read_text(encoding="utf-8")
            names = {
                node.name
                for node in ast.walk(ast.parse(source))
                if isinstance(node, ast.FunctionDef)
            }
            assert test_name in names, f"{entry['id']} references missing test {reference}"


def _mutated(change: Any) -> list[str]:
    data = copy.deepcopy(_raw())
    change(data)
    return known_findings.validate(data)


@pytest.mark.parametrize(
    ("label", "change"),
    [
        ("duplicate id", lambda d: d["findings"][1].update(id=d["findings"][0]["id"])),
        (
            "duplicate scope",
            lambda d: d["findings"][1]["scopes"].append(dict(d["findings"][0]["scopes"][0])),
        ),
        ("wildcard scope", lambda d: d["findings"][0]["scopes"][0].update(table="*")),
        ("any scope", lambda d: d["findings"][0]["scopes"][0].update(table="any")),
        ("missing owner", lambda d: d["findings"][0].pop("owner")),
        ("empty reason", lambda d: d["findings"][0].update(reason=" ")),
        ("bad classification", lambda d: d["findings"][0].update(classification="ignored")),
        ("bad id", lambda d: d["findings"][0].update(id="X1")),
        ("unknown field", lambda d: d["findings"][0].update(note="extra")),
        ("no scopes", lambda d: d["findings"][0].update(scopes=[])),
        ("latent not bool", lambda d: d["findings"][0].update(latent="yes")),
    ],
)
def test_malformed_registries_are_rejected(label: str, change: Any) -> None:
    assert _mutated(change), f"{label} was accepted"


def test_check_rules(monkeypatch: pytest.MonkeyPatch) -> None:
    """correct + no entry passes; registered + same observed passes; everything else fails.

    Uses a synthetic registry, so fixing or removing a real finding never breaks this test."""
    scope = {"check": "unit", "table": "synthetic", "op": "SELECT"}
    synthetic = known_findings.Finding(
        id="F1",
        title="synthetic",
        expected="allowed",
        observed="denied",
        owner="nobody",
        task="none",
        reason="unit test",
        classification="new",
        tests=("tests/qa05/test_known_findings_registry.py::test_check_rules",),
    )
    monkeypatch.setattr(
        known_findings, "load", lambda: {known_findings.scope_key(scope): synthetic}
    )
    known_findings.check({"check": "unit", "x": "y"}, correct=True, observed="allowed")
    known_findings.check(scope, correct=False, observed="denied")
    with pytest.raises(pytest.fail.Exception, match="STALE F1"):
        known_findings.check(scope, correct=True, observed="allowed")
    with pytest.raises(pytest.fail.Exception, match="registered 'denied'"):
        known_findings.check(scope, correct=False, observed="error")
    with pytest.raises(pytest.fail.Exception, match="UNREGISTERED"):
        known_findings.check({"check": "unit", "x": "y"}, correct=False, observed="denied")
