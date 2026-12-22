from ._switchcost import _a9

NAME = "a9_location"
KIND = "optimizer"
NEEDS = "income/equity account pairs, actual yield data and exact lot-level switching costs"


def applies(ctx):
    return True, ""


def build(ctx, deps):
    out, notes = _a9(ctx, deps.core, deps.ci_eval)
    deps.notes.extend(notes)
    return out[:2]
