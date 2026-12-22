"""fastcopy.deepcopy: the same result as copy.deepcopy for the data the projection copies (nested dict / list / tuple / set of numbers, strings, dates, None), several times faster (, 3 Dec 2026).

copy.deepcopy spends most of its time on generic machinery (a dispatch table, a reduce protocol for dates, a keep-alive list, one function call per number). This version handles the types of the projection's state directly
and gives anything else to copy.deepcopy with the SAME memo, so that:
  * the copy is equal to the original, element by element, in the same order;
  * every mutable container is new (nothing is shared with the original);
  * objects that are referenced twice inside the original are referenced twice inside the copy (the memo is kept exactly like copy.deepcopy keeps it), and cycles work;
  * immutable values (numbers, strings, dates) are shared, as copy.deepcopy does for numbers and strings (a date is immutable: sharing it cannot be observed).
The test tests/test_fastcopy.py checks all of this against copy.deepcopy, and the environment variable LPL_FASTCOPY_CHECK=1 makes the engine compare every copy it makes with copy.deepcopy (slow: used in validation runs only).
"""
import copy as _copy
import datetime as _dt
import os as _os

_ATOMIC = frozenset((type(None), bool, int, float, str, bytes, _dt.date, _dt.datetime, _dt.timedelta, _dt.time))
_FLAT = _ATOMIC.issuperset                     # True when every type of the iterable is a leaf type


def _dc(x, memo):
    t = type(x)
    if t in _ATOMIC:
        return x
    k = id(x)
    y = memo.get(k)
    if y is not None:
        return y
    if t is dict:
        if _FLAT(map(type, x.values())) and _FLAT(map(type, x)):      # a flat dict of leaves (a lot, an income share table...): one C-level copy
            y = x.copy()
            memo[k] = y
            return y
        y = {}
        memo[k] = y
        for a, b in x.items():                 # leaves (numbers, strings, dates, None) are returned without a function call; the value is copied before the key, as in copy.deepcopy
            tb = type(b)
            y[a if type(a) in _ATOMIC else _dc(a, memo)] = b if tb in _ATOMIC else _dc(b, memo)
        return y
    if t is list:
        y = []
        memo[k] = y
        ap = y.append
        for a in x:
            ta = type(a)
            if ta in _ATOMIC:
                ap(a)
            elif ta is dict:                   # the long lists of the projection (lots) are lists of flat dicts: copied here without a function call each
                z = memo.get(id(a))
                if z is None:
                    if _FLAT(map(type, a.values())) and _FLAT(map(type, a)):
                        z = a.copy()
                        memo[id(a)] = z
                    else:
                        z = _dc(a, memo)
                ap(z)
            else:
                ap(_dc(a, memo))
        return y
    if t is tuple:
        y = [_dc(a, memo) for a in x]
        z = memo.get(k)
        if z is not None:                      # copy.deepcopy: a tuple can be reached again while its items are copied
            return z
        for a, b in zip(x, y):
            if a is not b:
                y = tuple(y)
                break
        else:
            y = x                              # a tuple of immutables stays the same object, as in copy.deepcopy
        memo[k] = y
        return y
    if t is set:
        y = set()
        memo[k] = y
        for a in x:
            y.add(_dc(a, memo))
        return y
    return _copy.deepcopy(x, memo)             # anything else: the standard library, with the same memo


CHECK = _os.environ.get("LPL_FASTCOPY_CHECK") == "1"


def shape_equal(x, y, mx=None, my=None):
    """x and y have the same types, values, order and the same sharing of sub-objects (a one-to-one match of their mutable containers)"""
    mx = {} if mx is None else mx
    my = {} if my is None else my
    t = type(x)
    if t is not type(y):
        return False
    if t in _ATOMIC:
        return x == y or (x != x and y != y)
    kx, ky = id(x), id(y)
    if kx in mx or ky in my:
        return mx.get(kx) == ky and my.get(ky) == kx
    mx[kx], my[ky] = ky, kx
    if t is dict:
        if list(x) != list(y):
            return False
        return all(shape_equal(x[k], y[k], mx, my) for k in x)
    if t is list or t is tuple:
        return len(x) == len(y) and all(shape_equal(a, b, mx, my) for a, b in zip(x, y))
    return x == y


def deepcopy(x, memo=None):
    y = _dc(x, {} if memo is None else memo)
    if CHECK:
        std = _copy.deepcopy(x)
        assert shape_equal(y, std), "fastcopy differs from copy.deepcopy"
        assert type(x) in _ATOMIC or type(x) is tuple or y is not x, "fastcopy returned the original object"
    return y
