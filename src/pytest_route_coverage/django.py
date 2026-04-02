"""Django/DRF-specific request tracking and endpoint discovery."""

import inspect
import re

# ---------------------------------------------------------------------------
# Middleware & request log
# ---------------------------------------------------------------------------

# Module-level list is required here because Django instantiates middleware
# via a string path — there's no way to inject dependencies into it.
_request_log: list[tuple[str, str, int, str]] = []  # (method, path, status_code, test_node_id)
_current_test: str = ""

_MIDDLEWARE_PATH = "pytest_route_coverage.django.RequestTrackingMiddleware"


class RequestTrackingMiddleware:
    """Django middleware that records every request for route coverage reporting."""

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        response = self.get_response(request)
        _request_log.append((request.method, request.path, response.status_code, _current_test))
        return response


def get_request_log() -> list[tuple[str, str, int, str]]:
    return _request_log


def set_current_test(node_id: str) -> None:
    global _current_test
    _current_test = node_id


def clear_current_test() -> None:
    global _current_test
    _current_test = ""


def configure():
    """Inject the tracking middleware into Django settings."""
    from django.conf import settings

    settings.MIDDLEWARE.insert(0, _MIDDLEWARE_PATH)


# ---------------------------------------------------------------------------
# Endpoint discovery
# ---------------------------------------------------------------------------


def collect_registered_endpoints() -> list[tuple[str, list[str], str, str]]:
    """Walk Django's URL resolver and return (regex, methods, view_name, source_file) for each DRF endpoint."""
    from django.urls import get_resolver

    resolver = get_resolver()
    results: list[tuple[str, list[str], str, str]] = []

    def _walk(resolver, prefix=""):
        for pattern in resolver.url_patterns:
            full = prefix + str(pattern.pattern)
            if hasattr(pattern, "url_patterns"):
                _walk(pattern, full)
                continue

            callback = pattern.callback
            cls = getattr(callback, "cls", None) or getattr(callback, "view_class", None)
            if cls is None:
                continue
            if "(?P<format>" in full:
                continue

            initkwargs = getattr(callback, "initkwargs", {})
            name = initkwargs.get("name", "")
            suffix = initkwargs.get("suffix", "")
            action_name = name.lower().replace(" ", "_") if name else None

            methods: list[str] = []
            if action_name and hasattr(cls, action_name):
                mapping = getattr(getattr(cls, action_name), "mapping", {})
                methods = [m.upper() for m in mapping]
            elif suffix == "List":
                if hasattr(cls, "list"):
                    methods.append("GET")
                if hasattr(cls, "create"):
                    methods.append("POST")
            elif suffix == "Instance":
                if hasattr(cls, "retrieve"):
                    methods.append("GET")
                if hasattr(cls, "update"):
                    methods.append("PUT")
                if hasattr(cls, "partial_update"):
                    methods.append("PATCH")
                if hasattr(cls, "destroy"):
                    methods.append("DELETE")

            source_file = inspect.getfile(cls)
            results.append((full, methods, cls.__name__, source_file))

    _walk(resolver)
    return results


def regex_to_pattern(regex: str) -> re.Pattern:
    """Convert a DRF URL regex into a compiled pattern for matching concrete paths."""
    # Only strip ^ anchors outside character classes, not ^ inside [^...]
    cleaned = re.sub(r"(?<!\[)\^", "", regex)
    # Strip trailing /?$ (optional slash + end anchor)
    cleaned = re.sub(r"/?\??\$$", "", cleaned)
    return re.compile("^/" + cleaned + "/?$")
