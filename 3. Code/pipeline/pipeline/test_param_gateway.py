"""Tests of the Param gateway: policy functions (no network) and a LOOPBACK run against a local paramiko test server with fake slurm commands. Nothing here touches Param.
    _venv\\Scripts\\python.exe -m unittest pipeline.test_param_gateway -v      (from the project folder)  or  python pipeline/test_param_gateway.py
"""
import base64
import hashlib
import io
import json
import os
import socket
import subprocess
import sys
import tarfile
import tempfile
import threading
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import paramiko  # noqa: E402

import param_gateway as G  # noqa: E402

RSA_TYPES = ("rsa-sha2-256", "rsa-sha2-512")                       # the fake server uses an RSA host key; the real gateway pins Param's ED25519 key

GOOD = """#!/bin/bash
#SBATCH --job-name=LPL_t
#SBATCH -A nsmext
#SBATCH --partition=cpu
#SBATCH --nodes=2
#SBATCH --ntasks-per-node=48
#SBATCH --time=01:00:00
echo hi
"""


def posix(p):
    s = str(p).replace("\\", "/")
    return "/" + s[0].lower() + s[2:] if len(s) > 1 and s[1] == ":" else s


class Policy(unittest.TestCase):
    def check(self, text, **kw):
        return G.check_sbatch_text(text, "nsmext", kw.get("nodes", 20), kw.get("cores", 960), G.parse_wall(kw.get("wall", "12:00:00")))

    def test_good_script_is_accepted_with_its_core_count(self):
        ok, why, info = self.check(GOOD)
        self.assertTrue(ok, why)
        self.assertEqual((info["nodes"], info["cores"], info["wall_s"]), (2, 96, 3600))

    def test_name_must_start_with_LPL(self):
        for bad in ("test", "lpl_x", "xLPL_", ""):
            ok, why, _ = self.check(GOOD.replace("LPL_t", bad))
            self.assertFalse(ok, bad)

    def test_account_partition_and_forbidden_directives(self):
        self.assertFalse(self.check(GOOD.replace("nsmext", "other"))[0])
        self.assertFalse(self.check(GOOD.replace("--partition=cpu", "--partition=gpu"))[0])
        for extra in ("--dependency=afterok:1", "--array=1-5", "--qos=x", "--gres=gpu:1", "--reservation=r"):
            self.assertFalse(self.check(GOOD + "#SBATCH " + extra + "\n")[0], extra)

    def test_limits_on_nodes_cores_and_wall(self):
        self.assertFalse(self.check(GOOD.replace("--nodes=2", "--nodes=21"))[0])
        self.assertFalse(self.check(GOOD.replace("--nodes=2", "--nodes=20").replace("--ntasks-per-node=48", "--ntasks-per-node=49"))[0])
        self.assertTrue(self.check(GOOD.replace("--nodes=2", "--nodes=20"))[0])                       # 960 cores exactly
        self.assertFalse(self.check(GOOD.replace("01:00:00", "13:00:00"))[0])
        self.assertFalse(self.check(GOOD.replace("#SBATCH --time=01:00:00\n", ""))[0])                # time is required

    def test_exclusive_counts_whole_nodes(self):
        ok, why, info = self.check(GOOD.replace("#SBATCH --ntasks-per-node=48", "#SBATCH --exclusive"))
        self.assertTrue(ok, why)
        self.assertEqual(info["cores"], 96)

    def test_queue_lists_only_our_jobs_and_counts_the_others(self):
        raw = "1|LPL_a|RUNNING|0:10|n1\n2|ideaforg|PENDING|0:00|(Resources)\n3|LPL_b|PENDING|0:00|(Priority)\n4|sarvam_s|RUNNING|1:00|g1\n"
        ours, others = G.parse_queue(raw)
        self.assertEqual([j["id"] for j in ours], ["1", "3"])
        self.assertEqual(others, 2)
        self.assertNotIn("ideaforg", json.dumps(ours))

    def test_wall_parser(self):
        self.assertEqual([G.parse_wall(x) for x in ("30", "10:30", "1:00:00", "1-12", "4-00:00:00", "2-01:02")], [1800, 630, 3600, 129600, 345600, 176520])


class FakeParam(paramiko.ServerInterface):
    ANSWERS = ["abc", "123456", "pw"]

    def __init__(self, home, fakebin):
        self.home, self.fakebin = home, fakebin

    def check_channel_request(self, kind, chanid):
        return paramiko.OPEN_SUCCEEDED if kind == "session" else paramiko.OPEN_FAILED_ADMINISTRATIVELY_PROHIBITED

    def get_allowed_auths(self, username):
        return "keyboard-interactive"

    def check_auth_interactive(self, username, submethods):
        q = paramiko.InteractiveQuery("Challenge", "Observe the picture and type it")
        q.add_prompt("Type the string above: ", True)
        q.add_prompt("Verification code: ", False)
        q.add_prompt("Password: ", False)
        return q

    def check_auth_interactive_response(self, responses):
        return paramiko.AUTH_SUCCESSFUL if responses == self.ANSWERS else paramiko.AUTH_FAILED

    def check_channel_exec_request(self, channel, command):
        threading.Thread(target=self._run, args=(channel, command.decode()), daemon=True).start()
        return True

    def _run(self, ch, cmd):
        env = dict(os.environ, HOME=posix(self.home), PATH=posix(self.fakebin) + ":" + os.environ.get("PATH", ""))
        p = subprocess.Popen(["bash", "-c", cmd], stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE, cwd=str(self.home), env=env)

        def feed():
            try:
                while True:
                    d = ch.recv(1 << 16)
                    if not d:
                        break
                    p.stdin.write(d)
                p.stdin.close()
            except Exception:  # noqa: BLE001
                pass
        threading.Thread(target=feed, daemon=True).start()
        out, err = p.communicate() if False else (p.stdout.read(), b"")
        rc = p.wait()
        err = p.stderr.read()
        if out:
            ch.sendall(out)
        if err:
            ch.sendall_stderr(err)
        ch.send_exit_status(rc)
        ch.close()


class Loopback(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = Path(tempfile.mkdtemp(prefix="lpl_gw_"))
        cls.home = cls.tmp / "home"
        (cls.home / "LPL_work").mkdir(parents=True)
        cls.fakebin = cls.tmp / "bin"
        cls.fakebin.mkdir()
        (cls.fakebin / "sbatch").write_text('#!/bin/bash\nn=$(cat $HOME/counter 2>/dev/null || echo 100); n=$((n+1)); echo $n > $HOME/counter; echo "$@" >> $HOME/sbatch_args; echo "$LPL_WORK" >> $HOME/sbatch_env; echo $n\n', newline="\n")
        (cls.fakebin / "squeue").write_text('#!/bin/bash\ncat $HOME/queue.txt 2>/dev/null || true\n', newline="\n")
        (cls.fakebin / "scancel").write_text('#!/bin/bash\necho "$@" >> $HOME/cancelled\n', newline="\n")
        (cls.fakebin / "sacct").write_text('#!/bin/bash\necho "$2|LPL_t|COMPLETED|00:01:00|1000K|0:0"\n', newline="\n")
        for f in cls.fakebin.iterdir():
            os.chmod(f, 0o755)
        # module paths -> temp
        cls.orig = (G.LEDGER, G.AUDIT, G.PKG_DIR, G.STATE_FILE)
        G.LEDGER, G.AUDIT, G.PKG_DIR, G.STATE_FILE = cls.tmp / "ledger.jsonl", cls.tmp / "audit.log", (cls.tmp / "pkg").resolve(), cls.tmp / "state.json"
        G.PKG_DIR.mkdir()
        # server
        key = paramiko.RSAKey.generate(2048)
        cls.fp = base64.b64encode(hashlib.sha256(key.asbytes()).digest()).decode().rstrip("=")
        cls.sock = socket.socket()
        cls.sock.bind(("127.0.0.1", 0))
        cls.sock.listen(5)
        cls.port = cls.sock.getsockname()[1]

        def accept():
            while True:                                                       # one fake Param, any number of connections
                try:
                    c, _ = cls.sock.accept()
                except OSError:
                    return
                t = paramiko.Transport(c)
                t.add_server_key(key)
                t.start_server(server=FakeParam(cls.home, cls.fakebin))
        threading.Thread(target=accept, daemon=True).start()
        cls.t = G.connect("127.0.0.1", cls.port, "u", handler=lambda title, ins, prompts: list(FakeParam.ANSWERS), expected_fp=cls.fp, key_types=RSA_TYPES)
        import argparse
        cls.args = argparse.Namespace(account="nsmext", max_nodes=20, max_cores=960, max_wall="12:00:00", allow_submit=False, workdir=posix(cls.home) + "/LPL_work")
        cls.gw = G.Gateway(G.Remote(cls.t), cls.args)
        cls.token = "tok"

    @classmethod
    def tearDownClass(cls):
        cls.t.close()
        cls.sock.close()
        G.LEDGER, G.AUDIT, G.PKG_DIR, G.STATE_FILE = cls.orig

    def call(self, op, **args):
        return self.gw.handle({"token": self.token, "op": op, "args": args}, self.token)

    def make_pkg(self, name="p.tar", scripts=None):
        scripts = scripts or {"param/LPL_t.sbatch": GOOD, "param/bootstrap.sh": "echo STAGE ONLY: nothing submitted\n", "param/setup_env.sh": "echo IMPORT OK\n", "SHA256SUMS": "x\n"}
        path = G.PKG_DIR / name
        with tarfile.open(path, "w") as tf:
            for rel, text in scripts.items():
                b = text.encode()
                ti = tarfile.TarInfo(rel)
                ti.size = len(b)
                tf.addfile(ti, io.BytesIO(b))
        return path

    def test_a1_user_given_as_user_at_host_is_reduced_to_the_username(self):
        h = "cluster.example"
        self.assertEqual(G.normalise_user("user.inst@" + h, h), "user.inst")
        self.assertEqual(G.normalise_user("user.inst", h), "user.inst")
        self.assertEqual(G.normalise_user("user.inst@" + h.upper(), h), "user.inst")
        with self.assertRaises(G.GatewayError):
            G.normalise_user("user.inst@other.example", h)

    def test_a0_the_login_gives_a_human_enough_time(self):
        self.assertGreaterEqual(self.t.auth_timeout, 240)

    def test_a_ping_and_the_token(self):
        self.assertTrue(self.call("ping")["ok"])
        self.assertEqual(self.gw.handle({"token": "wrong", "op": "ping"}, self.token)["error"], "bad token")
        self.assertIn("not allowed", self.call("rm_rf")["error"])

    def test_b_wrong_host_key_is_refused(self):
        with self.assertRaises(G.GatewayError):
            G.connect("127.0.0.1", self.port, "u", handler=lambda *a: [], expected_fp="x" * 43, key_types=RSA_TYPES)                 # (second connection attempt fails at the pin check before any answer is typed)

    def test_b2_check_mode_sends_nothing_and_a_dead_port_gives_one_clear_error(self):
        self.assertIsNone(G.connect("127.0.0.1", self.port, "u", handler=lambda *a: self.fail("check mode must not ask for or send anything"), expected_fp=self.fp, key_types=RSA_TYPES, check_only=True))
        dead = socket.socket(); dead.bind(("127.0.0.1", 0)); p = dead.getsockname()[1]; dead.close()
        old = G.time.sleep
        G.time.sleep = lambda s: None
        try:
            with self.assertRaises(G.GatewayError) as cm:
                G.connect("127.0.0.1", p, "u", handler=lambda *a: [], key_types=RSA_TYPES)
        finally:
            G.time.sleep = old
        self.assertIn("Nothing was sent", str(cm.exception))

    def test_c_upload_only_from_the_package_folder(self):
        r = self.call("upload", path=str(self.tmp / "outside.tar"))
        self.assertFalse(r["ok"])
        p = self.make_pkg(scripts={"param/LPL_t.sbatch": GOOD, "param/bad.sbatch": GOOD.replace("LPL_t", "mine"), "param/bootstrap.sh": "echo STAGE ONLY: nothing submitted\n", "SHA256SUMS": "x\n"})
        r = self.call("upload", path=str(p))
        self.assertTrue(r["ok"], r)
        self.assertTrue((self.home / "LPL_work" / "job" / "param" / "LPL_t.sbatch").exists())

    def test_d_submit_is_refused_without_the_flag_and_allowed_with_it(self):
        self.make_pkg()
        self.call("upload", path=str(G.PKG_DIR / "p.tar"))
        self.args.allow_submit = False
        self.assertIn("allow-submit", self.call("sbatch", script="param/LPL_t.sbatch")["error"])
        self.args.allow_submit = True
        r = self.call("sbatch", script="param/LPL_t.sbatch")
        self.assertTrue(r["ok"], r)
        self.assertEqual((r["name"], r["cores"]), ("LPL_t", 96))
        self.assertIn("--parsable param/LPL_t.sbatch", (self.home / "sbatch_args").read_text())        # the only thing sent to sbatch: the validated script, nothing else
        self.assertIn(r["job_id"], [x["job_id"] for x in G.ledger_read()])
        self.assertIn("/LPL_work", (self.home / "sbatch_env").read_text())
        self.args.allow_submit = False

    def test_e_policy_is_enforced_before_anything_is_submitted(self):
        self.args.allow_submit = True
        before = len(G.ledger_read())
        r = self.call("sbatch", script="param/bad.sbatch")                      # job name 'mine'
        self.assertFalse(r["ok"])
        self.assertIn("LPL_", r["error"])
        self.assertFalse(self.call("sbatch", script="../etc/passwd")["ok"])
        self.assertEqual(len(G.ledger_read()), before)
        self.args.allow_submit = False

    def test_f_cap_of_ten_submitted_jobs_counts_the_other_groups_jobs(self):
        self.args.allow_submit = True
        (self.home / "queue.txt").write_text("".join(f"{i}|other_{i}|RUNNING|1:00|n{i}\n" for i in range(10)), newline="\n")
        r = self.call("sbatch", script="param/LPL_t.sbatch")
        self.assertFalse(r["ok"])
        self.assertIn("cap", r["error"])
        (self.home / "queue.txt").write_text("", newline="\n")
        self.args.allow_submit = False

    def test_g_queue_hides_other_jobs_and_cancel_only_our_own(self):
        self.args.allow_submit = True
        r = self.call("sbatch", script="param/LPL_t.sbatch")
        jid = r["job_id"]
        (self.home / "queue.txt").write_text(f"{jid}|LPL_t|RUNNING|0:05|n1\n555|someone_else|RUNNING|9:00|n2\n", newline="\n")
        q = self.call("queue")
        self.assertEqual([j["id"] for j in q["ours"]], [jid])
        self.assertEqual(q["others_under_the_login"], 1)
        self.assertNotIn("someone_else", json.dumps(q))
        c = self.call("cancel", job_id="555")                                   # another team's job: refused
        self.assertFalse(c["ok"])
        self.assertIn("never touch", c["error"])
        self.assertFalse((self.home / "cancelled").exists())
        c = self.call("cancel", job_id=jid)
        self.assertTrue(c["ok"], c)
        self.assertEqual((self.home / "cancelled").read_text().strip(), jid)
        (self.home / "queue.txt").write_text("", newline="\n")
        self.args.allow_submit = False

    def test_h_collect_and_clean_only_own_jobs(self):
        self.args.allow_submit = True
        jid = self.call("sbatch", script="param/LPL_t.sbatch")["job_id"]
        self.args.allow_submit = False
        (self.home / "LPL_work" / f"out_{jid}").mkdir(parents=True)
        (self.home / "LPL_work" / f"out_{jid}" / "rows_0.jsonl").write_text('{"kind":"client"}\n')
        (self.home / "LPL_work" / "job" / f"LPL_t_{jid}.out").write_text("log\n")
        c = self.call("collect", job_id=jid)
        self.assertTrue(c["ok"], c)
        with tarfile.open(c["file"]) as tf:
            names = tf.getnames()
        self.assertIn(f"out_{jid}/rows_0.jsonl", names)
        self.assertFalse(self.call("collect", job_id="999999")["ok"])           # not ours
        self.assertTrue(self.call("clean", job_id=jid)["ok"])
        self.assertFalse((self.home / "LPL_work" / f"out_{jid}").exists())

    def test_j_the_local_socket_and_the_cli_work_end_to_end(self):
        import param_cli
        srv = G.serve(self.gw, "sockettoken")
        threading.Thread(target=srv.serve_forever, daemon=True).start()
        st = self.tmp / "gateway_state.json"
        st.write_text(json.dumps({"port": srv.server_address[1], "token": "sockettoken"}), encoding="utf-8")
        old = param_cli.STATE
        param_cli.STATE = st
        try:
            r = param_cli.call("status")
            self.assertTrue(r["ok"] and r["limits"]["max_cores"] == 960, r)
            self.assertTrue(param_cli.call("ping")["ok"])
            self.assertIn("not allowed", param_cli.call("scancel_all")["error"])
            st.write_text(json.dumps({"port": srv.server_address[1], "token": "wrong"}), encoding="utf-8")
            self.assertEqual(param_cli.call("status")["error"], "bad token")
            with socket.create_connection(("127.0.0.1", srv.server_address[1])) as s_:                    # garbage on the socket must not crash it
                s_.sendall(b"not json\n")
                self.assertFalse(json.loads(s_.makefile().readline())["ok"])
            self.assertTrue(srv.server_address[0] == "127.0.0.1")                                      # bound to the loopback interface only
        finally:
            param_cli.STATE = old
            srv.shutdown()

    def test_k_stage_fails_loudly_when_the_upload_is_incomplete(self):
        self.call("wipe_job")
        r = self.call("bootstrap", mode="stage")                              # nothing uploaded: no script
        self.assertFalse(r["ok"], r)
        self.assertIn("did not finish", r["error"])
        pkg = self.make_pkg("broken.tar", scripts={"param/LPL_t.sbatch": GOOD})   # an upload that lacks bootstrap.sh and SHA256SUMS
        r = self.call("upload", path=str(pkg))
        self.assertFalse(r["ok"], r)
        self.assertIn("did not complete", r["error"])
        self.call("wipe_job")
        r = self.call("upload", path=str(self.make_pkg()))
        self.assertTrue(r["ok"], r)
        r = self.call("bootstrap", mode="stage")
        self.assertTrue(r["ok"], r)

    def test_l_bootstrap_cannot_submit(self):
        self.args.allow_submit = True
        r = self.call("bootstrap", mode="submit")
        self.args.allow_submit = False
        self.assertFalse(r["ok"])
        self.assertIn("sbatch", r["error"])

    def test_m_diag_is_read_only_and_returns_text(self):
        before = sorted(p.name for p in (self.home / "LPL_work").iterdir())
        r = self.call("diag")
        self.assertIn("out", r)
        self.assertIn("our folder", r["out"])
        self.assertEqual(sorted(p.name for p in (self.home / "LPL_work").iterdir()), before)

    def test_n_setup_runs_the_shipped_script_and_needs_the_import_marker(self):
        self.call("upload", path=str(self.make_pkg()))
        r = self.call("setup")
        self.assertTrue(r["ok"], r)

    def test_o_wipe_removes_only_the_job_folder(self):
        W = self.home / "LPL_work"
        (W / "env").mkdir(exist_ok=True)
        (W / "env" / "keep.txt").write_text("x")
        (W / "out_777").mkdir(exist_ok=True)
        self.call("upload", path=str(self.make_pkg()))
        r = self.call("wipe_job")
        self.assertTrue(r["ok"], r)
        self.assertFalse((W / "job").exists())
        self.assertTrue((W / "env" / "keep.txt").exists())
        self.assertTrue((W / "out_777").exists())

    def test_p_the_work_folder_must_be_our_own_lpl_work(self):
        self.assertEqual(G.validate_workdir("/scratch/user.inst/LPL_work"), "/scratch/user.inst/LPL_work")
        for bad in ("/etc/LPL_work", "/scratch/u/other", "/scratch/../LPL_work", "/scratch/u/LPL_work/../x", "/home/u/LPL_work2", "scratch/u/LPL_work", "/scratch/a b/LPL_work"):
            with self.assertRaises(G.GatewayError, msg=bad):
                G.validate_workdir(bad)

    def test_i_the_audit_log_has_no_secrets(self):
        text = G.AUDIT.read_text(encoding="utf-8")
        for secret in ("123456", "pw", "tok"):
            self.assertNotIn(" " + secret, text)
        self.assertIn("REFUSED", text)


if __name__ == "__main__":
    unittest.main(verbosity=2)
