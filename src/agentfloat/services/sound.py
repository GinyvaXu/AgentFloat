# -*- coding: utf-8 -*-
"""长按蓄能音效（4.0.0）：代码合成 WAV，无需第三方库 / 外部素材

- 首次使用时在 ``%APPDATA%/AgentFloat/sounds/`` 生成 3 个 WAV：
  charge（1s 三角波 90→240Hz 渐强）、cancel（0.16s 420→180Hz）、
  launch（0.35s 420→1400Hz + 噪声 whoosh）
- Windows 用 ``winsound.PlaySound`` 异步播放；停止用 ``SND_PURGE``
- 非 Windows 静默 no-op；所有异常只写 debug 日志，绝不影响启动
"""
import math
import os
import random
import struct
import sys
import threading
import wave

from agentfloat.core.logging_setup import _log

SAMPLE_RATE = 44100
CHARGE_SECONDS = 1.0
CANCEL_SECONDS = 0.16
LAUNCH_SECONDS = 0.35

CHARGE_FILE = "charge.wav"
CANCEL_FILE = "cancel.wav"
LAUNCH_FILE = "launch.wav"
QUOTE_FILE = "quote.wav"

_MIN_BYTES = 1024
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
    """0.16s 取消：420→180Hz 下滑"""
    return _sweep(CANCEL_SECONDS, 420.0, 180.0, 0.38, decay=9.0)


def _make_launch():
    """0.35s 启动：420→1400Hz 上扬 + 噪声 whoosh"""
    total = int(SAMPLE_RATE * LAUNCH_SECONDS)
    tone = _sweep(LAUNCH_SECONDS, 420.0, 1400.0, 0.42, decay=2.0, harmonic=0.18)
    rng = random.Random(42)
    out = []
    for i in range(total):
        t = i / SAMPLE_RATE
        k = t / LAUNCH_SECONDS
        # whoosh：噪声随进度先强后弱，做简易低通（相邻采样滑动平均）
        noise = rng.uniform(-1.0, 1.0) * 0.30 * (1.0 - k) ** 2
        if out:
            noise = (noise + out[-1][1]) * 0.5
        out.append((tone[i] + noise, noise))
    return [v for v, _n in out]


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
