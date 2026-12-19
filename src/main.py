import json
import logging
import os
import sys
import time
from datetime import date

import requests

import engine
import push
import skyland

use_proxy = os.environ.get('USE_PROXY')


def config_logger():
    current_date = date.today().strftime('%Y-%m-%d')
    if not os.path.exists('logs'):
        os.mkdir('logs')
    logger = logging.getLogger()

    file_handler = logging.FileHandler(f'./logs/{current_date}.log', encoding='utf-8')
    logger.addHandler(file_handler)
    logger.setLevel(logging.DEBUG)
    file_handler.setLevel(logging.INFO)
    formatter = logging.Formatter('%(asctime)s - %(name)s - %(levelname)s - %(message)s')
    file_handler.setFormatter(formatter)

    console_handler = logging.StreamHandler()
    console_handler.setLevel(logging.INFO)
    console_handler.setFormatter(formatter)
    logger.addHandler(console_handler)

    def filter_code(text):
        filter_key = ['code', 'cred', 'token']
        try:
            j = json.loads(text)
            if not j.get('data'):
                return text
            data = j['data']
            for i in filter_key:
                if i in data:
                    data[i] = '*****'
            return json.dumps(j, ensure_ascii=False)
        except Exception:
            return text

    _get = requests.get
    _post = requests.post

    def get(*args, **kwargs):
        if use_proxy:
            kwargs.update({
                'proxies': {
                    'https': 'http://localhost:8000',
                },
                'verify': False
            })
        response = _get(*args, **kwargs)
        logger.debug(f'GET {args[0]} - {response.status_code} - {filter_code(response.text)}')
        return response

    def post(*args, **kwargs):
        if use_proxy:
            kwargs.update({
                'proxies': {
                    'https': 'http://localhost:8000',
                },
                'verify': False
            })
        response = _post(*args, **kwargs)
        logger.debug(f'POST {args[0]} - {response.status_code} - {filter_code(response.text)}')
        return response

    # 替换 requests 中的方法（仅 CLI / Actions 调试日志用；桌面端不调用本函数）
    requests.get = get
    requests.post = post


def main():
    # 兼容本地旧 src/push/config.ini；Actions 下该文件为空配置，不产生额外行为
    push.load_config_to_env()

    options = engine.options_from_env()
    # Actions 无 TTY -> 不会交互；本地命令行无凭据且为终端时保留旧的交互式登录
    allow_interactive = bool(sys.stdin and sys.stdin.isatty())
    tokens = skyland.resolve_tokens(allow_interactive=allow_interactive)

    logging.info('=========starting==========')
    start_time = time.time()
    result = engine.run_once(tokens, options)
    push.push(result.all_logs)
    end_time = time.time()
    logging.info(f'complete with {(end_time - start_time) * 1000} ms')
    logging.info('===========ending============')

    exit_when_fail_env = os.environ.get('EXIT_WHEN_FAIL')
    logging.info(
        f'exit_when_fail_env: {exit_when_fail_env}, '
        f'exit_when_fail: {options.exit_when_fail}, success: {result.success}'
    )
    # 有任意角色签到失败时，让进程返回非零，Actions 显示红色失败
    if options.exit_when_fail and not result.success:
        return 1
    return 0


if __name__ == '__main__':
    config_logger()
    print('本项目源代码仓库：https://github.com/xxyz30/skyland-auto-sign(因白嫖action被github封禁)')
    print('https://gitee.com/FancyCabbage/skyland-auto-sign')
    sys.exit(main())
