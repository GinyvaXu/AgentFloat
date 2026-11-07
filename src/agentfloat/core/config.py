# -*- coding: utf-8 -*-
"""AgentFloat — 配置加载/保存（含损坏自愈、旧配置迁移、默认值）

PATCH 3.1.0（配置安全）：
- 保存改为**原子写入**（同目录临时文件 + os.replace）：读取方永远看到完整文件；
- 读取失败自动重试（防读到正在写入的文件）；
- 只有「文件不存在」才算首次启动；解析失败只备份、**绝不覆盖**原文件，
  避免"保存与读取并发 → 误判损坏 → 用户配置被清空"（v3.0.x 真实事故）；
- 进程内读写加锁，串行化 Web 线程与 Qt 线程。
"""
import copy
import json
import os
import shutil
import threading
import time

from agentfloat.core.logging_setup import _log
from agentfloat.core.paths import CONFIG_PATH, _OLD_CONFIG_PATH
from agentfloat.core.registry import (
    DEFAULT_RADIAL_MENU, DEFAULT_SKILLS, default_agents,
)
from agentfloat.core.theme import DEFAULT_SIZE
from agentfloat.services.api_monitor.config import (
    DEFAULTS as API_MONITOR_DEFAULTS,
)
from agentfloat.services.llm import DEFAULTS as LLM_DEFAULTS
from agentfloat.services.news.fetcher import DEFAULT_NEWS as _NEWS_DEFAULTS
from agentfloat.services.water.reminder import DEFAULT_WATER

_LOCK = threading.RLock()          # 同进程读写串行化（Web 线程 / Qt 线程）
_READ_RETRIES = 3                  # 读取失败重试次数（防写读并发）
_READ_RETRY_DELAY = 0.06           # 重试间隔（秒）


def _read_json(path):
    """读取 JSON 文件；失败时短暂重试。返回 (data|None, error|"missing"|None)"""
    last_err = None
    for _attempt in range(_READ_RETRIES):
        try:
            with open(path, "r", encoding="utf-8") as f:
                return json.load(f), None
        except FileNotFoundError:
            return None, "missing"
        except (json.JSONDecodeError, OSError, UnicodeDecodeError) as e:
            last_err = e
            time.sleep(_READ_RETRY_DELAY)
    return None, last_err



def _default_api_monitor():
    """内置默认 API 监控配置（PATCH 3.5.3：不再预置示例占位端点，避免「My API」永远失败造成困扰）"""
    cfg = copy.deepcopy(API_MONITOR_DEFAULTS)
    cfg.setdefault("endpoints", [])
    return cfg

def load_config():
    defaults = {
        "window_x": -1, "window_y": -1,
        "auto_start": False,
        "launch_mode": "normal",
        "widget_size": DEFAULT_SIZE,
        "opacity": 0.88,
        "working_directory": "",
        "snap_enabled": True,
        # v3.13.0：动效开关（legacy=True → 用原始动效实现；reduced=None → 跟随系统）
        "motion": {"legacy": False, "reduced": None},
        "snap_edge": "right",
        "snap_hidden": True,
        "hide_delay_ms": 800,
        "cleanup_on_quit": False,
        "check_updates": True,
        "theme": "light",
        "agents": default_agents(),
        "radial_menu": copy.deepcopy(DEFAULT_RADIAL_MENU),
        # 4.0.0：长按蓄能音效 / 浮窗震动开关
        "hold_effects": {"sound": True, "shake": True, "quote": True},
        "skills": copy.deepcopy(DEFAULT_SKILLS),
        "api_monitor": _default_api_monitor(),
        # v3.28：统一 AI 模型接入（供应商 / 当前供应商 / 余额与 Token 统计）
        "llm": copy.deepcopy(LLM_DEFAULTS),
        "services": {"ai_first_run_done": False, "last_run": ""},
        "news": copy.deepcopy(_NEWS_DEFAULTS),
        "water": copy.deepcopy(DEFAULT_WATER),
        # PATCH 3.5.0：Agent 进程面板（悬停浮球弹出）
        "process_panel": {"enabled": True, "hover_delay_ms": 250, "opacity": 1.0, "scale": 1.0},
        # v3.6.2：启动动画（屏幕中心光晕 + 圆环 + 放大浮球 → 飞向落点）
        "intro": {"enabled": True, "sound": True, "volume": 0.6, "greeting": ""},
        # 4.0：D 线进度贴边条（L0 雷达 / L1 快面板）
        "progress": {"enabled": True},
        # v3.9.0：新用户引导（首次运行自动播放；右键「使用教程」可重播）
        "onboarding_done": False,
        "onboarding_version": 0,
        # v3.10.0：语录浮窗（单击浮球弹出随机语录/建议）
        "quotes": {
            "enabled": True,
            "on_click": True,      # 单击浮球显示语录；关闭则单击仍启动 Agent
            "categories": ["nietzsche", "philosophy", "code", "anime", "tips"],
            "auto_close_s": 8,
            "opacity": 0.95,
            "font_size": 15,
        },
    }
    loaded = {}
    parse_error = False

    # 尝试从当前配置路径加载
    config_sources = [CONFIG_PATH]
    # 如果旧路径存在且不同于新路径，也尝试加载并迁移
    if os.path.exists(_OLD_CONFIG_PATH) and os.path.abspath(_OLD_CONFIG_PATH) != os.path.abspath(CONFIG_PATH):
        config_sources.insert(0, _OLD_CONFIG_PATH)

    with _LOCK:
        for src in config_sources:
            data, err = _read_json(src)
            if data is not None:
                loaded.update(data)
                _log().debug("配置加载自: %s", os.path.basename(src))
            elif err != "missing":
                parse_error = True
                _log().warning("配置解析失败: %s", os.path.basename(src))

    defaults.update(loaded)

    # ── 内置 Agent 迁移：新版本新增的内置预设自动追加（不覆盖用户已有自定义）──
    _def_agents = default_agents()
    _agents_cfg = defaults.get("agents")
    _migrated = False
    if isinstance(_agents_cfg, list):
        _have_ids = {str(a.get("id")) for a in _agents_cfg if isinstance(a, dict)}
        for _a in _def_agents:
            if _a.get("builtin") and _a.get("id") not in _have_ids:
                _agents_cfg.append(_a)
                _migrated = True
        # 旧配置补全 launcher 字段（terminal/web）
        for _a in _agents_cfg:
            if isinstance(_a, dict) and not _a.get("launcher"):
                _a["launcher"] = "terminal"
                _migrated = True
    else:
        defaults["agents"] = _def_agents
        _migrated = True

    # ── AI 日报 B 线：为旧配置补齐新增字段（不覆盖用户已有 sources / 设置）──
    _news_cfg = defaults.get("news")
    if isinstance(_news_cfg, dict):
        for _k, _v in _NEWS_DEFAULTS.items():
            if _k not in _news_cfg:
                _news_cfg[_k] = copy.deepcopy(_v)
                _migrated = True
    else:
        defaults["news"] = copy.deepcopy(_NEWS_DEFAULTS)
        _migrated = True

    # ── 环绕菜单手感迁移（PATCH 3.2.0）：旧默认时延 → 灵敏档 + 按住选环 ──
    _rm = defaults.get("radial_menu")
    if isinstance(_rm, dict):
        try:
            if int(_rm.get("hover_delay_ms") or 0) == 400:       # 旧默认 → 新默认
                _rm["hover_delay_ms"] = 180
                _migrated = True
            if int(_rm.get("long_press_delay_ms") or 0) == 500:
                _rm["long_press_delay_ms"] = 300
                _migrated = True
        except (TypeError, ValueError):
            _rm["hover_delay_ms"] = 180
            _rm["long_press_delay_ms"] = 300
            _migrated = True
        if "hold_select" not in _rm:
            _rm["hold_select"] = True
            _migrated = True
        # PATCH 3.3.0：按住启动 / 轮盘 / 移动延迟（缺省补齐，不覆盖用户自定义）
        for _k, _v in (("hold_launch_ms", 1000), ("move_delay_ms", 350), ("wheel_enabled", True)):
            if _k not in _rm:
                _rm[_k] = _v
                _migrated = True
        # 4.0.0：旧默认 2s → 1s（只迁移旧默认值，用户改过的其它值不动）
        if _rm.get("hold_launch_ms") == 2000:
            _rm["hold_launch_ms"] = 1000
            _migrated = True

    # 4.0.0：长按蓄能音效 / 震动开关（旧配置补齐）
    _he = defaults.get("hold_effects")
    if not isinstance(_he, dict):
        defaults["hold_effects"] = {"sound": True, "shake": True, "quote": True}
        _migrated = True
    else:
        for _k in ("sound", "shake"):
            if _k not in _he:
                _he[_k] = True
                _migrated = True

    # PATCH 3.5.1：进程面板配置补齐；PATCH 3.5.4/3.6.1：不透明度与大小
    if not isinstance(defaults.get("process_panel"), dict):
        defaults["process_panel"] = {"enabled": True, "hover_delay_ms": 250, "opacity": 1.0, "scale": 1.0}
        _migrated = True
    else:
        defaults["process_panel"].setdefault("enabled", True)
        defaults["process_panel"].setdefault("hover_delay_ms", 250)
        defaults["process_panel"].setdefault("opacity", 1.0)
        defaults["process_panel"].setdefault("scale", 1.0)

    # v3.6.2：启动动画配置补齐
    if not isinstance(defaults.get("intro"), dict):
        defaults["intro"] = {"enabled": True, "sound": True, "volume": 0.6, "greeting": ""}
        _migrated = True
    else:
        defaults["intro"].setdefault("enabled", True)
        defaults["intro"].setdefault("sound", True)
        defaults["intro"].setdefault("volume", 0.6)
        defaults["intro"].setdefault("greeting", "")

    # PATCH 3.5.1：退出 AgentFloat 不再结束 Agent 进程（历史配置统一关闭，可在设置中重新开启）
    if defaults.get("cleanup_on_quit"):
        defaults["cleanup_on_quit"] = False
        _migrated = True

    # PATCH 3.5.1：余额显示框（位置 / 拖动偏移 / 模块化行）；PATCH 3.5.4：大小 / 不透明度
    _am_cfg = defaults.get("api_monitor")
    if isinstance(_am_cfg, dict):
        for _k, _v in (("badge_position", "top"), ("badge_dx", 0),
                       ("badge_dy", 0), ("badge_rows", []),
                       ("badge_scale", 1.0), ("badge_opacity", 0.88)):
            if _k not in _am_cfg:
                _am_cfg[_k] = _v
                _migrated = True
        # PATCH 3.5.3：端点清理——移除示例占位端点（api.example.com）+ 同名同 URL 去重
        _eps = _am_cfg.get("endpoints")
        if isinstance(_eps, list):
            _cleaned = []
            _seen = set()
            for _ep in _eps:
                if not isinstance(_ep, dict):
                    _migrated = True
                    continue
                _url = str(_ep.get("url") or "").strip()
                _name = str(_ep.get("name") or "").strip()
                if "api.example.com" in _url and _name in ("My API", "", "未命名端点"):
                    _log().info("配置迁移：移除示例占位端点 [%s]", _name or "未命名")
                    _migrated = True
                    continue
                _key = (_name, _url)
                if _key in _seen:
                    _log().info("配置迁移：移除重复端点 [%s] %s", _name, _url)
                    _migrated = True
                    continue
                _seen.add(_key)
                _cleaned.append(_ep)
            if len(_cleaned) != len(_eps):
                _am_cfg["endpoints"] = _cleaned
                _migrated = True

    # v3.28：统一 AI 接入配置（旧配置缺 llm 时补齐；可从现有 API 端点复用供应商）
    try:
        from agentfloat.services.llm import normalize_config as _normalize_llm
        _llm_cfg, _llm_changed = _normalize_llm(defaults)
        if _llm_changed:
            _migrated = True
            _log().info("配置迁移：AI 接入供应商 %d 个（active=%s）",
                        len(_llm_cfg.get("providers") or []), _llm_cfg.get("active") or "无")
    except Exception as _llm_exc:  # noqa: BLE001
        _log().warning("AI 接入配置迁移失败（保留原值）：%s", _llm_exc)

    if _migrated and (loaded or not parse_error):
        save_config(defaults)
        _log().info("配置迁移完成：内置 Agent %d 个 / 菜单时延 %s+%sms（hold_select=%s）",
                    len(defaults["agents"]), (defaults.get("radial_menu") or {}).get("hover_delay_ms"),
                    (defaults.get("radial_menu") or {}).get("long_press_delay_ms"),
                    (defaults.get("radial_menu") or {}).get("hold_select"))

    # ── 值校验：防止损坏的配置导致不可恢复状态 ──
    defaults["widget_size"] = max(30, min(200, int(defaults.get("widget_size", DEFAULT_SIZE))))
    defaults["opacity"] = max(0.1, min(1.0, float(defaults.get("opacity", 0.88))))
    defaults["launch_mode"] = defaults["launch_mode"] if defaults["launch_mode"] in ("normal", "skip_permissions") else "normal"
    defaults["theme"] = defaults["theme"] if defaults.get("theme") in ("light", "dark") else "light"

    # 无有效数据时：区分「首次启动（文件缺失）」与「解析失败（文件存在但读不出）」
    if not loaded:
        # 检测 Windows 系统主题（两种情况都适用）
        try:
            import winreg
            key = winreg.OpenKey(winreg.HKEY_CURRENT_USER,
                r"Software\Microsoft\Windows\CurrentVersion\Themes\Personalize")
            apps_use_light, _ = winreg.QueryValueEx(key, "AppsUseLightTheme")
            winreg.CloseKey(key)
            if apps_use_light == 0:
                defaults["theme"] = "dark"
                _log().info("检测到 Windows 深色主题，自动设置为暗色模式")
        except Exception:
            pass

        if not os.path.exists(CONFIG_PATH):
            # 首次启动：自动生成默认配置文件（含示例端点），新用户开箱即用
            try:
                os.makedirs(os.path.dirname(CONFIG_PATH), exist_ok=True)
                save_config(defaults)
                _log().info("首次启动，已生成默认配置: %s", CONFIG_PATH)
            except (IOError, OSError):
                pass
        elif parse_error:
            # PATCH 3.1.0：解析失败只备份、绝不覆盖原文件（可能只是写读并发/临时故障），
            # 本次使用默认值跑在内存里，等用户真正修改设置时才会写入
            try:
                _bak = CONFIG_PATH + ".corrupt_%s.bak" % time.strftime("%Y%m%d_%H%M%S")
                shutil.copy2(CONFIG_PATH, _bak)
                _log().warning("配置解析失败，已备份到 %s（保留原文件未覆盖，本次使用默认值）", _bak)
            except (IOError, OSError):
                pass

    # 如果从旧路径加载了数据，迁移到新路径
    if config_sources[0] == _OLD_CONFIG_PATH and loaded:
        try:
            os.makedirs(os.path.dirname(CONFIG_PATH), exist_ok=True)
            with open(CONFIG_PATH, "w", encoding="utf-8") as f:
                json.dump(defaults, f, ensure_ascii=False, indent=2)
            os.remove(_OLD_CONFIG_PATH)
            _log().info("配置已迁移: %s → %s", _OLD_CONFIG_PATH, CONFIG_PATH)
        except (IOError, OSError):
            pass

    return defaults

def save_config(config):
    """原子写入配置（PATCH 3.1.0）：同目录临时文件 + os.replace。

    读取方（设置页 / 启动 Agent / 其他线程）永远不会读到"写了一半"的文件，
    从根上消除「保存与读取并发 → 误判损坏 → 配置被清空」的事故。
    """
    with _LOCK:
        try:
            os.makedirs(os.path.dirname(CONFIG_PATH), exist_ok=True)
            tmp = CONFIG_PATH + ".tmp"
            with open(tmp, "w", encoding="utf-8") as f:
                json.dump(config, f, ensure_ascii=False, indent=2)
                f.flush()
                os.fsync(f.fileno())
            os.replace(tmp, CONFIG_PATH)
            _log().debug("配置已保存 (%d 键)", len(config))
        except (IOError, OSError) as e:
            _log().warning("配置保存失败: %s (%s)", CONFIG_PATH, e)
