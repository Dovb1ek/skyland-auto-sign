# 架构说明

> 适用：GitHub Actions 版（main 分支，2026-12-21 起）｜状态：现行｜最后核对：2026-12-21

写给要改代码或排查流程的人。日常使用看 [README](../README.md)，配置项看 [配置参考](configuration.md)，遇到报错看 [排错手册](troubleshooting.md)。

## 目录与模块

| 路径 | 职责 |
| --- | --- |
| `src/main.py` | Actions / 命令行入口：初始化日志、加载 `config.ini`、解析 Token、调用 `run_once()`、推送、决定退出码 |
| `src/engine.py` | 共享运行门面：`RunOptions`、`RunResult`、`options_from_env()`、`run_once()`，Actions 与桌面端都走这里 |
| `src/skyland.py` | 账号登录链（Token → 认证码 → cred）、角色绑定列表、游戏签到、请求签名、多账号编排 `run_tokens()` |
| `src/community.py` | 《明日方舟：终末地》版区任务：检票、浏览、点赞、分享、评论、进度查询 |
| `src/SecuritySm.py` | 获取设备参数 `dId`，首次用到时才请求 |
| `src/http_client.py` | 统一超时的请求封装，以及桌面端的直连 / 本机代理切换 |
| `src/push/` | 推送层：`__init__.py` 分发、`_config.py` 取值、`serverchan3.py` / `pushplus.py` / `qmsg.py` 三个渠道 |
| `src/index.py` | 旧版华为云函数入口，模块加载就执行，Actions 不使用 |
| `tests/test_engine.py` | 单元测试，37 项 |
| `test/test_sign.py` | 旧的手工签名示例，不在单元测试内，调用方式已与当前函数不一致 |
| `index.html`、`assets/site/marked.min.js` | GitHub Pages 页面：读取 `CHANGELOG.md` 并渲染 |
| `.github/workflows/auto_sign.yaml` | 定时与手动触发的工作流 |
| `.github/workflows/keepalive.yml` | 每月空提交保活，防止公开仓库的定时工作流因 60 天无活动被暂停 |
| `Dockerfile`、`.build/` | 容器镜像与旧版云函数 / Windows 程序的打包脚本 |

## 一次运行的流程

```mermaid
flowchart TD
    A["main.py 启动：初始化日志、加载 config.ini"] --> B["options_from_env() 读取运行选项"]
    B --> C["resolve_tokens()：TOKEN → TOKEN.txt → 交互"]
    C --> D["engine.run_once()"]
    D --> E["skyland.run_tokens() 逐账号处理"]
    E --> F["get_cred_by_token()：Token → 认证码 → cred"]
    F --> G["do_sign()：查绑定角色，逐个游戏签到"]
    G --> H["community.run()：终末地版区任务"]
    H --> I["汇总 success 与日志"]
    I --> J["main.py 调用 push.push()"]
    J --> K{"exit_when_fail 且失败？"}
    K -->|是| L["退出码 1，Actions 显示红叉"]
    K -->|否| M["退出码 0"]
```

### 入口与初始化

`src/main.py` 作为脚本运行时先调用 `config_logger()`：创建 `logs/YYYY-MM-DD.log`，同时输出到终端，并把 `requests.get` / `requests.post` 包一层，在 DEBUG 级别记录请求（响应里的 `code`、`cred`、`token` 字段会替换成 `*****`）。设了 `USE_PROXY` 时这一层还会让请求走 `http://localhost:8000` 并跳过证书校验。

随后 `main()` 做四件事：加载 `src/push/config.ini`、用 `options_from_env()` 得到运行选项、解析 Token、调用 `engine.run_once()`。结束后无论成败都会调用一次 `push.push(result.all_logs)`（配了推送渠道才真正发送），最后根据 `options.exit_when_fail and not result.success` 返回 1 或 0。

Token 解析顺序是环境变量 `TOKEN` → 当前目录 `TOKEN.txt` → 只有在终端可交互时才会进入旧的命令行登录。Actions 没有交互终端，前两处都没有就直接得到空列表。

### 共享门面 `engine.py`

`RunOptions` 包含社区任务的全部开关与数量、`exit_when_fail`，以及几个桌面端专用字段：`push`、`push_on_success`、`push_on_failure`、`account_meta`、`on_event`、`should_stop`、`record_history`、`trigger`。Actions 只通过 `options_from_env()` 填 Actions 需要的字段，其余保持默认。

`run_once(tokens, options)` 的流程：

- 把 `RunOptions` 转成 `CommunityConfig`（`_community_config_from_options()`），这里会把评论数压到 0～5。
- 判断是否走增强路径：传了 `on_event`、`account_meta` 或 `should_stop` 时，把事件回调和停止条件传给 `skyland.run_tokens()`；Actions 三者都没有，走普通路径。
- 捕获未预期异常，转成 `success=False` 和一条「运行异常」日志，不让进程直接崩掉。
- 只有调用方显式传入 `options.push` 时，`run_once()` 才按成功 / 失败开关自行推送。Actions 不传，推送由 `main.py` 统一做。

### 签到核心 `skyland.py`

- 登录链：用用户 Token 调 `/user/oauth2/v2/grant` 拿认证码，再调 `/web/v1/user/auth/generate_cred_by_code` 换 `cred` 和新的 `token`。`skyland.http_local` 保存当前账号的签名 token 和请求头，社区模块复用同一份。
- 签名：`generate_signature()` 把路径、请求体或查询串、时间戳和包含 `dId` 的签名头拼起来，用 token 做 HMAC-SHA256 再 MD5，得到 `sign`。`ensure_device_id()` 在首次需要时通过 `SecuritySm.get_d_id()` 取设备参数，导入模块不会联网。
- 角色列表：`get_binding_list()` 拉取绑定角色，只保留 `arknights` 和 `endfield`。返回「用户未登录」时标记登录失效并返回空列表，不删除任何本地文件。
- 签到：明日方舟走 `/api/v1/game/attendance`，终末地走 `/web/v1/game/endfield/attendance`（带 `sk-game-role: 3_<roleId>_<serverId>` 请求头）。返回「重复签到」「已签到」「已经签到」按成功处理；终末地没有绑定角色时跳过，也不算失败。
- `do_sign()` 遍历角色，任一角色失败就把这次账号签到记为失败。`run_tokens()` 负责逐账号执行签到和社区任务，合并结果与日志；某个账号抛异常只影响该账号。

### 社区任务 `community.py`

`run(cred_resp, config)` 拿到同一份 `cred` 和 `token`，新建一个带签名的客户端后依次做：

1. **找版区**：`GET /api/v1/game`，找 `gameId=3` 的《明日方舟：终末地》。找不到版区返回成功并写一条「跳过」日志。分类优先取 `kind=20` 的论坛分类，没有就用第一个带 `id` 的分类。
2. **检票**：先 `GET /api/v1/score/ischeckin` 看今天是否已检，再决定要不要 `POST /api/v1/score/checkin`。
3. **评论进度**（默认开启）：`GET /api/v1/score/tasks` 找名字里带「评论」或「comment」的任务，再 `GET /api/v1/score/daily-task?gameId=3` 取今日进度。已完成则跳过评论；完成一部分只补差额；查询失败时跳过评论，避免重复刷。评论量同时受任务 `maxCount` 和硬上限 5 条约束。
4. **浏览帖子**：`GET /api/v1/home/index` 分页拉帖子，最多 5 页、每页 10 条，按最新回复排序。
5. **浏览 / 点赞 / 分享**：逐帖执行，直到各自达到配置数量：浏览是 `GET /api/v1/item/list?ids=<帖子 id>`；点赞是 `POST /api/v1/action/trigger`（`action=12`，只对未点赞且帖子 id 为纯数字的帖子操作）；分享是 `POST /api/v1/score/share`。
6. **评论**：从见过的帖子里随机挑候选，先查当前账号是否已在帖下留过评论（`GET /api/v2/comment/list-by-item`），再 `POST /api/v2/comment/submit` 发送富文本 document。文案先打乱顺序，再按评论序号轮流取；单条提交出错就停止本轮评论并记录提示。

客户端 `_Client.request()` 对网络异常、HTTP 5xx、非 JSON 响应最多重试 2 次（共 3 次尝试，间隔 1 秒、2 秒）；业务 `code != 0` 直接抛 `CommunityError`，不重试。每个帖子的单项操作之后等 0.3 秒，每条评论之后等 0.6 秒。

### 网络层与设备参数

`http_client.py` 默认超时为 `(5, 30)` 秒，`request()` 在未配置时直接调 `requests.get/post`，保持 Actions 和测试里的旧行为。桌面端启动时会调用 `configure(port)` 切到两种模式之一：不填端口为直连并忽略系统代理，填了端口则只经 `127.0.0.1:<port>` 转发。`proxy_info()` 只暴露代理协议名，不暴露地址和凭据。

`SecuritySm.py` 负责向设备指纹接口提交加密后的设备信息，换回 `dId`。加密细节属于逆向实现，改动风险高，非必要不要碰。

### 推送层

`push.push(all_logs, config=None)` 依次调用三个渠道，任一渠道异常只记日志，不影响其他渠道和退出码。

- `serverchan3.py`：读取 `SC3_SENDKEY`，按 Key 前缀决定请求地址；标题日期固定按北京时间；正文把每条日志按空行拆开，用两个空格加换行拼接，防止 Markdown 折叠换行；校验 HTTP 200 与业务 `code`。
- `pushplus.py`：读取 `PUSHPLUS_TOKEN`、`TOPIC`。
- `qmsg.py`：读取 `QMSG_TOKEN`、`QQ`、`BOT`。
- `_config.py` 的 `get_value()` 决定取值来源：显式传入 config 时只看 config，为 `None` 时才读环境变量。

工作流只传入了 `SC3_SENDKEY`，另外两个渠道默认不会触发。

## 失败判定与退出码

| 情形 | 判定位置 | 结果 |
| --- | --- | --- |
| 任一角色签到失败 | `skyland.do_sign()` | 账号失败，整体 `success=False` |
| 获取版区列表失败、检票失败 | `community.run()` 返回 `False` | 账号失败 |
| 浏览、点赞、分享、评论单条失败 | `community` 追加到「部分操作提示」 | 不影响结果 |
| 未绑定终末地角色、找不到版区、今日已签到 / 已检票 | 按跳过或成功处理 | 不影响结果 |
| 找不到任何可用 Token | `skyland.run_tokens()` 提前返回 | 失败 |
| 账号流程抛出未预期异常 | `run_tokens()` 捕获 / `engine.run_once()` 兜底 | 失败 |
| `EXIT_WHEN_FAIL=off` 且任务失败 | `main.py` 返回 0 | 页面绿色，日志仍有失败原因 |
| 默认开启且 `success=False` | `main.py` 返回 1 | Actions 显示红叉 |

## 外部接口

| 接口 | 用途 | 备注 |
| --- | --- | --- |
| `as.hypergryph.com/user/oauth2/v2/grant` | Token 换认证码 | 每次运行都会调用 |
| `as.hypergryph.com/user/auth/v2/token_by_phone_code` 等 | 手机验证码 / 密码登录 | 仅旧命令行交互流程使用 |
| `zonai.skland.com/web/v1/user/auth/generate_cred_by_code` | 认证码换 `cred` | |
| `zonai.skland.com/web/v1/auth/refresh` | 刷新 token | 函数已定义，主流程未调用 |
| `fp-it.portal101.cn/deviceprofile/v4` | 获取设备 `dId` | 首次签名时调用一次 |
| `zonai.skland.com/api/v1/game/player/binding` | 角色绑定列表 | |
| `zonai.skland.com/api/v1/game/attendance` | 明日方舟签到 | |
| `zonai.skland.com/web/v1/game/endfield/attendance` | 终末地签到 | |
| `zonai.skland.com/api/v1/game`、`/api/v1/score/*`、`/api/v1/home/index`、`/api/v1/item/list`、`/api/v1/action/trigger` | 社区任务：版区、检票、任务进度、帖子、浏览、点赞、分享 | 来自社区逆向整理 |
| `zonai.skland.com/api/v1/user`、`/api/v2/comment/list-by-item`、`/api/v2/comment/submit` | 评论相关：当前用户、查是否已评论、发评论 | 评论提交接口来自 2026-12-05 抓包 |
| `sctapi.ftqq.com/{key}.send`、`<uid>.max.ft07.com/{key}.send` | Server酱推送 | 按 Key 类型二选一 |
| `www.pushplus.plus/send`、`qmsg.zendee.cn/jsend/{token}` | PushPlus、Qmsg 推送 | 工作流默认不传配置 |
| `web-api.skland.com/account/info/hg` | 用户手动获取 Token 的页面 | 程序不请求 |

## 与桌面端的共享边界

`engine.py`、`skyland.py`、`community.py`、`http_client.py`、`SecuritySm.py`、`push/` 这几个模块也被 Windows 桌面端复用。改动时注意三处默认行为：

- `engine.run_once()` 在没有任何桌面端字段时，与 Actions 的旧执行路径完全一致；`options.push` 为 `None` 时核心不推送。
- `community.CommunityConfig` 不传时回退环境变量，传入时只看传入值；`config_from_env()` 保留给旧调用方。
- `http_client` 未调用 `configure()` 时保持 `requests` 的默认行为，不受桌面端代理设置影响。

改动共享文件要同时保证本仓库 37 项测试通过，桌面端仓库也有自己的测试，需要一并跑。

## 已知限制

- 终末地社区接口没有官方文档，来自社区逆向整理；评论提交接口抓包验证后没有做过大规模实测。森空岛改版可能让相关任务失效，届时失败只记在日志里，游戏签到不受影响。
- 只有获取版区列表和检票算失败条件，其余社区操作失败只写日志，不会让运行变红。
- 单账号每日评论硬上限 5 条；帖子最多翻 5 页；请求超时 5 秒连接、30 秒读取，社区接口单独用 20 秒超时。
- Server酱³ 计划 2027 年第一季度停止运营，旧 `sctp...` Key 依赖 Server酱 Max 的「旧 Key 接管」。
- 工作流只有一个 `job`，总超时 10 分钟，不使用仓库内的持久状态；每天做过什么由森空岛服务端记录。
