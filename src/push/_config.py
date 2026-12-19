"""推送配置读取：显式 config 优先；config 为 None 时回退环境变量（Actions 兼容）。"""

import os


def get_value(config, key):
    if config is None:
        return (os.environ.get(key) or '').strip()
    if isinstance(config, dict):
        return str(config.get(key) or '').strip()
    return str(getattr(config, key, '') or '').strip()
