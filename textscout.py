#!/usr/bin/env python3
"""textscout — search across multiple text files at once. grep on steroids."""

import argparse
import difflib
import json
import os
import pathlib
import re
import sys
from datetime import datetime, timedelta, timezone
from typing import List, Dict, Any, Optional, Tuple


VERSION = "1.0.0"


# ---------------------------------------------------------------------------
# Common parent parser
# ---------------------------------------------------------------------------

def common_parent() -> argparse.ArgumentParser:
    parent = argparse.ArgumentParser(add_help=False)
    parent.add_argument(
        "--format", choices=["text", "json"], default="text",
        help="Output format (default: text)"
    )
    return parent


# ---------------------------------------------------------------------------
# Fuzzy matching
# ---------------------------------------------------------------------------

def fuzzy_match(text: str, pattern: str, max_dist: int = 2) -> bool:
    """Return True if pattern matches a substring of text within Levenshtein distance."""
    plen = len(pattern)
    if plen == 0:
        return False
    # Slide over all substrings of length plen..plen+max_dist
    for i in range(max(0, len(text) - plen - max_dist + 1)):
        for seg_len in (plen - max_dist, plen, plen + max_dist):
            if seg_len <= 0:
                continue
            if i + seg_len > len(text):
                continue
            sub = text[i:i + seg_len]
            # Quick length check shortcut
            if abs(len(sub) - plen) > max_dist:
                continue
            dist = difflib.SequenceMatcher(None, sub, pattern).ratio()
            # Distance <= max_dist means at most max_dist edits
            if (1.0 - dist) * max(len(sub), plen) <= max_dist + 0.0001:
                return True
    return False


def levenshtein(a: str, b: str) -> int:
    """Compute Levenshtein distance between two strings."""
    if len(a) < len(b):
        return levenshtein(b, a)
    if len(b) == 0:
        return len(a)
    prev = list(range(len(b) + 1))
    for i, ca in enumerate(a):
        curr = [i + 1]
        for j, cb in enumerate(b):
            insert = prev[j + 1] + 1
            delete = curr[j] + 1
            sub = prev[j] + (0 if ca == cb else 1)
            curr.append(min(insert, delete, sub))
        prev = curr
    return prev[-1]


# ---------------------------------------------------------------------------
# File collection
# ---------------------------------------------------------------------------

def collect_files(
    directories: List[str],
    glob_pattern: Optional[str] = None,
    recent_days: Optional[int] = None,
) -> List[pathlib.Path]:
    """Collect text files from directories, filtering by glob and recency."""
    files = []
    for d in directories:
        base = pathlib.Path(d)
        if not base.exists():
            continue
        if base.is_file():
            files.append(base)
        else:
            # Treat **/* as recursive glob fallback
            if glob_pattern:
                for p in base.rglob(glob_pattern):
                    if p.is_file():
                        files.append(p)
            else:
                for p in base.rglob("*"):
                    if p.is_file():
                        # Skip binary-ish files by extension
                        if p.suffix.lower() in {".pyc", ".pyo", ".so", ".dylib", ".exe",
                                                  ".bin", ".dat", ".db", ".sqlite",
                                                  ".png", ".jpg", ".jpeg", ".gif", ".bmp",
                                                  ".ico", ".pdf", ".zip", ".tar", ".gz",
                                                  ".bz2", ".7z", ".rar"}:
                            continue
                        files.append(p)

    if recent_days is not None:
        cutoff = datetime.now() - timedelta(days=recent_days)
        files = [f for f in files
                 if datetime.fromtimestamp(f.stat().st_mtime) > cutoff]

    return sorted(set(files))


def is_text_file(filepath: pathlib.Path) -> bool:
    """Quick check if a file is likely text."""
    try:
        with open(filepath, "rb") as f:
            chunk = f.read(1024)
        return b"\x00" not in chunk
    except Exception:
        return False


# ---------------------------------------------------------------------------
# Search results
# ---------------------------------------------------------------------------

class Match:
    __slots__ = ("line_num", "text", "line_start", "line_end")

    def __init__(self, line_num: int, text: str, line_start: int, line_end: int):
        self.line_num = line_num
        self.text = text
        self.line_start = line_start
        self.line_end = line_end


class FileResult:
    def __init__(self, path: pathlib.Path):
        self.path = path
        self.matches: List[Match] = []
        self.total_lines = 0

    @property
    def match_count(self) -> int:
        return len(self.matches)

    @property
    def density(self) -> float:
        if self.total_lines == 0:
            return 0.0
        return self.match_count / self.total_lines


def search_files(
    files: List[pathlib.Path],
    query: str,
    fuzzy: bool = False,
    ignore_case: bool = False,
    max_dist: int = 2,
) -> Dict[str, FileResult]:
    """Search files for query, return results keyed by file path."""
    results: Dict[str, FileResult] = {}
    flags = re.IGNORECASE if ignore_case else 0
    exact_pattern = re.compile(re.escape(query), flags)

    for fp in files:
        if not is_text_file(fp):
            continue
        try:
            content = fp.read_text(encoding="utf-8", errors="replace")
        except Exception:
            continue
        lines = content.splitlines()
        fr = FileResult(fp)
        fr.total_lines = len(lines)

        for idx, line in enumerate(lines, start=1):
            matched = False
            line_start = 0
            line_end = 0
            if fuzzy:
                # Use our fuzzy matching on the raw line
                if fuzzy_match(line, query, max_dist):
                    matched = True
                    line_start = 0
                    line_end = len(line)
                elif ignore_case and fuzzy_match(line.lower(), query.lower(), max_dist):
                    matched = True
                    line_start = 0
                    line_end = len(line)
            else:
                m = exact_pattern.search(line)
                if m:
                    matched = True
                    line_start = m.start()
                    line_end = m.end()

            if matched:
                fr.matches.append(Match(idx, line, line_start, line_end))

        if fr.matches:
            results[str(fp)] = fr

    return results


def rank_results(results: Dict[str, FileResult], sort_by: str) -> List[Tuple[str, FileResult]]:
    """Rank results by the specified criteria."""
    items = list(results.items())
    if sort_by == "relevance":
        items.sort(key=lambda x: (-x[1].density, -x[1].match_count))
    elif sort_by == "date":
        items.sort(key=lambda x: -x[1].path.stat().st_mtime)
    elif sort_by == "name":
        items.sort(key=lambda x: x[1].path.name.lower())
    else:  # default relevance
        items.sort(key=lambda x: (-x[1].density, -x[1].match_count))
    return items


# ---------------------------------------------------------------------------
# Output formatting
# ---------------------------------------------------------------------------

def format_context_lines(
    lines: List[str],
    match_line: int,
    context: int,
) -> List[str]:
    """Get context lines around a match."""
    result = []
    start = max(0, match_line - 1 - context)
    end = min(len(lines), match_line + context)
    for i in range(start, end):
        prefix = ">" if i == match_line - 1 else " "
        result.append(f"{prefix}{i + 1:6d}: {lines[i]}")
    return result


def output_text_results(
    results: Dict[str, FileResult],
    context: int,
    files: List[pathlib.Path],
) -> None:
    """Print results in human-readable text format."""
    if not results:
        print("No matches found.")
        return

    for filepath, fr in results.items():
        print(f"\n{'=' * 60}")
        print(f"File: {filepath}  ({fr.match_count} match{'es' if fr.match_count != 1 else ''})")
        print(f"{'=' * 60}")

        if context > 0:
            try:
                all_lines = pathlib.Path(filepath).read_text(
                    encoding="utf-8", errors="replace"
                ).splitlines()
            except Exception:
                all_lines = []

            for match in fr.matches:
                ctx = format_context_lines(all_lines, match.line_num, context)
                for line in ctx:
                    print(line)
                print("-" * 40)
        else:
            for match in fr.matches:
                print(f"  {match.line_num:6d}: {match.text}")


def output_json_results(
    results: Dict[str, FileResult],
    context: int,
) -> None:
    """Print results in JSON format."""
    output = []
    for filepath, fr in results.items():
        entry = {
            "file": filepath,
            "match_count": fr.match_count,
            "total_lines": fr.total_lines,
            "density": round(fr.density, 4),
            "matches": [],
        }
        if context > 0:
            try:
                all_lines = pathlib.Path(filepath).read_text(
                    encoding="utf-8", errors="replace"
                ).splitlines()
            except Exception:
                all_lines = []
            for m in fr.matches:
                entry["matches"].append({
                    "line": m.line_num,
                    "text": m.text,
                    "context": format_context_lines(all_lines, m.line_num, context),
                })
        else:
            for m in fr.matches:
                entry["matches"].append({
                    "line": m.line_num,
                    "text": m.text,
                    "col_start": m.line_start,
                    "col_end": m.line_end,
                })
        output.append(entry)
    print(json.dumps(output, indent=2))


# ---------------------------------------------------------------------------
# Command: search
# ---------------------------------------------------------------------------

def cmd_search(args: argparse.Namespace) -> None:
    files = collect_files(args.directories, args.glob)

    if not files:
        print("No files found to search.", file=sys.stderr)
        sys.exit(1)

    results = search_files(
        files, args.query,
        fuzzy=args.fuzzy,
        ignore_case=args.ignore_case,
    )

    ranked = rank_results(results, args.sort_by)
    results_dict = {k: v for k, v in ranked}

    if args.format == "json":
        output_json_results(results_dict, args.context)
    else:
        output_text_results(results_dict, args.context, files)


# ---------------------------------------------------------------------------
# Command: recent
# ---------------------------------------------------------------------------

def cmd_recent(args: argparse.Namespace) -> None:
    files = collect_files(
        args.directories, args.glob, recent_days=args.days
    )

    if not files:
        print("No recently modified files found to search.", file=sys.stderr)
        sys.exit(1)

    results = search_files(
        files, args.query,
        fuzzy=args.fuzzy,
        ignore_case=args.ignore_case,
    )

    ranked = rank_results(results, args.sort_by)
    results_dict = {k: v for k, v in ranked}

    if args.format == "json":
        output_json_results(results_dict, args.context)
    else:
        output_text_results(results_dict, args.context, files)


# ---------------------------------------------------------------------------
# Command: count
# ---------------------------------------------------------------------------

def cmd_count(args: argparse.Namespace) -> None:
    files = collect_files(args.directories, args.glob)

    if not files:
        print("No files found to search.", file=sys.stderr)
        sys.exit(1)

    results = search_files(
        files, args.query,
        fuzzy=args.fuzzy,
        ignore_case=args.ignore_case,
    )

    ranked = rank_results(results, args.sort_by)

    if args.format == "json":
        output = []
        for filepath, fr in ranked:
            output.append({
                "file": filepath,
                "count": fr.match_count,
                "total_lines": fr.total_lines,
                "density": round(fr.density, 4),
            })
        print(json.dumps(output, indent=2))
    else:
        if not ranked:
            print("No matches found.")
            return
        print(f"{'File':<50} {'Count':>6}  {'Total Lines':>12}  {'Density':>10}")
        print("-" * 82)
        total_matches = 0
        for filepath, fr in ranked:
            print(
                f"{filepath:<50} {fr.match_count:6d}  "
                f"{fr.total_lines:12d}  {fr.density:10.4f}"
            )
            total_matches += fr.match_count
        print("-" * 82)
        print(f"Total: {total_matches} matches across {len(ranked)} files")


# ---------------------------------------------------------------------------
# Main CLI
# ---------------------------------------------------------------------------

def build_parser() -> argparse.ArgumentParser:
    parent = common_parent()

    parser = argparse.ArgumentParser(
        prog="textscout",
        description="Search across multiple text files at once. grep on steroids.",
    )
    parser.add_argument("--version", action="version", version=f"textscout {VERSION}")
    sub = parser.add_subparsers(dest="command", required=True)

    # --- search ---
    p_search = sub.add_parser("search", parents=[parent], help="Search files with query")
    p_search.add_argument("query", help="Search query (regex pattern)")
    p_search.add_argument(
        "directories", nargs="+", help="Directories or files to search"
    )
    p_search.add_argument(
        "--fuzzy", action="store_true", help="Enable fuzzy matching (Levenshtein <= 2)"
    )
    p_search.add_argument(
        "-i", "--ignore-case", action="store_true", help="Case-insensitive search"
    )
    p_search.add_argument(
        "--context", type=int, default=0, metavar="N",
        help="Show N lines of context before/after each match"
    )
    p_search.add_argument(
        "--glob", type=str, default=None, metavar="PATTERN",
        help="File glob pattern (e.g., '*.py')"
    )
    p_search.add_argument(
        "--sort-by", choices=["relevance", "date", "name"], default="relevance",
        help="Sort results by (default: relevance)"
    )
    p_search.set_defaults(func=cmd_search)

    # --- recent ---
    p_recent = sub.add_parser(
        "recent", parents=[parent],
        help="Search files modified in the last N days"
    )
    p_recent.add_argument("query", help="Search query (regex pattern)")
    p_recent.add_argument(
        "directories", nargs="+", help="Directories or files to search"
    )
    p_recent.add_argument(
        "--days", type=int, default=7, metavar="N",
        help="Only search files modified in the last N days (default: 7)"
    )
    p_recent.add_argument(
        "--fuzzy", action="store_true", help="Enable fuzzy matching (Levenshtein <= 2)"
    )
    p_recent.add_argument(
        "-i", "--ignore-case", action="store_true", help="Case-insensitive search"
    )
    p_recent.add_argument(
        "--context", type=int, default=0, metavar="N",
        help="Show N lines of context before/after each match"
    )
    p_recent.add_argument(
        "--glob", type=str, default=None, metavar="PATTERN",
        help="File glob pattern (e.g., '*.py')"
    )
    p_recent.add_argument(
        "--sort-by", choices=["relevance", "date", "name"], default="relevance",
        help="Sort results by (default: relevance)"
    )
    p_recent.set_defaults(func=cmd_recent)

    # --- count ---
    p_count = sub.add_parser(
        "count", parents=[parent],
        help="Count matches per file"
    )
    p_count.add_argument("query", help="Search query (regex pattern)")
    p_count.add_argument(
        "directories", nargs="+", help="Directories or files to search"
    )
    p_count.add_argument(
        "--fuzzy", action="store_true", help="Enable fuzzy matching (Levenshtein <= 2)"
    )
    p_count.add_argument(
        "-i", "--ignore-case", action="store_true", help="Case-insensitive search"
    )
    p_count.add_argument(
        "--glob", type=str, default=None, metavar="PATTERN",
        help="File glob pattern (e.g., '*.py')"
    )
    p_count.add_argument(
        "--sort-by", choices=["relevance", "date", "name"], default="relevance",
        help="Sort results by (default: relevance)"
    )
    p_count.set_defaults(func=cmd_count)

    return parser


def main() -> None:
    parser = build_parser()
    args = parser.parse_args()
    args.func(args)


if __name__ == "__main__":
    main()
