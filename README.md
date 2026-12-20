# skyland-auto-sign

明日方舟森空岛一键签到脚本，基于 python

使用 GitHub Actions 云端定时运行，无需保持电脑开机。

## 快速导航

- [获取森空岛 Token（鹰角通行证）](#get-token)
- [使用 GitHub Actions 托管](#mode3)
- [多账号支持](#multiple_account)
- [多端登录问题](#multiple_login)
- [有关新版本参数验证](#sign-header)
- [有关新版本获得Cred必传的dId参数](#dId)


<a name="get-token"></a>

## 获取森空岛 Token（鹰角通行证）

> 每个要签到的账号都需要一个 Token。Token 等同于该账号的完整登录凭据，请勿发给他人，也不要提交到仓库文件；只填入自己仓库的 GitHub Secrets。

1. 在电脑浏览器打开 [森空岛官网](https://www.skland.com/)，用要签到的账号登录（手机号/密码或验证码）。
2. 登录后，在**同一浏览器**新开标签页访问：<https://web-api.skland.com/account/info/hg>。
3. 页面会显示一段形如 `{"data":{"content":"<一长串字符>"}}` 的 JSON。复制页面上的**全部内容**（或只复制 `data.content` 的值），这就是该账号的 Token。
4. **不要点击「退出登录」**：退出会注销鹰角网络通行证会话，刚拿到的 Token 也会失效。取完后直接关闭标签页即可。

**多账号获取**：每个账号单独打开一个无痕/隐私窗口（Chrome / Edge：`Ctrl+Shift+N`），登录该账号 → 访问上面的网址 → 复制内容 → **关闭整个无痕窗口**；下一个账号再开新的无痕窗口。不要在同一普通窗口切换账号，也不要点击「退出登录」。

获取后，把 Token 填入 GitHub 仓库的 `TOKEN` Secret：单账号直接粘贴；多个账号用英文逗号分隔（例如 `token1,token2`，不要换行或空格）。整段 JSON 与纯 `content` 值均可识别。


<a name="mode3"></a>

## 使用 GitHub Actions 托管

使用Github Action自动运行脚本

本方法需要你有一定的git使用经验

首先确认自己的github处于登录状态，然后自己新建一个仓库

将本仓库的源代码全部下载下来，上传到github

进入自己仓库的项目主页后，在上方的菜单中进入Settings > Secrets and variables > Actions

点击 New repository secret


 **创建名为 `TOKEN` 的 Secret（注意变量名全大写），并填入[上文获取的森空岛 Token](#get-token)；如果要管理多个账号，请用英文逗号分隔** 

 **如果要开启 Server酱³ APP 推送的话，就创建名为 `SC3_SENDKEY` 的环境变量；如果是第一次使用 Server酱³ 的话，需要到 [Server酱³ 官网](https://sc3.ft07.com/) 注册一个账号，再在手机上下载 Server酱³ App。**

`SC3_SENDKEY`: Server酱³ SendKey（形如 sctp12345tXXXX...）


如果是第一次使用GitHub Action的话，还需要手动打开这个功能 在你仓库上方菜单中进入Actions

点击 I understand... enable them > Enable workflow

之后就可以自动运行签到了, 想要手动测试的话，选择左侧的Auto Sign > Run workflow, 刷新页面就能看到结果了

现在可以在Github Action Variable中设置变量`EXIT_WHEN_FAIL = on`，当签到发生错误时，脚本会返回错误，进而你会收到来自Github的邮件，及时知道脚本运行情况


<a name="multiple_account"></a>

## 多账号支持

GitHub Actions 支持多个账号：

- 在 `TOKEN` Secret 中用英文逗号分隔多个 Token。

### 使用浏览器登录多个账号获得TOKEN时要注意的问题

**不要去登出账号，否则鹰角网络通行证会失效！**

如果要添加多个账号，请删除浏览器缓存。或者使用浏览器自带的隐私浏览模式，拿到Token后，关闭隐私窗口，再登录一次即可！
![img_20.png](assets/img_20.png)
![img_21.png](assets/img_21.png)

<a name="multiple_login"></a>

## 多端登录的问题

同一账号多端登录是没问题的，但是要注意一点就是电脑在用密码登录后，手机客户端有可能会被挤掉

最后就是别手贱去点客户端里的清理会话，因为那样子会把所有的登录状态清空

## sign-header

新版本森空岛添加了参数验证，有两个方法可以绕过，推荐第一种方法

1.森空岛签名请求头算法：

接口地址（不包括网址） + 如果是GET则使用网址问号后面的参数。如果是POST则使用body的json的字符串 + 时间戳 +
请求头的四个重要参数(`platform`,`timestamp`,`dId`和`vName`).toJSON()

将此字符串做HMAC加密，算法为SHA-256，密钥为请求cred接口会返回的一个token

再将加密后的字符串做MD5即得到签名

例子：

```text
    
    拼接的字符串：
    /api/v1/game/player/binding1695184599{"platform":"","timestamp":"1695184599","dId":"","vName":""}
    将其做hmac-sha256
    6b0516d1325dea1207e03f6840cd0c15ef2f55959c3d0ed2f18d99102a9cc7f5
    再做md5
    92229bf3c18c476e77bcd70c2bd997d3
    最后就是sign的头了
    
```

注意：

请求头四个值`platform`,`timestamp`,`dId`和`vName`必传，然后注意一下字符串顺序，四个值必须按照这样的顺序拼接

其中`platform`,`dId`和`vName`里面的值随便填

`timestamp`为时间戳，以秒为单位
不过`timestamp`因为精度问题容易造成服务器响应`请勿修改设备时间`，此时把这个时间戳稍微减少几秒就行


2.使用旧版本森空岛请求头，防止验参

```text
'User-Agent': 'Skland/1.0.1 (com.hypergryph.skland; build': '100001014; Android 31; ) Okhttp/4.11.0',
'vCode': '100001014',
'vName': '1.0.1',
'dId': 'de9759a5afaa634f',
'platform': '1'
```

<a name="dId"></a>
## 有关新版本获得Cred必传的dId参数

2024.9.10 森空岛登入接口引入了数美接口，请求头必须传递dId参数，导致无法正常登陆

现已解决，具体实现看`SecuritySm.py`文件
