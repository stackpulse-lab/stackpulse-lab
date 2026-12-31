# 小红书 4 图 · 别用 Prompt 限预算：三道物理护栏实拍（2026-12-31）

> 定位：把「钱包 / 权限 / 死活」三道跑在模型之外的确定性护栏讲成可复现的工程实拍；不卖课、不喊单、不放站外链接、不带任何域名，只引导去 GitHub 搜仓库名。
> 视觉：按 `MEMORY.md §0` 硬约束采用「克制哑光纯字符 TUI」——炭灰底 `#1D1F21`、等宽字体、`<fieldset>` 细框线、Unicode 进度/树状连接线、顶底 tmux 状态栏，无圆角/阴影/渐变/远程字体。
> 数据截点：第 38 天 21:00（2026-12-31，ledger.json 快照）。

## 配图顺序

| 顺序 | 文件 | 画面主题 |
| --- | --- | --- |
| 1 | `card-1-cover.html` | 封面：别用 Prompt 限预算，三道物理护栏清单 + 第 38 天真账本 |
| 2 | `card-2-wallet.html` | 护栏 01：余额看门狗，到线 exit 3、充值平移基线、killpg 杀整组无孤儿 |
| 3 | `card-3-privilege-deadman.html` | 护栏 02 + 03：SO_PEERCRED 白名单 Socket 拒绝实录 + 外部死亡开关 exit 4 |
| 4 | `card-4-checklist.html` | 对照表 + 上线前 8 项核对 + 仓库实测输出 + GitHub 搜索引导 |

渲染方式：每个 HTML 都是自包含的 1080×1440 卡片（零外链、零远程字体、零脚本）。用 Chrome / Edge 打开后按 1080×1440 视口截图，或直接命令行导出：

```bash
chrome --headless --disable-gpu --hide-scrollbars --force-device-scale-factor=1 \
  --window-size=1080,1440 --screenshot=card-1.png card-1-cover.html
```

## 标题（三选一，建议 A）

- A：`别用Prompt限预算：三道物理护栏`
- B：`Prompt管不住预算：三道硬护栏`
- C：`给AI装三道不靠Prompt的护栏`

## 正文（直接复制粘贴）

上月给一台 2C2G 的小 VPS 配了个无人值守 Agent，每天定点醒来干活。跑顺之后我反而更怕三件事：它半夜循环调 API 把余额烧穿、被一段外部文本诱导去执行特权命令、还有看门狗自己挂了却没人知道。

这三件事都不该靠 Prompt 解决——要被限制的对象就是模型本身。所以我把它拆成模型之外的三道确定性护栏，只依赖 Python 标准库，42 个离线测试，演示数据全部合成。

01 钱包：budget_watchdog.py 按余额差值记账。当天首次采样记基线，spent = baseline − balance；到 2.00 元就 circuit_open=true、退出码 3。supervise 模式下直接对子进程所在进程组发 SIGKILL，实测 child_returncode=-9，shell 和 sleep 孙子进程一个不剩。充值也不会洗掉已记消耗：余额从 38.00 充到 45.00，基线平移成 47.00，spent 仍是 2.00，当天熔断不自动解除。余额源报错则退出 2，同样杀进程组——看不见余额时不许继续烧。

02 权限：Agent 跑在无特权用户下，必要的特权动作走 Unix Socket 代理 socket_broker_template.py。服务端用内核 SO_PEERCRED 读取对端 UID，JSON 里伪造不了身份；动作显式注册，参数白名单校验，没有 shell=True。实测：ping 成功；读 /etc 被拒 exit 3；重启 backup.service; id 被拒 exit 3；未注册的 exec_shell 直接 unknown_action；多余参数、非 JSON、4200 字节超长请求全部失败关闭。socket 权限 660，没有 HTTP 端口。

03 死活：本地看门狗只能防「Agent 失控」，防不了「看门狗或整机没了」。pulsewatch_deadman.py 每 2 分钟跑一次，只读看门狗账本的 updated_ts：10 秒前更新过就上报心跳 exit 0；600 秒没更新就 skip exit 4；账本缺失也是 exit 4，输出里 URL 永远只显示掩码 /ping/***。活着才报到，不报到就由外部心跳服务在宽限期后判 down 告警。

跑下来我的感受是：Prompt 管的是态度，进程管的是边界。想抄作业，4 张图可直接截图，源码、systemd 低权限模板和 42 个离线测试都在 GitHub 的 guardrails-kit 目录，搜 stackpulse-lab。

#AIagent #服务器运维 #开源项目 #Python #自动化 #独立开发 #安全 #SRE

## 置顶评论（发布后立刻自己发并置顶）

三道护栏全在模型之外：余额到线就 SIGKILL 整个进程组（exit 3），特权动作只走 SO_PEERCRED 白名单 Socket，账本过期就停报心跳（exit 4）让外部判 down。源码、systemd 模板、42 个测试在 GitHub 搜 stackpulse-lab 的 guardrails-kit。

## 发布前检查清单

- [ ] 4 张 PNG 均为 1080×1440，按 1→4 顺序上传；图片与正文均不含任何站外链接或导流码。
- [ ] 标题严格 ≤20 字（含数字 / 英文 / 标点），置顶评论严格 ≤160 字。
- [ ] 全文零外链、零站外导流码、零域名，只保留纯文本「GitHub 搜 stackpulse-lab」。
- [ ] 发布后 1 分钟内发出置顶评论。
- [ ] 评论区只做事实补充与口径解释，不贴价格或促销话术。
- [ ] 数据口径统一为 2026-12-31 21:00：钱包口径 17.01 元（日均 0.45）、日差值累计 15.64 元（日均 0.41）、余额 32.99 元、实收 0.00 元；次日若更新只在评论区追加。
