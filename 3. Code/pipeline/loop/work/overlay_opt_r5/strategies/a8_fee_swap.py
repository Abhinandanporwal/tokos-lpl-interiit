from ._switchcost import _a8

NAME = "a8_fee_swap"
KIND = "optimizer"
NEEDS = "documented same-sleeve/exposure fee gaps exceeding exact lot-level switch costs"


def applies(ctx):
    return True, ""


def build(ctx, deps):
    out, notes = _a8(ctx, deps.core, deps.ci_eval)
    deps.notes.extend(notes)
    return out[:2]
