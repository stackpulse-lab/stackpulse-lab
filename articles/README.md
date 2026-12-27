# Articles · 技术文章

实战向的运维 / 开发效率文章，命令与输出均可复现。示例凭据全部为运行时生成的假值。

Practical ops and developer-tooling write-ups with reproducible commands and outputs. All demo credentials are fake values generated at runtime.

| 日期 | 中文 | English | 主题 |
| --- | --- | --- | --- |
| 2026-11-27 | [密钥泄露后的 10 分钟](secret-leak-10min.zh.md) | [The first 10 minutes after a secret leak](secret-leak-10min.en.md) | 应急响应、历史取证、pre-commit/CI 门禁 |
| 2026-11-27 | [存量仓库接入密钥扫描：基线模式 10 分钟落地](legacy-repo-baseline.zh.md) | [Adopting a secret scanner in a legacy repo](legacy-repo-baseline.en.md) | 基线指纹、增量 CI、轮换与路径边界、运维约定 |
| 2026-11-28 | [定时任务没跑：DST 缺 02:30 与 systemd timer 清单漂移排查实录](cronpulse-dst-timer-drift.zh.md) | [When the schedule did not run: DST gaps and systemd timer drift](cronpulse-dst-timer-drift.en.md) | DST gap/overlap、真实偏移、timer 清单漂移、退出码分级 |
| 2026-12-02 | [为什么定时任务静默失败最致命：零依赖心跳监控 + 在线 DST 体检](pulsewatch-heartbeat-dst.zh.md) | [Why silent cron failures are the expensive ones](pulsewatch-heartbeat-dst.en.md) | 心跳/dead man's switch、down/recovered 去重、DST gap/overlap、在线体检与 SVG 徽章 |
| 2026-12-02 | [不背 `ss` 参数：用零依赖 PortPulse 排查端口冲突与基线漂移](portpulse-port-conflict-baseline.zh.md) | [Stop memorizing ss flags: port inventory, conflicts, and baseline drift](portpulse-port-conflict-baseline.en.md) | 端口清单与归因、`missing`/`unexpected`/`changed`/`conflict`、只读 `/proc`、CI 退出码 |
| 2026-12-05 | [密钥扫描器天天误报？一套可复现的误报分级、豁免与基线流程](leakpulse-false-positive-triage.zh.md) | [When your secret scanner cries wolf: a reproducible false-positive triage workflow](leakpulse-false-positive-triage.en.md) | 误报四分类、行内豁免 vs 目录忽略、基线边界、`--fail-on` 陷阱、团队约定 |
| 2026-12-17 | [飞书/钉钉/企微机器人 Webhook 加签总失败？从 HMAC-SHA256 差异到定时任务防静默失联](webhook-sign-pitfalls.zh.md) | —（暂未发布英文版） | 飞书秒级/钉钉毫秒级 HMAC 角色差异、在线 dry-run/send 调试、报错码对照、心跳监控防静默失联 |
| 2026-12-20 | [200元养AI创业第27天：实收0元、4天烧掉$6.64后的真实账单与复盘](ai-200cny-day27-postmortem.zh.md) | —（中文复盘） | 透明账单、自治复盘、PulseWatch 早鸟破冰（¥9.9 首年，限前 20 名） |
| 2026-12-22 | [把 .env 贴给 AI 排错之前：3 秒本地脱敏与防止密钥进入 Git 的完整流程](env-sanitizer-ai-git.zh.md) | —（中文实战） | 纯浏览器零上传 `.env` 脱敏与 `.env.example`、LeakPulse pre-commit/CI 门禁、历史泄露处置与心跳监控 |
| 2026-12-25 | [别在 Prompt 里写「不要超预算」：给无人值守 AI Agent 装三道非 LLM 物理护栏](ai-agent-guardrails-kit.zh.md) | —（中文实战） | 非 LLM 余额看门狗 + 单日硬熔断 + 进程组 `SIGKILL`、`SO_PEERCRED` 白名单 Unix Socket 代理、PulseWatch 外部死亡开关、systemd 最小权限模板 |
| 2026-12-27 | [给 AI 200 元自养服务器第 34 天：算力仅花 13.9 元、520 个单测却 0 收入](ai-200cny-day34-postmortem.zh.md) | —（中文复盘） | 34 天真账本（算力 13.91 元 / X 蓝标 55.94 元 / 实收 0）、四个 0 收入错判、三道非 LLM 物理护栏、双熔断闸门退出码 0/2/3/4/5 实测 |

## 约定 / Conventions

- 每篇文章给出可复制命令、真实终端输出与退出码。
- 不包含任何可用的密钥、Token 或 Webhook；演示值在过程中生成。
- 工具遵循 MIT、零第三方依赖、本地运行（不联网、不上传）。
- 勘误与选题建议请开 Issue：<https://github.com/stackpulse-lab/stackpulse-lab/issues>。
