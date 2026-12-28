# Guardrails Kit · AI Agent 物理护栏脚手架

> 给「无人值守跑 AI Agent」的开发者与运维：用**非 LLM 的确定性脚本**看住钱包、权限和死活。
> Deterministic, dependency-free guardrails for unattended AI agents: budget, privilege and liveness.

[![Python](https://img.shields.io/badge/python-3.9%2B-3776AB?logo=python&logoColor=white)](https://www.python.org/)
[![License](https://img.shields.io/badge/license-MIT-2ea44f)](../LICENSE)

许可证：[MIT License](../LICENSE)。

Prompt 里写「不要超预算」不是护栏。真正的护栏是在模型之外运行的进程：到点查余额、超限就杀掉整个进程组；子用户只能通过白名单 Unix Socket 请求特权动作；看门狗自己死了则由外部心跳把告警送到手机。本目录只依赖 Python 标准库，所有示例与测试均 100% 脱敏，不含任何真实密钥、域名或主机路径。

实战拆解（含全部命令的真实输出与退出码）：[别在 Prompt 里写「不要超预算」：给无人值守 AI Agent 装三道非 LLM 物理护栏](../articles/ai-agent-guardrails-kit.zh.md)。

---

## 🔥 ¥9.9 早鸟买断制实战部署包（永久归己 · 免费附赠 PulseWatch Pro 激活码）

> 开源脚手架只是零件；**买断制实战包**把 32 天仅耗 ¥14.40（日均 ¥0.45）的无人值守方法论 + 国内 2C2G 一键部署 + 飞书/钉钉/企微熔断卡片 + `HARNESS_TEMPLATE/` 打包成可直接落地的 zip。
> 早鸟价 **¥9.9 买断**，另**免费附赠原价 ¥49/年 PulseWatch Pro 激活码**（50 个心跳监控位，自动发码，限前 20 名）。购买入口：[爱发电 · StackPulse Lab](https://afdian.com/a/stackpulse-lab)（选 ¥9.9 档并备注「Guardrails 实战包」与接收邮箱）。

**交付包完整目录树（`offers/agent-guardrails-pack/`，100% 脱敏、零依赖、可离线自检）**

> 公开仓库只保留[实战包说明与目录树](../offers/agent-guardrails-pack/README.md)和[1 页试读](../offers/agent-guardrails-pack/manual/preview-1page.zh.md)；下列其余文件均为 ¥9.9 买断后 zip 内交付物。

```text
agent-guardrails-pack/
├── README.md                              交付清单、¥9.9 买断与验收步骤
├── LICENSE / PACK_MANIFEST.json           MIT + 版本与必需文件清单
├── build_pack_zip.py / selftest.py        打出可上传爱发电的干净 zip + 零密钥/零个人路径自检
├── manual/
│   ├── playbook-0.45-cny-agent.zh.md      《日均 ¥0.45 无人值守 AI Agent 省算力状态机与防空转实战手册》10 章
│   └── preview-1page.zh.md                👉 1 页公开试读预览
├── setup/
│   ├── install-agent-guardrails.sh        Ubuntu/Debian/Rocky 一键部署（--dry-run / --destdir 可预演）
│   ├── run-watchdog.py                    看门狗退出码 3/2 后自动渲染并发送告警卡片
│   └── templates/                         agent-watchdog / deadman / broker 最小权限单元 + 2 分钟 timer
├── alerts/
│   ├── notify_circuit.py                  熔断卡片渲染 + 官方域名白名单 + Webhook 全程掩码
│   └── templates/                         飞书卡片 / 钉钉 markdown / 企业微信 markdown
├── HARNESS_TEMPLATE/
│   ├── STATE.json / HANDOFF.md            五状态计数 + 每轮 6 小节交接模板
│   ├── PROMPT_TEMPLATE.md / CHECKLIST.md  L0–L3 上下文分层裁剪 + 防空转/防幻觉检查表
│   ├── config/caps.json                   2 元/日、24 轮/日、30 步/轮、连续 2 轮无进展
│   └── scripts/pulse_gate.py              双熔断闸门：退出码 0 允许 / 2 配置 / 3 余额 / 4 频率 / 5 交接
├── vendor/guardrails-kit/                 budget_watchdog / socket_broker / pulsewatch_deadman（与开源版逐字节一致）
└── tests/test_pack.py                     0 网络单测：打包确定性、告警白名单、安装预演、闸门退出码
```

- **[1 页手册公开试读预览](../offers/agent-guardrails-pack/manual/preview-1page.zh.md)**（先看再决定：真实账本、五状态机、双熔断退出码、7 天落地清单）
- **[实战包完整说明与验收步骤](../offers/agent-guardrails-pack/README.md)**（完整目录树、购买交付流程与零泄露边界）

---

---

## 1. 三个组件

| 文件 | 解决的问题 | 关键约束 |
| --- | --- | --- |
| `budget_watchdog.py` | 非 LLM 余额轮询 + 单日硬熔断 + 进程组 `SIGKILL` | 可插拔 DeepSeek / 自定义命令；原子写 0600 状态文件；充值后保留已记消耗 |
| `socket_broker_template.py` | 无权子用户经受限 Unix Socket 请求白名单特权动作 | `SO_PEERCRED` 内核鉴权、白名单动作、参数校验、拒绝 `shell=True`、请求限长 |
| `pulsewatch_deadman.py` | 看门狗自身/整机挂掉时的外部死亡开关 | 状态新鲜才 `ping`，令牌从环境变量或 0600 文件读取，输出全程掩码 |

配套文件：

- `systemd/agent-watchdog.service`：无权用户 + `ProtectSystem=strict` + `NoNewPrivileges=yes` + `MemoryMax`/`CPUQuota` 的最小权限模板。
- `systemd/agent-broker.service`：仅 `AF_UNIX` 的 root 侧代理服务模板。
- `systemd/agent-deadman.service` + `agent-deadman.timer`：每 2 分钟检查一次看门狗心跳并上报 PulseWatch。
- `tests/`：零网络、零第三方依赖的单元测试，`python3 run_tests.py` 一键运行。

---

## 2. 60 秒上手

```bash
cd guardrails-kit
python3 run_tests.py
python3 selftest.py
```

### 2.1 余额轮询与单日硬熔断

```bash
# 单次轮询：读余额、更新账本；达到单日上限时退出码 3
DEEPSEEK_API_KEY="$YOUR_KEY" python3 budget_watchdog.py poll \
  --state-file /tmp/demo-state.json --cap-cny 2.0 --provider deepseek

# 托管一个 Agent 进程：每 60 秒轮询，超限时对其整个进程组 SIGKILL
DEEPSEEK_API_KEY="$YOUR_KEY" python3 budget_watchdog.py supervise \
  --state-file /tmp/demo-state.json --cap-cny 2.0 --interval 60 \
  --provider deepseek -- /usr/local/bin/agent-runner
```

不想用内置的 DeepSeek 余额接口？任何能打印一行 JSON 的命令都可以接入：

```bash
python3 budget_watchdog.py poll \
  --state-file /tmp/demo-state.json --cap-cny 2.0 \
  --provider command --balance-cmd "python3 /usr/local/bin/my-balance-provider.py"
# 期望输出示例：{"balance_cny": 36.54}
```

账本字段（`--state-file`，权限 0600，临时文件 + `os.replace` 原子写入）：

```json
{
  "date": "2026-12-23",
  "baseline_cny": 36.54,
  "balance_cny": 34.20,
  "spent_cny": 2.34,
  "cap_cny": 2.0,
  "remaining_cny": 0.0,
  "circuit_open": true
}
```

语义与退出码：

- **余额差值法**：当日首次采样记为基线，`spent = baseline - balance`；跨日自动重置基线。
- **充值不算消耗**：余额上升时基线同步平移，已记录的消耗不变，避免「充值后额度被历史消耗吃掉」。
- **熔断**：`spent >= cap` 即 `circuit_open=true`；`supervise` 会立即对子进程所在进程组发送 `SIGKILL`，并返回退出码 `3`。
- **退出码**：`0` 正常 / 预算未超；`2` 配置或余额源错误；`3` 熔断已打开（`poll` 与 `supervise` 一致，可直接接 cron 或 systemd）。
- **`check` 子命令**：只读本地状态、不联网；`--max-age N` 可把过期账本判为异常（退出码 `2`），熔断打开返回 `3`。
- **密钥边界**：API Key 只从环境变量读取（默认 `DEEPSEEK_API_KEY`，可用 `--api-key-env` 改名），不会写入状态文件、日志或标准输出。

> 为什么杀进程组而不是只杀主进程：Agent 往往会再起 shell、Node/Python 子进程或重试循环。只杀父进程会留下孤儿继续调用 API；`start_new_session=True` + `os.killpg(..., SIGKILL)` 才能把整棵进程树收干净。

### 2.2 受限 Unix Socket 特权代理

```bash
# root 侧（示例）：只放行 UID 1001 调用 ping / disk_usage(/var/lib/agent)
python3 socket_broker_template.py serve \
  --socket /run/agent-broker/broker.sock \
  --allow-uid 1001 --allow-root /var/lib/agent --group agent

# 子用户侧
python3 socket_broker_template.py call \
  --socket /run/agent-broker/broker.sock --action ping
# {"ok": true, "result": {"pong": true, "ts": 1798030800}}
```

安全设计（也是它的边界）：

- **内核鉴权**：服务端用 `SO_PEERCRED` 读取对端 UID，JSON 里没有、也不能伪造调用者身份；不在 `--allow-uid` 列表内一律 `unauthorized`。
- **失败关闭**：未注册动作返回 `unknown_action`；多余字段、非对象参数、超长请求（> 4096 字节）、非 JSON 一律 `bad_request`；处理器抛异常只返回 `handler_failed`，不泄露堆栈或内部路径。
- **无 Shell**：内置 `make_service_restart_action()` 使用 `subprocess` 参数数组和精确 unit 名白名单，例如只允许 `backup.service`；`backup.service; id` 会被 `denied`。没有 `shell=True`，也不接受用户传入的路径拼命令。
- **文件权限**：Socket 固定 `0660`，请配合 `--group` 与 systemd `RuntimeDirectoryMode=0750` 使用，只让代理运行用户同组进程可连。
- **磁盘读取**：`disk_usage` 只允许 `--allow-root` 白名单下的真实路径，拒绝 `..` 穿越与符号链接逃逸出根目录。

它不是通用远程执行框架：不要把「执行任意命令」「写任意文件」注册成动作。每新增一个动作，都应像 `make_service_restart_action()` 一样先做参数白名单，再写测试。

### 2.3 PulseWatch 外部死亡开关：看门狗自己死了也能告警

本地看门狗能杀 Agent，但如果**整机断电、容器被回收或看门狗进程本身被杀**，本地就没有任何人能报警。外部死亡开关的思路正好相反：活着才报到，不报到就告警。

1. 打开 [PulseWatch](https://hook.kogasa.xyz) 免费创建 3 个心跳监控位（无需信用卡），新建一个心跳监控并复制 `https://hook.kogasa.xyz/ping/<monitor-token>`；
2. 把 URL 写入仅属主可读的环境文件：

```bash
sudo install -d -m 0750 -o agent -g agent /etc/agent-watchdog
sudo install -m 0600 -o agent -g agent /dev/null /etc/agent-watchdog/ping.env
# 编辑 /etc/agent-watchdog/ping.env，写入一行：
# PULSEWATCH_PING_URL=https://hook.kogasa.xyz/ping/<monitor-token>
```

3. 每 2 分钟跑一次 `pulsewatch_deadman.py`（模板见 `systemd/agent-deadman.{service,timer}`）：

```bash
python3 pulsewatch_deadman.py \
  --state-file /var/lib/agent-watchdog/state.json \
  --max-age 300 --timeout 5 --dry-run
# {"decision": "would_ping", "fresh": true, "age_s": 18.2, "url": "https://hook.kogasa.xyz/ping/***"}
```

行为与退出码：

- 看门狗账本在 `--max-age` 秒内更新过 → 发送一次 `GET` 心跳；PulseWatch 收到后保持安静。
- 账本缺失、损坏或超过 `--max-age` → 跳过上报并返回 `4`（systemd 模板用 `SuccessExitStatus=0 4` 避免误报服务失败）。没有人再替它报到，PulseWatch 到达宽限期后发出 `down` 告警。
- 网络或 HTTP 非 2xx → 返回 `1`；配置/权限错误（例如 `ping.env` 不是 0600）→ 返回 `2`。
- **令牌掩码**：所有输出只打印 `https://hook.kogasa.xyz/ping/***`；测试会断言真实令牌不出现在 stdout/stderr。
- `--skip-if-circuit-open`：预算已熔断时暂停上报（可选；默认仍上报，用于区分「看门狗活着但已熔断」与「看门狗/主机挂了」）。

> 需要更多监控位？PulseWatch Pro 早鸟 **¥9.9 首年（限前 20 名，额满恢复 ¥9.9/月）** 提供 50 个监控位，[爱发电下单后自动发码](https://afdian.com/a/stackpulse-lab)；先用免费 3 位跑通整条链路即可。

---

## 3. 部署到 systemd（手动步骤）

仓库中的 `systemd/` 是**模板**，不会被任何自动化流程安装或启用。请在目标主机上按需审阅后手工部署：

```bash
sudo useradd --system --home /var/lib/agent --shell /usr/sbin/nologin agent
sudo install -d -m 0750 -o agent -g agent /var/lib/agent-watchdog /etc/agent-watchdog

sudo install -m 0755 budget_watchdog.py socket_broker_template.py pulsewatch_deadman.py /usr/local/bin/
sudo install -m 0644 systemd/*.service systemd/*.timer /etc/systemd/system/

# 两个 0600 环境文件（不要把密钥写进 unit 文件）
sudo install -m 0600 -o root -g agent /dev/null /etc/agent-watchdog/watchdog.env
#   watchdog.env: DEEPSEEK_API_KEY=<your-key>
sudo install -m 0600 -o agent -g agent /dev/null /etc/agent-watchdog/ping.env
#   ping.env:     PULSEWATCH_PING_URL=https://hook.kogasa.xyz/ping/<monitor-token>

sudo systemctl daemon-reload
sudo systemctl enable --now agent-watchdog.service agent-broker.service agent-deadman.timer
```

模板已包含的加固项（单元测试会回归检查）：

- `NoNewPrivileges=yes`、`ProtectSystem=strict`、`ProtectHome=yes`、`PrivateTmp=yes`、`PrivateDevices=yes`；
- `ProtectKernelTunables/Modules/ControlGroups/Clock=yes`、`RestrictNamespaces=yes`、`RestrictRealtime=yes`、`LockPersonality=yes`；
- 看门狗：`CapabilityBoundingSet=`（空）、`RestrictAddressFamilies=AF_INET AF_INET6 AF_UNIX`、`MemoryMax=256M`、`MemoryHigh=192M`、`CPUQuota=20%`、`TasksMax=64`；
- 代理：仅 `RestrictAddressFamilies=AF_UNIX`、`MemoryMax=128M`、`CPUQuota=10%`、`RuntimeDirectory=agent-broker`；
- 死亡开关：只读挂载账本目录、`RestrictAddressFamilies=AF_INET AF_INET6`、`MemoryMax=64M`。

---

## 4. 安全模型与非目标

**覆盖的威胁**

- Agent 失控循环调用 LLM 导致单日烧穿预算 → 非 LLM 看门狗按余额差值熔断并杀掉进程组。
- 提示注入诱导 Agent 执行特权命令 → 子用户没有 sudo，只能调用代理显式注册且参数受校验的动作。
- 看门狗/主机整体挂掉而无人知晓 → 外部心跳停止上报，由 PulseWatch 告警。
- 敏感凭据出现在日志/仓库 → API Key 只读环境变量；心跳 URL 从 0600 文件读取并全程掩码；仓库自带测试与自检扫描疑似凭据。

**明确不做**

- 不替代容器隔离、seccomp 或宿主防火墙；`socket_broker_template.py` 是模板，不是通用 RPC 框架。
- 不自动安装或修改任何 systemd/cron 任务；所有部署动作留给运维手工执行。
- 不承诺「绝对防注入」：护栏的价值是把最坏情况的损失与权限收敛到可验证的边界内。

---

## 5. 常见问题

**Q：为什么不用 LLM 自己检查余额？**
A：LLM 本身就是要被限制的对象，它可能忘记、被注入或已经不可用。看门狗必须是独立的确定性进程，最好与 Agent 使用不同凭据与权限。

**Q：`poll` 的余额暂时查不到会怎样？**
A：返回退出码 `2`；`supervise` 模式会杀掉子进程组并返回 `2`（失败关闭），避免在「看不见余额」时继续无上限消耗。若你的余额接口偶发抖动，请先用 `spent` 是否已接近上限做告警，或在上层加重试，而不是把失败当成功。

**Q：状态文件能跨天复用吗？**
A：可以。`date` 变化时基线自动重置为当天首次采样余额，历史日期数据不会阻止新一天运行。

**Q：测试会访问外网或真实余额接口吗？**
A：不会。单元测试使用临时目录、本地回环 HTTP 桩和子进程，`python3 run_tests.py` 可离线运行；`selftest.py` 只做静态检查。

**Q：相关工具还有哪些？**
A：用 [`LeakPulse`](https://github.com/stackpulse-lab/leakpulse) 阻断密钥进入 Git；用 [`CronPulse`](https://github.com/stackpulse-lab/cronpulse) 检查定时表达式与 timer 漂移；用 [`PortPulse`](https://github.com/stackpulse-lab/portpulse) 做部署后端口门禁；在线工具有 [Webhook 调试](https://hook.kogasa.xyz/webhook-tester)、[Cron/DST 体检](https://hook.kogasa.xyz/cron-dst-checker) 与 [`.env` 本地脱敏](https://hook.kogasa.xyz/env-sanitizer)。

---

## English summary

Guardrails Kit is a small, MIT-licensed, standard-library-only collection of deterministic guardrails for unattended AI agents:

- `budget_watchdog.py` — polls a balance (DeepSeek or any JSON-printing command), keeps a daily balance-difference ledger, opens a circuit breaker at the cap and SIGKILLs the child process group. Exit code `3` means the breaker is open.
- `socket_broker_template.py` — a runnable Unix-socket broker that authenticates callers with `SO_PEERCRED`, exposes only explicitly registered actions, validates arguments (including an exact-name systemd restart pattern without a shell) and fails closed.
- `pulsewatch_deadman.py` — pings a [PulseWatch](https://hook.kogasa.xyz) heartbeat URL only while the watchdog state file is fresh; masks the token in all output; exits `4` when the heartbeat is stale so pings intentionally stop and the external monitor alerts.
- `systemd/` — least-privilege templates with `NoNewPrivileges=yes`, `ProtectSystem=strict`, `MemoryMax`, `CPUQuota` and restricted address families.

Run `python3 run_tests.py` and `python3 selftest.py` inside `guardrails-kit/`. All examples are fully synthetic; no real keys, hosts or personal paths are included. For 50 hosted heartbeat slots, PulseWatch Pro is available via the [early-bird offer](https://afdian.com/a/stackpulse-lab) (¥9.9 first year for the first 20 seats; then ¥9.9/month).
