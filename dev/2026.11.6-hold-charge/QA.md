# QA — 长按启动 1s + 脉冲聚能（C 方案）

日期：2026-11-06 · 子 agent：schiz-builder · 范围：只改代码/测试/文档，不 build、不装机、不改 VERSION、不 push

## 1. 改动文件

| 文件 | 内容 |
|---|---|
| `src/agentfloat/core/registry.py` | `DEFAULT_RADIAL_MENU["hold_launch_ms"]` 2000 → 1000 |
| `src/agentfloat/core/config.py` | 默认 1000；旧值 2000 → 1000 迁移并写回；新增 `hold_effects{sound,shake}` 补齐 |
| `src/agentfloat/ui/interaction.py` | 默认/回退 `hold_launch_ms` → 1000 |
| `src/agentfloat/ui/floatball.py` | 3 层内缩冲击环 + 中心能量核（替换原单环）；满格 6% 弹跳 + 430ms 白光冲击波；震动 ±(1+3.2p) + 8px 衰减；音效接入；设置合并；异常/关闭复位 |
| `src/agentfloat/services/sound.py`（新） | 标准库 `wave` 合成 3 个 WAV（`%APPDATA%\AgentFloat\sounds\`），`winsound` 异步播放 / `SND_PURGE` 停止，非 Windows no-op，全程 try/except，加锁防并发写 |
| `web/js/app.js` | 设置 → 通用 两个开关（`hold_effects.sound` / `.shake`）；按住启动默认值 1000；引导/帮助文案 2 秒 → 1 秒 |
| `docs/内测/使用说明-4.0.0-alpha.html` | 2 秒 → 1 秒（操作表 + FAQ） |
| `CHANGELOG.md` | 4.0.0-alpha Fixed 一条 + Tests 数字更新 |
| `tests/test_sound.py`（新） | WAV 存在 / >1KB / RIFF 头 / 目录 / 幂等 |
| `tests/test_config.py` | 默认 1000、hold_effects 默认、2000→1000 写回 |
| `tests/test_floatball_integration.py` | apply_settings 合并、震动复位、震动关闭、首帧不误停、满格冲击波 |
| `tests/test_interaction.py` | 默认 1000 |

## 2. 检查命令与真实结果

```
.venv\Scripts\python.exe -m pytest --tb=no -q --junitxml=.pytest_report.xml
→ tests=608  failures=2  errors=0
   FAILED test_floatball_integration.py::test_interaction_flow
   FAILED test_floatball_integration.py::test_move_mode_enter_place_cancel
```

两个失败为**既有环境问题**，已用基线对照证明：把 `HEAD`（未改动代码）导出到独立 worktree，复制本机真实 `config.json` 后跑全量：

```
tests=600  failures=2   ← 同两个用例
（该 worktree 不放真实 config.json 时：tests=600 failures=0，说明是真实配置触发，与本次改动无关）
```

```
.venv\Scripts\python.exe -m pyflakes <全部改动 py 文件>   → 0（exit 0）
node --check web/js/app.js                              → 0（exit 0）
```

## 3. 视觉验证（离屏渲染，非 build）

脚本：`%TEMP%\opencode\render_hold.py`、`render_hold2.py`（临时，不入库）
输出证据：`docs/内测/evidence-hold-charge-pulse.png`（p=0.6，冲击环相位）、`evidence-hold-charge-shock.png`（冲击波中段）
窗口 79×79 / 球 56px，环 52→28（球半径 44 为基准），核 10+10p，紫→青，冲击波 0.30R→1.25R 430ms，均未越出窗口留白。

## 4. 过程中修掉的两个实现缺陷

1. `unit = s/176` → `s/88`：预览画布球直径 88（半径 44），用 176 会让环与能量核只有设计的一半大小。
2. 震动首帧：`amp` 原按 `p > 0.005` 判定，进度指数平滑后第一帧 p≈0.004 → 会立刻判「已结束」把震动停掉。改为恒 `amp = 1+3.2p`，仅当 `p≈0` 且蓄能定时器已停才收尾；并补 `test_hold_shake_survives_first_frame` 防回归。

## 5. 未做 / 需 lead 决定

- 未 build、未装机、未改 `VERSION`、未 push（按指令）。
- 首次生成 WAV 约 136ms，已在浮窗初始化时用后台线程预热；若 lead 希望完全不落盘（例如便携版只读目录），需要改成内存播放。
- 单击也会播一次 charge+cancel（与预览 HTML 行为一致）；若嫌吵，可改成「蓄能 >150ms 才出声」。
