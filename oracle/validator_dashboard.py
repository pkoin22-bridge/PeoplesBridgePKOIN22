import urllib.request
import http.server, json, os, subprocess
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent.parent
ORACLE_DIR = BASE_DIR / "oracle"
VENV_PY = ORACLE_DIR / "venv" / "bin" / "python"
RUN_SCRIPT = ORACLE_DIR / "run_oracle.py"
ENV_FILE = ORACLE_DIR / "config.env"
LOG_FILE = ORACLE_DIR / "oracle.log"
ICON_FILE = BASE_DIR / "frontend" / "b_icon.png"
oracle_proc = None

def read_env():
    cfg = {}
    if ENV_FILE.exists():
        for line in ENV_FILE.read_text(encoding="utf-8").splitlines():
            line = line.strip()
            if line and not line.startswith("#") and "=" in line:
                k, v = line.split("=", 1)
                cfg[k.strip()] = v.strip()
    return cfg

def build_args(dry_run=False):
    cfg = read_env()
    py_bin = str(VENV_PY) if VENV_PY.exists() else "python3"
    cmd = [py_bin, "-u", str(RUN_SCRIPT), "--bastyon-url", cfg.get("BASTYON_RPC_URL", "http://127.0.0.1:37071"), "--lock-address", cfg.get("BRIDGE_LOCK_ADDRESS", "ZBridgeLockAddressPlaceholder111111"), "--op-url", cfg.get("OP_RPC_URL", "https://optimism.io"), "--bridge-address", cfg.get("BRIDGE_CONTRACT_ADDRESS", "0x456B0A1596874aE12e9a7DB93CF44BFE7403bf2b")]
    for env_k, flag in (("BASTYON_COOKIE_PATH", "--cookie-path"), ("BASTYON_RPC_USER", "--bastyon-user"), ("BASTYON_RPC_PASS", "--bastyon-pass"), ("BRIDGE_REDEEM_SCRIPT", "--redeem-script"), ("ORACLE_BASTYON_WIF", "--bastyon-wif"), ("ORACLE_EVM_PRIVATE_KEY", "--priv-key")):
        if cfg.get(env_k):
            cmd += [flag, cfg[env_k]]
    if dry_run:
        cmd.append("--dry-run")
    return cmd

def is_running():
    return oracle_proc is not None and oracle_proc.poll() is None

def get_node_addr(cfg):
    pk = cfg.get("ORACLE_EVM_PRIVATE_KEY", "").strip()
    if not pk:
        return ""
    try:
        py_bin = str(VENV_PY) if VENV_PY.exists() else "python3"
        code = "import os; from eth_account import Account; print(Account.from_key(os.environ.get('PK_TMP')).address)"
        return subprocess.check_output([py_bin, "-c", code], env=dict(os.environ, PK_TMP=pk), stderr=subprocess.DEVNULL).decode().strip()
    except Exception:
        return ""

def check_node_active(rpc_url, bridge_addr, node_addr):
    if not (rpc_url and bridge_addr and node_addr): return None
    try:
        call_data = "0x189a5a17" + node_addr[2:].lower().rjust(64, "0")
        payload = json.dumps({"jsonrpc":"2.0","id":1,"method":"eth_call","params":[{"to":bridge_addr,"data":call_data},"latest"]}).encode()
        req = urllib.request.Request(rpc_url, data=payload, headers={"Content-Type":"application/json","User-Agent":"Mozilla/5.0"})
        with urllib.request.urlopen(req, timeout=4) as r:
            res = json.loads(r.read().decode()).get("result", "")
            clean = res[2:] if res.startswith("0x") else res
            for i in range(0, len(clean) - 63, 64):
                if int(clean[i:i+64], 16) == 1: return True
            return False
    except Exception:
        return None

import base64
from auto_discover import find_bastyon_cookie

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
        with urllib.request.urlopen(req, timeout=3) as r:
            res = json.loads(r.read().decode()).get("result")
            if isinstance(res, str) and res.startswith("0x"): return int(res, 16)
            if isinstance(res, int): return res
    except Exception:
        pass
    return None

def get_quorum_stats(rpc_url, bridge_addr):
    if not (rpc_url and bridge_addr): return None
    try:
        # currentActiveCount() -> selector 0x62d2ded1
        payload = json.dumps({"jsonrpc":"2.0","id":1,"method":"eth_call","params":[{"to":bridge_addr,"data":"0x62d2ded1"},"latest"]}).encode()
        req = urllib.request.Request(rpc_url, data=payload, headers={"Content-Type":"application/json","User-Agent":"Mozilla/5.0"})
        with urllib.request.urlopen(req, timeout=4) as r:
            res = json.loads(r.read().decode()).get("result", "")
            if res and res != "0x":
                active = int(res, 16)
                needed = max(22, min(55, (active * 22) // 100))
                return {"active": active, "required": needed, "reached": active >= needed}
    except Exception:
        pass
    return None

class Handler(http.server.BaseHTTPRequestHandler):
    def log_message(self, fmt, *args): pass
    def do_GET(self):
        if self.path == "/icon.png" and ICON_FILE.exists():
            self.send_response(200); self.send_header("Content-Type", "image/png"); self.end_headers(); self.wfile.write(ICON_FILE.read_bytes())
        elif self.path == "/api/status":
            cfg = read_env()
            lines = LOG_FILE.read_text(encoding="utf-8", errors="replace").splitlines() if LOG_FILE.exists() else []
            payload = json.dumps({"running": is_running(), "node_addr": get_node_addr(cfg), "bastyon_tip": rpc_block_height(cfg.get("BASTYON_RPC_URL","http://127.0.0.1:37071"), "getblockcount", cfg.get("BASTYON_COOKIE_PATH","")), "op_tip": rpc_block_height(cfg.get("OP_RPC_URL",""), "eth_blockNumber"), "quorum": get_quorum_stats(cfg.get("OP_RPC_URL",""), cfg.get("BRIDGE_CONTRACT_ADDRESS","")), "node_active": check_node_active(cfg.get("OP_RPC_URL",""), cfg.get("BRIDGE_CONTRACT_ADDRESS",""), get_node_addr(cfg)), "bridge_addr": cfg.get("BRIDGE_CONTRACT_ADDRESS", ""), "op_rpc": cfg.get("OP_RPC_URL", ""), "log": "\n".join(lines[-120:]) or "Журнал пуст. Нажмите «Запустить Оракул» или «Dry-Run тест»."}).encode("utf-8")
            self.send_response(200); self.send_header("Content-Type", "application/json"); self.end_headers(); self.wfile.write(payload)
        elif self.path == "/api/config":
            txt = ENV_FILE.read_text(encoding="utf-8") if ENV_FILE.exists() else ""
            self.send_response(200); self.send_header("Content-Type", "text/plain; charset=utf-8"); self.end_headers(); self.wfile.write(txt.encode("utf-8"))
        else:
            html_file = ORACLE_DIR / "dashboard.html"
            self.send_response(200); self.send_header("Content-Type", "text/html; charset=utf-8"); self.end_headers(); self.wfile.write(html_file.read_bytes())
    def do_POST(self):
        global oracle_proc
        if self.path == "/api/start":
            if not is_running():
                lf = open(LOG_FILE, "a", encoding="utf-8"); lf.write("\n--- Запуск демона Оракула PKOIN22 ---\n"); lf.flush()
                oracle_proc = subprocess.Popen(build_args(False), cwd=str(ORACLE_DIR), stdout=lf, stderr=subprocess.STDOUT)
            self.send_response(200); self.end_headers()
        elif self.path == "/api/stop":
            if is_running():
                oracle_proc.terminate()
                try: oracle_proc.wait(timeout=1.5)
                except Exception: oracle_proc.kill()
                with open(LOG_FILE, "a", encoding="utf-8") as lf: lf.write("--- Оракул остановлен оператором ---\n")
            self.send_response(200); self.end_headers()
        elif self.path == "/api/dry":
            lf = open(LOG_FILE, "a", encoding="utf-8")
            subprocess.Popen(build_args(True), cwd=str(ORACLE_DIR), stdout=lf, stderr=subprocess.STDOUT)
            self.send_response(200); self.end_headers()
        elif self.path == "/api/clear_log":
            LOG_FILE.write_text("", encoding="utf-8"); self.send_response(200); self.end_headers()
        elif self.path == "/api/config":
            body = self.rfile.read(int(self.headers.get("Content-Length", "0"))).decode("utf-8")
            ENV_FILE.write_text(body, encoding="utf-8"); os.chmod(ENV_FILE, 0o600); self.send_response(200); self.end_headers()

if __name__ == "__main__":
    http.server.ThreadingHTTPServer(("127.0.0.1", 8096), Handler).serve_forever()
