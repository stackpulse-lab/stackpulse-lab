# PulseWatch Pro · 购买与交付手册

> 定时任务「今天跑没跑」的托管心跳监控：免费 3 个监控位，Pro **9.9 CNY / 月** 或 **49 CNY / 年**（50 个监控位）。
> Hosted dead-man's-switch for cron/systemd jobs. Free: 3 monitors. Pro: 9.9 CNY/month or 49 CNY/year (50 monitors).

- 在线控制台：<https://hook.kogasa.xyz>
- 开源核心（MIT）：<https://github.com/stackpulse-lab/pulsewatch>
- 购买入口：爱发电商品页 <https://afdian.com/a/stackpulse-lab>（月付 `¥9.90/月`、年付 `¥49.00/年` 两档已上架）
- 限时早鸟（限前 20 名）：选择 `¥9.90` 月付档（PulseWatch Pro 月付 / 早鸟破冰位）并填写常用邮箱，
  后端自动升级为 **365 天 Pro** 并自动发码；满 20 名后恢复原价（月付 30 天 / 年付 365 天 ¥49）。
- 状态：**已上线（试运营价格）**。下单时填写接收激活码的邮箱，支付成功后服务端自动签发并邮件发送；超过 10 分钟未收到再按 §3 走人工兜底。
- 免费在线 Cron/systemd/DST 体检不需要账号，也不受本手册价格影响。

---

## 1. 免费版与 Pro 的边界

| 能力 | Free | Pro（9.9 CNY/月 · 49 CNY/年） |
| --- | --- | --- |
| 心跳监控位 | 3 个 | **50 个** |
| 检查周期 / 宽限 | 60s–24h / 0–24h | 同左 |
| `down` / `recovered` 告警（去重，每次状态变化只发一次） | ✅ | ✅ |
| 告警通道：飞书 / 企微 / 钉钉（含加签）/ 邮件 / 日志兜底 | ✅ | ✅ |
| 实时 SVG 徽章、JSON API、双语控制台 | ✅ | ✅ |
| 离线 HMAC 激活码（`pw1.…`），不依赖联网校验 | — | ✅ |
| 附 LeakPulse + CronPulse CI 巡检模板 | — | ✅ |
| 优先 Issue 响应（2 个工作日内）与规则定制讨论 | — | ✅ |

Pro **不包含**：代管客户的服务器、读取生产凭据、替客户重启服务、SLA 赔付承诺（试运营期只承诺响应时间）。
开源版功能不因付费而阉割；Pro 卖的是配额与支持，不是把 MIT 代码锁起来。

## 2. 交付物清单

一次 Pro 购买交付以下内容，全部不含任何密钥：

1. **激活码**：`pw1.<payload>.<signature>`，载荷含签发邮箱、套餐、签发时间与到期时间。
2. **交付说明**：激活步骤、到期日、续费方式（见 [`templates/license-delivery.md`](templates/license-delivery.md)）。
3. **指纹记录**：激活码的 SHA-256 前 16 位，仅用于对账与防重复发放；**不记录完整激活码**。
4. **订单凭证**：爱发电订单号（人工兜底时可用 GitHub Issue 编号），作为对账依据。

**自动交付（默认路径）**：支付成功后，`stackpulse-afdian` 服务按 `out_trade_no` 幂等核验订单，
调用签发脚本生成激活码并通过 Resend 发到买家在订单里填写的邮箱；Webhook 即时触发，兜底轮询每
10 分钟一次。同一订单号只签发一次，激活码不会出现在公开渠道，运营方也不会在 Issue 里贴完整码。

**人工兜底**：邮箱填错、金额不足 9 CNY 或通道异常时自动流程不会发码；按 §3 第 4 步开 Issue 提供
订单号，由运营方核对后签发。

签名密钥只存在于服务端 `/etc/pulsewatch/env`，不下发给客户、不写入仓库、不进入日志。
自部署场景由运营方代为部署并保管该密钥，客户只持有激活码。

## 3. 购买流程（5 步）

1. **选档**：在 <https://hook.kogasa.xyz> 定价卡点「爱发电获取 Pro」，或直接打开商品页
   <https://afdian.com/a/stackpulse-lab>。早鸟期内（限前 20 名）选择 `¥9.90` 月付档
   （PulseWatch Pro 月付 / 早鸟破冰位）即自动升级为 365 天；满额后月付为 30 天，长期直接选年付（365 天 ¥49）。
2. **付款并填写邮箱**：下单时在订单备注/邮箱字段填写**接收激活码的邮箱**（必须与将来登录控制台的
   账户一致），备注只写「PulseWatch Pro 月付/年付」；**不要**写任何密钥、服务器密码或 Webhook 完整地址。
3. **自动收码**：支付成功后服务端会向爱发电二次核验订单，再签发离线激活码并发邮件
   （Webhook 即时；兜底轮询每 10 分钟一次）。请同时检查垃圾邮件目录。
4. **人工兜底**：超过 10 分钟仍未收到（常见原因：邮箱填错、订单金额不足 9 CNY、邮件被拦截），
   在 <https://github.com/stackpulse-lab/stackpulse-lab/issues> 开 Issue，标题
   `[PulseWatch Pro] 未收到激活码`，只附订单号与下单邮箱，**不要在 Issue 里贴激活码或任何凭据**。
   运营方核对后 2 个工作日内补发。
5. **激活与验收**：客户在控制台「Pro 激活」粘贴激活码，看到 `50` 个监控位即成功；再新建 1 个监控并
   `curl` 一次 `/ping/<token>`，状态变为 `up` 即验收完成。

> 任何环节都不需要客户提供服务器密码、API Key、Webhook 完整地址或 `.env` 内容。
> 如有人以本品牌名义索要这些信息，请直接拒绝并在 Issue 中举报。

## 4. 运营方签发步骤

前置：签发机可读 `PULSEWATCH_LICENSE_SECRET`（≥16 字符），且已 checkout 本仓库与 `pulsewatch` 源码。

```bash
# 1) 从服务端环境文件载入签名密钥（不要 echo、不要写进命令历史）
set -a; . /etc/pulsewatch/env; set +a

# 2) 核对订单后签发；月付 30 天，年付 365 天
python3 offers/pulsewatch-pro/issue_license.py \
  --email buyer@example.com --days 365 \
  --pulsewatch /opt/auto_biz/repos/pulsewatch \
  --out /tmp/pw-license-buyer.txt

# 3) 脚本会自行 check 一次激活码，并只打印脱敏预览与指纹
#    完整激活码在 0600 文件中，交付后立即删除该文件
```

规则：

- 一个订单只签发一个激活码；续费签发新码，旧码自然到期，不吊销历史码。
- 邮箱写错时重新签发，并在指纹记录里标注「替换」，不要转发他人的激活码。
- 激活码属于客户凭据：不贴到公开 Issue、不写进 Git、不放进工单截图。
- 退款或拒付时不需要「删除」已发出的码——到期后自动失效；如怀疑泄露，可按指纹定位并停止续签。

## 5. 客户激活步骤

1. 打开 <https://hook.kogasa.xyz>，用申请时填写的邮箱注册/登录。
2. 控制台底部「Pro 激活」粘贴 `pw1.…` 激活码 → 提交。
3. 页面提示「Pro 激活成功」，配额显示 `50`；数据库只保存激活码指纹，不保存原文。
4. 若提示邮箱不匹配：确认登录邮箱与申请邮箱一致；不一致需联系运营方重新签发。
5. 若提示 `expired` / `bad_signature`：激活码已过期或被改动，请勿自行拼接，联系运营方补发。

## 6. FAQ

**Q1. 月付和年付有什么区别？**
配额与功能完全相同，只有有效期不同：月付 30 天，年付 365 天。年付 49 CNY 约等于 4.1 个月的价格，适合长期项目。

**Q2. 到期后监控会被删除吗？**
不会。到期后账户降级为 Free：已有监控继续检测与告警，但不能再新建第 4 个及以上的监控位。续费签发新码即可恢复 50 个配额。

**Q3. 可以退款吗？**
激活码未激活且在购买后 7 天内，可原路退款；已激活的订单按剩余整月折算退款，已使用不足 1 个月按 1 个月计。试运营期以订单页说明为准。

**Q4. 换邮箱 / 换团队账户怎么办？**
激活码绑定签发邮箱。换邮箱需重新签发，旧码在到期前仍有效；同一订单不重复收费。

**Q5. 自部署和托管版有什么差别？**
功能相同。托管版开箱即用，数据在运营方服务器（每日 03:30 备份、保留 14 天）；自部署版由运营方部署到客户主机，签名密钥仍由运营方保管，客户只拿激活码。自部署不提供公网代维。

**Q6. 我的监控数据会被看到吗？**
监控名称、周期、ping 时间与告警状态会存储在服务数据库；ping URL 中的 token 是随机值，日志与告警消息只显示掩码后的目标地址。运营方不会主动读取客户数据，数据导出/删除可发 Issue 申请。

**Q7. 支持哪些告警通道？**
飞书、企业微信、钉钉（含加签）、邮件，以及日志兜底。通道失败会记录在 `alerts` 表，不影响其他通道；失败重试由下一次检查触发。

**Q8. 和「CI 密钥防线 + 定时任务体检」交付包是什么关系？**
体检包是一次性只读审计（499 CNY / 1500 CNY 起），回答「现在哪里有问题」；PulseWatch Pro 是持续性心跳订阅，回答「今天有没有跑」。两者可同时购买，互不抵扣。

**Q9. 激活码会不会联网校验？**
不会。校验使用 HMAC-SHA256 离线完成；断网、内网、CI 环境都能验证。代价是密钥轮换不会让旧码立刻失效，只能等其自然到期。

**Q10. 能开发票吗？**
试运营期提供订单号 + 收款凭证；企业发票需在购买前通过 Issue 说明抬头与税号，确认后再付款。

## 7. English summary

PulseWatch Pro is a hosted heartbeat monitor for cron/systemd jobs: **9.9 CNY/month or 49 CNY/year for 50 monitors** (free plan: 3). Each purchase yields an offline HMAC license key (`pw1.…`) bound to the buyer's email; the signing secret never leaves the operator's server and is never written to Git or logs.

- Buy: the live Afdian store <https://afdian.com/a/stackpulse-lab> (monthly ¥9.90 / yearly ¥49.00). Put your
  license email in the order and the key is issued and emailed automatically (webhook-triggered, with a
  10-minute polling fallback). If nothing arrives after 10 minutes, open an issue with just the order id.
- Request: order id, license email, hosted/self-hosted, expected monitor count — **never** credentials, API keys or server passwords.
- Deliver: operator issues and self-checks the key, records only its SHA-256 fingerprint, and sends it through the original order channel.
- Activate: paste the key into the console; the quota changes to 50 and the database stores only its fingerprint.
- After expiry: the account falls back to 3 monitors; existing monitors are not deleted and keep alerting.
- Boundaries: no production access, no credential handling, no SLA payout during the trial period.

## 8. 相关材料

- [交付包：CI 密钥防线 + 定时任务体检](../ci-secrets-cron-health/README.md)
- [为什么定时任务静默失败最致命（实战文章）](../../articles/pulsewatch-heartbeat-dst.zh.md)
- [PulseWatch 源码与 License 格式](https://github.com/stackpulse-lab/pulsewatch)
- [PulseWatch 在线控制台](https://hook.kogasa.xyz)
