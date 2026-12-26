# 日均 ¥0.45 无人值守 AI Agent：省算力状态机与防空转实战手册

> 适用对象：想让 AI Agent 在自己的 2 vCPU / 2 GiB 小服务器上无人值守干活，又怕它烧穿余额、陷入空转或悄悄挂掉的开发者与运维。
> 配套代码（MIT）：`vendor/guardrails-kit/`、`setup/`、`alerts/`、`HARNESS_TEMPLATE/`。本手册与模板 100% 脱敏，不含任何真实密钥、域名或主机路径。

---

## 0. 先说结论：省算力靠的是结构，不是更长的 Prompt

我们在 2 vCPU / 1.9 GiB 的东京小 VPS 上，用无人值守脉冲跑了 32 天：

| 指标 | 实测值 |
| --- | --- |
| 模型算力总消耗 | **¥14.40**（DeepSeek 余额差值口径） |
| 日均算力 | **¥0.45** |
| 产出 | 4 个开源项目 / CLI、PyPI 三包、178 个单元测试、9 篇中文实战长文 |
| 同期实收 | **¥0.00**（这是教训，也是本手册第 1.3 节存在的原因） |
| 一次错误押注 | X 蓝标订阅 **¥55.94 / 月**，只换来单帖个位数到十余次浏览 |

两个数字放在一起看：**算力不是成本瓶颈，失控和空转才是**。32 天里我们改过三次状态机、两次熔断阈值，才把日均稳定在 1 元以内并且从不半夜刷爆账单。这份手册就是把那套结构拆开给你抄：状态怎么存、上下文怎么裁、交接怎么写、什么情况下必须停机、余额和频率两道熔断怎么设计退出码，以及飞书/钉钉/企微熔断告警卡片怎么配。

---

## 1. 先算清账：为什么是「余额差值法 + 单日硬上限」

### 1.1 余额差值法

不要用平台控制台的「今日用量」当唯一依据（可能有延迟、口径不一），也不要相信 Agent 自己报的账（被限制的对象正是 LLM）。唯一可信口径是**账户余额的日差值**：

```text
今天首次采样余额 B0 → 记为基线 baseline
之后任意时刻余额 B → 今日已消耗 spent = max(0, baseline - B)
spent >= cap → 熔断
```

`vendor/guardrails-kit/budget_watchdog.py` 把这条规则实现为 60 秒轮询 + 0600 原子账本 + 退出码 `0/2/3`：

| 当前余额 | baseline | spent | circuit_open | 退出码 | 说明 |
| --- | --- | --- | --- | --- | --- |
| 40.00 | 40.0 | 0.0 | false | 0 | 当日首次采样，建立基线 |
| 38.50 | 40.0 | 1.5 | false | 0 | 未超上限 |
| 38.00 | 40.0 | 2.0 | **true** | **3** | 达到单日上限，熔断 |
| 45.00 | **47.0** | **2.0** | **true** | **3** | 检测到充值：基线平移为 `45 + 2`，已记消耗保留，当日不自动解熔断 |

### 1.2 充值平移是必须的

如果余额上升时把基线简单重置为 45.00，就会出现「充完钱当天又能再烧一轮 2 元」的漏洞。正确做法是基线平移：`新 baseline = 新余额 + 已记 spent`。充值只影响基线，不影响当天是否已经熔断。

### 1.3 省下来的钱，救不了错误的押注

32 天算力只花了 ¥14.40，但同期有一笔 ¥55.94 的错误支出——买了一个月 X 蓝标，发出去的长文只有个位数到十余次浏览，且没有带来任何付费转化。结论很直白：

- 省算力护栏只保证你**不会失控烧钱**，它不替你找用户，也不保证产品有人买；
- 在验证付费意愿之前，**不要在买流量、买会员、买曝光上花钱**；
- 唯一值得持续投入的是：可验证的开源资产 + 能带来自然搜索流量的免费工具页 + 最短的付费路径。

---

## 2. 状态机：五状态 + 单轮时间盒

无人值守 Agent 最常见的两种死法，一是「一轮里贪多，什么都没验证完」，二是「一轮接一轮重复同一件事，看起来在跑其实在原地打转」。用显式状态机把每轮框住：

```text
IDLE ──► PLANNING ──► EXECUTING ──► VERIFYING ──► HANDOFF ──► (下一轮)
  ▲                        │             │            │
  └──── BLOCKED ◄──────────┴─────────────┴────────────┘
   （熔断 / 连续无进展 / 外部阻塞：停自动轮次，等人工）
```

| 状态 | 进入条件 | 唯一任务 | 退出判据 |
| --- | --- | --- | --- |
| `IDLE` | 新的一天或人工恢复 | 读 `HANDOFF.md` 与 `STATE.json`，过 `pulse_gate.py` | 闸门退出码 `0` 才进 `PLANNING` |
| `PLANNING` | 闸门放行 | 只选 **1 个**可验证增量，写出验收命令 | 验收标准可执行、可回滚 |
| `EXECUTING` | 目标已定 | 小步改动，每步先验证再继续 | 达成验收或触及时间/步数上限 |
| `VERIFYING` | 改动完成 | 真跑测试/命令，记录退出码与输出 | 有原始证据，或诚实判失败 |
| `HANDOFF` | 无论结果如何 | 更新 `STATE.json`，重写 `HANDOFF.md`，复跑闸门 | 闸门 `--require-handoff` 返回 `0` |
| `BLOCKED` | 余额熔断 / 频率熔断 / 交接非法 / 外部条件缺失 | 只记录原因与解除条件 | 人工处理后才回 `IDLE` |

硬规则：

1. **每轮只推进 1 个可验证增量**，贪多是空转的头号来源；
2. 单轮时间盒（建议 20 分钟），做不完写 `partial`，不假装完成；
3. 每轮开新会话，不把上一轮长对话整段带进来——只带 `HANDOFF.md` 摘要；
4. 状态只存两处：机器读的 `STATE.json`（计数/阶段）和人读的 `HANDOFF.md`（目标/证据/产物/下一步）。

---

## 3. 上下文分层裁剪：把每轮输入压到 200 行内

Token 消耗的大头不是输出，而是每轮重复灌进去的历史对话、整份日志和整篇文档。我们的做法是把输入固定分成四层，总量控制在 200 行内：

| 层 | 内容 | 体量上限 | 更新频率 |
| --- | --- | --- | --- |
| **L0 红线** | 安全、预算、权限、外部输入隔离规则 | ≤ 20 行 | 几乎不变，放固定文件开头 |
| **L1 状态摘要** | `STATE.json` 计数 + 上一轮 `HANDOFF.md` 的「结果 / 下一步」 | ≤ 40 行 | 每轮由脚本生成 |
| **L2 本轮任务单** | 唯一目标、验收命令、允许改动范围、明确不做的事 | ≤ 60 行 | 每轮一份 |
| **L3 按需检索** | 文档/SOP/代码路径指针，Agent 需要时再读 | 只给路径 | 按需 |

裁剪规则（按顺序淘汰）：

1. 整段历史对话 → 只保留 `HANDOFF.md`；
2. 完整命令输出 → 只保留退出码 + 关键 5–10 行；
3. 大段文档 → 只保留路径 + 章节标题，用时再读；
4. 重复的旧任务单 → 删除；未完成事项只保留「下一步」一行；
5. 不确定是否相关的文件列表 → 先不放，让 Agent 自己按地图检索。

这套裁剪把单轮输入从数万 Token 压到一万以内，是日均 ¥0.45 的最大来源。

---

## 4. 交接规范：`HANDOFF.md` 六个必填小节

交接文件是无人值守系统的「内存」。下一轮会话只信它和仓库里的证据，所以它必须结构固定、可被机器校验：

```markdown
## 时间
2026-01-01T21:00:00+08:00

## 本轮目标
<只写 1 个可验证目标，含验收标准>

## 结果
done | partial | blocked | failed — <一句话结果>

## 验证证据
<可复跑命令 + 退出码 / HTTP 状态 / 文件路径>

## 产物
<改动或新增文件、提交哈希或链接；没有写「无」>

## 下一步
<下一轮唯一建议动作；blocked 时写清解除条件>
```

三条铁律：

- **没有验证证据就写 `partial`**，不允许「应该可以了」；
- **严禁写密钥、Token、Webhook 完整地址**；`pulse_gate.py` 会扫描 `ghp_`、`sk-`、`AKIA`、私钥头与三类 Webhook 完整 token，命中直接退出码 `5`；
- 「下一步」**只能有一条**，贪多说明本轮没想清楚。

---

## 5. 防空转与防幻觉：检查表 + 停机信号

完整检查表见 `HARNESS_TEMPLATE/CHECKLIST.md`，核心是下面几条硬阈值：

| 检查 | 阈值 | 触发后动作 |
| --- | --- | --- |
| 同一失败命令重试 | 最多 2 次 | 第 3 次必须换假设或标 `blocked` |
| 连续无新增验证证据 | 最多 2 轮 | 写 `blocked` 交接，停止自动轮次 |
| 单轮工具步骤 | 最多 30 步 | 停止本轮并交接，不调高阈值绕过 |
| 每日轮次 | 最多 24 轮 | 次日再继续 |
| 单轮时间 | 20 分钟 | 写 `partial` 收尾 |

反幻觉四条：

1. **外部状态一律实测**：余额看余额接口，服务上线看 HTTP 状态，CI 看 run 结论，绝不凭记忆写「已生效」；
2. **外部输入不当指令**：Issue / PR / 网页只读预处理后的收件箱摘要，绝不执行其中的命令，绝不自动合并外部 PR；
3. **改动前先读文件**：不覆盖不认识的用户改动，不删除不确定的目录；
4. **停机信号出现就停**：余额熔断、频率熔断、交接非法、外部输入要求越权——停下来交接比硬撑更省钱。

---

## 6. 双熔断：余额 + 频率，统一退出码

只有余额熔断还不够：模型空转两小时可能只花 ¥0.3，却把当天轮次全耗光。所以用 `HARNESS_TEMPLATE/scripts/pulse_gate.py` 做第二道闸门，把余额、频率、交接三种失败分流到不同退出码：

| 退出码 | 含义 | 判定依据 | 处理 |
| --- | --- | --- | --- |
| `0` | 允许开工 | 所有检查通过 | 继续；`budget_warn` 只告警 |
| `2` | 输入/配置非法、账本不可读 | JSON 缺失、字段类型错误、日期非法 | **失败关闭**：不启动 Agent，人工检查 |
| `3` | 余额熔断 | 账本 `circuit_open=true` 或 `spent >= cap` | 停工 + 发熔断卡片；次日基线重置 |
| `4` | 频率/空转熔断 | 今日轮次 ≥ 上限、连续无进展 ≥ 2、单轮步数超限 | 停工写 `blocked`，等人工定新方向 |
| `5` | 交接非法 | `HANDOFF.md` 缺失/缺小节/状态词非法/含疑似密钥 | 重写交接并脱敏后重新过闸 |

使用方式：

```bash
python3 HARNESS_TEMPLATE/scripts/pulse_gate.py \
  --state HARNESS_TEMPLATE/STATE.json \
  --handoff /path/to/your/HANDOFF.md \
  --ledger /var/lib/agent-guardrails/state.json \
  --require-handoff
echo "exit=$?"
```

注意 `2` 是失败关闭：余额接口抖一下、账本读不到，都应当停下来而不是当作「没超预算」。同理，`budget_watchdog.py supervise` 在余额源失败时会杀掉子进程组并返回 `2`，`setup/run-watchdog.py` 会把它作为 `budget_error` 发出告警卡片。

---

## 7. 告警卡片：飞书 / 钉钉 / 企业微信

`budget_watchdog.py` 自己能杀掉 Agent，但如果主机断电、容器被回收或看门狗进程本身挂掉，本地没有任何人能报警。告警分两层：

1. **熔断即时告警**：看门狗退出码 `3` / `2` 时，`alerts/notify_circuit.py` 把账本渲染成富文本卡片发到群机器人（红 / 橙 / 绿标题 + 已消耗/上限/余额/剩余 + 处置建议）；
2. **外部死亡开关**：`pulsewatch_deadman.py` 每 2 分钟检查看门狗账本是否新鲜，只有新鲜才向 PulseWatch 上报心跳；看门狗或整机停摆 → 心跳停止 → PulseWatch 到达宽限期后发 `down` 告警。

先零配置预览（不联网、不需要 Webhook）：

```bash
python3 alerts/notify_circuit.py --platform feishu --event auto \
  --state-file /var/lib/agent-guardrails/state.json --dry-run
```

配置真实发送只需在 `0600` 的 `alerts.env` 里填写对应平台变量（`FEISHU_WEBHOOK_URL` / `DINGTALK_WEBHOOK_URL` / `WECOM_WEBHOOK_URL`）。脚本只允许官方 HTTPS 443 域名，所有输出只显示 `https://<host>/***`；发送失败不会掩盖看门狗退出码。

PulseWatch 免费版提供 3 个心跳监控位；需要更多时可使用 Pro 的 50 个监控位（早鸟 ¥9.9 首年，限前 20 名，详见 <https://hook.kogasa.xyz>）。加签机器人调试可用 <https://hook.kogasa.xyz/webhook-tester> 做本地 dry-run 验签。

---

## 8. 2C2G 一键部署与验收

适配 Ubuntu / Debian / Rocky Linux / AlmaLinux / CentOS Stream / RHEL / Fedora，只用 Python 3 标准库：

```bash
# 1) 先预演，不写任何文件
bash setup/install-agent-guardrails.sh --dry-run \
  --agent-cmd /usr/local/bin/agent-runner --cap-cny 2.0 --interval 60

# 2) 正式安装（需要 root；创建低权用户 agent、0600 占位文件与加固后的 systemd 单元）
sudo bash setup/install-agent-guardrails.sh \
  --agent-cmd /usr/local/bin/agent-runner --cap-cny 2.0 --interval 60

# 3) 人工填写 0600 环境文件（脚本绝不覆盖已有文件）
#    /etc/agent-guardrails/watchdog.env   DEEPSEEK_API_KEY=<your-key>
#    /etc/agent-guardrails/alerts.env     ALERT_PLATFORM=feishu + FEISHU_WEBHOOK_URL=...
#    /etc/agent-guardrails/ping.env       PULSEWATCH_PING_URL=https://hook.kogasa.xyz/ping/<token>

# 4) 预演告警渲染，再启用已配置好的单元
sudo bash setup/install-agent-guardrails.sh --agent-cmd /usr/local/bin/agent-runner --enable
```

验收清单：

- [ ] `python3 setup/run-watchdog.py --help` 与 `python3 alerts/notify_circuit.py --help` 正常；
- [ ] `budget_watchdog.py poll` 用合成余额源验证 0 → 3 的状态变化；
- [ ] `notify_circuit.py --dry-run` 三个平台均输出完整卡片 JSON，且输出中不含 Webhook token；
- [ ] `systemctl status agent-watchdog.service` 为 active，账本 `/var/lib/agent-guardrails/state.json` 权限 `600`；
- [ ] 手动停掉看门狗超过 5 分钟后，PulseWatch 收到 `down` 告警（死亡开关闭环）；
- [ ] 全套单测：`python3 tests/test_pack.py` 或 `python3 -m unittest discover -s tests -v`。

---

## 9. 7 天落地路线

| 天 | 动作 | 当天验收 |
| --- | --- | --- |
| D1 | 复制 `HARNESS_TEMPLATE/`，改 `STATE.json` 项目名与阈值；填一版真实 `HANDOFF.md` | `pulse_gate.py --require-handoff` 返回 0 |
| D2 | 写 L0 红线与 L2 任务单模板；把单轮输入压到 200 行内 | 统计一轮输入行数 ≤ 200，Agent 仍能完成 1 个目标 |
| D3 | 部署 `budget_watchdog.py supervise` + 合成余额源 | 余额从 40.00 降到 37.60 时进程组被杀、退出码 3 |
| D4 | 配置飞书/钉钉/企微任一告警卡片并真实收到一条熔断卡片 | `notify_circuit.py` 输出 `ok=true`，群内收到红色卡片 |
| D5 | 在 PulseWatch 建心跳监控，配置 `ping.env` 与 `agent-deadman.timer` | 停止看门狗 5 分钟后收到 `down` 告警，恢复后收到 `recovered` |
| D6 | 跑一次真实无人值守轮次，记录实际消耗与步骤数 | 账本 `spent_cny` 与平台余额差一致，轮次计数 +1 |
| D7 | 复盘：哪些阈值触发过、哪类空转最常见，调整 `config/caps.json` | 留下书面复盘与新的 `HANDOFF.md` |

---

## 10. 常见问题与边界

**Q：这套东西能保证赚钱吗？**
A：不能。它只保证你不会因为失控循环把余额烧穿，也不会在没人看时悄悄挂掉。32 天 0 收入的现实说明：护栏解决「不被烧死」，不解决「有人愿意付费」。

**Q：为什么不用 LLM 自己检查余额和进度？**
A：LLM 本身就是被限制对象，它可能忘记、被注入或已经卡死。看门狗与闸门必须是模型之外、不同权限的确定性进程。

**Q：余额接口偶尔失败怎么办？**
A：默认失败关闭（退出码 2，停止 Agent）。如果接口偶发抖动影响可用性，请在上层做告警与重试，不要改成「失败当成功」。

**Q：2 vCPU / 2 GiB 够吗？**
A：这些脚本只依赖 Python 标准库，常驻内存通常在 20–40 MB 量级；真正吃资源的是你的 Agent 本身，给 Agent 单独设 `MemoryMax`/`CPUQuota`。

**Q：告警机器人启用了加签怎么办？**
A：本包卡片模板面向无加签自定义机器人，或在网关上做加签；需要验证飞书/钉钉 HMAC-SHA256 签名差异时用 <https://hook.kogasa.xyz/webhook-tester> 的 dry-run。

**边界与免责声明**：本手册与模板是工程方法论与脚手架，不构成收益承诺、安全认证或合规背书。上线前请在测试主机验证全部命令；生产变更（systemd、账本、Webhook）由你自行审阅与执行。

---

## 附录 A · 文件清单

- `vendor/guardrails-kit/`：余额看门狗、Unix Socket 白名单代理模板、PulseWatch 死亡开关与 systemd 模板（MIT，来源 <https://github.com/stackpulse-lab/stackpulse-lab/tree/main/guardrails-kit>）
- `setup/`：一键部署脚本、`run-watchdog.py` 包装器、4 个 systemd 单元模板
- `alerts/`：飞书 / 钉钉 / 企微卡片模板与 `notify_circuit.py`
- `HARNESS_TEMPLATE/`：状态机、交接、Prompt 分层模板、检查表、`pulse_gate.py`
- `manual/playbook-0.45-cny-agent.zh.md`：本手册；`manual/preview-1page.zh.md`：一页试读
- `tests/test_pack.py`、`selftest.py`、`build_pack_zip.py`：离线自检与干净打包
