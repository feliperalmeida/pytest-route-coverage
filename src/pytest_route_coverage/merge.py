"""Merge logic for combining multiple route-coverage datasets."""


def merge_results(base: dict, incoming: dict) -> dict:
    """Merge two route-coverage datasets.

    Concatenates request_log lists and deduplicates registered_endpoints
    by (pattern, sorted methods) key.
    """
    merged_log = base.get("request_log", []) + incoming.get("request_log", [])

    seen: dict[tuple[str, tuple[str, ...]], dict] = {}
    for ep in base.get("registered_endpoints", []) + incoming.get("registered_endpoints", []):
        key = (ep["pattern"], tuple(sorted(ep["methods"])))
        if key not in seen:
            seen[key] = ep

    return {
        "request_log": merged_log,
        "registered_endpoints": list(seen.values()),
    }


def merge_multiple(datasets: list[dict]) -> dict:
    """Merge N route-coverage datasets by folding via merge_results."""
    result: dict = {"request_log": [], "registered_endpoints": []}
    for ds in datasets:
        result = merge_results(result, ds)
    return result
