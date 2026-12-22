"""Per-batch memo of rule-provider lookups (Person 1).

Every sale looked up the same holding-period rules, and the provider's `find` scans every policy row, so a batch spent almost
all of its time in repeated identical scans (measured: 99% of event processing at 300 events). The rules cannot change while
one batch is being processed, so each distinct lookup is made once per batch.

Safety rules kept here:
  * the memo lives for ONE process_events call only and is never stored on the provider or shared between calls, so a changed
    policy, changed fixture rows or a new batch always get fresh lookups (the provider itself deliberately does not cache);
  * the answer is exactly what the provider returned: same rows, same order; a list copy is handed out each time;
  * a lookup that cannot be keyed (unhashable filter value) is passed straight through, uncached.
"""
from __future__ import annotations

from typing import Any


class BatchRules:
    """Wraps any object with find(**filters) for the duration of one batch."""

    def __init__(self, provider: Any) -> None:
        self._provider = provider
        self._seen: dict[tuple, list] = {}
        self.root = getattr(provider, 'root', None)          # the data folder, for tables that are files beside the rows (: annuity Table VI)

    def find(self, **filters: Any) -> list:
        try:
            key = tuple(sorted(filters.items()))
            hash(key)
        except TypeError:
            return self._provider.find(**filters)
        if key not in self._seen:
            self._seen[key] = list(self._provider.find(**filters))
        return list(self._seen[key])


def for_batch(provider: Any) -> Any:
    """None stays None (no rules); anything else is wrapped once."""
    return None if provider is None else BatchRules(provider)
