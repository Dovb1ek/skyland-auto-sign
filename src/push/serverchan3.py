import logging
import os
import re
from datetime import datetime, timedelta, timezone
from typing import Optional, Tuple

import requests  # 供既有测试兼容（http_client 复用同一 requests 模块）

import http_client
from push._config import get_value

# GitHub Actions 的 runner 使用 UTC，标题按北京时间（UTC+8）显示
_BEIJING_TZ = timezone(timedelta(hours=8))

# Server酱 Max 新 Key 形如 scx-<uid>-<密钥>，uid 用于拼专属推送域名
_MAX_KEY_PATTERN = re.compile(r'^scx-(\d+)-.+$')
_LEGACY_BASE_URL = 'https://sctapi.ftqq.com'


def _build_push_url(sendkey: str) -> Optional[str]:
    """按 SendKey 类型返回推送地址；无法识别的 scx- 格式返回 None。

    - scx-<uid>-<密钥>：Server酱 Max 新 Key，走专属域名的 SCT 兼容入口
      https://<uid>.max.ft07.com/<key>.send
    - 其他（如 sctp...）：原 Server酱³ 主 SendKey，继续走
      https://sctapi.ftqq.com/<key>.send（开启「旧 Key 接管」后由 Max 自动转发）
    """
    if sendkey.startswith('scx-'):
        match = _MAX_KEY_PATTERN.match(sendkey)
        if not match:
            return None
        return f"https://{match.group(1)}.max.ft07.com/{sendkey}.send"
    return f"{_LEGACY_BASE_URL}/{sendkey}.send"


def _is_push_ok(resp) -> bool:
    """HTTP 200 且（若响应 JSON 带 code）业务码为 0 才算推送成功。"""
    if resp.status_code != 200:
        return False
    try:
        data = resp.json()
    except Exception:
        return True
    if isinstance(data, dict) and 'code' in data:
        return data.get('code') in (0, '0')
    return True


def _format_serverchan_desp(all_logs: list[str]) -> str:
    if not all_logs:
        return '今日无可用账号或无输出'

    lines: list[str] = []
    for item in all_logs:
        text = item.replace('\r\n', '\n')
        parts = text.split('\n\n')
        if not parts:
            lines.append('')
            continue
        lines.extend(parts)

    # Server酱 desp 使用 Markdown，单换行会折叠为一个空格，需要显式换行。
    return '  \n'.join(line.rstrip() for line in lines)


def push_serverchan3(all_logs: list[str], config=None):
    # === Server酱 推送（可选，通过环境变量控制；兼容旧 SC3 Key 与 Max 新 Key） ===
    # 在本地或 GitHub Actions 设置：
    #   SC3_SENDKEY: 必填，旧 SC3 主 SendKey（sctp...）或 Server酱 Max 新 Key（scx-<uid>-...）

    sendkey = get_value(config, 'SC3_SENDKEY')
    if not sendkey:
        return

    title = f'森空岛自动签到结果 - {datetime.now(_BEIJING_TZ).strftime("%Y-%m-%d")}'

    desp = _format_serverchan_desp(all_logs)

    api = _build_push_url(sendkey)
    if api is None:
        logging.error("serverchan推送失败: SC3_SENDKEY 格式无法识别（scx- 新 Key 应形如 scx-<uid>-<密钥>）")
        return
    payload = {
        "title": title or "通知",
        "desp": desp or "",
    }
    # if tags:
    #     payload["tags"] = tags
    # if short:
    #     payload["short"] = short

    try:
        r = http_client.post(api, json=payload)
        if not _is_push_ok(r):
            logging.error(f"serverchan推送失败,http代码{r.status_code},{r.text}")
    except Exception as e:
        logging.error("serverchan推送失败", exc_info=e)
