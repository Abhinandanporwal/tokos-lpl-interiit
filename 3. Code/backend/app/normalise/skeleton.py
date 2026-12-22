"""Build a schema-legal empty document straight from the schema.

ci.schema.json sets `additionalProperties: false` and lists deep `required`
arrays -- an annuity account alone needs 31 keys present. Hand-writing those
nulls would be hundreds of lines that rot the moment the schema moves, so the
skeleton is generated from the schema itself and the form's answers are laid
on top.

The rule: every required key appears; a nullable leaf becomes `null` (which
the schema's own `unknown_fields` convention already means "we do not know");
a non-nullable leaf must be supplied by the caller. If one is missing we raise
rather than invent a value, because a guessed enum is indistinguishable from a
real answer once it is in the document.
"""

from __future__ import annotations

from typing import Any

# Preferred fillers for enums that carry no null: these all mean "we do not
# know" or "nothing applies" in the schema's own vocabulary.
_ENUM_UNKNOWN = ("unknown", "none", "not_modelled", "not_applicable")


class MissingValue(KeyError):
    """A non-nullable leaf the caller has to answer for."""


def resolve(node: dict, root: dict) -> dict:
    """Follow $ref (the CI schema uses ~100 of them into $defs)."""
    seen = 0
    while isinstance(node, dict) and "$ref" in node:
        ref = node["$ref"]
        if not ref.startswith("#/"):
            raise ValueError(f"only local refs are supported, got {ref!r}")
        target: Any = root
        for part in ref[2:].split("/"):
            target = target[part.replace("~1", "/").replace("~0", "~")]
        node = target
        seen += 1
        if seen > 20:
            raise ValueError(f"circular $ref at {ref!r}")
    return node


def _types(node: dict) -> list[str]:
    t = node.get("type")
    if t is None:
        return []
    return [t] if isinstance(t, str) else list(t)


# Typed stand-ins for leaves the schema will not let us leave empty. Used only
# in `assumed` mode, and every one of them is recorded, because an unmarked
# zero is indistinguishable from a real answer of zero.
_TYPED_DEFAULT: dict[str, Any] = {
    "boolean": False, "integer": 0, "number": 0, "string": "", "array": [], "object": {},
}


def skeleton(
    node: dict,
    root: dict,
    given: dict[str, Any],
    path: str = "",
    assumed: list[str] | None = None,
) -> Any:
    """A minimal valid instance of `node`.

    `given` maps JSON-pointer-ish paths ("/liquidity/sellable") to values, and
    is how the caller answers leaves that cannot be null.

    `assumed`, when passed, switches off the "raise on a leaf I cannot fill"
    rule: the leaf gets a typed stand-in and its pointer is appended to the
    list. The persona schema needs this -- it marks ~150 leaves non-nullable,
    and a form that asked all of them would never be filled in. The caller is
    then obliged to publish those pointers in `unknown_fields`.
    """
    node = resolve(node, root)

    if path in given:
        return given[path]

    # A choice of shapes: take the first branch that is an object, which in
    # this schema is always the "present" form rather than the null form.
    for key in ("anyOf", "oneOf"):
        if key in node:
            branches = [resolve(b, root) for b in node[key]]
            obj = next((b for b in branches if "properties" in b), None)
            if obj is None:
                return None
            node = obj
            break

    types = _types(node)

    if "object" in types or "properties" in node:
        props = node.get("properties", {})
        out: dict[str, Any] = {}
        for key in node.get("required", []):
            sub = props.get(key)
            if sub is None:  # required but unconstrained
                out[key] = None
                continue
            out[key] = skeleton(sub, root, given, f"{path}/{key}", assumed)
        return out

    if "array" in types or "items" in node:
        # An empty array satisfies every array in this schema (no minItems on
        # the ones we build); the caller fills the real entries.
        return []

    # --- a leaf -----------------------------------------------------------
    # `const` wins over everything, including nullability: the schema uses it
    # to pin a flag that must read a particular way (e.g. "this return was not
    # modelled from data"), and null would not satisfy it.
    if "const" in node:
        return node["const"]

    if "null" in types:
        return None

    enum = node.get("enum")
    if enum:
        if None in enum:
            return None
        for pref in _ENUM_UNKNOWN:
            if pref in enum:
                return pref
        if assumed is not None:
            assumed.append(path)
            return enum[0]
        raise MissingValue(
            f"{path}: enum with no 'unknown' member {enum!r} -- caller must supply it"
        )

    if not types:  # unconstrained
        return None

    if assumed is not None:
        for t in types:
            if t in _TYPED_DEFAULT:
                assumed.append(path)
                value = _TYPED_DEFAULT[t]
                # A stand-in still has to be a legal value: the schema bounds
                # several of these (social security claim_age is 62..70, so 0
                # is not merely wrong, it is invalid).
                if t in ("integer", "number"):
                    low, high = node.get("minimum"), node.get("maximum")
                    if low is not None and value < low:
                        value = low
                    if high is not None and value > high:
                        value = high
                return value

    raise MissingValue(f"{path}: non-nullable {types} -- caller must supply it")
