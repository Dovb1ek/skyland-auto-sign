import hashlib
import hmac
import json
import logging
import os
import threading
import time
from getpass import getpass
from urllib import parse

import requests  # 供既有测试与调用方兼容（http_client 复用同一 requests 模块）

import http_client
from SecuritySm import get_d_id

token_save_name = 'TOKEN.txt'
app_code = '4ca99fa6b56cc2ba'

http_local = threading.local()
header = {
    'cred': '',
    'User-Agent': 'Mozilla/5.0 (Linux; Android 12; SM-A5560 Build/V417IR; wv) AppleWebKit/537.36 (KHTML, like Gecko) Version/4.0 Chrome/101.0.4951.61 Safari/537.36; SKLand/1.52.1',
    'Accept-Encoding': 'gzip',
    'Connection': 'close',
    'X-Requested-With': 'com.hypergryph.skland'
}
header_login = {
    'User-Agent': 'Mozilla/5.0 (Linux; Android 12; SM-A5560 Build/V417IR; wv) AppleWebKit/537.36 (KHTML, like Gecko) Version/4.0 Chrome/101.0.4951.61 Safari/537.36; SKLand/1.52.1',
    'Accept-Encoding': 'gzip',
    'Connection': 'close',
    'X-Requested-With': 'com.hypergryph.skland'
}

# 签名请求头一定要这个顺序，否则失败
# timestamp是必填的,其它三个随便填,不要为none即可
header_for_sign = {
    'platform': '3',
    'timestamp': '',
    'dId': '',
    'vName': '1.0.0'
}

_device_lock = threading.Lock()


def ensure_device_id():
    """首次需要登录/签名时才获取设备 dId；导入模块不发起网络请求。"""
    if header_for_sign.get('dId'):
        return header_for_sign['dId']
    with _device_lock:
        if not header_for_sign.get('dId'):
            d_id = get_d_id()
            if not d_id:
                raise RuntimeError('获取设备 dId 失败，请稍后重试')
            header_login['dId'] = d_id
            header_for_sign['dId'] = d_id
    return header_for_sign['dId']

# 签到url
sign_url_mapping = {
    'arknights': 'https://zonai.skland.com/api/v1/game/attendance',
    'endfield': 'https://zonai.skland.com/web/v1/game/endfield/attendance'
}

# 绑定的角色url
binding_url = "https://zonai.skland.com/api/v1/game/player/binding"
# 验证码url
login_code_url = "https://as.hypergryph.com/general/v1/send_phone_code"
# 验证码登录
token_phone_code_url = "https://as.hypergryph.com/user/auth/v2/token_by_phone_code"
# 密码登录
token_password_url = "https://as.hypergryph.com/user/auth/v1/token_by_phone_password"
# 使用token获得认证代码
grant_code_url = "https://as.hypergryph.com/user/oauth2/v2/grant"
# 使用认证代码获得cred
cred_code_url = "https://zonai.skland.com/web/v1/user/auth/generate_cred_by_code"
# refresh
refresh_token_url = "https://zonai.skland.com/web/v1/auth/refresh"


def generate_signature(path, body_or_query):
    """
    获得签名头
    接口地址+方法为Get请求？用query否则用body+时间戳+ 请求头的四个重要参数（dId，platform，timestamp，vName）.toJSON()
    将此字符串做HMAC加密，算法为SHA-256，密钥token为请求cred接口会返回的一个token值
    再将加密后的字符串做MD5即得到sign
    :param path: 请求路径（不包括网址）
    :param body_or_query: 如果是GET，则是它的query。POST则为它的body
    :return: 计算完毕的sign
    """
    # 总是说请勿修改设备时间，怕不是yj你的服务器有问题吧，所以这里特地-2
    t = str(int(time.time()) - 2)
    token = http_local.token.encode('utf-8')
    ensure_device_id()
    header_ca = json.loads(json.dumps(header_for_sign))
    header_ca['timestamp'] = t
    header_ca_str = json.dumps(header_ca, separators=(',', ':'))
    s = path + body_or_query + t + header_ca_str
    hex_s = hmac.new(token, s.encode('utf-8'), hashlib.sha256).hexdigest()
    md5 = hashlib.md5(hex_s.encode('utf-8')).hexdigest().encode('utf-8').decode('utf-8')
    # 签名值不必要打到 INFO 日志（公开仓库的 Actions 日志任何人可见）
    logging.debug(f'算出签名: {md5}')
    return md5, header_ca


def get_sign_header(url: str, method, body, h):
    p = parse.urlparse(url)
    if method.lower() == 'get':
        h['sign'], header_ca = generate_signature(p.path, p.query)
    else:
        h['sign'], header_ca = generate_signature(p.path, json.dumps(body) if body is not None else '')
    for i in header_ca:
        h[i] = header_ca[i]
    return h


def login_by_code():
    ensure_device_id()
    phone = input('请输入手机号码：')
    resp = http_client.post(login_code_url, json={'phone': phone, 'type': 2}, headers=header_login).json()
    if resp.get("status") != 0:
        raise Exception(f"发送手机验证码出现错误：{resp['msg']}")
    code = input("请输入手机验证码：")
    r = http_client.post(token_phone_code_url, json={"phone": phone, "code": code}, headers=header_login).json()
    return get_token(r)


def login_by_token():
    token_code = input("请输入（登录森空岛电脑官网后请访问这个网址：https://web-api.skland.com/account/info/hg）:")
    return parse_user_token(token_code)


def parse_user_token(t):
    try:
        t = json.loads(t)
        return t['data']['content']
    except:
        pass
    return t


def login_by_password():
    ensure_device_id()
    phone = input('请输入手机号码：')
    password = getpass('请输入密码(不会显示在屏幕上面)：')
    r = http_client.post(token_password_url, json={"phone": phone, "password": password}, headers=header_login).json()
    return get_token(r)


def get_cred_by_token(token):
    grant_code = get_grant_code(token)
    return get_cred(grant_code)


def get_token(resp):
    if resp.get('status') != 0:
        raise Exception(f'获得token失败：{resp["msg"]}')
    return resp['data']['token']


def get_grant_code(token):
    ensure_device_id()
    response = http_client.post(grant_code_url, json={
        'appCode': app_code,
        'token': token,
        'type': 0
    }, headers=header_login)
    resp = response.json()
    if response.status_code != 200:
        raise Exception(f'获得认证代码失败：{resp}')
    if resp.get('status') != 0:
        raise Exception(f'获得认证代码失败：{resp["msg"]}')
    return resp['data']['code']


def get_cred(grant):
    ensure_device_id()
    resp = http_client.post(cred_code_url, json={
        'code': grant,
        'kind': 1
    }, headers=header_login).json()
    if resp['code'] != 0:
        raise Exception(f'获得cred失败：{resp["message"]}')
    return resp['data']


def refresh_token():
    headers = get_sign_header(refresh_token_url, 'get', None, http_local.header)
    resp = http_client.get(refresh_token_url, headers=headers).json()
    if resp.get('code') != 0:
        raise Exception(f'刷新token失败:{resp["message"]}')
    http_local.token = resp['data']['token']


def get_binding_list():
    v = []
    resp = http_client.get(binding_url, headers=get_sign_header(binding_url, 'get', None, http_local.header)).json()

    if resp['code'] != 0:
        logging.error(f"请求角色列表出现问题：{resp['message']}")
        if resp.get('message') == '用户未登录':
            logging.error(f'用户登录可能失效了，请重新运行此程序！')
            # 核心不删除任何凭据文件，由入口层提示用户重新登录/更新 Token
            http_local.login_expired = True
            return []
    for i in resp['data']['list']:
        # 也许有些游戏没有签到功能？
        if i.get('appCode') not in ('arknights', 'endfield'):
            continue
        for j in i.get('bindingList'):
            j['appCode'] = i['appCode']
        v.extend(i['bindingList'])
    return v


def _is_already_signed(message) -> bool:
    """
    森空岛对「今天已经签过了」也返回非 0 的 code（message 为「请勿重复签到！」），
    这不是失败：手动触发时与定时任务撞在同一天、或定时任务多跑一次都会遇到。
    只有这种情况按成功/已签到处理，其它错误照常算失败。
    """
    if not message:
        return False
    return any(k in message for k in ('重复签到', '已签到', '已经签到'))


def sign_for_arknights(data: dict):
    # 返回 (是否成功, 消息列表)
    body = {
        'gameId': data.get('gameId'),
        'uid': data.get('uid')
    }
    url = sign_url_mapping['arknights']
    headers = get_sign_header(url, 'post', body, http_local.header)
    resp = http_client.post(url, headers=headers, json=body).json()
    game_name = data.get('gameName')
    channel = data.get("channelName")
    nickname = data.get('nickName') or ''
    if resp.get('code') != 0:
        reason = resp.get('message') or ''
        if _is_already_signed(reason):
            return True, [f'[{game_name}]角色{nickname}({channel})今日已签到（{reason}），跳过']
        return False, [f'[{game_name}]角色{nickname}({channel})签到失败了！原因：{reason}']
    result = ''
    awards = resp['data']['awards']
    for j in awards:
        res = j['resource']
        result += f'{res["name"]}×{j.get("count") or 1}'
    return True, [f'[{game_name}]角色{nickname}({channel})签到成功，获得了{result}']


def sign_for_endfield(data: dict):
    # 返回 (是否成功, 消息列表)
    roles: list[dict] = data.get('roles') or []
    game_name = data.get('gameName')
    channel = data.get("channelName")
    result = []
    all_success = True
    if not roles:
        # 没有绑定终末地角色属于跳过，不算签到失败
        return True, [f'[{game_name}]没有绑定角色，跳过签到']
    for i in roles:
        nickname = i.get('nickname') or ''
        resp = do_sign_for_endfield(i)
        j = resp.json()
        if j['code'] != 0:
            reason = j.get('message') or ''
            if _is_already_signed(reason):
                result.append(f'[{game_name}]角色{nickname}({channel})今日已签到（{reason}），跳过')
            else:
                all_success = False
                result.append(f'[{game_name}]角色{nickname}({channel})签到失败了！原因:{reason}')
        else:
            awards_result = []
            result_data: dict = j['data']
            result_info_map: dict = result_data['resourceInfoMap']
            for a in result_data['awardIds']:
                award_id = a['id']
                awards = result_info_map[award_id]
                award_name = awards['name']
                award_count = awards['count']
                awards_result.append(f'{award_name}×{award_count}')

            result.append(f'[{game_name}]角色{nickname}({channel})签到成功，获得了:{",".join(awards_result)}')
    return all_success, result


def do_sign_for_endfield(role: dict):
    url = sign_url_mapping['endfield']
    headers = get_sign_header(url, 'post', None, http_local.header)
    headers.update({
        'Content-Type': 'application/json',
        # FIXME b服不知道是不是这样
        # gameid_roleid_serverid
        'sk-game-role': f'3_{role["roleId"]}_{role["serverId"]}',
        'referer': 'https://game.skland.com/',
        'origin': 'https://game.skland.com/'
    })
    return http_client.post(url, headers=headers)


def do_sign(cred_resp):
    http_local.token = cred_resp['token']
    http_local.header = header.copy()
    http_local.header['cred'] = cred_resp['cred']
    characters = get_binding_list()
    success = True
    logs_out = []  # 用于 Server酱³ 的汇总文本
    for i in characters:
        app_code = i['appCode']
        try:
            if app_code == 'arknights':
                ok, msg = sign_for_arknights(i)
            elif app_code == 'endfield':
                ok, msg = sign_for_endfield(i)
            else:
                continue
        except Exception as ex:
            ok = False
            msg = [f'[{app_code}]签到时发生异常：{str(ex)}']
            logging.error(msg[0], exc_info=ex)
        # 任一角色失败都把整体标记为失败，让 Actions 正确报红
        if not ok:
            success = False
        logging.info(msg)
        logs_out.extend(msg)

    return success, logs_out


def save(token):
    with open(token_save_name, 'w') as f:
        f.write(token)
    logging.info(
        f'您的鹰角网络通行证保存在{token_save_name}, 打开这个可以把它复制到云函数服务器上执行!\n双击添加账号即可再次添加账号')


def read(path):
    if not os.path.exists(token_save_name):
        return []
    v = []
    with open(path, 'r', encoding='utf-8') as f:
        for i in f.readlines():
            i = i.strip()
            i and i not in v and v.append(i)
    return v


def _tokens_from_env():
    raw = os.environ.get('TOKEN')
    if not raw or not raw.strip():
        return []
    v = []
    for i in raw.split(','):
        i = i.strip()
        if i:
            token = parse_user_token(i)
            if token and token not in v:
                v.append(token)
    logging.info(f'从环境变量中读取到{len(v)}个token...')
    return v


def read_from_env():
    """从环境变量 TOKEN（英文逗号分隔）读取账号 token。"""
    return _tokens_from_env()


def resolve_tokens(allow_interactive=False):
    """非交互地解析本次运行要使用的 token：环境变量优先，其次 TOKEN.txt。

    仅当 allow_interactive=True 且两者都没有时，才进入旧的命令行交互登录。
    该函数不在导入期调用，不主动发起网络请求。
    """
    tokens = _tokens_from_env()
    if tokens:
        return tokens
    tokens = read(token_save_name)
    if tokens:
        return tokens
    if allow_interactive:
        token = input_for_token()
        if token:
            save(token)
            return [token]
    return []


def init_token():
    """兼容旧 CLI 流程；内部调用时才读取 SKYLAND_TYPE 环境变量。"""
    current_type = os.environ.get('SKYLAND_TYPE')
    if (os.environ.get('TOKEN') or '').strip():
        logging.info('使用环境变量里面的token')
        # 对于github action,不需要存储token,因为token在环境变量里
        return read_from_env()
    tokens = []
    tokens.extend(read(token_save_name))
    add_account = current_type == 'add_account'
    if add_account:
        logging.info('！！！您启用了添加账号模式，将不会签到！！！')
    if len(tokens) == 0 or add_account:
        tokens.append(input_for_token())
        save('\n'.join(tokens))
    return [] if add_account else tokens


def input_for_token():
    print("请输入你需要做什么：")
    print("1.使用用户名密码登录（非常推荐）")
    print("2.使用手机验证码登录（非常推荐，但可能因为人机验证失败）")
    print("3.手动输入鹰角网络通行证账号登录")
    mode = input('请输入（1，2，3）：')
    if mode == '' or mode == '1':
        token = login_by_password()
    elif mode == '2':
        token = login_by_code()
    elif mode == '3':
        token = login_by_token()
    else:
        raise ValueError(f'无效的登录方式选择：{mode!r}')
    return token


def run_tokens(tokens, community_config=None, event_sink=None, should_stop=None):
    """对给定 token 列表执行签到 + 社区任务，返回 (success, all_logs)。

    不读取交互输入、不删除任何凭据文件、不调用 exit()；
    Actions（main.py）与桌面端共用该入口。
    event_sink / should_stop 为桌面端可选能力，默认 None 时行为与旧版一致。
    """
    success = True
    all_logs = []  # 汇总所有账号/角色的输出

    def _emit(kind, **payload):
        if event_sink is None:
            return
        try:
            event_sink(kind, payload)
        except Exception:
            pass

    def _failure_message(lines, sign_success, community_success, community_lines):
        if sign_success and community_success:
            return ''
        candidates = []
        if not sign_success:
            candidates.extend(lines)
        if not community_success:
            candidates.extend(community_lines)
        for line in candidates:
            text = str(line)
            if any(key in text for key in ('失败', '异常', '错误', '未登录', '失效')):
                return text[:300]
        return '存在失败项，请查看日志'

    parsed_tokens = []
    for raw in tokens or []:
        token = parse_user_token(raw)
        if token and token not in parsed_tokens:
            parsed_tokens.append(token)

    if not parsed_tokens:
        err = '未找到可用的账号 Token，未执行签到'
        logging.error(err)
        return False, [err]

    total = len(parsed_tokens)
    for index, token in enumerate(parsed_tokens):
        if should_stop is not None:
            try:
                stop_now = bool(should_stop())
            except Exception:
                stop_now = False
            if stop_now:
                success = False
                message = '已按用户请求停止后续账号'
                logging.info(message)
                for remain in range(index, total):
                    _emit('stage', index=remain, stage='stopped', message=message)
                    _emit('account_done', index=remain, status='skipped', message=message)
                break
        _emit('account_start', index=index)
        _emit('stage', index=index, stage='login', message='正在校验账号并登录')
        account_ok = True
        account_message = ''
        logs_out = []
        community_logs = []
        community_ok = True
        try:
            cred_resp = get_cred_by_token(token)
            _emit('stage', index=index, stage='sign', message='正在执行游戏签到')
            sign_success, logs_out = do_sign(cred_resp)
            all_logs.extend(logs_out)
            if not sign_success:
                success = False
                account_ok = False

            # 社区任务（《明日方舟：终末地》版区检票 + 浏览/点赞/分享/评论）
            _emit('stage', index=index, stage='community', message='正在执行社区任务')
            try:
                import community
                community_ok, community_logs = community.run(cred_resp, config=community_config)
            except Exception as ex:
                community_ok = False
                community_logs = [f'[社区任务]执行异常：{ex}']
                logging.error(community_logs[0], exc_info=ex)
            for line in community_logs:
                logging.info(line)
            all_logs.extend(community_logs)
            if not community_ok:
                success = False
                account_ok = False
            account_message = _failure_message(logs_out, sign_success, community_ok, community_logs)
        except Exception as ex:
            err = f'签到失败，原因：{str(ex)}'
            logging.error(err, exc_info=ex)
            all_logs.append(err)
            success = False
            account_ok = False
            account_message = err[:300]
        _emit('account_done', index=index,
              status='success' if account_ok else 'failed',
              message=account_message)
    if success:
        logging.info("签到完成！")
    else:
        logging.warning("签到结束，但存在失败项，请查看上方日志或推送内容")
    return success, all_logs


def start():
    """兼容旧入口：读取/交互获取 token 后执行签到（不用于桌面端）。"""
    token = init_token()
    if not token:
        return True, []
    return run_tokens(token)
