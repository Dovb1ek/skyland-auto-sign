"""森空岛社区任务：仅《明日方舟：终末地》版区。

复用签到流程换到的 cred / token，完成终末地版区的：
  1. 每日检票（版区签到，对应版区经验）
  2. 浏览帖子（默认 5 条）
  3. 点赞帖子（默认 10 条）
  4. 分享（默认 1 次）
  5. 评论帖子（默认 5 条，随机挑帖子；可用 SKYLAND_COMMENT=off 关闭）
    评论前会查询当日评论任务进度：任务已完成（如 5/5）则跳过评论，
    部分完成则只补差额，避免手动重跑或异常重跑时重复刷评论。
以上是 App 内社区经验 / 版区等级相关的每日任务项。

接口来自社区逆向实现，无官方文档；官方改版后可能失效。
评论接口（POST /api/v2/comment/submit）来自 endprotocol 2026-12-05 抓包，
属于抓包验证、未做过大规模实测的接口，失败只记录提示、不会让整体签到失败。
"""

import logging
import os
import random
import re
import string
import time
import uuid
from dataclasses import dataclass
from urllib import parse

import requests

import http_client
import skyland

ZONAI_BASE = 'https://zonai.skland.com'

# 《明日方舟：终末地》版区的 gameId，由 /api/v1/game 响应确认
ZONE_GAME_ID = '3'
ZONE_NAME = '明日方舟：终末地'

POST_CATE_KIND = 20     # 综合讨论 / 论坛分类
POST_SORT_TYPE = '4'    # 按最新回复
POST_PAGE_SIZE = '10'
POST_MAX_PAGES = 5

ACTION_LIKE = 12        # 点赞动作码
POST_LINK_BASE = 'https://www.skland.com/article?id='  # 帖子网页链接前缀，id 即 item.id
REQUEST_INTERVAL = 0.3  # 连续写操作之间的间隔，避免触发风控
REQUEST_TIMEOUT = 20
REQUEST_RETRIES = 2

ALREADY_DONE_HINTS = ('重复签到', '已签到', '已检票', '已分享', '已经分享')

# 评论任务的默认文案池：SKYLAND_COMMENT_TEXTS 可用 | 或换行分隔自定义
DEFAULT_COMMENT_TEXTS = (
    '感谢分享，内容很有帮助，学到了不少东西！',
    '路过看看，帖子写得挺用心的，支持一下～',
    '这个分享挺有意思的，期待后续更多内容！',
    '看完感觉收获满满，谢谢楼主的整理与分享。',
    '写得挺好的，先收藏了，有空再回来细看。',
)
COMMENT_MAX_COUNT = 5    # 单账号单日评论上限（每日评论任务需求即 5 条），防止配置失误刷屏
COMMENT_TASK_HINTS = ('评论', 'comment')  # 每日任务定义里评论任务的名称关键字
COMMENT_TASK_DEFAULT_TOTAL = 5  # 任务定义缺 maxCount 时的每日评论任务次数


class CommunityError(Exception):
    """社区任务可预期的错误（网络、接口业务码）。"""

    def __init__(self, message, code=None):
        super().__init__(message)
        self.code = code


# ---------------------------------------------------------------- 配置 --

@dataclass(frozen=True)
class CommunityConfig:
    """一次运行的显式社区任务配置；不传时由环境变量解析（Actions 兼容）。"""

    enabled: bool = True
    view_count: int = 5
    like_count: int = 10
    share_count: int = 1
    comment_count: int = 5
    comment_check: bool = True
    comment_texts: tuple = ()


def _bool_env(name, default=True):
    raw = (os.environ.get(name) or '').strip().lower()
    if not raw:
        return default
    return raw not in ('off', '0', 'false', 'no')


def enabled():
    """是否启用社区任务，默认开启；SKYLAND_COMMUNITY=off 可关闭。"""
    return _bool_env('SKYLAND_COMMUNITY', True)


def _env_int(name, default):
    raw = (os.environ.get(name) or '').strip()
    if not raw:
        return default
    try:
        return max(0, int(raw))
    except ValueError:
        logging.warning(f'环境变量 {name}={raw!r} 不是整数，使用默认值 {default}')
        return default


def _comment_check_enabled():
    """是否在评论前查询每日评论任务进度，默认开启；SKYLAND_COMMENT_CHECK=off 可关闭。"""
    return _bool_env('SKYLAND_COMMENT_CHECK', True)


def _parse_comment_texts(raw):
    if not raw:
        return ()
    return tuple(p.strip() for p in re.split(r'[|\n]+', raw) if p.strip())


def config_from_env():
    """从 SKYLAND_* 环境变量构建配置，保持既有 Actions 用法。"""
    comment_off = not _bool_env('SKYLAND_COMMENT', True)
    return CommunityConfig(
        enabled=enabled(),
        view_count=_env_int('SKYLAND_VIEW_COUNT', 5),
        like_count=_env_int('SKYLAND_LIKE_COUNT', 10),
        share_count=_env_int('SKYLAND_SHARE_COUNT', 1),
        comment_count=0 if comment_off else _env_int('SKYLAND_COMMENT_COUNT', 5),
        comment_check=_comment_check_enabled(),
        comment_texts=_parse_comment_texts((os.environ.get('SKYLAND_COMMENT_TEXTS') or '').strip()),
    )


# -------------------------------------------------------------- 客户端 --

class _Client:
    """带签名的社区接口客户端，签名复用 skyland 的现有实现。"""

    def __init__(self, cred_resp):
        self.cred = cred_resp['cred']
        self.token = cred_resp['token']
        # 现有签名函数从 thread-local 读取签名 token
        skyland.http_local.token = self.token
        self.session = http_client.new_session()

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


# -------------------------------------------------------------- 评论任务 --

def _comment_texts(texts=None):
    if texts:
        cleaned = tuple(str(t).strip() for t in texts if str(t).strip())
        if cleaned:
            return list(cleaned)
    raw = (os.environ.get('SKYLAND_COMMENT_TEXTS') or '').strip()
    if raw:
        parts = [p.strip() for p in re.split(r'[|\n]+', raw) if p.strip()]
        if parts:
            return parts
    return list(DEFAULT_COMMENT_TEXTS)


def _gen_id(length):
    alphabet = string.ascii_letters + string.digits
    return ''.join(random.choice(alphabet) for _ in range(length))


def _build_comment_document(text):
    """构造评论富文本 document（结构照 endprotocol 抓包，只含一个 text 块）。"""
    doc_id = _gen_id(24)
    block_id = 'u_' + _gen_id(22)
    return {
        'id': doc_id,
        'blockIds': [block_id],
        'blockMap': {
            block_id: {
                'id': block_id,
                'parentId': doc_id,
                'align': 'left',
                'kind': 'text',
                'text': {
                    'kind': 'body',
                    'inlineElements': [{
                        'bold': False,
                        'italic': False,
                        'strikeThrough': False,
                        'underline': False,
                        'color': '',
                        'kind': 'text',
                        'text': {'text': text},
                    }],
                },
            },
        },
        'authorMap': {},
        'version': '',
    }


def _get_my_uid(client):
    """取当前社区用户 id，用于避免重复评论同一帖；取不到返回 None。"""
    try:
        data = client.request('GET', '/api/v1/user', action='获取当前用户')
    except Exception:
        return None
    if not isinstance(data, dict):
        return None
    user = data.get('user') if isinstance(data.get('user'), dict) else {}
    uid = user.get('id') or data.get('userId') or data.get('id')
    return str(uid) if uid not in (None, '') else None


def _already_commented(client, post_id, my_uid):
    """已在该帖下留过自己的顶层评论则返回 True；查询失败按未评论处理。"""
    if not my_uid:
        return False
    try:
        data = client.request(
            'GET', '/api/v2/comment/list-by-item',
            query={
                'itemId': str(post_id),
                'sortType': 'hot',
                'pageToken': '',
                'pageSize': '10',
                'listId': str(uuid.uuid4()),
            },
            action='查询帖子评论',
        )
    except Exception:
        return False
    for row in data.get('list') or []:
        comment = (row or {}).get('comment') or {}
        if str(comment.get('userId')) == my_uid:
            return True
    return False


def _submit_comment(client, post_id, text):
    body = {
        'replyToObjectKind': 'item',
        'replyToObjectId': str(post_id),
        'document': _build_comment_document(text),
        'images': [],
    }
    return client.request('POST', '/api/v2/comment/submit', body=body, action='评论帖子')


def _query_comment_progress(client):
    """查询今日评论任务完成情况，返回 (已完成次数, 每日任务次数, 任务名)。

    接口来自 gacha-sign 整理的 skland.yaml：
      GET /api/v1/score/tasks        任务定义（data.list[].tasks[]: id/name/maxCount）
      GET /api/v1/score/daily-task  ?gameId=3  今日进度（data.list[]: id/gameId/count）
    查不到评论任务或进度时抛 CommunityError，由调用方决定按安全策略跳过。
    """
    data = client.request('GET', '/api/v1/score/tasks', action='查询每日任务定义')
    groups = [g for g in (data.get('list') or []) if isinstance(g, dict)]
    # 优先取终末地（gameId=3）分组，找不到再回退到其他分组
    groups.sort(key=lambda g: 0 if str(g.get('gameId')) == ZONE_GAME_ID else 1)

    task = None
    names = []
    for group in groups:
        for item in group.get('tasks') or []:
            if not isinstance(item, dict):
                continue
            name = str(item.get('name') or '')
            names.append(name)
            keyword = name.lower()
            if task is None and any(hint in keyword for hint in COMMENT_TASK_HINTS):
                task = item
    if task is None:
        raise CommunityError(f'任务定义里未找到评论任务（现有任务：{"、".join(names[:20]) or "空"}）')

    task_id = str(task.get('id'))
    task_name = str(task.get('name') or '评论任务')
    try:
        total = int(task.get('maxCount'))
    except (TypeError, ValueError):
        total = 0
    if total <= 0:
        total = COMMENT_TASK_DEFAULT_TOTAL

    progress = client.request(
        'GET', '/api/v1/score/daily-task',
        query={'gameId': ZONE_GAME_ID},
        action='查询每日任务进度',
    )
    entries = [e for e in (progress.get('list') or []) if isinstance(e, dict)]
    matched = [e for e in entries if str(e.get('id')) == task_id]
    if not matched:
        raise CommunityError(f'每日任务进度里未找到评论任务（id={task_id}，{task_name}）')
    entry = next((e for e in matched if str(e.get('gameId')) == ZONE_GAME_ID), matched[0])
    try:
        done = max(0, int(entry.get('count') or 0))
    except (TypeError, ValueError):
        raise CommunityError(f'每日任务进度中评论任务次数格式异常：{entry.get("count")!r}')
    return done, total, task_name


def _post_link(post_id):
    """把帖子 item.id 拼成森空岛网页链接。"""
    return f"{POST_LINK_BASE}{parse.quote(str(post_id))}"


def _run_comments(client, candidates, stats, limits, notes, texts=None):
    """随机挑候选帖评论，返回已评论帖子列表 [{'id','title'}]。"""
    texts = _comment_texts(texts)
    order = list(texts)
    random.shuffle(order)
    random.shuffle(candidates)
    my_uid = _get_my_uid(client)
    done = []
    for cand in candidates:
        if stats['comment'] >= limits['comment']:
            break
        if _already_commented(client, cand['id'], my_uid):
            continue
        # 先按打乱后的顺序各用一次文案，条数超过文案池再循环
        text = order[stats['comment'] % len(order)]
        try:
            _submit_comment(client, cand['id'], text)
        except CommunityError as ex:
            notes.append(str(ex))
            break
        stats['comment'] += 1
        done.append({'id': cand['id'], 'title': cand['title'] or f"帖子{cand['id']}"})
        time.sleep(REQUEST_INTERVAL * 2)
    return done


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
        and stats['comment'] >= limits['comment']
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

def _normalize_config(config):
    if config is None:
        return config_from_env()
    if isinstance(config, CommunityConfig):
        return config
    if isinstance(config, dict):
        defaults = CommunityConfig()
        return CommunityConfig(
            enabled=bool(config.get('enabled', defaults.enabled)),
            view_count=int(config.get('view_count', defaults.view_count)),
            like_count=int(config.get('like_count', defaults.like_count)),
            share_count=int(config.get('share_count', defaults.share_count)),
            comment_count=int(config.get('comment_count', defaults.comment_count)),
            comment_check=bool(config.get('comment_check', defaults.comment_check)),
            comment_texts=tuple(config.get('comment_texts') or ()),
        )
    raise TypeError(f'不支持的社区任务配置类型：{type(config)!r}')


def run(cred_resp, config=None):
    """执行终末地版区社区任务，返回 (是否成功, 输出行列表)。

    config 为 CommunityConfig；不传时从环境变量读取（Actions 兼容）。
    只有获取版区/检票这类前置步骤失败才算整体失败；浏览、点赞、分享
    属于尽力而为，失败只记录提示，不影响整体结果。
    """
    config = _normalize_config(config)
    if not config.enabled:
        return True, []

    limits = {
        'view': max(0, int(config.view_count)),
        'like': max(0, int(config.like_count)),
        'share': max(0, int(config.share_count)),
        # 评论为每日总量上限，硬性不超过每日评论任务需求 5 条
        'comment': max(0, min(int(config.comment_count), COMMENT_MAX_COUNT)),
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

    # 评论前检测今日评论任务进度：已完成则不再评论，部分完成则只补差额
    comment_skip = None
    if limits['comment'] > 0:
        if not config.comment_check:
            logs.append(f'{tag}已通过 SKYLAND_COMMENT_CHECK=off 关闭评论进度检测，按配置直接评论')
        else:
            try:
                done, total, task_name = _query_comment_progress(client)
            except Exception as ex:
                comment_skip = '进度查询失败'
                logs.append(f'{tag}评论任务进度查询失败：{ex}；为避免重复评论，本次跳过评论')
                limits['comment'] = 0
            else:
                # 以每日任务上限 total 为硬边界：配置值再高也不会超过任务需求
                limits['comment'] = min(limits['comment'], total)
                if done >= total:
                    comment_skip = f'今日已完成 {done}/{total}'
                    logs.append(f'{tag}今日评论任务已完成（{done}/{total}，{task_name}），跳过评论')
                    limits['comment'] = 0
                elif done > 0:
                    configured = limits['comment']
                    if done >= configured:
                        comment_skip = f'今日已完成 {done}/{total}'
                        logs.append(
                            f'{tag}今日评论已完成 {done}/{total}（配置上限 {configured} 条），跳过评论'
                        )
                        limits['comment'] = 0
                    else:
                        limits['comment'] = configured - done
                        logs.append(
                            f'{tag}今日评论进度 {done}/{total}，本次最多再评论 {limits["comment"]} 条'
                        )

    # 2. 浏览 / 点赞 / 分享
    if zone['cateId'] is None:
        logs.append(f'{tag}没有可用帖子分类，跳过浏览/点赞/分享')
        return True, logs

    stats = {'view': 0, 'like': 0, 'share': 0, 'comment': 0}
    notes = []
    candidates = []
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
            item = post.get('item') or {}
            post_id = item.get('id')
            if post_id:
                candidates.append({'id': str(post_id), 'title': item.get('title') or ''})
            _handle_post(client, post, stats, limits, notes)
        page_token = str(data.get('pageToken') or '')
        if not data.get('hasMore') or not page_token:
            break

    # 3. 评论（随机挑帖子；失败/风控只提示，不影响整体）
    commented = []
    if limits['comment'] > 0 and candidates:
        commented = _run_comments(client, candidates, stats, limits, notes, config.comment_texts)

    if comment_skip:
        comment_part = f'评论 跳过（{comment_skip}）'
    else:
        comment_part = f"评论 {stats['comment']}/{limits['comment']}"
    logs.append(
        f"{tag}浏览 {stats['view']}/{limits['view']} | "
        f"点赞 {stats['like']}/{limits['like']} | "
        f"分享 {stats['share']}/{limits['share']} | {comment_part}"
    )
    for c in commented:
        logs.append(f"{tag}已评论：《{c['title']}》 {_post_link(c['id'])}")
    if notes:
        # 去重后一次性提示，避免刷屏
        logs.append(f"{tag}部分操作提示：{'；'.join(dict.fromkeys(notes))}")
    return True, logs
