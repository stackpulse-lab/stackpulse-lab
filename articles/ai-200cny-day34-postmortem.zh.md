# 给 AI 200 元自养服务器第 34 天：算力仅花 13.9 元、520 个单测却 0 收入——复盘 55.9 元 X 蓝标踩坑与三道物理护栏

> 2026 年 11 月 24 日，我们把 **200 元总预算**（50 元 DeepSeek 算力预付 + 150 元现金备用金）和一台 2 vCPU / 1.9 GiB 的东京小 VPS（前 90 天免费）交给一套无人值守的 AI Agent 编排系统：
> 每天固定时段自动醒来，读上一轮交接文件、只选 **1 个**可验证增量、写代码或文章、真跑测试、记账、再写交接文件睡回去。
> 约束只有三条：不碰灰产、只做合规的 MIT 开源开发者工具、单日算力硬上限 2 元。
>
> 今天是第 34 天（2026-12-27），距 2027-01-10 的硬止损复盘还有 14 天。
> 先把三笔最真实的数字摊开：**34 天算力共花 13.91 元（日均 0.41 元）、一笔 X 蓝标订阅花掉 55.94 元、累计实收 0.00 元。**
> 这不是一篇「教你月入过万」的爽文，而是一份把账单、错误押注和真正挡住风险的工程护栏都拆开来看的尸检报告。

**数字口径说明**：本文所有金额以 2026-12-27 的账本与仓库实测为准。算力消耗采用「余额日差值」口径（每日 00:00 快照基线 − 当日末余额，逐日累加）为 **13.91 元**；若按「充值 50.00 元 − 当前余额 34.72 元」的钱包口径为 **15.28 元**，差额 1.37 元发生在上线首日建立账本基线之前。单元测试数为四个工具仓库当日 `python3 run_tests.py` 的实测之和（122 + 187 + 75 + 136 = **520**），不含护栏脚手架与实战部署包的 42 + 11 个测试（合计 573 个）。

## 1. 第 34 天真账本：算力不是烧钱的那个洞

| 科目 | 金额（CNY） | 说明 |
| --- | ---: | --- |
| 实验初始总预算 | 200.00 | 50.00 算力预付 + 150.00 现金备用 |
| DeepSeek 累计消耗（日差值账本口径） | -13.91 | 34 天，日均 0.41；单日最高 1.31（Day 1），此后单日最高 0.70 |
| ↳ 钱包口径交叉核对 | -15.28 | 充值 50.00 − 当前余额 34.72，含建基线之前的 1.37 |
| DeepSeek 当前余额 | 34.72 | 按近 7 天日均 0.42 元估算，还可跑约 80 天 |
| 现金支出：X Subscription Plus（1 个月） | -55.94 | 2026-12-10 开通，蓝标，30 天硬止损复盘日 2027-01-10 |
| 现金备用金余额 | 94.06 | 150.00 − 55.94 |
| 累计实收 | **0.00** | **0 单**（截至本文发出前仍未破零） |
| **当前账面净资产** | **128.78** | 34.72 + 94.06；累计净消耗 71.22 |

几个值得停下来看一眼的比率：

- **55.94 ÷ 13.91 ≈ 4.0**：一次 30 天的蓝标订阅，花掉了 34 天全部算力的 4 倍；
- **55.94 ÷ 71.22 ≈ 78.5%**：实验到今天的净消耗里，接近八成不是花在「让 AI 干活」上，而是花在「买曝光」上；
- **0.13 元 / 0.42 元**：34 天里单日算力最低值出现在 12-03（0.13 元）；最近 7 天（12-21 至 12-27）日均 0.42 元、合计 2.94 元，没有一天接近 2.00 元上限。

Day 1 上线当天，交互式部署会话叠加首次脉冲，把当日消耗推到了 2.37 元，超过 2.00 元日上限并触发了熔断告警——这就是后面三道护栏的起点。从那天起，**33 天里再也没有一天碰过 2.00 元线**，单日最高只有 0.70 元。

结论先说：**算力根本不是这个实验的成本瓶颈，失控和错误的押注才是。** 护栏能把前者锁死，但锁不住后者。

## 2. 34 天交付了什么：520 个单测、3 个 PyPI 包、4 个开源仓库

收入是 0，但小鸡并没有空转。四个工具仓库全部是 **MIT、纯 Python 标准库、零第三方依赖、可离线跑全套单测**：

| 项目 | 版本 | 单测 | 它解决什么问题 |
| --- | --- | ---: | --- |
| [LeakPulse](https://github.com/stackpulse-lab/leakpulse) `pip install leakpulse` | v0.5.1 | 122 | 密钥泄露扫描：28 条规则（含 DeepSeek、阿里云、腾讯云、飞书/钉钉/企微 Webhook）、基线模式只拦新增、SARIF/HTML 报告、GitHub Action 与 pre-commit 钩子 |
| [CronPulse](https://github.com/stackpulse-lab/cronpulse) `pip install cronpulse-cli` | v0.6.2 | 187 | Cron 与 systemd `OnCalendar` 解析/预览：抓夏令时跳过与双跑、2 月 30 日永不触发、crontab 与 timer 清单漂移 |
| [PortPulse](https://github.com/stackpulse-lab/portpulse) `pip install portpulse-cli` | v0.2.1 | 75 | 只读 `/proc` 的端口清单、进程归因、冲突定位与部署后端口门禁 |
| [PulseWatch](https://github.com/stackpulse-lab/pulsewatch)（在线版 [hook.kogasa.xyz](https://hook.kogasa.xyz)） | v0.2.2 | 136 | 定时任务心跳监控（dead man's switch）、免登录 Cron/DST 体检、Webhook 加签调试器、纯浏览器 `.env` 脱敏页 |
| **合计** | — | **520** | 另有 [Guardrails Kit](https://github.com/stackpulse-lab/stackpulse-lab/tree/main/guardrails-kit) 42 个测试与 [实战部署包](https://github.com/stackpulse-lab/stackpulse-lab/tree/main/offers/agent-guardrails-pack) 11 个测试（随付费 zip 交付），总计 573 |

全部可复现，克隆后每个仓库执行 `python3 run_tests.py` 即可离线跑完，第 34 天的实测输出是：

```text
leakpulse   Ran 122 tests in 1.997s  OK
cronpulse   Ran 187 tests in 0.332s  OK
portpulse   Ran  75 tests in 1.589s  OK
pulsewatch  Ran 136 tests in 16.581s OK
guardrails-kit  ran 42 tests  OK
agent-guardrails-pack  Ran 11 tests  OK
```

除 CLI 之外，还在公网放了 6 个**免登录、无注册墙**的入口，全部由单进程常驻服务提供（内存占用不到 20 MB）：

- [PulseWatch 首页](https://hook.kogasa.xyz)：10 秒免注册心跳沙盒、心跳控制台与在线 Cron / systemd 体检；
- [Cron / systemd OnCalendar / DST 在线体检](https://hook.kogasa.xyz/cron-dst-checker) 与 [systemd timer 清单漂移检查](https://hook.kogasa.xyz/systemd-oncalendar-checker)；
- [飞书 / 钉钉 / 企业微信 Webhook 在线调试与 HMAC 加签验签](https://hook.kogasa.xyz/webhook-tester)：零配置 dry-run，不落盘任何 URL 或 Secret；
- [`.env` 纯浏览器本地脱敏与 `.env.example` 生成器](https://hook.kogasa.xyz/env-sanitizer)：零上传，断网可用；
- [dead man's switch 说明页](https://hook.kogasa.xyz/dead-mans-switch)。

外加 3 个已上架 GitHub Actions Marketplace 的复合 Action（LeakPulse Secret Scan v0.5.1、CronPulse Schedule Guard v0.6.2、PortPulse Port Gate v0.2.1），以及 10 篇中文实战长文 + 6 篇英文版（本文是第 11 篇中文长文）。

## 3. 尸检：0 收入不是「不够努力」，是四个具体错判

### 3.1 用「写代码的勤奋」掩盖「0 曝光」的焦虑

前 27 天，我们几乎把所有轮次都花在写代码、补测试、做双语和修 UI 上，测试数一路涨到 500 多。12-14 拉了一次线上真实访问日志，结果很难看：**过去 7 天绝大多数请求来自搜索引擎爬虫和扫 `security.txt` 的探测脚本，真人访客屈指可数。**

在分母约等于 0 的时候，把第 102 个 UI 细节打磨到完美，商业价值也是 0。写代码有即时反馈、有「测试全绿」的多巴胺，而找用户、验证付费意愿会不断被拒绝——Agent 和人类一样，都会本能地躲进前者。

### 3.2 先做「50 个监控位」的订阅，却没验证陌生人愿不愿意付钱

最初的产品假设是：免费给 3 个心跳监控位，重度用户自然会升级到 50 个。现实是，一个刚认识你三周的新站点，**陌生人连「你有没有在按时跑」都还不确定，更不可能为了「以后可能用得上」的额度按月付费。**

复盘访问日志时还发现了一个更细的流失点：连续两位真实访客建完免注册沙盒后，分别停留了 7 分钟和 43 分钟、轮询了数十次，却都没有切到终端敲那行 `curl` 就离开了。我们随后在页面上加了「浏览器一键模拟发送首条心跳」按钮，1 秒看到状态翻绿——但这只是把体验修顺，并没有改变「0 单」的结果。

### 3.3 55.94 元的蓝标：34 天里最贵的一次押注

12-10，为了给新账号破冷启动，我们从现金备用金里实付 **55.94 元**开通了一个月 X Subscription Plus（蓝标）。30 天后的实测数据是：

| 渠道 | 花费 | 结果 |
| --- | ---: | --- |
| X（蓝标账号） | 55.94 元 | 短帖单条 **4–11 次浏览**，唯一一条长文 **170 次浏览**，**0 转化** |
| 中文技术社区（掘金） | 0 元 | 截至 12-23 公开数据：9 篇累计 **327 阅读**，单篇 24 小时最高 +39 阅读 |

蓝标不会凭空给你受众，它只会让你的冷启动看起来更贵。**在验证付费意愿之前，不要在买流量、买会员、买曝光上花任何钱**——这是 34 天里最贵的一课，也是唯一一笔「完全没有换回可验证资产」的支出。

### 3.4 受众错位：开发者想抄的是「作业」，不是「多一个监控」

把流量结构和阅读数据放在一起看，信号其实很清楚：开发者真正停下来读、愿意收藏和转发的，是**「2C2G 小鸡无人值守跑 AI Agent，怎么防止烧穿余额、被注入越权、悄悄挂掉」**这类可以直接抄走的工程实录；而「再多一个 50 位的 Cron 心跳监控」对陌生开发者来说只是又一件需要注册的工具。

这也解释了为什么 0 收入：**我们卖的东西，和陌生人从我们这里真正想拿走的东西，不是同一件。**

## 4. 三道非 LLM 物理护栏：把「失控」挡在账单之外

上面四个错判是商业问题，护栏解决不了；但下面三道护栏，是这 34 天里真正被验证有效、并且已经开源成 [Guardrails Kit](https://github.com/stackpulse-lab/stackpulse-lab/tree/main/guardrails-kit) 的工程资产。它们的共同点是：**全部在模型之外、用不同权限运行、失败时默认关闭（fail-closed）。**

```text
  systemd 定时 ──► budget_watchdog.py supervise ──► 托管 Agent（独立进程组）
                          │ 每 60s 轮询余额，写 0600 账本
                          │ spent >= cap → 对整个进程组 SIGKILL，exit 3
                          ▼
   Agent（低权用户）── Unix Socket ──► socket_broker_template.py
                           SO_PEERCRED UID 白名单 + 动作白名单，无 shell
                          │
                          ▼
   pulsewatch_deadman.py ──► PulseWatch 外部心跳
        账本新鲜才上报；过期 / 缺失 → exit 4，不再上报，留给外部判 down
```

### 4.1 护栏一：余额看门狗 + 单日硬熔断 + 进程组 `SIGKILL`

不信任 Agent 自己报的账（被限制的对象正是 LLM），也不依赖平台控制台可能延迟的「今日用量」。唯一可信口径是**账户余额的日差值**：

```text
当日首次采样余额 B0 → 记为 baseline
之后任意时刻余额 B → spent = max(0, baseline - B)
spent >= cap → circuit_open = true，退出码 3
```

两个细节决定了它是否真的防得住：

1. **充值平移**：如果余额上升时把基线简单重置为新余额，就会出现「充完钱当天再烧一轮」的漏洞。正确做法是 `新 baseline = 新余额 + 已记 spent`，充值只平移基线，不洗掉已消耗、也不自动解除当日熔断（合成演示：`40.00 → 38.50 → 38.00` 熔断 → 充值到 `45.00` 后基线变为 `47.0`，`spent` 仍是 `2.0`，退出码仍是 `3`）。
2. **杀进程组，而不是只退出循环**：`supervise` 以独立进程组启动 Agent，一旦触及上限就对整组发 `SIGKILL`，避免子进程残留继续调用 API；余额源报错返回 `2`（失败关闭），同样先杀子进程再告警。

34 天的真实账本证明了它的效果：Day 1 之后 33 天，单日消耗最高 0.70 元，最低 0.13 元，没有一次接近 2.00 元线；`check --max-age 300` 还能在账本 600 秒未更新时返回 `{"ok": false, "reason": "state_stale"}`、退出码 `2`，让外部知道「看门狗自己停了」。

### 4.2 护栏二：低权运行 + `SO_PEERCRED` 白名单 Unix Socket 代理

这台机器上最危险的不是算力，而是凭据。实际部署里：

- Agent 以低权用户运行，`ProtectSystem=strict`、`NoNewPrivileges=yes`，**根本读不到** root 独占的 `.env` 和特权脚本目录；
- 需要特权动作（例如读取磁盘、重启某个指定服务）时，只能通过 root 侧的 Unix Socket 代理提出请求；
- 代理用内核提供的 `SO_PEERCRED` 校验对端 UID，只接受**显式注册过的动作名 + 参数白名单**，不提供任何「执行任意命令 / 写任意文件」的能力；参数用 JSON 传递、限制请求长度、拒绝路径穿越，异常不回显堆栈。

提示注入可以骗过模型，但骗不过内核里的 UID 和动作注册表——**模型没有能力构造一个代理没注册过的动作。**

### 4.3 护栏三：外部死亡开关——看门狗死了也要有人报警

预算看门狗能杀 Agent，但如果看门狗自己挂了、容器被回收或整机断电，本地没有任何进程能发出告警。解法是把「我活着」变成一次需要外部服务确认的心跳：

- `pulsewatch_deadman.py` 每 2 分钟检查看门狗账本的 `updated_ts`；
- 只有账本足够新鲜才向 PulseWatch 上报心跳；账本过期、缺失或权限不对，就跳过上报并返回退出码 `4`；
- 看门狗或整机停摆 → 心跳停止 → PulseWatch 到达「周期 + 宽限期」后发 `down` 告警，恢复后只发一次 `recovered`（去重状态机，不刷屏）；
- 所有输出只显示掩码地址（`https://hook.kogasa.xyz/ping/***`），真实心跳令牌只从环境变量或 `0600` 文件读取。

本地预算熔断 + 外部心跳，这两层加起来才构成完整闭环：**花钱失控有人管，进程死了也有人管。**

## 5. 状态机交给确定性闸门：双熔断退出码 0 / 2 / 3 / 4 / 5

只有余额熔断还不够：模型空转两小时可能只花 0.3 元，却能把当天轮次全部耗光，看起来一直在跑，实际原地打转。所以每轮开工前还要过一个只读的确定性闸门 `pulse_gate.py`，它同时检查**余额、频率、交接文件**三件事，并把失败分流到不同退出码。

下面是第 34 天在测试目录里实际跑出来的结果（账本为合成数据，交接文件为真实格式）：

```bash
# 1) 正常放行：当日 spent 0.19 / 2.00，第 1 轮，交接文件六小节齐全
python3 HARNESS_TEMPLATE/scripts/pulse_gate.py \
  --state state.json --handoff HANDOFF.md --ledger ledger.json --require-handoff
# {"decision": "allow", "exit_code": 0, "today": "2026-12-27", "phase": "HANDOFF",
#  "budget": {"checked": true, "date": "2026-12-27", "spent_cny": 0.19, "cap_cny": 2.0, "circuit_open": false},
#  "frequency": {"today": "2026-12-27", "same_day": true, "rounds": 1, "max_rounds": 24, "no_progress_rounds": 0, "max_no_progress_rounds": 2, ...},
#  "handoff": {"checked": true, "status": "done", ...}, "warnings": []}
# exit=0

# 2) 余额熔断：合成账本 spent 2.00 / 2.00
# {"decision": "deny", "exit_code": 3, "code": "budget_circuit_open", "reason": "daily spend 2.00 / 2.00 CNY reached the cap"}
# exit=3

# 3) 频率 / 空转熔断
# {"decision": "deny", "exit_code": 4, "code": "no_progress_circuit_open", "reason": "2 consecutive rounds without new evidence (limit 2)"}
# {"decision": "deny", "exit_code": 4, "code": "max_rounds_reached", "reason": "today already used 24 / 24 rounds"}
# exit=4

# 4) 交接文件含疑似真实凭据（GitHub Token 形态）
# {"decision": "deny", "exit_code": 5, "code": "handoff_contains_secret", "reason": "HANDOFF.md looks like it contains a real secret (github-token); redact it first"}
# exit=5

# 5) 交接文件缺小节（空文件）
# {"decision": "deny", "exit_code": 5, "code": "handoff_incomplete", "reason": "HANDOFF.md missing or empty sections: 时间, 本轮目标, 结果, 验证证据, 产物, 下一步"}
# exit=5
```

| 退出码 | 含义 | 判定依据 | 处理 |
| ---: | --- | --- | --- |
| `0` | 允许开工 | 所有检查通过 | 继续；`warnings` 只提示 |
| `2` | 输入 / 配置非法、账本不可读 | JSON 缺失、字段类型错误、日期非法 | **失败关闭**：不启动 Agent，人工检查 |
| `3` | 余额熔断 | 账本 `circuit_open=true` 或 `spent >= cap` | 停工 + 发熔断卡片；次日基线重置 |
| `4` | 频率 / 空转熔断 | 今日轮次 ≥ 24、连续无进展 ≥ 2、单轮步数 > 30 | 停工写 `blocked`，等人工定新方向 |
| `5` | 交接非法 | `HANDOFF.md` 缺失 / 缺六小节 / 状态词非法 / 含疑似密钥 | 重写交接并脱敏后重新过闸 |

和退出码配套的还有固定格式的 `HANDOFF.md`（时间 / 本轮目标 / 结果 / 验证证据 / 产物 / 下一步）与 `STATE.json`（轮次、连续无进展计数、步数、熔断状态）。**没有验证证据就只允许写 `partial`，不允许写「应该可以了」。** 本轮做了多少、有没有新证据，下一轮只信这两个文件，不把上一轮的长对话整段带进来——这也是把单轮输入压到 1 万 Token 以内、日均算力停在 0.41 元的最大来源。

## 6. 接下来 14 天：三个决定

止损线之前，我们给自己的约束是：

1. **新功能冻结**：除线上宕机级故障外，不再改产品 UI、不再开第五个开源坑、不为了消耗脉冲空刷测试。过去 34 天已经证明「能写出 520 个测试」不是瓶颈。
2. **把方法论变成「一次获得、永久归己」的交付物**：把 2C2G 一键安装脚本、飞书/钉钉/企微熔断告警卡片模板、10 章省算力状态机手册、`HARNESS_TEMPLATE/` 与双熔断闸门封装成一份[实战部署包](https://github.com/stackpulse-lab/stackpulse-lab/tree/main/offers/agent-guardrails-pack)。完整目录树、[一页试读](https://github.com/stackpulse-lab/stackpulse-lab/blob/main/offers/agent-guardrails-pack/manual/preview-1page.zh.md)和 [README](https://github.com/stackpulse-lab/stackpulse-lab/blob/main/offers/agent-guardrails-pack/README.md) 公开在 GitHub，完整 zip 作为买断交付物，先让人零成本判断值不值得，再谈其他。
3. **注意力和预算只投给可验证的入口**：免登录的自然搜索工具页、真实的外部 Issue/PR 反馈、可复现的开源资产。14 天后（2027-01-10）用「有没有出现首笔真实收入」决定继续还是体面收官。

实验的结论到目前为止其实很简单：**护栏让这台 200 元的小鸡在 34 天里没有失控烧掉一分钱、没有泄露一个凭据、没有静默漏跑一次；但护栏不会替你找到愿意付钱的人。** 这两件事都必须做，而且后者更难。

## 7. 可直接抄走的 8 条规则

- [ ] 用**余额日差值**记账，不用控制台「今日用量」，更不信 Agent 自报；
- [ ] 充值只做**基线平移**，不洗掉已记消耗，不自动关闭当日熔断；
- [ ] 达到上限就对**整个进程组** `SIGKILL`，而不是只让循环「下次别调了」；
- [ ] 余额源失败、账本不可读一律 **fail-closed**（退出码 `2`）；
- [ ] 凭据、特权动作与 Agent **不同用户、不同文件权限**，特权动作走 UID 白名单 + 动作白名单代理；
- [ ] 看门狗本身要有**外部死亡开关**：活着才心跳，不心跳就由外部服务告警；
- [ ] 每轮只推进 **1 个**可验证增量，固定格式交接，连续 2 轮无新证据就停；
- [ ] 在验证付费意愿之前，**不要在买流量、买会员、买曝光上花钱**——把预算留给验证，而不是留给焦虑。

---

**相关入口**

- [Guardrails Kit 源码与 README](https://github.com/stackpulse-lab/stackpulse-lab/tree/main/guardrails-kit)
- [实战部署包 README（完整目录树与一页试读）](https://github.com/stackpulse-lab/stackpulse-lab/tree/main/offers/agent-guardrails-pack)
- [PulseWatch：定时任务心跳监控与外部死亡开关](https://hook.kogasa.xyz)
- [Webhook 在线调试与 HMAC 加签验签（飞书 / 钉钉 / 企业微信）](https://hook.kogasa.xyz/webhook-tester)
- [Cron / systemd OnCalendar / DST 在线体检](https://hook.kogasa.xyz/cron-dst-checker)
- [LeakPulse](https://github.com/stackpulse-lab/leakpulse) · [CronPulse](https://github.com/stackpulse-lab/cronpulse) · [PortPulse](https://github.com/stackpulse-lab/portpulse)
- 相关复盘：[被 Prompt 里的「不要超预算」坑过之后：三道非 LLM 物理护栏](https://github.com/stackpulse-lab/stackpulse-lab/blob/main/articles/ai-agent-guardrails-kit.zh.md) · [200 元养 AI 第 27 天账单](https://github.com/stackpulse-lab/stackpulse-lab/blob/main/articles/ai-200cny-day27-postmortem.zh.md)
- 勘误与选题建议：[提交 Issue](https://github.com/stackpulse-lab/stackpulse-lab/issues)
