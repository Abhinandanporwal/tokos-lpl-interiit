"""PARAM GATEWAY (D-018): ONE human login, then a restricted, audited channel for an AI assistant to submit and collect LPL_ jobs without a new code per command.

HOW IT IS USED (the human part is never automated):
    python pipeline/param_gateway.py --user <login> [--allow-submit]
  The USER types, in this terminal, the challenge string, the one-time code from the team lead, and the password (one attempt only, so no lock-out).
  After that, ONE authenticated SSH connection stays open (keep-alive). an AI assistant talks to it through pipeline/param_cli.py on 127.0.0.1 (token file loop/param_gateway.json).
  Close the window or press Ctrl+C: the connection and the channel are gone.

WHAT IT ALLOWS (everything else is refused and every request is logged to loop/param_audit.log without secrets):
  ping, queue (only OUR LPL_ jobs are shown; other jobs under the login are counted, never listed), upload (a tar under loop/param_pkg into ~/LPL_work/job), bootstrap stage|submit,
  sbatch <param/NAME.sbatch> (script is READ first and must have job-name LPL_*, account nsmext, partition cpu, <= --max-nodes nodes and <= --max-cores cores, wall <= --max-wall; the total of our jobs in flight
  <= --max-cores; the login's jobs, OURS AND THE OTHER GROUP'S, must stay under the 10-job cap), cancel <id> (ONLY a job this gateway submitted, verified by its name), collect <id> (tar of out_<id> and the.out file),
  clean <id>, history <id>.
  `sbatch` and `bootstrap submit` are refused unless --allow-submit was given when the gateway was started.

The team lead's rules: explore first (done); NEVER cancel another team's job (code-enforced); job names start with LPL_ (code-enforced); the one-time code is a human act (never automated).
"""
from __future__ import annotations

import argparse
import getpass
import json
import re
import secrets
import shlex
import socket
import socketserver
import sys
import threading
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
STATE_FILE = ROOT / "loop" / "param_gateway.json"
LEDGER = ROOT / "loop" / "param_ledger.jsonl"
AUDIT = ROOT / "loop" / "param_audit.log"
PKG_DIR = (ROOT / "loop" / "param_pkg").resolve()
HOST_KEY_SHA256 = "O+gFwUZa1sQv2hAdoWSKIUnX0Zwg1RG1i9OP/Y7c24Y"          # seen in the user's screenshot and in my own probe of the login node
JOBNAME_PREFIX = "LPL_"
CORES_PER_NODE = 48
MAX_SUBMITTED_PER_USER = 10                                             # the QOS limit found by the exploration (shared with the other group's jobs)


# ------------------------------------------------------------------ policy (pure functions: unit-tested without any network)
def parse_wall(s: str) -> int:
    """Slurm time -> seconds: M, M:S, H:M:S, D-H, D-H:M, D-H:M:S"""
    s = s.strip()
    days = 0
    if "-" in s:
        d, s = s.split("-", 1)
        days = int(d)
        parts = [int(x) for x in s.split(":")]
        h, m, sec = (parts + [0, 0, 0])[:3]
        return days * 86400 + h * 3600 + m * 60 + sec
    parts = [int(x) for x in s.split(":")]
    if len(parts) == 1:
        return parts[0] * 60
    if len(parts) == 2:
        return parts[0] * 60 + parts[1]
    return parts[0] * 3600 + parts[1] * 60 + parts[2]


def check_sbatch_text(text: str, account: str, max_nodes: int, max_cores: int, max_wall_s: int, partitions=("cpu",)):
    """-> (ok, reason, info). Reads the #SBATCH directives of the script exactly as Slurm will."""
    d = {}
    for ln in text.splitlines():
        ln = ln.strip()
        if ln.startswith("#SBATCH"):
            body = ln[len("#SBATCH"):].strip()
            m = re.match(r"^(-[A-Za-z]|--[A-Za-z-]+)(?:[= ]\s*(.*))?$", body)
            if not m:
                return False, f"cannot read directive: {body[:60]}", {}
            key = m.group(1).lstrip("-")
            val = (m.group(2) or "").strip()
            alias = {"J": "job-name", "A": "account", "p": "partition", "N": "nodes", "n": "ntasks", "t": "time"}
            d[alias.get(key, key)] = val
    name = d.get("job-name", "")
    if not name.startswith(JOBNAME_PREFIX):
        return False, f"job name must start with {JOBNAME_PREFIX} (the lead's rule); got '{name}'", {}
    if d.get("account") != account:
        return False, f"account must be {account}; got '{d.get('account')}'", {}
    if d.get("partition") not in partitions:
        return False, f"partition must be one of {partitions}; got '{d.get('partition')}'", {}
    for forbidden in ("dependency", "reservation", "qos", "begin", "wckey", "gres", "array"):
        if forbidden in d:
            return False, f"directive --{forbidden} is not allowed through the gateway", {}
    try:
        nodes = int(d.get("nodes", "1").split("-")[0])
        ntasks = int(d["ntasks"]) if "ntasks" in d else None
        per_node = int(d["ntasks-per-node"]) if "ntasks-per-node" in d else None
        cpt = int(d.get("cpus-per-task", "1"))
        wall = parse_wall(d["time"]) if "time" in d else None
    except (ValueError, KeyError) as e:
        return False, f"unreadable number in a directive: {e}", {}
    if wall is None:
        return False, "--time is required", {}
    if "exclusive" in d:
        cores = nodes * CORES_PER_NODE
    else:
        tasks = ntasks if ntasks is not None else (nodes * per_node if per_node else 1)
        cores = tasks * cpt
    if nodes > max_nodes:
        return False, f"{nodes} nodes > the limit of {max_nodes}", {}
    if cores > max_cores:
        return False, f"{cores} cores > the limit of {max_cores}", {}
    if wall > max_wall_s:
        return False, f"wall time {wall}s > the limit of {max_wall_s}s", {}
    return True, "ok", {"name": name, "nodes": nodes, "cores": cores, "wall_s": wall}


def parse_queue(raw: str):
    """squeue lines 'id|name|state|elapsed|reason' -> (our LPL_ jobs, number of OTHER jobs under the login). The others are counted and dropped at once; their names never leave this function."""
    ours, others = [], 0
    for ln in raw.splitlines():
        parts = ln.split("|")
        if len(parts) < 5:
            continue
        if parts[1].startswith(JOBNAME_PREFIX):
            ours.append({"id": parts[0], "name": parts[1], "state": parts[2], "elapsed": parts[3], "reason": parts[4]})
        else:
            others += 1
    return ours, others


# ------------------------------------------------------------------ ledger and audit
def ledger_read():
    if not LEDGER.exists():
        return []
    return [json.loads(x) for x in LEDGER.read_text(encoding="utf-8").splitlines() if x.strip()]


def ledger_add(rec: dict):
    LEDGER.parent.mkdir(parents=True, exist_ok=True)
    with open(LEDGER, "a", encoding="utf-8") as f:
        f.write(json.dumps(rec) + "\n")


def audit(op: str, args: dict, result: str):
    AUDIT.parent.mkdir(parents=True, exist_ok=True)
    with open(AUDIT, "a", encoding="utf-8") as f:
        f.write(f"{time.strftime('%Y-%m-%d %H:%M:%S')} {op} {json.dumps(args)[:300]} -> {result[:200]}\n")


# ------------------------------------------------------------------ the remote side
class Remote:
    def __init__(self, transport):
        self.t = transport
        self.lock = threading.Lock()

    def run(self, cmd: str, stdin_path: Path | None = None, stdout_path: Path | None = None, timeout: int = 600):
        with self.lock:
            ch = self.t.open_session()
            ch.settimeout(timeout)
            ch.exec_command(cmd)
            if stdin_path is not None:
                with open(stdin_path, "rb") as f:
                    for chunk in iter(lambda: f.read(1 << 20), b""):
                        ch.sendall(chunk)
                ch.shutdown_write()
            out = open(stdout_path, "wb") if stdout_path else None
            buf = []
            while True:
                data = ch.recv(1 << 16)
                if not data:
                    break
                if out:
                    out.write(data)
                else:
                    buf.append(data)
            err = b""
            while ch.recv_stderr_ready():
                err += ch.recv_stderr(1 << 16)
            code = ch.recv_exit_status()
            if out:
                out.close()
            return code, b"".join(buf).decode("utf-8", "replace"), err.decode("utf-8", "replace")


class Gateway:
    def __init__(self, remote: Remote, a):
        self.r, self.a = remote, a

    # -- helpers
    def _queue(self):
        code, out, err = self.r.run('squeue --me -h -o "%i|%j|%T|%M|%R"')
        if code != 0:
            raise RuntimeError("squeue failed: " + err[:200])
        return parse_queue(out)

    def _our_cores_in_flight(self):
        ours, _ = self._queue()
        live = {j["id"] for j in ours}
        return sum(int(x.get("cores", 0)) for x in ledger_read() if x.get("job_id") in live)

    # -- operations. Every remote path is under self.W (our own LPL_work folder); nothing else is read, written or deleted.
    @property
    def W(self):
        return self.a.workdir

    def op_status(self, args):
        t = self.r.t
        return {"ok": bool(t.is_active() and t.is_authenticated()), "allow_submit": self.a.allow_submit, "workdir": self.W, "limits": {"max_nodes": self.a.max_nodes, "max_cores": self.a.max_cores, "max_wall": self.a.max_wall}}

    def op_ping(self, args):
        code, out, err = self.r.run("hostname; date; echo HOME=$HOME")
        return {"ok": code == 0, "out": out.strip()}

    def op_queue(self, args):
        ours, others = self._queue()
        return {"ok": True, "ours": ours, "others_under_the_login": others, "submitted_cap": MAX_SUBMITTED_PER_USER}

    def op_diag(self, args):
        """read-only: quota of the work folder's filesystem and of /home, the size of our folder, free space"""
        W = shlex.quote(self.W)
        mount = "/" + self.W.strip("/").split("/")[0]
        cmd = ("echo '== quota of " + mount + "'; lfs quota -h -u $USER " + shlex.quote(mount) + " 2>&1 | sed -n 2,3p; "
               "echo '== quota of /home'; lfs quota -h -u $USER /home 2>&1 | sed -n 2,3p; "
               "echo '== our folder'; du -sh " + W + " 2>&1; df -h " + W + " 2>&1 | tail -1")
        code, out, err = self.r.run(cmd, timeout=180)
        return {"ok": code == 0, "out": out[-1500:]}

    def op_upload(self, args):
        p = Path(args["path"]).resolve()
        if PKG_DIR not in p.parents or not p.name.endswith(".tar"):
            return {"ok": False, "error": f"only a .tar under {PKG_DIR} can be uploaded"}
        W = shlex.quote(self.W)
        cmd = f"mkdir -p {W}/job && tar xf - -C {W}/job && test -s {W}/job/param/bootstrap.sh && test -s {W}/job/SHA256SUMS && echo UPLOAD_OK"
        code, out, err = self.r.run(cmd, stdin_path=p, timeout=1800)
        ok = code == 0 and "UPLOAD_OK" in out
        res = {"ok": ok, "out": out[-300:], "err": err[-400:]}
        if not ok:
            res["error"] = "the upload did not complete (a missing marker or an error from tar, for example a full quota): do not stage"
        return res

    def op_setup(self, args):
        """build the Python venv under the work folder with the pinned libraries (login node, light work; runs the setup_env.sh shipped in OUR package)"""
        W = shlex.quote(self.W)
        code, out, err = self.r.run(f"test -s {W}/job/param/setup_env.sh && cd {W}/job && LPL_WORK={W} bash param/setup_env.sh 2>&1", timeout=2400)
        return {"ok": code == 0 and "IMPORT OK" in out, "out": out[-1800:], "err": err[-300:]}

    def op_bootstrap(self, args):
        mode = args.get("mode", "stage")
        if mode != "stage":
            return {"ok": False, "error": "bootstrap only stages. Jobs are submitted with the checked 'sbatch' operation."}
        W = shlex.quote(self.W)
        cmd = f"test -s {W}/job/param/bootstrap.sh || {{ echo 'bootstrap.sh is missing or empty: the upload is incomplete' >&2; exit 3; }}; LPL_WORK={W} bash {W}/job/param/bootstrap.sh stage 2>&1"
        code, out, err = self.r.run(cmd, timeout=1200)
        ok = code == 0 and "STAGE ONLY: nothing submitted" in out
        res = {"ok": ok, "out": out[-1500:], "err": err[-300:]}
        if not ok:
            res["error"] = "stage did not finish (no STAGE ONLY marker)"
        return res

    def op_sbatch(self, args):
        if not self.a.allow_submit:
            return {"ok": False, "error": "sbatch is not allowed: the gateway was started without --allow-submit"}
        script = args.get("script", "")
        if not re.fullmatch(r"param/[A-Za-z0-9_.-]+\.sbatch", script):
            return {"ok": False, "error": "script must look like param/NAME.sbatch (under the work folder's job directory)"}
        W = shlex.quote(self.W)
        code, text, err = self.r.run(f"cat {W}/job/{script}")
        if code != 0:
            return {"ok": False, "error": "cannot read the script on Param: " + err[:200]}
        ok, why, info = check_sbatch_text(text, self.a.account, self.a.max_nodes, self.a.max_cores, parse_wall(self.a.max_wall), partitions=tuple(x for x in self.a.partitions.split(",") if x))
        if not ok:
            return {"ok": False, "error": "refused by policy: " + why}
        ours, others = self._queue()
        if len(ours) + others + 1 > MAX_SUBMITTED_PER_USER:
            return {"ok": False, "error": f"{len(ours)} of ours + {others} others + 1 would pass the cap of {MAX_SUBMITTED_PER_USER} submitted jobs; wait"}
        in_flight = self._our_cores_in_flight()
        if in_flight + info["cores"] > self.a.max_cores:
            return {"ok": False, "error": f"{in_flight} cores already in flight + {info['cores']} > {self.a.max_cores}"}
        code, out, err = self.r.run(f"cd {W}/job && LPL_WORK={W} sbatch --parsable {script}")
        jid = out.strip().split(";")[0] if code == 0 else ""
        if not re.fullmatch(r"\d+", jid):
            return {"ok": False, "error": "sbatch failed: " + (err or out)[:300]}
        ledger_add({"job_id": jid, "script": script, "cores": info["cores"], "name": info["name"], "t": time.time(), "via": "sbatch"})
        return {"ok": True, "job_id": jid, **info}

    def _own_job(self, jid):
        if not re.fullmatch(r"\d+", str(jid)):
            return False, "job id must be digits"
        if not any(x.get("job_id") == str(jid) for x in ledger_read()):
            return False, "not a job this gateway submitted (the lead's rule: never touch another team's job)"
        return True, ""

    def op_cancel(self, args):
        jid = str(args.get("job_id", ""))
        ok, why = self._own_job(jid)
        if not ok:
            return {"ok": False, "error": why}
        ours, _ = self._queue()
        if jid not in {j["id"] for j in ours}:
            return {"ok": False, "error": "not in the queue as an LPL_ job (already finished, or not ours)"}
        code, out, err = self.r.run(f"scancel {jid}")
        return {"ok": code == 0, "out": out[-200:], "err": err[-200:]}

    def op_collect(self, args):
        jid = str(args.get("job_id", ""))
        ok, why = self._own_job(jid)
        if not ok:
            return {"ok": False, "error": why}
        dest = (PKG_DIR / f"result_{jid}.tar").resolve()
        PKG_DIR.mkdir(parents=True, exist_ok=True)
        W = shlex.quote(self.W)
        code, out, err = self.r.run(f"cd {W} && tar cf - out_{jid} job/LPL_*_{jid}.out", stdout_path=dest, timeout=900)
        return {"ok": code == 0 and dest.exists() and dest.stat().st_size > 0, "file": str(dest), "bytes": dest.stat().st_size if dest.exists() else 0, "err": err[-200:]}

    def op_clean(self, args):
        jid = str(args.get("job_id", ""))
        ok, why = self._own_job(jid)
        if not ok:
            return {"ok": False, "error": why}
        W = shlex.quote(self.W)
        code, out, err = self.r.run(f"cd {W} && rm -rf out_{jid} job/LPL_*_{jid}.out && echo CLEAN_OK")
        return {"ok": "CLEAN_OK" in out, "err": err[-200:]}

    def op_wipe_job(self, args):
        """remove only the uploaded package folder <work>/job (not the venv, not job outputs)"""
        W = shlex.quote(self.W)
        code, out, err = self.r.run(f"rm -rf {W}/job && echo WIPED")
        return {"ok": "WIPED" in out, "err": err[-200:]}

    def op_history(self, args):
        jid = str(args.get("job_id", ""))
        ok, why = self._own_job(jid)
        if not ok:
            return {"ok": False, "error": why}
        code, out, err = self.r.run(f"sacct -j {jid} -n -P -o JobID,JobName,State,Elapsed,MaxRSS,ExitCode")
        return {"ok": code == 0, "out": out[-1500:], "err": err[-200:]}

    OPS = ("status", "ping", "queue", "diag", "upload", "setup", "bootstrap", "sbatch", "cancel", "collect", "clean", "wipe_job", "history")

    def handle(self, req: dict, token: str):
        if req.get("token") != token:
            return {"ok": False, "error": "bad token"}
        op, args = req.get("op"), req.get("args") or {}
        if op not in self.OPS:
            audit(str(op), args, "REFUSED unknown op")
            return {"ok": False, "error": f"operation '{op}' is not allowed; allowed: {', '.join(self.OPS)}"}
        try:
            res = getattr(self, "op_" + op)(args)
        except Exception as e:  # noqa: BLE001
            res = {"ok": False, "error": f"{type(e).__name__}: {e}"}
        audit(op, args, ("OK " if res.get("ok") else "FAIL ") + json.dumps({k: v for k, v in res.items() if k in ("job_id", "error", "bytes")}))
        return res


# ------------------------------------------------------------------ connection (human login) and the local channel
def human_handler(title, instructions, prompts):
    """keyboard-interactive: the challenge picture, the one-time code and the password are answered by the PERSON at this terminal.
    The password is hidden; the challenge string and the one-time code are shown while typed (the code is useless seconds later) so a typo is visible."""
    if title:
        print(title)
    if instructions:
        print(instructions)
    answers = []
    for text, echo in prompts:
        t0 = time.time()
        hidden = "password" in text.lower()
        answers.append(getpass.getpass(text) if hidden else input(text))
        print(f"   (answered in {time.time() - t0:.0f} s)", flush=True)
    return answers


def normalise_user(user, host):
    """'user.inst' and 'user.inst@cluster.example' (the form typed after ssh) both mean the username 'user.inst'. Found 18 Nov: the full user@host string was sent as the username and the login was refused."""
    if "@" in user:
        name, _, h = user.partition("@")
        if h and h.lower() != host.lower():
            raise GatewayError("--user has a host part (" + h + ") that is not " + host + ": give only the username")
        return name
    return user


def validate_workdir(w):
    """the only folder the gateway may write to or delete in: /scratch/<name>/LPL_work or /home/<name>/LPL_work"""
    if not re.fullmatch(r"/(scratch|home)/[A-Za-z0-9_][A-Za-z0-9_.-]*/LPL_work", w):
        raise GatewayError("--workdir must look like /scratch/<user>/LPL_work (our own LPL_work folder); got " + w)
    return w


class GatewayError(Exception):
    """a known failure with a one-line explanation for the person at the keyboard"""


def open_transport(host, port, key_types, tries=4):
    """TCP + SSH banner + key exchange. Safe to retry: no code, password or username has been sent yet. Param's login node sometimes answers slowly (seen 18 Nov: 'Error reading SSH protocol banner')."""
    import paramiko
    last = None
    for k in range(1, tries + 1):
        sock = None
        try:
            sock = socket.create_connection((host, port), timeout=30)             # IPv4/IPv6 whichever answers
            t = paramiko.Transport(sock)
            t.banner_timeout = 60
            if key_types:
                t.get_security_options().key_types = key_types                   # the pinned fingerprint is the ED25519 host key; Param's RSA key gave a signature warning in a normal ssh login
            t.start_client(timeout=90)
            return t
        except (OSError, EOFError, paramiko.SSHException) as e:        # network / SSH trouble only: a programming error must NOT be retried or hidden
            last = e
            try:
                (sock or socket.socket()).close()
            except Exception:  # noqa: BLE001
                pass
            print(f"  connection attempt {k}/{tries} to Param failed ({type(e).__name__}: {str(e)[:80]}); no code was used" + ("; trying again in 10 s" if k < tries else ""), flush=True)
            if k < tries:
                time.sleep(10)
    raise GatewayError(f"Could not reach Param's login node after {tries} tries ({type(last).__name__}). Nothing was sent. Check the network / VPN and try again in a minute.")


def connect(host, port, user, handler=human_handler, expected_fp=HOST_KEY_SHA256, key_types=("ssh-ed25519",), check_only=False):
    import base64
    import hashlib
    import paramiko
    t = open_transport(host, port, key_types)
    fp = base64.b64encode(hashlib.sha256(t.get_remote_server_key().asbytes()).digest()).decode().rstrip("=")
    if expected_fp and fp != expected_fp:
        t.close()
        raise GatewayError(f"HOST KEY MISMATCH: got SHA256:{fp}, expected SHA256:{expected_fp}. Not logging in.")
    if check_only:
        print(f"CHECK OK: reached {host}:{port}, SSH key exchange done, host key SHA256:{fp} matches the pinned one. Nothing was sent (no username, code or password).")
        t.close()
        return None
    t.auth_timeout = 240                                                 # paramiko's default is 30 s in TOTAL: too short for typing the challenge and waiting for the lead's code (found 18 Nov)
    try:
        t.auth_interactive(user, handler)                                # ONE attempt: a wrong answer ends here, no retry loop
    except paramiko.AuthenticationException as e:
        t.close()
        raise GatewayError(f"Login not accepted ({e}). Nothing is open. Start again with a fresh code (one attempt per start).")
    except (paramiko.SSHException, EOFError, OSError) as e:
        t.close()
        raise GatewayError(f"The connection ended during login ({type(e).__name__}: {str(e)[:100]}). Param probably closed it: the whole login (challenge, code, password) may have to finish faster. Start again.")
    if not t.is_authenticated():
        t.close()
        raise GatewayError("Login was not accepted; nothing is open. Start again with a fresh code (one attempt per start).")
    t.set_keepalive(30)
    return t


class Handler(socketserver.StreamRequestHandler):
    def handle(self):
        line = self.rfile.readline(1 << 20)
        try:
            req = json.loads(line.decode("utf-8"))
            res = self.server.gw.handle(req, self.server.token)
        except Exception as e:  # noqa: BLE001
            res = {"ok": False, "error": f"bad request: {e}"}
        self.wfile.write((json.dumps(res) + "\n").encode("utf-8"))


class Server(socketserver.ThreadingTCPServer):
    allow_reuse_address = True
    daemon_threads = True


def serve(gw, token, port=0):
    srv = Server(("127.0.0.1", port), Handler)
    srv.gw, srv.token = gw, token
    return srv


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--host", default="cluster.example")
    ap.add_argument("--port", type=int, default=4422)
    ap.add_argument("--user", required=True)
    ap.add_argument("--account", default="nsmext")
    ap.add_argument("--workdir", default=None, help="our own work folder on Param; default /scratch/<user>/LPL_work (home is at its 50 GB quota)")
    ap.add_argument("--max-nodes", type=int, default=516)             # 19 Nov 2026: the user removed the 960-core ceiling ("use as many cores as possible"); 516 = every node of the cpu partition; the job still takes only what is idle
    ap.add_argument("--max-cores", type=int, default=516 * 48)       # 19 Nov: no ceiling beyond the partition itself (was 960 = 20 nodes, the user's limit of 18 Nov)
    ap.add_argument("--max-wall", default="12:00:00")
    ap.add_argument("--partitions", default="cpu,hm", help="20 Nov 2026 (the user: use the cpu and the hm nodes too): partitions a script may name; the account, the LPL_ job-name rule and the submit cap are unchanged")
    ap.add_argument("--check", action="store_true", help="only reach Param and verify its host key; sends no username, code or password")
    ap.add_argument("--allow-submit", action="store_true", help="without it the gateway can upload, look and collect but NOT submit")
    a = ap.parse_args(argv)
    try:
        a.user = normalise_user(a.user, a.host)
        a.workdir = validate_workdir(a.workdir or f"/scratch/{a.user}/LPL_work")
        print("Logging in as username '" + a.user + "' on " + a.host + ":" + str(a.port) + (" (check only)" if a.check else ""), flush=True)
        t = connect(a.host, a.port, a.user, check_only=a.check)
    except GatewayError as e:
        raise SystemExit("\n" + str(e))
    if a.check:
        return
    gw = Gateway(Remote(t), a)
    token = secrets.token_hex(16)
    srv = serve(gw, token)
    STATE_FILE.write_text(json.dumps({"port": srv.server_address[1], "token": token, "allow_submit": a.allow_submit, "started": time.time()}), encoding="utf-8")
    print(f"\nAUTHENTICATED. Gateway on 127.0.0.1:{srv.server_address[1]}, work folder {a.workdir} (submit {'ALLOWED' if a.allow_submit else 'NOT allowed'}). Limits: {a.max_nodes} nodes / {a.max_cores} cores / {a.max_wall} wall, names LPL_*, account {a.account}.")
    print("Leave this window open. Ctrl+C closes the connection and the channel.")
    try:
        threading.Thread(target=srv.serve_forever, daemon=True).start()
        while t.is_active():
            time.sleep(5)
        print("The connection to Param ended (server side). Start the gateway again with a fresh code.")
    except KeyboardInterrupt:
        pass
    finally:
        srv.shutdown()
        t.close()
        STATE_FILE.unlink(missing_ok=True)
        print("closed.")


if __name__ == "__main__":
    main()
