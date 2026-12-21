# skyland-auto-sign

[![更新记录](https://img.shields.io/badge/%E6%9B%B4%E6%96%B0%E8%AE%B0%E5%BD%95-%E6%9F%A5%E7%9C%8B%E5%85%A8%E9%83%A8%E6%9B%B4%E6%96%B0-0d7a70?style=flat-square&logo=github&logoColor=white)](https://dovb1ek.github.io/skyland-auto-sign/)
[![License: MIT](https://img.shields.io/badge/%E8%AE%B8%E5%8F%AF%E8%AF%81-MIT-blue?style=flat-square)](LICENSE)
[![Python 3.11](https://img.shields.io/badge/Python-3.11-3776ab?style=flat-square&logo=python&logoColor=white)](docs/development.md)

> **来源说明**：本仓库基于原作者 [xxyz30](https://github.com/xxyz30) 的森空岛自动签到脚本修改，许可证与版权声明见 [LICENSE](LICENSE)。

## 项目做什么

这是一个放在 GitHub 上自动运行的森空岛小助手。第一次设置全程在浏览器里完成，不用安装 Python、Git 或其他软件，也不用敲命令，几分钟就能弄好；之后不需要一直开着电脑，它会每天自动帮你干活：

- 管理多个账号：一个仓库可以放多个账号的凭证，一次全部处理。
- 手机接收结果：可选通过 Server酱（旧 Server酱³ Key 与 Server酱 Max 新 Key 都支持）把运行结果推送到手机。
- 失败有提醒：默认在任务失败时让 GitHub 发邮件提醒，不会悄悄漏签。

默认每天自动做的事：

| 项目 | 默认数量 | 通俗说明 |
| --- | --- | --- |
| 🎮 游戏签到 | 账号内全部已绑定角色（如《明日方舟》《明日方舟：终末地》） | 每天领取一次签到奖励；如果当天已经签过，会提示「今日已签到」，按正常处理，不会报错 |
| 🎫 终末地版区检票 | 每天 1 次 | 在《明日方舟：终末地》版区完成每日报到 |
| 👀 浏览帖子 | 5 篇 | 自动打开版区里的帖子完成浏览任务 |
| 👍 点赞帖子 | 10 篇 | 给还没有点赞的帖子点赞 |
| 📤 分享帖子 | 1 次 | 完成一次分享任务 |
| 💬 随机评论 | 最多 5 条 | 随机挑选帖子，使用内置的友善文案；评论前会先查看今天已完成多少条，只补差额，不会重复刷评论 |

社区任务只针对《明日方舟：终末地》版区；如果账号没有该版区，会自动跳过并在日志里说明。浏览、点赞、分享、评论属于「尽量完成」，个别帖子操作失败只会记在日志里，不会让整次运行失败；获取版区、检票等主要步骤失败才会标为失败。

以上数量都是默认值，不动也能用。想整体关闭社区任务，在第三步把总开关 `SKYLAND_COMMUNITY` 填为 `off`；其余单项与数量配置见 [社区任务参数](docs/configuration.md#社区任务参数)。

## 快速开始

```mermaid
flowchart LR
    A["1. 取得 Token"] --> B["2. 创建自己的仓库（模板或 Fork）"]
    B --> C["3. 填写必填凭证"]
    C --> D["4. 启用并试跑一次"]
```

### 第一步：取得账号登录凭证（Token）

> [!WARNING]
> 每个要签到的账号都需要一份自己的凭证，下文叫它 Token。它相当于账号的一把临时钥匙，请只填进自己的 GitHub 仓库，不要发给别人，也不要写进公开文件。

1. 用电脑浏览器打开 [森空岛官网](https://www.skland.com/)，登录要签到的账号（手机号/密码或验证码）。
2. 不要关闭页面，在同一个浏览器里新开一个标签页，访问：<https://web-api.skland.com/account/info/hg>。
3. 页面会显示一长串类似代码的文字，这是正常现象。把页面上的内容**全部复制**下来即可；也可以只复制 `content` 后面引号里的那串长字符。
4. **千万不要点击「退出登录」**：点退出会让刚拿到的 Token 立刻失效。复制好后直接关闭这个标签页即可。

#### 多个账号怎么取

每个账号单独打开一个无痕/隐私窗口，再按「登录 → 访问上面的网址 → 复制内容 → 关闭整个无痕窗口」操作，处理完一个再换下一个。Chrome、Edge 按 `Ctrl+Shift+N` 可以开无痕窗口，Firefox 是 `Ctrl+Shift+P`，也可以从浏览器菜单里选「新建隐私窗口」。

如果只能用普通窗口，换账号前先点地址栏左侧的站点信息图标，清除该网站的 Cookie 和网站数据（图 1），再登录下一个账号。不要把多个账号放在同一个窗口里来回切换，否则可能拿到上一个账号的内容。

拿到多个 Token 后，用英文逗号把它们连成一行，例如 `Token1,Token2`，中间不要有空格或换行。

另外，同一账号在电脑和手机同时登录一般没问题，但电脑用密码登录后手机客户端可能被挤下线；也不要在游戏客户端里点「清理会话」，那会把所有登录状态清空。

<details>
<summary>浏览器操作截图（图 1 清除 Cookie、图 2 新建隐私窗口）</summary>

![图 1：点地址栏左侧的站点信息图标，在网站信息里选择「清除 Cookie 和网站数据」](assets/img_20.png)
![图 2：浏览器菜单里选择「新建隐私窗口」（Firefox 为 Ctrl+Shift+P）](assets/img_21.png)

</details>

### 第二步：把项目放到自己的 GitHub 仓库

在项目主页点绿色 **Use this template → Create a new repository**（推荐；页面没有这个按钮时用 Fork 或下面的 ZIP 方式），也可以点 **Fork**。两种方式都会在你的账号下生成一份归你所有的仓库，区别如下：

| 对比项 | Use this template（推荐） | Fork |
| --- | --- | --- |
| 仓库关系 | 生成全新独立仓库，与模板仓库不关联 | 保留 Fork 关系，页面显示 fork 自原仓库 |
| Actions 初始状态 | 个人账号下默认开启，定时任务直接生效 | 默认关闭，需要先到 Actions 页面启用 |
| 名称与说明 | 可以自己填写 | 沿用原仓库名，创建后也可修改 |
| 跟进上游更新 | 不会自动同步，需要对照 [更新记录](CHANGELOG.md) 手动改 | 可以用 **Sync fork** 拉取上游更新 |
| 适合 | 只想稳定使用签到功能 | 想跟进后续更新或反馈问题 |

使用提醒：

- 两种方式都不会复制原仓库的 Secrets、Variables 和运行记录，`TOKEN` 等配置必须按第三步在自己的仓库里重新填写；也不要把自己的 Token 填进模板仓库或别人的仓库。
- 用模板创建后，定时任务在仓库创建时就已经生效，不需要先手动运行来“激活”；第四步点 **Run workflow** 只是为了马上验证配置，不用等到第二天。
- 没有填 `TOKEN` 时，到点触发会打印提示并跳过本次签到，任务显示成功；填好 `TOKEN` 后，下一次定时或手动运行就会正常执行。
- Fork 启用 Actions 后也按同一个 cron 自动运行；点 **Sync fork** 前先确认有没有自己的改动，有冲突要先处理。
- 公开仓库连续 60 天没有任何活动时，GitHub 会暂停定时工作流。仓库自带每月一次的 **Keep Alive** 工作流，会自动推送一个空提交保持活跃，一般不用手动处理；改成私有仓库后不再需要它，可以删除 `.github/workflows/keepalive.yml`。如果自己给默认分支加了必须走 Pull Request 的保护规则，保活推送会被拒绝，这时到 Actions 页面重新启用即可。
- 不想用这两种方式，也可以点 **Code → Download ZIP** 解压后上传到自己新建的空仓库（记得包含隐藏的 `.github` 文件夹），效果相同，只是以后更新更麻烦。

### 第三步：必填凭证与可选项

进入自己的仓库页面，点上方 **Settings → Secrets and variables → Actions**。这里可以加密保存私密信息，只有自动任务运行时才会用到。

在 **Secrets** 区域点 **New repository secret**。只有 `TOKEN` 是必填的，下面两行是可选项，用不到就直接跳过，不建也能正常跑：

| 名称 | 必填？ | 填写内容 |
| --- | --- | --- |
| `TOKEN` | 必填 | 第一步取得的凭证，多个账号用英文逗号连接；程序用它登录账号并完成任务 |
| `SC3_SENDKEY` | 可选 | Server酱 SendKey，旧 Server酱³ 主 SendKey（形如 `sctp12345tXXXX...`）或 Server酱 Max 新 Key（形如 `scx-<uid>-...`）；填了才会把每次运行结果推送到手机 |
| `SKYLAND_COMMUNITY` | 可选 | 填 `off` 关闭全部社区任务（只保留游戏签到）；填 `on` 或不填默认开启，统一控制终末地版区的检票、浏览、点赞、分享、评论 |

注意：

- 名称必须和表格完全一致，全部大写，不要多空格。
- `SC3_SENDKEY` 新旧 Key 都支持，但只能填一个（二选一，不要用逗号拼接）。两种 Key 的区别和 Server酱 Max 迁移步骤见 [手机推送与 Server酱 Max 迁移](docs/configuration.md#手机推送与-server酱-max-迁移)。
- `SKYLAND_COMMUNITY` 填 `off` 后，单项配置都不会执行；只想关掉或调整某一项，保持总开关开启，再到 [社区任务参数](docs/configuration.md#社区任务参数) 按需配置。
- 其他可选配置、默认值和旧配置的处理方式统一记在 [配置参考](docs/configuration.md)。

<details>
<summary>可选：失败时要不要发邮件提醒？评论文案要不要自定义？</summary>

**失败时要不要发邮件提醒？**

默认会提醒：只要签到或主要步骤失败，GitHub 会把这次运行标成失败，并通常会发邮件提醒你。不想要这条提醒，在同一个页面点 **Variables**（不是 Secrets）新建变量，名称填 `EXIT_WHEN_FAIL`，值填 `off`。这样即使任务失败，页面也会显示成功，失败原因仍写在日志里。不填就等同默认开启，想明确指定开启时值填 `on`；建在 Secrets 里不生效。

**评论文案要不要自定义？**

随机评论默认使用内置的 5 条友善文案，不新建任何配置就能正常评论。想换成自己的文案，在同一个页面的 **Variables** 或 **Secrets** 区域新建同名项（**New repository variable** 或 **New repository secret**），名称填 `SKYLAND_COMMENT_TEXTS`，值填你的文案。

多条文案用竖线 `|` 或换行分隔，例如 `写得真好，支持一下|感谢分享，学到了`，文案本身不要包含竖线 `|`。不填、留空或只填分隔符时仍用内置的 5 条默认文案；填了会整体替换默认文案，不会追加在后面，运行时会打乱顺序轮流使用。Variables 和 Secrets 都能用，同名同时存在时以 Secrets 为准。

</details>

### 第四步：启用自动任务并试跑一次

1. 在自己仓库顶部点 **Actions**。Fork 仓库默认关闭 Actions，按提示点 **I understand my workflows, go ahead and enable them**（或 **Enable workflow**）；用模板创建的仓库默认已开启，可跳过这步。
2. 点左侧的 **Auto Sign**，再点右侧 **Run workflow → Run workflow**，手动运行一次。
3. 等一两分钟刷新页面，点开最新一次运行查看结果。
4. 之后每天北京时间约 **05:23** 会自动运行，不需要再手动点；想换时间的话，见 [运行时间](docs/configuration.md#运行时间)。

## 运行结果怎么看

在 **Actions** 页面点开最新一次 **Auto Sign** 运行，可以对照下表：

| 看到的结果 | 说明 | 建议 |
| --- | --- | --- |
| ✅ 绿色对勾 | 全部完成；也可能包含「今日已签到」「今日已检票」「今日评论任务已完成」等提示 | 正常，无需处理；配置了 Server酱会收到结果推送 |
| ❌ 红色叉号 | 有签到或主要步骤失败 | 点进这次运行查看日志；默认 GitHub 会发邮件；常见原因是 Token 过期（按第一步重新获取并更新 `TOKEN`）或网络波动（稍后重新 Run workflow） |
| ⏭️ 日志里显示「已跳过」 | 例如账号没有绑定某个游戏角色，或没有对应版区 | 一般属于正常跳过，可按需确认账号状态 |

红叉或推送异常查不出原因时，看 [排错手册](docs/troubleshooting.md)。

## 更多文档

| 文档 | 内容 |
| --- | --- |
| ⚙️ [配置参考](docs/configuration.md) | 全部配置项与默认值、Secrets / Variables 的区别、社区任务参数、运行时间修改、手机推送迁移、遗留配置 |
| 🩺 [排错手册](docs/troubleshooting.md) | 按现象查：没有运行记录、红叉、收不到推送、评论没执行、cron 不生效 |
| 🏗️ [架构说明](docs/architecture.md) | 模块分工、一次运行的流程、外部接口、失败判定与已知限制 |
| 🛠️ [开发与维护](docs/development.md) | 本地运行、测试、新增配置项、工作流与 Pages 维护 |
| 📜 [更新记录](CHANGELOG.md) · [网页版](https://dovb1ek.github.io/skyland-auto-sign/) | 每次改动的内容、影响范围和注意事项 |

## 来源与许可

本仓库基于原作者 [xxyz30](https://github.com/xxyz30) 的森空岛自动签到脚本修改（原仓库 `xxyz30/skyland-auto-sign`，另见 Gitee 镜像 [FancyCabbage/skyland-auto-sign](https://gitee.com/FancyCabbage/skyland-auto-sign)），原作者的版权声明与 MIT 许可保留在 [LICENSE](LICENSE) 中。本仓库在其基础上做了功能修改与文档整理。
