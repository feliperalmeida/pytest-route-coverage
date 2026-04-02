"""Tests for the route-coverage CLI."""

import json
from pathlib import Path

from pytest_route_coverage.cli import main
from pytest_route_coverage.plugin import RESULTS_FILENAME


def _write_results(tmp_path: Path, data: dict) -> Path:
    path = tmp_path / RESULTS_FILENAME
    path.write_text(json.dumps(data))
    return path


class TestShowCommand:
    def test_show_routes_hit(self, tmp_path, capsys):
        path = _write_results(tmp_path, {
            "request_log": [
                ["GET", "/items/", 200, "test_a"],
                ["GET", "/items/", 200, "test_b"],
                ["POST", "/items/", 201, "test_c"],
            ],
            "registered_endpoints": [],
        })

        main(["show", str(path)])

        out = capsys.readouterr().out
        assert "Routes hit during tests" in out
        assert "GET" in out
        assert "/items/" in out
        assert "[200]x2" in out
        assert "[201]x1" in out
        assert "Total requests: 3" in out

    def test_show_all_covered(self, tmp_path, capsys):
        path = _write_results(tmp_path, {
            "request_log": [["GET", "/items/", 200, "test_list"]],
            "registered_endpoints": [
                {
                    "pattern": "^items/$",
                    "methods": ["GET"],
                    "view_name": "ItemViewSet",
                    "source_file": "app/views.py",
                },
            ],
        })

        main(["show", str(path)])

        out = capsys.readouterr().out
        assert "All routes are covered" in out

    def test_show_untested_routes(self, tmp_path, capsys):
        path = _write_results(tmp_path, {
            "request_log": [["GET", "/items/", 200, "test_list"]],
            "registered_endpoints": [
                {
                    "pattern": "^items/$",
                    "methods": ["GET", "POST"],
                    "view_name": "ItemViewSet",
                    "source_file": "app/views.py",
                },
            ],
        })

        main(["show", str(path)])

        out = capsys.readouterr().out
        assert "Untested routes" in out
        assert "POST" in out
        assert "Untested: 1 route(s)" in out

    def test_show_untested_routes_from_all_files_by_default(self, tmp_path, capsys):
        """By default, untested routes from ALL source files are reported, not just tested ones."""
        path = _write_results(tmp_path, {
            "request_log": [["GET", "/items/", 200, "test_list"]],
            "registered_endpoints": [
                {
                    "pattern": "^items/$",
                    "methods": ["GET"],
                    "view_name": "ItemViewSet",
                    "source_file": "app/views.py",
                },
                {
                    "pattern": "^users/$",
                    "methods": ["GET", "POST"],
                    "view_name": "UserViewSet",
                    "source_file": "app/user_views.py",
                },
            ],
        })

        main(["show", str(path)])

        out = capsys.readouterr().out
        assert "Untested routes" in out
        # Routes from user_views.py (untested file) should appear
        assert "GET" in out
        assert "POST" in out
        assert "Untested: 2 route(s)" in out

    def test_show_tested_files_only_excludes_untested_files(self, tmp_path, capsys):
        """--tested-files-only should only report untested routes from files with at least one tested route."""
        path = _write_results(tmp_path, {
            "request_log": [["GET", "/items/", 200, "test_list"]],
            "registered_endpoints": [
                {
                    "pattern": "^items/$",
                    "methods": ["GET", "POST"],
                    "view_name": "ItemViewSet",
                    "source_file": "app/views.py",
                },
                {
                    "pattern": "^users/$",
                    "methods": ["GET", "POST"],
                    "view_name": "UserViewSet",
                    "source_file": "app/user_views.py",
                },
            ],
        })

        main(["show", str(path), "--tested-files-only"])

        out = capsys.readouterr().out
        assert "Untested routes (from tested source files)" in out
        # Only POST /items/ from the tested source file should appear
        assert "Untested: 1 route(s)" in out

    def test_show_tested_files_only_all_covered(self, tmp_path, capsys):
        """--tested-files-only with all routes covered in tested files shows the appropriate message."""
        path = _write_results(tmp_path, {
            "request_log": [["GET", "/items/", 200, "test_list"]],
            "registered_endpoints": [
                {
                    "pattern": "^items/$",
                    "methods": ["GET"],
                    "view_name": "ItemViewSet",
                    "source_file": "app/views.py",
                },
                {
                    "pattern": "^users/$",
                    "methods": ["GET"],
                    "view_name": "UserViewSet",
                    "source_file": "app/user_views.py",
                },
            ],
        })

        main(["show", str(path), "--tested-files-only"])

        out = capsys.readouterr().out
        assert "All routes in tested source files are covered" in out

    def test_show_missing_file(self, tmp_path, capsys):
        missing = tmp_path / ".route-coverage"
        try:
            main(["show", str(missing)])
        except SystemExit as e:
            assert e.code == 1
        err = capsys.readouterr().err
        assert "results file not found" in err

    def test_show_no_command(self, capsys):
        try:
            main([])
        except SystemExit as e:
            assert e.code == 1


class TestCombineCommand:
    def _write_suffix(self, tmp_path, suffix, data):
        path = tmp_path / f"{RESULTS_FILENAME}.{suffix}"
        path.write_text(json.dumps(data))
        return path

    def test_merges_suffix_files_and_deletes_originals(self, tmp_path, capsys):
        self._write_suffix(tmp_path, "host.1.aaa", {
            "request_log": [["GET", "/a/", 200, "t1"]],
            "registered_endpoints": [{"pattern": "^a/$", "methods": ["GET"], "view_name": "V", "source_file": "v.py"}],
        })
        self._write_suffix(tmp_path, "host.2.bbb", {
            "request_log": [["POST", "/b/", 201, "t2"]],
            "registered_endpoints": [{"pattern": "^b/$", "methods": ["POST"], "view_name": "V", "source_file": "v.py"}],
        })

        main(["combine", str(tmp_path)])

        out = capsys.readouterr().out
        assert "Combined 2 file(s)" in out
        assert "2 request(s)" in out

        # Base file written
        combined = json.loads((tmp_path / RESULTS_FILENAME).read_text())
        assert len(combined["request_log"]) == 2
        assert len(combined["registered_endpoints"]) == 2

        # Originals deleted
        assert not list(tmp_path.glob(f"{RESULTS_FILENAME}.*"))

    def test_keep_preserves_originals(self, tmp_path, capsys):
        self._write_suffix(tmp_path, "host.1.aaa", {
            "request_log": [["GET", "/a/", 200, "t1"]],
            "registered_endpoints": [],
        })

        main(["combine", str(tmp_path), "--keep"])

        assert list(tmp_path.glob(f"{RESULTS_FILENAME}.*"))

    def test_no_files_found_exits_1(self, tmp_path, capsys):
        try:
            main(["combine", str(tmp_path)])
        except SystemExit as e:
            assert e.code == 1
        err = capsys.readouterr().err
        assert "no route-coverage data files found" in err

    def test_includes_existing_base_file(self, tmp_path, capsys):
        _write_results(tmp_path, {
            "request_log": [["GET", "/a/", 200, "t1"]],
            "registered_endpoints": [{"pattern": "^a/$", "methods": ["GET"], "view_name": "V", "source_file": "v.py"}],
        })
        self._write_suffix(tmp_path, "host.1.aaa", {
            "request_log": [["POST", "/b/", 201, "t2"]],
            "registered_endpoints": [{"pattern": "^b/$", "methods": ["POST"], "view_name": "V", "source_file": "v.py"}],
        })

        main(["combine", str(tmp_path)])

        combined = json.loads((tmp_path / RESULTS_FILENAME).read_text())
        assert len(combined["request_log"]) == 2
        assert len(combined["registered_endpoints"]) == 2
        out = capsys.readouterr().out
        assert "Combined 2 file(s)" in out

    def test_skips_corrupt_files_with_warning(self, tmp_path, capsys):
        self._write_suffix(tmp_path, "host.1.aaa", {
            "request_log": [["GET", "/a/", 200, "t1"]],
            "registered_endpoints": [],
        })
        # Write a corrupt file
        (tmp_path / f"{RESULTS_FILENAME}.host.2.bbb").write_text("not json")

        main(["combine", str(tmp_path)])

        err = capsys.readouterr().err
        assert "Warning: skipping corrupt file" in err

        combined = json.loads((tmp_path / RESULTS_FILENAME).read_text())
        assert len(combined["request_log"]) == 1


class TestRouteCoverageByTest:
    def test_shows_tests_per_route(self, tmp_path, capsys):
        path = _write_results(tmp_path, {
            "request_log": [
                ["GET", "/items/", 200, "tests/test_api.py::test_list"],
                ["GET", "/items/", 200, "tests/test_api.py::test_filter"],
                ["POST", "/items/", 201, "tests/test_api.py::test_create"],
            ],
            "registered_endpoints": [
                {
                    "pattern": "^items/$",
                    "methods": ["GET", "POST"],
                    "view_name": "ItemViewSet",
                    "source_file": "app/views.py",
                },
            ],
        })

        main(["show", str(path)])

        out = capsys.readouterr().out
        assert "Route coverage by test" in out
        assert "tests/test_api.py::test_list" in out
        assert "tests/test_api.py::test_filter" in out
        assert "tests/test_api.py::test_create" in out

    def test_omits_uncovered_methods(self, tmp_path, capsys):
        """Uncovered route+method combos should not appear in the route coverage by test section."""
        path = _write_results(tmp_path, {
            "request_log": [
                ["GET", "/items/", 200, "tests/test_api.py::test_list"],
            ],
            "registered_endpoints": [
                {
                    "pattern": "^items/$",
                    "methods": ["GET", "POST"],
                    "view_name": "ItemViewSet",
                    "source_file": "app/views.py",
                },
            ],
        })

        main(["show", str(path)])

        out = capsys.readouterr().out
        assert "Route coverage by test" in out
        assert "tests/test_api.py::test_list" in out
        # POST /items/ is untested — should NOT appear in this section
        lines = [l for l in out.split("\n") if l.strip().startswith("POST")]
        route_coverage_section = out.split("Route coverage by test")[1].split("=" * 60)[0]
        assert "POST" not in route_coverage_section

    def test_deduplicates_tests(self, tmp_path, capsys):
        """Same test hitting same route twice should only appear once."""
        path = _write_results(tmp_path, {
            "request_log": [
                ["GET", "/items/", 200, "tests/test_api.py::test_list"],
                ["GET", "/items/", 200, "tests/test_api.py::test_list"],
            ],
            "registered_endpoints": [
                {
                    "pattern": "^items/$",
                    "methods": ["GET"],
                    "view_name": "ItemViewSet",
                    "source_file": "app/views.py",
                },
            ],
        })

        main(["show", str(path)])

        out = capsys.readouterr().out
        assert out.count("tests/test_api.py::test_list") == 1

    def test_handles_legacy_3_element_log(self, tmp_path, capsys):
        """Old .route-coverage files without test IDs should still work."""
        path = _write_results(tmp_path, {
            "request_log": [
                ["GET", "/items/", 200],
            ],
            "registered_endpoints": [
                {
                    "pattern": "^items/$",
                    "methods": ["GET"],
                    "view_name": "ItemViewSet",
                    "source_file": "app/views.py",
                },
            ],
        })

        main(["show", str(path)])

        out = capsys.readouterr().out
        assert "Routes hit during tests" in out
        assert "Route coverage by test" in out

    def test_multiple_routes_different_tests(self, tmp_path, capsys):
        path = _write_results(tmp_path, {
            "request_log": [
                ["GET", "/items/", 200, "tests/test_api.py::test_list_items"],
                ["GET", "/items/42/", 200, "tests/test_api.py::test_get_item"],
            ],
            "registered_endpoints": [
                {
                    "pattern": "^items/$",
                    "methods": ["GET", "POST"],
                    "view_name": "ItemViewSet",
                    "source_file": "app/views.py",
                },
                {
                    "pattern": "^items/(?P<pk>[^/.]+)/$",
                    "methods": ["GET", "PUT", "PATCH", "DELETE"],
                    "view_name": "ItemViewSet",
                    "source_file": "app/views.py",
                },
            ],
        })

        main(["show", str(path)])

        out = capsys.readouterr().out
        assert "tests/test_api.py::test_list_items" in out
        assert "tests/test_api.py::test_get_item" in out
        # Uncovered methods should not appear in route coverage section
        route_coverage_section = out.split("Route coverage by test")[1].split("=" * 60)[0]
        assert "POST" not in route_coverage_section
        assert "DELETE" not in route_coverage_section
