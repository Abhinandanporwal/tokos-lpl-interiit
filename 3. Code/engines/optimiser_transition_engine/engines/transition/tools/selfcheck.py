"""Is this installation sound?   python tools/selfcheck.py
Checks the Python packages, loads every reference file the engine reads, prices one hand-built client end to end (with the calculation verification) and, if the dashboard data exists, lists it.
Exit code 0 = fine. Run it after installing, after copying to another machine and after any data change."""
import os
import sys
import time
import warnings

HERE = os.path.dirname(os.path.abspath(__file__))
ENGINE = os.path.abspath(os.path.join(HERE, ".."))
for p in (os.path.join(ENGINE, "src"), os.path.join(ENGINE, "tests"), ENGINE):
    sys.path.insert(0, p)
warnings.filterwarnings("ignore")
bad = []


def step(name, fn):
    t = time.time()
    try:
        out = fn()
        print("  ok    %-46s %s (%.2fs)" % (name, out or "", time.time() - t))
    except Exception as e:                                                        # report everything, stop nothing
        bad.append(name)
        print("  FAIL  %-46s %s: %s" % (name, type(e).__name__, str(e)[:160]))


def main():
    print("Python %s" % sys.version.split()[0])
    for mod in ("numpy", "scipy", "jsonschema"):
        step("package " + mod, lambda m=mod: __import__(m).__version__)
    from transition.engine import cost, prepare
    from transition.verify import verify
    import gen
    from test_moves import TABLES, persona_tx, taxable_acct
    step("cost table, annuity catalogue, tax parameters, states", lambda: "%d annuity products" % len(TABLES.catalog.products))
    p = persona_tx(earned=100000.0)
    ci = gen.assemble_ci(p, [taxable_acct("A1", 100000.0)])
    state = {}

    def price():
        prep = prepare(ci, p, [], tables=TABLES)
        r = cost(prep, {"weights": {"AGG": 0.5, "VTI": 0.5}}, bands=False, record=True)
        assert r["status"] == "ok", r.get("infeasible_reason")
        state.update(prep=prep, r=r)
        return "cost $%.2f" % r["grand_total_cost"]
    step("price one client end to end", price)
    step("calculation verification", lambda: (lambda v: "%d of %d checks agree" % (v["n_ok"], v["n_total"]) if v["ok"] else (_ for _ in ()).throw(AssertionError("a check disagrees")))(verify(state["prep"], {"weights": {"AGG": 0.5, "VTI": 0.5}}, state["r"])))
    d = os.path.join(ENGINE, "results", "dashboard")
    step("dashboard data folder", lambda: ", ".join(sorted(os.listdir(d))[:6]) if os.path.isdir(d) else "none yet (the guide, live run and catalogue tabs still work once the catalogue is run)")
    print("\nSELF-CHECK %s" % ("FAILED: " + ", ".join(bad) if bad else "PASSED"))
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
