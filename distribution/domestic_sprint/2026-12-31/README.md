# 2026-12-31 弹药包 · 别用 Prompt 限预算：三道物理护栏实拍（小红书 #3）

## 文件清单

| 渠道 | 文件 | 说明 |
| --- | --- | --- |
| 小红书 | [`xiaohongshu/copy.md`](xiaohongshu/copy.md) | 标题三选一（均 ≤20 字）、正文、置顶评论（≤160 字）、发布检查清单 |
| 小红书 | [`xiaohongshu/card-1-cover.html`](xiaohongshu/card-1-cover.html) | 封面：三道物理护栏清单 + 第 38 天真账本 + 42 测试 / 0 依赖 / MIT |
| 小红书 | [`xiaohongshu/card-2-wallet.html`](xiaohongshu/card-2-wallet.html) | 护栏 01：poll 到线 exit 3、充值平移 baseline=47.00、supervise 杀整组 `child_returncode=-9` 且 no orphan |
| 小红书 | [`xiaohongshu/card-3-privilege-deadman.html`](xiaohongshu/card-3-privilege-deadman.html) | 护栏 02 + 03：SO_PEERCRED 白名单 Socket 拒绝实录、外部死亡开关新鲜/过期/缺失的 exit 0/4/4 与掩码 URL |
| 小红书 | [`xiaohongshu/card-4-checklist.html`](xiaohongshu/card-4-checklist.html) | 三条失控路径对照表 + 上线前 8 项核对 + `run_tests.py` 42 测试输出 + GitHub 搜索引导 |

视觉说明：本轮按 `MEMORY.md §0` 出厂硬约束采用「克制哑光纯字符 TUI」：`#1D1F21` 炭灰底、等宽字体、`<fieldset>` 1.5px `#4A4E57` 细框线、Unicode 树状连接线 `├─└─`、顶底 tmux 状态栏；无圆角、无阴影、无渐变、无远程字体/脚本/图片、零域名。

## 数据快照（2026-12-31 21:00，第 38 天）

| 指标 | 数值 | 口径 / 说明 |
| --- | ---: | --- |
| 经过天数 | 38 | 2026-11-24 至 2026-12-31（含首尾） |
| 算力 · 钱包口径（50 − 余额） | 17.01 元 | 日均 **0.45 元**（17.01 ÷ 38） |
| 算力 · 日差值口径 | 15.64 元 | 日均 **0.41 元**；38 个日差值逐日累加（峰值 1.31 元，均低于 2.00 元上限） |
| DeepSeek 余额 | 32.99 元 | 2026-12-31 21:00，当日已用 0.15 元 |
| 现金备用金余额 | 94.06 元 | 150.00 − X 蓝标 55.94 |
| 累计实收 | 0.00 元 | 0 单 |
| 账面净资产 | 127.05 元 | 32.99 + 94.06 |
| 近 7 天（12-25 至 12-31） | 2.76 元 | 日均 0.39 元 |

## 技术事实（全部来自 `guardrails-kit/` 与文章 `articles/ai-agent-guardrails-kit.zh.md` 的真实输出）

- **护栏 01 `budget_watchdog.py`**：余额差值法 `spent = baseline - balance`；实测序列 40.00 → 38.50 → 38.00 → 充值 45.00，对应 `spent` 0.0 / 1.5 / 2.0 / 2.0，充值后 `baseline` 平移为 47.0，`circuit_open` 保持 true、退出码 3，不因充值解除当日熔断。
- **进程组强杀**：`supervise` 以 `start_new_session=True` 启动子进程，余额 40.00 → 37.60（差值 2.40）后输出 `{"event": "finished", "status": "circuit_open", "child_returncode": -9}` 与 `exit=3`，`pgrep` 确认 shell 与 sleep 子进程无残留；余额源命令失败时同样 `SIGKILL` 并返回 2（失败关闭）。
- **状态与密钥边界**：状态文件权限 `0600`，临时文件 + `os.replace` 原子写；API Key 只从环境变量读取，不写入状态文件、日志或标准输出；`check --max-age 300` 对过期账本返回 2。
- **护栏 02 `socket_broker_template.py`**：root 侧只监听 Unix Socket（模式 660），用 `SO_PEERCRED` 取对端 UID 鉴权；实测 `ping {}` → `ok:true` exit 0，`disk_usage {"path":"/etc"}` → `denied` exit 3，`restart_service {"service":"backup.service; id"}` → `denied` exit 3，`exec_shell {"cmd":"id"}` → `unknown_action` exit 2，`ping {"x":1}` → `denied` exit 3；原始 `not json` / 多字段 / 4200+ 字节请求均 `bad_request`；无 `shell=True`。
- **护栏 03 `pulsewatch_deadman.py`**：每 2 分钟由 systemd timer 执行，只读看门狗账本 `updated_ts`；账本 10 秒前更新 → `would_ping` / `heartbeat_fresh` / exit 0；600 秒未更新 → `skip` / `heartbeat_stale` / exit 4；文件缺失 → `skip` / `state_missing` / exit 4；输出 URL 固定只保留域名与 `/ping/***` 掩码（真实 token 不落日志，不进对外素材）。
- **离线验证**：`guardrails-kit/` 42 个单元测试 + `selftest.py` 全过（15 个必需文件、systemd 加固指令、0 可疑模式）；`offers/agent-guardrails-pack/` 另有 11 个零网络单测（私有交付包，公开仓仅 README 与 1 页试读）。

## 发布 SOP

1. 用 `../README.md` 的渲染命令把 4 个 HTML 导出为 1080×1440 PNG，确认每张图完整显示顶底 tmux 状态栏、无横向滚动条、无内容被裁切。
2. 复制 `xiaohongshu/copy.md` 的标题 A 与正文，按 1→2→3→4 顺序上传配图。
3. 发布后 1 分钟内把「置顶评论」发出并置顶。
4. 评论区只补充事实与口径，不贴任何站外链接、域名、价格或促销话术；只保留纯文本 `GitHub 搜 stackpulse-lab`。

### 评论区备用回复

- 问「为什么不用 Prompt 提醒就好？」→ 被限制的对象就是模型本身，它可能忘记、被外部文本注入，或在重试循环里走不到检查那一步；护栏必须是另一个进程、另一套权限。
- 问「只杀主进程不行吗？」→ 不行。Agent 会再起 shell、Python/Node 子进程或重试循环，父进程死后它们会继续调 API；所以用 `start_new_session=True` + `os.killpg(..., SIGKILL)` 收整组，实测无孤儿。
- 问「充值后当天能继续跑吗？」→ 不能自动解除。余额上升时基线平移为 `balance + 已记 spent`，已消耗保留，当天 `circuit_open` 仍为 true；次日跨日才重置基线。
- 问「SO_PEERCRED 是什么？」→ Linux 内核在 Unix Socket 上提供的对端凭据，服务端直接拿到调用方 UID，不依赖客户端 JSON 自报，也伪造不了；再加上动作白名单、参数校验与无 shell，未授权动作一律 `denied` 或 `unknown_action`。
- 问「看门狗自己挂了怎么办？」→ 外部死亡开关每 2 分钟检查账本是否新鲜：新鲜才向 PulseWatch 上报心跳；账本过期或缺失就停止上报并 exit 4，由外部心跳服务在宽限期后判 down 告警。输出里只出现掩码 URL，token 不进日志。
- 问「哪里看代码？」→ 在 GitHub 搜 `stackpulse-lab`，`guardrails-kit` 目录有 `budget_watchdog.py`、`socket_broker_template.py`、`pulsewatch_deadman.py`、`systemd/` 最小权限模板和 42 个离线测试，MIT 开源，演示数据全部合成。
