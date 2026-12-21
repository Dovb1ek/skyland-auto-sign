# 配置参考

> 适用：GitHub Actions 版（main 分支，2026-12-21 起）｜状态：现行｜最后核对：2026-12-21

这份文档列出程序会读取的全部配置项：在哪里填、默认值是什么、哪段代码在用，以及旧版本留下的配置。第一次使用按仓库根目录的 [README](../README.md) 做就行，那里只写了最常用的三项。

## 配置从哪里来

一条配置要生效，得先过三关：

1. **工作流的 `env:`**（`.github/workflows/auto_sign.yaml`）。它决定网页上填的 Secret / Variable 会不会传给 `python src/main.py`。
2. **仓库的 Secrets / Variables**（Settings → Secrets and variables → Actions）。形如 `${{ secrets.X || vars.X }}` 的写法，同名 Secret 和 Variable 同时存在时用 Secret，否则用 Variable，都没有就是空字符串。
3. **程序启动时**。`src/main.py` 先加载 `src/push/config.ini`（仓库里是空文件），然后 `src/engine.py` 的 `options_from_env()` 读取环境变量，拼出本次运行参数。

由此有三条规则：

- 工作流 `env:` 里没写的变量，网页上建了同名 Secret 也不会有值。
- `TOKEN`、`SC3_SENDKEY`、`SC3_UID` 只映射了 `secrets.*`，必须建在 Secrets；`EXIT_WHEN_FAIL` 只映射了 `vars.*`，必须建在 Variables。
- 八个 `SKYLAND_*` 都是 `secrets.X || vars.X`，放哪边都行。

保存后的配置和提交后的工作流，都会在下一次运行时生效，正在跑的任务不受影响。

## 基础配置与通知

| 名称 | 填写位置 | 必填 | 不填时 | 代码读取位置 |
| --- | --- | --- | --- | --- |
| `TOKEN` | Secrets | 是 | 找不到可用 Token，运行直接失败 | `src/skyland.py` `_tokens_from_env()` |
| `SC3_SENDKEY` | Secrets | 否 | 不推送 | `src/push/serverchan3.py` `push_serverchan3()` |
| `SKYLAND_COMMUNITY` | Secrets 或 Variables | 否 | 开启全部社区任务 | `src/engine.py` `options_from_env()` |
| `EXIT_WHEN_FAIL` | Variables | 否 | 开启（工作流默认传 `on`） | `src/engine.py` `options_from_env()`、`src/main.py` 返回值 |

### TOKEN

第一步取得的账号凭证。多个账号用英文逗号分隔，例如 `Token1,Token2`。程序会去掉每项首尾空格、丢弃空项并去重（`src/skyland.py` 的 `parse_user_token()` 和 `_tokens_from_env()`）。如果粘贴的是整段 JSON，`parse_user_token()` 会自动取 `data.content`。

单次运行会依次处理所有 Token，某个账号失败不影响后面的账号，但整体结果会记为失败。

### SC3_SENDKEY

只能填一个 SendKey，新旧两种 Key 二选一，不要用逗号拼接。两种 Key 的写法、对应推送地址和 Server酱 Max 迁移步骤见下方 [手机推送与 Server酱 Max 迁移](#手机推送与-server酱-max-迁移)。

### SKYLAND_COMMUNITY

社区任务总开关。填 `off`、`0`、`false`、`no` 时关闭全部社区任务，只保留游戏签到；填其他非空值或不填都表示开启。不区分大小写，前后空格会被去掉。

总开关和其余七个 `SKYLAND_*` 参数的关系：总开关关闭时，其他参数填了也不会执行；总开关开启时，其余参数各自控制单项。详见下一节。

### EXIT_WHEN_FAIL

决定任务失败时工作流是否显示红叉。填 `off`、`0`、`false`、`no` 表示关闭（失败也返回退出码 0，页面显示绿色），其他非空值或不填表示开启。

判断逻辑在 `src/main.py`：`options.exit_when_fail and not result.success` 时返回 1，其余返回 0。这个变量在工作流里写成 `${{ vars.EXIT_WHEN_FAIL || 'on' }}`，只从 Variables 读取，建到 Secrets 里不会生效。关闭后失败原因仍完整写在日志里，推送也照常发送。

## 社区任务参数

七项都是可选的，不需要调整就不用新建。总开关 `SKYLAND_COMMUNITY` 开启（默认）时，各项才按填写值生效；总开关填 `off` 后整块跳过，所有社区任务都不执行。

| 名称 | 用途 | 填写内容 | 不填时 |
| --- | --- | --- | --- |
| `SKYLAND_COMMENT` | 评论单项开关 | `off`、`0`、`false`、`no` 关闭；其他非空值或不填开启 | 开启评论 |
| `SKYLAND_COMMENT_CHECK` | 评论前查询今日完成进度 | `off` 等关闭；其他非空值或不填开启 | 开启，只补差额 |
| `SKYLAND_VIEW_COUNT` | 每天浏览帖子篇数 | 非负整数 | `5` |
| `SKYLAND_LIKE_COUNT` | 每天点赞帖子篇数 | 非负整数 | `10` |
| `SKYLAND_SHARE_COUNT` | 每天分享次数 | 非负整数 | `1` |
| `SKYLAND_COMMENT_COUNT` | 每天评论条数 | `0`～`5`，超过 5 按 5 算 | `5` |
| `SKYLAND_COMMENT_TEXTS` | 自定义评论文案 | 多条用竖线 `\|` 或换行分隔，文案本身不要含竖线 | 内置 5 条友善文案 |

填写规则（解析代码在 `src/engine.py` 的 `_env_bool()`、`_env_int()`、`_env_texts()`）：

- 开关类：`off`、`0`、`false`、`no` 为关闭，其余非空值为开启，大小写不敏感，首尾空格自动去掉；空值或不填使用默认值。
- 数量类：读取为整数，负数按 `0` 处理；不是整数时日志输出一条警告并使用默认值。
- 评论条数在 `_community_config_from_options()` 与 `src/community.py` 的 `run()` 里两次限制在 5 条以内；`SKYLAND_COMMENT` 关闭时评论数直接置 0。
- 文案按 `|` 和换行切分，去掉空项并去重，顺序保留；运行时会先打乱顺序再轮流使用，条数超过文案总数时循环使用。

实际执行规则（`src/community.py`）：

- 只处理《明日方舟：终末地》版区（`gameId=3`）。账号看不到这个版区时输出「账号未找到该版区，跳过」，不算失败。
- 检票（版区签到）先查状态再决定是否提交；返回「重复签到」「已签到」「已检票」「已分享」「已经分享」一类提示时按已完成处理。
- 评论前默认先查今日评论任务进度：已完成（例如 5/5）就跳过评论；只完成一部分时只补差额；确认任务上限后还会把评论数量再压到任务上限以内。进度查询失败时会跳过本次评论，避免重复刷评论，日志里会写明原因。
- 关闭 `SKYLAND_COMMENT_CHECK` 后不再查进度，直接按配置条数评论。手动重跑或异常重跑时可能对同一帖重复评论，一般不建议关闭。
- 每条评论发出前会检查当前账号是否已在该帖留过评论，已留过的帖子跳过。
- 浏览、点赞、分享、评论中单条失败只记在「部分操作提示」里，不影响整体成功；获取版区列表失败或检票失败会让该账号记为失败。
- 评论文案本身不能含竖线，竖线只作分隔符。例如 `写得很用心，支持一下|感谢分享，学到了` 会拆成两条。

## 手机推送与 Server酱 Max 迁移

推送是可选的，不填 `SC3_SENDKEY` 也能正常签到，只是收不到手机通知。两种 SendKey 都填在同一个 `SC3_SENDKEY` 里：

| SendKey 类型 | 形如 | 程序请求的地址 | 说明 |
| --- | --- | --- | --- |
| 旧 Server酱³ 主 SendKey | `sctp...` | `https://sctapi.ftqq.com/{SendKey}.send` | 在 Server酱 Max 开启「旧 Key 接管」后由官方转发过去 |
| Server酱 Max 新 Key | `scx-<uid>-...` | `https://<uid>.max.ft07.com/{SendKey}.send` | 程序自动解析 `uid` 拼专属域名，不需要开启「旧 Key 接管」 |

两者都不使用已被移除的 Bot API，也没有调用新版 `POST /v1/send`，走的是 [兼容接口](https://doc.max.ft07.com/api/compat.md)。以 `scx-` 开头但格式不完整的值会直接记录一条错误日志，不发出请求。

推送标题为「森空岛自动签到结果 - 日期」，日期固定按北京时间（UTC+8）计算；运行失败时也会推送，内容和日志一致。发送成功要求 HTTP 200，且响应 JSON 带 `code` 字段时其值为 `0`；否则记一条失败日志。

Server酱³ 将于 2027 年第一季度停止运营，新版本是 [Server酱 Max](https://max.ft07.com/)。原 Server酱³ 用户的迁移步骤：

1. 打开 [快速迁移入口](https://max.ft07.com/mo3)。
2. 输入主 SendKey 和邮箱，按提示安装并登录 Server酱 Max App。
3. 在 App 里开启「旧 Key 接管」。

完成后原来的 `SC3_SENDKEY`（`sctp...` 主 SendKey）和工作流都不用改，子 AppKey 与原来的 `scm...@ft07.com` 收件邮箱也会延续。详细说明见 [SC3 老用户迁移指南](https://doc.max.ft07.com/quickstart/sc3/)。

## 运行时间

默认在每天北京时间约 **05:23** 自动运行（GitHub 高峰期会晚几分钟到几十分钟，属正常）。想改时间，改的是工作流里的 cron 表达式，程序代码和 Secrets / Variables 都不用动。

### 改哪里

- 文件：`.github/workflows/auto_sign.yaml`
- 位置：`on:` → `schedule:` 下的 `- cron: '23 21 * * *'`。这是现在的默认值，UTC 21:23 对应北京时间次日 05:23。
- 同文件顶部的 `workflow_dispatch:` 是手动触发入口（Actions 页面的 **Run workflow**），保留它，别顺手删掉。
- 触发时间不看 `src/` 里的代码，也不看 Secrets / Variables；工作流里的 `TZ: Asia/Shanghai` 只影响程序日志和推送标题里的时区，不会改变触发时间。

### 怎么改

1. 打开自己仓库里的 `.github/workflows/auto_sign.yaml`。在 GitHub 仓库页面找到这个文件，点右上角铅笔图标 **Edit**；也可以拉到本地改完再提交。
2. 找到 `on:` → `schedule:` → `- cron: '23 21 * * *'`。
3. 按 **UTC 时间**把它换成新的 5 段式 cron（分 时 日 月 周），单引号保留。顺手把上面那行 `# UTC 21:23 = 北京时间 05:23...` 的中文注释也改掉，免得以后自己看不明白。
   - 换算方法：北京时间 = UTC + 8。目标时间在北京时间 **08:00–23:59** 之间，UTC 小时就是北京小时减 8，日期不变；在 **00:00–07:59** 之间，UTC 是前一天，小时为北京小时加 16。每天运行的话，日、月、周保持 `*` 即可。
   - 比如想每天北京时间 **07:30** 跑，UTC 是前一天 **23:30**，写成 `- cron: '30 23 * * *'`。
   - 想每天北京时间 **22:10** 跑，UTC 是当天 **14:10**，写成 `- cron: '10 14 * * *'`。
4. 提交到默认分支 `main`（网页上点 **Commit changes**）。其他步骤、Secrets / Variables 和 `env:` 都不用管。

cron 的五段含义和填写范围：

| 段 | 含义 | 能填什么 | 默认值 |
| --- | --- | --- | --- |
| 第 1 段 | 分钟 | `0` 到 `59` | `23` |
| 第 2 段 | 小时 | `0` 到 `23`（UTC） | `21` |
| 第 3 段 | 日 | `1` 到 `31`，或 `*` | `*`（每天） |
| 第 4 段 | 月 | `1` 到 `12`，或 `*` | `*`（每月） |
| 第 5 段 | 星期 | `0` 到 `6`（`0` 是周日），或 `*` | `*`（每天） |

只打算一天跑一次的话，改前两段就行，后三段保持 `* * *`。也可以写成多行 `- cron: '...'` 一天跑几次，但每次都会完整跑一轮（已经签过会提示今日已签到，评论、分享也不会超过每日上限），没必要设得太勤。

### 怎么确认改好了

1. 提交后去仓库 **Actions → Auto Sign** 看一眼，如果页面没有报工作流语法错误，而且 **Run workflow** 按钮还在，格式这关就过了。
2. 点一次 **Run workflow → Run workflow**，确认改动没把任务本身弄坏。这一步只能验证任务能跑，验证不了新的定时时间。
3. 到了你设定的北京时间，再回 **Actions** 看有没有一条 `schedule` 触发的 **Auto Sign** 记录。改完不会立刻补跑，要等下一个符合条件的时间点。
4. 不想等的话，可以临时把 cron 改到 5 到 15 分钟后的 UTC 时间，提交后等 `schedule` 记录出现，再改回目标时间。测试多跑的那次会真的签到，这是正常的。

### 要留意的地方

- cron 必须按 UTC 写。把北京时间直接抄进去会晚 8 小时：`23 5 * * *` 实际在北京时间 **13:23** 跑；跨日算错了还可能跑到别的日期。
- GitHub Actions 的免费定时任务不保证卡点触发。高峰期（尤其整点）晚几分钟到几十分钟很常见，偶尔也会漏掉一次。建议避开整点，并且放在游戏每日重置之后，默认的 `05:23` 本来就是这样选的。改到重置之前，可能影响当天签到和社区任务的日期判断。
- 频率别设太高。GitHub 定时任务最短间隔大约 5 分钟，设太密容易被延迟或丢弃；一天多跑几轮也不会多得什么。
- 定时只在默认分支 `main` 上生效，改在别的分支不会按新时间执行。
- 公开仓库大约 60 天没有任何提交等活动时，GitHub 会把定时工作流停掉。仓库自带的 **Keep Alive** 工作流每月推送一次空提交来保持活跃，通常不会遇到；如果自己加了必须走 Pull Request 的分支保护导致保活失败，到 **Actions** 页面重新启用即可。这跟 cron 写得对不对没关系。
- 改过之后 `.github/workflows/auto_sign.yaml` 会和上游仓库不一样，以后同步上游更新时要处理这个文件的冲突。用本地推送改工作流文件还需要令牌有 Workflow 写权限，直接在网页上改最省事。

## 不在工作流 env 中的配置与遗留项

工作流没有把这些变量传进程序。有的能用，只是要自己加到工作流里；有的来自旧版本，目前代码根本不读。

| 名称 | 读取位置 | 用途 | 现状 |
| --- | --- | --- | --- |
| `PUSHPLUS_TOKEN` | `src/push/pushplus.py` | PushPlus 推送令牌 | 程序支持，但工作流未传；要用的话自行在 `env:` 加一行 |
| `TOPIC` | `src/push/pushplus.py` | PushPlus 群组编码 | 同上 |
| `QMSG_TOKEN` | `src/push/qmsg.py` | Qmsg 推送令牌 | 同上 |
| `QQ` | `src/push/qmsg.py` | 接收消息的 QQ 号或群号，多个用英文逗号分隔 | 同上 |
| `BOT` | `src/push/qmsg.py` | Qmsg 机器人 QQ 号 | 同上 |
| `USE_PROXY` | `src/main.py` 顶部 | 任意非空值让 `requests` 走 `http://localhost:8000` 并跳过证书校验 | 仅本地调试用，Actions 里不要设 |
| `SKYLAND_TYPE` | `src/skyland.py` `init_token()` | 旧命令行流程，值为 `add_account` 时只添加账号不签到 | Actions 入口不调用，填了无效 |
| `SC3_UID` | 工作流映射、`src/push/config.ini` | 上游 Server酱³ 用户 ID | 当前代码没有读取，留空即可 |
| `PHONE` / `PASSWORD` | 工作流中仅以注释保留 | 旧手机号密码登录方式 | 代码不读取，取消注释也不会生效 |
| `GitHub_Actions` | 工作流固定写 `true` | 上游遗留标记 | 当前代码没有读取 |
| `PUSHPLUSH_TOKEN` | `src/push/config.ini` | 旧配置文件里的写法 | 程序读取的是 `PUSHPLUS_TOKEN`，拼写不一致，填了不生效 |

`src/push/config.ini` 是旧的本地配置格式。仓库里这份文件所有值都是空的，`main.py` 启动时会调用 `push.load_config_to_env()`，非空值会覆盖同名环境变量。日常使用不要往这里填，统一走 Secrets / Variables。

## 代码读取位置速查

| 配置 | 读取函数 |
| --- | --- |
| `TOKEN` | `src/skyland.py` `_tokens_from_env()`、`resolve_tokens()` |
| `EXIT_WHEN_FAIL` 与八个 `SKYLAND_*` | `src/engine.py` `options_from_env()` |
| `SC3_SENDKEY` | `src/push/serverchan3.py` `push_serverchan3()` |
| `PUSHPLUS_TOKEN`、`TOPIC` | `src/push/pushplus.py` `push_pushplus()` |
| `QMSG_TOKEN`、`QQ`、`BOT` | `src/push/qmsg.py` `push_qmsg()` |
| `USE_PROXY` | `src/main.py` 模块级变量 |
| `SKYLAND_TYPE` | `src/skyland.py` `init_token()` |

推送模块的取值统一经过 `src/push/_config.py` 的 `get_value(config, key)`：显式传入 config 时只看 config，不回退环境变量；config 为 `None` 时才读环境变量。Actions 属于后一种。
