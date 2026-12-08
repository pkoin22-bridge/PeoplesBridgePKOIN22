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
                _current_proc.kill()
            except Exception:
                pass
            _current_proc = None
    for cmd in ("paplay", "pw-play", "aplay", "afplay"):
        try:
            subprocess.run(["pkill", "-9", "-f", f"{cmd}.*pkoin22_alarm"], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        except Exception:
            pass

def _build_red_alert_wav(is_emergency: bool = True) -> str:
    sample_rate = 22050
    frames = bytearray()
    if not is_emergency:
        for freq, dur in [(523.25, 0.14), (659.25, 0.14), (783.99, 0.22)]:
            n = int(sample_rate * dur)
            for i in range(n):
                env = min(1.0, i / 200.0, (n - i) / 200.0)
                val = int(18000 * env * math.sin(2.0 * math.pi * freq * (i / sample_rate)))
                frames.extend(struct.pack("<h", val))
    else:
        # Классический флотский / бункерный клаксон погружения "AHOOGA" (подлодки, суда, бункеры):
        # Хриплая электромеханическая мембрана (~215 Гц с резкими гармониками) + характерный подъём и сброс "А-УУУ-га!"
        for pulse in range(2):
            dur = 0.54
            n = int(sample_rate * dur)
            phase = 0.0
            for i in range(n):
                p = i / float(n)
                env = min(1.0, i / (sample_rate * 0.015)) * min(1.0, (n - i) / (sample_rate * 0.03))
                # Контур высоты тона "А-УУУ-га": быстрый разгон мотора вверх (0..18%), плато (18..78%), резкий спад (78..100%)
                if p < 0.18:
                    freq = 165.0 + 65.0 * (p / 0.18)
                elif p < 0.78:
                    freq = 230.0 - 8.0 * ((p - 0.18) / 0.60)
                else:
                    freq = 222.0 - 72.0 * (((p - 0.78) / 0.22) ** 1.3)

                phase += 2.0 * math.pi * freq / sample_rate
                # Жёсткий хриплый тембр мембраны клаксона (нечётные и чётные гармоники + жёсткое насыщение)
                horn = (
                    1.00 * math.sin(phase)
                    + 0.75 * math.sin(2.0 * phase)
                    + 0.65 * math.sin(3.0 * phase)
                    + 0.50 * math.sin(4.0 * phase)
                    + 0.35 * math.sin(5.0 * phase)
                    + 0.25 * math.sin(6.0 * phase)
                )
                clipped = math.tanh(horn * 1.9)
                val = int(26000 * env * clipped)
                frames.extend(struct.pack("<h", val))
            if pulse == 0:
                frames.extend(b"\x00\x00" * int(sample_rate * 0.20))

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
        if platform.system().lower() == "windows":
            import winsound
            for f in (800, 680, 560, 440, 360):
                if is_emergency and not os.path.exists(ALARM_FLAG_PATH):
                    return
                winsound.Beep(f, 90)
            return

        wav_path = _build_red_alert_wav(is_emergency=is_emergency)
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
                            proc.kill()
                        except Exception:
                            pass
                        break
                    time.sleep(0.03)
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
        for _ in range(12):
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

    global _alarm_thread
    with _alarm_lock:
        if _alarm_thread is None or not _alarm_thread.is_alive():
            _alarm_thread = threading.Thread(target=_persistent_alarm_loop, daemon=True)
            _alarm_thread.start()
