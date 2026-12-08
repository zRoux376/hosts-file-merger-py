# hosts-file-merger-py

Read, deduplicate, and merge multiple hosts file entries while keeping comments
and honouring precedence rules.

```python
from hosts_file_merger_py import HostsFile, merge_hosts

base = HostsFile.parse("# base\n127.0.0.1 localhost\n")
overlay = HostsFile.parse("# overlay\n127.0.0.1 localhost\n::1 localhost\n")

result = merge_hosts([base, overlay])
print(result.text)
# # base
# 127.0.0.1 localhost
# # overlay
# ::1 localhost

print(len(result.kept), len(result.dropped))
# 2 1
```

The public names are `HostsFile`, `HostsEntry`, `MergeResult`, and `merge_hosts`.
`HostsFile.parse` turns text into an ordered structure; `merge_hosts` takes an
iterable of those structures and returns a `MergeResult` whose `text` attribute
is the merged file contents.

## Why this exists

Merging hosts files sounds trivial until comments and precedence enter the
picture. A naive implementation either drops comments (losing the context that
makes a hosts file maintainable) or keeps every duplicate (producing a file
where the effective mapping depends on which resolver reads it). This library
picks one rule and sticks to it: **the first occurrence of a given
`(address, hostname)` pair wins**, and comments are preserved in order,
including comments that were adjacent to a dropped entry. That is the rule you
want when layering a project-specific overlay on top of a system file: the
system file is authoritative, the overlay only adds new mappings.

The trade-off is that aliases are not part of the deduplication key. An entry
`127.0.0.1 localhost` and an entry `127.0.0.1 localhost localhost.localdomain`
are treated as the same mapping, and only the first is kept. This keeps the
output small and predictable; if you need the extra alias, put it on the first
entry.

## The awkward edge

A line that contains an address but no hostname (for example `127.0.0.1` on
its own) is not a usable hosts entry. Rather than dropping it silently, the
parser preserves it verbatim as text, so a round-trip through `HostsFile`
never loses input. It simply does not participate in merging.

## Design notes

The window stores values eagerly rather than keeping running aggregates. Running
sums drift with floating point over long streams, and recomputing from a small
buffer is cheap enough that the drift is not worth the speed.

