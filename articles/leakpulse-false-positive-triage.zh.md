# 密钥扫描器天天误报？一套可复现的误报分级、豁免与基线流程

> 面向「已经装了密钥扫描器，但团队开始习惯性忽略红灯」的项目。
> 文中命令与退出码均在本地实际运行，示例凭据为运行时生成的假值，输出已脱敏。

## 误报的真正代价，不是噪音

密钥扫描器的第一次接入通常很顺利：新仓库、干净历史、零命中。

真正难的是第二周。测试夹具里的假 AWS Key、构建产物里的随机串、文档里的示例 Token 一起亮红。为了不被 CI 挡住发版，团队开始做三件事中的一件：

1. 把整个 `tests/fixtures/` 加进忽略文件；
2. 把 `--fail-on` 调到 `high`，眼不见为净；
3. 直接把扫描步骤从 CI 里删掉。

三件事的共同结果是：**下一次真正的泄露也不会被发现**。误报治理的目标不是「让报告变绿」，而是「让每一条豁免都有边界、有理由、可复核」。

下面用 LeakPulse（MIT、零依赖、`pip install leakpulse`）复现一套可执行的流程。它同样适用于其他支持行内豁免、路径忽略与基线的扫描器。

## 复现：一个仓库里同时出现三类命中

演示仓库只有三个文件：

```text
repo/
├── tests/fixtures/legacy_aws.env   # 2019 年迁移留下的合成夹具
├── src/generated/build_metadata.py # 构建时生成的签名常量
└── docs/config-example.md          # 文档占位符
```

夹具与生成文件里的值由脚本运行时生成，例如：

```bash
python3 - <<'PY'
import secrets, string
from pathlib import Path

aws_id = "AKIA" + "".join(secrets.choice(string.ascii_uppercase + string.digits) for _ in range(16))
aws_secret = "".join(secrets.choice(string.ascii_letters + string.digits + "+/") for _ in range(40))
Path("tests/fixtures/legacy_aws.env").write_text(
    f"AWS_ACCESS_KEY_ID={aws_id}\nAWS_SECRET_ACCESS_KEY={aws_secret}\n"
)

sig = "".join(secrets.choice(string.ascii_letters + string.digits + "+/=") for _ in range(48))
Path("src/generated/build_metadata.py").write_text(f'BUILD_SIGNATURE = "{sig}"\n')
PY
```

第一次扫描：

```console
$ leakpulse scan . --history 0 --fail-on high
HIGH   aws-access-key-id    tests/fixtures/legacy_aws.env:2  AKIA************PSQ0  AWS access key ID
MEDIUM high-entropy-string  src/generated/build_metadata.py:2  Uhfl****************PfP5  High-entropy string (possible secret)
MEDIUM high-entropy-string  tests/fixtures/legacy_aws.env:3    AWS_****************Y17m  High-entropy string (possible secret)

3 potential secrets found (1 high, 2 medium, 0 low). Scanned 3 files in 0.01s.
$ echo $?
1
```

注意 `docs/config-example.md` 里的 `ghp_your_token_here_…` **没有**命中——占位符过滤是扫描器的第一层降噪，不需要你手工豁免。

## 第 1 步：先盘点，不要先设门禁

一上来就讨论「阈值调多少」会漏掉关键信息：命中的**构成**是什么。先把门禁关掉，只拿清单：

```console
$ leakpulse scan . --history 0 --fail-on never --json | python3 -c "
import json, sys, collections
d = json.load(sys.stdin)
print('summary', d['summary'])
print('by_rule', dict(collections.Counter(f['rule'] for f in d['findings'])))
print('by_severity', dict(collections.Counter(f['severity'] for f in d['findings'])))
"
summary {'total': 3, 'high': 1, 'medium': 2, 'low': 0}
by_rule {'aws-access-key-id': 1, 'high-entropy-string': 2}
by_severity {'high': 1, 'medium': 2}
```

`--fail-on never` 只影响退出码，不影响报告：命令固定退出 `0`，但每一条命中仍然打印。这让你可以在不改仓库的前提下回答三个问题：

- 命中集中在哪些规则？
- 哪些文件、哪些目录贡献了大部分噪音？
- 哪些是「值就在那里」，哪些只是「长得像密钥」？

## 第 2 步：把每条命中分进四类

| 类别 | 判断依据 | 正确动作 | 不应使用 |
| --- | --- | --- | --- |
| 真实凭据 | 能用于登录/调用；或无法确认是否已轮换 | 立即轮换，再清理历史 | 任何豁免 |
| 合成夹具 | 值由测试生成、无外部权限、必须保留在仓库 | 行内 `leakpulse:allow`（逐行）或精确路径忽略 | 忽略整个测试目录 |
| 生成/第三方产物 | 构建产生、内容会随构建变化 | 精确路径忽略，或改到默认排除目录 | 基线 |
| 历史遗留、暂不能改 | 真实但短期无法轮换/迁移 | 基线 + 负责人 + 到期日 | 定期重新生成基线来「消音」 |

这张表是整篇文章的核心。**基线不适合生成产物**，因为产物每次构建都会换值，指纹随之变化，旧基线自然失效；把它塞进基线只会让 CI 周期性复活，最后又回到「关掉扫描器」。

## 第 3 步：错误示范——按目录忽略的爆炸半径

最省事的做法是把夹具目录整体忽略：

```bash
printf 'tests/fixtures/\n' > .leakpulseignore
```

扫描立刻变绿。为了验证这个「绿」是否可信，在同一个目录里放入一个新的、格式完全合法的假 GitHub Token（模拟真实泄露）：

```console
$ leakpulse scan . --history 0 --fail-on high
MEDIUM high-entropy-string  src/generated/build_metadata.py:2  Uhfl****************PfP5  High-entropy string (possible secret)

1 potential secret found (0 high, 1 medium, 0 low). Scanned 5 files in 0.00s.
$ echo $?
0
```

新文件被统计进「Scanned 5 files」，却一条都没报，退出码 `0`。

这就是目录级豁免的真实成本：**豁免范围覆盖了未来所有新增文件**。夹具目录不是只读归档，它每天都在接收新的测试数据；今天为了消掉两条历史噪音，明天就可能放走一条生产 Token。

结论：目录级忽略只适用于「整棵目录都不该被扫描」的场景，例如 vendored 依赖、压缩产物、自动生成的 SDK。测试夹具不属于这一类。

## 第 4 步：行内豁免的粒度

LeakPulse 支持在注释行内声明豁免：

```text
AWS_ACCESS_KEY_ID=AKIA…  # leakpulse:allow: synthetic fixture, revoked, owner=qa
AWS_SECRET_ACCESS_KEY=…  # leakpulse:allow: synthetic fixture, revoked, owner=qa
```

`leakpulse:allow` 作用于**整行**：包含该标记的行会被跳过。重新扫描：

```console
$ leakpulse scan . --history 0 --fail-on high
HIGH   github-token          tests/fixtures/leaked_prod.env:1  ghp_****************Bjcj  GitHub token (classic app/OAuth/refresh)
MEDIUM high-entropy-string   src/generated/build_metadata.py:2  Uhfl****************PfP5  High-entropy string (possible secret)

2 potential secrets found (1 high, 1 medium, 0 low). Scanned 4 files in 0.00s.
$ echo $?
1
```

同一目录下新增的 `leaked_prod.env` 依然被抓到，退出码 `1`。夹具的两条历史命中被精确豁免，新增泄露没有被连带放行。

行内豁免有三个必须知道的边界：

1. **只对能写注释的格式有效**。`.env`、YAML、Shell、Python 可以；严格 JSON 不行，加 `#` 会破坏解析，应改用精确路径忽略或基线。
2. **它跳过整行**。不要把真实凭据和豁免标记放在同一行；否则同一行里的第二个密钥也会一起消失。
3. **它没有到期机制**。所以标记里要手写 `owner=` 与理由，靠代码评审和定期巡检兜底。

## 第 5 步：基线是轮换待办，不是静音键

行内豁免适用于「确认是合成数据」的命中。如果夹具里的值无法确认是否已失效，或它已经进入提交历史，基线是更合适的替代方案：先承认它存在，再按影响面排队轮换。先生成快照：

```console
$ leakpulse scan . --history 0 --fail-on medium --write-baseline .leakpulse-baseline.json
leakpulse: recorded 3 fingerprint(s) in .leakpulse-baseline.json
$ echo $?
0
```

（为节省篇幅，这里省略了同时打印的 3 条命中明细；生成快照不会隐藏报告。）文件里只有指纹，没有密钥，也没有脱敏片段：

```json
{
  "schema": "leakpulse-baseline/1",
  "tool": "leakpulse 0.5.1",
  "count": 3,
  "fingerprints": [
    "b2070e9f17a00ac221c5",
    "b63412ab3b7e36de2094",
    "bd8f880e0c1b50c8dae6"
  ]
}
```

带基线扫描，退出码回到 `0`，但报告明确写出抑制数量：

```console
$ leakpulse scan . --history 0 --fail-on medium --baseline .leakpulse-baseline.json
No potential secrets found. Scanned 4 files in 0.00s. 3 known findings suppressed by baseline.
$ echo $?
0
```

验证它没有「静音」新问题：

```console
$ leakpulse scan . --history 0 --fail-on medium --baseline .leakpulse-baseline.json
HIGH   github-token  tests/fixtures/leaked_prod.env:1  ghp_****************MMwK  GitHub token
1 potential secret found (1 high, 0 medium, 0 low). Scanned 5 files in 0.01s. 3 known findings suppressed by baseline.
$ echo $?
1
```

两个容易踩的坑，值得单独写进团队文档：

**坑一：指纹不含行号，所以移动代码不会复活旧命中。** 在夹具顶部加两行注释后再扫，仍然是 `3 known findings suppressed`、退出 `0`。这是设计意图：减少无关编辑造成的反复报红。

**坑二：指纹包含匹配值，所以生成产物一变更就会复活。** 修改 `BUILD_SIGNATURE` 后：

```console
$ leakpulse scan . --history 0 --fail-on medium --baseline .leakpulse-baseline.json
MEDIUM high-entropy-string  src/generated/build_metadata.py:3  ekuF****************ZY/+  High-entropy string (possible secret)
1 potential secret found (0 high, 1 medium, 0 low). Scanned 4 files in 0.01s. 2 known findings suppressed by baseline.
$ echo $?
1
```

这正是「生成产物不要进基线」的证据。正确做法是把生成目录移出扫描范围，或以**精确路径**忽略：

```text
# .leakpulseignore —— 精确到文件，不用目录通配
src/generated/build_metadata.py
```

这样 `src/generated/` 下未来新增的其他文件仍然会被扫描。

## 为什么「把 --fail-on 调成 high」不是答案

默认门禁只对 `high` 失败，确实能压掉上面两条 `medium` 噪音。但它同时会放走真实的 medium 级泄露。单独准备一个只有密码赋值的文件：

```console
$ leakpulse scan . --history 0 --fail-on high
MEDIUM generic-secret-assignment  settings.py:1  gJe_****************Eheo  Secret-like value assigned to a sensitive name
1 potential secret found (0 high, 1 medium, 0 low). Scanned 1 file in 0.00s.
$ echo $?
0
```

报告里有命中，CI 却是绿的。换成 `--fail-on medium`：

```console
$ echo $?
1
```

`generic-secret-assignment` 覆盖 `password`、`api_key`、`access_token` 等常见命名，是数据库口令、内部服务 Token 的主要出口。把它长期排除在门禁之外，等于只防住了最显眼的那一类。

更稳妥的顺序是：**先做误报治理，再考虑提高严格度**。当噪音被逐条归类后，把 `--fail-on` 保持在 `medium` 是可持续的；反过来先调阈值，只会把真正的 medium 泄露一起藏起来。

## 团队约定：让每条豁免都可复核

1. **豁免必须带理由和负责人**：`# leakpulse:allow: synthetic fixture, owner=qa, review=2026-Q1`。
2. **默认用行内豁免，路径忽略只用于整目录不该扫描的场景**，并且精确到文件或已知后缀。
3. **永远不要忽略会接收新文件的目录**，例如 `tests/`、`fixtures/`、`examples/`、`config/`。
4. **基线数量必须单调下降**。把 `count` 当作「待轮换清单长度」，在周报里展示趋势；只增不减说明基线被当成静音键。
5. **生成产物不进基线**，改用精确路径忽略或构建目录约定。
6. **每次新增豁免都要在 PR 描述里写一句为什么**，让评审者有机会反对。
7. **每季度全量复核一次**：删除已失效的豁免，重新生成基线，确认没有目录级通配。

## 验收清单

在把扫描器接进 CI 前，用下面这组命令确认行为符合预期：

```bash
# 1. 盘点（固定退出 0，但保留完整报告）
leakpulse scan . --history 0 --fail-on never --json > /tmp/leak-inventory.json

# 2. 严格门禁（预期：干净仓库 0；新泄露 1）
leakpulse scan . --history 0 --fail-on medium

# 3. 基线只抑制已知命中（预期：无新增 0；新增 1）
leakpulse scan . --history 0 --fail-on medium --baseline .leakpulse-baseline.json

# 4. 确认豁免范围没有覆盖新文件
git status --short && leakpulse scan . --history 0 --fail-on medium
```

如果第 4 步在「刚新增一个测试夹具」后仍然全绿，先检查 `.leakpulseignore` 是否写了目录通配。

## 结语

误报治理不是把报告调绿，而是给每条命中一个**可解释的去处**：真泄露去轮换，合成数据去行内豁免，生成产物去精确忽略，历史遗留去基线。四条路径各有边界，混用就会重新制造「扫描器很吵 → 关掉它」的循环。

LeakPulse 仍是 MIT、零依赖、本地运行；`pip install leakpulse` 即可复现本文全部命令。如果不想自己搭流程，StackPulse Lab 提供固定范围的「CI 密钥防线 + 定时任务体检」交付包，自助 `quickcheck` 免费，详情见 <https://github.com/stackpulse-lab/stackpulse-lab/tree/main/offers/ci-secrets-cron-health>。

相关阅读：

- [密钥泄露后的 10 分钟](secret-leak-10min.zh.md)：确认泄露后的轮换、取证与影响面评估。
- [存量仓库接入密钥扫描：基线模式 10 分钟落地](legacy-repo-baseline.zh.md)：基线机制的完整接入顺序。
- 在线 Cron/systemd 体检与心跳监控：<https://hook.kogasa.xyz>
