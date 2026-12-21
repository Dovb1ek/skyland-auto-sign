# 开发与维护

> 适用：GitHub Actions 版（main 分支，2026-12-21 起）｜状态：现行｜最后核对：2026-12-21

写给要改代码、加配置或维护文档的人。配置项含义见 [配置参考](configuration.md)，模块职责见 [架构说明](architecture.md)。

## 本地环境

- Python 3.11（工作流固定 3.11）
- 安装依赖：`pip install -r requirements.txt`（`requests` 2.32+、`cryptography` 43+）

## 本地运行

```bash
export TOKEN='你的Token'
export SC3_SENDKEY='可选，不填不推送'
python src/main.py
```

Windows PowerShell 用 `$env:TOKEN = '你的Token'`，cmd 用 `set TOKEN=你的Token`。

日志写到 `logs/YYYY-MM-DD.log`，同时打印到终端；`logs/` 已在 `.gitignore` 中。没设 `TOKEN` 时，程序会先读当前目录的 `TOKEN.txt`（每行一个 Token），两者都没有且终端可交互时才会进入旧的命令行登录。Actions 环境没有交互终端，不会卡在输入上。

本机抓包调试可设 `USE_PROXY=1`，让 `requests` 走 `http://localhost:8000` 并跳过证书校验。这是 `main.py` 自己的包装逻辑，和桌面端的 `http_client.configure()` 不是一套。

## 跑测试

```bash
PYTHONPATH=src python -m unittest discover -s tests
```

当前 37 项，约 1 秒内跑完。测试按类分布：

| 测试类 | 覆盖内容 |
| --- | --- |
| `TestImportAndTokenResolution` | 导入无网络 / 环境副作用、设备参数延迟获取、Token 逗号解析与去重、登录失效不删文件 |
| `TestCommunityConfig` | 显式配置优先、评论进度只补差额、已完成跳过、总开关关闭不发请求、评论上限 5 条、环境变量兼容 |
| `TestWorkflowCommunityConfig` | 工作流是否为八个 `SKYLAND_*` 配置项写好了 `secrets.X \|\| vars.X` 映射 |
| `TestKeepaliveWorkflow` | 保活工作流是否按月触发、只推送空提交，并且只在保活任务上申请 `contents: write` |
| `TestEngine` | 选项默认值与解析、`run_once` 转发社区配置、推送开关、异常兜底、多账号编排、`main` 退出码 |
| `TestPushConfig` | 显式配置不回退环境变量、旧 Key / 新 Key 地址、非法 `scx-` 不发请求、HTTP 200 业务错误留日志 |
| `TestHttpClient` | 默认超时、直连与代理模式、端口校验、代理检测不泄露地址 |

`test/test_sign.py` 是旧的手工脚本，调用 `generate_signature()` 的参数和现在的函数签名对不上，`unittest discover -s tests` 也不会收集它，可以忽略。

## 改代码时看哪里

### 新增或修改社区配置项

1. `src/engine.py`：`RunOptions` 加字段，`options_from_env()` 读取，`_community_config_from_options()` 做映射和范围限制。
2. `src/community.py`：需要传进社区模块的字段加到 `CommunityConfig`，在 `run()` 里使用；`config_from_env()` 是给旧调用方的环境变量兜底，保持同步。
3. `.github/workflows/auto_sign.yaml`：在 `Run main.py` 的 `env:` 里补一行 `secrets.X || vars.X`（或只读 `vars.X` / `secrets.X`，按是否敏感决定）。
4. `tests/test_engine.py`：至少补 `TestWorkflowCommunityConfig` 的映射断言，以及 `TestCommunityConfig` 或 `TestEngine` 的行为测试。
5. 文档：`docs/configuration.md` 的表格加一行；属于基础配置再改 README 里的 Secrets 表；改完检查页内锚点。
6. `CHANGELOG.md`：新增条目，并更新速查表和版本时间线（功能变化时）。

### 改失败判定或退出码

相关位置：`src/community.py`（哪些失败返回 `False`）、`src/skyland.py`（`do_sign()`、`run_tokens()`）、`src/engine.py`（异常兜底）、`src/main.py`（返回值）。改完同步更新 `docs/troubleshooting.md` 的红叉排查表和 `docs/architecture.md` 的判定表。

### 改推送

改 `src/push/` 下对应渠道文件，新渠道还要在 `src/push/__init__.py` 的 `__available_pusher` 里注册。`get_value(config, key)` 在显式 config 存在时不读环境变量，测试里有专门用例守这个边界。新增渠道时记得更新配置参考和排错手册。

### 改共享文件

`engine.py`、`skyland.py`、`community.py`、`http_client.py`、`SecuritySm.py`、`push/` 与 Windows 桌面端共用。保持默认参数下 Actions 的行为不变（`engine.run_once` 不传桌面字段、`http_client` 不调用 `configure()`），本仓库测试跑完，桌面端仓库的测试也要跑。

## 工作流与发布

`.github/workflows/auto_sign.yaml` 只有一个 job：`ubuntu-24.04`，总超时 10 分钟，步骤为 `actions/checkout@v5`、`actions/setup-python@v6`（Python 3.11，启用 pip 缓存）、安装 `requirements.txt`、运行 `python src/main.py`。触发方式有两种：每天 UTC 21:23 的 `schedule`，以及手动 `workflow_dispatch`。

- 改工作流文件要求令牌带 `workflow` 权限；网页上直接改最省事。
- `EXIT_WHEN_FAIL` 写的是 `vars.EXIT_WHEN_FAIL || 'on'`，别改成 `secrets.`；八个 `SKYLAND_*` 保持 `secrets.X || vars.X`。
- 升级 Python 或依赖版本时，同步改工作流、`requirements.txt`，并在 `CHANGELOG.md` 的兼容性分类里记一条。
- 仓库没有打 tag 发版，`main` 就是发布版本。推送到 `main` 后，下一次运行使用新代码。

## GitHub Pages 与更新记录

- Pages 从 `main` 根目录发布，`index.html` 只读取根目录的 `CHANGELOG.md`，用本地的 `assets/site/marked.min.js` 解析，Mermaid 流程图按需从 jsDelivr / unpkg 加载。`.nojekyll` 让 Pages 跳过 Jekyll 处理，别删。
- `README.md` 顶部的「更新记录」徽章指向 Pages 地址。
- 新增或调整 `CHANGELOG.md` 的标题会改变锚点，改完要检查快速跳转、速查表、时间线里的页内链接是否还能对上。
- 条目格式固定：变更前、变更后、影响范围、涉及文件、用户可见效果、注意事项。页面只展示这份文件，写完刷新 Pages 核对渲染。

检查页内锚点的简单办法：

```bash
python - <<'PY'
import re
from pathlib import Path
text = Path('CHANGELOG.md').read_text(encoding='utf-8')
def slug(h):
    s = re.sub(r'[^\w\u4e00-\u9fff\- ]', '', h.strip().lower())
    return s.replace(' ', '-')
seen, ids = {}, set()
for line in text.splitlines():
    m = re.match(r'^(#{1,6})\s+(.*)$', line)
    if m:
        s = slug(m.group(2)); n = seen.get(s, 0); seen[s] = n + 1
        ids.add(s if n == 0 else f'{s}-{n}')
links = set(re.findall(r'\]\(#([^)]+)\)', text))
print('missing:', sorted(l for l in links if l not in ids))
PY
```

## 文档维护

| 文档 | 写什么 | 什么时候改 |
| --- | --- | --- |
| `README.md` | 新手四步、默认任务、基础三项 Secrets、结果对照、文档入口 | 首次上手流程或基础配置变化 |
| `docs/configuration.md` | 全部配置项、优先级、运行时间、推送迁移、遗留项 | 增删改任何配置项、cron 或推送方式 |
| `docs/troubleshooting.md` | 按现象排错 | 失败判定、日志文案、常见问题变化 |
| `docs/architecture.md` | 模块、运行流程、外部接口、限制 | 模块拆分、接口或流程变化 |
| `docs/development.md` | 本地开发、测试、工作流、发布、文档约定 | 构建、测试或发布流程变化 |

几条约定：

- 一个主题只在一处写全，其他地方放链接。README 只保留基础三项 Secrets（`TOKEN`、`SC3_SENDKEY`、`SKYLAND_COMMUNITY`），其余配置一律指向 `docs/configuration.md`。
- 改功能代码时，在同一个提交里更新对应文档；只改文档的提交用 `docs(...)` 开头。
- 示例占位符统一写 `Token1,Token2`、`sctp...`、`scx-<uid>-...`；文档、截图和日志示例中不出现真实 Token、SendKey 或 PAT。
- 没被代码读取的旧配置统一登记在 `docs/configuration.md` 的遗留项表，不散落在正文里。

## 遗留文件

| 文件 | 说明 |
| --- | --- |
| `Dockerfile` | 基于 uv 的 Alpine 镜像，装依赖、设时区，启动 `python src/main.py`；本身不带定时器，需要外部调度 |
| `.build/bootstrap`、`.build/build_cloud_function.sh` | 旧版云函数自定义运行时与 PyInstaller 打包脚本 |
| `.build/build_exe.bat` | 旧版 Windows 单文件打包脚本，同时生成「添加账号」「双击我签到」两个批处理 |
| `src/index.py` | 旧版华为云函数入口，加载模块即执行，读取 `./code/INPUT_HYPERGRYPH_TOKEN.txt` |
| `test/test_sign.py` | 旧手工签名示例脚本 |
| `src/push/config.ini` | 旧的本地配置文件，仓库内所有值为空；填了非空值会在启动时覆盖同名环境变量 |

这些文件 Actions 工作流都不使用，保留是为了不破坏旧用法，改动前先确认是否还有人在用。
