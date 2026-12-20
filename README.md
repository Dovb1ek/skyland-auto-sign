# skyland-auto-sign

## 它能做什么

`skyland-auto-sign` 是一个基于 Python 的森空岛每日自动签到脚本，使用 GitHub Actions 云端定时运行，无需保持电脑开机。

- **每日自动签到**：按定时任务自动完成森空岛签到。
- **多账号支持**：一个仓库可同时管理多个账号。
- **灵活触发**：支持定时自动运行，也可手动运行测试。
- **推送通知**：可选开启 Server酱³ APP 推送。
- **失败可见**：签到失败时默认让工作流失败并触发 GitHub 邮件提醒；`EXIT_WHEN_FAIL` 默认开启，设为 `off` 可关闭该行为。

## 使用流程

```mermaid
flowchart TD
    A["1. 获取森空岛 Token"] --> B["2. 新建 GitHub 仓库并上传源码"]
    B --> C["3. 配置 Secrets：TOKEN 必填，SC3_SENDKEY 可选"]
    C --> D["4. 首次使用：在 Actions 页面启用工作流"]
    D --> E["5. 定时自动运行，或手动 Run workflow"]
    E --> F{"签到是否全部成功？"}
    F -->|是| G["工作流正常结束"]
    F -->|否| H{"EXIT_WHEN_FAIL 是否开启？"}
    H -->|默认 on| I["工作流失败并发送邮件提醒"]
    H -->|off| J["工作流仍显示成功，需查看日志"]
```

## 获取森空岛 Token（鹰角通行证）

> 每个要签到的账号都需要一个 Token。Token 等同于该账号的完整登录凭据，请勿发给他人，也不要提交到仓库文件；只填入自己仓库的 GitHub Secrets。

1. 在电脑浏览器打开 [森空岛官网](https://www.skland.com/)，登录要签到的账号（手机号/密码或验证码）。
2. 在同一浏览器新开标签页，访问 <https://web-api.skland.com/account/info/hg>。
3. 页面会显示一段 JSON，复制**全部内容**或只复制 `data.content` 的值，即为该账号的 Token。页面内容形如 `{"data":{"content":"<一长串字符>"}}`。
4. **不要点击「退出登录」**：退出会注销鹰角网络通行证会话，刚获取的 Token 会失效。复制完成后直接关闭标签页即可。

### 多账号与登录注意

- 获取多个账号的 Token 时，每个账号单独打开一个无痕/隐私窗口（Chrome / Edge：`Ctrl+Shift+N`），或操作前清除浏览器缓存；按「登录 → 访问上面的网址 → 复制内容 → 关闭整个无痕窗口」操作，再处理下一个账号。
- 不要在同一普通窗口切换账号，也不要点击「退出登录」，否则可能拿到上一个账号的 Token 或导致 Token 失效。
- 将 Token 填入仓库的 `TOKEN` Secret：单账号直接粘贴；多账号用英文逗号分隔（例如 `token1,token2`，不要换行或留空格）。整段 JSON 与纯 `data.content` 值均可识别。
- 同一账号多端登录通常没问题，但电脑使用密码登录后，手机客户端可能被挤下线；不要点击客户端里的「清理会话」，否则所有登录状态会被清空。

![多账号获取 Token 提示](assets/img_20.png)
![多账号获取 Token 提示](assets/img_21.png)

## 部署到 GitHub Actions

1. 确认 GitHub 处于登录状态，新建一个自己的仓库，将本仓库的全部源代码下载并上传到该仓库（本方式需要一定的 Git 使用经验）。
2. 进入仓库 **Settings → Secrets and variables → Actions**，点击 **New repository secret**，按需创建以下 Secret：

| Secret 名称 | 是否必填 | 填写内容 | 说明 |
| --- | --- | --- | --- |
| `TOKEN` | 是 | [上文获取的森空岛 Token](#获取森空岛-token鹰角通行证)；多账号用英文逗号分隔 | 名称必须全大写 |
| `SC3_SENDKEY` | 否 | Server酱³ SendKey（形如 `sctp12345tXXXX...`） | 开启 Server酱³ APP 推送；首次使用需先到 [Server酱³ 官网](https://sc3.ft07.com/) 注册账号，再在手机下载 Server酱³ App |

3. 首次使用 GitHub Actions 时，在仓库上方进入 **Actions**，点击 **I understand... enable them → Enable workflow** 手动启用工作流。
4. 之后脚本会按定时任务自动运行；如需手动测试，在左侧选择 **Auto Sign → Run workflow**，刷新页面即可查看运行结果与日志。
5. 按需配置 Actions Variable `EXIT_WHEN_FAIL`（位于 **Settings → Secrets and variables → Actions → Variables**）：
   - 默认值为 `on`，签到失败时脚本返回非 0 退出码，工作流显示失败并触发 GitHub 邮件提醒；
   - 设为 `off` 时，签到失败工作流仍显示成功；
   - 该项为可选配置，不填写等同 `on`。

## 进阶：签名验证（sign-header）

新版本森空岛添加了参数验证，以下两种方式可以绕过，推荐使用方法一。

### 方法一：森空岛签名请求头（推荐）

1. 拼接字符串：接口地址（不含域名）+ 参数（GET 使用网址问号后的参数，POST 使用 body 的 JSON 字符串）+ 时间戳 + 请求头四个重要参数的 JSON（`platform`、`timestamp`、`dId`、`vName`）。
2. 以请求 `cred` 接口返回的 token 作为密钥，对拼接字符串做 HMAC-SHA256。
3. 将加密结果再做 MD5，得到签名。

```mermaid
flowchart LR
    A["拼接字符串<br/>接口地址 + 参数/body + 时间戳 + 请求头参数 JSON"] --> B["HMAC-SHA256<br/>密钥：cred 接口返回的 token"]
    B --> C["MD5"]
    C --> D["sign 请求头"]
```

示例：

```text
拼接的字符串：
/api/v1/game/player/binding1695184599{"platform":"","timestamp":"1695184599","dId":"","vName":""}
做 HMAC-SHA256：
6b0516d1325dea1207e03f6840cd0c15ef2f55959c3d0ed2f18d99102a9cc7f5
再做 MD5：
92229bf3c18c476e77bcd70c2bd997d3
最终得到 sign 请求头。
```

注意事项：

- 请求头四个值 `platform`、`timestamp`、`dId`、`vName` 必传，并且必须按上述顺序拼接。
- `platform`、`dId`、`vName` 的值可以任意填写。
- `timestamp` 为秒级时间戳；若因精度问题遇到服务器返回「请勿修改设备时间」，将该时间戳稍微减少几秒即可。

### 方法二：使用旧版本请求头

```text
'User-Agent': 'Skland/1.0.1 (com.hypergryph.skland; build': '100001014; Android 31; ) Okhttp/4.11.0',
'vCode': '100001014',
'vName': '1.0.1',
'dId': 'de9759a5afaa634f',
'platform': '1'
```

## 关于 dId 参数

2024.9.10 森空岛登录接口引入了数美接口，请求头必须传递 `dId` 参数，导致无法正常登录；现已解决，具体实现见 `src/SecuritySm.py`。
