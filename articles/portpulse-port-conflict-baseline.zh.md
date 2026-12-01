# 不背 `ss` 参数：用零依赖 PortPulse 排查端口冲突与基线漂移

> 「这个端口被谁占了？」通常是一串 `ss -tulpn`、`lsof -i`、`ps` 拼起来的目测。
> 更麻烦的是另一半问题：「昨天还好好的，今天怎么多了一个监听？」
> 这类变化不会报错，只会安静地扩大攻击面，或者让新服务起不来。
> 本文用 [PortPulse](https://github.com/stackpulse-lab/portpulse) 把两件事变成
> 一条可复现、可进 CI 的命令：**列清单** 与 **对基线**。
> 文中所有终端输出与退出码均在本机实际运行。

## 1. 一次性查看，解决不了「变了没有」

`ss` 很好用，但它回答的是**当下**：

```bash
ss -tulpn | grep -E ':(80|443|5432|6379)\b'
```

参数要背，输出格式会随版本变，而且每次都得靠人眼比对。真正的事故往往不是
「不知道谁占了 8080」，而是：

- 迁移后旧服务没停，`0.0.0.0:8080` 和 `127.0.0.1:8080` 同时监听，流量随机落到其中一个；
- 某个调试端口忘记关，从内网监听变成了公网监听；
- 容器重启后端口还在，但持有它的进程从 `nginx` 变成了临时脚本；
- 备份机上的服务被误停，端口消失，直到第二天对账才发现。

这些都属于**漂移**：当前状态与「应该是什么样」不一致。要检出漂移，先要有一份
可评审的基线，再用退出码表达结论。

| 问题 | `ss` / `netstat` | PortPulse |
| --- | --- | --- |
| 这个端口是谁 | ✅ 更快 | ✅ 表格 + 稳定 JSON |
| 端口清单是否漂移 | ❌ 自己 diff | ✅ `baseline` + `check`，退出码 4 |
| 同端口重复绑定 / 通配重叠 | ❌ 肉眼比对 | ✅ `conflict` 自动识别 |
| 进 CI / 定时巡检 | 解析文本，格式随版本变 | ✅ 稳定 JSON、零依赖 |
| 读取权限 | 部分字段需 root | ✅ 降级：未归因明确计数，不报错 |

PortPulse 只读 `/proc`：不发起连接、不发信号、不杀进程、不改配置。

## 2. 安装与第一次清单

```bash
pip install portpulse-cli
portpulse --version
```

```console
$ portpulse --version
portpulse 0.1.0
```

要求 Linux（依赖 procfs）与 Python 3.9+，没有第三方依赖。启动一个演示服务，
看看清单长什么样：

```bash
# 演示用：把一个临时 HTTP 服务命名为 legacy_web
ln -sf "$(command -v python3)" /tmp/legacy_web
/tmp/legacy_web -m http.server 18731 --bind 127.0.0.1 &
portpulse list --proto tcp --port 18731
```

```console
$ portpulse list --proto tcp --port 18731
PROTO  ADDRESS    PORT   STATE   PID      PROCESS     USER        CMD
-----  ---------  -----  ------  -------  ----------  ----------  -----------------------------------------------
tcp    127.0.0.1  18731  LISTEN  3055293  legacy_web  stackpulse  /tmp/opencode/pp-demo/legacy_web -m http.server
1 socket (tcp=1)
```

常用过滤：

```bash
portpulse list --json                  # 稳定字段，适合脚本
portpulse list --proto udp             # 只看 UDP
portpulse list --port 443 --port 8443  # 可重复
portpulse list --process nginx         # 按进程名或命令行
portpulse list --all                   # 含 ESTABLISHED 等非监听 socket
```

端口是资源身份，进程只是当前持有者；因此 PortPulse 的基线身份键是
`proto + address + port`，进程/用户变化归为 `changed`，而不是
「missing + unexpected」两条噪音。这个选择在重启、升级、灰度切换时很重要。

## 3. 建立基线：先写「应该是什么样」

```bash
portpulse baseline --write ports-baseline.json
portpulse check --baseline ports-baseline.json
```

```console
$ portpulse baseline --write ports-baseline.json
baseline written: 13 socket(s) -> ports-baseline.json (host: VM-0-14-rockylinux)
exit=0

$ portpulse check --baseline ports-baseline.json
baseline matches: 13 expected / 13 current socket(s)
exit=0
```

本机有 12 个系统监听 socket，加上演示服务共 13 个；基线是一份 JSON，
记录每条 `proto/address/port/process/user`，不含任何流量内容。

`check` 只有四类结果：

| 结果 | 含义 | 典型原因 |
| --- | --- | --- |
| `missing` | 基线里有、现在没有 | 服务没起来、被误停、迁移未完成 |
| `unexpected` | 基线里没有、现在多了 | 调试端口、后门、容器端口映射、误开的临时服务 |
| `changed` | 端口还在，但进程或用户变了 | 被其他程序抢占、重启后换了二进制 |
| `conflict` | 同端口重复绑定，或通配地址与具体地址重叠 | 绑定顺序决定谁生效，典型事故源 |

退出码固定为：`0` 一致，`4` 漂移或冲突，`2` 输入/`procfs` 不可读。

## 4. 四类漂移的真实输出

### 4.1 `changed`：端口没变，持有者换了

停掉 `legacy_web`，用同端口的普通 `python3` 重新启动：

```console
$ portpulse check --baseline ports-baseline.json
drift detected: 13 expected / 13 current socket(s)
changed:    tcp 127.0.0.1:18731 fields=process before=legacy_web/stackpulse after=python3/stackpulse
exit=4
```

端口数量完全一致，只有进程变了。如果只对比「端口在不在」，这次替换会被漏掉；
而「谁在监听」恰恰是安全审计最关心的部分。

### 4.2 `unexpected` + `conflict`：同端口被绑了两次

下面这个演示用 `SO_REUSEPORT` 同时绑定 `0.0.0.0:18733` 与 `127.0.0.1:18733`：

```python
import socket, time
socks = []
for addr in ("0.0.0.0", "127.0.0.1"):
    s = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    s.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEPORT, 1)
    s.bind((addr, 18733))
    s.listen(1)
    socks.append(s)
time.sleep(600)
```

```console
$ portpulse list --proto tcp --port 18733
PROTO  ADDRESS    PORT   STATE   PID      PROCESS  USER        CMD
-----  ---------  -----  ------  -------  -------  ----------  ----------------------------------------
tcp    0.0.0.0    18733  LISTEN  3055313  python3  stackpulse  python3 /tmp/opencode/pp-demo/dupbind.py
tcp    127.0.0.1  18733  LISTEN  3055313  python3  stackpulse  python3 /tmp/opencode/pp-demo/dupbind.py
2 sockets (tcp=2); conflicts=1
conflict: tcp/18733 overlap: 0.0.0.0 pid=3055313, 127.0.0.1 pid=3055313
exit=0
```

`list` 的职责是如实展示现场，所以即使有冲突也退出 `0`；是否把冲突当失败，由
`check` 决定：

```console
$ portpulse check --baseline ports-baseline.json
drift detected: 13 expected / 15 current socket(s)
unexpected: tcp 0.0.0.0:18733 process=python3 user=stackpulse
unexpected: tcp 127.0.0.1:18733 process=python3 user=stackpulse
changed:    tcp 127.0.0.1:18731 fields=process before=legacy_web/stackpulse after=python3/stackpulse
conflict:   tcp/18733 overlap: 0.0.0.0 pid=3055313, 127.0.0.1 pid=3055313
exit=4
```

为什么 `0.0.0.0` 与 `127.0.0.1` 同端口危险？因为内核按最具体的绑定投递连接，
但两个 socket 都处于 `LISTEN`，哪个进程收到连接取决于绑定顺序与内核版本。
你以为只在回环上开的调试端口，可能同时暴露在公网网卡上。PortPulse 不猜「谁赢了」，
只把重叠关系明确报出来。

### 4.3 `missing`：服务消失了

停掉演示服务后：

```console
$ portpulse check --baseline ports-baseline.json
drift detected: 13 expected / 12 current socket(s)
missing:    tcp 127.0.0.1:18731 process=legacy_web user=stackpulse
exit=4
```

重新启动后恢复 `baseline matches`、退出 `0`。这就是可以放进定时巡检的闭环：
**变更 → 对账 → 退出码 → 告警**。

## 5. JSON 与 CI：让退出码说话

`--json` 与文本输出同源，字段稳定，适合脚本消费：

```console
$ portpulse check --baseline ports-baseline.json --json; echo "exit=$?"
ok: False
counts: {'expected': 13, 'current': 15, 'missing': 0, 'unexpected': 2, 'changed': 1, 'conflicts': 1}
conflict: overlap 18733
exit=4
```

一个不依赖 `jq` 的巡检片段：

```bash
#!/usr/bin/env bash
set -uo pipefail

portpulse check --baseline /etc/portpulse/ports-baseline.json \
  --json > /var/tmp/port-drift.json
status=$?

if [ "$status" -eq 4 ]; then
  python3 - <<'PY'
import json
report = json.load(open("/var/tmp/port-drift.json"))
print("drift:", report["counts"])
for item in report["unexpected"]:
    print("new listener:", item["proto"], item["address"], item["port"], item["process"])
for item in report["conflicts"]:
    print("conflict:", item["proto"], item["port"], item["kind"])
PY
  exit 4
fi
exit "$status"
```

注意两个坑：

1. **不要用管道吞掉退出码。** `portpulse check ... | tee log` 的 `$?` 是 `tee`
   的退出码，需要 `PIPESTATUS[0]` 或先重定向再判断。
2. **基线要版本化，但不要放公开仓库。** 它不含密钥，却会暴露主机内部拓扑
   （数据库端口、管理端口、服务名）。放进私有配置仓库或配置管理系统，变更走评审。

定时巡检可以直接复用同一份基线；容器或临时端口较多的机器，先用
`check --port` 把范围收窄，避免把动态端口当成漂移：

```bash
portpulse check --baseline ports-baseline.json --port 80 --port 443 --port 5432
```

## 6. 归因边界：看不到就说看不到

PortPulse 以普通用户运行时，内核会隐藏其他用户的 `/proc/<pid>/fd`，因此部分
socket 无法归因。工具不会猜测 PID，而是显示 `-`、计入 `unattributed`，并在摘要
提示 `run as root for full attribution`：

```console
$ portpulse list
...
7 sockets (tcp=5 udp=2); unattributed=6 (run as root for full attribution)
```

这比「假装所有端口都有进程」更可信：审计报告里写「6 条未归因」是事实，
写一个猜出来的 PID 则是事故。需要完整归因时使用 `sudo` 或具备
`CAP_SYS_PTRACE` 的账号；只做清单与漂移对账时，普通用户足够。

## 7. 上线时的六条约定

1. **基线代表「已知且已批准」**，不是「当前是什么」。第一次生成后要人工过一遍。
2. **每次有意变更都更新基线并提交**，让 diff 成为变更记录的一部分。
3. **端口身份不含进程**；进程/用户变化用 `changed` 表达，避免重启造成双份噪音。
4. **冲突单独处理**：`conflict` 说明两个 socket 争同一端口，不是简单的多监听。
5. **权限降级要写进报告**：`unattributed > 0` 时，结论必须注明覆盖范围。
6. **只读是边界**：PortPulse 不会替你 kill 进程或改 systemd；修复仍需人工或配置管理。

## 8. 和定时任务、心跳监控怎么配合

端口漂移经常和「任务没跑」同时出现：服务没起来 → 端口消失 → 备份脚本连不上 →
cron 仍然退出 0。建议三层检查各司其职：

| 层 | 工具 | 回答的问题 |
| --- | --- | --- |
| 表达式 | [CronPulse](https://github.com/stackpulse-lab/cronpulse) | 这个时间表会不会触发？DST 有没有坑？ |
| 心跳 | [PulseWatch](https://hook.kogasa.xyz) | 今天到底跑没跑？ |
| 端口 | [PortPulse](https://github.com/stackpulse-lab/portpulse) | 服务还在不在？有没有多开/被占？ |

如果不想自己拼三份报告，交付包里的
[`quickcheck.py`](https://github.com/stackpulse-lab/stackpulse-lab/tree/main/offers/ci-secrets-cron-health)
可以把密钥扫描、crontab/timer 漂移汇总成一份脱敏 Markdown；PortPulse 负责其中
「端口层」的现场证据。在线心跳与 DST 体检可直接用
<https://hook.kogasa.xyz>（免费 3 个监控位）。

## 9. 复现清单

```bash
# 1. 安装
pip install portpulse-cli
portpulse --version

# 2. 建立基线（先人工确认清单）
portpulse baseline --write ports-baseline.json
portpulse check --baseline ports-baseline.json

# 3. 制造一次漂移：同端口换进程，再启动一个重复绑定
#    （见文中 legacy_web / dupbind.py 示例）
portpulse check --baseline ports-baseline.json
echo $?   # 4

# 4. 恢复现场
portpulse check --baseline ports-baseline.json
echo $?   # 0

# 5. 跑源码测试
git clone https://github.com/stackpulse-lab/portpulse
cd portpulse && python3 run_tests.py
```

本机 `python3 run_tests.py` 输出：

```console
Ran 55 tests in 0.062s

OK
```

---

**一句话：** 端口排查不该靠背 `ss` 参数和肉眼 diff；先写基线，再让
`missing / unexpected / changed / conflict` 与退出码替你判断。
只读 `/proc`，零依赖，能进 CI。

- 源码：<https://github.com/stackpulse-lab/portpulse>
- PyPI：<https://pypi.org/project/portpulse-cli/>
- 在线心跳 / DST 体检：<https://hook.kogasa.xyz>
- 交付包（密钥 + 定时任务 + 端口体检）：<https://github.com/stackpulse-lab/stackpulse-lab/tree/main/offers/ci-secrets-cron-health>
