import pytest

from pytest_route_coverage.django import (
    RequestTrackingMiddleware,
    clear_current_test,
    collect_registered_endpoints,
    regex_to_pattern,
    set_current_test,
)


# ---------------------------------------------------------------------------
# regex_to_pattern
# ---------------------------------------------------------------------------


class TestRegexToPattern:
    def test_simple_path(self):
        pat = regex_to_pattern("^items/$")
        assert pat.match("/items/")
        assert pat.match("/items")
        assert not pat.match("/other/")

    def test_named_group(self):
        pat = regex_to_pattern("^items/(?P<pk>[^/.]+)/$")
        assert pat.match("/items/42/")
        assert pat.match("/items/42")
        assert not pat.match("/items/")

    def test_nested_prefix(self):
        pat = regex_to_pattern("^api/v1/items/$")
        assert pat.match("/api/v1/items/")
        assert not pat.match("/api/v2/items/")

    def test_no_anchors(self):
        pat = regex_to_pattern("items")
        assert pat.match("/items/")
        assert pat.match("/items")


# ---------------------------------------------------------------------------
# RequestTrackingMiddleware
# ---------------------------------------------------------------------------


class TestRequestTrackingMiddleware:
    def test_records_request(self):
        class FakeRequest:
            method = "GET"
            path = "/items/"

        class FakeResponse:
            status_code = 200

        log: list[tuple[str, str, int, str]] = []
        middleware = RequestTrackingMiddleware(lambda r: FakeResponse())

        import pytest_route_coverage.django as django_mod

        original_log = django_mod._request_log
        original_test = django_mod._current_test
        django_mod._request_log = log
        django_mod._current_test = ""
        try:
            resp = middleware(FakeRequest())
            assert resp.status_code == 200
            assert log == [("GET", "/items/", 200, "")]
        finally:
            django_mod._request_log = original_log
            django_mod._current_test = original_test

    def test_records_current_test_node_id(self):
        class FakeRequest:
            method = "GET"
            path = "/items/"

        class FakeResponse:
            status_code = 200

        log: list[tuple[str, str, int, str]] = []
        middleware = RequestTrackingMiddleware(lambda r: FakeResponse())

        import pytest_route_coverage.django as django_mod

        original_log = django_mod._request_log
        original_test = django_mod._current_test
        django_mod._request_log = log
        django_mod._current_test = "tests/test_api.py::test_list"
        try:
            middleware(FakeRequest())
            assert log == [("GET", "/items/", 200, "tests/test_api.py::test_list")]
        finally:
            django_mod._request_log = original_log
            django_mod._current_test = original_test

    def test_passes_through_response(self):
        class FakeRequest:
            method = "POST"
            path = "/items/"

        class FakeResponse:
            status_code = 201

        import pytest_route_coverage.django as django_mod

        original_log = django_mod._request_log
        original_test = django_mod._current_test
        django_mod._request_log = []
        django_mod._current_test = ""
        try:
            middleware = RequestTrackingMiddleware(lambda r: FakeResponse())
            resp = middleware(FakeRequest())
            assert resp.status_code == 201
        finally:
            django_mod._request_log = original_log
            django_mod._current_test = original_test


class TestSetCurrentTest:
    def test_set_and_clear(self):
        import pytest_route_coverage.django as django_mod

        original = django_mod._current_test
        try:
            set_current_test("tests/test_foo.py::test_bar")
            assert django_mod._current_test == "tests/test_foo.py::test_bar"
            clear_current_test()
            assert django_mod._current_test == ""
        finally:
            django_mod._current_test = original


# ---------------------------------------------------------------------------
# collect_registered_endpoints (needs Django URL resolver)
# ---------------------------------------------------------------------------


class TestCollectRegisteredEndpoints:
    def test_finds_viewset_endpoints(self):
        endpoints = collect_registered_endpoints()
        view_names = {view_name for _, _, view_name, _ in endpoints}
        assert "ItemViewSet" in view_names

    def test_finds_list_methods(self):
        endpoints = collect_registered_endpoints()
        list_endpoints = [
            (regex, methods)
            for regex, methods, view_name, _ in endpoints
            if view_name == "ItemViewSet" and "GET" in methods and "POST" in methods
        ]
        assert len(list_endpoints) >= 1

    def test_finds_detail_methods(self):
        endpoints = collect_registered_endpoints()
        detail_endpoints = [
            (regex, methods)
            for regex, methods, view_name, _ in endpoints
            if view_name == "ItemViewSet" and "DELETE" in methods
        ]
        assert len(detail_endpoints) >= 1

    def test_finds_custom_action(self):
        endpoints = collect_registered_endpoints()
        recent_endpoints = [
            (regex, methods)
            for regex, methods, view_name, _ in endpoints
            if "recent" in regex
        ]
        assert len(recent_endpoints) == 1
        assert "GET" in recent_endpoints[0][1]

    def test_source_file_is_populated(self):
        endpoints = collect_registered_endpoints()
        for _, _, _, source_file in endpoints:
            assert source_file.endswith(".py")
