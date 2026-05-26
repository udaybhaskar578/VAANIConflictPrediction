"""Session utilities — deterministic chart_id generation from birth inputs."""
from __future__ import annotations

import hashlib
import uuid


def make_chart_id(
    name: str,
    dob: str,
    birth_time: str | None,
    birth_location: str,
) -> str:
    """Return a deterministic UUID4-format string from the birth inputs.

    The same combination of (name, dob, birth_time, birth_location) always
    produces the same chart_id, which makes compute_chart effectively
    idempotent: calling it twice with identical inputs returns the same id
    and hits the same cache entry.
    """
    canonical = (
        f"{name.lower().strip()}"
        f"|{dob}"
        f"|{(birth_time or '').strip()}"
        f"|{birth_location.lower().strip()}"
    )
    digest = hashlib.md5(canonical.encode()).hexdigest()
    return str(uuid.UUID(digest))
