"""Operational label for alarm triage. Standard library only.

The label answers "how much response did this alarm turn out to need?", NOT "was
there a fire?". It is a proxy, derived from outcome fields, and it must never be
shown to the agent for the alarm being scored.

    routine      no unit reached the scene, or a short stay with a standard response
    substantial  a long stay on scene, or an enlarged response
    excluded     ambiguous (middle band, conflicting signals, or missing durations)
"""
from __future__ import annotations

ROUTINE_MAX_MINUTES = 6.0       # roughly the bottom quarter of on-scene times
SUBSTANTIAL_MIN_MINUTES = 30.0  # roughly the top 5%
SUBSTANTIAL_MIN_UNITS = 5       # standard alarm response is 3 units
STANDARD_MAX_UNITS = 4

LABELS = ("routine", "substantial", "excluded")


def label_call(reached_scene: bool, longest_minutes: float | None, n_units: int) -> str:
    """Return 'routine', 'substantial', or 'excluded' for one call."""
    if not reached_scene:
        return "routine"  # cancelled en route
    if longest_minutes is None:
        return "excluded"  # reached the scene but no usable duration
    if longest_minutes >= SUBSTANTIAL_MIN_MINUTES:
        return "substantial"
    if n_units >= SUBSTANTIAL_MIN_UNITS and longest_minutes > ROUTINE_MAX_MINUTES:
        return "substantial"
    if longest_minutes <= ROUTINE_MAX_MINUTES and n_units <= STANDARD_MAX_UNITS:
        return "routine"
    return "excluded"
