import math
import os
import platform
import shutil
import struct
import subprocess
import tempfile
import wave


def is_alarm_sound_enabled() -> bool:
    env_val = os.environ.get("ALARM_SOUND_ENABLED", "").strip().lower()
    if env_val in ("0", "false", "no", "off"):
        return False
    if env_val in ("1", "true", "yes", "on"):
        return True
    cfg_path = os.path.join(os.path.dirname(os.path.abspath(__file__)), "config.env")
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


def play_system_alarm(is_emergency: bool = True, force: bool = False):
    if not force and not is_alarm_sound_enabled():
        return
    try:
        sys_name = platform.system().lower()
        if sys_name == "windows":
            import winsound
            seq = [(880, 220), (620, 220), (880, 220), (620, 280)] if is_emergency else [(523, 160), (659, 160), (784, 240)]
            for freq, dur in seq:
                winsound.Beep(freq, dur)
            return

        sample_rate = 22050
        tones = [(880, 0.22), (620, 0.22), (880, 0.22), (620, 0.28)] if is_emergency else [(523.25, 0.16), (659.25, 0.16), (783.99, 0.24)]
        frames = bytearray()
        for freq, dur in tones:
            n_samples = int(sample_rate * dur)
            for i in range(n_samples):
                env = min(1.0, i / 400.0, (n_samples - i) / 400.0)
                val = int(22000 * env * math.sin(2.0 * math.pi * freq * i / sample_rate))
                frames.extend(struct.pack("<h", val))

        with tempfile.NamedTemporaryFile(suffix=".wav", delete=False) as tf:
            wav_path = tf.name
        with wave.open(wav_path, "wb") as wf:
            wf.setnchannels(1)
            wf.setsampwidth(2)
            wf.setframerate(sample_rate)
            wf.writeframes(bytes(frames))

        if shutil.which("notify-send"):
            subprocess.Popen([
                "notify-send", "-u", "critical",
                "🚨 PKOIN22 BRIDGE ALARM" if is_emergency else "▶ PKOIN22 BRIDGE RESUME",
                "Экстренное голосование Оракулов в сети Optimism!"
            ], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)

        for player in ("paplay", "pw-play", "aplay", "afplay"):
            if shutil.which(player):
                subprocess.Popen([player, wav_path], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
                return
        print("\a", end="", flush=True)
    except Exception:
        pass
