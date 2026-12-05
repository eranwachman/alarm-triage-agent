import pytest

from alarm_triage.labels import label_call


@pytest.mark.parametrize(
    "reached, minutes, units, expected",
    [
        (False, None, 3, "routine"),        # cancelled en route
        (False, None, 6, "routine"),        # cancelled even with a large dispatch
        (True, 3.0, 3, "routine"),          # short stay, standard response
        (True, 6.0, 4, "routine"),          # boundary: 6 minutes is still routine
        (True, 6.1, 3, "excluded"),         # just over the routine line
        (True, 12.0, 3, "excluded"),        # middle band
        (True, 29.9, 3, "excluded"),        # just under substantial
        (True, 30.0, 3, "substantial"),     # boundary: 30 minutes
        (True, 45.0, 3, "substantial"),
        (True, 10.0, 5, "substantial"),     # enlarged response, not a trivial stay
        (True, 4.0, 5, "excluded"),         # conflicting: short stay but 5 units
        (True, None, 3, "excluded"),        # reached scene, duration unusable
    ],
)
def test_label_call(reached, minutes, units, expected):
    assert label_call(reached, minutes, units) == expected
