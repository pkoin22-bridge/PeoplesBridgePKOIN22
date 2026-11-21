import glob
import os

def find_bastyon_cookie(explicit_path: str = "") -> str:
    if explicit_path and os.path.exists(explicit_path):
        return explicit_path

    candidates = [
        os.path.expanduser("~/.pocketcoin/.cookie"),
        os.path.expanduser("~/.bastyon/.cookie"),
        "/var/lib/pocketcoin/.cookie",
        "/var/lib/bastyon/.cookie",
    ]
    candidates.extend(glob.glob("/run/media/*/*/*/.cookie"))
    candidates.extend(glob.glob("/media/*/*/*/.cookie"))

    for path in candidates:
        if os.path.exists(path):
            return path
    return ""
