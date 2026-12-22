"""collapse_flags: one message for a family of near-identical flags (, 3 Dec 2026).

The projection writes a note for every path and year in which something applies, with the amount in the text, for example "state tax of PA: the state's retirement-income exclusion was applied (18240.0; status modelled) ".
For one client that gave about 23,000 distinct strings per run (up to 69 MB of output). A family of FAMILY or more messages that differ only by their numbers is now ONE message: the text with every number replaced by #
and the suffix SUFFIX. Fewer messages stay as they are. No number of the projection depends on a flag. Because the text is the same for every chunk of paths, chunks merge into one message when the comparison takes the union."""
import re

FAMILY = 20
SUFFIX = " [the numbers differ by year and path]"
_NUM = re.compile(r"\d+(?:\.\d+)?")


AT_SOURCE = True          # the projection collapses the flags of its own run record; a caller that merges the flags of several runs (the comparison engine: chunks of paths) sets this to False and collapses once after the merge, so that the result does not depend on how the paths were chunked


def at_source(flags):
    return collapse_flags(flags) if AT_SOURCE else sorted(flags)


def collapse_flags(flags):
    groups, order = {}, []
    for f in flags:
        k = _NUM.sub("#", f)
        if k not in groups:
            groups[k] = []
            order.append(k)
        groups[k].append(f)
    out = []
    for k in order:
        out += groups[k] if len(groups[k]) < FAMILY else [k + SUFFIX]
    return sorted(out)
