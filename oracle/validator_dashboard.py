from alarm import get_active_alarm, is_alarm_sound_enabled, play_system_alarm, start_persistent_alarm, stop_persistent_alarm
import urllib.request, http.server, json, os, subprocess, time, base64, signal
from pathlib import Path
from auto_discover import find_bastyon_cookie

BASE_DIR = Path(__file__).resolve().parent.parent
ORACLE_DIR = BASE_DIR / "oracle"
VENV_PY = ORACLE_DIR / "venv" / "bin" / "python"
RUN_SCRIPT = ORACLE_DIR / "run_oracle.py"
ENV_FILE = ORACLE_DIR / "config.env"
LOG_FILE = ORACLE_DIR / "oracle.log"
ICON_FILE = BASE_DIR / "frontend" / "b_icon.png"
PLANETARIUM_FILE = BASE_DIR / "frontend" / "planetarium.js"
DASH_FILE = ORACLE_DIR / "dashboard.html"

SEL_ACTIVE = "0x62d2ded1"
_addr_cache = ("", "")
_rpc_cache = {"ts": 0.0, "data": {}}

def read_env():
    cfg = {}
    if ENV_FILE.exists():
        for line in ENV_FILE.read_text(encoding="utf-8").splitlines():
            line = line.strip()
            if line and not line.startswith("#") and "=" in line:
                k, v = line.split("=", 1)
                cfg[k.strip()] = v.strip()
    return cfg

def get_oracle_pids():
    try:
        out = subprocess.check_output(["pgrep", "-f", "run_oracle.py"], stderr=subprocess.DEVNULL).decode().strip()
        my_pid = str(os.getpid())
        return [int(p) for p in out.splitlines() if p.strip() and p.strip() != my_pid]
    except Exception:
        return []

def is_running():
    return len(get_oracle_pids()) > 0

def build_args(dry_run=False):
    cfg = read_env()
    py_bin = str(VENV_PY) if VENV_PY.exists() else "python3"
    vaults_cfg = cfg.get("BRIDGE_LOCK_ADDRESSES") or cfg.get("BRIDGE_LOCK_ADDRESS", "ZBridgeLockAddressPlaceholder111111")
    cmd = [py_bin, "-u", str(RUN_SCRIPT), "--bastyon-url", cfg.get("BASTYON_RPC_URL", "http://127.0.0.1:37071"), "--lock-addresses", vaults_cfg, "--op-url", cfg.get("OP_RPC_URL", "https://optimism.io"), "--bridge-address", cfg.get("BRIDGE_CONTRACT_ADDRESS", "0x456B0A1596874aE12e9a7DB93CF44BFE7403bf2b")]
    for env_k, flag in (("BASTYON_COOKIE_PATH", "--cookie-path"), ("BASTYON_RPC_USER", "--bastyon-user"), ("BASTYON_RPC_PASS", "--bastyon-pass"), ("BRIDGE_REDEEM_SCRIPT", "--redeem-script"), ("ORACLE_BASTYON_WIF", "--bastyon-wif"), ("ORACLE_EVM_PRIVATE_KEY", "--priv-key")):
        if cfg.get(env_k):
            cmd += [flag, cfg[env_k]]
    if dry_run:
        cmd.append("--dry-run")
    return cmd

def get_node_addr(cfg):
    global _addr_cache
    pk = cfg.get("ORACLE_EVM_PRIVATE_KEY", "").strip()
    if not pk:
        return ""
    if _addr_cache[0] == pk and _addr_cache[1]:
        return _addr_cache[1]
    try:
        py_bin = str(VENV_PY) if VENV_PY.exists() else "python3"
        c = "import os; from eth_account import Account; print(Account.from_key(os.environ.get('PK_TMP')).address)"
        addr = subprocess.check_output([py_bin, "-c", c], env=dict(os.environ, PK_TMP=pk), stderr=subprocess.DEVNULL, timeout=3).decode().strip()
        _addr_cache = (pk, addr)
        return addr
    except Exception:
        return ""

def check_node_active(rpc_url, bridge_addr, node_addr):
    if not (rpc_url and bridge_addr and node_addr): return None
    try:
        call_data = "0x189a5a17" + node_addr[2:].lower().rjust(64, "0")
        payload = json.dumps({"jsonrpc":"2.0","id":1,"method":"eth_call","params":[{"to":bridge_addr,"data":call_data},"latest"]}).encode()
        req = urllib.request.Request(rpc_url, data=payload, headers={"Content-Type":"application/json","User-Agent":"Mozilla/5.0"})
        with urllib.request.urlopen(req, timeout=2.5) as r:
            res = json.loads(r.read().decode()).get("result", "")
            clean = res[2:] if res.startswith("0x") else res
            for i in range(0, len(clean) - 63, 64):
                if int(clean[i:i+64], 16) == 1: return True
            return False
    except Exception:
        return None

def rpc_block_height(url, method, cookie_path=""):
    if not url: return None
    try:
        headers = {"Content-Type": "application/json", "User-Agent": "Mozilla/5.0"}
        if method == "getblockcount" and not cookie_path:
            cookie_path = find_bastyon_cookie("")
        if cookie_path and os.path.exists(cookie_path):
            auth = base64.b64encode(open(cookie_path, "rb").read().strip()).decode()
            headers["Authorization"] = "Basic " + auth
        req = urllib.request.Request(url, data=json.dumps({"jsonrpc":"2.0","id":1,"method":method,"params":[]}).encode(), headers=headers)
        with urllib.request.urlopen(req, timeout=2.0) as r:
            res = json.loads(r.read().decode()).get("result")
            if isinstance(res, str) and res.startswith("0x"): return int(res, 16)
            if isinstance(res, int): return res
    except Exception:
        pass
    return None

def get_quorum_stats(rpc_url, bridge_addr):
    if not (rpc_url and bridge_addr): return None
    try:
        payload = json.dumps({"jsonrpc":"2.0","id":1,"method":"eth_call","params":[{"to":bridge_addr,"data":SEL_ACTIVE},"latest"]}).encode()
        req = urllib.request.Request(rpc_url, data=payload, headers={"Content-Type":"application/json","User-Agent":"Mozilla/5.0"})
        with urllib.request.urlopen(req, timeout=2.5) as r:
            res = json.loads(r.read().decode()).get("result", "")
            if res and res != "0x":
                active = int(res, 16)
                needed = max(22, min(55, (active * 22) // 100))
                return {"active": active, "required": needed, "reached": active >= needed}
    except Exception:
        pass
    return None

def get_cached_rpc_info(cfg, node_addr):
    now = time.time()
    if now - _rpc_cache["ts"] < 6.0 and _rpc_cache["data"]:
        return _rpc_cache["data"]
    op_url = cfg.get("OP_RPC_URL", "")
    b_addr = cfg.get("BRIDGE_CONTRACT_ADDRESS", "")
    data = {
        "bastyon_tip": rpc_block_height(cfg.get("BASTYON_RPC_URL", "http://127.0.0.1:37071"), "getblockcount", cfg.get("BASTYON_COOKIE_PATH", "")),
        "op_tip": rpc_block_height(op_url, "eth_blockNumber"),
        "quorum": get_quorum_stats(op_url, b_addr),
        "node_active": check_node_active(op_url, b_addr, node_addr),
    }
    _rpc_cache["ts"] = now
    _rpc_cache["data"] = data
    return data

def get_git_update_info(fetch_remote=False):
    if not (BASE_DIR / ".git").exists():
        return {"has_git": False, "current": "v1.5.0-testnet", "latest": "", "update_available": False, "has_remote": False}
    try:
        cur = subprocess.check_output(["git", "describe", "--tags", "--always"], cwd=str(BASE_DIR), stderr=subprocess.DEVNULL, timeout=3).decode().strip()
    except Exception:
        cur = "v1.5.0-testnet"
    try:
        remotes = subprocess.check_output(["git", "remote"], cwd=str(BASE_DIR), stderr=subprocess.DEVNULL, timeout=3).decode().strip().splitlines()
        has_remote = len(remotes) > 0
    except Exception:
        has_remote = False
    if fetch_remote and has_remote:
        try:
            subprocess.run(["git", "fetch", "--tags", "--quiet"], cwd=str(BASE_DIR), stderr=subprocess.DEVNULL, timeout=8)
        except Exception:
            pass
    latest = cur
    if has_remote:
        try:
            tags = subprocess.check_output(["git", "tag", "-l", "v*", "--sort=-v:refname"], cwd=str(BASE_DIR), stderr=subprocess.DEVNULL, timeout=3).decode().strip().splitlines()
            if tags:
                latest = tags[0].strip()
        except Exception:
            pass
    return {
        "has_git": True,
        "has_remote": has_remote,
        "current": cur,
        "latest": latest,
        "update_available": bool(has_remote and latest and latest != cur),
    }


DAO_HELPER_CODE = r"""
import json
from alarm import is_alarm_sound_enabled, play_system_alarm, os, sys
from web3 import Web3
from eth_account import Account

ABI = [
    {"inputs":[],"name":"currentCommissionBps","outputs":[{"type":"uint256"}],"stateMutability":"view","type":"function"},
    {"inputs":[],"name":"currentNodeRewardShareBps","outputs":[{"type":"uint256"}],"stateMutability":"view","type":"function"},
    {"inputs":[],"name":"currentActiveCount","outputs":[{"type":"uint256"}],"stateMutability":"view","type":"function"},
    {"inputs":[],"name":"mintFrozen","outputs":[{"type":"bool"}],"stateMutability":"view","type":"function"},
    {"inputs":[],"name":"daoProposalNonce","outputs":[{"type":"uint256"}],"stateMutability":"view","type":"function"},
    {"inputs":[{"type":"uint256"}],"name":"daoProposals","outputs":[
        {"name":"pType","type":"uint8"},{"name":"newValue","type":"uint256"},{"name":"targetAddress","type":"address"},
        {"name":"description","type":"string"},{"name":"proposer","type":"address"},{"name":"votesCount","type":"uint256"},
        {"name":"vetoCount","type":"uint256"},{"name":"quorumReachedAt","type":"uint256"},
        {"name":"approved","type":"bool"},{"name":"vetoed","type":"bool"},{"name":"executed","type":"bool"}
    ],"stateMutability":"view","type":"function"},
    {"inputs":[{"type":"uint256"},{"type":"address"}],"name":"hasVotedDao","outputs":[{"type":"bool"}],"stateMutability":"view","type":"function"},
    {"inputs":[{"type":"uint256"},{"type":"address"}],"name":"hasVetoedDao","outputs":[{"type":"bool"}],"stateMutability":"view","type":"function"},
    {"inputs":[],"name":"pauseProposalNonce","outputs":[{"type":"uint256"}],"stateMutability":"view","type":"function"},
    {"inputs":[{"type":"uint256"}],"name":"pauseProposals","outputs":[
        {"name":"pauseAction","type":"bool"},{"name":"createdAt","type":"uint256"},{"name":"votesCount","type":"uint256"},{"name":"isExecuted","type":"bool"},{"name":"reason","type":"string"}
    ],"stateMutability":"view","type":"function"},
    {"inputs":[{"type":"uint8"},{"type":"uint256"},{"type":"address"},{"type":"string"}],"name":"submitDaoProposal","outputs":[{"type":"uint256"}],"stateMutability":"nonpayable","type":"function"},
    {"inputs":[{"type":"uint256"}],"name":"voteDaoProposal","outputs":[],"stateMutability":"nonpayable","type":"function"},
    {"inputs":[{"type":"uint256"}],"name":"revokeDaoVote","outputs":[],"stateMutability":"nonpayable","type":"function"},
    {"inputs":[{"type":"uint256"}],"name":"vetoDaoProposal","outputs":[],"stateMutability":"nonpayable","type":"function"},
    {"inputs":[{"type":"uint256"}],"name":"revokeDaoVeto","outputs":[],"stateMutability":"nonpayable","type":"function"},
    {"inputs":[{"type":"uint256"}],"name":"executeDaoProposal","outputs":[],"stateMutability":"nonpayable","type":"function"},
    {"inputs":[],"name":"triggerEmergencyFreeze","outputs":[{"type":"uint256"}],"stateMutability":"nonpayable","type":"function"},
    {"inputs":[{"type":"uint256"},{"type":"string"}],"name":"submitPauseReason","outputs":[],"stateMutability":"nonpayable","type":"function"},
    {"inputs":[{"type":"bool"},{"type":"string"}],"name":"submitPauseProposal","outputs":[{"type":"uint256"}],"stateMutability":"nonpayable","type":"function"},
    {"inputs":[{"type":"uint256"}],"name":"approvePauseProposal","outputs":[],"stateMutability":"nonpayable","type":"function"}
]

mode = sys.argv[1]
rpc_url = os.environ.get("OP_RPC", "")
bridge_addr = os.environ.get("BRIDGE_ADDR", "")
node_addr = os.environ.get("NODE_ADDR", "")
pk = os.environ.get("PK_TMP", "")

w3 = Web3(Web3.HTTPProvider(rpc_url, request_kwargs={"timeout": 8}))
c = w3.eth.contract(address=Web3.to_checksum_address(bridge_addr), abi=ABI)

if mode == "state":
    active = c.functions.currentActiveCount().call()
    req_q = max(1, (active * 5500 + 9999) // 10000)
    req_v = max(1, (active * 2200 + 9999) // 10000)
    nonce = c.functions.daoProposalNonce().call()
    props = []
    n_chk = Web3.to_checksum_address(node_addr) if node_addr else None
    for pid in range(max(1, nonce - 14), nonce + 1):
        p = c.functions.daoProposals(pid).call()
        props.append({
            "id": pid, "pType": p[0], "newValue": p[1], "targetAddress": p[2],
            "description": p[3], "proposer": p[4], "votesCount": p[5], "vetoCount": p[6],
            "quorumReachedAt": p[7], "approved": p[8], "vetoed": p[9], "executed": p[10],
            "hasVoted": c.functions.hasVotedDao(pid, n_chk).call() if n_chk else False,
            "hasVetoed": c.functions.hasVetoedDao(pid, n_chk).call() if n_chk else False,
        })
    p_nonce = c.functions.pauseProposalNonce().call()
    last_pause = None
    if p_nonce > 0:
        pp = c.functions.pauseProposals(p_nonce).call()
        last_pause = {"id": p_nonce, "targetState": pp[0], "createdAt": pp[1], "votesCount": pp[2], "executed": pp[3], "reason": pp[4]}
    print(json.dumps({
        "ok": True,
        "commissionBps": c.functions.currentCommissionBps().call(),
        "nodeShareBps": c.functions.currentNodeRewardShareBps().call(),
        "paused": c.functions.mintFrozen().call(),
        "activeCount": active,
        "reqQuorum": req_q,
        "reqVeto": req_v,
        "proposals": list(reversed(props)),
        "lastPause": last_pause
    }))
elif mode == "tx":
    data = json.loads(os.environ.get("TX_DATA", "{}"))
    acct = Account.from_key(pk)
    act = data.get("action")
    if act == "submit":
        fn = c.functions.submitDaoProposal(
            int(data["pType"]), int(data.get("newValue", 0)),
            Web3.to_checksum_address(data.get("targetAddress") or "0x0000000000000000000000000000000000000000"),
            str(data["description"])
        )
    elif act == "vote":
        fn = c.functions.voteDaoProposal(int(data["propId"]))
    elif act == "revoke_vote":
        fn = c.functions.revokeDaoVote(int(data["propId"]))
    elif act == "veto":
        fn = c.functions.vetoDaoProposal(int(data["propId"]))
    elif act == "revoke_veto":
        fn = c.functions.revokeDaoVeto(int(data["propId"]))
    elif act == "execute":
        fn = c.functions.executeDaoProposal(int(data["propId"]))
    elif act == "emergency_freeze":
        fn = c.functions.triggerEmergencyFreeze()
    elif act == "pause_reason":
        fn = c.functions.submitPauseReason(int(data["propId"]), str(data.get("reason", "")))
    elif act == "pause_submit":
        fn = c.functions.submitPauseProposal(bool(data["targetState"]), str(data.get("reason", "")))
    elif act == "pause_approve":
        fn = c.functions.approvePauseProposal(int(data["propId"]))
    else:
        raise ValueError("Unknown action")
    tx = fn.build_transaction({
        "from": acct.address,
        "nonce": w3.eth.get_transaction_count(acct.address),
        "chainId": w3.eth.chain_id,
    })
    signed = acct.sign_transaction(tx)
    tx_hash = w3.eth.send_raw_transaction(signed.raw_transaction)
    print(json.dumps({"ok": True, "txHash": tx_hash.hex()}))
"""

def run_dao_helper(mode, cfg, extra_env=None):
    py_bin = str(VENV_PY) if VENV_PY.exists() else "python3"
    env = dict(os.environ)
    env["OP_RPC"] = cfg.get("OP_RPC_URL", "")
    env["BRIDGE_ADDR"] = cfg.get("BRIDGE_CONTRACT_ADDRESS", "")
    env["NODE_ADDR"] = get_node_addr(cfg)
    env["PK_TMP"] = cfg.get("ORACLE_EVM_PRIVATE_KEY", "").strip()
    if extra_env:
        env.update(extra_env)
    try:
        out = subprocess.check_output([py_bin, "-c", DAO_HELPER_CODE, mode], env=env, stderr=subprocess.STDOUT, timeout=15).decode("utf-8", errors="replace").strip()
        return json.loads(out.splitlines()[-1])
    except Exception as e:
        err = getattr(e, "output", b"").decode("utf-8", errors="replace") if hasattr(e, "output") else str(e)
        return {"ok": False, "error": err.strip().splitlines()[-1] if err.strip() else str(e)}

class Handler(http.server.BaseHTTPRequestHandler):
    def log_message(self, fmt, *args): pass
    def do_GET(self):
        if self.path == "/icon.png" and ICON_FILE.exists():
            self.send_response(200); self.send_header("Content-Type", "image/png"); self.end_headers(); self.wfile.write(ICON_FILE.read_bytes())
        elif self.path.startswith("/planetarium.js") and PLANETARIUM_FILE.exists():
            self.send_response(200); self.send_header("Content-Type", "application/javascript; charset=utf-8"); self.end_headers(); self.wfile.write(PLANETARIUM_FILE.read_bytes())
        elif self.path == "/api/status":
            cfg = read_env()
            n_addr = get_node_addr(cfg)
            rpc_info = get_cached_rpc_info(cfg, n_addr)
            lines = LOG_FILE.read_text(encoding="utf-8", errors="replace").splitlines() if LOG_FILE.exists() else []
            out = {
                "running": is_running(),
                "node_addr": n_addr,
                "bridge_addr": cfg.get("BRIDGE_CONTRACT_ADDRESS", ""),
                "op_rpc": cfg.get("OP_RPC_URL", ""),
                "log": "\n".join(lines[-120:]) or "Журнал пуст. Нажмите «Запустить Оракул» или «Dry-Run тест»."
            }
            out.update(rpc_info)
            payload = json.dumps(out).encode("utf-8")
            self.send_response(200); self.send_header("Content-Type", "application/json"); self.end_headers(); self.wfile.write(payload)
        elif self.path == "/api/dao_state":
            cfg = read_env()
            info = run_dao_helper("state", cfg)
            payload = json.dumps(info).encode("utf-8")
            self.send_response(200); self.send_header("Content-Type", "application/json"); self.end_headers(); self.wfile.write(payload)
        elif self.path == "/api/check_update":
            info = get_git_update_info(fetch_remote=True)
            payload = json.dumps(info).encode("utf-8")
            self.send_response(200); self.send_header("Content-Type", "application/json"); self.end_headers(); self.wfile.write(payload)
        elif self.path == "/api/config":
            txt = ENV_FILE.read_text(encoding="utf-8") if ENV_FILE.exists() else ""
            self.send_response(200); self.send_header("Content-Type", "text/plain; charset=utf-8"); self.end_headers(); self.wfile.write(txt.encode("utf-8"))
        else:
            html = DASH_FILE.read_bytes() if DASH_FILE.exists() else b"Dashboard missing"
            self.send_response(200); self.send_header("Content-Type", "text/html; charset=utf-8"); self.end_headers(); self.wfile.write(html)

    def do_POST(self):
        global _addr_cache
        if self.path == "/api/start":
            if not is_running():
                lf = open(LOG_FILE, "a", encoding="utf-8")
                lf.write("\n--- Запуск демона Оракула PKOIN22 ---\n"); lf.flush()
                subprocess.Popen(build_args(False), cwd=str(ORACLE_DIR), stdout=lf, stderr=subprocess.STDOUT, start_new_session=True)
            self.send_response(200); self.end_headers()
        elif self.path == "/api/stop":
            pids = get_oracle_pids()
            for pid in pids:
                try: os.kill(pid, signal.SIGTERM)
                except Exception: pass
            for _ in range(10):
                if not get_oracle_pids(): break
                time.sleep(0.1)
            for pid in get_oracle_pids():
                try: os.kill(pid, signal.SIGKILL)
                except Exception: pass
            if pids:
                with open(LOG_FILE, "a", encoding="utf-8") as lf:
                    lf.write("--- Оракул остановлен оператором ---\n")
            self.send_response(200); self.end_headers()
        elif self.path == "/api/dry":
            lf = open(LOG_FILE, "a", encoding="utf-8")
            subprocess.Popen(build_args(True), cwd=str(ORACLE_DIR), stdout=lf, stderr=subprocess.STDOUT, start_new_session=True)
            self.send_response(200); self.end_headers()
        elif self.path == "/api/clear_log":
            LOG_FILE.write_text("", encoding="utf-8")
            self.send_response(200); self.end_headers()
        elif self.path == "/api/config":
            body = self.rfile.read(int(self.headers.get("Content-Length", "0"))).decode("utf-8")
            ENV_FILE.write_text(body, encoding="utf-8")
            os.chmod(ENV_FILE, 0o600)
            _addr_cache = ("", "")
            _rpc_cache["ts"] = 0.0
            self.send_response(200); self.end_headers()
        elif self.path == "/api/test_alarm":
            if get_active_alarm().get("active"):
                stop_persistent_alarm()
            else:
                start_persistent_alarm(reason="Тестовый сигнал корабельной тревоги (нажмите «Отключить сигнал»)", prop_id=0, force=True)
            payload = json.dumps({"ok": True, "alarm": get_active_alarm()}).encode("utf-8")
            self.send_response(200); self.send_header("Content-Type", "application/json"); self.end_headers(); self.wfile.write(payload)
        elif self.path == "/api/stop_alarm":
            stop_persistent_alarm()
            payload = json.dumps({"ok": True, "alarm": get_active_alarm()}).encode("utf-8")
            self.send_response(200); self.send_header("Content-Type", "application/json"); self.end_headers(); self.wfile.write(payload)
        elif self.path == "/api/dao_tx":
            body = self.rfile.read(int(self.headers.get("Content-Length", "0"))).decode("utf-8")
            cfg = read_env()
            res = run_dao_helper("tx", cfg, {"TX_DATA": body})
            with open(LOG_FILE, "a", encoding="utf-8") as lf:
                if res.get("ok"):
                    lf.write(f"\n[DAO] Транзакция отправлена в Optimism: {res.get('txHash')}\n")
                else:
                    lf.write(f"\n[DAO-ERR] Ошибка транзакции DAO: {res.get('error')}\n")
            payload = json.dumps(res).encode("utf-8")
            self.send_response(200); self.send_header("Content-Type", "application/json"); self.end_headers(); self.wfile.write(payload)
        elif self.path == "/api/apply_update":
            try:
                out = subprocess.check_output(["git", "pull", "--ff-only"], cwd=str(BASE_DIR), stderr=subprocess.STDOUT, timeout=15).decode("utf-8", errors="replace").strip()
                with open(LOG_FILE, "a", encoding="utf-8") as lf:
                    lf.write(f"\n[UPDATE] Код обновлён из Git (oracle/config.env сохранён): {out}\n")
                res = {"ok": True, "output": out}
            except Exception as e:
                err = getattr(e, "output", b"").decode("utf-8", errors="replace") if hasattr(e, "output") else str(e)
                with open(LOG_FILE, "a", encoding="utf-8") as lf:
                    lf.write(f"\n[UPDATE-WARN] Не удалось обновить автоматически: {err}\n")
                res = {"ok": False, "error": err}
            payload = json.dumps(res).encode("utf-8")
            self.send_response(200); self.send_header("Content-Type", "application/json"); self.end_headers(); self.wfile.write(payload)

if __name__ == "__main__":
    http.server.ThreadingHTTPServer(("127.0.0.1", 8096), Handler).serve_forever()
