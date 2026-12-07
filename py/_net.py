# -*- coding: utf-8 -*-
"""共享 keep-alive 连接池（各源 _get 用，容错优先）

背景：各源原来是裸 requests.get()，每次调用都新建 TCP(+TLS) 连接。
一部剧的「分类 → 详情 → 播放」要对着同一个域名反复握手。
实测 38/40 个源域名支持 keep-alive，第二次请求直接复用连接可省
中位 **814ms**（因为多数站 TLS 握手就要 1~3s）。

四条硬约束（先保正确，再谈快）：
1. **进程级共享一个 Session**，不是线程局部 —— 壳可能每次回调换一个线程，
   线程局部的池子根本复不上；urllib3 的连接池与 requests 的 cookie jar
   本身都是线程安全的，且本模块从不改 Session 级 headers（每次请求各带
   自己的 headers），因此跨线程共享是安全的。
2. 失败语义与原 requests.get 完全一致 —— 超时/拒连/DNS/SSL 直接抛出，
   **绝不重试**（重试会把死线路耗时翻倍）；只有"复用了一条已被对端静默
   关闭的空闲连接"这种假失败才用同一个 Session 再发一次
   （urllib3 在抛 ProtocolError 时已把坏连接从池里踢掉，重发必走新连接）。
3. 封装自身出任何问题都降级回 requests.get/post，不新增失败点。
4. 绝不 close() 共享 Session —— 多线程下关掉别人正在用的连接会造新故障；
   坏连接由 urllib3 自己淘汰。

用法：
    try:
        import _net
    except Exception:
        _net = requests
    ...
    r = _net.get(url, headers=h, timeout=10, verify=False)
"""

import threading

import requests

_POOL_CONN = 8     # 池内保留的 host 数
_POOL_MAX = 16     # 单 host 最大连接数
_TIMEOUTS = (requests.exceptions.Timeout,)   # ConnectTimeout / ReadTimeout 都算

try:
    from http.client import RemoteDisconnected
except Exception:                                    # pragma: no cover
    RemoteDisconnected = ()

_lock = threading.Lock()
_sess = None
_stats = {'new': 0, 'reuse': 0, 'stale': 0, 'fallback': 0}


def _new_session():
    s = requests.Session()
    try:
        from requests.adapters import HTTPAdapter
        ad = HTTPAdapter(pool_connections=_POOL_CONN, pool_maxsize=_POOL_MAX,
                         max_retries=0, pool_block=False)
        s.mount('http://', ad)
        s.mount('https://', ad)
    except Exception:
        pass
    return s


def session():
    """取进程共享 Session（没有就建一个）。多线程并发安全。"""
    global _sess
    s = _sess
    if s is not None:
        _stats['reuse'] += 1
        return s
    with _lock:
        if _sess is None:
            _sess = _new_session()
            _stats['new'] += 1
        return _sess


def _stale(err):
    """只认「复用的空闲连接已被对端关闭」。超时/DNS/拒连/SSL 一律不算。"""
    if isinstance(err, _TIMEOUTS):
        return False
    if RemoteDisconnected and isinstance(err, RemoteDisconnected):
        return True
    msg = '%s: %s' % (type(err).__name__, err)
    if 'RemoteDisconnected' in msg:
        return True
    # urllib3 的 ProtocolError('Connection aborted.', RemoteDisconnected(...))
    if 'Connection aborted' in msg:
        return True
    return False


def _call(method, url, *a, **kw):
    try:
        s = session()
        fn = getattr(s, method)
    except Exception:
        _stats['fallback'] += 1
        return getattr(requests, method)(url, *a, **kw)
    try:
        return fn(url, *a, **kw)
    except Exception as e:
        if not _stale(e):
            raise
        _stats['stale'] += 1
        # 坏连接已被 urllib3 从池中剔除, 同会话重发一次即可走新连接
        try:
            return getattr(session(), method)(url, *a, **kw)
        except Exception:
            raise e


def get(url, *a, **kw):
    return _call('get', url, *a, **kw)


def post(url, *a, **kw):
    return _call('post', url, *a, **kw)


def head(url, *a, **kw):
    return _call('head', url, *a, **kw)


def request(method, url, *a, **kw):
    return _call(str(method).lower(), url, *a, **kw)


def close():
    """释放共享连接（仅供压测/自检脚本调用；源里不要调）。"""
    global _sess
    with _lock:
        s, _sess = _sess, None
    if s is not None:
        try:
            s.close()
        except Exception:
            pass


def stats():
    return dict(_stats)
