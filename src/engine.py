"""共享运行门面：Actions（main.py）与桌面端都通过 run_once 执行同一套核心。"""

import logging
import os
import re
import time
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from typing import Optional

import push
import skyland
from community import CommunityConfig, COMMENT_MAX_COUNT

_BEIJING_TZ = timezone(timedelta(hours=8))


@dataclass
class RunOptions:
    community_enabled: bool = True
    comment_enabled: bool = True
    comment_check_enabled: bool = True
    comment_count: int = 5
    comment_texts: tuple = ()
    view_count: int = 5
    like_count: int = 10
    share_count: int = 1
    push: Optional[dict] = None  # None 表示本函数内不推送
    exit_when_fail: bool = True  # 仅结果判定使用，核心不调用 exit
    # 以下为桌面端增强能力，全部可选，Actions 路径保持默认不启用
    push_on_success: bool = True
    push_on_failure: bool = True
    account_meta: Optional[list] = None
    on_event: Optional[object] = None
    should_stop: Optional[object] = None
    record_history: bool = False
    trigger: str = 'manual'


@dataclass
class RunResult:
    success: bool
    all_logs: list = field(default_factory=list)
    started_at: str = ''
    duration_ms: int = 0
    accounts: list = field(default_factory=list)
    stopped: bool = False


def _env_bool(name, default=True):
    raw = (os.environ.get(name) or '').strip().lower()
    if not raw:
        return default
    return raw not in ('off', '0', 'false', 'no')


def _env_int(name, default):
    raw = (os.environ.get(name) or '').strip()
    if not raw:
        return default
    try:
        return max(0, int(raw))
    except ValueError:
        logging.warning(f'环境变量 {name}={raw!r} 不是整数，使用默认值 {default}')
        return default


def _env_texts(name):
    raw = (os.environ.get(name) or '').strip()
    if not raw:
        return ()
    return tuple(dict.fromkeys(p.strip() for p in re.split(r'[|\n]+', raw) if p.strip()))


def options_from_env():
    """从既有环境变量构建本次运行选项（与 Actions 用法一致）。"""
    return RunOptions(
        community_enabled=_env_bool('SKYLAND_COMMUNITY', True),
        comment_enabled=_env_bool('SKYLAND_COMMENT', True),
        comment_check_enabled=_env_bool('SKYLAND_COMMENT_CHECK', True),
        comment_count=_env_int('SKYLAND_COMMENT_COUNT', 5),
        comment_texts=_env_texts('SKYLAND_COMMENT_TEXTS'),
        view_count=_env_int('SKYLAND_VIEW_COUNT', 5),
        like_count=_env_int('SKYLAND_LIKE_COUNT', 10),
        share_count=_env_int('SKYLAND_SHARE_COUNT', 1),
        push=None,
        exit_when_fail=_env_bool('EXIT_WHEN_FAIL', True),
    )


def _community_config_from_options(options: RunOptions) -> CommunityConfig:
    comment_count = 0
    if options.comment_enabled:
        comment_count = max(0, min(int(options.comment_count), COMMENT_MAX_COUNT))
    return CommunityConfig(
        enabled=bool(options.community_enabled),
        view_count=max(0, int(options.view_count)),
        like_count=max(0, int(options.like_count)),
        share_count=max(0, int(options.share_count)),
        comment_count=comment_count,
        comment_check=bool(options.comment_check_enabled),
        comment_texts=tuple(options.comment_texts or ()),
    )


def run_once(tokens, options=None):
    """执行一次完整签到（多账号）+ 可选推送，返回 RunResult；不调用 exit()。"""
    if options is None:
        options = options_from_env()
    started = datetime.now(_BEIJING_TZ)
    t0 = time.time()

    account_meta = list(options.account_meta or [])
    accounts_result = []

    def _emit(kind, payload):
        data = dict(payload or {})
        index = data.get('index')
        if kind in ('account_start', 'account_done', 'stage') and isinstance(index, int) and 0 <= index < len(account_meta):
            meta = account_meta[index] or {}
            data.setdefault('accountId', str(meta.get('id') or ''))
            data.setdefault('label', str(meta.get('label') or f'账号 {index + 1}'))
        if kind == 'account_done':
            accounts_result.append({
                'index': index if isinstance(index, int) else len(accounts_result),
                'accountId': str(data.get('accountId') or ''),
                'label': str(data.get('label') or ''),
                'status': str(data.get('status') or 'failed'),
                'message': str(data.get('message') or ''),
            })
        if options.on_event is not None:
            try:
                options.on_event(kind, data)
            except Exception:
                pass

    def _fill_missing_accounts(message='运行异常，未完成'):
        covered = {item.get('index') for item in accounts_result}
        total = len(account_meta) if account_meta else (len(list(tokens or [])) if enhanced else 0)
        for idx in range(total):
            if idx in covered:
                continue
            meta = account_meta[idx] if idx < len(account_meta) else {}
            meta = meta or {}
            accounts_result.append({
                'index': idx,
                'accountId': str(meta.get('id') or ''),
                'label': str(meta.get('label') or f'账号 {idx + 1}'),
                'status': 'failed',
                'message': message,
            })

    community_config = _community_config_from_options(options)
    enhanced = options.on_event is not None or bool(account_meta) or options.should_stop is not None
    try:
        if enhanced:
            success, all_logs = skyland.run_tokens(
                tokens,
                community_config=community_config,
                event_sink=_emit,
                should_stop=options.should_stop,
            )
        else:
            success, all_logs = skyland.run_tokens(tokens, community_config=community_config)
    except Exception as ex:  # 兜底：任何未预期异常都转为失败结果，不让宿主崩溃
        success = False
        all_logs = [f'运行异常：{ex}']
        logging.error(all_logs[0], exc_info=ex)
        _fill_missing_accounts(f'运行异常：{ex}')

    stopped = any(item.get('status') == 'skipped' for item in accounts_result)
    should_push = False
    if options.push is not None:
        should_push = (success and bool(options.push_on_success)) or (
            (not success) and bool(options.push_on_failure)
        )
    if options.push is not None and should_push:
        _emit('stage', {'stage': 'push', 'message': '正在发送推送结果'})
        try:
            push.push(all_logs, config=options.push)
        except Exception as ex:
            logging.error('[Push] 推送异常', exc_info=ex)

    duration_ms = int((time.time() - t0) * 1000)
    return RunResult(
        success=success,
        all_logs=all_logs,
        started_at=started.isoformat(timespec='seconds'),
        duration_ms=duration_ms,
        accounts=accounts_result,
        stopped=stopped,
    )
