"""Per-platform video rankings over the observed candidate pool, never event scores."""
import math
from .insights import INTERACTION_FIELDS

LIMIT = 20
SORTS = ("heat", "likes", "shares", "comments", "favorites", "growth")


def _valid(value):
    return type(value) in (float, int) and value >= 0 and math.isfinite(value)


def measure(sort, metrics, at, previous=None):
    """Only sum reported interactions. Compare the same fields across both observations."""
    if sort not in SORTS:
        raise ValueError("未知视频榜单")
    fields = [k for k in INTERACTION_FIELDS if _valid(metrics.get(k))]
    if sort == "growth":
        if not previous or not at or previous["at"] >= at:
            return None
        prior = previous["metrics"]
        fields = [k for k in fields if _valid(prior.get(k))]
        if not fields or any(metrics[k] < prior[k] for k in fields):
            return None
        delta = sum(metrics[k] - prior[k] for k in fields)
        seconds = at - previous["at"]
        return {"value":delta * 3600 / seconds, "fields":fields, "change":delta,
                "seconds":seconds, "start_at":previous["at"], "start_snapshot_id":previous["snapshot_id"]}
    if sort != "heat":
        fields = [sort] if sort in fields else []
    if fields:
        return {"value":sum(metrics[k] for k in fields), "fields":fields}
    return None


def order(measurement, at, position, external_id):
    # Source rank breaks ties only within the same observation time.
    return (-measurement["value"], -(at or 0), position if type(position) is int and position > 0 else math.inf,
            str(external_id))
