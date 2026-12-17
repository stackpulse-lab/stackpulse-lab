# 飞书/钉钉/企微机器人 Webhook 加签总失败？从 HMAC-SHA256 差异到定时任务防静默失联

> 告警机器人接不通，最常见的原因不是网络，而是三个平台的加签算法把
> **key 和消息体的角色对调了**：飞书用 `timestamp + "\n" + secret` 当 HMAC key、
> 消息体为空串；钉钉用 `secret` 当 key、`timestamp + "\n" + secret` 当消息体。
> 本文给出可复制的本地验签脚本、真实在线 dry-run 输出、常见报错对照表，
> 以及通道打通后如何用 PulseWatch 防止「定时任务没跑，所以没人告警」。
> 文中所有命令、HTTP 状态与输出均在本机或 <https://hook.kogasa.xyz> 实际运行。

## 1. 先记住这张表：三个平台的安全校验完全不是一回事

群里加机器人（飞书 / 钉钉 / 企业微信）是做定时任务巡检、备份告警最轻的方式，
不需要装 agent，也不依赖邮件网关。但三家的请求格式与签名规则各自为政：

| 平台 | 是否加签 | 时间戳 | 签名算法 | 请求体 |
| --- | --- | --- | --- | --- |
| 飞书 / Lark | 可选，机器人后台「签名校验」 | **秒**（10 位） | `key = f"{ts}\n{secret}"`，消息体为 `b""`，HMAC-SHA256 后 Base64 | `{"msg_type":"text","content":{"text":"..."}}` |
| 钉钉 | 可选，机器人后台「加签」 | **毫秒**（13 位） | `key = secret`，消息体为 `f"{ts}\n{secret}"`，HMAC-SHA256 后 Base64 | `{"msgtype":"text","text":{"content":"..."}}` |
| 企业微信 | 无加签 | 无 | 凭据在 Webhook URL 的 `?key=` 中，靠 key + 可选 IP 白名单 | `{"msgtype":"text","text":{"content":"..."}}` |

签名结果作为查询参数附在 Webhook 地址后面：

- 飞书：`?timestamp=<秒>&sign=<urlencode(base64)>`
- 钉钉：在原有 `?access_token=...` 后再追加 `&timestamp=<毫秒>&sign=<urlencode(base64)>`

两个最容易踩的坑：

1. **飞书与钉钉的 HMAC key/message 正好相反**，把一套代码复制给另一家，
   签名必然对不上，平台通常只回一个 `19021` 或 `310000`；
2. **时间戳单位不同**（秒 vs 毫秒），而且平台只接受 1 小时内科目的时间戳，
   服务器时钟漂移、容器时区错误也会表现成「签名错误」。

## 2. 30 秒本地复现：同一组输入，用错算法结果完全不同

不需要安装任何第三方库，下面这段只用 Python 标准库，直接复现两家的签名差异
（假密钥仅为演示，运行时写死也可，不要替换成真实密钥）：

```console
$ python3 - <<'PY'
import base64, hashlib, hmac, urllib.parse

def feishu_sign(ts, secret):
    key = f"{ts}\n{secret}".encode()
    return base64.b64encode(hmac.new(key, b"", hashlib.sha256).digest()).decode()

def dingtalk_sign(ts, secret):
    msg = f"{ts}\n{secret}".encode()
    return base64.b64encode(hmac.new(secret.encode(), msg, hashlib.sha256).digest()).decode()

def brief(s):
    return f"{s[:12]}…{s[-6:]} (len={len(s)})"

ts_s, ts_ms = "1700000000", "1700000000000"
sec_f, sec_d = "SECdemo-feishu-key", "SECdemo-dingtalk-key"
fs, ds = feishu_sign(ts_s, sec_f), dingtalk_sign(ts_ms, sec_d)
print("feishu   :", brief(fs))
print("dingtalk :", brief(ds))
wrong = dingtalk_sign(ts_s, sec_f)
print("feishu with dingtalk algo:", brief(wrong))
print("same?    :", wrong == fs)
q = urllib.parse.quote_plus(fs)
print("signed url (masked):", "https://open.feishu.cn/open-apis/bot/v2/hook/***?timestamp=" + ts_s + "&sign=" + q[:12] + "%2F")
PY
feishu   : hDgs8+Jjx1vq…m/V3I= (len=44)
dingtalk : xBxQL6MOemGk…V4vwE= (len=44)
feishu with dingtalk algo: 2/BpoFgkAidj…Vrc8I= (len=44)
same?    : False
signed url (masked): https://open.feishu.cn/open-apis/bot/v2/hook/***?timestamp=1700000000&sign=hDgs8%2BJjx1%2F
$ echo $?
0
```

输出里的签名做了首尾截断（完整值为 44 字符 Base64），仅保留足够区分的前后缀，
避免把高熵字符串误当成真实凭据；读者运行脚本即可得到完整值。`same? False`
说明把钉钉算法套到飞书上会得到完全不同的签名。

注意最后一行：Base64 里的 `+`、`/`、`=` 放进 URL 查询串时必须百分号编码
（Python 用 `urllib.parse.quote_plus`，JS 用 `encodeURIComponent`）。
手工拼字符串漏编码，或者编码两次，平台同样会报签名错误。

## 3. 在线调试：先 `dry_run` 验签，再 `send` 真发，不落盘

PulseWatch 上线了免登录的 Webhook 调试页
<https://hook.kogasa.xyz/webhook-tester>，背后是无状态接口
`POST https://hook.kogasa.xyz/api/webhook-test`。它做了几件事来保证安全：

- 严格复用官方域名白名单：飞书/Lark `open.feishu.cn` / `open.larksuite.com`、
  钉钉 `oapi.dingtalk.com`、企业微信 `qyapi.weixin.qq.com`，**只允许 HTTPS 443**，
  其他域名一律拒绝（防 SSRF）；
- 单 IP 限制 6 次/分钟，出站超时 5 秒，请求体上限 16 KB、消息最多 500 字；
- 用户输入的 Webhook URL / secret 只在内存中计算，**不写数据库、不写日志文件**，
  返回体与日志中的链接统一脱敏为 `scheme://host/***`；
- `mode="dry_run"` 只本地计算签名并返回完整请求预览，不发任何外网请求；
  `mode="send"` 才会真实发送测试消息，并返回平台原始 `errcode`/`code` 与中文排查建议。

### 3.1 飞书 dry-run 实测

```console
$ curl -sS -m 15 https://hook.kogasa.xyz/healthz
{"ok": true, "version": "0.2.2", "uptime_s": 86138}

$ curl -sS -m 15 -X POST https://hook.kogasa.xyz/api/webhook-test \
  -H 'Content-Type: application/json' \
  -d '{"kind":"feishu","mode":"dry_run","url":"https://open.feishu.cn/open-apis/bot/v2/hook/demo-token-0000","secret":"SECdemo-feishu-key","text":"[PulseWatch] nightly-backup ok"}'
```

返回（节选，`timestamp` 与 `sign` 随调用时刻变化）：

```json
{
  "ok": true,
  "success": true,
  "mode": "dry_run",
  "channel": "feishu",
  "masked_url": "https://open.feishu.cn/***",
  "request": {
    "method": "POST",
    "url_masked": "https://open.feishu.cn/***",
    "headers": {"Content-Type": "application/json; charset=utf-8"},
    "body": {"msg_type": "text", "content": {"text": "[PulseWatch] nightly-backup ok"}},
    "body_json": "{\"msg_type\": \"text\", \"content\": {\"text\": \"[PulseWatch] nightly-backup ok\"}}",
    "timestamp": "1797512431",
    "sign": "RlRq54DDtJ0Y…uvfItHk=",
    "signed_query": "timestamp=1797512431&sign=RlRq54DDtJ0Y…%3D",
    "curl_masked": "curl -fsS -m 10 -X POST 'https://open.feishu.cn/***' ..."
  }
}
```

可以看到 `timestamp` 是 10 位秒级时间戳，`sign` 做了 URL 编码；响应里没有任何完整
Webhook token（上面的 `sign` 为排版截断，接口实际返回完整 44 字符 Base64）。

### 3.2 钉钉 dry-run 实测

```console
$ curl -sS -m 15 -X POST https://hook.kogasa.xyz/api/webhook-test \
  -H 'Content-Type: application/json' \
  -d '{"kind":"dingtalk","mode":"dry_run","url":"https://oapi.dingtalk.com/robot/send?access_token=DEMO","secret":"SECdemo-dingtalk-key","text":"[PulseWatch] nightly-backup ok"}'
```

返回（节选，`sign` 同样截断）：

```json
{
  "ok": true,
  "success": true,
  "mode": "dry_run",
  "channel": "dingtalk",
  "masked_url": "https://oapi.dingtalk.com/***",
  "request": {
    "body_json": "{\"msgtype\": \"text\", \"text\": {\"content\": \"[PulseWatch] nightly-backup ok\"}}",
    "timestamp": "1797512502619",
    "sign": "/aLxIGaitLYO…FBTAs=",
    "signed_query": "timestamp=1797512502619&sign=%2F…%3D"
  }
}
```

`timestamp` 变成 13 位毫秒；Base64 里的 `+` 编码为 `%2B`、`/` 编码为 `%2F`、
`=` 编码为 `%3D`。

### 3.3 非白名单域名会被直接拒绝（防 SSRF）

```console
$ curl -sS -m 15 -w '\nHTTP %{http_code}\n' -X POST https://hook.kogasa.xyz/api/webhook-test \
  -H 'Content-Type: application/json' \
  -d '{"kind":"feishu","mode":"dry_run","url":"https://open.feishu.cn.evil.example/open-apis/bot/v2/hook/demo","secret":"SECdemo","text":"hello"}'
{"ok": false, "error": "webhook host not allowlisted for feishu: allowed=['open.feishu.cn', 'open.larksuite.com']"}

HTTP 400
```

这类在线调试工具天然会接触到用户凭据，选型时至少确认三点：**白名单域名 +
仅内存处理不落盘 + 返回体和日志脱敏**。即便如此，如果你的 Webhook 地址已经在
不可信页面粘贴过，最稳妥的处置仍是到机器人后台重置/移除机器人并重新生成。

## 4. 报错码对照：HTTP 200 不等于发送成功

飞书、钉钉、企业微信在业务校验失败时经常仍返回 **HTTP 200**，真正结果在 JSON 体的
`errcode` / `code` / `StatusCode` 里。只判断 HTTP 状态码的告警脚本会把失败当成功。
`mode="send"` 会读取平台原始返回并转成排查建议，常见对应关系如下：

| 平台 | 原始返回 | 优先排查 |
| --- | --- | --- |
| 飞书 | `errcode=19021` / `sign match fail` | 签名密钥是否与机器人后台完全一致；时间戳是否为秒；服务器时钟是否偏差超过 1 小时 |
| 飞书 | `errcode=19022` | 机器人配置了 IP 白名单，把出口 IP 加白或关闭限制 |
| 飞书 | `errcode=19024` | 机器人启用了「自定义关键词」，测试消息必须包含任一关键词 |
| 飞书 | `9499` / `310000` | 请求体不是合法 JSON、`msg_type=text` 但 `content.text` 为空，或安全校验不通过 |
| 钉钉 | `errcode=310000` | 加签密钥不匹配 / 时间戳不是毫秒 / 消息未命中自定义关键词 |
| 钉钉 | `300001` / `40001` / `300005` | `access_token` 错误或机器人不存在，重新复制 Webhook 地址 |
| 钉钉 | `130101` / `410100` | 触发机器人频率限制（每个机器人每分钟最多 20 条） |
| 企业微信 | `errcode=93000` / `40001` | `key` 无效或机器人被移出群，重新复制 Webhook 地址 |
| 企业微信 | `45009` / `45033` | 触发频率限制（每个机器人每分钟最多 20 条） |
| 任意 | HTTP 404 / 401 / 403 / 429 | 机器人被删/路径错、代理拦截、平台限流；结合精确错误信息排查 |

几个容易被忽略的细节：

- **密钥与 token 是两回事**：Webhook URL 里的 `hook/<token>` 或 `access_token=...`
  决定「发到哪个群」，加签密钥 `SEC...` 是另一串独立值；把两者混淆会得到
  token 无效类错误。
- **复制密钥时带上了首尾空格/换行**：在线界面和代码里都应对 secret 做 `strip()`，
  但不要把 URL 中的查询参数一起复制进去。
- **同一通道被多个任务共用**：一旦密钥轮换，所有引用该通道的脚本都要更新；
  建议把 secret 放环境变量或密钥管理，不要写进 crontab 明文或 Git 仓库。
- **告警脚本吞掉了失败**：`curl` 对 HTTP 200 + `errcode!=0` 仍然返回 0。
  必须在脚本里解析返回 JSON，或直接让 PulseWatch 的通道投递记录 `ok=0`
  与最近告警，避免「以为发了」。

## 5. 通道打通之后：更危险的是「任务没跑，所以没人告警」

Webhook 调试成功只证明「告警能发出去」。但定时任务最典型的静默失败是
**任务本身没执行**：crontab 丢了、systemd timer 被改名、DST 跳过 02:30、
脚本卡死或主机重启。任务没跑就不会触发告警脚本，群里自然一条消息都没有。
所以需要反向的心跳监控（Dead Man's Switch）：

1. 在 <https://hook.kogasa.xyz/webhook-tester> 调试通过后，直接点结果区下方的
   「通道已打通 → 一键将此告警通道接入 PulseWatch 定时任务心跳监控」，页面会把
   平台类型、Webhook 地址与签名密钥带入 PulseWatch 控制台的「告警通道」表单；
2. 在控制台用邮箱创建免费工作区（无需信用卡，免费 3 个监控位；Pro 50 位
   ¥9.9/月 或 ¥49/年，可在 <https://afdian.com/a/stackpulse-lab> 自助开通并自动发码）；
3. 新建心跳监控，例如周期 86400 秒、宽限 300 秒，把生成的 `curl` 放到**任务成功路径的最后一行**：

```bash
# 备份脚本成功结束时才执行；失败时 set -euo pipefail 会提前退出
curl -fsS -m 10 --retry 3 "https://hook.kogasa.xyz/ping/<token>" >/dev/null
```

正常上报返回：

```console
$ curl -sS -m 10 "https://hook.kogasa.xyz/ping/<token>" -w '\nHTTP %{http_code}\n'
{"ok": true, "status": "up", "recovered": false}

HTTP 200
```

当超过「周期 + 宽限」没有收到上报，PulseWatch 会向刚配置的飞书/钉钉/企微通道
发**一条** down 告警；恢复后发**一条** recovered 通知，不会每轮重复轰炸。
告警里的 Webhook 地址同样脱敏为 `https://open.feishu.cn/***`，投递失败记录在
`alerts` 表供排查。

另外两个配套检查可以前移问题：

- **表达式本身会不会触发**：用 <https://hook.kogasa.xyz/cron-dst-checker> 或
  <https://hook.kogasa.xyz/systemd-oncalendar-checker> 检查 DST gap/overlap 与
  Quartz 非法方言；离线可 `pip install cronpulse-cli` 使用 `cronpulse next/check/calendar`。
- **Webhook 地址别泄露进仓库**：`pip install leakpulse` 的 28 条规则包含飞书、企微、
  钉钉 Webhook 与爱发电 Token，只捕获并脱敏 token 片段；也可以把
  `pip install portpulse-cli` 接入部署后端口基线检查，避免新服务悄悄顶掉旧端口。

## 6. 上线前 8 项检查清单

- [ ] 对目标平台分别用 `dry_run` 核对：时间戳单位（飞书秒 / 钉钉毫秒）、Body 字段大小写、`sign` 已 URL 编码；
- [ ] 服务器时间已同步 NTP，与真实时间偏差在分钟级以内（平台容忍窗口约 1 小时）；
- [ ] 机器人后台的「加签 / 自定义关键词 / IP 白名单」三项安全设置与脚本一致；
- [ ] 用 `mode="send"` 真发一条测试消息，并确认 JSON 体里的 `errcode`/`code` 为 `0`，而不是只看 HTTP 200；
- [ ] Webhook URL 与 secret 只放环境变量/密钥管理，已运行 `leakpulse scan . --history 0 --fail-on high` 确认仓库无泄露；
- [ ] 若凭据曾粘贴到不可信页面，已重置机器人并轮换密钥；
- [ ] 已为「任务没跑」配置心跳监控（成功路径末尾 `curl /ping/<token>`），并实际触发一次测试告警；
- [ ] 告警脚本失败时有可观测记录（PulseWatch `alerts` 表或本地日志），不会静默吞错。

## 7. 本轮验证记录

```console
$ cd pulsewatch && python3 -m unittest tests.test_webhook_tester -v
...
Ran 11 tests in 3.846s
OK

$ python3 run_tests.py
...
Ran 112 tests in 12.683s
OK

$ curl -sS -o /dev/null -w '%{http_code} %{size_download}\n' https://hook.kogasa.xyz/webhook-tester
200 46608

$ curl -sS https://hook.kogasa.xyz/sitemap.xml | grep -o 'https://hook.kogasa.xyz/webhook-tester'
https://hook.kogasa.xyz/webhook-tester
```

测试覆盖了飞书与钉钉 HMAC-SHA256 算法向量校验、非白名单域名与 HTTP 明文拦截、
单 IP 每分钟 6 次限流、`dry_run` 请求预览与数据库/日志零落盘、返回体 URL 脱敏、
`send` 模式原始错误码与建议，以及 `/webhook-tester` 页面表单、转化 CTA、
`/sitemap.xml` 收录与内联脚本语法检查。

**相关入口**

- 在线调试（免登录）：<https://hook.kogasa.xyz/webhook-tester>
- 心跳监控与 Cron/systemd 体检：<https://hook.kogasa.xyz>
- 源码与 Issue：<https://github.com/stackpulse-lab/pulsewatch>
- 离线工具：`pip install cronpulse-cli` · `pip install leakpulse` · `pip install portpulse-cli`
- PulseWatch Pro（50 个监控位，¥9.9/月 · ¥49/年）：<https://afdian.com/a/stackpulse-lab>
