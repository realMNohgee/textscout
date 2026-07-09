#!/usr/bin/env python3
"""Tests for textscout."""

import argparse
import os
import pathlib
import sys
import tempfile
import unittest
from textscout import (
    fuzzy_match,
    levenshtein,
    collect_files,
    search_files,
    rank_results,
    Match,
    FileResult,
    common_parent,
    main,
    build_parser,
)


class TestFuzzyMatching(unittest.TestCase):
    def test_levenshtein_identical(self):
        self.assertEqual(levenshtein("hello", "hello"), 0)

    def test_levenshtein_one_edit(self):
        self.assertEqual(levenshtein("hello", "helo"), 1)

    def test_levenshtein_completely_different(self):
        self.assertEqual(levenshtein("abc", "xyz"), 3)

    def test_levenshtein_empty(self):
        self.assertEqual(levenshtein("", "abc"), 3)
        self.assertEqual(levenshtein("abc", ""), 3)

    def test_fuzzy_match_exact(self):
        self.assertTrue(fuzzy_match("hello world", "hello"))

    def test_fuzzy_match_near(self):
        self.assertTrue(fuzzy_match("hello world", "helo"))  # 1 deletion
        self.assertTrue(fuzzy_match("hello world", "hallo"))  # 1 substitution
        self.assertTrue(fuzzy_match("hello world", "helio"))  # 1 substitution

    def test_fuzzy_match_far(self):
        self.assertFalse(fuzzy_match("hello world", "xyz"))
        self.assertFalse(fuzzy_match("cat", "doggy"))

    def test_fuzzy_match_empty_pattern(self):
        self.assertFalse(fuzzy_match("hello", ""))


class TestCollectFiles(unittest.TestCase):
    def setUp(self):
        self.tmpdir = tempfile.TemporaryDirectory()
        self.base = pathlib.Path(self.tmpdir.name)

        # Create test files
        (self.base / "a.py").write_text("hello world\nfoo bar\n")
        (self.base / "b.txt").write_text("hello world\nbaz qux\n")
        (self.base / "c.md").write_text("# Header\nhello there\n")
        (self.base / "skip.png").write_bytes(b"\x89PNG fake content here")
        (self.base / "skip.bin").write_bytes(b"\x00\x01\x02")

    def tearDown(self):
        self.tmpdir.cleanup()

    def test_collect_all_files(self):
        files = collect_files([str(self.base)])
        paths = {f.name for f in files}
        self.assertIn("a.py", paths)
        self.assertIn("b.txt", paths)
        self.assertIn("c.md", paths)
        # Binary-ish extensions skipped
        self.assertNotIn("skip.png", paths)

    def test_collect_with_glob(self):
        files = collect_files([str(self.base)], glob_pattern="*.txt")
        paths = {f.name for f in files}
        self.assertEqual(paths, {"b.txt"})

    def test_collect_nonexistent_directory(self):
        files = collect_files(["/nonexistent/path/here"])
        self.assertEqual(files, [])


class TestSearchFiles(unittest.TestCase):
    def setUp(self):
        self.tmpdir = tempfile.TemporaryDirectory()
        self.base = pathlib.Path(self.tmpdir.name)

        (self.base / "file1.txt").write_text("hello world\nfoo bar\nhello again\n")
        (self.base / "file2.txt").write_text("no matches here\njust text\n")
        (self.base / "file3.txt").write_text("HELLO upper\nworld hello\n")

    def tearDown(self):
        self.tmpdir.cleanup()

    def test_exact_search(self):
        files = collect_files([str(self.base)])
        results = search_files(files, "hello")
        self.assertEqual(len(results), 2)
        self.assertIn(str(self.base / "file1.txt"), results)
        self.assertIn(str(self.base / "file3.txt"), results)

    def test_case_insensitive(self):
        files = collect_files([str(self.base)])
        results = search_files(files, "HELLO")
        self.assertEqual(len(results), 1)  # only file3 has uppercase
        results_ci = search_files(files, "HELLO", ignore_case=True)
        self.assertEqual(len(results_ci), 2)

    def test_fuzzy_search(self):
        files = collect_files([str(self.base)])
        results = search_files(files, "helo", fuzzy=True)
        # Should match "hello" in file1 and file3 (distance 1)
        self.assertGreaterEqual(len(results), 1)

    def test_no_match(self):
        files = collect_files([str(self.base)])
        results = search_files(files, "zzzzznomatch")
        self.assertEqual(len(results), 0)

    def test_match_count(self):
        files = collect_files([str(self.base)])
        results = search_files(files, "hello")
        fr = results[str(self.base / "file1.txt")]
        self.assertEqual(fr.match_count, 2)  # "hello world" and "hello again"

    def test_density_calculation(self):
        files = collect_files([str(self.base)])
        results = search_files(files, "hello")
        fr = results[str(self.base / "file1.txt")]
        self.assertEqual(fr.total_lines, 3)
        self.assertAlmostEqual(fr.density, 2 / 3, places=4)


class TestRankResults(unittest.TestCase):
    def test_rank_by_relevance(self):
        fr1 = FileResult(pathlib.Path("/a/file1.txt"))
        fr1.matches = [Match(1, "a", 0, 1)]
        fr1.total_lines = 2  # density = 0.5

        fr2 = FileResult(pathlib.Path("/b/file2.txt"))
        fr2.matches = [Match(1, "b", 0, 1), Match(2, "b", 0, 1)]
        fr2.total_lines = 4  # density = 0.5 but 2 matches

        fr3 = FileResult(pathlib.Path("/c/file3.txt"))
        fr3.matches = [Match(1, "c", 0, 1)]
        fr3.total_lines = 10  # density = 0.1

        results = {
            str(fr1.path): fr1,
            str(fr2.path): fr2,
            str(fr3.path): fr3,
        }
        ranked = rank_results(results, "relevance")
        # fr1 and fr2 have same density, but fr2 has more matches
        self.assertEqual(ranked[0][0], str(fr2.path))
        self.assertEqual(ranked[1][0], str(fr1.path))
        self.assertEqual(ranked[2][0], str(fr3.path))


class TestCommonParent(unittest.TestCase):
    def test_format_default(self):
        parent = common_parent()
        parser = argparse.ArgumentParser(parents=[parent])
        args = parser.parse_args([])
        self.assertEqual(args.format, "text")

    def test_format_json(self):
        parent = common_parent()
        parser = argparse.ArgumentParser(parents=[parent])
        args = parser.parse_args(["--format", "json"])
        self.assertEqual(args.format, "json")


class TestArgParser(unittest.TestCase):
    def test_build_parser(self):
        parser = build_parser()
        self.assertIsNotNone(parser)

    def test_search_args(self):
        parser = build_parser()
        args = parser.parse_args(["search", "pattern", "."])
        self.assertEqual(args.command, "search")
        self.assertEqual(args.query, "pattern")
        self.assertEqual(args.directories, ["."])
        self.assertEqual(args.format, "text")

    def test_count_args(self):
        parser = build_parser()
        args = parser.parse_args(["count", "pattern", "--format", "json", "."])
        self.assertEqual(args.command, "count")
        self.assertEqual(args.format, "json")

    def test_recent_args(self):
        parser = build_parser()
        args = parser.parse_args(["recent", "pattern", ".", "--days", "3"])
        self.assertEqual(args.command, "recent")
        self.assertEqual(args.days, 3)

    def test_fuzzy_flag(self):
        parser = build_parser()
        args = parser.parse_args(["search", "pattern", ".", "--fuzzy"])
        self.assertTrue(args.fuzzy)

    def test_context_flag(self):
        parser = build_parser()
        args = parser.parse_args(["search", "pattern", ".", "--context", "3"])
        self.assertEqual(args.context, 3)

    def test_sort_by_flag(self):
        parser = build_parser()
        args = parser.parse_args(["search", "pattern", ".", "--sort-by", "date"])
        self.assertEqual(args.sort_by, "date")


if __name__ == "__main__":
    unittest.main()
