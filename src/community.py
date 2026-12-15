"""森空岛社区任务：仅《明日方舟：终末地》版区。

复用签到流程换到的 cred / token，完成终末地版区的：
  1. 每日检票（版区签到，对应版区经验）
  2. 浏览帖子（默认 5 条）
  3. 点赞帖子（默认 10 条）
  4. 分享（默认 1 次）
以上是 App 内社区经验 / 版区等级相关的每日任务项。

接口来自社区逆向实现，无官方文档；官方改版后可能失效。
"""

import logging
import os
import time
from urllib import parse

import requests

import skyland

ZONAI_BASE = 'https://zonai.skland.com'

# 《明日方舟：终末地》版区的 gameId，由 /api/v1/game 响应确认
ZONE_GAME_ID = '3'
ZONE_NAME = '明日方舟：终末地'

POST_CATE_KIND = 20     # 综合讨论 / 论坛分类
POST_SORT_TYPE = '4'    # 按最新回复
POST_PAGE_SIZE = '10'
POST_MAX_PAGES = 3

ACTION_LIKE = 12        # 点赞动作码
REQUEST_INTERVAL = 0.3  # 连续写操作之间的间隔，避免触发风控
REQUEST_TIMEOUT = 20
REQUEST_RETRIES = 2

ALREADY_DONE_HINTS = ('重复签到', '已签到', '已检票', '已分享', '已经分享')


class CommunityError(Exception):
    """社区任务可预期的错误（网络、接口业务码）。"""

    def __init__(self, message, code=None):
        super().__init__(message)
        self.code = code


# ---------------------------------------------------------------- 配置 --

def enabled():
    """是否启用社区任务，默认开启；SKYLAND_COMMUNITY=off 可关闭。"""
    raw = (os.environ.get('SKYLAND_COMMUNITY') or '').strip().lower()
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


# -------------------------------------------------------------- 客户端 --

class _Client:
    """带签名的社区接口客户端，签名复用 skyland 的现有实现。"""

    def __init__(self, cred_resp):
        self.cred = cred_resp['cred']
        self.token = cred_resp['token']
        # 现有签名函数从 thread-local 读取签名 token
        skyland.http_local.token = self.token
        self.session = requests.Session()

    def request(self, method, path, *, query=None, body=None, action='社区任务'):
        url = ZONAI_BASE + path
        if query:
            url = url + '?' + parse.urlencode(query)

        last_error = f'{action}失败'
        for attempt in range(REQUEST_RETRIES + 1):
            # 每次重试都重新签名（时间戳会变化）
            headers = skyland.header.copy()
            headers['cred'] = self.cred
            headers = skyland.get_sign_header(url, method, body, headers)
            if method.lower() != 'get':
                headers['Content-Type'] = 'application/json'

            try:
                if method.lower() == 'get':
                    resp = self.session.get(url, headers=headers, timeout=REQUEST_TIMEOUT)
                else:
                    # json= 的序列化结果与 get_sign_header 中 json.dumps(body) 一致
                    resp = self.session.post(url, headers=headers, json=body, timeout=REQUEST_TIMEOUT)
            except requests.RequestException as ex:
                last_error = f'{action}网络异常：{ex}'
            else:
                if resp.status_code >= 500:
                    last_error = f'{action}失败：HTTP {resp.status_code}'
                else:
                    try:
                        payload = resp.json()
                    except ValueError:
                        last_error = f'{action}失败：HTTP {resp.status_code} 响应不是有效 JSON'
                    else:
                        if payload.get('code') != 0:
                            raise CommunityError(
                                f'{action}失败：{payload.get("message") or payload}',
                                payload.get('code'),
                            )
                        return payload.get('data') or {}

            if attempt < REQUEST_RETRIES:
                time.sleep(1.0 * (attempt + 1))

        raise CommunityError(last_error)


# -------------------------------------------------------------- 版区信息 --

def _pick_cate(cates):
    """挑一个可用于帖子流的分类，优先 kind=20 的论坛分类。"""
    for cate in cates:
        if cate.get('kind') == POST_CATE_KIND and cate.get('id') is not None:
            return int(cate['id'])
    for cate in cates:
        if cate.get('id') is not None:
            return int(cate['id'])
    return None


def _find_zone(client):
    """获取终末地版区信息；返回 None 表示账号不可见该版区。"""
    data = client.request('GET', '/api/v1/game', action='获取版区列表')
    for item in data.get('list') or []:
        game = item.get('game') or {}
        if str(game.get('gameId')) == ZONE_GAME_ID:
            return {
                'gameId': ZONE_GAME_ID,
                'name': game.get('name') or ZONE_NAME,
                'cateId': _pick_cate(item.get('cates') or []),
            }
    return None


def _is_checked(client):
    data = client.request('GET', '/api/v1/score/ischeckin', action='查询检票状态')
    for item in data.get('list') or []:
        if str(item.get('gameId')) == ZONE_GAME_ID:
            return bool(item.get('checked'))
    return False


def _do_checkin(client):
    try:
        client.request(
            'POST', '/api/v1/score/checkin',
            body={'gameId': ZONE_GAME_ID},
            action='版区检票',
        )
        return '完成'
    except CommunityError as ex:
        if any(hint in str(ex) for hint in ALREADY_DONE_HINTS):
            return '今日已检票'
        raise


# -------------------------------------------------------------- 帖子任务 --

def _fetch_posts(client, zone, page_token=''):
    return client.request(
        'GET', '/api/v1/home/index',
        query={
            'gameId': ZONE_GAME_ID,
            'cateId': str(zone['cateId']),
            'sortType': POST_SORT_TYPE,
            'pageToken': page_token,
            'pageSize': POST_PAGE_SIZE,
        },
        action='获取版区帖子',
    )


def _done(stats, limits):
    return (
        stats['view'] >= limits['view']
        and stats['like'] >= limits['like']
        and stats['share'] >= limits['share']
    )


def _handle_post(client, post, stats, limits, notes):
    item = post.get('item') or {}
    post_id = item.get('id')
    if not post_id:
        return

    if stats['view'] < limits['view']:
        try:
            client.request('GET', '/api/v1/item/list', query={'ids': str(post_id)}, action='浏览帖子')
            stats['view'] += 1
        except CommunityError as ex:
            notes.append(str(ex))
        time.sleep(REQUEST_INTERVAL)

    liked = bool((post.get('itemRel') or {}).get('like'))
    if stats['like'] < limits['like'] and not liked and str(post_id).isdigit():
        try:
            client.request(
                'POST', '/api/v1/action/trigger',
                body={'objectId': int(post_id), 'action': ACTION_LIKE},
                action='点赞帖子',
            )
            stats['like'] += 1
        except CommunityError as ex:
            notes.append(str(ex))
        time.sleep(REQUEST_INTERVAL)

    if stats['share'] < limits['share']:
        try:
            client.request(
                'POST', '/api/v1/score/share',
                body={'gameId': ZONE_GAME_ID},
                action='分享帖子',
            )
            stats['share'] += 1
        except CommunityError as ex:
            notes.append(str(ex))
        time.sleep(REQUEST_INTERVAL)


# ----------------------------------------------------------------- 入口 --

def run(cred_resp):
    """执行终末地版区社区任务，返回 (是否成功, 输出行列表)。

    只有获取版区/检票这类前置步骤失败才算整体失败；浏览、点赞、分享
    属于尽力而为，失败只记录提示，不影响整体结果。
    """
    if not enabled():
        return True, []

    limits = {
        'view': _env_int('SKYLAND_VIEW_COUNT', 5),
        'like': _env_int('SKYLAND_LIKE_COUNT', 10),
        'share': _env_int('SKYLAND_SHARE_COUNT', 1),
    }
    tag = f'[社区任务·{ZONE_NAME}]'
    logs = []
    client = _Client(cred_resp)

    try:
        zone = _find_zone(client)
    except Exception as ex:
        return False, [f'{tag}获取版区列表失败：{ex}']
    if zone is None:
        return True, [f'{tag}账号未找到该版区，跳过']

    # 1. 检票
    try:
        state = _do_checkin(client) if not _is_checked(client) else '今日已检票'
    except Exception as ex:
        return False, [f'{tag}检票失败：{ex}']
    logs.append(f'{tag}检票：{state}')

    # 2. 浏览 / 点赞 / 分享
    if zone['cateId'] is None:
        logs.append(f'{tag}没有可用帖子分类，跳过浏览/点赞/分享')
        return True, logs

    stats = {'view': 0, 'like': 0, 'share': 0}
    notes = []
    page_token = ''
    for _ in range(POST_MAX_PAGES):
        if _done(stats, limits):
            break
        try:
            data = _fetch_posts(client, zone, page_token)
        except Exception as ex:
            notes.append(str(ex))
            break
        posts = data.get('list') or []
        if not posts:
            break
        for post in posts:
            if _done(stats, limits):
                break
            _handle_post(client, post, stats, limits, notes)
        page_token = str(data.get('pageToken') or '')
        if not data.get('hasMore') or not page_token:
            break

    logs.append(
        f"{tag}浏览 {stats['view']}/{limits['view']} | "
        f"点赞 {stats['like']}/{limits['like']} | "
        f"分享 {stats['share']}/{limits['share']}"
    )
    if notes:
        # 去重后一次性提示，避免刷屏
        logs.append(f"{tag}部分操作提示：{'；'.join(dict.fromkeys(notes))}")
    return True, logs
