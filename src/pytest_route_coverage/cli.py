"""CLI for pytest-route-coverage.

Usage:
    route-coverage show [path]
"""

import argparse
import json
import re
import sys
from pathlib import Path

from pytest_route_coverage.merge import merge_multiple
from pytest_route_coverage.plugin import RESULTS_FILENAME


def _load_results(path: Path) -> dict:
    if not path.exists():
        print(f"Error: results file not found: {path}", file=sys.stderr)
        print("Run pytest with --route-coverage first.", file=sys.stderr)
        sys.exit(1)
    return json.loads(path.read_text())


def _regex_to_pattern(regex: str) -> re.Pattern:
    """Convert a URL regex into a compiled pattern for matching concrete paths."""
    cleaned = re.sub(r"(?<!\[)\^", "", regex)
    cleaned = re.sub(r"/?\??\$$", "", cleaned)
    return re.compile("^/" + cleaned + "/?$")


def _show(args: argparse.Namespace) -> None:
    data = _load_results(args.path)

    request_log = data["request_log"]
    registered = data["registered_endpoints"]

    # Routes hit
    print("=" * 60)
    print("Routes hit during tests")
    print("=" * 60)

    seen: dict[tuple[str, str], dict[int, int]] = {}
    for entry in request_log:
        method, path, status_code = entry[0], entry[1], entry[2]
        key = (method, path)
        seen.setdefault(key, {})
        seen[key][status_code] = seen[key].get(status_code, 0) + 1

    for (method, path), statuses in sorted(seen.items()):
        status_parts = " ".join(f"[{code}]x{count}" for code, count in sorted(statuses.items()))
        print(f"  {method:7s} {path}  {status_parts}")

    print(f"\n  Total requests: {len(request_log)}")

    # Untested routes from tested source files
    compiled: list[tuple[re.Pattern, list[str], str, str]] = []
    for ep in registered:
        compiled.append((
            _regex_to_pattern(ep["pattern"]),
            ep["methods"],
            ep["view_name"],
            ep["source_file"],
        ))

    hit: set[tuple[int, str]] = set()
    hit_source_files: set[str] = set()
    route_tests: dict[tuple[int, str], list[str]] = {}

    for entry in request_log:
        method, path = entry[0], entry[1]
        test_id = entry[3] if len(entry) > 3 else ""
        path_stripped = path.rstrip("/")
        for i, (pattern, methods, _vname, source_file) in enumerate(compiled):
            if pattern.match(path_stripped) or pattern.match(path):
                hit.add((i, method))
                hit_source_files.add(source_file)
                if test_id:
                    route_tests.setdefault((i, method), []).append(test_id)
                break

    tested_files_only = getattr(args, "tested_files_only", False)

    # Route coverage by test
    print("=" * 60)
    print("Route coverage by test")
    print("=" * 60)
    for i, ep in enumerate(registered):
        if tested_files_only and ep["source_file"] not in hit_source_files:
            continue
        readable = re.sub(r"\(\?P<([^>]+)>[^)]*\)", r"{\1}", ep["pattern"])
        readable = readable.replace("^", "").rstrip("?$").rstrip("/")
        for method in ep["methods"]:
            tests = sorted(set(route_tests.get((i, method), [])))
            if tests:
                print(f"  {method:7s} /{readable}/")
                for t in tests:
                    print(f"          - {t}")

    print()
    untested: list[tuple[str, str, str, str]] = []
    for i, ep in enumerate(registered):
        if tested_files_only and ep["source_file"] not in hit_source_files:
            continue
        for method in ep["methods"]:
            if (i, method) not in hit:
                readable = re.sub(r"\(\?P<([^>]+)>[^)]*\)", r"{\1}", ep["pattern"])
                readable = readable.replace("^", "").rstrip("?$").rstrip("/")
                untested.append((method, "/" + readable + "/", ep["view_name"], ep["source_file"]))

    print()
    if untested:
        print("=" * 60)
        if tested_files_only:
            print("Untested routes (from tested source files)")
        else:
            print("Untested routes")
        print("=" * 60)
        for method, path, view_name, source_file in sorted(untested, key=lambda x: (x[3], x[1], x[0])):
            print(f"  {method:7s} {path}  ({source_file})")
        print(f"\n  Untested: {len(untested)} route(s)")
    else:
        print("=" * 60)
        if tested_files_only:
            print("All routes in tested source files are covered")
        else:
            print("All routes are covered")
        print("=" * 60)


def _combine(args: argparse.Namespace) -> None:
    directory = args.directory
    base_path = directory / RESULTS_FILENAME
    suffix_files = sorted(
        p for p in directory.iterdir()
        if p.name.startswith(f"{RESULTS_FILENAME}.") and p.is_file()
    )

    datasets: list[dict] = []

    # Include base file if it exists
    if base_path.exists():
        try:
            datasets.append(json.loads(base_path.read_text()))
        except (json.JSONDecodeError, KeyError) as exc:
            print(f"Warning: skipping corrupt file {base_path}: {exc}", file=sys.stderr)

    for path in suffix_files:
        try:
            datasets.append(json.loads(path.read_text()))
        except (json.JSONDecodeError, KeyError) as exc:
            print(f"Warning: skipping corrupt file {path}: {exc}", file=sys.stderr)

    if not datasets:
        print("Error: no route-coverage data files found.", file=sys.stderr)
        sys.exit(1)

    merged = merge_multiple(datasets)
    base_path.write_text(json.dumps(merged, indent=2) + "\n")

    if not args.keep:
        for path in suffix_files:
            path.unlink()

    file_count = len(datasets)
    total_requests = len(merged["request_log"])
    total_endpoints = len(merged["registered_endpoints"])
    print(
        f"Combined {file_count} file(s): "
        f"{total_requests} request(s), {total_endpoints} endpoint(s)."
    )


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(prog="route-coverage")
    subparsers = parser.add_subparsers(dest="command")

    show_parser = subparsers.add_parser("show", help="Show route coverage results.")
    show_parser.add_argument(
        "path",
        nargs="?",
        type=Path,
        default=Path(RESULTS_FILENAME),
        help=f"Path to the results file (default: {RESULTS_FILENAME})",
    )
    show_parser.add_argument(
        "--tested-files-only",
        action="store_true",
        default=False,
        help="Only report untested routes from source files that had at least one tested route.",
    )

    combine_parser = subparsers.add_parser("combine", help="Combine parallel route-coverage files.")
    combine_parser.add_argument(
        "directory",
        nargs="?",
        type=Path,
        default=Path("."),
        help="Directory containing .route-coverage.* files (default: .)",
    )
    combine_parser.add_argument(
        "--keep",
        action="store_true",
        default=False,
        help="Keep original .route-coverage.* files after combining.",
    )

    args = parser.parse_args(argv)
    if args.command is None:
        parser.print_help()
        sys.exit(1)

    if args.command == "show":
        _show(args)
    elif args.command == "combine":
        _combine(args)


if __name__ == "__main__":
    main()
