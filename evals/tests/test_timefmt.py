"""Round 9: IST rendering at the presentation edge. Offline."""
from datetime import datetime, timezone

from evals.harness.timefmt import dual, to_ist

T = datetime(2026, 12, 1, 10, 7, 47, tzinfo=timezone.utc)


def test_to_ist():
    assert to_ist(datetime.fromisoformat("2026-12-01T10:07:47+00:00")) == "2026-12-01 15:37:47 IST"


def test_to_ist_crosses_midnight():
    assert to_ist(datetime(2026, 12, 1, 20, 0, 0, tzinfo=timezone.utc)) == "2026-12-02 01:30:00 IST"


def test_dual_labels_both():
    assert dual(T) == "2026-12-01 10:07:47 UTC / 2026-12-01 15:37:47 IST"
