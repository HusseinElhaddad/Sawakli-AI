"""Transition rules for API-06. Pure tests: no database needed."""

from __future__ import annotations

import itertools

import pytest

from sawakli.api.services.recommendation_decisions import TRANSITIONS

STATUSES = ["pending", "approved", "rejected", "marked_done", "needs_review"]
ACTIONS = ["approve", "reject", "done"]


@pytest.mark.parametrize(
    ("current", "action", "expected"),
    [
        ("pending", "approve", "approved"),
        ("pending", "reject", "rejected"),
        ("approved", "done", "marked_done"),
    ],
)
def test_allowed_moves(current: str, action: str, expected: str) -> None:
    assert TRANSITIONS[(current, action)] == expected


def test_every_other_move_is_blocked() -> None:
    allowed = {("pending", "approve"), ("pending", "reject"), ("approved", "done")}
    for current, action in itertools.product(STATUSES, ACTIONS):
        if (current, action) not in allowed:
            assert (current, action) not in TRANSITIONS


@pytest.mark.parametrize("final", ["rejected", "marked_done", "needs_review"])
def test_final_and_undefined_statuses_have_no_moves(final: str) -> None:
    assert not any(current == final for current, _ in TRANSITIONS)
