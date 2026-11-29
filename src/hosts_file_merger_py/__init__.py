"""Public API for hosts-file-merger-py.

Only the names re-exported here are part of the supported surface.
"""

from .core import HostsEntry, HostsFile, MergeResult, merge_hosts

__all__ = [
    "HostsEntry",
    "HostsFile",
    "MergeResult",
    "merge_hosts",
]
