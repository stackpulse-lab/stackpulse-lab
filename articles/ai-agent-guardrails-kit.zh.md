# 别在 Prompt 里写「不要超预算」：给无人值守 AI Agent 装三道非 LLM 物理护栏

> 让 AI Agent 在 2 vCPU / 1.9 GiB 的小 VPS 上定时无人值守运行，最危险的不是模型答得慢，
> 而是三种「本地已经失控、却没人知道」的情况：**循环调用烧穿余额、被提示注入诱导执行特权动作、
> 看门狗或整机挂掉后没有任何人报警**。
> 这三种情况有一个共同点：它们都不能靠 Prompt 解决——被限制的对象正是 LLM 自己。
> 本文拆解 [Guardrails Kit](https://github.com/stackpulse-lab/stackpulse-lab/tree/main/guardrails-kit)
> 的三道确定性护栏（余额看门狗 + 单日硬熔断、`SO_PEERCRED` 白名单 Unix Socket 代理、
> PulseWatch 外部死亡开关），全部只依赖 Python 标准库。
> 文中命令、输出与退出码均为在测试主机（Python 3.12）上实际运行的结果，演示余额与令牌均为合成值。

## 1. 为什么「在 Prompt 里写规矩」不算护栏

给 Agent 写「单日花费不要超过上限」「不要执行危险命令」「每轮结束记得汇报」，
本质上是把安全边界交给一个概率模型。它可能忘记、可能被上下文里的外部文本注入、也可能在循环里
根本走不到「检查」那一步；更糟的是，当 Agent 自己卡死或进程消失时，连「记得汇报」都做不到。

真正能兜底的，是**在模型之外、以不同权限运行的确定性进程**：

| 失控路径 | 典型现场 | 为什么 Prompt 不可靠 | 确定性护栏 |
| --- | --- | --- | --- |
| 钱包失控 | 重试循环疯狂调用模型，深夜余额被烧穿 | LLM 就是要被限制的对象，Token 消耗本身也会让它没法及时自检 | 独立进程轮询余额、按余额差值记账、超限直接对进程组 `SIGKILL` |
| 权限失控 | 提示注入诱导 Agent「顺手」重启服务、读宿主机文件 | 模型无法可靠区分指令与注入内容；同用户下的 sudo 又是全有或全无 | 无特权子用户只能通过 Unix Socket 请求**显式注册、参数白名单**的动作 |
| 死活失控 | 看门狗被杀、容器被回收、整机断电 | 死掉的进程不可能自己发告警 | 外部心跳：活着才报到，不报到就由**外部服务**告警 |

下面三道护栏分别对应这三行。仓库里还有配套的 `systemd/` 最小权限模板与 42 个离线单元测试。

## 2. 护栏一：非 LLM 余额看门狗 + 单日硬熔断 + 进程组 `SIGKILL`

`budget_watchdog.py` 有三个子命令：`poll`（单次轮询）、`supervise`（托管子进程，超限即杀）、
`check`（只读本地账本、不联网）。核心记账规则是**余额差值法**：

- 当日首次采样记为基线 `baseline_cny`，`spent_cny = baseline_cny - balance_cny`；跨日自动重置基线；
- **充值不算消耗**：检测到余额上升时，基线平移为 `balance + 已记录消耗`，历史消耗不被「洗掉」；
- `spent >= cap` 即 `circuit_open=true`，退出码 **3**；配置或余额源错误退出码 **2**；正常退出码 **0**；
- 余额来源可插拔：`--provider deepseek` 用内置接口（API Key 只从环境变量读取），
  `--provider command` 可接任何打印一行 `{"balance_cny": ...}` 的命令。

### 2.1 单次轮询：0 → 3 的完整状态变化

为了演示不依赖真实余额接口，用两个合成文件模拟余额源：`bal.txt` 放当前余额，
`bal_show.py` 把它打印成 JSON。

```bash
mkdir -p /tmp/g10
python3 - <<'EOF'
from pathlib import Path
Path("/tmp/g10/bal_show.py").write_text(
    'import json, pathlib\n'
    'print(json.dumps({"balance_cny": float(pathlib.Path("/tmp/g10/bal.txt").read_text())}))\n'
)
EOF

printf '36.50' > /tmp/g10/bal.txt
python3 budget_watchdog.py poll --state-file /tmp/g10/state.json --cap-cny 2.0 \
  --provider command --balance-cmd "python3 /tmp/g10/bal_show.py"
```

第一次采样（余额 36.50）只建立基线，退出码 `0`：

```json
{"date": "2026-12-25", "baseline_cny": 36.5, "balance_cny": 36.5, "spent_cny": 0.0, "cap_cny": 2.0, "remaining_cny": 2.0, "circuit_open": false, "updated_at": "2026-12-25T21:00:54+08:00", "polls": 1, "source": "command"}
```

余额变成 34.10 后再轮询，差值 2.40 超过上限，熔断打开，退出码 `3`：

```json
{"date": "2026-12-25", "baseline_cny": 36.5, "balance_cny": 34.1, "spent_cny": 2.4, "cap_cny": 2.0, "remaining_cny": 0.0, "circuit_open": true, "updated_at": "2026-12-25T21:00:54+08:00", "polls": 2, "source": "command"}
```

状态文件权限为 `0600`，原子写入（临时文件 + `os.replace`），JSON 里没有 API Key：

```text
$ stat -c '%a %s' /tmp/g10/state.json
600 278
```

只读的 `check` 子命令不联网，熔断打开时同样返回 `3`，可直接接 cron 或 systemd：

```bash
# 熔断打开：打印与上面相同的 JSON，exit=3
python3 budget_watchdog.py check --state-file /tmp/g10/state.json --max-age 300

# 造一份尚未熔断、但 updated_ts 停在 600 秒前的账本，模拟「看门狗自己停了」
printf '36.50' > /tmp/g10/bal.txt
python3 budget_watchdog.py poll --state-file /tmp/g10/live.json --cap-cny 2.0 \
  --provider command --balance-cmd "python3 /tmp/g10/bal_show.py" >/dev/null
python3 -c "import json,time; d=json.load(open('/tmp/g10/live.json')); d['updated_ts']=time.time()-600; json.dump(d,open('/tmp/g10/old-live.json','w'))"

# 账本过期：exit=2，便于外部发现「看门狗自己停了」
python3 budget_watchdog.py check --state-file /tmp/g10/old-live.json --max-age 300
{"ok": false, "reason": "state_stale"}
```

### 2.2 充值不会抹掉已记录的消耗

这是余额差值法最容易写错的地方。连续四次轮询（余额 40.00 → 38.50 → 38.00 → 充值到 45.00）的真实结果：

| 当前余额 | `baseline_cny` | `spent_cny` | `circuit_open` | 退出码 | 说明 |
| --- | --- | --- | --- | --- | --- |
| 40.00 | 40.0 | 0.0 | false | 0 | 当日首次采样，建立基线 |
| 38.50 | 40.0 | 1.5 | false | 0 | 未超上限 |
| 38.00 | 40.0 | 2.0 | **true** | **3** | 达到上限，熔断 |
| 45.00 | **47.0** | **2.0** | **true** | **3** | 检测到充值：基线平移为 `45 + 2`，已记消耗保留，当日熔断不自动解除 |

如果充值后把基线简单重置为 45.00，就会出现「充完钱当天又能再烧一轮」的漏洞。
上面的平移规则把「已消耗」与「当前余额」解耦：充值只影响基线，不影响当天是否已经熔断。

### 2.3 托管 Agent：超限时杀掉整个进程组

只杀主进程是不够的：Agent 往往会再起 shell、Node/Python 子进程或重试循环，父进程死后它们会继续调用 API。
`supervise` 用 `start_new_session=True` 让子进程成为新进程组组长，超限时 `os.killpg(..., SIGKILL)` 整组收干净。
下面用一个每秒打印 `tick` 的假 Agent，余额源前两次采样为 40.00 与 37.60（差值 2.40）。
先准备一个按调用次数返回序列的余额脚本：

```bash
python3 - <<'EOF'
from pathlib import Path
Path("/tmp/g10/bal_seq.py").write_text(
    'import json, pathlib\n'
    'p = pathlib.Path("/tmp/g10/cnt.txt")\n'
    'n = int(p.read_text()) if p.exists() else 0\n'
    'p.write_text(str(n + 1))\n'
    'seq = [40.00, 37.60, 37.60, 37.60]\n'
    'print(json.dumps({"balance_cny": seq[min(n, len(seq) - 1)]}))\n'
)
EOF

python3 budget_watchdog.py supervise --state-file /tmp/g10/s3.json --cap-cny 2.0 \
  --provider command --balance-cmd "python3 /tmp/g10/bal_seq.py" \
  --interval 1 --max-polls 4 \
  -- sh -c 'echo "agent pid=$$ ppid=$PPID"; while true; do sleep 1; echo tick; done'
```

实际输出（约 1 秒结束）：

```text
agent pid=2611115 ppid=2611114
{"event": "poll", "date": "2026-12-25", "balance_cny": 40.0, "spent_cny": 0.0, "cap_cny": 2.0, "circuit_open": false}
tick
{"event": "poll", "date": "2026-12-25", "balance_cny": 37.6, "spent_cny": 2.4, "cap_cny": 2.0, "circuit_open": true}
{"event": "finished", "status": "circuit_open", "child_returncode": -9, "circuit_open": true, "spent_cny": 2.4}
exit=3
```

`child_returncode: -9` 表示子进程被 `SIGKILL`；随后检查进程表，假 Agent 的 shell 与其 `sleep` 子进程都没有残留：

```text
$ pgrep -af 'sleep 1.*tick|agent pid' | grep -v pgrep || echo "no orphan agent/sleep"
no orphan agent/sleep
```

把余额命令换成一个必然失败的命令，可以看到失败关闭的实际行为：

```text
$ python3 budget_watchdog.py supervise --state-file /tmp/g10/s4.json --cap-cny 2.0 \
    --provider command --balance-cmd "python3 -c 'import sys; sys.exit(1)'" \
    --interval 1 --max-polls 2 -- sh -c 'sleep 30'
{"event": "finished", "status": "budget_error", "child_returncode": -9}
exit=2
```

另外两个语义值得注意：

- **失败关闭**：余额查不到（退出码 `2`）时 `supervise` 同样以 `SIGKILL` 终止子进程组并返回 `2`，避免「看不见余额时继续无上限消耗」；
- **密钥边界**：API Key 只从环境变量读取，不写入状态文件、日志或标准输出。

## 3. 护栏二：`SO_PEERCRED` 白名单 Unix Socket 代理

Agent 以无特权用户运行后，总有一些必要但不该放开的动作：重启某个固定服务、查询磁盘剩余、读取某个目录。
常见做法是给 sudoers 开一条命令，或者在本机起一个 HTTP 端口——前者难以限制参数，
后者把权限暴露给了任何能连上回环端口的本机进程。

`socket_broker_template.py` 是一个可运行的模板：root 侧只监听 Unix Socket，
用内核提供的 `SO_PEERCRED` 读取对端 UID 做鉴权（JSON 里没有、也伪造不了调用者身份），
只执行显式注册的动作，参数不合法或多余一律拒绝。

```bash
# 终端 A：root 侧（演示用当前用户 UID 代替受限子用户；只放行 root 目录与 backup.service 这一个 unit 名）
python3 socket_broker_template.py serve \
  --socket /tmp/g10/broker.sock --allow-uid "$(id -u)" \
  --allow-root /tmp/g10/root --allow-service backup.service
# 输出：listening on /tmp/g10/broker.sock (uids=[989], actions=('disk_usage', 'ping', 'restart_service'))
# 再检查 socket 权限：
stat -c '%a' /tmp/g10/broker.sock   # 660
```

终端 B 逐条调用，实际返回如下：

| 请求 | 实际响应 | 退出码 | 命中的规则 |
| --- | --- | --- | --- |
| `ping {}` | `{"ok": true, "result": {"pong": true, "ts": 1798203664}}` | 0 | 内置存活检查 |
| `disk_usage {"path":"/tmp/g10/root"}` | `{"ok": true, "result": {"total_bytes": 42343575552, "used_bytes": 10243305472, "free_bytes": 32100270080, "used_percent": 24.19}}` | 0 | 白名单根目录内的真实路径 |
| `disk_usage {"path":"/etc"}` | `{"ok": false, "error": {"code": "denied", "message": "path is outside the allowed roots"}}` | 3 | 路径逃出 `--allow-root`，拒绝 |
| `restart_service {"service":"backup.service; id"}` | `{"ok": false, "error": {"code": "denied", "message": "service is not in the allowlist"}}` | 3 | 精确 unit 名不在白名单，注入串被拒 |
| `restart_service {"service":"sshd.service"}` | `{"ok": false, "error": {"code": "denied", "message": "service is not in the allowlist"}}` | 3 | 未授权服务，拒绝 |
| `exec_shell {"cmd":"id"}` | `{"ok": false, "error": {"code": "unknown_action", "message": "action is not registered"}}` | 2 | 未注册动作，失败关闭 |
| `ping {"x":1}` | `{"ok": false, "error": {"code": "denied", "message": "ping takes no arguments"}}` | 3 | 多余参数，拒绝 |

协议层还有三道防线。绕过客户端直接向 socket 写原始字节，服务端同样拒绝：

```text
发送 "not json"                                                          → {"ok": false, "error": {"code": "bad_request", "message": "invalid JSON"}}
发送 {"action":"ping","args":{},"extra":"x"}                             → {"ok": false, "error": {"code": "bad_request", "message": "unknown request fields"}}
发送 4200+ 字节的超长请求                                                 → {"ok": false, "error": {"code": "bad_request", "message": "request too large"}}
```

设计要点（也是它的边界）：

- **无 Shell**：仓库里没有任何 `shell=True`。示例动作 `make_service_restart_action()` 把 unit 名放进
  `subprocess` 参数数组执行，`backup.service; id` 根本到不了 `systemctl`，读取参数表时就被拒；
- **路径围栏**：`disk_usage` 先 `os.path.realpath()` 再判断是否位于允许根目录下，`..` 与指向外部的符号链接都会失败关闭；
- **不泄露内部细节**：处理器抛异常只返回 `handler_failed`，不会把堆栈或宿主机路径回给调用方；
- **它不是通用 RPC 框架**：不要把「执行任意命令」「写任意文件」注册成动作。每加一个动作，都应该像示例一样先做参数白名单，再补测试。

## 4. 护栏三：PulseWatch 外部死亡开关——看门狗死了也能告警

前两道护栏都在「守护进程还活着」的前提下生效。可如果看门狗进程本身被杀、容器被回收、整台 VPS 断电，
本地没有任何人能发出告警。外部死亡开关的方向正好相反：**活着才报到，不报到就告警**。

1. 在 [PulseWatch 在线心跳监控](https://hook.kogasa.xyz) 免费创建 3 个监控位（无需信用卡），新建心跳监控并复制 `https://hook.kogasa.xyz/ping/<monitor-token>`；
2. 把 Ping URL 放进权限 `0600` 的文件（或环境变量），`pulsewatch_deadman.py` 的输出全程只打印掩码；
3. 用 systemd timer 每 2 分钟执行一次死亡开关脚本（模板见仓库 `systemd/agent-deadman.service` 与 `agent-deadman.timer`，`OnBootSec=90s`、`OnUnitActiveSec=120s`）。

死亡开关不读网络、只读看门狗写下的账本 `updated_ts`，判断「心跳是否足够新鲜」。下面是四种真实判定结果：

```bash
# 用合成 Ping URL 演示；脚本输出全程掩码，真实令牌不会出现在终端
export PULSEWATCH_PING_URL='https://hook.kogasa.xyz/ping/demo-token-should-not-appear-1234'
# 复制托管演示的账本，把 updated_ts 提前 600 秒并关闭熔断位，模拟「尚未熔断但已停止更新」
python3 -c "import json,time; d=json.load(open('/tmp/g10/s3.json')); d['updated_ts']=time.time()-600; d['circuit_open']=False; json.dump(d,open('/tmp/g10/stale.json','w'))"

# 看门狗 10 秒前刚更新过账本（新状态），dry-run 不真的发请求
python3 pulsewatch_deadman.py --state-file /tmp/g10/s3.json --max-age 300 --dry-run
{"decision": "would_ping", "dry_run": true, "heartbeat": "heartbeat_fresh", "fresh": true, "age_s": 10.618, "circuit_open": true, "url": "https://hook.kogasa.xyz/ping/***"}
# exit=0

# 账本 600 秒未更新，超过 --max-age 300：不再上报，留给 PulseWatch 判 down
python3 pulsewatch_deadman.py --state-file /tmp/g10/stale.json --max-age 300 --dry-run
{"decision": "skip", "heartbeat": "heartbeat_stale", "fresh": false, "age_s": 600.057, "circuit_open": false}
# exit=4

# 账本文件缺失
python3 pulsewatch_deadman.py --state-file /tmp/g10/nope.json --max-age 300 --dry-run
{"decision": "skip", "heartbeat": "state_missing", "fresh": false, "age_s": null, "circuit_open": false}
# exit=4

# 预算已熔断、且显式选择「熔断时暂停上报」
python3 pulsewatch_deadman.py --state-file /tmp/g10/s3.json --max-age 300 --dry-run --skip-if-circuit-open
{"decision": "skip_circuit_open", "heartbeat": "heartbeat_fresh", "fresh": true, "age_s": 10.824, "circuit_open": true}
# exit=0
```

注意三处细节：

- **令牌掩码**：dry-run 输出里的 URL 是 `https://hook.kogasa.xyz/ping/***`，真实 token 不会出现在 stdout/stderr；
  测试专门断言了这一点。就算日志被转发到别处，泄露的也只是一个只能上报、不能读取监控数据的 Ping URL；
- **退出码语义**：`4` 表示「看门狗已不新鲜或账本异常」，本脚本主动跳过上报；心跳监控在宽限期后判定 `down` 并通知。
  systemd 模板用 `SuccessExitStatus=0 4`，避免每两分钟刷一次服务失败告警；网络失败或 HTTP 非 2xx 才是 `1`，配置/权限错误是 `2`；
- **`--skip-if-circuit-open` 是可选项**：默认情况下熔断后看门狗仍然上报，让外部能区分「看门狗活着但已熔断」
  与「看门狗或整机挂了」；只有当你希望熔断即静默时再显式打开。

通道本身怎么接、飞书/钉钉/企微加签为什么总报 `19021` / `310000` / `40008`，可以先用
[免登录 Webhook 调试器](https://hook.kogasa.xyz/webhook-tester) 做一次 `dry_run` 签名预览，再决定要不要真发。

## 5. 最小权限 systemd 模板与 42 个离线测试

仓库的 `systemd/` 只是**模板**，不会被任何自动化流程安装或启用，需要运维审阅后手工部署。
模板把「护栏本身被攻破」的爆炸半径也收窄了：

| 单元 | 身份 | 关键加固 |
| --- | --- | --- |
| `agent-watchdog.service` | 无特权用户 `agent` | `ProtectSystem=strict`、`ProtectHome=yes`、`PrivateTmp=yes`、`CapabilityBoundingSet=`（空）、`RestrictAddressFamilies=AF_INET AF_INET6 AF_UNIX`、`MemoryMax=256M`、`MemoryHigh=192M`、`CPUQuota=20%`、`TasksMax=64` |
| `agent-broker.service` | root（仅因白名单特权动作需要） | `RestrictAddressFamilies=AF_UNIX`、`RuntimeDirectory=agent-broker`、`RuntimeDirectoryMode=0750`、`UMask=0007`、`MemoryMax=128M`、`CPUQuota=10%`、`SystemCallArchitectures=native` |
| `agent-deadman.service` + `.timer` | 只读账本目录 | `RestrictAddressFamilies=AF_INET AF_INET6`、`MemoryMax=64M`、`OnBootSec=90s`、`OnUnitActiveSec=120s`、`SuccessExitStatus=0 4` |

密钥放在 `0600` 的 `EnvironmentFile` 里（`/etc/agent-watchdog/watchdog.env` 与 `ping.env`），不写进 unit 文件。
仓库自带测试与静态自检，全部离线、零第三方依赖：

```bash
$ cd guardrails-kit && python3 run_tests.py
Ran 42 tests in 2.146s
OK

$ python3 selftest.py
ran 42 tests
ok required files: 15
ok README relative links
ok systemd hardening directives
ok hygiene: 15 files scanned, 0 suspicious patterns
all checks passed
```

42 个测试覆盖：余额差值、跨日重置、充值平移、熔断退出码、进程组强杀与无孤儿、余额源失败关闭、
状态文件权限；`SO_PEERCRED` 的 UID 拒绝、未知动作、多余字段、超长请求、路径穿越与符号链接逃逸、
无 Shell 的 unit 白名单；死亡开关的新鲜/过期/缺失/时钟偏移判定、令牌掩码与退出码；
以及 systemd 模板的加固指令回归检查。

## 6. 把三道护栏拼成一条闭环

```text
                 ┌──────────────────────────────┐
  systemd 定时 ──►│ budget_watchdog.py supervise │──► 托管 Agent（独立进程组）
                 └──────────────┬───────────────┘
                                │ 每 60s 写 0600 账本 updated_ts / circuit_open
                                ▼
                 ┌──────────────────────────────┐      每 120s      ┌─────────────────┐
                 │ pulsewatch_deadman.py         │ ───────────────► │ PulseWatch 心跳 │
                 │ 账本新鲜才 ping，过期则 exit 4 │                   │ 宽限期后 down   │
                 └──────────────────────────────┘                   └─────────────────┘
  Agent（无特权用户）── Unix Socket ──► socket_broker_template.py（SO_PEERCRED + 动作白名单）
```

上线前可以按这张清单逐项核对：

1. `supervise` 遇到余额超限时返回 `3`，且假 Agent 的子孙进程无残留；
2. 充值后 `baseline_cny` 平移、`spent_cny` 保留，当日熔断不自动关闭；
3. 状态文件与 `ping.env` 权限均为 `0600`，`git grep` 不到任何真实 Key 或 Ping URL；
4. `check --max-age` 能发现过期账本（退出码 `2`）；
5. 代理对未授权 UID、未知动作、多余参数、路径逃逸、超长请求全部返回 `ok: false`；
6. 代理动作列表里没有任何「任意命令 / 任意写文件」能力；
7. `pulsewatch_deadman.py --dry-run` 在账本过期与缺失时返回 `4`，输出中只有掩码 URL；
8. 在监控端手动暂停心跳或停掉看门狗，确认宽限期后真的能收到告警（这一步不要只靠模拟）。

护栏的价值不是承诺「Agent 永远不会出错」，而是把最坏情况下的损失与权限收敛到可验证的边界内：
预算有硬上限、特权动作有白名单、看门狗死了还有外部心跳替你报警。

---

**相关工具与在线入口**

- [Guardrails Kit 源码与 README](https://github.com/stackpulse-lab/stackpulse-lab/tree/main/guardrails-kit)
- [PulseWatch：定时任务心跳监控与死亡开关](https://hook.kogasa.xyz)（免费 3 个监控位）
- [Webhook 在线调试器：飞书 / 钉钉 / 企微](https://hook.kogasa.xyz/webhook-tester)
- [Cron / systemd OnCalendar / DST 在线体检](https://hook.kogasa.xyz/cron-dst-checker)
- [LeakPulse：密钥泄露扫描器](https://github.com/stackpulse-lab/leakpulse) · [CronPulse](https://github.com/stackpulse-lab/cronpulse) · [PortPulse](https://github.com/stackpulse-lab/portpulse)
- 勘误与选题建议：[提交 Issue](https://github.com/stackpulse-lab/stackpulse-lab/issues)
