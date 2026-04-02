"""Integration tests for the full plugin using pytester.

These tests run in subprocesses to avoid Django settings conflicts with the
parent test process.
"""

import json
import subprocess
import sys

import pytest

from pytest_route_coverage.plugin import RESULTS_FILENAME
from tests.conftest import DEFAULT_PYTEST_FLAGS


@pytest.fixture
def django_pytester(pytester, monkeypatch):
    """pytester with DJANGO_SETTINGS_MODULE cleared so the subprocess starts clean."""
    monkeypatch.delenv("DJANGO_SETTINGS_MODULE", raising=False)
    return pytester


_CONFTEST = """
import django
from django.conf import settings

def pytest_configure(config):
    settings.configure(
        SECRET_KEY="test",
        ROOT_URLCONF="urls",
        DATABASES={"default": {"ENGINE": "django.db.backends.sqlite3", "NAME": ":memory:"}},
        INSTALLED_APPS=[
            "django.contrib.auth",
            "django.contrib.contenttypes",
            "rest_framework",
        ],
        MIDDLEWARE=["django.middleware.common.CommonMiddleware"],
        DEFAULT_AUTO_FIELD="django.db.models.BigAutoField",
    )
    django.setup()
"""


def test_route_coverage_writes_results_file(django_pytester):
    """The --route-coverage flag should write a .route-coverage JSON file."""
    django_pytester.makeconftest(_CONFTEST)
    django_pytester.makepyfile(
        urls="""
        from django.urls import path
        from rest_framework.decorators import api_view
        from rest_framework.response import Response

        @api_view(["GET"])
        def hello(request):
            return Response({"msg": "hello"})

        @api_view(["GET"])
        def goodbye(request):
            return Response({"msg": "goodbye"})

        urlpatterns = [
            path("hello/", hello),
            path("goodbye/", goodbye),
        ]
        """,
    )
    django_pytester.makepyfile(
        """
        from django.test import Client

        def test_hello():
            client = Client()
            resp = client.get("/hello/")
            assert resp.status_code == 200
        """
    )

    django_pytester.runpytest_subprocess(*DEFAULT_PYTEST_FLAGS, "--route-coverage")

    results_path = django_pytester.path / RESULTS_FILENAME
    assert results_path.exists()

    data = json.loads(results_path.read_text())
    assert len(data["request_log"]) == 1
    assert data["request_log"][0][:3] == ["GET", "/hello/", 200]
    assert data["request_log"][0][3] != ""  # test node id is recorded
    assert len(data["registered_endpoints"]) > 0


def test_no_flag_produces_no_file(django_pytester):
    """Without --route-coverage, no results file should be written."""
    django_pytester.makeconftest(_CONFTEST)
    django_pytester.makepyfile(
        urls="""
        from django.urls import path
        urlpatterns = []
        """,
    )
    django_pytester.makepyfile(
        """
        def test_noop():
            assert True
        """
    )

    django_pytester.runpytest_subprocess(*DEFAULT_PYTEST_FLAGS)

    results_path = django_pytester.path / RESULTS_FILENAME
    assert not results_path.exists()


def test_registered_endpoints_include_methods(django_pytester):
    """The results file should include registered endpoints with their methods."""
    django_pytester.makeconftest(_CONFTEST)
    django_pytester.makepyfile(
        views="""
        from rest_framework import viewsets, response

        class FakeViewSet(viewsets.ViewSet):
            def list(self, request):
                return response.Response([])

            def create(self, request):
                return response.Response({}, status=201)
        """,
    )
    django_pytester.makepyfile(
        urls="""
        from rest_framework.routers import DefaultRouter
        from views import FakeViewSet

        router = DefaultRouter()
        router.register(r"fakes", FakeViewSet, basename="fake")
        urlpatterns = router.urls
        """,
    )
    django_pytester.makepyfile(
        """
        from django.test import Client

        def test_list_fakes():
            client = Client()
            resp = client.get("/fakes/")
            assert resp.status_code == 200
        """
    )

    django_pytester.runpytest_subprocess(*DEFAULT_PYTEST_FLAGS, "--route-coverage")

    results_path = django_pytester.path / RESULTS_FILENAME
    data = json.loads(results_path.read_text())

    # Should have request_log with 1 GET request
    assert data["request_log"][0][:3] == ["GET", "/fakes/", 200]

    # Should have registered endpoints with both GET and POST
    list_eps = [
        ep for ep in data["registered_endpoints"]
        if "GET" in ep["methods"] and "POST" in ep["methods"]
    ]
    assert len(list_eps) >= 1


def test_xdist_combines_worker_logs(django_pytester):
    """With xdist, request logs from all workers should be combined in the results file."""
    try:
        import xdist  # noqa: F401
    except ImportError:
        pytest.skip("pytest-xdist is not installed")

    django_pytester.makeconftest(_CONFTEST)
    django_pytester.makepyfile(
        urls="""
        from django.urls import path
        from rest_framework.decorators import api_view
        from rest_framework.response import Response

        @api_view(["GET"])
        def hello(request):
            return Response({"msg": "hello"})

        @api_view(["POST"])
        def create_item(request):
            return Response({"id": 1}, status=201)

        urlpatterns = [
            path("hello/", hello),
            path("create/", create_item),
        ]
        """,
    )
    django_pytester.makepyfile(
        """
        from django.test import Client

        def test_hello():
            client = Client()
            resp = client.get("/hello/")
            assert resp.status_code == 200

        def test_create():
            client = Client()
            resp = client.post("/create/")
            assert resp.status_code == 201
        """
    )

    django_pytester.runpytest_subprocess(
        *DEFAULT_PYTEST_FLAGS, "-p", "xdist", "--route-coverage", "-n", "2",
    )

    results_path = django_pytester.path / RESULTS_FILENAME
    data = json.loads(results_path.read_text())

    methods = {entry[0] for entry in data["request_log"]}
    assert "GET" in methods
    assert "POST" in methods
    assert len(data["request_log"]) == 2


def test_parallel_writes_suffix_file(django_pytester):
    """--route-coverage-parallel should write .route-coverage.{suffix}, not .route-coverage."""
    django_pytester.makeconftest(_CONFTEST)
    django_pytester.makepyfile(
        urls="""
        from django.urls import path
        from rest_framework.decorators import api_view
        from rest_framework.response import Response

        @api_view(["GET"])
        def hello(request):
            return Response({"msg": "hello"})

        urlpatterns = [path("hello/", hello)]
        """,
    )
    django_pytester.makepyfile(
        """
        from django.test import Client

        def test_hello():
            client = Client()
            resp = client.get("/hello/")
            assert resp.status_code == 200
        """
    )

    django_pytester.runpytest_subprocess(
        *DEFAULT_PYTEST_FLAGS, "--route-coverage", "--route-coverage-parallel",
    )

    # No base file
    assert not (django_pytester.path / RESULTS_FILENAME).exists()

    # Should have exactly one suffix file
    suffix_files = list(django_pytester.path.glob(f"{RESULTS_FILENAME}.*"))
    assert len(suffix_files) == 1

    data = json.loads(suffix_files[0].read_text())
    assert len(data["request_log"]) == 1


def test_two_parallel_runs_produce_two_files(django_pytester):
    """Two runs with --route-coverage-parallel produce two distinct suffix files."""
    django_pytester.makeconftest(_CONFTEST)
    django_pytester.makepyfile(
        urls="""
        from django.urls import path
        from rest_framework.decorators import api_view
        from rest_framework.response import Response

        @api_view(["GET"])
        def hello(request):
            return Response({"msg": "hello"})

        urlpatterns = [path("hello/", hello)]
        """,
    )
    django_pytester.makepyfile(
        """
        from django.test import Client

        def test_hello():
            client = Client()
            resp = client.get("/hello/")
            assert resp.status_code == 200
        """
    )

    django_pytester.runpytest_subprocess(
        *DEFAULT_PYTEST_FLAGS, "--route-coverage", "--route-coverage-parallel",
    )
    django_pytester.runpytest_subprocess(
        *DEFAULT_PYTEST_FLAGS, "--route-coverage", "--route-coverage-parallel",
    )

    suffix_files = list(django_pytester.path.glob(f"{RESULTS_FILENAME}.*"))
    assert len(suffix_files) == 2
    assert suffix_files[0].name != suffix_files[1].name


def test_append_merges_with_existing(django_pytester):
    """--route-coverage-append should merge new data into existing .route-coverage."""
    django_pytester.makeconftest(_CONFTEST)
    django_pytester.makepyfile(
        urls="""
        from django.urls import path
        from rest_framework.decorators import api_view
        from rest_framework.response import Response

        @api_view(["GET"])
        def hello(request):
            return Response({"msg": "hello"})

        urlpatterns = [path("hello/", hello)]
        """,
    )
    django_pytester.makepyfile(
        """
        from django.test import Client

        def test_hello():
            client = Client()
            resp = client.get("/hello/")
            assert resp.status_code == 200
        """
    )

    # First run: normal
    django_pytester.runpytest_subprocess(*DEFAULT_PYTEST_FLAGS, "--route-coverage")
    data1 = json.loads((django_pytester.path / RESULTS_FILENAME).read_text())
    assert len(data1["request_log"]) == 1

    # Second run: append
    django_pytester.runpytest_subprocess(
        *DEFAULT_PYTEST_FLAGS, "--route-coverage", "--route-coverage-append",
    )
    data2 = json.loads((django_pytester.path / RESULTS_FILENAME).read_text())
    assert len(data2["request_log"]) == 2


def test_append_creates_new_file_when_none_exists(django_pytester):
    """--route-coverage-append should create .route-coverage if it doesn't exist."""
    django_pytester.makeconftest(_CONFTEST)
    django_pytester.makepyfile(
        urls="""
        from django.urls import path
        from rest_framework.decorators import api_view
        from rest_framework.response import Response

        @api_view(["GET"])
        def hello(request):
            return Response({"msg": "hello"})

        urlpatterns = [path("hello/", hello)]
        """,
    )
    django_pytester.makepyfile(
        """
        from django.test import Client

        def test_hello():
            client = Client()
            resp = client.get("/hello/")
            assert resp.status_code == 200
        """
    )

    assert not (django_pytester.path / RESULTS_FILENAME).exists()

    django_pytester.runpytest_subprocess(
        *DEFAULT_PYTEST_FLAGS, "--route-coverage", "--route-coverage-append",
    )

    assert (django_pytester.path / RESULTS_FILENAME).exists()
    data = json.loads((django_pytester.path / RESULTS_FILENAME).read_text())
    assert len(data["request_log"]) == 1


def test_parallel_and_append_together_is_error(django_pytester):
    """Both flags together should produce a UsageError."""
    django_pytester.makeconftest(_CONFTEST)
    django_pytester.makepyfile(
        urls="""
        from django.urls import path
        urlpatterns = []
        """,
    )
    django_pytester.makepyfile(
        """
        def test_noop():
            assert True
        """
    )

    result = django_pytester.runpytest_subprocess(
        *DEFAULT_PYTEST_FLAGS,
        "--route-coverage",
        "--route-coverage-parallel",
        "--route-coverage-append",
    )
    result.stderr.fnmatch_lines(["*mutually exclusive*"])


def test_end_to_end_pytest_then_cli(django_pytester):
    """Full end-to-end: run pytest --route-coverage, then route-coverage show on the output."""
    django_pytester.makeconftest(_CONFTEST)
    django_pytester.makepyfile(
        views="""
        from rest_framework import viewsets, response

        class FakeViewSet(viewsets.ViewSet):
            def list(self, request):
                return response.Response([])

            def create(self, request):
                return response.Response({}, status=201)
        """,
    )
    django_pytester.makepyfile(
        urls="""
        from rest_framework.routers import DefaultRouter
        from views import FakeViewSet

        router = DefaultRouter()
        router.register(r"fakes", FakeViewSet, basename="fake")
        urlpatterns = router.urls
        """,
    )
    django_pytester.makepyfile(
        """
        from django.test import Client

        def test_list_fakes():
            client = Client()
            resp = client.get("/fakes/")
            assert resp.status_code == 200
        """
    )

    # Step 1: run pytest --route-coverage → writes .route-coverage
    django_pytester.runpytest_subprocess(*DEFAULT_PYTEST_FLAGS, "--route-coverage")
    results_path = django_pytester.path / RESULTS_FILENAME
    assert results_path.exists()

    # Step 2: run route-coverage show on the generated file
    result = subprocess.run(
        [sys.executable, "-m", "pytest_route_coverage.cli", "show", str(results_path)],
        capture_output=True,
        text=True,
    )
    assert result.returncode == 0

    out = result.stdout
    # Should show the route that was hit
    assert "Routes hit during tests" in out
    assert "GET" in out
    assert "/fakes/" in out
    assert "Total requests: 1" in out

    # Should show route coverage by test
    assert "Route coverage by test" in out

    # Should report the untested POST route
    assert "Untested routes" in out
    assert "POST" in out
    assert "Untested: 1 route(s)" in out
