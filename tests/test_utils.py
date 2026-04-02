"""Tests for utils module."""

import re

from pytest_route_coverage.utils import generate_parallel_suffix


class TestGenerateParallelSuffix:
    def test_format_matches_pattern(self):
        suffix = generate_parallel_suffix()
        # hostname.pid.6hex
        assert re.match(r"^.+\.\d+\.[0-9a-f]{6}$", suffix)

    def test_two_calls_produce_different_results(self):
        a = generate_parallel_suffix()
        b = generate_parallel_suffix()
        assert a != b
