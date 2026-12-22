"""A supervised price worker: ONE long-lived child process running `tools/price.py --serve`, so the optimiser's loop keeps its prepared-client cache and a crash or hang of the native solver
(an out-of-memory `bad_alloc`, a runaway solve) takes down only the child, never the server. One request at a time (the lock); a request that does not answer within `timeout` seconds kills the
child, which is started again for the next request, and the caller gets a normal refusal envelope saying so."""
import json
import os
import subprocess
import sys
import threading

HERE = os.path.dirname(os.path.abspath(__file__))
ENGINE = os.path.abspath(os.path.join(HERE, ".."))
PRICE = os.path.join(ENGINE, "tools", "price.py")


class PriceWorker:
    def __init__(self, timeout=600.0):
        self.timeout = timeout
        self.proc = None
        self.lock = threading.Lock()
        self.restarts = 0
        self.served = 0

    def _start(self):
        self.proc = subprocess.Popen([sys.executable, PRICE, "--serve"], stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, text=True, encoding="utf-8", bufsize=1, cwd=ENGINE)

    def _kill(self):
        if self.proc is not None:
            try:
                self.proc.kill()
                self.proc.wait(timeout=5)
                for f in (self.proc.stdin, self.proc.stdout):
                    f.close()
            except Exception:
                pass
        self.proc = None

    def close(self):
        with self.lock:
            self._kill()

    def call(self, op, request):
        """-> (answer dict, None) or (None, reason text). `op` is 'price' or 'describe'."""
        line = json.dumps({"op": op, "request": request}, allow_nan=False, separators=(",", ":"))
        with self.lock:
            for attempt in (0, 1):                                              # a child that died between requests is replaced once, silently
                if self.proc is None or self.proc.poll() is not None:
                    if self.proc is not None:
                        self.restarts += 1
                    self._start()
                try:
                    self.proc.stdin.write(line + "\n")
                    self.proc.stdin.flush()
                except (BrokenPipeError, OSError):
                    self._kill()
                    continue
                box = []
                proc = self.proc
                t = threading.Thread(target=lambda: box.append(proc.stdout.readline()), daemon=True)
                t.start()
                t.join(self.timeout)
                if t.is_alive():
                    self._kill()
                    self.restarts += 1
                    return None, "the engine did not answer within %.0f s; its process was stopped and will be started again (the server is unaffected). This is not a verdict on the proposal." % self.timeout
                out = box[0] if box else ""
                if not out:
                    rc = proc.poll()
                    self._kill()
                    if attempt == 0:
                        continue
                    return None, "the engine process ended without an answer (exit code %s), most likely out of memory; it will be started again. This is not a verdict on the proposal." % rc
                self.served += 1
                try:
                    return json.loads(out), None
                except ValueError:
                    self._kill()
                    return None, "the engine answered with something that is not JSON"
        return None, "the engine process could not be started"
