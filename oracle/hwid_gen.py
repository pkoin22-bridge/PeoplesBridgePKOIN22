import hashlib
import os
import subprocess
import uuid

def get_cpu_model() -> str:
    try:
        with open("/proc/cpuinfo", "r", encoding="utf-8") as f:
            for line in f:
                if "model name" in line:
                    return line.split(":", 1)[1].strip()
    except Exception:
        pass
    return "unknown_cpu"

def get_machine_id() -> str:
    for path in ("/etc/machine-id", "/var/lib/dbus/machine-id"):
        if os.path.exists(path):
            with open(path, "r", encoding="utf-8") as f:
                val = f.read().strip()
                if val:
                    return val
    return str(uuid.getnode())

def get_primary_mac() -> str:
    mac_int = uuid.getnode()
    return f"{mac_int:012x}"

def compute_hwid_hex() -> str:
    raw = f"{get_cpu_model()}||{get_machine_id()}||{get_primary_mac()}".encode("utf-8")
    digest = hashlib.sha256(raw).hexdigest()
    return "0x" + digest

if __name__ == "__main__":
    print(compute_hwid_hex())
