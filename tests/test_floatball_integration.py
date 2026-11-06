# -*- coding: utf-8 -*-
"""浮球集成冒烟（offscreen）：交互全链路 + 渲染 + 弹簧缩放 + 退出动画

注意：本文件内测试共享一个 FloatingWidget 实例（module 级），
按文件内顺序执行；最后一项（退出）会结束 widget 生命周期。
"""
import time

import pytest
from PyQt5.QtCore import QEvent, QPointF, Qt
from PyQt5.QtGui import QMouseEvent


@pytest.fixture(scope="module")
def ball(qapp):
    import agentfloat.ui.floatball as fb
    orig = fb.save_config
    fb.save_config = lambda cfg: None          # 测试期间不落盘
    w = fb.FloatingWidget()
    # 隔离本机真实 config.json：用户把 quotes.on_click 设成了 false，
    # 会让「单击弹语录」的断言按老行为回退到启动 Agent（见 HANDOFF §2.1）。
    # 这里固定成默认值，只影响内存，不落盘。
    w.config.setdefault("quotes", {})["on_click"] = True
    w.config["quotes"].setdefault("enabled", True)
    w.move(500, 400)
    _pump(qapp, 0.3)
    yield w
    try:
        w.close()
    finally:
        fb.save_config = orig


def _pump(qapp, seconds=0.4):
    deadline = time.time() + seconds
    while time.time() < deadline:
        qapp.processEvents()
        time.sleep(0.02)


def _mev(kind, local, gx, gy):
    btn = Qt.LeftButton
    return QMouseEvent(kind, QPointF(*local), QPointF(gx, gy), btn, btn, Qt.NoModifier)


def test_interaction_flow(ball, qapp):
    w = ball
    launched = []
    w.launch_requested.connect(lambda: launched.append(1))
    gx, gy = w.pos().x() + 20, w.pos().y() + 20

    # v3.10.0：单击默认弹语录（不启动 Agent）
    w.mousePressEvent(_mev(QEvent.MouseButtonPress, (20, 20), gx, gy))
    assert w._interaction.state == "pressed"
    w.mouseReleaseEvent(_mev(QEvent.MouseButtonRelease, (20, 20), gx, gy))
    assert launched == [], "单击应弹语录而不是启动 Agent"
    assert w._quote_win is not None and w._quote_win.isVisible(), "语录浮窗应已显示"
    w._quote_win.close_window()

    # 关掉 on_click → 单击恢复为启动 Agent（老行为）
    w.config["quotes"]["on_click"] = False
    w.mousePressEvent(_mev(QEvent.MouseButtonPress, (20, 20), gx, gy))
    w.mouseReleaseEvent(_mev(QEvent.MouseButtonRelease, (20, 20), gx, gy))
    assert launched == [1], "关闭语录后单击应启动 Agent"
    w.config["quotes"]["on_click"] = True

    # PATCH 3.3.0：按住不动 → 环形进度 → 默认启动
    w.mousePressEvent(_mev(QEvent.MouseButtonPress, (20, 20), gx, gy))
    assert w._interaction.hold_progress(time.monotonic() + 0.5) > 0
    w._interaction._press_t = time.monotonic() - 10     # 模拟已按满
    w._on_hold_tick()
    assert launched == [1, 1]
    w.mouseReleaseEvent(_mev(QEvent.MouseButtonRelease, (20, 20), gx, gy))
    assert launched == [1, 1]                            # 已启动：松手不再触发点击

    # PATCH 3.3.0：按住外滑 → 轮盘（松手取消/执行）
    w.mousePressEvent(_mev(QEvent.MouseButtonPress, (20, 20), gx, gy))
    w.mouseMoveEvent(_mev(QEvent.MouseMove, (44, 44), gx + 24, gy + 24))
    _pump(qapp, 0.3)
    assert w._interaction.state == "wheel"
    assert w._radial_menu is not None and w._radial_menu.isVisible()
    w.mouseReleaseEvent(_mev(QEvent.MouseButtonRelease, (20, 20), gx, gy))  # 中心松手 = 取消
    assert launched == [1, 1]
    t_close = time.monotonic()
    # 菜单关闭冷却（用显式参考时刻，避免依赖关闭动画信号何时触发）
    assert w._interaction.hover_open_allowed(t_close + 0.1) is False
    _pump(qapp, 0.5)

    # PATCH 3.3.1：轮盘开启时，按住外滑始终是轮盘（移动浮窗由轮盘「移动浮窗」扇区提供）
    w.mousePressEvent(_mev(QEvent.MouseButtonPress, (20, 20), gx, gy))
    w.mouseMoveEvent(_mev(QEvent.MouseMove, (44, 44), gx + 24, gy + 24))
    assert w._interaction.state == "wheel"
    assert w._radial_menu is not None and w._radial_menu.isVisible()
    w.mouseReleaseEvent(_mev(QEvent.MouseButtonRelease, (20, 20), gx, gy))
    _pump(qapp, 0.3)

    # 关闭轮盘通道 → 回落为直接拖动浮窗（不弹菜单、不触发启动）
    w._interaction._wheel_enabled = False
    w.mousePressEvent(_mev(QEvent.MouseButtonPress, (20, 20), gx, gy))
    w.mouseMoveEvent(_mev(QEvent.MouseMove, (44, 44), gx + 24, gy + 24))
    assert w._interaction.state == "dragging" and w._drag_active is True
    assert w._radial_menu is None or not w._radial_menu.isVisible()
    w.mouseReleaseEvent(_mev(QEvent.MouseButtonRelease, (44, 44), gx + 24, gy + 24))
    assert launched == [1, 1]
    assert w._interaction.hover_open_allowed(time.monotonic()) is False  # 悬停不再唤出
    w._interaction._wheel_enabled = True

    # PATCH 3.3.1：悬停唤出已取消（贴边唤出后同样不展开）
    w._interaction.notify_reveal(time.monotonic())
    assert w._interaction.hover_open_allowed(time.monotonic() + 0.2) is False


def test_render_and_scale(ball, qapp):
    w = ball
    grab = w.grab()
    assert not grab.isNull() and grab.width() > 0, "paintEvent 应能渲染"
    assert w.width() > w.current_size, "窗口应含留白（P2 固定窗口）"

    w._animate_scale(1.05, None)
    _pump(qapp, 0.8)
    assert abs(w._visual_scale - 1.05) < 0.02
    w._animate_scale(1.0, None)
    _pump(qapp, 0.8)
    assert abs(w._visual_scale - 1.0) < 0.02


def test_apply_settings_merges_plain_keys(ball, qapp):
    """PATCH 3.1.1：check_updates / hide_delay_ms 等顶层键必须真正合并，

    否则保存收尾的 save_config(self.config) 会把它们写回旧值（改了存不住）。
    """
    w = ball
    new_cfg = dict(w.config)
    new_cfg["check_updates"] = not w.config.get("check_updates", True)
    new_cfg["hide_delay_ms"] = 1234
    new_cfg["auto_start"] = w.config.get("auto_start", False)   # 保持不变，避免真去创建快捷方式
    w.apply_settings(new_cfg, preview_only=False)
    assert w.config["check_updates"] == new_cfg["check_updates"]
    assert w.config["hide_delay_ms"] == 1234


def test_apply_settings_merges_progress_toggle(ball, qapp, tmp_path, monkeypatch):
    """P0：设置页「进度贴边条」开关写入后必须落盘，重启加载仍为 False。"""
    import copy
    import json
    import agentfloat.ui.floatball as fb
    from agentfloat.core import config as cfgmod

    saved = {}
    monkeypatch.setattr(fb, "save_config",
                        lambda cfg: saved.update(copy.deepcopy(cfg)))
    w = ball
    cfg = copy.deepcopy(w.config)
    cfg["progress"] = {"enabled": False}
    w.apply_settings(cfg, preview_only=False)
    assert w.config.get("progress", {}).get("enabled") is False
    assert saved.get("progress", {}).get("enabled") is False

    # save_config 实际收到的快照 → 重新加载
    path = tmp_path / "config.json"
    path.write_text(json.dumps(saved, ensure_ascii=False), encoding="utf-8")
    monkeypatch.setattr(cfgmod, "CONFIG_PATH", str(path))
    monkeypatch.setattr(cfgmod, "_OLD_CONFIG_PATH", str(tmp_path / "old.json"))
    loaded = cfgmod.load_config()
    assert loaded.get("progress", {}).get("enabled") is False


def test_onboarding_finish_respects_progress_disabled(ball, qapp, monkeypatch):
    """P1-A：设置里关掉贴边条后，引导结束不得把雷达重新拉起。"""
    import agentfloat.ui.floatball as fb

    monkeypatch.setattr(fb, "save_config", lambda cfg: None)
    calls = []

    class _Radar(object):
        def resume(self):
            calls.append("resume")

        def pause(self):
            calls.append("pause")

    w = ball
    w.progress_radar = _Radar()
    w.config["progress"] = {"enabled": False}
    w._on_onboarding_finished(False)
    assert calls == [], calls

    w.config["progress"] = {"enabled": True}
    w._on_onboarding_finished(False)
    assert calls == ["resume"], calls


def test_hold_ring_renders(ball, qapp):
    """PATCH 3.3.0：按住启动环形进度条应能正常出图"""
    w = ball
    w._hold_progress = 0.5
    grab = w.grab()
    assert not grab.isNull() and grab.width() > 0
    w._hold_progress = 0.0


def test_apply_settings_merges_hold_effects(ball, qapp):
    """4.0.0：hold_effects 子树必须合并（只改 sound 时 shake 保持原值）"""
    import copy
    w = ball
    cfg = copy.deepcopy(w.config)
    cfg["hold_effects"] = {"sound": False}
    w.apply_settings(cfg, preview_only=False)
    assert w.config["hold_effects"]["sound"] is False
    assert w.config["hold_effects"]["shake"] is True


def test_hold_shake_resets_position(ball, qapp, monkeypatch):
    """4.0.0：蓄能震动后松手/停止必须回到原始坐标，不能永久偏移"""
    import agentfloat.ui.floatball as fb
    monkeypatch.setattr(fb, "legacy_motion", lambda: False)
    w = ball
    w.config["hold_effects"] = {"sound": False, "shake": True}
    origin = w.pos()
    w._hold_progress = 0.8
    w._hold_shake_start()
    moved = False
    for _ in range(10):
        w._hold_shake_last = time.monotonic() - 0.016
        w._on_hold_shake_tick()
        if w.pos() != origin:
            moved = True
    assert moved, "蓄能期间窗口应产生抖动"
    w._hold_shake_stop()
    assert w.pos() == origin, "停止后应复位到原始坐标"
    assert w._hold_shake_base is None
    w._hold_progress = 0.0


def test_hold_shake_disabled_by_config(ball, qapp, monkeypatch):
    import agentfloat.ui.floatball as fb
    monkeypatch.setattr(fb, "legacy_motion", lambda: False)
    w = ball
    w.config["hold_effects"] = {"sound": True, "shake": False}
    origin = w.pos()
    w._hold_shake_start()
    assert w._hold_shake_base is None, "关闭震动后不应记录基准坐标"
    assert w.pos() == origin


def test_hold_shake_survives_first_frame(ball, qapp, monkeypatch):
    """4.0.0：进度平滑后的第一帧（p≈0.004）不得被误判为「已结束」而停掉震动"""
    import agentfloat.ui.floatball as fb
    monkeypatch.setattr(fb, "legacy_motion", lambda: False)
    w = ball
    w.config["hold_effects"] = {"sound": False, "shake": True}
    origin = w.pos()
    w._hold_progress = 0.004                # 蓄能刚开始时的真实平滑值
    w._hold_shake_start()
    w._on_hold_shake_tick()
    assert w._hold_shake_base is not None, "蓄能第一帧不得停止震动"
    w._hold_shake_stop()
    assert w.pos() == origin, "停止后必须复位"
    w._hold_progress = 0.0


def test_launch_burst_starts_shock(ball, qapp, monkeypatch):
    """4.0.0：满格爆发要启动白光冲击波（430ms）并弹一下 6%"""
    import agentfloat.ui.floatball as fb
    monkeypatch.setattr(fb, "legacy_motion", lambda: False)
    w = ball
    w._play_launch_burst()
    assert w._shock_start > 0, "满格应启动冲击波"
    w.grab()                                   # 冲击波绘制不得抛异常
    w._shock_start = 0.0
    w._shock_timer.stop()


def test_move_mode_enter_place_cancel(ball, qapp):
    """PATCH 3.3.1：轮盘「移动浮窗」→ 移动模式（放置/取消都应正确退出）"""
    w = ball
    origin = w.pos()
    w._enter_move_mode()
    assert w._move_mode is True
    w._exit_move_mode(place=False)                # 取消 → 回原位
    assert w._move_mode is False
    assert w.pos() == origin
    w._enter_move_mode()
    w._exit_move_mode(place=True)                 # 放置 → 保存（save_config 已 mock）
    assert w._move_mode is False


def test_quit_spring(ball, qapp):
    w = ball
    got = []
    w.quit_requested.connect(lambda: got.append(1))
    w._animate_quit()
    deadline = time.time() + 4
    while time.time() < deadline and not got:
        qapp.processEvents()
        time.sleep(0.02)
    assert got == [1], "退出弹簧动画应发出 quit_requested"
