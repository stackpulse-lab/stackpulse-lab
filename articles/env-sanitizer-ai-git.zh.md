# 把 .env 贴给 AI 排错之前：3 秒本地脱敏与防止密钥进入 Git 的完整流程

> 线上排查遇到 `DATABASE_URL` 连不上、模型 API 返回 401 时，很多人第一反应是把整个 `.env`
> 贴进 AI 对话框或群聊；另一类高频事故是 `.env` 被 `git add -f` 或误删 `.gitignore` 后提交进仓库。
> 两种路径的后果一样：**密钥离开了你的机器**。
> 本文用一个纯浏览器、零上传的本地脱敏页 `https://hook.kogasa.xyz/env-sanitizer`
> 在 3 秒内生成可安全发送的脱敏副本与 `.env.example`，再用 `pip install leakpulse`
> 在 pre-commit 和 CI 两层把密钥挡在 Git 之外。文中命令、输出与退出码均在本机实际运行；
> 所有演示密钥都是用脚本在运行时生成的合成假值。

## 1. 先分清两条泄露路径：AI 对话和 Git 历史

| 路径 | 典型场景 | 为什么危险 | 正确做法 |
| --- | --- | --- | --- |
| 贴给 AI / 工单 / 群聊 | 让模型帮忙看 `DATABASE_URL`、`FEISHU_WEBHOOK`、API Key 为什么报错 | 对话记录、工单附件、第三方插件与日志都会留存原文；你无法确认被保存多久、谁能看到 | 先本地脱敏，只发结构相同的占位副本 |
| 提交进 Git | `.env` 被强制添加、`.gitignore` 漏写、脚本把密钥硬编码进源码 | 历史提交会被 clone、fork、缓存；`git rm` 只是删掉最新快照，旧提交里仍在 | `.gitignore` + pre-commit 钩子 + CI 扫描历史 |

先记住一个结论：**删文件 ≠ 删历史，删历史 ≠ 密钥失效**。一旦真实密钥离开本机，
第一动作永远是到对应平台轮换/吊销，而不是先研究怎么改 Git 历史。

## 2. 3 秒本地脱敏：生成「可贴给 AI 的副本」和「可提交的 `.env.example`」

打开 [在线 .env 密钥脱敏与 .env.example 生成器](https://hook.kogasa.xyz/env-sanitizer)，
不需要注册登录。页面提供两种输入方式：

1. 把自己 `.env` 的内容粘贴进输入框；
2. 没有现成文件时，直接点「一键填入示例（8 类密钥）」，立刻看到完整效果。

点击「本地检测并脱敏」后，页面同时给出三样东西：**脱敏后的副本**、**`.env.example`**、
以及**只显示掩码的命中列表**（原文不会回显到结果区）。

下面是一份 13 行、含 11 项敏感信息的合成 `.env` 的实际输出（页面内置的「一键填入示例（8 类密钥）」覆盖同样 8 类密钥，点一下即可看到完整效果）。

脱敏后的副本（可以安全贴给 AI 排错）：

```dotenv
# Production .env (synthetic demo values, never paste real keys)
ALIYUN_ACCESS_KEY_ID=LTAI***3456
ALIYUN_ACCESS_KEY_SECRET=Exa***90
TENCENTCLOUD_SECRET_ID=AKID***7890
TENCENTCLOUD_SECRET_KEY=Exa***56
DEEPSEEK_API_KEY=sk-ex***1234
OPENAI_API_KEY=sk-pr***cdef
GITHUB_TOKEN=ghp_E***3456
FEISHU_WEBHOOK=https://open.feishu.cn/open-apis/bot/v2/hook/***
DINGTALK_WEBHOOK=https://oapi.dingtalk.com/robot/send?access_token=***
WECOM_WEBHOOK=https://qyapi.weixin.qq.com/cgi-bin/webhook/send?key=***
DATABASE_URL=postgres://app:***@db.example.internal:5432/app
NODE_ENV=production
```

同时生成的 `.env.example`（可以安全提交进 Git）：

```dotenv
# Production .env (synthetic demo values, never paste real keys)
ALIYUN_ACCESS_KEY_ID=<your_aliyun_access_key_id>
ALIYUN_ACCESS_KEY_SECRET=<your_aliyun_access_key_secret>
TENCENTCLOUD_SECRET_ID=<your_tencent_secret_id>
TENCENTCLOUD_SECRET_KEY=<your_tencent_secret_key>
DEEPSEEK_API_KEY=<your_deepseek_api_key>
OPENAI_API_KEY=<your_openai_api_key>
GITHUB_TOKEN=<your_github_token>
FEISHU_WEBHOOK=https://open.feishu.cn/open-apis/bot/v2/hook/<your-feishu-token>
DINGTALK_WEBHOOK=https://oapi.dingtalk.com/robot/send?access_token=<your-access-token>
WECOM_WEBHOOK=https://qyapi.weixin.qq.com/cgi-bin/webhook/send?key=<your-wecom-key>
DATABASE_URL=postgres://app:<your_password>@db.example.internal:5432/app
NODE_ENV=production
```

页面统计与命中结果：

```text
已在本地浏览器脱敏 11 项敏感信息（扫描 13 行）— 未向任何服务器发送数据。
line 2  | ALIYUN_ACCESS_KEY_ID     | 阿里云 AccessKey ID          | high | LTAI***3456
line 3  | ALIYUN_ACCESS_KEY_SECRET  | 阿里云 AccessKey Secret      | high | Exa***90
line 4  | TENCENTCLOUD_SECRET_ID    | 腾讯云 SecretId              | high | AKID***7890
line 5  | TENCENTCLOUD_SECRET_KEY   | 腾讯云 SecretKey             | high | Exa***56
line 6  | DEEPSEEK_API_KEY          | DeepSeek API Key             | high | sk-ex***1234
line 7  | OPENAI_API_KEY            | OpenAI API Key               | high | sk-pr***cdef
line 8  | GITHUB_TOKEN              | GitHub Token                 | high | ghp_E***3456
line 9  | FEISHU_WEBHOOK            | 飞书 / Lark Webhook          | high | https://open.feishu.cn/open-apis/bot/v2/hook/***
line 10 | DINGTALK_WEBHOOK          | 钉钉 Webhook                 | high | https://oapi.dingtalk.com/robot/send?access_token=***
line 11 | WECOM_WEBHOOK             | 企业微信 Webhook             | high | https://qyapi.weixin.qq.com/cgi-bin/webhook/send?key=***
line 12 | DATABASE_URL              | 数据库 / URL 内嵌密码        | high | postgres://app:***@db.example.internal:5432/app
```

几个对排查最有用的细节：

- **注释与非敏感配置原样保留**：`# Production .env` 与 `NODE_ENV=production` 不动，方便对照上下文；
- **引号风格保留**：`DB_PASSWORD="..."` 脱敏后仍是带引号的 `"***"`，不会破坏 `.env` 语法；
- **占位符不误报**：`API_KEY=your_api_key_here`、`<your_token>`、`${VAR}` 会原样保留；
- **URL 内嵌密码只替换密码段**：`postgres://app:***@db.example.internal:5432/app` 仍能看出协议、用户名、主机与库名；
- **支持非 `KEY=VALUE` 行中的强特征凭据**：单独的 `Bearer ...`、飞书/钉钉/企微 Webhook 链接、私钥块也能识别。

覆盖范围一览：

| 类别 | 识别示例 | 脱敏后 |
| --- | --- | --- |
| 阿里云 AccessKey ID / Secret | `LTAI…`、`ALIYUN_ACCESS_KEY_SECRET=…` | 保留首尾 4 位 |
| 腾讯云 SecretId / SecretKey | `AKID…`、`TENCENTCLOUD_SECRET_KEY=…` | 保留首尾 4 位 |
| 大模型 API Key | DeepSeek `sk-…`、OpenAI `sk-proj-…` | 保留首尾少量字符 |
| GitHub Token | `ghp_…`、`github_pat_…` | 保留首尾少量字符 |
| 飞书 / Lark、钉钉、企业微信 Webhook | URL 中 `hook/…`、`access_token=…`、`key=…` | 域名保留、token/key 替换为 `***` |
| 数据库 / URL 内嵌密码 | `postgres://user:pass@host/db` 等 | 仅密码段替换为 `***` |
| Bearer Token 与私钥块 | `Bearer …`、`-----BEGIN … PRIVATE KEY-----` | 整体替换 |
| 通用密钥字段 | `*_PASSWORD`、`*_SECRET`、`*_TOKEN`、`*_KEY` 等 | 保留首尾少量字符 |

### 2.1 为什么敢说「零上传」：自己验证

这个页面最容易引起疑虑的问题是「我粘贴的 `.env` 到底有没有被发到服务器」。它的脱敏逻辑
全部写在一个独立的内联脚本块 `ENV_SANITIZER_START … ENV_SANITIZER_END` 里，块内没有
任何网络或后端调用，文本只在当前页面内存中做正则匹配与替换。你可以用两条命令自行验证：

```console
$ curl -sS -m 15 https://hook.kogasa.xyz/env-sanitizer -o /tmp/env-sanitizer.html
$ python3 - <<'PY'
page = open("/tmp/env-sanitizer.html", encoding="utf-8").read()
start = page.index("// ---- ENV_SANITIZER_START ----")
end = page.index("// ---- ENV_SANITIZER_END ----")
block = page[start:end]
banned = ["fetch(", "XMLHttpRequest", "sendBeacon", "WebSocket", "EventSource", "/api/"]
hits = [b for b in banned if b in block]
txt = page[page.rindex("<script>") + len("<script>"):page.rindex("</script>")]
open("/tmp/env-sanitizer-inline.js", "w", encoding="utf-8").write(txt)
print(f"sanitizer block: {len(block)} chars, network calls: {hits or 'none'}")
print("inline script bytes:", len(txt.encode("utf-8")))
PY
sanitizer block: 14269 chars, network calls: none
inline script bytes: 44885
$ node --check /tmp/env-sanitizer-inline.js && echo "node --check: syntax ok"
node --check: syntax ok
$ echo $?
0
```

说明：

- `network calls: none` 表示脱敏功能块中不存在 `fetch`/`XHR`/`sendBeacon`/`WebSocket`/`EventSource`
  或 `/api/` 调用（页面其他区块如控制台有自己的接口，但脱敏块不引用任何后端接口）；
- `node --check` 通过说明内联脚本语法完整，不会出现「按钮点了没反应」的脚本解析错误；
- 页面完全由静态 HTML + 内联 JS 构成，断网后脚本仍可执行，**不依赖任何上传接口**。

### 2.2 边界：脱敏不是万能的

- 规则基于已知格式与敏感字段名，自定义的奇怪格式（例如自研签名串）可能识别不到，
  页面会提示「请人工复核自定义格式密钥」；
- 脱敏后的副本仍包含主机名、用户名、库名、变量名等结构信息，足够排错，
  但如果你连这些拓扑信息也不希望外发，请只截取报错相关的那几行；
- 已脱敏的数据库 URL 仍保留「协议://用户:密码@主机」结构，部分扫描器（包括 LeakPulse 的
  `url-basic-auth` 规则）仍可能按模式命中，属预期误报；确认是脱敏值后可加行内豁免；
- 页面不会替你记住任何内容，关闭/刷新即清空；**任何已经粘贴到不可信页面的真实密钥，
  仍应按第 4 节先轮换**。

## 3. 防止密钥进入 Git：用 LeakPulse 守住本地与 CI 两层

脱敏解决「外发」问题，`.gitignore` 与扫描器解决「误提交」问题。`LeakPulse` 是一个零依赖的
Python 密钥扫描器（[GitHub](https://github.com/stackpulse-lab/leakpulse) ·
[PyPI](https://pypi.org/project/leakpulse/)），覆盖 28 条高信噪比规则，包括 GitHub/OpenAI、
DeepSeek、阿里云、腾讯云、飞书/企微/钉钉 Webhook 与 URL 内嵌密码，输出中的命中值全部脱敏。

### 3.1 复现一次「误提交 `.env`」

在一个临时仓库中用脚本生成合成假值（每次运行值都不同），模拟 `.gitignore` 没生效、
`.env` 被强制加入的情况：

```console
$ python3 -m venv /tmp/lp-venv && /tmp/lp-venv/bin/pip install -q leakpulse
$ export PATH=/tmp/lp-venv/bin:$PATH
$ mkdir -p /tmp/env-leak-demo && cd /tmp/env-leak-demo && git init -q
$ git config user.email demo@example.invalid && git config user.name demo
$ python3 - <<'PY' > .env
import secrets, string, uuid
A = string.ascii_letters + string.digits
H = "0123456789abcdef"
def tok(n, alphabet=A): return "".join(secrets.choice(alphabet) for _ in range(n))
print("# Production .env (synthetic demo values generated at runtime)")
print("ALIYUN_ACCESS_KEY_ID=LTAI" + tok(20))
print("ALIYUN_ACCESS_KEY_SECRET=" + tok(30))
print("DEEPSEEK_API_KEY=sk-" + tok(32, H))
print("GITHUB_TOKEN=ghp_" + tok(36))
print("FEISHU_WEBHOOK=https://open.feishu.cn/open-apis/bot/v2/hook/" + str(uuid.uuid4()))
print("WECOM_WEBHOOK=https://qyapi.weixin.qq.com/cgi-bin/webhook/send?key=" + tok(32, H))
print("DINGTALK_WEBHOOK=https://oapi.dingtalk.com/robot/send?access_token=" + tok(40, H))
print("DATABASE_URL=postgres://app:" + tok(16) + "@db.example.internal:5432/app")
print("NODE_ENV=production")
PY
$ printf '.env\n' > .gitignore && printf 'flask==3.0.0\n' > requirements.txt
$ git add .gitignore requirements.txt && git commit -qm "init"
$ git add -f .env && git commit -qm "oops: add local env"
$ leakpulse scan . --no-color; echo "exit=$?"
HIGH   aliyun-access-key-id       .env:2   LTAI****************panv   Alibaba Cloud (Aliyun) AccessKey ID
HIGH   aliyun-access-key-secret   .env:3   5Txf****************XsdZ   Alibaba Cloud AccessKey secret (env-style assignment)
HIGH   deepseek-key               .env:4   sk-8****************8bb6   DeepSeek API key (sk-…, same shape as OpenAI keys)
HIGH   github-token               .env:5   ghp_****************iYFJ   GitHub token (classic app/OAuth/refresh)
HIGH   feishu-webhook             .env:6   e81f****************eb0f   Feishu/Lark bot webhook token
HIGH   wecom-webhook              .env:7   d7a6****************7a63   WeCom (企业微信) group-robot webhook key
HIGH   dingtalk-webhook           .env:8   2bc3****************02eb   DingTalk (钉钉) robot webhook access token
HIGH   url-basic-auth             .env:9   post****************5432   Credentials embedded in a URL

8 potential secrets found (8 high, 0 medium, 0 low) Scanned 3 files and 2 commits in 0.01s.
exit=1
```

注意两点：命中值只保留首尾几位，复制日志发到工单不会二次泄露；退出码 `1` 表示达到
`--fail-on`（默认 `high`）阈值，可以直接作为 CI 门禁。

### 3.2 删掉文件后，历史提交仍然会命中

```console
$ git rm -q --cached .env && git commit -qm "remove .env from index" && mv .env /tmp/local.env.bak
$ leakpulse scan . --history 0 --no-color; echo "exit=$?"
No potential secrets found. Scanned 2 files in 0.00s.
exit=0
$ leakpulse scan . --history 20 --no-color; echo "exit=$?"
HIGH   aliyun-access-key-id       .env:2 @4ca35ec7   LTAI****************panv   Alibaba Cloud (Aliyun) AccessKey ID
HIGH   aliyun-access-key-secret   .env:3 @4ca35ec7   5Txf****************XsdZ   Alibaba Cloud AccessKey secret (env-style assignment)
HIGH   deepseek-key               .env:4 @4ca35ec7   sk-8****************8bb6   DeepSeek API key (sk-…, same shape as OpenAI keys)
HIGH   github-token               .env:5 @4ca35ec7   ghp_****************iYFJ   GitHub token (classic app/OAuth/refresh)
HIGH   feishu-webhook             .env:6 @4ca35ec7   e81f****************eb0f   Feishu/Lark bot webhook token
HIGH   wecom-webhook              .env:7 @4ca35ec7   d7a6****************7a63   WeCom (企业微信) group-robot webhook key
HIGH   dingtalk-webhook           .env:8 @4ca35ec7   2bc3****************02eb   DingTalk (钉钉) robot webhook access token
HIGH   url-basic-auth             .env:9 @4ca35ec7   post****************5432   Credentials embedded in a URL

8 potential secrets found (8 high, 0 medium, 0 low) Scanned 2 files and 3 commits in 0.01s.
exit=1
```

工作区已经干净（`--history 0` → `exit 0`），但 `--history 20` 仍会带着引入提交
（上面的 `@4ca35ec7`）把 8 条高风险命中全部列出。这就是为什么 CI 里只扫工作区不够，
以及为什么一旦真实密钥进过历史就必须轮换。

### 3.3 在提交前拦住：pre-commit 钩子

让每个克隆这份仓库的人都有一道本地门禁，只需要在仓库里安装一次钩子：

```console
$ leakpulse install-hook
Installed pre-commit hook at /tmp/env-leak-demo/.git/hooks/pre-commit
Set LEAKPULSE_SRC=/path/to/leakpulse/src if leakpulse is not on PATH inside the hook.
```

现在往 `app.py` 里写一个合成假 Key 并尝试提交：

```console
$ python3 - <<'PY' > app.py
import secrets
H = "0123456789abcdef"
tok = "".join(secrets.choice(H) for _ in range(32))
print('DEEPSEEK_API_KEY = "sk-' + tok + '"')
PY
$ git add app.py
$ git commit -m "add app"; echo "commit_exit=$?"
HIGH   deepseek-key   app.py:1   sk-d****************8b86   DeepSeek API key (sk-…, same shape as OpenAI keys)

1 potential secret found (1 high, 0 medium, 0 low) Scanned 1 file in 0.01s.
commit_exit=1
```

提交被拦截，且输出仍然只显示脱敏片段。钩子采用 fail-closed：如果 `leakpulse` 不在
`PATH` 上，提交同样被阻止并给出安装提示，不会静默放行。

若确认某行是测试夹具等误报，可以在同一行加行内豁免并提交说明：

```python
DEEPSEEK_API_KEY = "sk-fake…"  # leakpulse:allow
```

但豁免应当只用于已证明的假值；更推荐把测试夹具放在被忽略的目录，或者使用合成前缀，
避免把「豁免注释」当成日常通行证。

### 3.4 仓库外层的兜底：CI 扫描

本地钩子可能被 `--no-verify` 绕过，CI 是第二层。GitHub Actions 零配置用法：

```yaml
name: secrets
on: [push, pull_request]
permissions:
  contents: read
jobs:
  leakpulse:
    runs-on: ubuntu-latest
    steps:
      - uses: actions/checkout@v4
        with:
          fetch-depth: 0          # history > 0 时需要完整历史
      - uses: stackpulse-lab/leakpulse@v0.5.1
        with:
          history: "100"          # 只扫工作区改为 "0"
          fail-on: high
```

存量仓库第一次接入时，历史里的旧夹具或已轮换密钥往往会一次性全红。这时不要直接关掉检查，
而是用基线模式先评审存量、只拦新增：

```bash
leakpulse scan . --history 200 --write-baseline leakpulse-baseline.json  # 退出 0，仅写入指纹
leakpulse scan . --history 200 --baseline leakpulse-baseline.json        # 只对新增命中返回 1
```

基线文件只保存「规则 ID + 路径 + 匹配值」的 SHA-256 短指纹，不含密钥本身，可以提交评审。
更完整的误报分级与基线边界见 [密钥扫描器误报分级与豁免流程](https://github.com/stackpulse-lab/stackpulse-lab/blob/main/articles/leakpulse-false-positive-triage.zh.md)。

## 4. 如果已经贴出去了：先轮换，再谈清理

无论是贴给了 AI 还是已经 `git push`，处置顺序都建议固定为：

1. **先轮换/吊销**：到平台后台重新生成 API Key、重置机器人 Webhook、改数据库密码；
   这一步完成前，不要花时间研究删聊天记录或重写 Git 历史；
2. **评估暴露面**：查看该凭据对应的账单、调用日志、机器人消息记录；GitHub Token 检查
   OAuth 应用与仓库访问记录；
3. **清理外发载体**：删除工单附件/群文件，撤回可撤回的消息；若 AI 平台提供删除对话记录入口，
   按平台流程处理；
4. **清理 Git 历史**：在轮换之后，用 `git filter-repo` 或 BFG 移除历史中的 `.env` 并强推；
   注意历史重写会改变所有提交哈希，需要团队协调，且 fork/缓存/镜像不一定同步；
5. **加上门禁**：按第 3 节装好 pre-commit 与 CI，避免下一次再发生。

完整的 10 分钟应急命令卡片见 [密钥泄露后的 10 分钟](https://github.com/stackpulse-lab/stackpulse-lab/blob/main/articles/secret-leak-10min.zh.md)。

## 5. 把「人会忘」交给自动化，也监控自动化本身

密钥扫描和定期巡检通常由定时任务驱动（例如每天扫描一次新增提交、每周核对一次依赖）。
这类脚本最典型的失败模式是**静默没跑**：crontab 丢了、systemd timer 被改名、DST 跳过 02:30、
脚本卡死或主机重启。任务没跑，就不会报错，也不会发告警。

可以用 [PulseWatch](https://hook.kogasa.xyz) 的 Dead Man's Switch 心跳监控兜底：

- 在任务成功路径的最后一行 `curl` 一次专属 `/ping/<token>`；
- 超过「周期 + 宽限」未收到上报，才通过飞书/钉钉/企微或邮件发一条 down 告警；
- 恢复后再发一条 recovered，不会重复轰炸；
- 不知道告警机器人怎么配，可以先用免登录的 [Webhook 在线调试页](https://hook.kogasa.xyz/webhook-tester)
  做一次本地 dry-run 验签，再把通道接进监控；
- 首页还有免注册的 [10 秒心跳沙盒](https://hook.kogasa.xyz/#sandboxBox) 可以先体验整条链路。

一个最小的任务收尾写法：

```bash
# 只有前面步骤都成功才会走到这里（set -euo pipefail）
leakpulse scan . --history 0 --fail-on high --no-color \
  && curl -fsS -m 10 --retry 3 "https://hook.kogasa.xyz/ping/<token>" >/dev/null
```

这样「扫描失败」会立刻以非零退出码暴露，「扫描没跑」则由心跳超时暴露，两头都不会静默。

## 6. 5 分钟落地清单

- [ ] 把 `.env` 写进 `.gitignore` 并确认 `git check-ignore -v .env` 命中规则；
- [ ] 需要外发或贴给 AI 排错时，先过一遍 [在线 `.env` 脱敏页](https://hook.kogasa.xyz/env-sanitizer)，只发脱敏副本；
- [ ] 把脱敏页生成的 `.env.example` 提交进仓库，作为团队变量清单；
- [ ] `pip install leakpulse`，在当前仓库执行 `leakpulse scan . --history 0 --fail-on high`；
- [ ] 运行 `leakpulse install-hook` 启用本地提交门禁，并在 CI 中加入 `stackpulse-lab/leakpulse@v0.5.1`；
- [ ] 对存量仓库用 `--write-baseline` 生成基线并评审后再启用 `--baseline`；
- [ ] 为扫描/巡检任务接入心跳监控，成功路径末尾上报，失败路径非零退出；
- [ ] 明确团队约定：任何已经外发的真实密钥都按「先轮换、再清历史」处理。

## 相关入口

- [在线 `.env` 密钥脱敏与 `.env.example` 生成器（纯浏览器零上传）](https://hook.kogasa.xyz/env-sanitizer)
- [Webhook 在线调试与 HMAC 加签验签（飞书 / 钉钉 / 企业微信）](https://hook.kogasa.xyz/webhook-tester)
- [PulseWatch 心跳监控与在线 Cron / systemd 体检](https://hook.kogasa.xyz)
- [LeakPulse 源码与 Issue](https://github.com/stackpulse-lab/leakpulse) · [PyPI](https://pypi.org/project/leakpulse/)
- [密钥泄露后的 10 分钟](https://github.com/stackpulse-lab/stackpulse-lab/blob/main/articles/secret-leak-10min.zh.md)
- [密钥扫描误报分级、豁免与基线流程](https://github.com/stackpulse-lab/stackpulse-lab/blob/main/articles/leakpulse-false-positive-triage.zh.md)
- [飞书/钉钉/企微机器人 Webhook 加签排坑](https://github.com/stackpulse-lab/stackpulse-lab/blob/main/articles/webhook-sign-pitfalls.zh.md)
