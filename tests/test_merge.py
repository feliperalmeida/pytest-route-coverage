"""Unit tests for merge logic."""

from pytest_route_coverage.merge import merge_multiple, merge_results


def _ep(pattern, methods, view_name="View", source_file="app/views.py"):
    return {
        "pattern": pattern,
        "methods": methods,
        "view_name": view_name,
        "source_file": source_file,
    }


class TestMergeResults:
    def test_concatenates_request_logs(self):
        base = {"request_log": [["GET", "/a/", 200, "test_a"]], "registered_endpoints": []}
        incoming = {"request_log": [["POST", "/b/", 201, "test_b"]], "registered_endpoints": []}

        result = merge_results(base, incoming)

        assert result["request_log"] == [
            ["GET", "/a/", 200, "test_a"],
            ["POST", "/b/", 201, "test_b"],
        ]

    def test_deduplicates_endpoints_by_pattern_and_methods(self):
        ep = _ep("^items/$", ["GET", "POST"])
        base = {"request_log": [], "registered_endpoints": [ep]}
        incoming = {"request_log": [], "registered_endpoints": [ep]}

        result = merge_results(base, incoming)

        assert len(result["registered_endpoints"]) == 1

    def test_keeps_endpoints_with_different_methods(self):
        ep1 = _ep("^items/$", ["GET"])
        ep2 = _ep("^items/$", ["GET", "POST"])
        base = {"request_log": [], "registered_endpoints": [ep1]}
        incoming = {"request_log": [], "registered_endpoints": [ep2]}

        result = merge_results(base, incoming)

        assert len(result["registered_endpoints"]) == 2

    def test_dedup_ignores_method_order(self):
        ep1 = _ep("^items/$", ["POST", "GET"])
        ep2 = _ep("^items/$", ["GET", "POST"])
        base = {"request_log": [], "registered_endpoints": [ep1]}
        incoming = {"request_log": [], "registered_endpoints": [ep2]}

        result = merge_results(base, incoming)

        assert len(result["registered_endpoints"]) == 1

    def test_empty_base(self):
        incoming = {
            "request_log": [["GET", "/a/", 200, "test_a"]],
            "registered_endpoints": [_ep("^a/$", ["GET"])],
        }

        result = merge_results({"request_log": [], "registered_endpoints": []}, incoming)

        assert result["request_log"] == incoming["request_log"]
        assert result["registered_endpoints"] == incoming["registered_endpoints"]

    def test_empty_incoming(self):
        base = {
            "request_log": [["GET", "/a/", 200, "test_a"]],
            "registered_endpoints": [_ep("^a/$", ["GET"])],
        }

        result = merge_results(base, {"request_log": [], "registered_endpoints": []})

        assert result["request_log"] == base["request_log"]
        assert result["registered_endpoints"] == base["registered_endpoints"]

    def test_missing_keys_treated_as_empty(self):
        result = merge_results({}, {"request_log": [["GET", "/a/", 200, "t"]]})

        assert result["request_log"] == [["GET", "/a/", 200, "t"]]
        assert result["registered_endpoints"] == []


class TestMergeMultiple:
    def test_merges_n_datasets(self):
        datasets = [
            {"request_log": [["GET", "/a/", 200, "t1"]], "registered_endpoints": [_ep("^a/$", ["GET"])]},
            {"request_log": [["POST", "/b/", 201, "t2"]], "registered_endpoints": [_ep("^b/$", ["POST"])]},
            {"request_log": [["PUT", "/c/", 200, "t3"]], "registered_endpoints": [_ep("^a/$", ["GET"])]},
        ]

        result = merge_multiple(datasets)

        assert len(result["request_log"]) == 3
        # ^a/$ GET appears in datasets[0] and [2] but should be deduped
        assert len(result["registered_endpoints"]) == 2

    def test_empty_list(self):
        result = merge_multiple([])

        assert result == {"request_log": [], "registered_endpoints": []}

    def test_single_dataset(self):
        ds = {"request_log": [["GET", "/a/", 200, "t"]], "registered_endpoints": [_ep("^a/$", ["GET"])]}

        result = merge_multiple([ds])

        assert result["request_log"] == ds["request_log"]
        assert result["registered_endpoints"] == ds["registered_endpoints"]
