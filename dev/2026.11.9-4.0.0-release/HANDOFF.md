# HANDOFF · AgentFloat 4.0.0 正式版发布

- 日期：2026-11-09
- 交接给：**宣发 agent**、**工具站/官网联动 agent**
- 代码与构建已完成，下面两件事不要重复做

## 一、发布状态（已就绪，勿重做）

| 项 | 值 |
|---|---|
| 版本 | `4.0.0`（stable 通道，UI 显示 `v4.0.0`） |
| 分支 | `main` |
| 提交 | `e25868f`（release: 4.0.0 正式版） |
| 标签 | `v4.0.0`（annotated，已推送） |
| 远端 | `https://github.com/GinyvaXu/AgentFloat` |
| 安装包 | `C:\AIAgentBase\AgentFloat_build\versions\v4.0.0\dist\AgentFloat-Setup-4.0.0.exe` |
| 大小 | 54,443,625 字节（约 51.9 MB） |
| SHA256 | `5D66AF353A6378C31D9CA80C7FC1AF4A803633279BC8A223DCD60CE8A57C4A97` |
| Release 正文 | `dev/2026.11.9-4.0.0-release/RELEASE-NOTES.md` |
| 内测教学页 | `D:\下载\AgentFloat-4.0.0-alpha-内测包\功能教学.html` |

已验证：全量 pytest 仅 2 个既有 floatball 失败；pyflakes 0；安装版本地验证显示 `v4.0.0`、引导不重播。

## 二、宣发 agent 任务

1. **创建 GitHub Release**
   - tag：`v4.0.0`（已存在，直接选）
   - 标题：`AgentFloat 4.0.0`
   - 正文：`dev/2026.11.9-4.0.0-release/RELEASE-NOTES.md` 全文
   - 附件：上面的安装包（**不要**把 versions/ 或 dist/ 提交进仓库）
2. **公告文案**（两版）
   - 短版 ≤120 字：浮球 + 1 秒蓄能 + 进度贴边条 + AI 接入
   - 长版：用 RELEASE-NOTES 的精简版，配 3 张图
3. **素材**
   - 优先用现有截图：`docs/内测/evidence-*.png`、`docs/previews/长按蓄能动效-音效震动-20261107.html`
   - 需要新图就截：浮球+贴边条、轮盘、进度面板、AI 接入页
4. **渠道**
   - 按你的清单执行；发布后把每个渠道的链接回填到本文件末尾「发布记录」
5. **不要做**：不改代码、不重建安装包、不动 tag

## 三、工具站 / 官网联动 agent 任务

1. **下载页**
   - 版本号 `4.0.0`
   - 文件大小 `51.9 MB`
   - SHA256 `5D66AF35...C4A97`
   - 下载地址优先指向 GitHub Release 附件；若镜像，先校验 SHA256
2. **更新日志页**
   - 用 `RELEASE-NOTES.md` 的「这版最重要的三件事 + 其他更新 + 已知限制」
3. **SEO / OG**
   - 标题：`AgentFloat 4.0.0 — 桌面 AI Agent 浮球`
   - 描述：一句话 + 三个关键词（桌面浮球 / 进度可见 / AI 供应商管理）
4. **回滚方案**
   - 上线前备份当前下载页与更新日志
   - 出问题回滚到上一版页面 + 旧安装包（保留旧链接 24 小时）
5. **不要做**：不改仓库代码、不重建安装包

## 四、共享约束

- 安装包与 `versions/` 只增不删；Release 不带模型、大文件、密钥
- 任何对外文案不出现 `%APPDATA%` 以外的个人路径、不出现 Key
- 发布前后各跑一次 SHA256 校验
- 发现构建问题：停下来找 lead，不要自行重建

## 五、验收清单

- [ ] GitHub Release 有 tag `v4.0.0` + 安装包附件，下载可安装
- [ ] 下载页版本 / 大小 / SHA256 与上表一致
- [ ] 更新日志页已更新，移动端可读
- [ ] 公告短版 + 长版已发，链接回填
- [ ] 回滚备份已就位

## 六、发布记录（宣发 agent 回填）

- GitHub Release：
- 公告短版：
- 公告长版：
- 工具站：
- 时间：
