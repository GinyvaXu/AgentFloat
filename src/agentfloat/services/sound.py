# -*- coding: utf-8 -*-
"""长按蓄能音效（4.0.0）：代码合成 WAV，无需第三方库 / 外部素材

- 首次使用时在 ``%APPDATA%/AgentFloat/sounds/`` 生成 4 个 WAV（用户选定音色）：
  charge（1s 三角波 90→240Hz 渐强）、cancel（0.40s 正弦 120→300Hz）、
  launch（0.45s 523/659/784Hz 和弦）、quote（0.09s 600Hz pop）
- Windows 用 ``winsound.PlaySound`` 异步播放；停止用 ``SND_PURGE``
- 非 Windows 静默 no-op；所有异常只写 debug 日志，绝不影响启动
"""
import math
import os
import struct
import sys
import threading
import wave

from agentfloat.core.logging_setup import _log

SAMPLE_RATE = 44100
CHARGE_SECONDS = 1.0
CANCEL_SECONDS = 0.40
LAUNCH_SECONDS = 0.45

CHARGE_FILE = "charge.wav"
CANCEL_FILE = "cancel.wav"
LAUNCH_FILE = "launch.wav"
QUOTE_FILE = "quote.wav"

_MIN_BYTES = 1024
_SOUND_VERSION = "2"  # 音色版本：变化时强制重建 WAV
_LOCK = threading.Lock()


def sound_dir():
    """音效目录：%APPDATA%/AgentFloat/sounds（非 Windows 回退用户目录）"""
    base = os.environ.get("APPDATA") or os.path.expanduser("~")
    return os.path.join(base, "AgentFloat", "sounds")


def _is_windows():
    return sys.platform.startswith("win")


def _triangle(phase):
    """三角波：-1..1（相位单位 = 弧度）"""
    return (2.0 / math.pi) * math.asin(math.sin(phase))


def _write_wav(path, samples):
    """samples: -1..1 的浮点列表 → 16bit 单声道 WAV（标准库 wave）"""
    os.makedirs(os.path.dirname(path), exist_ok=True)
    frames = bytearray()
    for v in samples:
        frames += struct.pack("<h", int(max(-1.0, min(1.0, v)) * 32767))
    with wave.open(path, "wb") as f:
        f.setnchannels(1)
        f.setsampwidth(2)
        f.setframerate(SAMPLE_RATE)
        f.writeframes(bytes(frames))


def _sweep(seconds, f0, f1, gain, decay=0.0, harmonic=0.0):
    """频率线性扫频 + 可选指数衰减 / 二次谐波，返回浮点采样"""
    total = max(1, int(SAMPLE_RATE * seconds))
    out = []
    phase = 0.0
    for i in range(total):
        t = i / SAMPLE_RATE
        k = t / seconds
        freq = f0 + (f1 - f0) * k
        phase += 2.0 * math.pi * freq / SAMPLE_RATE
        env = 1.0
        if decay:
            env = math.exp(-decay * t)
        # 首尾 8ms 淡入淡出，避免爆音
        edge = min(1.0, t / 0.008, max(0.0, (seconds - t)) / 0.008)
        v = _triangle(phase)
        if harmonic:
            v += math.sin(2.0 * phase) * harmonic
        out.append(v * gain * env * edge)
    return out


def _make_charge():
    """1s 蓄能：90→240Hz 三角波，音量渐强"""
    total = int(SAMPLE_RATE * CHARGE_SECONDS)
    out = []
    phase = 0.0
    for i in range(total):
        t = i / SAMPLE_RATE
        k = t / CHARGE_SECONDS
        freq = 90.0 + (240.0 - 90.0) * k
        phase += 2.0 * math.pi * freq / SAMPLE_RATE
        env = 0.06 + 0.50 * (k ** 1.4)
        edge = min(1.0, t / 0.01, max(0.0, CHARGE_SECONDS - t) / 0.01)
        out.append(_triangle(phase) * env * edge)
    return out


def _make_cancel():
    """取消 = 液态：0.40s 正弦 120→300Hz，柔和上扬后收掉（用户选定）"""
    total = max(1, int(SAMPLE_RATE * CANCEL_SECONDS))
    out = []
    phase = 0.0
    for i in range(total):
        t = i / SAMPLE_RATE
        k = t / CANCEL_SECONDS
        freq = 120.0 + (300.0 - 120.0) * k
        phase += 2.0 * math.pi * freq / SAMPLE_RATE
        env = math.exp(-5.0 * t) * (0.18 + 0.30 * k)
        edge = min(1.0, t / 0.01, max(0.0, CANCEL_SECONDS - t) / 0.02)
        out.append(math.sin(phase) * env * edge)
    return out


def _make_launch():
    """启动 = OP-3 柔和和弦：523/659/784Hz 三个正弦错开 0/20/40ms，0.45s（用户选定）"""
    total = max(1, int(SAMPLE_RATE * LAUNCH_SECONDS))
    notes = ((523.26, 0.0, 0.34), (659.26, 0.02, 0.30), (783.99, 0.04, 0.26))
    out = []
    for i in range(total):
        t = i / SAMPLE_RATE
        v = 0.0
        for freq, delay, gain in notes:
            if t < delay:
                continue
            dt = t - delay
            env = math.exp(-4.5 * dt) * min(1.0, dt / 0.012)
            v += math.sin(2.0 * math.pi * freq * dt) * gain * env
        fade = max(0.0, (LAUNCH_SECONDS - t)) / 0.03
        out.append(v * min(1.0, fade))
    return out


def _make_quote():
    """0.09s 名言弹出：600Hz 短促 pop，快速衰减"""
    total = int(SAMPLE_RATE * 0.09)
    out = []
    phase = 0.0
    for i in range(total):
        t = i / SAMPLE_RATE
        phase += 2.0 * math.pi * 600.0 / SAMPLE_RATE
        env = math.exp(-28.0 * t) * 0.42
        out.append(math.sin(phase) * env)
    return out


def ensure_assets():
    """生成缺失/损坏的 WAV；返回 {name: path}。任何异常返回已存在部分。

    加锁：预热线程与首次播放可能同时触发，避免并发写同一个 WAV。
    """
    with _LOCK:
        return _ensure_assets_unlocked()


def _ensure_assets_unlocked():
    paths = {}
    try:
        d = sound_dir()
        os.makedirs(d, exist_ok=True)
        specs = (
            (CHARGE_FILE, _make_charge),
            (CANCEL_FILE, _make_cancel),
            (LAUNCH_FILE, _make_launch),
            (QUOTE_FILE, _make_quote),
        )
        ver_path = os.path.join(d, "version.txt")
        try:
            cur_ver = open(ver_path, "r", encoding="utf-8").read().strip()
        except OSError:
            cur_ver = ""
        if cur_ver != _SOUND_VERSION:
            for name, _m in specs:
                try:
                    os.remove(os.path.join(d, name))
                except OSError:
                    pass
            try:
                open(ver_path, "w", encoding="utf-8").write(_SOUND_VERSION)
            except OSError:
                pass
        for name, maker in specs:
            path = os.path.join(d, name)
            try:
                ok = os.path.getsize(path) > _MIN_BYTES
            except OSError:
                ok = False
            if not ok:
                _write_wav(path, maker())
                _log().debug("音效已生成: %s", path)
            paths[name] = path
    except Exception:  # noqa: BLE001
        _log().debug("音效资源生成失败", exc_info=True)
    return paths


def _play_file(name):
    if not _is_windows():
        return False
    try:
        import winsound
        path = ensure_assets().get(name)
        if not path or not os.path.isfile(path):
            return False
        winsound.PlaySound(path, winsound.SND_FILENAME | winsound.SND_ASYNC)
        return True
    except Exception:  # noqa: BLE001
        _log().debug("音效播放失败: %s", name, exc_info=True)
        return False


def play_charge():
    return _play_file(CHARGE_FILE)


def stop_charge():
    """停止当前进程正在播放的音效（SND_PURGE）"""
    if not _is_windows():
        return False
    try:
        import winsound
        winsound.PlaySound(None, winsound.SND_PURGE)
        return True
    except Exception:  # noqa: BLE001
        _log().debug("音效停止失败", exc_info=True)
        return False


def play_cancel():
    return _play_file(CANCEL_FILE)


def play_launch():
    return _play_file(LAUNCH_FILE)


def play_quote():
    return _play_file(QUOTE_FILE)
