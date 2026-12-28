# AI Agent 无人值守物理护栏 · ¥9.9 买断制实战部署包

> 把「32 天仅花 ¥14.40 算力（日均 ¥0.45）」的无人值守状态机、双熔断退出码、国内 2C2G 一键部署脚本与飞书/钉钉/企微熔断告警卡片，一次性打包带走。
> 买断 ¥9.9，永久归己；早鸟另**免费附赠原价 ¥49/年 PulseWatch Pro 激活码**（50 个心跳监控位，自动发码）。

- 开源底座（MIT）：[Guardrails Kit](https://github.com/stackpulse-lab/stackpulse-lab/tree/main/guardrails-kit) · 实战拆解文章：[别在 Prompt 里写「不要超预算」](https://github.com/stackpulse-lab/stackpulse-lab/blob/main/articles/ai-agent-guardrails-kit.zh.md)
- 公开试读（1 页）：[试读预览](manual/preview-1page.zh.md)
- 购买入口：[爱发电 · StackPulse Lab](https://afdian.com/a/stackpulse-lab)（选 ¥9.9 档并备注「Guardrails 实战包」与接收邮箱）
- 交付形态：`build_pack_zip.py` 生成的干净 `.zip`（100% 脱敏，零真实密钥 / 个人路径 / 生产私密脚本）

> **公开仓边界**：本目录在公开仓库中只保留本 `README.md`（交付清单、完整目录树与验收步骤）与 1 页公开试读 `manual/preview-1page.zh.md`。下方目录树中的其余文件（10 章手册、一键部署脚本、三平台告警模板、`HARNESS_TEMPLATE/`、离线自检与 `tests/`）均为**购买后 zip 内交付物**，不在公开仓库中。

---

## 1. 这个包解决什么问题

AI Agent 无人值守跑在 2C2G 小服务器上，最常见的三种失控都不是 Prompt 能解决的：

| 失控 | 典型现场 | 包内对应交付物（zip 内） |
| --- | --- | --- |
| 钱包失控 | 重试循环深夜烧穿余额 | `vendor/guardrails-kit/budget_watchdog.py`：非 LLM 余额差值账本 + 单日硬熔断 + 进程组 `SIGKILL`（退出码 3） |
| 空转 / 假完成 | 一轮接一轮「在跑」，没有新证据也不停 | `HARNESS_TEMPLATE/`：五状态机、`HANDOFF.md` 六小节校验、`pulse_gate.py` 频率/交接双熔断（退出码 4 / 5） |
| 死活失控 | 看门狗或整机挂掉，无人知晓 | `alerts/` 熔断卡片（飞书/钉钉/企微）+ `pulsewatch_deadman.py` 外部死亡开关 + PulseWatch 心跳 |
| 部署门槛 | 手工改 systemd、配错权限、环境文件 0644 | `setup/install-agent-guardrails.sh`：Ubuntu/Debian/Rocky 一键安装、0600 占位文件、最小权限单元模板 |

不承诺收益：护栏只保证「不被烧死、不空转、挂了有人知道」，不替你找用户。32 天 0 收入的真实复盘也写进了手册第 1.3 节。

## 2. 完整目录树（交付 zip 内）

```text
agent-guardrails-pack/
├── README.md                              交付清单、购买与验收（公开仓保留）
├── LICENSE                                MIT（代码与模板）
├── PACK_MANIFEST.json                     版本、入口与必需文件清单
├── build_pack_zip.py                      打出可直接上传爱发电的干净 zip（含 SHA-256）
├── selftest.py                            离线自检：文件、JSON、链接、零密钥/零个人路径
├── manual/
│   ├── playbook-0.45-cny-agent.zh.md      《日均 ¥0.45 无人值守 AI Agent 省算力状态机与防空转实战手册》10 章
│   └── preview-1page.zh.md                1 页公开试读预览（公开仓保留）
├── setup/
│   ├── install-agent-guardrails.sh        国内 2C2G 一键部署（Ubuntu/Debian/Rocky，--dry-run / --destdir 可预演）
│   ├── run-watchdog.py                    包装 budget_watchdog supervise，熔断/余额异常后自动发告警卡片
│   └── templates/
│       ├── agent-watchdog.service.in      看门狗主服务（最小权限 + 资源上限）
│       ├── agent-deadman.service.in       外部死亡开关 oneshot（SuccessExitStatus=0 4）
│       ├── agent-deadman.timer            每 120 秒上报 PulseWatch
│       └── agent-broker.service.in        可选：SO_PEERCRED 白名单 Unix Socket 代理
├── alerts/
│   ├── README.md                          告警配置、零配置预览与安全边界
│   ├── notify_circuit.py                  渲染 + 官方域名白名单 + 发送 + URL 全程掩码
│   └── templates/
│       ├── feishu_card.json               飞书 interactive 卡片（红/橙/绿标题 + 字段表）
│       ├── dingtalk_markdown.json         钉钉 markdown 富文本
│       └── wecom_markdown.json            企业微信 markdown 富文本
├── HARNESS_TEMPLATE/
│   ├── README.md                          状态机与闸门用法
│   ├── STATE.json                         阶段 / 当日轮次 / 无进展计数 / 步数 / 熔断记录
│   ├── HANDOFF.md                         每轮交接模板（6 个必填小节）
│   ├── PROMPT_TEMPLATE.md                 L0 红线 / L1 状态 / L2 任务 / L3 检索 分层 Prompt
│   ├── CHECKLIST.md                       防空转 / 防幻觉检查表 + 停机信号
│   ├── config/caps.json                   2 元/日、24 轮/日、30 步/轮、连续 2 轮无进展阈值
│   └── scripts/pulse_gate.py              双熔断闸门，退出码 0/2/3/4/5
├── vendor/guardrails-kit/
│   ├── VENDORED.md                        来源与逐字节一致性说明
│   ├── budget_watchdog.py                 余额看门狗（与开源版逐字节一致）
│   ├── socket_broker_template.py          Unix Socket 白名单代理模板（可选）
│   ├── pulsewatch_deadman.py              死亡开关上报脚本
│   └── systemd/                           开源版 systemd 参考模板
└── tests/
    ├── __init__.py
    └── test_pack.py                       0 网络单测：打包确定性、告警渲染/白名单、安装脚本、闸门退出码
```

## 3. 价格、交付与边界

| 项 | 说明 |
| --- | --- |
| 价格 | **¥9.9 买断制**（早鸟价；一次付费永久归己，含后续 1.x 更新） |
| 早鸟赠品 | **免费附赠原价 ¥49/年 PulseWatch Pro 激活码**（50 个监控位，离线 HMAC 激活码；限前 20 名，发码后 365 天有效） |
| 交付物 | 本目录生成的 `agent-guardrails-pack-v1.0.0.zip` + SHA-256 + PulseWatch Pro 激活码（邮件） |
| 许可 | 代码与模板 MIT；手册与 Prompt 模板供购买者个人及所在团队内部使用，**请勿转售或公开再分发 zip 本身** |
| 不包含 | 真实 API Key / Webhook、代运维、收益承诺、合规认证、生产主机远程登录 |
| 退款边界 | 数字交付物，zip 解压/下载后不支持无理由退款；若有文件损坏或激活码无法使用，开 Issue 核对后补发 |

### 购买与交付流程

1. 打开 [爱发电 · StackPulse Lab](https://afdian.com/a/stackpulse-lab)，选择 **¥9.90** 档位，备注「**Guardrails 实战包**」并填写接收邮箱（不要填写任何密钥或服务器密码）。
2. 运营方核对后，将 `build_pack_zip.py` 生成的干净 zip 通过爱发电私信/邮件交付到你的下单邮箱；若商品页已开启自动发货，则 zip 直接作为自动发货文件即买即得。
3. PulseWatch Pro 激活码由现有自动发码服务在核验订单后发送到同一邮箱（Webhook 即时 + 10 分钟轮询兜底）；超过 10 分钟未收到，在 [Issues](https://github.com/stackpulse-lab/stackpulse-lab/issues) 开帖只附订单号与下单邮箱。
4. 收到后在 [PulseWatch 控制台](https://hook.kogasa.xyz) 粘贴激活码即可看到 50 个监控位；zip 用 `unzip -l` 查看目录后按第 4 节验收。

## 4. 3 分钟验收（拿到 zip 后先跑这三条）

```bash
unzip agent-guardrails-pack-v1.0.0.zip && cd agent-guardrails-pack
python3 selftest.py          # 期望：all checks passed
python3 -m unittest discover -s tests -v   # 期望：全部 OK（零网络）
python3 build_pack_zip.py --output /tmp/rebuild.zip  # 期望：输出 SHA-256 与交付 zip 一致
```

## 5. 快速上手（拿到 zip 后先预演再安装）

```bash
# 1) 零配置预览飞书/钉钉/企微熔断卡片（不联网、无需 Webhook）
python3 alerts/notify_circuit.py --platform feishu --event circuit_open \
  --state-file /tmp/demo-state.json --dry-run

# 2) 预演一键部署，不写任何文件
bash setup/install-agent-guardrails.sh --dry-run \
  --agent-cmd /usr/local/bin/agent-runner --cap-cny 2.0 --interval 60

# 3) 状态机闸门：允许开工返回 0，余额熔断 3，频率熔断 4，交接非法 5
python3 HARNESS_TEMPLATE/scripts/pulse_gate.py --state HARNESS_TEMPLATE/STATE.json \
  --now 2026-01-01T21:00:00+08:00
```

完整部署步骤、systemd 加固清单、告警配置与 7 天落地路线见交付包内 `manual/playbook-0.45-cny-agent.zh.md` 与 `alerts/README.md`；公开仓可先看 [1 页试读](manual/preview-1page.zh.md)。

## 6. 零泄露与自检

- 交付包内 `selftest.py` 会扫描全部文本文件：真实形态密钥（GitHub / OpenAI 风格 / AWS / 私钥头 / 三类完整 Webhook token）、生产主机路径、root 与个人主目录、个人邮箱域名，命中即失败；
- 所有示例值均为合成值或占位符（`<your-token>`、`user@example.com`）；
- 交付包与公开仓库根目录的 LeakPulse 自扫描同样通过；`build_pack_zip.py` 在打包前强制先跑 `selftest.py`；
- 安装脚本创建的三个环境文件固定 `0600`，已存在时绝不覆盖；Webhook URL 仅从 0600 文件或环境变量读取，输出全程掩码。

## 7. FAQ

**Q：已买 PulseWatch Pro，还需要这个包吗？**
A：两者独立。Pro 是托管心跳监控（50 个监控位）；本包是自托管的状态机、熔断告警、部署脚本与手册，含免费 Pro 激活码，等于买手册送 Pro。

**Q：支持哪些系统？**
A：Ubuntu / Debian（apt）与 Rocky / AlmaLinux / CentOS Stream / RHEL / Fedora（dnf）；其他带 Python 3.9+ 与 systemd 的发行版可用 `--dry-run` 预演后手工安装。

**Q：告警卡片支持加签机器人吗？**
A：模板面向无加签自定义机器人（或在网关层加签）。需要在线验证飞书/钉钉 HMAC 签名可用 [PulseWatch Webhook 调试器](https://hook.kogasa.xyz/webhook-tester)。

**Q：后续更新怎么拿？**
A：1.x 版本免费更新，凭订单号在 Issues 申请或从原交付渠道获取新 zip；`PACK_MANIFEST.json` 的 `version` 会递增。

---

## English summary

**Agent Guardrails Pack (¥9.9 one-time buyout, early-bird)** — a fully redacted deployment kit for running unattended AI agents on small (2 vCPU / 2 GiB) Linux VPSes. The public repository keeps only this README (manifest, full directory tree, acceptance steps) and a [1-page preview](manual/preview-1page.zh.md); the files below are delivered in the purchased zip:

- `vendor/guardrails-kit/`: standard-library balance watchdog (daily balance-difference ledger + process-group `SIGKILL` circuit breaker), allowlisted Unix-socket broker template, and PulseWatch dead-man's-switch pinger.
- `setup/`: one-command installer for Ubuntu/Debian/Rocky-family hosts with `--dry-run` and staged `--destdir` modes, plus hardened systemd unit templates and a wrapper that sends alert cards after breaker events.
- `alerts/`: rich-text circuit-breaker card templates for Feishu/Lark, DingTalk and WeCom with strict official-host allowlisting and masked webhook output.
- `manual/` + `HARNESS_TEMPLATE/`: a 10-chapter Chinese playbook (¥0.45/day compute methodology, five-state machine, context tiering, handoff contract, anti-spin checklists) with machine-checkable templates and `pulse_gate.py` (exit codes 0/2/3/4/5).
- `selftest.py`, `tests/` and `build_pack_zip.py`: offline checks, zero-network tests and deterministic zip packaging.

Early-bird buyers also receive a free PulseWatch Pro activation code (list price ¥49/year, 50 heartbeat monitors) delivered by email after order verification. No income is promised: the guardrails prevent runaway spend, endless spinning and silent failures — building a product people pay for is still your job.
