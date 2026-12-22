"""W layer: which months each test uses (ARCHITECTURE section 5). A window = (start, end) month indexes, end inclusive."""
from __future__ import annotations

from dataclasses import dataclass

LENGTHS_YEARS = (1, 2, 4, 8)
MIN_MONTHS = 12                    # fewer common months than this: the run is refused (no 12-month figure can be computed)
HOLDOUT_START = "2024-11"          # shared constant: the optimiser fits on data up to 2024-10 only
STRESS = {"q4_2018": ("2018-10", "2018-12"), "covid_2020": ("2020-02", "2020-03"), "rates_inflation_2022": ("2022-01", "2022-12")}


@dataclass(frozen=True)
class Window:
    kind: str                      # rolling | nonoverlap | full | holdout | in_sample | stress
    label: str
    start: int
    end: int

    @property
    def months(self):
        return self.end - self.start + 1


def plan(months: list, first: int, last: int, mode: str = "full", lengths=LENGTHS_YEARS, holdout=False, extra_stress=None):
    """months: panel month labels; [first, last] = the months every holding covers.
    -> (windows, refused) where refused = [{length, reason}]."""
    out, refused = [], []
    span = last - first + 1
    out.append(Window("full", f"full {months[first]}..{months[last]} ({span} months, {span / 12:.1f} y)", first, last))
    for L in lengths:
        n = 12 * L
        if n > span:
            refused.append({"length_years": L, "reason": f"{L}-year test refused: the holdings' common data covers {span} months, needs {n}"})
            continue
        for s in range(first, last - n + 2):
            out.append(Window("rolling", f"{L}y", s, s + n - 1))
        e = last
        while e - n + 1 >= first:                          # back-to-back, counted back from the last month
            out.append(Window("nonoverlap", f"{L}y", e - n + 1, e))
            e -= n
    names = dict(STRESS, **(extra_stress or {}))
    for name, (a, b) in names.items():
        if a in months and b in months:
            i, j = months.index(a), months.index(b)
            if i >= first and j <= last:
                out.append(Window("stress", name, i, j))
            else:
                refused.append({"stress": name, "reason": "outside the holdings' common data"})
    if mode == "full" or holdout:
        h = months.index(HOLDOUT_START)
        if first < h <= last:
            out.append(Window("in_sample", f"in-sample {months[first]}..{months[h - 1]}", first, h - 1))
            out.append(Window("holdout", f"holdout {months[h]}..{months[last]}", h, last))
        else:
            refused.append({"holdout": True, "reason": "the holdings' common data does not reach both sides of the holdout start"})
    return out, refused


WALK_FORWARD = {"train_years": 3, "test_years": 1, "anchored": True}


def walk_forward(months: list, first: int, last: int, train_years=3, test_years=1, anchored=True):
    """folds over [first, last]: train on the months before a test block, test on the block, step forward by one block.
    anchored=True: every train period starts at `first` (expanding); False: a sliding train period of train_years.
    -> list of (train Window, test Window); the last test block may be shorter (at least 6 months), labelled."""
    tr, te_ = 12 * train_years, 12 * test_years
    folds = []
    t = first + tr
    while t <= last:
        e = min(t + te_ - 1, last)
        if e - t + 1 < 6:
            break
        s = first if anchored else t - tr
        folds.append((Window("wf_train", f"train {months[s]}..{months[t - 1]}", s, t - 1),
                      Window("wf_test", f"test {months[t]}..{months[e]}" + (" (short block)" if e - t + 1 < te_ else ""), t, e)))
        t += te_
    return folds
