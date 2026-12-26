# HARNESS_TEMPLATE · 无人值守状态机与交接目录模板

把本目录整体复制进你的 Agent 项目（例如 `cp -R HARNESS_TEMPLATE .agent-harness`），按需改 `STATE.json` 的 `project` 与 `daily.max_*` 即可。

```text
HARNESS_TEMPLATE/
├── README.md                 本文件
├── STATE.json                状态机计数：phase / daily(rounds, no_progress, steps) / last_round / circuit
├── HANDOFF.md                每轮必填交接模板（6 个必填小节）
├── PROMPT_TEMPLATE.md        分层裁剪 Prompt 模板（L0 红线 / L1 状态 / L2 任务 / L3 检索）
├── CHECKLIST.md              开工前 / 执行中 / 收尾前 检查表 + 停机信号
├── config/caps.json          余额与频率阈值（默认 2 元/日、24 轮/日、30 步/轮、连续 2 轮无进展熔断）
└── scripts/pulse_gate.py     双熔断闸门（只读、零依赖、退出码 0/2/3/4/5）
```

## 30 秒验证

```bash
# 1) 状态健康：允许开工（exit 0，此时不校验 HANDOFF）
python3 scripts/pulse_gate.py --state STATE.json --now 2026-01-01T21:00:00+08:00

# 2) 把 HANDOFF.md 的占位内容替换成本轮真实交接后，带 --require-handoff 自检应返回 exit 0
python3 scripts/pulse_gate.py --state STATE.json --handoff HANDOFF.md --require-handoff

# 3) 接入看门狗账本：超限返回 exit 3
python3 scripts/pulse_gate.py --state STATE.json --ledger /var/lib/agent-guardrails/state.json

# 4) 连续 2 轮无进展：把 STATE.json 的 no_progress_rounds 改成 2，返回 exit 4
# 5) HANDOFF 未填写 / 缺小节 / 混入真实密钥：返回 exit 5
```

## 退出码约定

| 退出码 | 含义 | 调用方动作 |
| --- | --- | --- |
| `0` | 允许开始下一轮 | 继续；`warnings` 含 `budget_warn` 时只告警不阻断 |
| `2` | 状态/配置非法、账本不可读 | 失败关闭：不启动 Agent，人工检查文件 |
| `3` | 余额熔断（账本 `circuit_open` 或 `spent >= cap`） | 停工并发送熔断卡片；次日基线自动重置 |
| `4` | 频率/空转熔断（轮次、步数、连续无进展超限） | 停工写 `blocked` 交接，等人工明确新方向 |
| `5` | 交接缺失、小节为空、状态词非法或含疑似密钥 | 先重写 `HANDOFF.md` 并脱敏，再重新过闸 |

## 一轮的标准调用顺序

```text
pulse_gate.py（0 才开工）
  → 读 HANDOFF.md + STATE.json 的 L1 摘要 → 执行 L2 唯一目标
  → 跑验收命令 → 更新 STATE.json 计数 → 重写 HANDOFF.md
  → 再跑 pulse_gate.py --require-handoff 自检（非 0 不得结束本轮）
```

`STATE.json` 字段说明：

| 字段 | 作用 |
| --- | --- |
| `phase` | 当前阶段标签（如 IDLE / PLANNING / EXECUTING / VERIFYING / HANDOFF / BLOCKED） |
| `daily.date` | 计数所属日期；日期变化后 `rounds/no_progress_rounds/steps_in_round` 自动按 0 计算 |
| `daily.rounds` | 今日已用轮次，达到 `max_rounds_per_day` 触发退出码 4 |
| `daily.no_progress_rounds` | 连续没有新增验证证据的轮次，达到上限触发退出码 4 |
| `daily.steps_in_round` | 本轮工具调用/步骤计数，超过 `max_steps_per_round` 触发退出码 4 |
| `last_round` | 最近一轮的目标、状态、证据摘要与产物列表（完整证据放 HANDOFF.md） |
| `circuit` | 人工或脚本记录的熔断原因与时间，便于下一轮读取 |

阈值在 `config/caps.json`，也可用 `--caps` 指向自己的文件；`pulse_gate.py` 同时兼容 `budget_watchdog.py` 的账本格式（`spent_cny` / `cap_cny` / `circuit_open`）。
