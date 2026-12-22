""" (3 Dec 2026): core.serialize returns exactly what the  version returned (same values, same types, same order) for every kind of value the engine produces.
Run from the project folder:  python -B -m unittest discover -s tests -p test_serialize.py"""
import collections
import dataclasses
import decimal
import pathlib
import random
import sys
import unittest

ROOT = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from annual_tax.core import serialize  # noqa: E402


def serialize_v14(value):
    """the  function, verbatim"""
    if isinstance(value, decimal.Decimal):
        return str(value)
    if hasattr(value, '__dataclass_fields__'):
        return serialize_v14(dataclasses.asdict(value))
    if isinstance(value, dict):
        return {k: serialize_v14(v) for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        return [serialize_v14(v) for v in value]
    return value


@dataclasses.dataclass
class Item:
    code: str
    amount: decimal.Decimal
    parts: list


NT = collections.namedtuple("NT", "a b")


def rnd(r, depth):
    k = r.random()
    if depth <= 0 or k < 0.3:
        return r.choice([None, True, False, 0, 1, -7, 2.5, float("inf"), "x", "", decimal.Decimal("1.50"), decimal.Decimal("-0.003"), b"raw"])
    if k < 0.5:
        return {("k%d" % i): rnd(r, depth - 1) for i in range(r.randint(0, 4))}
    if k < 0.65:
        return [rnd(r, depth - 1) for _ in range(r.randint(0, 4))]
    if k < 0.75:
        return tuple(rnd(r, depth - 1) for _ in range(r.randint(0, 3)))
    if k < 0.82:
        return Item("c", decimal.Decimal("3.25"), [r.choice([1, "a", None, {"k": decimal.Decimal("2")}, [1, (2, 3)]])])      # dataclasses.asdict itself cannot copy every container: the parts stay simple
    if k < 0.88:
        return collections.OrderedDict(a=rnd(r, depth - 1))
    if k < 0.93:
        return NT(rnd(r, depth - 1), 2)
    if k < 0.97:
        return collections.defaultdict(list, {"z": [rnd(r, depth - 1)]})
    return {1, 2}


def same(a, b):
    if type(a) is not type(b):
        return False
    if isinstance(a, dict):
        return list(a) == list(b) and all(same(a[k], b[k]) for k in a)
    if isinstance(a, list):
        return len(a) == len(b) and all(same(x, y) for x, y in zip(a, b))
    return a == b or (a != a and b != b)


class Serialize(unittest.TestCase):
    def test_random_values_give_the_v14_result(self):
        r = random.Random(20261203)
        for n in range(3000):
            v = rnd(r, 5)
            self.assertTrue(same(serialize(v), serialize_v14(v)), n)

    def test_types_of_the_result(self):
        out = serialize({"a": (1, decimal.Decimal("2.0")), "b": Item("x", decimal.Decimal("1"), [1])})
        self.assertEqual(out, {"a": [1, "2.0"], "b": {"code": "x", "amount": "1", "parts": [1]}})
        self.assertIs(type(out["a"]), list)


if __name__ == "__main__":
    unittest.main()
