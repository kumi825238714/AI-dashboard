"""Shared field availability rules for native observations and authorized imports."""

# Optional reach data must not affect the pre-existing quality/score requirements.
OPTIONAL_METRICS = {
    "impressions": ("impression", "impression_count", "impressionCount", "exposure_count", "exposureCount", "exposures", "exposure"),
}


def withheld_fields(metadata):
    unavailable = metadata.get("unavailable", {})
    approximate = metadata.get("approximate", [])
    if not isinstance(unavailable, dict) or not isinstance(approximate, list):
        raise ValueError("不可用或近似字段标记无效")
    fields = [*unavailable, *(entry.get("field") if isinstance(entry, dict) else None for entry in approximate)]
    if any(not isinstance(field, str) or not field for field in fields):
        raise ValueError("证据字段路径无效")
    return set(fields)


def metric_withheld(withheld, name, aliases):
    """A duplicate spelling must not restore a counter marked unavailable or approximate."""
    groups = ("metrics", "stat", "statistics", "interact_info", "interactInfo")
    for field in withheld:
        parent, _, key = field.rpartition(".")
        if field in groups or ((not parent or parent in groups) and key in (name, *aliases)):
            return True
    return False
