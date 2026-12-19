import logging
import os
import re
from datetime import datetime, timedelta, timezone
from typing import Tuple

import requests  # 供既有测试兼容（http_client 复用同一 requests 模块）

import http_client
from push._config import get_value

# GitHub Actions 的 runner 使用 UTC，标题按北京时间（UTC+8）显示
_BEIJING_TZ = timezone(timedelta(hours=8))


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
    # === Server酱³ 推送（可选，通过环境变量控制） ===
    # 在本地或 GitHub Actions 设置：
    #   SC3_SENDKEY: 必填

    sendkey = get_value(config, 'SC3_SENDKEY')
    if not sendkey:
        return

    title = f'森空岛自动签到结果 - {datetime.now(_BEIJING_TZ).strftime("%Y-%m-%d")}'

    desp = _format_serverchan_desp(all_logs)

    api = f"https://sctapi.ftqq.com/{sendkey}.send"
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
        ok = (r.status_code == 200)
        if not ok:
            logging.error(f"serverchan推送失败,http代码{r.status_code},{r.text}")
    except Exception as e:
        logging.error("serverchan推送失败", exc_info=e)
