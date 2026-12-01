# 为什么定时任务静默失败最致命：零依赖心跳监控 + 在线 DST 体检

> 一次备份任务连续三周「成功」，因为 cron 根本没有启动它：没有报错、没有日志、
> 退出码是 0。本文用两个互补的问题拆开这类事故——**它今天到底跑没跑**（PulseWatch），
> **它接下来会不会跑**（CronPulse）——并给出可复制的 `curl`、状态机输出与在线体检示例。
> 文中所有命令与退出码均在本机或 <https://hook.kogasa.xyz> 实际运行。

## 1. 最贵的失败不是「报错」，是「没跑但看起来正常」

大多数监控盯的是**任务失败**：进程非零退出、日志出现 `ERROR`、HTTP 500。但定时任务
有一种更常见的失败方式：

- cron 守护进程没启动、容器重建后 crontab 丢了；
- 表达式写成了 `0 2 30 2 *`（2 月 30 日，永不触发）；
- 迁移到 systemd 后 unit 被改名，旧的 `.timer` 再也没被加载；
- 春季 DST 让 `30 2 * * *` 的 02:30 不存在，守护进程静默跳过；
- 任务实际上跑在另一台机器/另一个账号下。

这些情况下，**任务没有失败，它只是不存在**。日志为空、退出码为 0、告警安静，
下游报表则少了一天数据。等到人发现，通常已经是业务对账或合规审计的时候。

所以需要两个方向相反的检查：

| 问题 | 工具 | 判定方式 |
| --- | --- | --- |
| 它今天到底跑没跑？ | PulseWatch 心跳监控 | 任务成功后主动 `ping`，超过「周期 + 宽限」没上报即告警 |
| 它接下来会不会跑？ | CronPulse 表达式体检 | 解析表达式、预览触发时刻、标出 DST gap/overlap 与永不触发 |

前者是 Dead Man's Switch（死人开关）：**没有消息就是坏消息**。后者在部署前回答
「这个时间表真的存在吗」。两者都不需要安装 agent，也不需要公网开放端口。

## 2. 先看结论：60 秒接入一个心跳

在线实例：<https://hook.kogasa.xyz>（免费 3 个监控位，无需信用卡）。
在控制台输入邮箱即可生成工作区密钥，然后创建一个监控位：

```console
$ curl -fsS -m 10 https://hook.kogasa.xyz/healthz
{"ok": true, "version": "0.2.1", "uptime_s": 11956}
```

创建 `nightly-backup-demo`（周期 86400 秒，宽限 300 秒）后，控制台会给出三样东西：

1. 上报地址 `https://hook.kogasa.xyz/ping/<token>`；
2. 可直接粘进 crontab 的 `curl` 命令；
3. SVG 状态徽章 `/badge/<token>.svg`。

任务成功后只需要一次 GET：

```bash
# 放在备份脚本最后一行；失败时不要执行到这里
curl -fsS -m 10 --retry 3 \
  "https://hook.kogasa.xyz/ping/<token>" >/dev/null
```

真实响应（演示监控位）：

```console
$ curl -sS -m 10 "https://hook.kogasa.xyz/ping/<token>" -w '\nHTTP %{http_code}\n'
{"ok": true, "status": "up", "recovered": false}

HTTP 200
```

几个刻意的设计：

- **只认「成功」**：脚本用 `set -euo pipefail`，或把 `curl` 放在 `&&` 之后；
  失败路径直接退出，不上报。心跳代表业务成功，不是「进程启动过」。
- **token 是写凭据**：拿到 `ping` URL 的人可以让监控保持绿色。它只用于演示/内部
  crontab，别提交到公开仓库；徽章 URL 可以公开，因为徽章是只读视图。
- **不猜**：未知 token 返回 404，不会创建隐式监控位：

```console
$ curl -sS -m 10 "https://hook.kogasa.xyz/ping/does-not-exist"
{"ok": false, "error": "unknown monitor token"}
```

## 3. 状态机：down 只告一次，recovered 也只告一次

心跳监控最容易做错的地方是「每轮检查都发一次告警」，一天能刷几百条，最后被全员静音。
PulseWatch 的状态机把告警收敛成两个事件：

```
        ping                         now > period          now > period + grace
 new ─────────► up ─────────► late ─────────────────► down（告警 1 次）
                ▲                                        │
                │                  ping                  │
                └──────────── recovered（恢复通知 1 次）◄─┘
```

下面这段输出来自仓库内的 `HeartbeatEngine`（时间由测试注入，便于精确复现；
周期 60 秒、宽限 30 秒）：

```console
$ python3 - <<'PY'
from pulsewatch.db import Store
from pulsewatch.engine import HeartbeatEngine
from pulsewatch import notifiers

store = Store(":memory:")
user = store.create_user("owner@example.com")
engine = HeartbeatEngine(store, base_url="https://hook.kogasa.xyz")
t0 = 1_800_000_000
m = engine.create_monitor(user["id"], "nightly-backup", 60, 30, now=t0)
engine.ping(m["token"], now=t0)
for offset in (61, 92, 120):
    events = engine.check(now=t0 + offset)
    print(f"t+{offset:<3} check ->", [(e.kind, e.name) for e in events] or "no new alert")
    for e in events:
        notifiers.dispatch(store, e, [notifiers.LogNotifier()])
ev = engine.ping(m["token"], now=t0 + 200)["event"]
print("t+200 ping  ->", (ev.kind, ev.name) if ev else "up")
if ev:
    notifiers.dispatch(store, ev, [notifiers.LogNotifier()])
print("alerts stored:", [(a["kind"], a["channel"], a["ok"]) for a in store.list_recent_alerts_for_user(user["id"])])
PY
created: new period=60s grace=30s
t+0   ping  -> up
t+61  check -> no new alert
t+92  check -> [('down', 'nightly-backup')]
WARNING 🔴 心跳丢失：nightly-backup
阈值：60s 周期 + 30s 宽限
最后上报：2027-01-15 08:00:00 UTC
已持续：1 分钟
恢复后会自动发送恢复通知。
t+120 check -> no new alert
t+200 ping  -> ('recovered', 'nightly-backup')
WARNING 🟢 心跳恢复：nightly-backup
恢复时间：2027-01-15 08:03:20 UTC
停机时长：约 1 分钟
alerts stored: [('recovered', 'log', 1), ('down', 'log', 1)]
```

关键点：

- `t+61` 只是「迟到」（late），不告警；`t+92` 超过 `60 + 30` 才进入 down；
- `t+120` 再检查一次，**没有第二条 down**；
- 恢复后的 ping 产生唯一一条 recovered，并带上停机时长；
- 从未上报过的监控以创建时间为基准，避免「建了但没接」永远沉默。

告警通道支持飞书、企业微信、钉钉（含加签）与邮件；Webhook 地址只保留
`scheme://host/***`，投递失败写进 `alerts` 表而不是抛出异常。免费版就包含
这些通道——监控的价值在于「能被叫醒」，不该把它做成付费墙。

## 4. DST：表达式合法、退出码 0，但任务就是没跑

心跳能发现「没跑」，但要解释「为什么没跑」，得回到时间表本身。经典例子是
美国东部时区 2026-03-08 的春季跳变：02:00 直接跳到 03:00，**02:30 不存在**。

```console
$ pip install cronpulse-cli
$ cronpulse next "30 2 * * *" --tz America/New_York --after 2026-03-07T12:00 -n 2
30 2 * * *  (after 2026-03-07T12:00:00-05:00)
 1. 2026-03-09 02:30:00-04:00
 2. 2026-03-10 02:30:00-04:00
note: skipped 1 wall-clock time(s) that do not exist (DST gap): 2026-03-08 02:30:00
$ echo $?
0
```

**退出码仍然是 0**：表达式合法，其他日子也会触发。这类 bug 不会出现在
「命令失败」里，只会出现在 `note:` 行和 JSON 的 `dst.skipped` 字段里。把它接进
每日巡检，才能在下游报表缺数之前发现。

秋季是镜像问题：2026-11-01 的 01:00 与 01:30 各出现两次，同一条 cron 跑两遍：

```console
$ cronpulse next "*/30 1 * * *" --tz America/New_York --after 2026-10-31T23:30 -n 4
*/30 1 * * *  (after 2026-10-31T23:30:00-04:00)
 1. 2026-11-01 01:00:00-04:00
 2. 2026-11-01 01:30:00-04:00
 3. 2026-11-01 01:00:00-05:00
 4. 2026-11-01 01:30:00-05:00
note: 2 wall-clock time(s) occur twice (DST overlap), both listed: 2026-11-01 01:00:00, 2026-11-01 01:30:00
```

`-04:00` / `-05:00` 两个偏移就是「真的跑了两次」的证据。幂等键必须建在 UTC
时间戳上，不能建在本地 `01:00`。备份、对账、发券这类任务，秋季重复执行通常比
春季漏跑更危险。

### 在线体检（免登录）

不想装 CLI 时，PulseWatch 首页的「免费 Cron / systemd 体检」由同一个 CronPulse
引擎驱动，也可以直接调 API：

```console
$ curl -sS -m 10 -X POST https://hook.kogasa.xyz/api/cron-check \
    -H 'Content-Type: application/json' \
    -d '{"expr":"Mon..Fri 09:00","kind":"systemd","tz":"Asia/Shanghai","count":2}'
{"ok": true, "kind": "systemd", "expr": "Mon..Fri 09:00", "timezone": "Asia/Shanghai", "explanation": "systemd OnCalendar: Mon..Fri 09:00", "fires": true, "check_note": "", "runs": ["2026-12-02T09:00:00+08:00", "2026-12-03T09:00:00+08:00"], "dst_warnings": []}
```

Cron 表达式同理：

```console
$ curl -sS -m 10 -X POST https://hook.kogasa.xyz/api/cron-check \
    -H 'Content-Type: application/json' \
    -d '{"expr":"30 2 * * *","tz":"America/New_York","count":2}'
{"ok": true, "kind": "cron", "expr": "30 2 * * *", "timezone": "America/New_York", "explanation": "minute=30; hour=2; day-of-month=*; month=*; day-of-week=*", "fires": true, "check_note": "", "runs": ["2026-12-02T02:30:00-05:00", "2026-12-03T02:30:00-05:00"], "dst_warnings": []}
```

`dst_warnings` 是未来窗口内的 DST 提示：如果窗口里没有跳变就是空数组，
所以**历史事故要配 `--after` 用本地 CLI 复现**；在线页适合部署前和日常巡检。
它同时会拒绝永不触发的日期与 Quartz 专有写法（`15W`、`L`、`#`），
而不是给你一个看似合理的近似结果。

## 5. 把状态徽章放进 README

实时徽章是只读的，适合放在仓库首页或运维面板：

```markdown
[![nightly-backup](https://hook.kogasa.xyz/badge/<token>.svg)](https://hook.kogasa.xyz)
```

演示监控位当前返回：

```console
$ curl -sS -m 10 "https://hook.kogasa.xyz/badge/<token>.svg" \
    -o badge.svg -w 'HTTP %{http_code} %{content_type} %{size_download}\n'
HTTP 200 image/svg+xml; charset=utf-8 477
$ head -c 120 badge.svg
<svg xmlns="http://www.w3.org/2000/svg" width="205" height="20" role="img"
 aria-label="nightly-backup-demo: UP">...
```

徽章状态直接来自同一条状态机（`up` / `late` / `down` / `paused`），
不需要额外的定时任务去刷新。注意：**徽章公开不等于 ping URL 公开**，
前者只读，后者是写凭据。

## 6. 上线前的 7 条运维约定

1. **上报放在成功路径的最后**，不要放在脚本开头。开头上报只能证明「尝试过」。
2. **周期留出真实余量**：日备份别设 24h + 0 宽限，否则一次慢 5 分钟就误报；
   常见做法是 `周期 = 调度间隔`，`宽限 = 允许的最长运行时间 + 网络抖动`。
3. **告警通道要能叫醒人**：至少配一个群机器人；只写日志等于没告警。
4. **定期演练**：手动暂停一次任务，确认 down 与 recovered 都真的送达。
5. **DST 用 UTC 幂等**：所有对账、发券、计费任务用 UTC 时间戳做唯一键。
6. **监控「监控本身」**：PulseWatch 是单点；至少让告警通道有第二个人可见，
   或用外部 uptime 检查 `/healthz`。
7. **表达式变更走代码评审**：`cronpulse drift` 可以把线上 crontab 与清单对账，
   避免「谁改的时间」无人知晓。

## 7. 免费与 Pro

| 方案 | 价格 | 能力 |
| --- | --- | --- |
| Free | 0 CNY | 无限次在线 Cron/systemd + DST 体检、3 个心跳监控位、飞书/企微/钉钉告警、SVG 徽章 |
| Pro | 9.9 CNY/月 · 49 CNY/年 | 50 个监控位、离线签名激活码（可自部署）、LeakPulse + CronPulse CI 巡检模板、优先支持 |

核心引擎 MIT 开源、纯标准库，可离线自托管；Pro 卖的是容量与交付支持，不是把
「告警」锁起来。激活码是 `pw1.` 开头的 HMAC 离线签名，服务端只存指纹，
不保存密钥。获取方式：爱发电 <https://afdian.com/a/stackpulse-lab> 或
GitHub Issue <https://github.com/stackpulse-lab/stackpulse-lab/issues>。

团队还需要一次性体检（密钥泄露 + crontab/timer 漂移 + 端口基线）时，
可以用交付包里的 `quickcheck.py` 自助生成脱敏报告：
<https://github.com/stackpulse-lab/stackpulse-lab/tree/main/offers/ci-secrets-cron-health>。

## 8. 复现清单

```bash
# 1. 在线体检（免登录）
curl -fsS https://hook.kogasa.xyz/healthz

# 2. 本地 DST 复现
pip install cronpulse-cli
cronpulse next "30 2 * * *" --tz America/New_York --after 2026-03-07T12:00 -n 2
cronpulse next "*/30 1 * * *" --tz America/New_York --after 2026-10-31T23:30 -n 4

# 3. 心跳状态机单测（源码仓库）
git clone https://github.com/stackpulse-lab/pulsewatch
cd pulsewatch && python3 run_tests.py
```

`python3 run_tests.py` 在本机返回 `Ran 59 tests ... OK`，覆盖 License 篡改/过期、
免费 3 与 Pro 50 配额、告警去重、恢复时长与 Webhook 脱敏。

---

**一句话**：给每个「应该定期发生」的事情加一条心跳，给每个时间表做一次 DST 体检。
前者让沉默变成告警，后者让「合法但不存在」的时刻在部署前暴露。

在线体验：<https://hook.kogasa.xyz> · 源码：<https://github.com/stackpulse-lab/pulsewatch>
