# 掘金 / V2EX「分享创造」首发成品稿

## 标题备选
- **V2EX**：`做了套零依赖 Python 运维小工具 + 在线定时任务心跳监控（免费 3 监控位，支持飞书/企微/钉钉）`
- **掘金**：`告别定时任务静默失败与密钥手滑泄露：我用 Python 标准库撸了一套零依赖运维工具集`

## 正文（可直接复制粘贴）

做运维和后端开发经常遇到三个很琐碎、但一旦踩中就半夜报警的坑：
1. **定时任务静默挂了没人知道**（备份脚本退出码非 0、夏令时 `02:00` 漏跑/双跑、或者线上改了 crontab/systemd 没人同步）；
2. **不小心把 DeepSeek / 阿里云 / 腾讯云 / 飞书 Webhook 密钥提交进了 Git**，而且存量老仓库接扫描器动辄满屏红灯根本推不动；
3. **每次查端口占用都要现翻 `ss -tulnp` 参数**。

因为内网和 CI 机器经常不想装一堆重依赖或 Go 二进制，所以我用 **纯 Python 标准库（零第三方依赖、MIT 开源、全套单测 + CI）** 做了 4 个小而锋利的工具，打包在 **StackPulse Lab**：

### 1. 在线免费工具 + 心跳监控：**PulseWatch**（打开即用）
- **免费免登录 Cron / DST 体检**：https://hook.kogasa.xyz/cron-dst-checker
- **免费 systemd `OnCalendar` 体检**：https://hook.kogasa.xyz/systemd-oncalendar-checker
- **定时任务心跳监控（Dead Man's Switch）**：https://hook.kogasa.xyz/dead-mans-switch
  - 在任何 cron 或 systemd 任务末尾加一行 `&& curl -fsS -m 10 --retry 3 https://hook.kogasa.xyz/ping/<token>`；
  - 超过「周期 + 宽限时间」没报到，自动通过 **飞书 / 企业微信 / 钉钉** 群机器人推送一次失联告警，恢复后再推一次恢复通知，绝不刷屏；
  - 自带实时 SVG 状态徽章，免费版直接给 3 个监控位，也支持零依赖 MIT 自部署（源码：https://github.com/stackpulse-lab/pulsewatch）。

### 2. 三款可离线安装的零依赖 CLI（已全部上架 PyPI）
- **密钥泄露扫描器 `LeakPulse`**：`pip install leakpulse`
  - 内置 28 条规则（含 **DeepSeek、阿里云、腾讯云、飞书/企微/钉钉 Webhook、爱发电 Token** 等国产高频特征）；
  - 支持**存量仓库基线模式**（`--write-baseline / --baseline`，把存量当成按爆炸半径排序的轮换待办，CI 只拦截新增泄露），支持 **SARIF 2.1.0（直连 GitHub Code Scanning）** 与离线单文件 HTML 审计报告。
- **Cron & systemd 体检 `CronPulse`**：`pip install cronpulse-cli`
  - 解释表达式、检测夏令时跳过/双跑、拦截 2 月 30 日永不触发与 Quartz `L/W/#` 误用、支持 `crontab` 与 `systemd *.timer` 清单漂移检查（174 项测试）。
- **Linux 端口清单与漂移排查 `PortPulse`**：`pip install portpulse-cli`
  - 直读 `/proc/net`，输出端口/进程清单、冲突定位与基线漂移检查。

### 项目总览与开源地址
- GitHub 主页：https://github.com/stackpulse-lab/stackpulse-lab
- 如果工具帮你的团队省了时间，也欢迎在爱发电支持 Pro 托管版（9.9 元/月解锁 50 监控位）：https://afdian.com/a/stackpulse-lab

欢迎大家试用拍砖，提 Issue 或反馈你最常踩的运维坑，我会持续迭代！
