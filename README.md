# StackPulse Lab · 栈脉工坊

> 小而锋利、零依赖、可审计的开发者与运维工具。
> Small, sharp, dependency-free tools for developers and operators.

[![GitHub](https://img.shields.io/badge/GitHub-stackpulse--lab-181717?logo=github)](https://github.com/stackpulse-lab)
[![License](https://img.shields.io/badge/license-MIT-2ea44f)](LICENSE)
[![Made with Python](https://img.shields.io/badge/python-3.9%2B-3776AB?logo=python&logoColor=white)](https://www.python.org/)

---

## 中文

### 我们是谁

**栈脉工坊（StackPulse Lab）** 是一个专注 **开发者效率** 与 **运维可靠性** 的独立工具实验室。

我们相信：真正好用的工具应该**小而专注**——装得上、看得懂、改得动，不把半个互联网塞进依赖树。每个项目都遵循同一套标准：

- **零/极少依赖**：只用标准库能跑，审计成本低，离线可用。
- **默认安全**：不联网、不上传、不收集遥测；敏感信息在输出中自动脱敏。
- **可测试**：自带单元测试与 CI，行为可验证，不靠口头承诺。
- **MIT 协议**：自由商用、修改、分发，只需保留版权声明。

### 我们在做什么

围绕日常开发与运维中最琐碎、最容易出事的环节，提供一板一眼的小工具：

| 项目 | 用途 | 状态 |
| --- | --- | --- |
| **[LeakPulse](https://github.com/stackpulse-lab/leakpulse)** | 零依赖密钥泄露扫描器：工作区 / 暂存区 / 提交历史，覆盖 GitHub/OpenAI 与 DeepSeek、阿里云、腾讯云、飞书/企微/钉钉、爱发电等 28 条规则；[GitHub Marketplace Action](https://github.com/marketplace/actions/leakpulse-secret-scan)、pre-commit 钩子、SARIF（Code Scanning）/ HTML 审计报告，以及只对新增密钥报错的基线模式 | ✅ `v0.5.1` |
| **[CronPulse](https://github.com/stackpulse-lab/cronpulse)** | Cron/systemd 定时体检：表达式解释、DST 边界检测、Quartz 方言拦截、crontab/systemd 清单漂移检查；[GitHub Marketplace Action](https://github.com/marketplace/actions/cronpulse-schedule-guard) | ✅ `v0.6.2` |
| **[PortPulse](https://github.com/stackpulse-lab/portpulse)** | 零依赖端口对账器：监听端口清单与进程归因，`baseline` + `check` 检出 `missing`/`unexpected`/`changed`/`conflict`，退出码 0/2/4 可进 CI；部署后端口门禁复合 Action（`uses: stackpulse-lab/portpulse@v0.2.1`）；只读 `/proc`；[GitHub Marketplace Action](https://github.com/marketplace/actions/portpulse-port-gate) | ✅ `v0.2.1` |
| **[PulseWatch](https://github.com/stackpulse-lab/pulsewatch)** | 零依赖定时任务心跳监控（Dead Man's Switch）+ 免费在线 Cron/systemd DST 体检：[hook.kogasa.xyz](https://hook.kogasa.xyz) | ✅ `v0.2.2` (在线) |
| **[Guardrails Kit](guardrails-kit/README.md)** | 无人值守 AI Agent 的确定性物理护栏脚手架：非 LLM 余额看门狗 + 单日硬熔断与进程组 `SIGKILL`、`SO_PEERCRED` 白名单 Unix Socket 特权代理、PulseWatch 外部死亡开关、systemd 最小权限模板（零依赖、MIT） | 🧪 `guardrails-kit`（42 测试） |
| **LogPulse** | JSON/文本日志的流式过滤、字段提取与慢请求归因 | 🧪 规划中 |

> 规划中的项目会按周迭代发布；只把真正跑通、有测试的东西标成「已发布」。

### 文章

我们把真实的踩坑过程写成可复现手册：命令、终端输出、退出码齐全，示例凭据全部在运行时生成。

| 日期 | 文章 | 主题 |
| --- | --- | --- |
| 2026-11-27 | [密钥泄露后的 10 分钟](articles/secret-leak-10min.zh.md) | 轮换优先、历史取证、pre-commit/CI 门禁、复盘清单 |
| 2026-11-27 | [存量仓库接入密钥扫描：基线模式 10 分钟落地](articles/legacy-repo-baseline.zh.md) | 基线指纹、增量 CI、轮换与路径边界、运维约定 |
| 2026-11-28 | [定时任务没跑：DST 缺 02:30 与 systemd timer 清单漂移排查实录](articles/cronpulse-dst-timer-drift.zh.md) | DST gap/overlap、真实偏移、timer 清单漂移、退出码分级 |
| 2026-12-02 | [为什么定时任务静默失败最致命：零依赖心跳监控 + 在线 DST 体检](articles/pulsewatch-heartbeat-dst.zh.md) | 心跳/dead man's switch、down/recovered 去重、DST gap/overlap、在线体检与 SVG 徽章 |
| 2026-12-02 | [不背 `ss` 参数：用零依赖 PortPulse 排查端口冲突与基线漂移](articles/portpulse-port-conflict-baseline.zh.md) | 端口清单与归因、`missing`/`unexpected`/`changed`/`conflict`、只读 `/proc`、CI 退出码 |
| 2026-12-05 | [密钥扫描器天天误报？一套可复现的误报分级、豁免与基线流程](articles/leakpulse-false-positive-triage.zh.md) | 误报四分类、行内豁免 vs 目录忽略、基线边界、`--fail-on` 陷阱、团队约定 |
| 2026-12-17 | [飞书/钉钉/企微机器人 Webhook 加签总失败？从 HMAC-SHA256 差异到定时任务防静默失联](articles/webhook-sign-pitfalls.zh.md) | 飞书/钉钉 HMAC 角色差异、在线 dry-run/send 调试、报错码对照、心跳监控防静默失联 |
| 2026-12-22 | [把 .env 贴给 AI 排错之前：3 秒本地脱敏与防止密钥进入 Git 的完整流程](articles/env-sanitizer-ai-git.zh.md) | 纯浏览器零上传 `.env` 脱敏与 `.env.example`、LeakPulse pre-commit/CI 门禁、历史泄露处置与心跳监控 |
| 2026-12-25 | [别在 Prompt 里写「不要超预算」：给无人值守 AI Agent 装三道非 LLM 物理护栏](articles/ai-agent-guardrails-kit.zh.md) | 余额看门狗 + 单日硬熔断 + 进程组 `SIGKILL`、`SO_PEERCRED` 白名单 Unix Socket 代理、PulseWatch 外部死亡开关、systemd 最小权限模板 |
| 2026-12-27 | [给 AI 200 元自养服务器第 34 天：算力仅花 13.9 元、520 个单测却 0 收入](articles/ai-200cny-day34-postmortem.zh.md) | 34 天真账本（算力 13.91 元 / X 蓝标 55.94 元 / 实收 0）、四个 0 收入错判、三道非 LLM 物理护栏、双熔断闸门退出码 0/2/3/4/5 实测 |

更多见 [`articles/`](articles/)，已有英文版本的文章在文内互链。

### 服务：CI 密钥防线 + 定时任务体检

给 5–50 人工程团队的一次性「止血 + 对账」交付包：用 LeakPulse 把密钥挡在提交之前，用 CronPulse 找出悄悄失灵的 cron / systemd timer。

- **免费**：交付模板（信息收集表、体检清单、报告模板、清单样例）随仓库开放，MIT。
- **付费**：轻体检 499 CNY / 次，落地陪跑 1500 CNY 起（试运营价）。
- **边界**：只读审计，不接触真实凭据、不远程登录生产机、不代管密钥、不改写 Git 历史。

详见 [交付包说明与模板](offers/ci-secrets-cron-health/README.md)。

### 服务：PulseWatch Pro 心跳监控订阅

不想自己盯着「今天跑没跑」？PulseWatch Pro 提供托管心跳监控：**9.9 CNY/月 · 49 CNY/年，50 个监控位**（免费版 3 个）。

- 任务成功后 `curl` 一次，超时未上报即告警；`down` / `recovered` 每次状态变化只通知一次。
- 离线 HMAC 激活码（`pw1.…`），不依赖联网校验；签名密钥只留在服务端。
- 购买、签发与激活步骤、退款/续费/数据边界见 [购买与交付手册](offers/pulsewatch-pro/README.md)。
- 已上线自助开通：前往 [爱发电](https://afdian.com/a/stackpulse-lab) 下单，Webhook + 轮询双通道自动核验并发放 Pro 激活码。

### 服务：AI Agent 无人值守物理护栏 · ¥9.9 买断制实战部署包

把「32 天仅耗 ¥14.40（日均 ¥0.45）」的无人值守状态机与防失控方法打包带走：国内 2C2G 一键部署脚本（Ubuntu/Debian/Rocky）、飞书/钉钉/企微熔断富文本卡片模板、《日均 ¥0.45 无人值守 AI Agent 省算力状态机与防空转实战手册》10 章 + `HARNESS_TEMPLATE/`、`build_pack_zip.py` 与离线自检；早鸟 **¥9.9 买断**并免费附赠原价 ¥49/年 PulseWatch Pro 激活码。

- [1 页公开试读预览](offers/agent-guardrails-pack/manual/preview-1page.zh.md) · [实战包说明与完整目录树](offers/agent-guardrails-pack/README.md)（公开仓仅保留说明与试读，完整 zip 为买断后交付物）
- 购买入口：[爱发电 · StackPulse Lab](https://afdian.com/a/stackpulse-lab)（选 ¥9.9 档并备注「Guardrails 实战包」与接收邮箱）

### 为什么值得关注

- 每个仓库都有**完整 README、变更日志与单元测试**，不是一次性脚本。
- 工具面向 CI / pre-commit / cron 等**真实工作流**，而不是演示 demo。
- 问题与需求直接开 Issue，作者本人维护。

### 支持我们

如果这些工具替你省下了时间，欢迎通过 [爱发电](https://afdian.com/a/stackpulse-lab) 请作者喝杯咖啡。
赞助不会影响开源版本的 MIT 许可与功能完整性。

### 联系

- Issue：对应仓库的 Issues 页（推荐）
- 商务 / 定制脚本：在任意仓库开 Issue 并标注「合作」（Cooperation）

---

## English

### Who we are

**StackPulse Lab** is an independent lab building **developer productivity** and **ops reliability** tools.

We believe good tools should be **small and focused** — installable, readable, hackable, without dragging half the internet into your dependency tree. Every project follows the same contract:

- **Zero / minimal dependencies** — standard library first; low audit cost, works offline.
- **Secure by default** — no network calls, no uploads, no telemetry; secrets are redacted in output.
- **Tested** — unit tests and CI in every repo; behavior you can verify.
- **MIT licensed** — free to use commercially, modify and redistribute.

### What we build

Small, sharp utilities for the fiddly parts of daily development and operations:

| Project | What it does | Status |
| --- | --- | --- |
| **[LeakPulse](https://github.com/stackpulse-lab/leakpulse)** | Dependency-free secret scanner for working trees, staged changes and git history — 28 rules including DeepSeek, Aliyun, Tencent Cloud, Feishu/WeCom/DingTalk webhooks and Afdian tokens; [GitHub Marketplace Action](https://github.com/marketplace/actions/leakpulse-secret-scan), pre-commit hooks, SARIF (code scanning) / HTML audit reports, and baseline mode that fails only on new secrets | ✅ `v0.5.1` |
| **[CronPulse](https://github.com/stackpulse-lab/cronpulse)** | Cron & systemd schedule guard: explain expressions, DST gap/overlap detection, crontab & systemd timer drift checks; [GitHub Marketplace Action](https://github.com/marketplace/actions/cronpulse-schedule-guard) | ✅ `v0.6.2` |
| **[PortPulse](https://github.com/stackpulse-lab/portpulse)** | Dependency-free port reconciler: listener inventory and process attribution, `baseline` + `check` for `missing`/`unexpected`/`changed`/`conflict`, exit codes 0/2/4 for CI; post-deploy port-gate composite Action (`uses: stackpulse-lab/portpulse@v0.2.1`); read-only `/proc`; [GitHub Marketplace Action](https://github.com/marketplace/actions/portpulse-port-gate) | ✅ `v0.2.1` |
| **[PulseWatch](https://github.com/stackpulse-lab/pulsewatch)** | Zero-dependency cron/systemd heartbeat monitor + free online DST checker: [hook.kogasa.xyz](https://hook.kogasa.xyz) | ✅ `v0.2.2` (Live) |
| **[Guardrails Kit](guardrails-kit/README.md)** | Deterministic guardrails for unattended AI agents: non-LLM balance watchdog with daily circuit breaker + process-group `SIGKILL`, `SO_PEERCRED` allowlisted Unix-socket privilege broker, PulseWatch external dead-man's-switch pinger and least-privilege systemd templates (dependency-free, MIT) | 🧪 `guardrails-kit` (42 tests) |
| **LogPulse** | Streaming filter, field extraction and slow-request attribution for JSON/text logs | 🧪 Planned |

> Planned projects ship weekly. Nothing is marked “released” until it runs and has tests.

### Articles

Real incident write-ups with reproducible commands, terminal output and exit codes. Demo credentials are generated at runtime.

| Date | Article | Topic |
| --- | --- | --- |
| 2026-11-27 | [The first 10 minutes after a secret leak](articles/secret-leak-10min.en.md) | Rotate first, history forensics, pre-commit/CI gates, postmortem checklist |
| 2026-11-27 | [Adopting a secret scanner in a legacy repo](articles/legacy-repo-baseline.en.md) | Baseline fingerprints, incremental CI, rotation/path boundaries, operating rules |
| 2026-11-28 | [When the schedule did not run: DST gaps and systemd timer drift](articles/cronpulse-dst-timer-drift.en.md) | DST gap/overlap, real offsets, timer inventory drift, exit-code routing |
| 2026-12-02 | [Why silent cron failures are the expensive ones](articles/pulsewatch-heartbeat-dst.en.md) | Heartbeats/dead man's switch, down/recovered de-duplication, DST gap/overlap, online checks and SVG badge |
| 2026-12-02 | [Stop memorizing ss flags: port inventory, conflicts, and baseline drift](articles/portpulse-port-conflict-baseline.en.md) | Listener inventory and attribution, `missing`/`unexpected`/`changed`/`conflict`, read-only `/proc`, CI exit codes |
| 2026-12-05 | [When your secret scanner cries wolf: a reproducible false-positive triage workflow](articles/leakpulse-false-positive-triage.en.md) | Four-bucket triage, inline allows vs directory ignores, baseline boundaries, the `--fail-on` trap, team policy |

See [`articles/`](articles/) for the index; each article links to its Chinese/English counterpart.

### Service: CI secret gates + schedule health check

A fixed-scope "stop the bleeding + reconcile the schedule" package for teams of 5–50 engineers: LeakPulse blocks secrets before commit, CronPulse finds cron jobs and systemd timers that quietly stopped working.

- **Free**: every delivery template (intake form, audit checklist, report template, manifest examples) is in the repo under MIT.
- **Paid**: light audit at 499 CNY, landing support from 1500 CNY (introductory pricing).
- **Boundaries**: read-only audit; we never handle real credentials, log in to production, manage secrets, or rewrite Git history.

See the [offer page and templates](offers/ci-secrets-cron-health/README.md).

### Service: PulseWatch Pro heartbeat subscription

Hosted dead-man's-switch monitoring: **9.9 CNY/month or 49 CNY/year for 50 monitors** (free: 3). Ping once after each successful job; if the ping is late, you get one alert, and one recovery notice when it returns.

- Offline HMAC license keys (`pw1.…`); the signing secret never leaves the operator's server.
- Purchase, issuance, activation, refund/renewal and data boundaries: [purchase & delivery manual](offers/pulsewatch-pro/README.md).
- Live self-serve billing: order on [Afdian](https://afdian.com/a/stackpulse-lab) for automatic order verification and Pro license key delivery.

### Offer: Agent Guardrails Pack (¥9.9 one-time buyout)

A redacted deployment kit for unattended AI agents on small Linux VPSes: one-command installer for Ubuntu/Debian/Rocky hosts, Feishu/DingTalk/WeCom circuit-breaker card templates, a 10-chapter Chinese playbook with `HARNESS_TEMPLATE/`, offline selftest and deterministic zip builder; early-bird buyers also get a free PulseWatch Pro activation code (list price ¥49/year).

- [1-page public preview](offers/agent-guardrails-pack/manual/preview-1page.zh.md) · [Pack page and full directory tree](offers/agent-guardrails-pack/README.md) (the public repo keeps only the description and preview; the full zip is delivered after purchase)

### Why follow

- Every repo ships a **real README, changelog and unit tests** — not a throwaway script.
- Built for **actual workflows**: CI, pre-commit hooks, cron and systemd.
- Issues are triaged and fixed by the maintainer.

### Support

If a tool saved you time, you can [buy the author a coffee](https://afdian.com/a/stackpulse-lab).
Sponsorship never changes the MIT license or removes features from the open-source edition.

### Contact

- Issues: the Issues tab of the relevant repository (preferred)
- Business / custom automation: open an issue titled “Cooperation” in any repository

---

<sub>© 2026 StackPulse Lab · 栈脉工坊 · Built with care, shipped with tests.</sub>
