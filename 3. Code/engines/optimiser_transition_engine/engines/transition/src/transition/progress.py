"""Optional progress events from the engine (live view of the pipeline, see dashboard). `Config.progress` is a callable `fn(stage, **info)`; the engine calls it at the stage boundaries drawn in the
architecture page. It never changes a result: a missing callable is a no-op and an exception inside the callable is swallowed."""
import time


def emit(cfg, stage, **info):
    fn = getattr(cfg, "progress", None)
    if fn is None:
        return
    try:
        fn(stage, t=time.perf_counter(), **info)
    except Exception:                                                      # a broken listener must never break a price
        pass
