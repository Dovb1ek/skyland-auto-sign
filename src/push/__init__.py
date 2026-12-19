import logging
import os
from configparser import ConfigParser
from push.serverchan3 import push_serverchan3
from push.pushplus import push_pushplus
from push.qmsg import push_qmsg

def load_config_to_env():
    """从config.ini文件加载配置到环境变量"""
    config = ConfigParser()
    
    # 尝试读取同目录下的config.ini文件
    config_path = os.path.join(os.path.dirname(__file__), 'config.ini')
    if os.path.exists(config_path):
        config.read(config_path, encoding='utf-8')
        
        # 遍历配置文件中的所有section和option，添加到环境变量
        for section_name in config.sections():
            for option in config.options(section_name):
                value = config.get(section_name, option)
                # 将配置项添加到环境变量中
                env_key = option.upper()  # 转换为大写作为环境变量名
                if value:  # 只有当值不为空时才设置环境变量
                    os.environ[env_key] = value

# 注意：导入本模块不再自动加载 config.ini / 改写环境变量；
# CLI 入口（main.py）需要旧行为时显式调用 load_config_to_env()。
__available_pusher = {
    'serverchan3': push_serverchan3,
    'pushplus': push_pushplus,
    'QMSG': push_qmsg,
}


def push(all_logs: list[str], config=None):
    """执行所有已配置的推送。

    config 为 dict（如 {'SC3_SENDKEY': '...'}）时只使用该显式配置；
    config 为 None 时各推送模块从环境变量读取（Actions 旧行为）。
    """
    logging.info("开始推送结果")
    for k, v in __available_pusher.items():
        try:
            v(all_logs, config)
        except Exception as e:
            logging.error(f"[Push] {k}时出现问题", exc_info=e)
    logging.info("推送结束")
