"""Core parsing and merging logic for hosts files.

Design decisions that are easy to get wrong and are therefore fixed here:

* A hosts line is either a comment (possibly indented), blank, or a record.
  Inline comments (``#`` after a record) are stripped before parsing the
  record.  This matches the common ``/etc/hosts`` format and the behaviour of
  glibc's resolver.
* A record is ``address hostname [hostname ...]``.  Anything after the first
  two whitespace-separated fields is treated as an alias.  We do not try to
  resolve addresses; the string is kept verbatim apart from surrounding
  whitespace.
* Duplicate records are collapsed by ``(address, hostname)``.  The first
  occurrence wins, which is the precedence rule: earlier files override later
  files, and within a file earlier lines override later lines.
* Comments are preserved in the output in the order they appear, but they are
  not deduplicated.  A comment attached to a dropped duplicate is still kept;
  only the record itself is removed.  This is the least surprising behaviour
  for a file that is meant to be human-editable.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Iterable, Iterator, List, Sequence, Tuple


__all__ = [
    "HostsEntry",
    "HostsFile",
    "MergeResult",
    "merge_hosts",
]


@dataclass(frozen=True)
class HostsEntry:
    """A single non-comment, non-blank line from a hosts file.

    ``address`` is the first field (an IPv4 or IPv6 literal in practice, but
    any non-whitespace token is accepted).  ``hostnames`` is the remaining
    fields in order.  ``raw`` is the original line with the trailing newline
    removed, so callers that care about exact formatting can round-trip it.
    """

    address: str
    hostnames: Tuple[str, ...]
    raw: str

    @property
    def key(self) -> Tuple[str, str]:
        """Identity used for deduplication.

        A record is considered a duplicate if the same address maps the same
        hostname.  We deliberately do not compare the full alias list: two
        entries that share ``address`` and the first hostname are the same
        mapping, and keeping both would produce a file that is confusing to
        read even though it is semantically equivalent.
        """
        return (self.address, self.hostnames[0] if self.hostnames else "")


@dataclass
class HostsFile:
    """An ordered collection of lines from one hosts file.

    Lines are kept as a list of ``str`` where comments and blanks are stored
    verbatim and records are stored as :class:`HostsEntry`.  This mixed
    representation lets us preserve comments without inventing a comment
    object.
    """

    lines: List[object] = field(default_factory=list)

    @classmethod
    def parse(cls, text: str) -> "HostsFile":
        """Parse ``text`` into a :class:`HostsFile`.

        ``text`` may use either ``\n`` or ``\r\n`` line endings; the output
        normalises to ``\n``.  A trailing newline is optional.
        """
        instance = cls()
        for raw_line in text.splitlines():
            instance.lines.append(_parse_line(raw_line))
        return instance

    def entries(self) -> Iterator[HostsEntry]:
        """Yield only the :class:`HostsEntry` objects, in file order."""
        for line in self.lines:
            if isinstance(line, HostsEntry):
                yield line

    def render(self) -> str:
        """Render back to text, one line per element, with a trailing newline.

        Blank input lines are rendered as empty strings.  We always emit a
        final newline because POSIX text files are expected to end with one.
        """
        out: List[str] = []
        for line in self.lines:
            if isinstance(line, HostsEntry):
                out.append(line.raw)
            else:
                out.append(str(line))
        return "\n".join(out) + "\n"


@dataclass
class MergeResult:
    """Outcome of merging several hosts files.

    ``text`` is the merged file contents.  ``kept`` and ``dropped`` are the
    entries that survived and were removed respectively, in the order they
    were encountered.  Callers can use the counts for logging without
    re-parsing the output.
    """

    text: str
    kept: List[HostsEntry]
    dropped: List[HostsEntry]


# Characters that terminate a record and start an inline comment.  A ``#``
# inside a hostname is not legal in any DNS name we care about, so treating it
# as a comment marker is safe and matches what every resolver does.
_COMMENT_CHARS = "#"


def _strip_inline_comment(line: str) -> Tuple[str, str]:
    """Split ``line`` into (code, comment).

    The comment includes the leading ``#``.  If there is no comment, the
    second element is the empty string.  We look for the first ``#`` that is
    not inside quotes; hosts files have no quoting rules, so this is simply
    the first ``#``.
    """
    idx = line.find(_COMMENT_CHARS)
    if idx == -1:
        return line, ""
    return line[:idx], line[idx:]


def _parse_line(line: str) -> object:
    """Turn one physical line into either a ``str`` (comment/blank) or an entry.

    The returned ``str`` is the exact original line, so comments and blank
    lines survive a parse/render round-trip unchanged.  The returned
    :class:`HostsEntry` stores the code portion with the inline comment
    removed from ``raw``; that is the line we would write back out.
    """
    code, comment = _strip_inline_comment(line)
    stripped = code.strip()
    if not stripped:
        # A line that is entirely a comment or entirely blank.  Preserve it
        # verbatim, including leading whitespace, so the output looks like the
        # input.
        return line
    parts = stripped.split()
    address = parts[0]
    hostnames = tuple(parts[1:])
    if not hostnames:
        # An address with no hostname is not a usable hosts entry.  Treat it
        # as a comment-like line so it is preserved rather than silently
        # dropped; this keeps the file lossless for unusual input.
        return line
    raw = code.rstrip()
    if comment:
        # Keep the comment attached to the entry so a round-trip through
        # HostsFile preserves it.
        raw = raw + " " + comment
    return HostsEntry(address=address, hostnames=hostnames, raw=raw)


def _iter_entries(files: Sequence[HostsFile]) -> Iterator[HostsEntry]:
    for hosts_file in files:
        for entry in hosts_file.entries():
            yield entry


def merge_hosts(files: Iterable[HostsFile]) -> MergeResult:
    """Merge hosts files, deduplicating by ``(address, hostname)``.

    Earlier files take precedence: the first occurrence of a mapping is kept
    and later duplicates are dropped.  Comments and blank lines from every
    file are preserved in order, including comments that surrounded a dropped
    entry.

    The function is pure: it does not read from disk or consult the system
    resolver.  Callers are expected to load files with
    :meth:`HostsFile.parse`.
    """
    file_list = list(files)
    seen: set = set()
    kept: List[HostsEntry] = []
    dropped: List[HostsEntry] = []
    merged_lines: List[object] = []

    for hosts_file in file_list:
        for line in hosts_file.lines:
            if isinstance(line, HostsEntry):
                key = line.key
                if key in seen:
                    dropped.append(line)
                    continue
                seen.add(key)
                kept.append(line)
                merged_lines.append(line)
            else:
                merged_lines.append(line)

    merged = HostsFile(lines=merged_lines)
    return MergeResult(text=merged.render(), kept=kept, dropped=dropped)
