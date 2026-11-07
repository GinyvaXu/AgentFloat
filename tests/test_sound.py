# -*- coding: utf-8 -*-
"""长按蓄能音效（4.0.0）：WAV 资源生成与格式校验"""
import os

from agentfloat.services import sound


def test_ensure_assets_generates_all_wavs(tmp_path, monkeypatch):
    monkeypatch.setenv("APPDATA", str(tmp_path))
    paths = sound.ensure_assets()
    assert set(paths) == {sound.CHARGE_FILE, sound.CANCEL_FILE, sound.LAUNCH_FILE, sound.QUOTE_FILE}
    for name, path in paths.items():
        assert os.path.isfile(path), name
        assert os.path.getsize(path) > 1024, "%s 应大于 1KB" % name
        with open(path, "rb") as f:
            assert f.read(4) == b"RIFF", "%s 应是合法 WAV" % name
        assert os.path.dirname(path) == os.path.join(str(tmp_path), "AgentFloat", "sounds")


def test_ensure_assets_is_idempotent(tmp_path, monkeypatch):
    monkeypatch.setenv("APPDATA", str(tmp_path))
    first = sound.ensure_assets()
    mtimes = {k: os.path.getmtime(v) for k, v in first.items()}
    second = sound.ensure_assets()
    assert first == second
    assert all(os.path.getmtime(second[k]) == mtimes[k] for k in mtimes), "已存在时不应重写"
