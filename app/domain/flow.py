"""Production flow definition for the line.

MES is the source of truth for production processes; this static flow is the
mock-MES default used until Milestone 6 (MES integration) replaces it.
"""

from typing import FrozenSet, Optional, Tuple

PRODUCTION_FLOW: Tuple[str, ...] = (
    "FA3",
    "RIGS",
    "VAL",
    "WATER_TEST",
    "CAL",
    "ROAD_TEST",
    "HOC",
    "DISPATCH",
)

ADDITIONAL_LOCATIONS: FrozenSet[str] = frozenset(
    {
        "DSS",
        "AUDIT_NO_TOUCH",
        "SV_CENTRE_CONSOLE",
        "CARBON_BONNET",
        "M_REC",
        "BIW_WORKSHOP",
        "MINOR_REC",
        "MAJOR_REC",
        "BLOCK68",
        "PQ_RED_BAYS",
        "QUALITY_HOLD",
    }
)


def next_station(current: str) -> Optional[str]:
    """Return the next station in the main production flow.

    Returns None when the station is the end of the flow (DISPATCH) or is an
    off-flow location whose routing is decided by MES / quality outcomes.
    """
    try:
        idx = PRODUCTION_FLOW.index(current)
    except ValueError:
        return None
    if idx + 1 >= len(PRODUCTION_FLOW):
        return None
    return PRODUCTION_FLOW[idx + 1]
