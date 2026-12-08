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
                _current_proc.terminate()
                _current_proc.kill()
            except Exception:
                pass
            _current_proc = None
    for cmd in ("paplay", "pw-play", "aplay", "afplay"):
        try:
            subprocess.run(["pkill", "-f", f"{cmd}.*pkoin22_alarm"], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        except Exception:
            pass

def _build_ship_horn_wav(is_emergency: bool = True) -> str:
    sample_rate = 22050
    # Настоящий низкий корабельный ревун (тифон): основной бас ~138 Гц + обертоны 276/414/552 Гц
    # 3 отрывистых мощных гудка через чёткую паузу
    tones = (
        [(138.0, 0.42), (0.0, 0.24), (138.0, 0.42), (0.0, 0.24), (138.0, 0.58)]
        if is_emergency
        else [(523.25, 0.16), (659.25, 0.16), (783.99, 0.24)]
    )
    frames = bytearray()
    for freq, dur in tones:
        n_samples = int(sample_rate * dur)
        for i in range(n_samples):
            if freq <= 0.0:
                val = 0
            else:
                t = i / sample_rate
                # Плавный подхват давления воздуха на атаке и спаде
                attack = min(1.0, i / (sample_rate * 0.045))
                release = min(1.0, (n_samples - i) / (sample_rate * 0.06))
                env = attack * release
                if is_emergency:
                    # Лёгкий подъём высоты тона при наборе давления и богатый тембр медной мембраны
                    f_inst = freq * (1.0 - 0.03 * math.exp(-t * 18.0))
                    w = (
                        0.50 * math.sin(2.0 * math.pi * f_inst * t)
                        + 0.28 * math.sin(2.0 * math.pi * (f_inst * 2.0) * t)
                        + 0.14 * math.sin(2.0 * math.pi * (f_inst * 3.0) * t)
                        + 0.08 * math.sin(2.0 * math.pi * (f_inst * 4.0) * t)
                    )
                    # Мягкое насыщение (компрессия) для густого судового звука
                    w = math.tanh(w * 1.6)
                    val = int(28000 * env * w)
                else:
                    val = int(20000 * env * math.sin(2.0 * math.pi * freq * t))
            frames.extend(struct.pack("<h", val))

    fd, wav_path = tempfile.mkstemp(prefix="pkoin22_alarm_", suffix=".wav")
    os.close(fd)
    with wave.open(wav_path, "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(sample_rate)
        wf.writeframes(bytes(frames))
    return wav_path

def play_system_alarm(is_emergency: bool = True, force: bool = False):
    global _current_proc
    if not force and not is_alarm_sound_enabled():
        return
    try:
        sys_name = platform.system().lower()
        if sys_name == "windows":
            import winsound
            seq = [(140, 420), (140, 420), (140, 580)] if is_emergency else [(523, 160), (659, 160), (784, 240)]
            for freq, dur in seq:
                if is_emergency and not os.path.exists(ALARM_FLAG_PATH):
                    return
                winsound.Beep(freq, dur)
                time.sleep(0.22)
            return

        wav_path = _build_ship_horn_wav(is_emergency=is_emergency)
        env = dict(os.environ)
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
                            proc.terminate()
                            proc.kill()
                        except Exception:
                            pass
                        break
                    time.sleep(0.05)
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
        for _ in range(28):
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
            env.setdefault("XDG_RUNTIME_DIR", f"/run/user/{os.getuid()}")
            env.setdefault("DISPLAY", ":0")
            subprocess.Popen([
                "notify-send", "-u", "critical",
                "🚨 PKOIN22 BRIDGE — АВРАЛ / ТРЕВОГА",
                f"{reason}\nОткройте Пульт Оракула (http://localhost:8096), чтобы отключить сигнал."
            ], env=env, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    except Exception:
        pass

    global _alarm_thread
    with _alarm_lock:
        if _alarm_thread is None or not _alarm_thread.is_alive():
            _alarm_thread = threading.Thread(target=_persistent_alarm_loop, daemon=True)
            _alarm_thread.start()
