# 熔断告警卡片模板与发送脚本

把 `budget_watchdog.py` 的熔断事件（退出码 `3`）与余额源异常（退出码 `2`）变成飞书 / 钉钉 / 企业微信群里的富文本卡片。

| 文件 | 平台 | 消息形态 |
| --- | --- | --- |
| `templates/feishu_card.json` | 飞书 / Lark | `interactive` 消息卡片（红 / 橙 / 绿标题 + 字段表 + 处置建议） |
| `templates/dingtalk_markdown.json` | 钉钉 | `markdown` 富文本 |
| `templates/wecom_markdown.json` | 企业微信 | `markdown` 富文本 |
| `notify_circuit.py` | 通用 | 渲染 + 域名白名单校验 + 发送 + 全程掩码 |

## 1. 三种事件与颜色

| 事件 | 触发条件 | 标题色 | 含义 |
| --- | --- | --- | --- |
| `circuit_open` | 看门狗退出码 `3` / 账本 `circuit_open=true` | 红 | 当日消耗达到上限，Agent 进程组已被 `SIGKILL` |
| `budget_error` | 看门狗退出码 `2` | 红 | 余额源不可用，失败关闭，已停止 Agent |
| `watchdog_stale` | 账本缺失或损坏 | 橙 | 外部死亡开关心跳应交给 PulseWatch 判定 |
| `recovered` | 账本显示 `circuit_open=false` | 绿 | 次日新基线或人工处理后恢复 |

## 2. 零配置预览（不联网、不需要 Webhook）

```bash
# 先造一个合成账本（也可以指向 /var/lib/agent-guardrails/state.json）
cat > /tmp/demo-state.json <<'EOF'
{"date":"2026-12-26","baseline_cny":36.5,"balance_cny":34.1,"spent_cny":2.4,"cap_cny":2.0,"remaining_cny":0.0,"circuit_open":true}
EOF

python3 alerts/notify_circuit.py --platform feishu --event auto \
  --state-file /tmp/demo-state.json --dry-run
python3 alerts/notify_circuit.py --platform dingtalk --state-file /tmp/demo-state.json --dry-run
python3 alerts/notify_circuit.py --platform wecom --state-file /tmp/demo-state.json --dry-run
```

`--dry-run` 只输出渲染后的 JSON 请求体，不加载也不打印 Webhook URL。

## 3. 配置真实发送

Webhook URL 是 bearer 凭据：不要把完整地址写进仓库、命令历史或聊天记录。推荐写进仅服务用户可读的 `alerts.env`（`0600`）：

```bash
sudo install -m 0600 -o root -g agent /dev/null /etc/agent-guardrails/alerts.env
# 编辑 /etc/agent-guardrails/alerts.env：
# ALERT_PLATFORM=feishu
# FEISHU_WEBHOOK_URL=https://open.feishu.cn/open-apis/bot/v2/hook/<your-token>
# DINGTALK_WEBHOOK_URL=https://oapi.dingtalk.com/robot/send?access_token=<your-token>
# WECOM_WEBHOOK_URL=https://qyapi.weixin.qq.com/cgi-bin/webhook/send?key=<your-key>
```

```bash
# 手工试发一次（从 0600 文件读取 URL）
python3 alerts/notify_circuit.py --platform feishu --event circuit_open \
  --state-file /tmp/demo-state.json --webhook-file /etc/agent-guardrails/alerts.env
# {"ok": true, "platform": "feishu", "event": "circuit_open", "url": "https://open.feishu.cn/***", "http_status": 200, "detail": "accepted"}
```

安全约束：

- 只允许官方 HTTPS 443 域名：`open.feishu.cn` / `open.larksuite.com`、`oapi.dingtalk.com`、`qyapi.weixin.qq.com`；`http://`、非 443 端口、带 userinfo 或仿冒后缀的域名一律拒绝（退出码 `2`）。
- 所有输出里的 Webhook 只显示为 `https://<host>/***`，不会回显 token / key。
- 发送超时 5 秒，平台返回 `code`/`errcode` 非 `0` 视为失败（退出码 `1`），不会静默成功。
- 加签机器人：如果你在群机器人上启用了加签，请把加签放到网关上，或使用无加签的自定义机器人接收本包告警；需要在线验证加签算法可用 [PulseWatch Webhook 调试器](https://hook.kogasa.xyz/webhook-tester)。

## 4. 与看门狗自动联动

`setup/run-watchdog.py` 包装 `budget_watchdog.py supervise`，退出码 `3` / `2` 后自动渲染并发送卡片，再原样返回看门狗退出码：

```bash
python3 setup/run-watchdog.py \
  --state-file /tmp/demo-state.json \
  --alert-env-file /etc/agent-guardrails/alerts.env \
  --dry-run-alerts -- \
  --cap-cny 2.0 --interval 60 --provider deepseek -- /usr/local/bin/agent-runner
```

一键部署脚本生成的主服务已经使用这个包装器；告警发送失败只打印 `alert_failed`，不会掩盖看门狗自身的退出码。

退出码（`notify_circuit.py`）：`0` 已发送 / dry-run 成功，`1` 网络或平台拒绝，`2` 配置或输入错误。
