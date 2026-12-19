"""共享 HTTP 请求封装：统一超时；桌面端默认直连，或按配置的本机代理端口转发。"""

import re
import threading
from urllib import request as urllib_request

import requests

DEFAULT_TIMEOUT = (5, 30)
PROXY_HOST = '127.0.0.1'
PROXY_PORT_ERROR = '代理端口应为 1–65535 的整数；留空表示直连'
_PORT_RE = re.compile(r'^[0-9]{1,5}$')

_lock = threading.Lock()
# mode: default（未配置，保持 requests 默认行为，供 Actions/共享核心使用）
#       direct（桌面端未填端口：直连并忽略系统/环境代理）
#       proxy（桌面端填写端口：仅经本机 127.0.0.1:<port> 转发）
_config = {'mode': 'default', 'proxy_port': ''}
_local = threading.local()


def normalize_proxy_port(value) -> str:
    """校验并规范化代理端口：空值返回 ''；有效端口返回十进制字符串。"""
    if value is None:
        return ''
    if isinstance(value, bool):
        raise ValueError(PROXY_PORT_ERROR)
    if isinstance(value, int):
        text = str(value)
    elif isinstance(value, str):
        text = value.strip()
    else:
        raise ValueError(PROXY_PORT_ERROR)
    if not text:
        return ''
    if not _PORT_RE.match(text):
        raise ValueError(PROXY_PORT_ERROR)
    port = int(text)
    if port < 1 or port > 65535:
        raise ValueError(PROXY_PORT_ERROR)
    return str(port)


def configure(proxy_port=None) -> None:
    """桌面端调用：留空/None 为直连；填写端口则仅经本机该端口代理转发。"""
    port = normalize_proxy_port(proxy_port)
    with _lock:
        _config['mode'] = 'proxy' if port else 'direct'
        _config['proxy_port'] = port


def reset() -> None:
    """恢复未配置状态（requests 默认行为），主要供测试隔离使用。"""
    with _lock:
        _config['mode'] = 'default'
        _config['proxy_port'] = ''


def _current():
    with _lock:
        return _config['mode'], _config['proxy_port']


def _apply_mode(session: requests.Session, mode: str, port: str) -> None:
    if mode == 'default':
        return
    # 桌面端两种模式都忽略系统代理与 HTTP_PROXY/HTTPS_PROXY 环境变量
    session.trust_env = False
    if mode == 'proxy':
        proxy = f'http://{PROXY_HOST}:{port}'
        session.proxies.update({'http': proxy, 'https': proxy})


def _session_for(mode: str, port: str) -> requests.Session:
    sessions = getattr(_local, 'sessions', None)
    if sessions is None:
        sessions = {}
        _local.sessions = sessions
    key = (mode, port)
    session = sessions.get(key)
    if session is None:
        session = requests.Session()
        _apply_mode(session, mode, port)
        sessions[key] = session
    return session


def new_session() -> requests.Session:
    """新建会话：按当前桌面网络配置决定直连或本机代理；未配置时保持 requests 默认行为。"""
    mode, port = _current()
    session = requests.Session()
    _apply_mode(session, mode, port)
    return session


def request(method: str, url: str, **kwargs):
    kwargs.setdefault('timeout', DEFAULT_TIMEOUT)
    mode, port = _current()
    if mode == 'default':
        # 保持 requests.get/post 动态调用，兼容 CLI 对 requests 的调试包装
        verb = method.lower()
        if verb == 'get':
            return requests.get(url, **kwargs)
        if verb == 'post':
            return requests.post(url, **kwargs)
        return requests.request(method.upper(), url, **kwargs)
    return _session_for(mode, port).request(method.upper(), url, **kwargs)


def get(url: str, **kwargs):
    return request('get', url, **kwargs)


def post(url: str, **kwargs):
    return request('post', url, **kwargs)


def proxy_info() -> dict:
    """返回当前网络模式与代理检测结果（系统代理只暴露协议名，不暴露地址或凭据）。"""
    mode, port = _current()
    try:
        raw = urllib_request.getproxies() or {}
    except Exception:
        raw = {}
    proxies = sorted({
        str(key).lower()
        for key, value in raw.items()
        if str(key).lower() in ('http', 'https') and value
    })
    detected = bool(proxies)
    return {
        'mode': mode,
        'direct': mode == 'direct',
        'proxyEnabled': mode == 'proxy',
        'proxyPort': port,
        'proxyDetected': detected,
        'proxyActive': mode == 'proxy',
        'proxies': proxies,
    }


def network_summary() -> str:
    info = proxy_info()
    if info['proxyEnabled']:
        return f'经本机代理 127.0.0.1:{info["proxyPort"]} 转发（忽略系统/环境代理）'
    if info['direct']:
        if info['proxyDetected']:
            return '直连（已忽略系统/环境代理）'
        return '直连（未填写代理端口）'
    if info['proxyDetected']:
        return f'遵循系统/环境代理（检测到 {"/".join(info["proxies"])}）'
    return '遵循系统/环境代理（未检测到代理）'
