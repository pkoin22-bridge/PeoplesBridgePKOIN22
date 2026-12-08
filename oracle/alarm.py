import json
import math
import os
import platform
import shutil
import struct
import subprocess
import tempfile
import threading
import time
import wave

ORACLE_DIR = os.path.dirname(os.path.abspath(__file__))
ALARM_FLAG_PATH = os.path.join(ORACLE_DIR, "alarm.active")
GENERAL_QUARTERS_WAV = os.path.join(ORACLE_DIR, "general_quarters_alarm.wav")
_alarm_thread = None
_alarm_lock = threading.Lock()
_current_proc = None

def is_alarm_sound_enabled() -> bool:
    env_val = os.environ.get("ALARM_SOUND_ENABLED", "").strip().lower()
    if env_val in ("0", "false", "no", "off"):
        return False
    if env_val in ("1", "true", "yes", "on"):
        return True
    cfg_path = os.path.join(ORACLE_DIR, "config.env")
    try:
        if os.path.exists(cfg_path):
            with open(cfg_path, "r", encoding="utf-8") as f:
                for line in f:
                    line = line.strip()
                    if line.startswith("ALARM_SOUND_ENABLED="):
                        val = line.split("=", 1)[1].strip().strip('"').strip("'").lower()
                        return val not in ("0", "false", "no", "off")
    except Exception:
        pass
    return True

def get_active_alarm() -> dict:
    try:
        if os.path.exists(ALARM_FLAG_PATH):
            with open(ALARM_FLAG_PATH, "r", encoding="utf-8") as f:
                data = json.load(f)
            data["active"] = True
            return data
    except Exception:
        if os.path.exists(ALARM_FLAG_PATH):
            return {"active": True, "reason": "Экстренная тревога Оракула"}
    return {"active": False}

def stop_persistent_alarm():
    global _current_proc
    try:
        if os.path.exists(ALARM_FLAG_PATH):
            os.remove(ALARM_FLAG_PATH)
    except Exception:
        pass
    with _alarm_lock:
        if _current_proc is not None:
            try:
                _current_proc.kill()
            except Exception:
                pass
            _current_proc = None
    for pat in ("general_quarters_alarm.wav", "pkoin22_alarm"):
        try:
            subprocess.run(["pkill", "-9", "-f", pat], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        except Exception:
            pass

def _build_fallback_wav() -> str:
    sr = 48000
    frames = bytearray(b"\x00\x00" * int(sr * 0.65))
    for p in range(3):
        n = int(sr * 0.30)
        for i in range(n):
            t = i / sr
            env = min(1.0, i / 400.0, (n - i) / 400.0)
            raw = math.tanh(2.2 * sum((1.0 / k) * math.sin(2 * math.pi * 340.0 * k * t) for k in range(1, 7)))
            frames.extend(struct.pack("<h", int(26000 * env * raw)))
        if p < 2:
            frames.extend(b"\x00\x00" * int(sr * 0.22))
    fd, wav_path = tempfile.mkstemp(prefix="pkoin22_alarm_", suffix=".wav")
    os.close(fd)
    with wave.open(wav_path, "wb") as wf:
        wf.setnchannels(1); wf.setsampwidth(2); wf.setframerate(sr)
        wf.writeframes(bytes(frames))
    return wav_path

def play_system_alarm(is_emergency: bool = True, force: bool = False):
    global _current_proc
    if not force and not is_alarm_sound_enabled():
        return
    try:
        if platform.system().lower() == "windows":
            import winsound
            if os.path.exists(GENERAL_QUARTERS_WAV):
                winsound.PlaySound(GENERAL_QUARTERS_WAV, winsound.SND_FILENAME)
            else:
                for _ in range(3):
                    winsound.Beep(340, 300)
                    time.sleep(0.22)
            return

        use_custom = os.path.exists(GENERAL_QUARTERS_WAV) and os.path.getsize(GENERAL_QUARTERS_WAV) > 1000
        wav_path = GENERAL_QUARTERS_WAV if use_custom else _build_fallback_wav()

        env = dict(os.environ)
        if hasattr(os, "getuid"):
            env.setdefault("XDG_RUNTIME_DIR", f"/run/user/{os.getuid()}")
        env.setdefault("DISPLAY", ":0")

        for player in ("paplay", "pw-play", "aplay", "afplay"):
            if shutil.which(player):
                proc = subprocess.Popen([player, wav_path], env=env, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
                with _alarm_lock:
                    _current_proc = proc
                while proc.poll() is None:
                    if is_emergency and not os.path.exists(ALARM_FLAG_PATH):
                        try:
                            proc.kill()
                        except Exception:
                            pass
                        break
                    time.sleep(0.04)
                if not use_custom:
                    try:
                        os.remove(wav_path)
                    except Exception:
                        pass
                return
        print("\a", end="", flush=True)
    except Exception:
        pass

def _persistent_alarm_loop():
    while os.path.exists(ALARM_FLAG_PATH):
        info = get_active_alarm()
        force = bool(info.get("force", False))
        play_system_alarm(is_emergency=True, force=force)
        for _ in range(14):
            if not os.path.exists(ALARM_FLAG_PATH):
                return
            time.sleep(0.1)

def start_persistent_alarm(reason: str = "Экстренная тревога моста", prop_id: int = 0, force: bool = False):
    if not force and not is_alarm_sound_enabled():
        return
    try:
        with open(ALARM_FLAG_PATH, "w", encoding="utf-8") as f:
            json.dump({"reason": reason, "propId": prop_id, "force": force, "startedAt": int(time.time())}, f)
    except Exception:
        pass

    try:
        if shutil.which("notify-send"):
            env = dict(os.environ)
            if hasattr(os, "getuid"):
                env.setdefault("XDG_RUNTIME_DIR", f"/run/user/{os.getuid()}")
            env.setdefault("DISPLAY", ":0")
            subprocess.Popen([
                "notify-send", "-u", "critical",
                "🚨 PKOIN22 BRIDGE — ТРЕВОГА ОРАКУЛОВ",
                f"{reason}\nОткройте Пульт Оракула (http://localhost:8096), чтобы отключить сигнал."
            ], env=env, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    except Exception:
        pass

    global _alarm_thread
    with _alarm_lock:
        if _alarm_thread is None or not _alarm_thread.is_alive():
            _alarm_thread = threading.Thread(target=_persistent_alarm_loop, daemon=True)
            _alarm_thread.start()
