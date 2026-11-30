import unittest

from hosts_file_merger_py import HostsEntry, HostsFile, MergeResult, merge_hosts


class ParseTests(unittest.TestCase):
    def test_parses_simple_record(self):
        hf = HostsFile.parse("127.0.0.1 localhost\n")
        entries = list(hf.entries())
        self.assertEqual(len(entries), 1)
        self.assertEqual(entries[0].address, "127.0.0.1")
        self.assertEqual(entries[0].hostnames, ("localhost",))

    def test_parses_aliases(self):
        hf = HostsFile.parse("127.0.0.1 localhost localhost.localdomain\n")
        entries = list(hf.entries())
        self.assertEqual(entries[0].hostnames, ("localhost", "localhost.localdomain"))

    def test_strips_inline_comment_from_record(self):
        hf = HostsFile.parse("127.0.0.1 localhost # loopback\n")
        entries = list(hf.entries())
        self.assertEqual(len(entries), 1)
        self.assertEqual(entries[0].hostnames, ("localhost",))

    def test_preserves_full_line_comments(self):
        hf = HostsFile.parse("# a comment\n127.0.0.1 localhost\n")
        self.assertEqual(hf.lines[0], "# a comment")
        self.assertIsInstance(hf.lines[1], HostsEntry)

    def test_preserves_blank_lines(self):
        hf = HostsFile.parse("\n127.0.0.1 localhost\n\n")
        self.assertEqual(hf.lines[0], "")
        self.assertEqual(hf.lines[2], "")

    def test_address_without_hostname_is_preserved_as_text(self):
        hf = HostsFile.parse("127.0.0.1\n")
        self.assertEqual(hf.lines[0], "127.0.0.1")
        self.assertEqual(list(hf.entries()), [])

    def test_handles_crlf_line_endings(self):
        hf = HostsFile.parse("127.0.0.1 localhost\r\n::1 localhost\r\n")
        entries = list(hf.entries())
        self.assertEqual(len(entries), 2)
        self.assertEqual(entries[1].address, "::1")

    def test_render_round_trips_records_and_comments(self):
        text = "# header\n127.0.0.1 localhost\n"
        hf = HostsFile.parse(text)
        self.assertEqual(hf.render(), text)

    def test_render_adds_trailing_newline(self):
        hf = HostsFile.parse("127.0.0.1 localhost")
        self.assertEqual(hf.render(), "127.0.0.1 localhost\n")


class MergeTests(unittest.TestCase):
    def test_merge_empty_input(self):
        result = merge_hosts([])
        self.assertIsInstance(result, MergeResult)
        self.assertEqual(result.text, "\n")
        self.assertEqual(result.kept, [])
        self.assertEqual(result.dropped, [])

    def test_merge_single_file(self):
        a = HostsFile.parse("127.0.0.1 localhost\n")
        result = merge_hosts([a])
        self.assertEqual(result.text, "127.0.0.1 localhost\n")
        self.assertEqual(len(result.kept), 1)
        self.assertEqual(result.dropped, [])

    def test_earlier_file_wins(self):
        a = HostsFile.parse("127.0.0.1 localhost\n")
        b = HostsFile.parse("127.0.0.1 localhost\n")
        result = merge_hosts([a, b])
        self.assertEqual(result.text, "127.0.0.1 localhost\n")
        self.assertEqual(len(result.kept), 1)
        self.assertEqual(len(result.dropped), 1)

    def test_same_address_different_hostname_both_kept(self):
        a = HostsFile.parse("127.0.0.1 localhost\n")
        b = HostsFile.parse("127.0.0.1 example\n")
        result = merge_hosts([a, b])
        self.assertEqual(result.text, "127.0.0.1 localhost\n127.0.0.1 example\n")
        self.assertEqual(len(result.kept), 2)
        self.assertEqual(result.dropped, [])

    def test_same_hostname_different_address_both_kept(self):
        a = HostsFile.parse("127.0.0.1 localhost\n")
        b = HostsFile.parse("::1 localhost\n")
        result = merge_hosts([a, b])
        self.assertEqual(result.text, "127.0.0.1 localhost\n::1 localhost\n")
        self.assertEqual(len(result.kept), 2)
        self.assertEqual(result.dropped, [])

    def test_comments_survive_merge(self):
        a = HostsFile.parse("# a\n127.0.0.1 localhost\n")
        b = HostsFile.parse("# b\n127.0.0.1 localhost\n")
        result = merge_hosts([a, b])
        self.assertEqual(result.text, "# a\n127.0.0.1 localhost\n# b\n")
        self.assertEqual(len(result.kept), 1)
        self.assertEqual(len(result.dropped), 1)

    def test_comment_attached_to_dropped_entry_is_kept(self):
        a = HostsFile.parse("127.0.0.1 localhost\n")
        b = HostsFile.parse("# duplicate below\n127.0.0.1 localhost\n")
        result = merge_hosts([a, b])
        self.assertEqual(result.text, "127.0.0.1 localhost\n# duplicate below\n")
        self.assertEqual(len(result.dropped), 1)

    def test_duplicate_within_one_file_is_dropped(self):
        a = HostsFile.parse("127.0.0.1 localhost\n127.0.0.1 localhost\n")
        result = merge_hosts([a])
        self.assertEqual(result.text, "127.0.0.1 localhost\n")
        self.assertEqual(len(result.kept), 1)
        self.assertEqual(len(result.dropped), 1)

    def test_aliases_do_not_affect_deduplication(self):
        # Two entries that share address and first hostname are the same
        # mapping; the alias list is not part of the key.
        a = HostsFile.parse("127.0.0.1 localhost\n")
        b = HostsFile.parse("127.0.0.1 localhost localhost.localdomain\n")
        result = merge_hosts([a, b])
        self.assertEqual(result.text, "127.0.0.1 localhost\n")
        self.assertEqual(len(result.kept), 1)
        self.assertEqual(len(result.dropped), 1)

    def test_merge_result_kept_and_dropped_order(self):
        a = HostsFile.parse("127.0.0.1 one\n127.0.0.1 two\n")
        b = HostsFile.parse("127.0.0.1 one\n127.0.0.1 three\n")
        result = merge_hosts([a, b])
        self.assertEqual([e.hostnames[0] for e in result.kept], ["one", "two", "three"])
        self.assertEqual([e.hostnames[0] for e in result.dropped], ["one"])

    def test_merge_does_not_mutate_inputs(self):
        a = HostsFile.parse("127.0.0.1 localhost\n")
        b = HostsFile.parse("127.0.0.1 localhost\n")
        before_a = list(a.lines)
        before_b = list(b.lines)
        merge_hosts([a, b])
        self.assertEqual(a.lines, before_a)
        self.assertEqual(b.lines, before_b)


if __name__ == "__main__":
    unittest.main()
