#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
TVBox Python Spider - 红果短剧 
老醋花生米修复版(🥜)

★ 2026-10-24 重做分类栏为「新剧 / 榜单 / 分类」三大分类 (红果APP 内容 API, 逆自 hongguo_lsy 参考实现),
  参考官网 hongguoduanju.com 的 /分类(体裁频道+题材选择器) 与 /榜单(4个热度榜) 结构制作:
  新剧(new)  = landpage sort=online_time  最新上架(分类栏首位, 也是 app 落地页)
  榜单(rank) = landpage sort=hot_score    短剧热度榜; 可筛榜单类型(热度总榜/真人剧榜/漫剧榜/AI剧榜); 卡片带名次+热度值
  分类(fenlei)= landpage + 筛选           体裁(真人剧/漫剧/AI剧) + 题材/设定/背景/排序/受众/时间(值=名称, 查询时解析实时id); 默认排序=最新上架(避开与榜单总榜的重合), 用户可在「排序」手动选最高热度
  · landpage 必须 _core_sixgod 签名 (游客态返空), 节点 sinfonlineb;
    列表项 series_id 与既有 /detail + CENC 播放链路完全兼容 (详情/播放不变)。
  · 三个确定性排序(收藏/热度/最新)深页翻页零重复且两两不重合; 默认推荐流(不传sort)翻页坏, 不用。
  · 筛选面板 cate_ id 会轮换(过期id筛选返0) -> 筛选值下发名称, 查询时用新鲜面板解析。
  · 旧的 /category 频道/主题浏览 (self.channels/topics/_fetch_rank_list 等 SSR) 曾降级为诊断卡死代码。
★ 2026-11-09 优化(架构参考: hongguoTV-PC backend/vendor/hongguo.cjs + HGTV 1.3.5.1):
  官网 SSR(_ROUTER_DATA / /rank/hot-*-drama) 与六神签名、设备身份完全解耦, 是独立于 App API
  的第二通道。新增 _hg_ssr_cards 在 landpage 无数据时接管 首页/新剧/榜单/分类, 并复用了
  的第三通道(2026-11-11): 指南 §12.3 的 6 条短剧 feed 接口(video_detail / video_playback /
  series_detail_page / mget_tag_info / get_aigc_init_data / comment list), 只在详情、播放、
  筛选面板、AI 剧列表、简介全部落空时启用; _HG_API_ENABLED=False 即整体关闭。
  _fetch_rank_list(新增 full_route 支持完整路由名) 等既有 SSR 能力; 带 60s 短缓存、去重、分页收敛。
  ★ 未改动任何签名算法/设备身份逻辑; 兜底失败仍回落到原有断点卡。
★ 2026-11-11 连接超时优化 (实测: 详情 16s->2~4s, 播放首字节 15.9s->1.6~2.5s):
  ① 显季搜索 _hg_search_api_v2 原来每次调用都新建 requests.Session 并 GET 一次官网首页
     拿 ttwid —— 一部多季剧要问 6~7 个关键词, 详情页因此发了 11 次首页 GET(其中 1 次
     10.2s)。改为进程内单例会话(keep-alive+ttwid 复用 15 分钟) + 查询结果缓存
     (命中 0 请求; 空结果只缓存 45s) + 单次超时 20s->8s。
  ② _hg_seasons 原来用 `with ThreadPoolExecutor`, 退出时 wait=True 会**等所有在途搜索**,
     即便已按 budget 跳出也会被拖住 -> 改手动 shutdown(wait=False, cancel_futures=True)。
  ③ App 签名通道熔断: multi_video_model 空 200(上游静默丢弃)时旧逻辑轮换 3 台设备 +
     _serve 整轮重试, 首字节 15s+。改为空 200 立刻跳出、连续 2 次即熔断 120s,
     熔断期只做 1 轮快速确认(~0.9s)后交给官网 DASH 通道; 有数据立即解除。
  ④ 页面抓取加总预算: _fetch / _fetch_urllib 单 URL 14s 封顶(原 2×12s=24s),
     _fetch_router 三传输合计 20s 封顶(原最坏 42s)。
★ 2026-11-11 详情主通道换为 App 签名 video_detail/v1 (详情 1.92s -> 0.18s):
  ① GET /novel/player/video_detail/v1/?series_id=<剧集ID> (注意: 只认 series_id,
     传 vid/book_id 一律回 "invalid param") -> code=0, gzip 6.7KB, 一次给全量分集
     (实测 80 集), 0.15~0.19s; 官网 SSR /detail 需 0.58~1.65s。
  ② 详情不再依赖官网 SSR: SSR 默认**完全不取**(_HG_DETAIL_SSR_RELATED=False),
     只在 video_detail 失败时同步兜底(再不行才用旧的 series_detail_page 启发式)。
     代价是详情页的「猜你喜欢」列表不再出现(SSR 的 videoList, 属可选装饰)。
  ③ 集数/备注用服务端权威值: episode_cnt + episode_right_text(如「全80集」),
     不再靠 SSR 的 seriesDetail(它对部分剧缺失, 缺了整部剧就退化成启发式解析)。
  ④ **精确锁集**: 每集带 disable_play, 第一个不可播的集序直接写成剧级免费窗口
     (_hg_note_series_window), playerContent 纯内存秒判, 不必"点一次吃 403 才学到";
     备注同步标出「第N集起需App」。站点若放开, disable_play 变 False, 标记自动消失。
  ⑤ 标签/角标改取服务端真值: secondary_infos(data_type=3) + video_tag_info.text,
     SSR 的 tags 常年为空。详情结果带 3 分钟缓存(_HG_VD_TTL)。
  ★ 未改动签名算法、设备身份、播放(CENC/DASH)链路。
"""
from __future__ import annotations
import base64
import binascii
import bisect
import concurrent.futures
import hashlib
import json
import lzma
import os
import random
import re
import struct
import sys
import tempfile
import threading
import time
from collections import deque
from uuid import uuid4
import uuid
from collections.abc import Mapping
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Any
import http.client
import http.cookiejar
import ssl
import gzip
import zlib
import urllib.error
import urllib.parse
import urllib.request
from urllib.parse import parse_qs, quote, urlencode, urlparse

try:
    import requests
except Exception:
    requests = None

try:
    if '..' not in sys.path:
        sys.path.append('..')
    from base.spider import Spider as _BaseSpider
except Exception:
    class _BaseSpider(object):
        def init(self, extend=''):
            pass

        def getName(self):
            return ''

        def _xreq(self, url, headers=None, data=None, method='GET', timeout=15, verify=False):
            import ssl as _ssl
            import urllib.request as _ur
            import urllib.error as _ue
            import urllib.parse as _up
            _ua = ('Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 '
                   '(KHTML, like Gecko) Chrome/126.0.0.0 Safari/537.36')
            _hd = {'User-Agent': _ua}
            if headers:
                _hd.update(headers)
            if isinstance(data, (dict, list, tuple)):
                data = _up.urlencode(data).encode('utf-8')
            _req = _ur.Request(url, data=data if data is not None else None,
                               headers=_hd, method=method)
            try:
                _ctx = _ssl.create_default_context()
                _ctx.check_hostname = False
                _ctx.verify_mode = _ssl.CERT_NONE
            except Exception:
                _ctx = None
            try:
                _r = _ur.urlopen(_req, timeout=timeout, context=_ctx)
            except _ue.HTTPError as _e:
                _r = _e
            class _Resp:
                pass
            o = _Resp()
            o.status_code = getattr(_r, 'code', 0)
            o.headers = dict(getattr(_r, 'headers', {}) or {})
            o.url = getattr(_r, 'url', url)
            o.content = _r.read() if hasattr(_r, 'read') else b''
            try:
                o.text = o.content.decode('utf-8', 'replace')
            except Exception:
                o.text = ''
            def _json():
                import json as _j
                return _j.loads(o.text)
            o.json = _json
            return o

        def fetch(self, url, headers=None, timeout=15, data=None, method=None, verify=False, **kw):
            return self._xreq(url, headers=headers, data=data,
                              method=method or ('POST' if data is not None else 'GET'),
                              timeout=timeout, verify=verify)

        def get(self, url, headers=None, timeout=15, verify=False, **kw):
            return self._xreq(url, headers=headers, timeout=timeout, method='GET', verify=verify)

        def post(self, url, headers=None, timeout=15, data=None, verify=False, **kw):
            return self._xreq(url, headers=headers, data=data, timeout=timeout, method='POST', verify=verify)

        def log(self, *a, **k):
            try:
                print(*a)
            except Exception:
                pass

        def getCache(self, key, value=None, ttl=0):
            return None

        def setCache(self, key, value, ttl=0):
            pass

        def clearCache(self, key=''):
            pass

        def gbk(self, url, headers=None):
            r = self._xreq(url, headers=headers)
            try:
                r.text = r.content.decode('gbk', 'replace')
            except Exception:
                pass
            return r

        def html(self, url, headers=None):
            return self._xreq(url, headers=headers)

        def homeContent(self, filter):
            return {}

        def homeVideoContent(self):
            return {}

        def categoryContent(self, tid, pg, filter, extend):
            return {}

        def detailContent(self, ids):
            return {}

        def searchContent(self, key, quick, pg='1'):
            return {}

        def playerContent(self, flag, id, vipFlags):
            return {}

        def localProxy(self, param):
            return {}

        def isVideoFormat(self, url):
            return False

        def manualVideoCheck(self):
            return False

        def destroy(self):
            pass
try:
    from cryptography.hazmat.primitives import hashes
    from cryptography.hazmat.primitives.ciphers import Cipher, algorithms, modes
except ImportError:
    hashes = None
    Cipher = algorithms = modes = None
try:
    from Crypto.Cipher import AES as CryptoAES
except ImportError:
    CryptoAES = None
# FongMi/TVBox 的 Chaquopy 环境未必带 cryptography，多数壳只带 pycryptodome。
# 统一入口，避免调用点直接依赖某一个库。
if Cipher is not None:
    AES_BACKEND = "cryptography"
elif CryptoAES is not None:
    AES_BACKEND = "pycryptodome"
else:
    AES_BACKEND = "none"

class _PureAES128:
    """纯 Python AES-128，供无 pycryptodome/cryptography 的壳使用。"""

    _S = (
        99,124,119,123,242,107,111,197,48,1,103,43,254,215,171,118,202,130,201,125,250,89,71,240,
        173,212,162,175,156,164,114,192,183,253,147,38,54,63,247,204,52,165,229,241,113,216,49,21,
        4,199,35,195,24,150,5,154,7,18,128,226,235,39,178,117,9,131,44,26,27,110,90,160,82,59,214,
        179,41,227,47,132,83,209,0,237,32,252,177,91,106,203,190,57,74,76,88,207,208,239,170,251,67,
        77,51,133,69,249,2,127,80,60,159,168,81,163,64,143,146,157,56,245,188,182,218,33,16,255,243,
        210,205,12,19,236,95,151,68,23,196,167,126,61,100,93,25,115,96,129,79,220,34,42,144,136,70,
        238,184,20,222,94,11,219,224,50,58,10,73,6,36,92,194,211,172,98,145,149,228,121,231,200,55,
        109,141,213,78,169,108,86,244,234,101,122,174,8,186,120,37,46,28,166,180,198,232,221,116,31,
        75,189,139,138,112,62,181,102,72,3,246,14,97,53,87,185,134,193,29,158,225,248,152,17,105,
        217,142,148,155,30,135,233,206,85,40,223,140,161,137,13,191,230,66,104,65,153,45,15,176,84,
        187,22
    )
    _RCON = (0x00,0x01,0x02,0x04,0x08,0x10,0x20,0x40,0x80,0x1B,0x36)

    def __init__(self, key: bytes):
        if len(key) != 16:
            raise ValueError("AES-128 only")
        self._rk = self._expand(key)

    def _expand(self, key: bytes):
        s = self._S
        w = list(key)
        for i in range(4, 44):
            t0, t1, t2, t3 = w[-4], w[-3], w[-2], w[-1]
            if i % 4 == 0:
                t0, t1, t2, t3 = s[t1], s[t2], s[t3], s[t0]
                t0 ^= self._RCON[i // 4]
            base = (i - 4) * 4
            w.extend((w[base] ^ t0, w[base + 1] ^ t1, w[base + 2] ^ t2, w[base + 3] ^ t3))
        return w

    @staticmethod
    def _xtime(a: int) -> int:
        return ((a << 1) ^ 0x1B) & 0xFF if (a & 0x80) else ((a << 1) & 0xFF)

    def encrypt_block(self, block: bytes) -> bytes:
        s = list(block)
        rk = self._rk
        for i in range(16):
            s[i] ^= rk[i]
        for rnd in range(1, 10):
            s = [self._S[b] for b in s]
            s = [s[0], s[5], s[10], s[15], s[4], s[9], s[14], s[3],
                 s[8], s[13], s[2], s[7], s[12], s[1], s[6], s[11]]
            for c in range(4):
                i = c * 4
                a, b, c0, d = s[i], s[i + 1], s[i + 2], s[i + 3]
                t = a ^ b ^ c0 ^ d
                u = a
                a ^= t ^ self._xtime(a ^ b)
                b ^= t ^ self._xtime(b ^ c0)
                c0 ^= t ^ self._xtime(c0 ^ d)
                d ^= t ^ self._xtime(d ^ u)
                s[i], s[i + 1], s[i + 2], s[i + 3] = a, b, c0, d
            off = rnd * 16
            for i in range(16):
                s[i] ^= rk[off + i]
        s = [self._S[b] for b in s]
        s = [s[0], s[5], s[10], s[15], s[4], s[9], s[14], s[3],
             s[8], s[13], s[2], s[7], s[12], s[1], s[6], s[11]]
        for i in range(16):
            s[i] ^= rk[160 + i]
        return bytes(s)

    def decrypt_block(self, block: bytes) -> bytes:
        def mul(a, b):
            p = 0
            for _ in range(8):
                if b & 1:
                    p ^= a
                hi = a & 0x80
                a = (a << 1) & 0xFF
                if hi:
                    a ^= 0x1B
                b >>= 1
            return p

        s = list(block)
        rk = self._rk
        for i in range(16):
            s[i] ^= rk[160 + i]
        for rnd in range(9, 0, -1):
            s = [s[0], s[13], s[10], s[7], s[4], s[1], s[14], s[11],
                 s[8], s[5], s[2], s[15], s[12], s[9], s[6], s[3]]
            s = [self._SI[b] for b in s]
            off = rnd * 16
            for i in range(16):
                s[i] ^= rk[off + i]
            for c in range(4):
                i = c * 4
                a, b, c0, d = s[i], s[i + 1], s[i + 2], s[i + 3]
                s[i] = mul(a, 0x0E) ^ mul(b, 0x0B) ^ mul(c0, 0x0D) ^ mul(d, 0x09)
                s[i + 1] = mul(a, 0x09) ^ mul(b, 0x0E) ^ mul(c0, 0x0B) ^ mul(d, 0x0D)
                s[i + 2] = mul(a, 0x0D) ^ mul(b, 0x09) ^ mul(c0, 0x0E) ^ mul(d, 0x0B)
                s[i + 3] = mul(a, 0x0B) ^ mul(b, 0x0D) ^ mul(c0, 0x09) ^ mul(d, 0x0E)
        s = [s[0], s[13], s[10], s[7], s[4], s[1], s[14], s[11],
             s[8], s[5], s[2], s[15], s[12], s[9], s[6], s[3]]
        s = [self._SI[b] for b in s]
        for i in range(16):
            s[i] ^= rk[i]
        return bytes(s)

_PureAES128._SI = tuple({v: i for i, v in enumerate(_PureAES128._S)}[i] for i in range(256))

# ---- 纯 Python AES-CTR 加速: 32 位 T 表(与 _PureAES128.encrypt_block 逐字节等价) ----
# 作用: 纯 Python 环境下 CTR 从 ~230KB/s 提到 ~700KB/s。DASH 供流时首屏要连续解密
# 多个 750KB 分片, 太慢会让播放器的探针只读到首分片 -> 把时长判成 5 秒。
def _aes_xtime(a: int) -> int:
    return ((a << 1) ^ 0x1B) & 0xFF if (a & 0x80) else ((a << 1) & 0xFF)
def _aes_ror(word: int, bits: int) -> int:
    return ((word >> bits) | ((word << (32 - bits)) & 0xFFFFFFFF)) & 0xFFFFFFFF
_AE0 = tuple(((_aes_xtime(s) << 24) | (s << 16) | (s << 8) | (_aes_xtime(s) ^ s)) & 0xFFFFFFFF
             for s in _PureAES128._S)
_AE1 = tuple(_aes_ror(x, 8) for x in _AE0)
_AE2 = tuple(_aes_ror(x, 8) for x in _AE1)
_AE3 = tuple(_aes_ror(x, 8) for x in _AE2)

def _aes_round_keys(key: bytes) -> list:
    """把 _PureAES128 的字节轮密钥转成 44 个 32 位字。"""
    rk = _PureAES128(key)._rk
    return [((rk[4 * i] << 24) | (rk[4 * i + 1] << 16) | (rk[4 * i + 2] << 8) | rk[4 * i + 3])
            for i in range(44)]

# CENC 的每个子样本都是独立的一次 CTR 调用(约 8KB/次), 每次都重排密钥会白白吃掉
# 一半以上性能 —— 这里按密钥缓存展开好的轮密钥(整集只有 1~2 个密钥)。
_AES_KEY_CACHE: dict = {}

def _aes_plan(key: bytes) -> tuple:
    plan = _AES_KEY_CACHE.get(key)
    if plan is None:
        rk = _aes_round_keys(key)
        plan = (rk, tuple((rk[4 * i], rk[4 * i + 1], rk[4 * i + 2], rk[4 * i + 3])
                          for i in range(1, 10)), rk[0], rk[1], rk[2], rk[3],
                rk[40], rk[41], rk[42], rk[43])
        if len(_AES_KEY_CACHE) > 8:
            _AES_KEY_CACHE.clear()
        _AES_KEY_CACHE[key] = plan
    return plan

def _pure_ctr_decrypt(key: bytes, counter: bytes, data: bytes) -> bytes:
    if not data:
        return b""
    if len(counter) < 16:
        counter = counter.ljust(16, b"\0")
    else:
        counter = counter[:16]
    _rk, rounds, r0, r1, r2, r3, k40, k41, k42, k43 = _aes_plan(key)
    ctr = int.from_bytes(counter, "big")
    n = len(data)
    te0, te1, te2, te3, sb = _AE0, _AE1, _AE2, _AE3, _PureAES128._S
    keystream = bytearray(((n + 15) // 16) * 16)
    o = 0
    for _ in range((n + 15) // 16):
        s0 = (ctr >> 96) ^ r0
        s1 = ((ctr >> 64) & 0xFFFFFFFF) ^ r1
        s2 = ((ctr >> 32) & 0xFFFFFFFF) ^ r2
        s3 = (ctr & 0xFFFFFFFF) ^ r3
        ctr = (ctr + 1) & 0xFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFF
        for a0, a1, a2, a3 in rounds:
            t0 = te0[s0 >> 24] ^ te1[(s1 >> 16) & 0xFF] ^ te2[(s2 >> 8) & 0xFF] ^ te3[s3 & 0xFF] ^ a0
            t1 = te0[s1 >> 24] ^ te1[(s2 >> 16) & 0xFF] ^ te2[(s3 >> 8) & 0xFF] ^ te3[s0 & 0xFF] ^ a1
            t2 = te0[s2 >> 24] ^ te1[(s3 >> 16) & 0xFF] ^ te2[(s0 >> 8) & 0xFF] ^ te3[s1 & 0xFF] ^ a2
            t3 = te0[s3 >> 24] ^ te1[(s0 >> 16) & 0xFF] ^ te2[(s1 >> 8) & 0xFF] ^ te3[s2 & 0xFF] ^ a3
            s0, s1, s2, s3 = t0, t1, t2, t3
        t0 = ((te2[s0 >> 24] & 0xFF000000) | (te3[(s1 >> 16) & 0xFF] & 0x00FF0000)
              | (te0[(s2 >> 8) & 0xFF] & 0x0000FF00) | (te1[s3 & 0xFF] & 0x000000FF)) ^ k40
        t1 = ((te2[s1 >> 24] & 0xFF000000) | (te3[(s2 >> 16) & 0xFF] & 0x00FF0000)
              | (te0[(s3 >> 8) & 0xFF] & 0x0000FF00) | (te1[s0 & 0xFF] & 0x000000FF)) ^ k41
        t2 = ((te2[s2 >> 24] & 0xFF000000) | (te3[(s3 >> 16) & 0xFF] & 0x00FF0000)
              | (te0[(s0 >> 8) & 0xFF] & 0x0000FF00) | (te1[s1 & 0xFF] & 0x000000FF)) ^ k42
        t3 = ((te2[s3 >> 24] & 0xFF000000) | (te3[(s0 >> 16) & 0xFF] & 0x00FF0000)
              | (te0[(s1 >> 8) & 0xFF] & 0x0000FF00) | (te1[s2 & 0xFF] & 0x000000FF)) ^ k43
        keystream[o:o + 4] = t0.to_bytes(4, "big")
        keystream[o + 4:o + 8] = t1.to_bytes(4, "big")
        keystream[o + 8:o + 12] = t2.to_bytes(4, "big")
        keystream[o + 12:o + 16] = t3.to_bytes(4, "big")
        o += 16
    # 大整数异或走 C 层, 省掉逐字节循环(比原来快 ~3 倍)
    return (int.from_bytes(data, "big")
            ^ int.from_bytes(bytes(keystream[:n]), "big")).to_bytes(n, "big")

def _pure_cbc_decrypt(key: bytes, iv: bytes, data: bytes) -> bytes:
    if not data:
        return b""
    if len(data) % 16:
        data = data[: len(data) - (len(data) % 16)]
    aes = _PureAES128(key)
    prev = (iv[:16] if len(iv) >= 16 else iv).ljust(16, b"\0")
    out = bytearray()
    for i in range(0, len(data), 16):
        block = data[i:i + 16]
        dec = aes.decrypt_block(block)
        out.extend(d ^ p for d, p in zip(dec, prev))
        prev = block
    return bytes(out)

def _aes_ctr_decrypt(key: bytes, counter: bytes, data: bytes) -> bytes:
    if not data:
        return b""
    if AES_BACKEND == "cryptography":
        decryptor = Cipher(algorithms.AES(key), modes.CTR(counter)).decryptor()
        return decryptor.update(data) + decryptor.finalize()
    if AES_BACKEND == "pycryptodome":
        cipher = CryptoAES.new(
            key, CryptoAES.MODE_CTR, nonce=b"", initial_value=counter
        )
        return cipher.decrypt(data)
    return _pure_ctr_decrypt(key, counter, data)

def _aes_cbc_decrypt(key: bytes, iv: bytes, data: bytes) -> bytes:
    if not data:
        return b""
    if AES_BACKEND == "cryptography":
        decryptor = Cipher(algorithms.AES(key), modes.CBC(iv)).decryptor()
        return decryptor.update(data) + decryptor.finalize()
    if AES_BACKEND == "pycryptodome":
        return CryptoAES.new(key, CryptoAES.MODE_CBC, iv).decrypt(data)
    return _pure_cbc_decrypt(key, iv, data)
SITE = "https://hongguoduanju.com"
EPISODE_PREFIX = "hg-episode-v1:"
# ★ 2026-10-28 播放链路换代: 新 play-info 需要「剧集ID(series_id)+分集ID(item_id)」配套,
#   旧 v1 token 只带分集ID -> 新增 v2 token 携带剧集ID。v1 仍可解析(剧集ID为空, 播放会失败)。
EPISODE_PREFIX_2 = "hg-episode-v2:"
# 红果每集视频模型按清晰度返回多条独立线路（360/480/540/720/1080），
# 每条带 main_url + backup_url 双 CDN 与独立加密材料。这里把清晰度作为
# TVBox 多线路暴露；内封音/视轨在解密 _rewrite_moov 时天然全部保留。
_HG_QUALITY_LINES = (
    # ★ 2026-10-31: App 通道实测只有 1080p 可用 ——
    #   1080p = bytevc1(hvc1/HEVC, 真 H.265), 720/540/480/360 = bytevc2(字节自研, 标准
    #   播放器解不了, moov 里连 avcC/hvcC 配置盒都没有)。故只保留 1080p 一条线路。
    ("1080", "1080p"),
)
_QUALITY_LINE_NAME_TO_Q = {
    # 现线路名(2026-10-24 改名): 1080p / 720p / 540p / 480p / 360p
    "1080p": "1080", "720p": "720", "540p": "540", "480p": "480", "360p": "360",
    # 兼容: 纯数字 + 旧中文名(壳若缓存旧名仍可解析)
    "超清": "1080", "高清": "720", "标准": "540",
    "流畅": "480", "极速": "360", "1080": "1080", "720": "720",
    "540": "540", "480": "480", "360": "360",
}

def _split_episode_token(token: str) -> tuple[str, str, str, str]:
    """解析选集 token, 返回 (清晰度, 剧集ID, 分集ID, 下一集分集ID)。
    兼容三种形态:
      v2: '<集号>$hg-episode-v2:<q>:<sid>:<vid>[:<next>]'  —— 携带剧集ID(play-info 必需)
      v1: '<集号>$hg-episode-v1:<q>:<vid>[:<next>]'         —— 旧格式, 剧集ID 为空
      旧: '<vid>'
    壳多数传整个选集条目 '集号$token', 先剥掉集号前缀。"""
    body = str(token or "")
    if "$" in body:  # 壳传整个选集条目 '集号$token': 剥掉集号前缀
        body = body.rsplit("$", 1)[1]
    if body.startswith(EPISODE_PREFIX_2):
        parts = body[len(EPISODE_PREFIX_2):].split(":")
        q = parts[0] if parts else ""
        sid = parts[1] if len(parts) >= 2 else ""
        vid = parts[2] if len(parts) >= 3 else ""
        nxt = parts[3] if len(parts) >= 4 else ""
        if not q.isdigit():
            q = "720"
        if not vid:  # 容错: 少给一段时把 sid 当 vid
            vid, sid = sid, ""
        if nxt and not nxt.isdigit():
            nxt = ""
        return q, sid, vid, nxt
    if body.startswith(EPISODE_PREFIX):
        body = body[len(EPISODE_PREFIX):]
    parts = body.split(":")
    if len(parts) >= 2 and parts[0].isdigit():
        nxt = parts[2] if len(parts) >= 3 else ""
        if nxt and not nxt.isdigit():
            nxt = ""
        return parts[0], "", parts[1], nxt
    return "720", "", (parts[0] if parts else ""), ""

# 官网搜索 SSR 固定约 10 条且几乎不认 page；用多关键词轮换实现“翻页”

# ---- 本机解密缓存 + 自动清理 ----
_HG_CACHE_DIR = None
_HG_CACHE_MAX_FILES = 8          # 最多保留集数
_HG_CACHE_MAX_BYTES = 400 * 1024 * 1024  # 总容量约 400MB
_HG_CACHE_MAX_AGE = 6 * 3600     # 超过 6 小时自动删

_HG_CACHE_DIR_TS = [0.0]
_HG_CACHE_NEG: dict = {}


def _hg_cache_dir() -> str:
    global _HG_CACHE_DIR
    # ★ 2026-11-19 真机实测(指南附录二 #19): 原来每次调用都 `os.path.isdir()` 一次。
    #   缓存目录多半落在 /sdcard/Android/data/... 或 /sdcard/Download, Android 上
    #   走 FUSE 层, 单次 stat 要 **0.3~0.5s** —— 真机埋点 `SERVE pre dt=0.54`,
    #   整整半秒花在「查本地缓存文件在不在」上, 直接拖慢起播。
    #   现在命中缓存值后 60 秒内直接返回(不再 stat); 目录真被系统清掉时,
    #   后续 isfile(path) 会失败并按「无缓存」处理, 行为不变。
    if _HG_CACHE_DIR and (time.time() - _HG_CACHE_DIR_TS[0]) < 60.0:
        return _HG_CACHE_DIR
    if _HG_CACHE_DIR and os.path.isdir(_HG_CACHE_DIR):
        _HG_CACHE_DIR_TS[0] = time.time()
        return _HG_CACHE_DIR
    candidates = []
    # 优先 App 可写缓存目录（OK影视 / FongMi 常见路径）
    for root in (
        "/data/user/0/com.fongmi.android.oktv/cache",
        "/data/data/com.fongmi.android.oktv/cache",
        "/data/user/0/com.fongmi.android.tv/cache",
        "/data/data/com.fongmi.android.tv/cache",
        "/sdcard/Android/data/com.fongmi.android.oktv/cache",
        "/sdcard/Android/data/com.fongmi.android.tv/cache",
        "/sdcard/Download",
    ):
        candidates.append(os.path.join(root, "hg_cenc_cache"))
    try:
        candidates.append(os.path.join(tempfile.gettempdir(), "hg_cenc_cache"))
    except Exception:
        pass
    try:
        candidates.append(os.path.join(os.getcwd(), "hg_cenc_cache"))
    except Exception:
        pass
    for path in candidates:
        try:
            os.makedirs(path, exist_ok=True)
            test = os.path.join(path, ".w")
            with open(test, "wb") as fh:
                fh.write(b"1")
            os.remove(test)
            _HG_CACHE_DIR = path
            return path
        except Exception:
            continue
    _HG_CACHE_DIR = tempfile.mkdtemp(prefix="hg_cenc_")
    return _HG_CACHE_DIR

def _hg_cache_path(vid: str, quality: str) -> str:
    safe = re.sub(r"[^0-9A-Za-z_-]", "", str(vid))[:40]
    q = re.sub(r"[^0-9A-Za-z]", "", str(quality or "q"))[:8]
    if q in ("360", "360p"):
        # 2026-10-24: 公开直链变10秒预览片, 旧 *_360.mp4 只可能是预览缓存(或旧版整集),
        # 已无代码引用 -> 换名 360v2 隔离; 旧文件由 _hg_cache_cleanup 当遗留清除。
        q = "360v2"
    return os.path.join(_hg_cache_dir(), "%s_%s.mp4" % (safe, q))

# ============================================================================
# ★ 2026-11-19 新增: 每剧「上次真正播出的那一集」记录 —— 供详情页精准预热
# ----------------------------------------------------------------------------
# 起因(真机实测): 详情页预热原来固定预热当季第 1 集, 但壳会按自己的
#   「继续播放」记忆挑集(真机实测点的是第 3 集 / 第 7 集), 预热一直扑空
#   -> 用户那一路仍要现签名, 起播 3~4s 不动。
#   策略(用户要求): **首次进入预热当季第 1 集; 有历史记录就只预热那一集**。
#
# 记录点选在 `_serve`(真正开始供流) 而不是 `playerContent`:
#   壳打开多季剧会为**每条线路的第一集**各调一次 playerContent(拿地址但不播),
#   在那里记录会被线路遍历覆盖成别人的集。而 `_serve` 只有播放器真连上来取流
#   才会走, 是「用户真的在看这一集」的唯一可靠信号。
#
# 落盘策略与 `_hg_sd` 同款: 内存立即生效, 后台线程节流批量写
#   (sdcard FUSE 单次 stat/open 0.1~0.3s, 绝不能在供流线程里同步写)。
#   文件放缓存目录, 后缀 .json —— `_hg_cache_list` 只收 *.mp4, 不会被当缓存清掉。
# ============================================================================
_HG_LAST_EP: dict = {}                 # series_id -> {"vid": str, "t": float}
_HG_LAST_EP_LOADED = [False]
_HG_LAST_EP_LOCK = threading.Lock()
_HG_LAST_EP_DIRTY = [False]
_HG_LAST_EP_TH: list = [None]
_HG_LAST_EP_TTL = 45 * 86400.0         # 记录有效期: 45 天没碰过就当新剧
_HG_LAST_EP_MAX = 300                  # 最多记多少部剧


def _hg_last_ep_file() -> str:
    try:
        return os.path.join(_hg_cache_dir(), "last_ep.json")
    except Exception:
        try:
            return os.path.join(tempfile.gettempdir(), "hg_last_ep.json")
        except Exception:
            return ""


def _hg_last_ep_load() -> None:
    """惰性加载一次(只读一次盘, 之后纯内存)。"""
    if _HG_LAST_EP_LOADED[0]:
        return
    _HG_LAST_EP_LOADED[0] = True
    path = _hg_last_ep_file()
    if not path:
        return
    try:
        with open(path, "r", encoding="utf-8") as fp:
            data = json.load(fp)
        if not isinstance(data, dict):
            return
        now = time.time()
        for key, val in list(data.items())[:_HG_LAST_EP_MAX * 2]:
            if not isinstance(val, dict):
                continue
            vid = str(val.get("vid") or "")
            try:
                ts = float(val.get("t") or 0)
            except Exception:
                ts = 0.0
            if vid.isdigit() and (now - ts) < _HG_LAST_EP_TTL:
                _HG_LAST_EP[str(key)] = {"vid": vid, "t": ts}
    except Exception:
        pass


def _hg_last_ep_write() -> None:
    """把内存表落盘(后台线程调用; 失败静默, 下次再试)。"""
    _HG_LAST_EP_DIRTY[0] = False
    path = _hg_last_ep_file()
    if not path:
        return
    try:
        with _HG_LAST_EP_LOCK:
            snap = dict(_HG_LAST_EP)
        if len(snap) > _HG_LAST_EP_MAX:
            keep = sorted(snap.items(), key=lambda kv: kv[1].get("t") or 0, reverse=True)
            snap = dict(keep[:_HG_LAST_EP_MAX])
            with _HG_LAST_EP_LOCK:
                _HG_LAST_EP.clear()
                _HG_LAST_EP.update(snap)
        tmp = "%s.%d.tmp" % (path, threading.get_ident())
        with open(tmp, "w", encoding="utf-8") as fp:
            json.dump(snap, fp, ensure_ascii=False)
        os.replace(tmp, path)
    except Exception:
        pass


def _hg_last_ep_loop() -> None:
    while True:
        try:
            time.sleep(2.0)
            if _HG_LAST_EP_DIRTY[0]:
                _hg_last_ep_write()
        except Exception:
            pass


def _hg_last_ep_put(series_id: str, video_id: str) -> None:
    """记录「这部剧本季上次真正播出的一集」。供流线程调用, 必须瞬时返回。"""
    sid = str(series_id or "").strip()
    vid = str(video_id or "").strip()
    if not sid.isdigit() or not vid.isdigit():
        return
    try:
        _hg_last_ep_load()
    except Exception:
        pass
    changed = True
    with _HG_LAST_EP_LOCK:
        old = _HG_LAST_EP.get(sid) or {}
        if str(old.get("vid") or "") == vid:
            # 同一集反复取流(播放器会连发多个 Range): 只刷时间不重复落盘
            changed = False
        _HG_LAST_EP[sid] = {"vid": vid, "t": time.time()}
    if not changed:
        return
    _HG_LAST_EP_DIRTY[0] = True
    try:
        if _HG_LAST_EP_TH[0] is None or not _HG_LAST_EP_TH[0].is_alive():
            _HG_LAST_EP_TH[0] = threading.Thread(target=_hg_last_ep_loop,
                                                 name="hg-last-ep", daemon=True)
            _HG_LAST_EP_TH[0].start()
    except Exception:
        pass


def _hg_last_ep_get(series_id: str) -> str:
    """取「这部剧本季上次播出的一集」, 无记录/已过期返回空串。"""
    sid = str(series_id or "").strip()
    if not sid.isdigit():
        return ""
    try:
        _hg_last_ep_load()
    except Exception:
        pass
    with _HG_LAST_EP_LOCK:
        row = dict(_HG_LAST_EP.get(sid) or {})
    vid = str(row.get("vid") or "")
    try:
        if vid.isdigit() and (time.time() - float(row.get("t") or 0)) < _HG_LAST_EP_TTL:
            return vid
    except Exception:
        pass
    return ""


def _hg_cache_remove(path: str) -> None:
    """删缓存主文件时连带删除 sidecar 标记与临时文件(防孤儿 .ok 堆积)。"""
    for suffix in ("", ".ok", ".tmp"):
        try:
            os.remove(path + suffix)
        except Exception:
            pass


# ★ 正在被读取供流的缓存文件。播放中缓存若被清理删掉, 正在进行的响应会读一半就没了
#   —— 声明 N 字节只给了一部分, 播放器判流结束 -> 播放完成 -> 壳自动续播下一集。
#   (桌面旧版没有本地缓存这条路, 所以桌面版不存在该跳集成因。)
_HG_CACHE_BUSY: set = set()
_HG_CACHE_BUSY_LOCK = threading.Lock()


def _hg_cache_protect(path: str) -> None:
    try:
        with _HG_CACHE_BUSY_LOCK:
            _HG_CACHE_BUSY.add(os.path.abspath(path))
    except Exception:
        pass


def _hg_cache_unprotect(path: str) -> None:
    try:
        with _HG_CACHE_BUSY_LOCK:
            _HG_CACHE_BUSY.discard(os.path.abspath(path))
    except Exception:
        pass


def _hg_cache_protected(path: str) -> bool:
    """该文件此刻是否正在被使用(正在供流读取 / 就是当前播放的那一集)。
    清理时必须跳过, 否则会删掉正在播放的缓存 -> 读到一半 -> 短交付 -> 跳下一集。"""
    try:
        ap = os.path.abspath(path)
    except Exception:
        return False
    try:
        with _HG_CACHE_BUSY_LOCK:
            if ap in _HG_CACHE_BUSY:
                return True
    except Exception:
        pass
    try:
        vid = str(_STREAM_STATE.get("last_vid") or "")
        if vid:
            safe = re.sub(r"[^0-9A-Za-z_-]", "", vid)[:40]
            if safe and os.path.basename(ap).startswith(safe + "_"):
                return True
    except Exception:
        pass
    return False

def _hg_cache_sweep_orphans() -> None:
    """清孤儿 sidecar 标记(主文件已不存在) / 残留临时文件 / 写探测文件。"""
    try:
        root = _hg_cache_dir()
        names = os.listdir(root)
        have = set(names)
        for name in names:
            drop = name.endswith(".tmp") or name == ".w"
            if not drop and name.endswith(".ok") and name[:-3] not in have:
                drop = True
            if drop:
                try:
                    os.remove(os.path.join(root, name))
                except Exception:
                    pass
    except Exception:
        pass

def _hg_cache_mark_path(vid: str, quality: str) -> str:
    return _hg_cache_path(vid, quality) + ".ok"

def _hg_cache_mark(vid: str, quality: str, total: int, secs) -> None:
    """写 sidecar 标记: 该缓存文件已通过全片验证(原子替换)。"""
    path = _hg_cache_mark_path(vid, quality)
    tmp = "%s.%d.tmp" % (path, threading.get_ident())
    try:
        payload = json.dumps({"total": int(total), "secs": secs, "ts": time.time()})
        with open(tmp, "w", encoding="utf-8") as fh:
            fh.write(payload)
        os.replace(tmp, path)
    except Exception:
        try:
            if os.path.exists(tmp):
                os.remove(tmp)
        except Exception:
            pass

def _hg_cache_mark_read(vid: str, quality: str) -> dict | None:
    try:
        with open(_hg_cache_mark_path(vid, quality), "r", encoding="utf-8") as fh:
            data = json.load(fh)
        return data if isinstance(data, dict) else None
    except Exception:
        return None

def _hg_cache_verify_head(head: bytes, size: int) -> tuple[bool, float | None]:
    """校验 mp4 头部是否为可播全片: ftyp 开头 + moov 齐全 + mvhd 时长达标。
    时长解析失败时退体积判据(与 _public_360_full 一致); moov 超出探测范围判不完整。"""
    if not head or len(head) < 64:
        return False, None
    boxes = _toplevel_boxes(head)
    if not boxes or boxes[0][2] not in (b"ftyp", b"moov", b"free", b"skip", b"wide"):
        return False, None
    moov = None
    for offset, box_size, fourcc in boxes:
        if fourcc == b"moov":
            if offset + box_size > len(head):
                return False, None  # moov 超出探测范围, 保守判不完整
            moov = head[offset : offset + box_size]
            break
    if not moov:
        return False, None
    secs = _moov_duration(moov)
    if secs is not None:
        return secs >= _HG_PREVIEW_MAX_SECONDS, secs
    return size >= _HG_PREVIEW_MIN_BYTES, None

def _hg_cache_verify_bytes(data: bytes) -> tuple[bool, float | None]:
    return _hg_cache_verify_head(bytes(data[:_HG_CACHE_VERIFY_HEAD]), len(data))

def _hg_cache_verify_file(path: str) -> tuple[bool, float | None, int]:
    try:
        size = os.path.getsize(path)
        with open(path, "rb") as fh:
            head = fh.read(_HG_CACHE_VERIFY_HEAD)
    except Exception:
        return False, None, 0
    ok, secs = _hg_cache_verify_head(head, size)
    if ok:
        # 时长/体积对得上也要再看一眼编码: 纯音轨 / bytevc2 的片源秒开只会「只有声音」
        ok = _hg_head_playable(head, size)
    return ok, secs, size

def _hg_cache_list() -> list:
    root = _hg_cache_dir()
    files = []
    try:
        now = time.time()
        for name in os.listdir(root):
            if not name.endswith(".mp4"):
                continue
            fp = os.path.join(root, name)
            if not os.path.isfile(fp):
                continue
            try:
                st = os.stat(fp)
            except Exception:
                continue
            files.append({"path": fp, "size": st.st_size, "mtime": st.st_mtime, "age": now - st.st_mtime})
    except Exception:
        return []
    files.sort(key=lambda x: x["mtime"])  # 旧 -> 新
    return files

def _hg_cache_cleanup(force: bool = False) -> None:
    """按时间 + 数量 + 体积自动清理本机缓存(连带 sidecar 标记)。"""
    try:
        files = _hg_cache_list()
        # 0) 遗留 *_360.mp4 (2026-10-24 改名前缓存: 只可能是10秒预览片, 已无代码引用)
        keep = []
        for item in files:
            if item["path"].endswith("_360.mp4") and not _hg_cache_protected(item["path"]):
                _hg_cache_remove(item["path"])
            else:
                keep.append(item)
        files = keep
        if not files and not force:
            _hg_cache_sweep_orphans()
            return
        # 1) 过期删除(正在播放/供流的缓存跳过: 删了会让当前响应读一半 -> 跳下一集)
        remain = []
        for item in files:
            if item["age"] > _HG_CACHE_MAX_AGE or item["size"] <= 0:
                if _hg_cache_protected(item["path"]):
                    remain.append(item)
                    continue
                _hg_cache_remove(item["path"])
            else:
                remain.append(item)
        # 2) 超量删除最旧(同样跳过正在使用的)
        total = sum(x["size"] for x in remain)
        while remain and (len(remain) > _HG_CACHE_MAX_FILES or total > _HG_CACHE_MAX_BYTES):
            idx = -1
            for i, it in enumerate(remain):
                if not _hg_cache_protected(it["path"]):
                    idx = i
                    break
            if idx < 0:
                break  # 剩下的全在用, 宁可超限也不能删
            old = remain.pop(idx)
            _hg_cache_remove(old["path"])
            total -= old["size"]
        # 3) 清理孤儿标记 / 残留 tmp
        _hg_cache_sweep_orphans()
    except Exception:
        pass

def _hg_cache_clear_all() -> None:
    try:
        root = _hg_cache_dir()
        for name in os.listdir(root):
            fp = os.path.join(root, name)
            try:
                if os.path.isfile(fp):
                    os.remove(fp)
            except Exception:
                pass
    except Exception:
        pass

def _hg_cache_get(vid: str, quality: str) -> bytes | None:
    _hg_cache_cleanup(False)
    # 与秒开同一判据: 必须是通过验证的完整全片(无标记遗留件现场自愈/删毒)
    if not _hg_cache_file_complete(vid, quality):
        return None
    path = _hg_cache_path(vid, quality)
    try:
        if os.path.isfile(path) and os.path.getsize(path) > 64:
            # 读时刷新 mtime，避免刚播又被当过期删
            try:
                os.utime(path, None)
            except Exception:
                pass
            with open(path, "rb") as fh:
                return fh.read()
    except Exception:
        return None
    return None

def _hg_cache_put(vid: str, quality: str, data: bytes) -> None:
    if not data or len(data) < 64:
        return
    # 只缓存验证为全片的内容: 预览片/坏片一旦进缓存就会被秒开或整集返回
    ok, secs = _hg_cache_verify_bytes(data)
    if not ok:
        return
    path = _hg_cache_path(vid, quality)
    tmp = "%s.%d.tmp" % (path, threading.get_ident())
    try:
        _hg_cache_cleanup(False)
        with open(tmp, "wb") as fh:
            fh.write(data)
        os.replace(tmp, path)
        _hg_cache_mark(vid, quality, len(data), secs)
        _hg_cache_cleanup(False)
    except Exception:
        try:
            if os.path.exists(path + ".tmp"):
                os.remove(path + ".tmp")
        except Exception:
            pass

_HG_CACHE_AV: dict = {}


def _hg_head_playable(head: bytes, total: int) -> bool:
    """从文件头判定这份 MP4 能不能**出画面**(有视轨 + 视轨编码可解)。

    只在 moov **完整**落在已读区间内时才敢下否定结论 —— 否则宁可放行,
    绝不能因为「没读全」把一份好缓存误删。
    """
    try:
        if len(head) < 64 or head[4:8] != b"ftyp":
            return True
        # 按 box size 步进定位 moov(不能用 _find_box 逐字节扫, 1MB 头会拖慢秒开)
        found = _dfind(head, b"moov", 0)
        if not found:
            return True
        moov_off, moov_size = found
        if moov_off + moov_size > len(head):
            return True
        moov = head[moov_off:moov_off + moov_size]
        if not _moov_has_video_track(moov):
            return False
        fourcc = _hg_moov_fourcc(moov)
        return (not fourcc) or (fourcc in _DECODABLE_ENTRIES)
    except Exception:
        return True


def _hg_cache_playable(path: str) -> bool:
    """缓存文件是否**能出画面**(有视轨 + 视轨编码可解)。

    有旧版本遗留的 bytevc2 缓存(当年直接把私有编码解密落盘), 这类文件秒开会重演
    「只有声音没画面」, 所以秒开前先验一次编码; 验不过由调用方删掉重新按新策略取流。
    判定结果按 (路径, mtime, 大小) 记忆, 同一份缓存上多次 Range 请求只读一次。
    """
    try:
        st = os.stat(path)
        key = (path, int(st.st_mtime), int(st.st_size))
    except Exception:
        return True
    hit = _HG_CACHE_AV.get(key)
    if hit is not None:
        return hit
    ok = True
    try:
        with open(path, "rb") as fh:
            head = fh.read(1024 * 1024)
        ok = _hg_head_playable(head, st.st_size)
    except Exception:
        ok = True
    if len(_HG_CACHE_AV) > 64:
        _HG_CACHE_AV.clear()
    _HG_CACHE_AV[key] = ok
    return ok


def _hg_cache_file_complete(vid: str, quality: str) -> bool:
    """本地是否已有该集该清晰度**验证为全片**的缓存(供切集秒开)。
    判定: ① sidecar 标记存在且文件大小与标记一致(未损坏未过期);
    ② 无标记的遗留件现场验证 mvhd 时长/体积——通过则补标记自愈,
    不通过(预览片/坏片/截断)直接删除, 绝不把非全片当完整缓存秒开。"""
    _ckey = "%s|%s" % (vid, quality)
    try:
        _neg = _HG_CACHE_NEG.get(_ckey)
        if _neg is not None and (time.time() - _neg) < 300.0:
            return False
    except Exception:
        pass
    try:
        path = _hg_cache_path(vid, quality)
        if not os.path.isfile(path):
            # ★ 2026-11-19: 负缓存 —— 已确认没有本地缓存的集, 5 分钟内不再 stat
            #   (sdcard stat 在真机上很贵, 见 _hg_cache_dir 处的实测数据)。
            try:
                _HG_CACHE_NEG[_ckey] = time.time()
            except Exception:
                pass
            return False
        try:
            _HG_CACHE_NEG.pop(_ckey, None)
        except Exception:
            pass
        size = os.path.getsize(path)
        if size <= 64:
            return False
        mark = _hg_cache_mark_read(vid, quality)
        if mark is not None:
            if mark.get("total") != size:
                # 文件被截断/改动 -> 损坏: 删掉重回流(防秒开半集)
                _hg_cache_remove(path)
                return False
            if time.time() - float(mark.get("ts") or 0) > _HG_CACHE_MAX_AGE:
                return False
            return True
        # 无标记(旧版遗留): 现场验证, 自愈补标记 / 删毒缓存
        ok, secs, _sz = _hg_cache_verify_file(path)
        if ok:
            _hg_cache_mark(vid, quality, size, secs)
            return True
        _hg_cache_remove(path)
        return False
    except Exception:
        return False

def _hg_last_serve_ago() -> float:
    """距最近一次给播放器供流的秒数(从未供流返回一个很大的值)。"""
    try:
        last = float(_STREAM_STATE.get("last_serve") or 0.0)
    except Exception:
        return 1e9
    return (time.time() - last) if last else 1e9


def _hg_is_playing(vid: str, window: float = 120.0) -> bool:
    """该集是否正在被播放(最近 window 秒内供流过它)。
    已在播的集不需要预缓存: 它本身就是边下边播, 再开一路下载只会抢播放带宽。"""
    try:
        if str(_STREAM_STATE.get("last_vid") or "") != str(vid or ""):
            return False
        return _hg_last_serve_ago() < window
    except Exception:
        return False


def _hg_serving() -> int:
    """当前正在给播放器供流的请求数(>0 表示此刻带宽正在被播放占用)。"""
    try:
        with _STREAM_LOCK:
            return int(_STREAM_STATE.get("serving") or 0)
    except Exception:
        return 0


def _hg_note_read_fail() -> None:
    """记录一次「播放流读取失败」——说明带宽正在打架, 预缓存需要真正让位。"""
    try:
        with _STREAM_LOCK:
            _STREAM_STATE["read_fail"] = time.time()
    except Exception:
        pass


def _hg_recent_read_fail(window: float = 10.0) -> bool:
    try:
        with _STREAM_LOCK:
            last = float(_STREAM_STATE.get("read_fail") or 0.0)
    except Exception:
        return False
    return bool(last) and (time.time() - last) < window


def _hg_yield_to_playback() -> None:
    """预缓存下载过程中给正在进行的播放让出带宽。
    ★ 关键(修复播放时 0-10KB/S): 只要此刻有播放供流(serving>0), 就大幅让位,
      让后台下一集下载最多只占一小部分带宽, 绝不让它挤占正在看的这条流。
      仅当播放读取失败时才进入更深的阻塞让位; 其余时间做轻微让位。
      (秒切下一集由「预热会话 handoff」保证, 不依赖预缓存全速下载, 故可放心压预缓存。)"""
    if _hg_serving() > 0:
        # 正在播放: 每块下载之间让出较长时隙, 把带宽主要留给播放
        if _HG_PRECACHE_YIELD_SERVING > 0:
            time.sleep(_HG_PRECACHE_YIELD_SERVING)
        return
    if _hg_recent_read_fail():
        waited = 0.0
        while waited < _HG_PRECACHE_BLOCK_WAIT and _hg_serving() > 0:
            time.sleep(_HG_PRECACHE_YIELD_SLEEP)
            waited += _HG_PRECACHE_YIELD_SLEEP
        return
    if _HG_PRECACHE_YIELD_IDLE > 0:
        time.sleep(_HG_PRECACHE_YIELD_IDLE)


def _hg_precache_backoff_before_start() -> None:
    """预缓存线程启动前短暂让位, 避开刚开始播放时的带宽高峰。"""
    waited = 0.0
    while waited < _HG_PRECACHE_YIELD_MAXWAIT and \
            _hg_last_serve_ago() < _HG_PRECACHE_YIELD_WINDOW:
        time.sleep(0.25)
        waited += 0.25


def _hg_cache_stream_put(vid: str, quality: str, session, cancel_key: str = "") -> None:
    """把整个 session(已解密/明文)按 Range 流式写盘为**已验证全片**的缓存:
    先写线程唯一 .tmp -> 校验写入字节数 == session.total -> 校验 mvhd 时长/体积
    -> 原子替换 + 写 sidecar 标记。任何一步不达标都 raise(预缓存走重试),
    绝不留下非全片缓存被切集秒开。
    cancel_key 非空时每写一块检查一次"被切集抢占"标记: 用户已切到本集 -> 立即中止,
    半成品 .tmp 删除, 把带宽让给播放(这是切集卡顿的主要来源之一)。"""
    if getattr(session, "total", 0) <= 0:
        return
    path = _hg_cache_path(vid, quality)
    tmp = "%s.%d.tmp" % (path, threading.get_ident())
    try:
        _hg_cache_cleanup(False)
        written = 0
        with open(tmp, "wb") as fh:
            for block in session.iter_range(0, session.total - 1):
                if cancel_key and cancel_key in _HG_PRECACHE_CANCEL:
                    raise HongguoPluginError("预缓存被切集抢占, 中止下载")
                fh.write(block)
                written += len(block)
                _hg_yield_to_playback()  # 给正在播放的流让出带宽
        if written != session.total:
            raise HongguoPluginError(
                "预缓存写入不完整 %d/%d" % (written, session.total))
        ok, secs, size = _hg_cache_verify_file(tmp)
        if not ok:
            raise HongguoPluginError("预缓存内容非全片(时长/体积不符)")
        os.replace(tmp, path)
        try:
            os.utime(path, None)
        except Exception:
            pass
        _hg_cache_mark(vid, quality, size, secs)
        _hg_cache_cleanup(False)
    except Exception:
        try:
            if os.path.exists(tmp):
                os.remove(tmp)
        except Exception:
            pass
        raise

def _aes_is_fast() -> bool:
    return AES_BACKEND in ("cryptography", "pycryptodome")
def _http_get_bytes(url: str, headers: dict | None = None, timeout: int = 60) -> bytes:
    h = dict(headers or {})
    r = _gget(url, headers=h, timeout=timeout)
    r.raise_for_status()
    return r.content

def _probe_content_length(url: str, headers: dict | None = None, timeout: int = 30) -> int:
    h = dict(headers or {})
    try:
        r = _ghead(url, headers=h, timeout=timeout, allow_redirects=True)
        if r.status_code < 400:
            cl = r.headers.get("Content-Length") or r.headers.get("content-length")
            if cl and str(cl).isdigit():
                return int(cl)
    except Exception:
        pass
    try:
        hh = dict(h)
        hh["Range"] = "bytes=0-0"
        r = _gget(url, headers=hh, timeout=timeout)
        cr = r.headers.get("Content-Range") or r.headers.get("content-range") or ""
        # bytes 0-0/12345
        if "/" in cr:
            total = cr.split("/")[-1].strip()
            if total.isdigit():
                return int(total)
        cl = r.headers.get("Content-Length") or "0"
        if str(cl).isdigit() and int(cl) > 1:
            return int(cl)
    except Exception:
        pass
    return 0

def _download_range(url: str, start: int, end: int, headers: dict | None, timeout: int) -> tuple[int, bytes]:
    h = dict(headers or {})
    h["Range"] = "bytes=%d-%d" % (start, end)
    last_err = None
    for attempt in range(3):
        try:
            r = _gget(url, headers=h, timeout=timeout)
            if r.status_code not in (200, 206):
                raise RuntimeError("range http %s" % r.status_code)
            data = r.content
            if not data:
                raise RuntimeError("empty range body")
            return start, data
        except Exception as err:
            last_err = err
            try:
                time.sleep(0.25 * (attempt + 1))
            except Exception:
                pass
    raise RuntimeError("range %s-%s failed: %s" % (start, end, last_err))

def _multi_download(url: str, headers: dict | None = None, timeout: int = 90, workers: int = 4) -> bytes:
    """多分片并行下载，失败则回退整文件单线程。"""
    headers = dict(headers or {})
    total = _probe_content_length(url, headers, timeout=min(30, timeout))
    # 太小或未知长度：直接整下
    if total <= 0 or total < 2 * 1024 * 1024:
        return _http_get_bytes(url, headers, timeout=timeout)

    # 分片大小 1~2MB，线程数限制
    workers = max(2, min(int(workers or 4), 6))
    chunk = max(1 * 1024 * 1024, min(2 * 1024 * 1024, total // workers))
    ranges = []
    start = 0
    while start < total:
        end = min(total - 1, start + chunk - 1)
        ranges.append((start, end))
        start = end + 1

    parts: dict[int, bytes] = {}
    try:
        with concurrent.futures.ThreadPoolExecutor(max_workers=workers) as pool:
            futs = [
                pool.submit(_download_range, url, s, e, headers, timeout)
                for s, e in ranges
            ]
            for fut in concurrent.futures.as_completed(futs):
                s, data = fut.result()
                parts[s] = data
    except Exception:
        # 并行失败回退
        return _http_get_bytes(url, headers, timeout=timeout)

    buf = bytearray()
    for s, e in ranges:
        piece = parts.get(s)
        if piece is None:
            return _http_get_bytes(url, headers, timeout=timeout)
        buf.extend(piece)
    if len(buf) < total * 0.95:
        # 明显不完整
        return _http_get_bytes(url, headers, timeout=timeout)
    return bytes(buf)
VIDEO_URL = "https://api5-normal-sinfonlineb.fqnovel.com/novel/player/multi_video_model/v1/"
# 2026-11-18: multi 端点真机全部 200 空体; video_model/v1 (single, 顶层 video_id)
#   是修复版实测出 19KB 真数据的现行接口, 作为取流首选通道。
VIDEO_URL_SINGLE = "https://api5-normal-sinfonlineb.fqnovel.com/novel/player/video_model/v1/"
VIDEO_URL_SINGLE_ALT = "https://api5-normal-lf.fqnovel.com/novel/player/video_model/v1/"
# ============================================================================
# ★ 2026-11-16 新增: 取流**端点候选池** + **主机池**（结构借鉴 PC 播放器链路）
# ----------------------------------------------------------------------------
# 借鉴的是「结构与状态机」, 不是身份/密钥/算法(见红果指南 §3.22 路线 C/D):
#   1) 端点优先级: player 批量接口优先 -> 普通单/多视频接口回退
#      PC 可播链路走的是 /novel/player/multi_video_model/player/v1(§3.21 实证),
#      本插件原先只有 multi_video_model/v1 单条(§3.22 能力差距矩阵同款短板)。
#      两条端点的 biz_param 形态相同(mixed_video_id_map), 故可共用同一套签名。
#   2) 主机池: 失败换主机, **成功主机优先**(成功主机会被提到队首, 下次先试它)
#   3) 主机列表来自本 APK/插件自身配置, 不含任何第三方中转地址(合规红线)
# ============================================================================
# 主机池: 同属 fqnovel 官方节点族, 与既有 VIDEO_URL 同一命名空间
# ★ 主机名必须**真实可解析**(22:56 DNS 实测: sinfonlineh/l/f 等并不存在, 会直接 URLError)
#   实测存在并可用(12 个, 取前 6 个互不相同的节点):
#     api5-normal-sinfonlineb / sinfonlinea / sinfonlinec / lf / hl / lq
#     api3-normal-sinfonlineb / sinfonlinea / sinfonlinec / lf / hl / lq
#   命名与 PC 播放器所用的 api3/api5-normal-{lq,hl,lf} 同族(§3.21)。
_HG_HOST_POOL = (
    "api5-normal-sinfonlineb.fqnovel.com",
    "api5-normal-lf.fqnovel.com",
    "api5-normal-hl.fqnovel.com",
    "api5-normal-lq.fqnovel.com",
    "api5-normal-sinfonlinea.fqnovel.com",
    "api5-normal-sinfonlinec.fqnovel.com",
)
# 端点候选池(按优先级): player 批量 -> 多视频 -> 单视频
_HG_ENDPOINT_POOL = [
    "/novel/player/multi_video_model/player/v1/",
    "/novel/player/multi_video_model/v1/",
]
# 成功主机优先表(内存态, 进程内有效)
_HG_HOST_PRIORITY: list[str] = []
# 取流决策账本(诊断用; 见 §3.22 三: 没有 ledger 就分不清门控/设备/网络/本地四类根因)
_HG_LEDGER: list[dict] = []
_HG_LEDGER_MAX = 60

# 2026-11-18 真机诊断钩子：写到 /sdcard（adb pull 可读），定位第4集卡点。
# 只追加、失败静默、上限 400 行，绝不影响主流程。
_HG_SD_DIAG = "/sdcard/tvbox/py/hg_diag.txt"
# ★ 2026-11-19 真机实测(指南附录二 #19): 诊断写盘**必须异步**。
#   原来每次 _hg_sd 都做一次 open+write+close(sdcard FUSE) **外加一次 getsize**,
#   单次实测 0.15~0.26s(同款 sdcard stat 在 _hg_cache_dir 里也吃掉 0.54s)。
#   起播关键路径上一次要写 10+ 条, 光埋点就把首字节拖慢 1.5s 以上 ——
#   也就是说「黑屏 3 秒」里有一部分是**自己造的**。
#   现在: 消息先进内存 list(微秒级), 后台线程每 0.4s 批量落盘一次;
#   200KB 上限检查也挪到 flush 里(一次而不是 N 次)。
#   App 被强杀最多丢最后 0.4s 的日志, 排障够用。
_HG_SD_BUF: list = []
_HG_SD_LOCK = threading.Lock()
_HG_SD_FLUSHER: list = [None]


def _hg_sd_flush() -> None:
    """把缓冲里的诊断行批量落盘(只 append 一次, 上限检查也只做一次)。"""
    try:
        with _HG_SD_LOCK:
            if not _HG_SD_BUF:
                return
            data = "".join(_HG_SD_BUF)
            _HG_SD_BUF.clear()
        with open(_HG_SD_DIAG, "a", encoding="utf-8") as _f:
            _f.write(data)
        try:
            import os as _os
            if _os.path.getsize(_HG_SD_DIAG) > 200000:
                with open(_HG_SD_DIAG, "r", encoding="utf-8", errors="replace") as _r:
                    _lines = _r.readlines()
                with open(_HG_SD_DIAG, "w", encoding="utf-8") as _w:
                    _w.writelines(_lines[-400:])
        except Exception:
            pass
    except Exception:
        pass


def _hg_sd_loop() -> None:
    while True:
        try:
            time.sleep(0.4)
            _hg_sd_flush()
        except Exception:
            pass


def _hg_sd(msg: str) -> None:
    try:
        import time as _t
        line = "[%s] %s\n" % (_t.strftime("%H:%M:%S"), str(msg)[:500])
        with _HG_SD_LOCK:
            _HG_SD_BUF.append(line)
            over = len(_HG_SD_BUF) >= 64
        if over:
            _hg_sd_flush()
        if _HG_SD_FLUSHER[0] is None:
            _HG_SD_FLUSHER[0] = threading.Thread(target=_hg_sd_loop, daemon=True)
            try:
                _HG_SD_FLUSHER[0].start()
            except Exception:
                _HG_SD_FLUSHER[0] = None
    except Exception:
        pass


def _hg_ledger_add(**fields) -> None:
    """落一条取流决策记录(有界)。字段: 端点/主机/设备序号/签名版本/状态/body长度/耗时。"""
    entry = {"ts": round(time.time(), 3)}
    entry.update(fields)
    _HG_LEDGER.append(entry)
    _hg_sd("LEDGER " + json.dumps(entry, ensure_ascii=False)[:400])
    if len(_HG_LEDGER) > _HG_LEDGER_MAX:
        del _HG_LEDGER[: len(_HG_LEDGER) - _HG_LEDGER_MAX]


def _hg_host_order() -> list[str]:
    """主机池排序: 成功主机优先 -> 原序(未成功过的保持配置顺序)。"""
    with _HG_DEVICE_LOCK:
        preferred = [h for h in _HG_HOST_PRIORITY if h in _HG_HOST_POOL]
    rest = [h for h in _HG_HOST_POOL if h not in preferred]
    return preferred + rest


def _hg_host_promote(host: str) -> None:
    """成功主机提到队首(下次先试它), 避免每次都从首选主机开始试错。"""
    if not host:
        return
    with _HG_DEVICE_LOCK:
        if host in _HG_HOST_PRIORITY:
            _HG_HOST_PRIORITY.remove(host)
        _HG_HOST_PRIORITY.insert(0, host)
        del _HG_HOST_PRIORITY[len(_HG_HOST_POOL):]


UA = "Mozilla/5.0 (Linux; Android 12) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/126.0 Safari/537.36"
APP_UA = "com.phoenix.read/71332 (Linux; U; Android 16; zh_CN; 25053RT47C; Build/BP2A.250605.031.A3; Cronet/TTNetVersion:04657795 2026-01-23 QuicVersion:c67e9834 2025-09-08)"
MEDIA_UA = "com.phoenix.read/71332"



_RANGE_FETCH_ATTEMPTS = 3

_RANGE_FETCH_BACKOFF_SECONDS = 0.8
class HongguoPluginError(RuntimeError):
    pass

def _text(value: Any) -> str:
    return str(value or "").strip()

def _first(*values: Any) -> str:
    for value in values:
        if isinstance(value, (list, tuple)):
            result = _first(*value)
        elif isinstance(value, Mapping):
            result = _first(
                value.get("url"),
                value.get("uri"),
                value.get("src"),
                value.get("download_url"),
                value.get("main_url"),
                value.get("backup_url"),
                value.get("backup_url_1"),
                value.get("play_addr"),
                value.get("url_list"),
            )
        else:
            result = _text(value)
        if result:
            return result
    return ""

_HG_PIC_SHRINK = 400                 # 封面输出宽度(原签名 HEIC 即 400 宽, TV 海报墙 360~440 足够)
_HG_PIC_CDN = "https://p3-novel.byteimg.com"


def _hg_pic(url):
    """海报 URL 归一化: 签名 HEIC/Png 封面 -> 公开图床 p3-novel.byteimg.com 的 400 宽 WebP。

    红果封面来自字节图床(fqnovelpic 带签名 / byteimg 公开):
      1. 多数是 ~tplv-...-aifit:400:0.heic —— HEIC 需 HEVC 解码, 不少电视盒子/旧 Android
         图片库解不出或很慢(表现为海报空白/一张张慢慢刷出来);
      2. 签名 URL 每次接口刷新都变(x-expires/x-signature), Glide 按 URL 做的磁盘缓存
         永远 miss -> 每次进页都重新下载;
      3. ~tplv-shrink:N:0.image 遇到 PNG 原图会直接回 PNG(实测 400 宽也有 480KB)。
    统一改写到公开图床(路径不变, ~tplv-shrink:400:0.webp):
      * WebP(VP8) Android 4.2+ 原生支持, 硬件解码快; 实测 74 张全 200, 均 37KB/最大 68KB
        (原 HEIC 24KB 但要 HEVC 软解, .image 最大 489KB);
      * URL 固定、无签名不过期, 同一海报缓存一次后长期命中。
    非字节图床/解析不出路径的原样返回, 不影响其他来源封面。
    """
    u = _text(url)
    if not u:
        return u
    low = u[:160].lower()
    if "fqnovelpic.com" not in low and "byteimg.com" not in low:
        return u
    base = u.split("?", 1)[0].split("#", 1)[0].split("~tplv-", 1)[0]
    try:
        path = urlparse(base).path or ""
    except Exception:
        return u
    if not path or not path.startswith("/"):
        return u
    return "%s%s~tplv-shrink:%d:0.webp" % (_HG_PIC_CDN, path, _HG_PIC_SHRINK)
def _decode_body(content, headers):
    """按 Content-Encoding 解压; 兜底: 无编码头但首字节是 gzip 魔数(服务端漏标)也尝试解压。
    仅用于 JSON API 响应(_json_response), 绝不作用于媒体流。"""
    if not content:
        return content
    enc = (headers or {}).get("Content-Encoding") or (headers or {}).get("content-encoding") or ""
    enc = enc.lower()
    if "gzip" in enc:
        try:
            return gzip.decompress(content)
        except Exception:
            pass
    elif "deflate" in enc:
        try:
            return zlib.decompress(content)
        except Exception:
            try:
                return zlib.decompress(content, -15)
            except Exception:
                pass
    # 兜底: 服务端可能漏标 Content-Encoding 仍发了 gzip(首字节 1f 8b)
    if content[:2] == b"\x1f\x8b":
        try:
            return gzip.decompress(content)
        except Exception:
            pass
    return content

def _hdr_summary(headers):
    """提取对定位上游拒绝最有价值的响应头(避免堆砌无关头)。"""
    h = dict(headers or {})
    out = []
    for k in ("Content-Type", "Content-Length", "Content-Encoding", "Server", "Set-Cookie"):
        v = h.get(k) or h.get(k.lower())
        if v:
            out.append("%s=%s" % (k, (str(v)[:80] + "…") if len(str(v)) > 80 else v))
    for k, v in h.items():
        if k.lower().startswith("x-") and not any(
            p.split("=")[0].lower() == k.lower() for p in out
        ):
            out.append("%s=%s" % (k, (str(v)[:50] + "…") if len(str(v)) > 50 else v))
    return ", ".join(out) if out else "(无显著响应头)"


def _short_url(url):
    """只保留 scheme://netloc/path, 去掉含签名的 query, 避免泄露敏感参数。"""
    if not url:
        return ""
    try:
        p = urllib.parse.urlparse(url)
        return "%s://%s%s" % (p.scheme, p.netloc, p.path)
    except Exception:
        return str(url)[:80]


def _json_response(response, url=None):
    response.raise_for_status()
    status = getattr(response, "status_code", "?")
    try:
        body = _decode_body(response.content, response.headers)
        return json.loads(body.decode("utf-8", "replace"), strict=False)
    except ValueError as exc:
        h = response.headers
        snippet = response.content[:200]
        ce = h.get("Content-Encoding", "") or h.get("content-encoding", "")
        ct = h.get("Content-Type", "") or h.get("content-type", "")
        cl = h.get("Content-Length", "") or h.get("content-length", "")
        sv = h.get("Server", "") or h.get("server", "")
        sc = h.get("Set-Cookie", "") or h.get("set-cookie", "")
        raise HongguoPluginError(
            "上游响应不是 JSON(status=%s, Content-Type=%s, Content-Length=%s, "
            "Content-Encoding=%s, Server=%s, 前%d字节=%r, Set-Cookie=%r, url=%s)"
            % (status, ct, cl, ce, sv, len(snippet), snippet, sc[:120], _short_url(url))
        ) from exc
def _media_url(item: Mapping[str, Any]) -> str:
    """主地址(第一个可用)。完整候选见 _media_urls()。"""
    urls = _media_urls(item)
    return urls[0] if urls else ""


def _media_urls(item: Mapping[str, Any]) -> list[str]:
    """★ 2026-11-16 新增: **全部**媒体地址候选(主地址 + 多种备用 URL)。
    结构借鉴 PC/shortplay 的「备用 URL 冗余」消费层(§3.23 五、§3.24 步 5):
      不再只取 main_url —— 主地址 404/过期/解密失败时要能切到 backup_url_1..3。
    顺序: main_url -> backup_url -> backup_url_1..3 -> play_addr -> url,
          去掉空值与重复项。base64 形态的备用地址也一并保留(由调用方决定是否解码)。"""
    out: list[str] = []
    keys = ("main_url", "backup_url", "backup_url_1", "backup_url_2",
            "backup_url_3", "play_addr", "url")
    for key in keys:
        value = item.get(key)
        if not isinstance(value, str):
            continue
        value = value.strip()
        if value and value not in out:
            out.append(value)
    # 兼容: 部分响应把备用地址放在 backup_urls / backup_url_list 数组里
    for key in ("backup_urls", "backup_url_list"):
        group = item.get(key)
        if isinstance(group, (list, tuple)):
            for value in group:
                if isinstance(value, str):
                    value = value.strip()
                    if value and value not in out:
                        out.append(value)
    return out

def _spade_value(item: Mapping[str, Any]) -> str:
    encrypt_info = item.get("encrypt_info")
    if not isinstance(encrypt_info, Mapping):
        encrypt_info = {}
    return _first(item.get("spade_a"), encrypt_info.get("spade_a"))

def derive_content_key(spade_b64: str) -> bytes:
    raw = _b64(spade_b64)
    if len(raw) < 3:
        raise HongguoPluginError("spade_a 太短")
    v8 = len(raw) - (raw[0] ^ raw[1] ^ raw[2]) + 47
    if v8 <= 0 or 1 + v8 > len(raw):
        v8 = len(raw) - 1
    if v8 < 33:
        raise HongguoPluginError("spade_a 长度异常")
    value = bytearray(raw[1 : 1 + v8])
    va, vb = 85, 246
    for index in range(v8):
        previous = va if index & 1 else vb
        if index & 1:
            va = value[index]
        else:
            vb = value[index]
        value[index] = (-21 - bin(index).count("1") + (previous ^ value[index])) & 0xFF
    try:
        return binascii.unhexlify(bytes(value[1:33]).decode("ascii"))
    except (ValueError, binascii.Error) as exc:
        raise HongguoPluginError("spade_a 密钥材料无效") from exc
def _find_box(data: memoryview, fourcc: bytes, start: int) -> tuple[int, int]:
    """在 data 里找 fourcc 盒, 返回 (盒起点, 盒大小); 找不到返回 (-1, 0)。

    ★ 2026-11-19 真机起播提速(真机探针实证, 见 TVBox 指南附录二 #19):
      原实现是**逐字节** memoryview 切片比较, 扫一遍 122KB 的 moov 要上百万次
      Python 层迭代。PC 端单次 _find_box 0.003~0.010s, 但**真机(低配 Android
      + Chaquopy)放大约 24 倍**, 而 _parse_track 要连着找 6 个盒(stbl/stsz/stco/
      stsc/saiz/saio) -> _sample_table 真机 **3.10s**, 独占建会话 5.65s 的
      主体, 就是「起播要等 4 秒」的根源。
      改成用 C 层 bytes.find 定位候选, 语义与原来**完全一致**(同样校验 size
      合法性, 不合法就继续往后找), PC 端 A/B 实测 11.5x 提速且逐项结果一致。
    """
    raw = data.obj if isinstance(data, memoryview) else data
    if not isinstance(raw, (bytes, bytearray)):
        try:
            raw = bytes(raw)
        except Exception:
            raw = b""
    position = max(4, start)
    end = len(raw) - 4
    while position < end:
        index = raw.find(fourcc, position, end)
        if index < 0:
            break
        try:
            size = struct.unpack(">I", raw[index - 4 : index])[0]
            if size == 1 and index + 12 <= len(raw):
                size = struct.unpack(">Q", raw[index + 4 : index + 12])[0]
        except Exception:
            break
        if 8 <= size <= 5_000_000 and index - 4 + size <= len(raw):
            return index - 4, size
        position = index + 1
    return -1, 0

def _box_body(data: memoryview, fourcc: bytes, start: int) -> memoryview | None:
    offset, size = _find_box(data, fourcc, start)
    return data[offset + 8 : offset + size] if offset >= 0 else None

def _parse_track(
    moov: memoryview,
    track_offset: int,
) -> tuple[list[int], list[int], list[int], list[int], int, int] | None:
    if track_offset < 0:
        return None
    stbl_offset, _ = _find_box(moov, b"stbl", track_offset + 8)
    if stbl_offset < 0:
        return None
    stsz = _box_body(moov, b"stsz", stbl_offset)
    stco = _box_body(moov, b"stco", stbl_offset)
    co64 = _box_body(moov, b"co64", stbl_offset)
    stsc = _box_body(moov, b"stsc", stbl_offset)
    saiz = _box_body(moov, b"saiz", stbl_offset)
    saio = _box_body(moov, b"saio", stbl_offset)
    if any(value is None for value in (stsz, stsc, saiz, saio)) or (
        stco is None and co64 is None
    ):
        return None
    assert stsz is not None and stsc is not None
    assert saiz is not None and saio is not None
    default_size = struct.unpack(">I", stsz[4:8])[0]
    sample_count = struct.unpack(">I", stsz[8:12])[0]
    sizes = (
        [default_size] * sample_count
        if default_size
        else [
            struct.unpack(">I", stsz[12 + index * 4 : 16 + index * 4])[0]
            for index in range(sample_count)
        ]
    )
    chunk_table = stco if stco is not None else co64
    assert chunk_table is not None
    chunk_count = struct.unpack(">I", chunk_table[4:8])[0]
    chunk_width = 4 if stco is not None else 8
    offsets = [
        int.from_bytes(
            chunk_table[
                8 + index * chunk_width : 8 + (index + 1) * chunk_width
            ],
            "big",
        )
        for index in range(chunk_count)
    ]
    entry_count = struct.unpack(">I", stsc[4:8])[0]
    entries = [
        (
            struct.unpack(">I", stsc[8 + index * 12 : 12 + index * 12])[0],
            struct.unpack(">I", stsc[12 + index * 12 : 16 + index * 12])[0],
        )
        for index in range(entry_count)
    ]
    chunk_samples = [0] * chunk_count
    for index, (first_chunk, samples_per_chunk) in enumerate(entries):
        end = entries[index + 1][0] - 1 if index + 1 < len(entries) else chunk_count
        for chunk in range(first_chunk - 1, min(end, chunk_count)):
            chunk_samples[chunk] = samples_per_chunk
    saiz_flags = int.from_bytes(saiz[1:4], "big")
    saiz_cursor = 12 if saiz_flags & 1 else 4
    if len(saiz) < saiz_cursor + 5:
        return None
    default_aux_size = saiz[saiz_cursor]
    aux_count = struct.unpack(">I", saiz[saiz_cursor + 1 : saiz_cursor + 5])[0]
    aux_sizes = (
        [default_aux_size] * aux_count
        if default_aux_size
        else [
            int(saiz[saiz_cursor + 5 + index])
            for index in range(aux_count)
            if saiz_cursor + 5 + index < len(saiz)
        ]
    )
    if len(aux_sizes) != aux_count:
        return None
    saio_flags = int.from_bytes(saio[1:4], "big")
    saio_cursor = 12 if saio_flags & 1 else 4
    offset_width = 8 if saio[0] == 1 else 4
    if len(saio) < saio_cursor + 4 + offset_width:
        return None
    entry_count = int.from_bytes(saio[saio_cursor : saio_cursor + 4], "big")
    if entry_count < 1:
        return None
    aux_offset = int.from_bytes(
        saio[saio_cursor + 4 : saio_cursor + 4 + offset_width],
        "big",
    )
    return sizes, offsets, chunk_samples, aux_sizes, aux_offset, sample_count

def _replace_fourcc(data: bytearray, old: bytes, new: bytes) -> None:
    position = 0
    while True:
        position = data.find(old, position)
        if position < 0:
            return
        data[position : position + len(old)] = new
        position += len(new)

def _replace_sinf(data: bytearray) -> None:
    position = 0
    while True:
        position = data.find(b"sinf", position)
        if position < 0:
            return
        if position >= 4:
            size = struct.unpack(">I", data[position - 4 : position])[0]
            end = position - 4 + size
            if 8 <= size < 50_000 and end <= len(data):
                data[position : position + 4] = b"free"
                data[position + 4 : end] = b"\x00" * max(0, end - position - 4)
                position = end
                continue
        position += 4

def decrypt_mp4_cenc(data: bytes, content_key: bytes) -> bytes:
    if len(content_key) != 16:
        raise HongguoPluginError("CENC 密钥长度错误")
    result = bytearray(data)
    if len(result) < 16:
        raise HongguoPluginError("MP4 数据过短")
    moov_start, moov_size = _find_box(memoryview(result), b"moov", 0)
    if moov_start < 0 or moov_size < 8:
        raise HongguoPluginError("MP4 moov 越界")
    moov = memoryview(result)[moov_start : moov_start + moov_size]
    tracks: list[int] = []
    track_search = 0
    while True:
        track, track_size = _find_box(moov, b"trak", track_search)
        if track < 0:
            break
        tracks.append(track)
        track_search = track + max(track_size, 8)
    decrypted_samples = 0
    for track in tracks:
        parsed = _parse_track(moov, track)
        if parsed is None:
            continue
        sizes, offsets, chunk_counts, aux_sizes, aux_offset, sample_count = parsed
        aux_size = sum(max(size, 8) for size in aux_sizes)
        if not sample_count or aux_offset < 0 or aux_offset + aux_size > len(result):
            continue
        aux = result[aux_offset : aux_offset + aux_size]
        sample_index = 0
        aux_index = 0
        for chunk_index, chunk_offset in enumerate(offsets):
            current = chunk_offset
            for _ in range(chunk_counts[chunk_index]):
                if sample_index >= sample_count or sample_index >= len(sizes):
                    break
                size = sizes[sample_index]
                if current + size > len(result):
                    raise HongguoPluginError("MP4 样本越界")
                if sample_index >= len(aux_sizes):
                    raise HongguoPluginError("MP4 辅助信息数量不足")
                entry_size = max(aux_sizes[sample_index], 8)
                iv = bytes(aux[aux_index : aux_index + min(entry_size, 8)]).ljust(
                    8, b"\0"
                ) + b"\0" * 8
                result[current : current + size] = _aes_ctr_decrypt(
                    content_key, iv, bytes(result[current : current + size])
                )
                current += size
                sample_index += 1
                aux_index += entry_size
                decrypted_samples += 1
    if not decrypted_samples:
        raise HongguoPluginError("MP4 没有可解密的 CENC 样本")
    moov_buffer = bytearray(result[moov_start : moov_start + moov_size])
    _restore_cenc_codecs(moov_buffer)
    _replace_sinf(moov_buffer)
    result[moov_start : moov_start + moov_size] = moov_buffer
    return bytes(result)

# ★ 2026-10-28: 新播放通道(play-info)的媒体在 qznovelvod.com CDN 上, 与旧 fqnovel 通道
#   不同源; Referer 用官网域(与 play-info POST 的 Origin/Referer 一致), 旧 novel.snssdk.com 已不适用。
MEDIA_HEADERS = {"User-Agent": MEDIA_UA, "Referer": "https://hongguoduanju.com/"}

_STREAM_PORT_RANGE = (9990, 10000)
_STREAM_CHUNK = 1 << 20
# ★ 2026-11-19 起播提速(真机探针 v2, 见 TVBox 指南附录二 #19):
#   红果的 moov 盒实测 **122KB** 且固定在文件头(offset 28) —— 盒头里就带 size,
#   所以只要读**前 8KB** 就能知道 moov 的 offset 与 size, 然后精确拉那一个盒。
#   为什么不一把拉 256KB(那样也能一次拿全)? 真机实测对比:
#       策略A 单次 256KB      : 0.98s (262144 B)
#       策略B 小头 8KB+精确拉  : 0.67s ( 126242 B)   <- 采用
#       策略C 小头 64KB+精确拉 : 1.27s ( 187682 B)
#   小头方案既快 32% 又少传 52% 字节。
_STREAM_HEAD_PROBE = 1 << 13
_STREAM_TTL_SECONDS = 900
_STREAM_MAX_SESSIONS = 8   # 4 -> 8: 加了「下一集预热」后, 当前集/下一集/多档位别名会并存
# ★ 承诺 Content-Length 之前必须验证这个量真的读得到(见 _StreamHandler._serve):
#   先发头再拉数据时, 上游抖动会让客户端只拿到半截 body, 播放器当 EOF 处理。
_STREAM_PREREAD = 1 << 18
# 单个分片的额外重试次数/退避(叠加在 _range_get 内部重试之上)
_STREAM_READ_RETRIES = 3
_STREAM_READ_BACKOFF = 0.6
# 单次 Range 响应的「计量单位」(**不再用于截断响应**)。
#   2026-10-31 定位: 早先这里把响应封顶在 1MB, 实测本源正片 77~100 秒, 首 1MB
#   只能解出 14~16 秒, 且末尾必切在样本中间(PyAV 报 Invalid data) -> 不自动续
#   请求的播放器读完连接 EOF 即当整片结束, 回到 0 重播, 形成「0-10 秒反复重播」。
#   现改为整段交付(见 _StreamHandler._serve); 该常量只剩两个用途:
#   ① 同集预取的缓冲跨度; ② 预缓存计数每次最多累加一段(不因整段交付而虚增)。
_STREAM_MAX_SPAN = 1 << 20
# 预缓存下一集时对正在进行的播放让出带宽的窗口/退避
_HG_PRECACHE_YIELD_WINDOW = 5.0
_HG_PRECACHE_YIELD_SLEEP = 0.12
_HG_PRECACHE_YIELD_MAXWAIT = 2.0
# 预缓存写盘时若播放正在传输, 单次最多阻塞等待这么久(防预缓存被完全饿死)
_HG_PRECACHE_BLOCK_WAIT = 0.6
# 正常情况下每块的轻微让位(只在检测到播放读取失败时才升级为阻塞让位)
_HG_PRECACHE_YIELD_IDLE = 0.01
# ★ 播放供流期间, 预缓存每块下载之间让出的时隙(秒): 把带宽主要留给正在看的这条流,
#   彻底杜绝"后台下下一集把当前播放挤到 0-10KB/S"的问题(见 _hg_yield_to_playback)。
_HG_PRECACHE_YIELD_SERVING = 0.8
# ---- 同集预取(read-ahead): 消除客户端逐 1MB 段 Range 请求的段间空隙 ----
#   播放器每段最多拿 1MB(_STREAM_MAX_SPAN), 拿完才请求下一段 -> 每段之间都有一次
#   上游 Range 往返(请求+首个字节延迟), 表现为"黑屏/速率 0-10KB/S 浮动"。
#   在播放器消费当前段的空闲时间内, 后台把下一段(原始字节)预取进内存;
#   下一段请求到达时命中缓冲 -> 不经上游 -> 无缝衔接。最多缓冲 2 段(2MB)防内存膨胀。
_HG_PREFETCH_SPANS = 2
_HG_PREFETCH_IDLE_EXIT = 120.0   # 超过这么久没有新播放请求, 预取线程退出(防常驻)
_STREAM_STATE: dict[str, Any] = {
    "port": 0, "server": None, "sessions": {}, "serving": 0, "read_fail": 0.0,
}
_STREAM_LOCK = threading.RLock()

# ---- 媒体区间拉取：流式 + keep-alive（修复播放时「整块缓冲完才吐」导致的黑屏 / 0-10KB/S 抖动） ----
#   旧 _gget 每次 urlopen 都新建 TLS 连接(每个分片 +0.3~0.4s 握手), 且 r.read() 把整块
#   缓冲进内存才返回 -> 播放器拿到的是「先卡住、再一坨吐出」的突发流量, 速率表在
#   0 与峰值间反复横跳, 平均只有几 KB/S。这里用按 host 池化的 keep-alive 连接,
#   边从上游读、边解密、边写给播放器, 让播放器持续收到数据。
_MEDIA_WRITE_BLOCK = 1 << 16        # 64KB：每次从上游读一块就立刻解密+写给播放器
_MEDIA_POOL: dict = {}              # host -> [HTTPSConnection, ...] 空闲可复用
_MEDIA_POOL_LOCK = threading.Lock()

# ★★ 媒体 Referer 必须按通道区分(2026-10-31 实测, 同一 CDN qznovelvod.com 上的两类地址):
#     · App 签名通道(video_model 直链): 带官网 Referer -> 403; 只认 novel.snssdk.com(或不带)。
#     · 官网 play-info(DASH) 的地址: 认 hongguoduanju.com。
#   故按 host 记住首次成功的 Referer, 未记住时按候选顺序探测(最多多花一次 403)。
_HG_MEDIA_REFERERS = ("https://novel.snssdk.com/", "https://hongguoduanju.com/", "")
_HG_MEDIA_REF_BY_HOST: dict = {}
_HG_MEDIA_REF_LOCK = threading.Lock()


def _hg_media_referers(url: str, given=None) -> list:
    """给出该 host 的 Referer 候选顺序: 已记住的成功值 > 调用方给的 > 通用候选。"""
    try:
        host = urlparse(url).netloc
    except Exception:
        host = ""
    with _HG_MEDIA_REF_LOCK:
        known = _HG_MEDIA_REF_BY_HOST.get(host)
    seq: list = []

    def _push(value):
        if value is None or value in seq:
            return
        seq.append(value)

    _push(known)
    _push(given)
    for ref in _HG_MEDIA_REFERERS:
        _push(ref)
    return seq


def _hg_media_ref_ok(url: str, ref) -> None:
    try:
        host = urlparse(url).netloc
    except Exception:
        return
    with _HG_MEDIA_REF_LOCK:
        _HG_MEDIA_REF_BY_HOST[host] = ref

def _hg_media_open(url: str, start: int, end: int):
    """对 [start,end] 发一次 Range GET, 返回 (resp, conn, host)。
    复用 keep-alive 连接(按 host 池化); 失败自动换新连接重试一次;
    403(Referer 不被该通道接受)时按候选顺序换 Referer 再试。"""
    parsed = urlparse(url)
    host = parsed.netloc
    path = parsed.path or "/"
    if parsed.query:
        path = "%s?%s" % (path, parsed.query)
    base_headers = dict(MEDIA_HEADERS)
    base_headers["Range"] = "bytes=%d-%d" % (start, end)
    last_err: Exception | None = None
    for ref in _hg_media_referers(url, base_headers.get("Referer")):
        headers = dict(base_headers)
        if ref:
            headers["Referer"] = ref
        else:
            headers.pop("Referer", None)
        conn = None
        with _MEDIA_POOL_LOCK:
            pool = _MEDIA_POOL.get(host)
            if pool:
                conn = pool.pop()
        for _ in range(2):
            try:
                if conn is None:
                    conn = http.client.HTTPSConnection(host, timeout=60, context=_G_CTX)
                conn.request("GET", path, headers=headers)
                resp = conn.getresponse()
                if resp.status in (401, 403):
                    # 该通道不认这个 Referer: 关连接, 换下一个候选
                    last_err = HongguoPluginError("媒体分片请求失败 %s" % resp.status)
                    try:
                        conn.close()
                    except Exception:
                        pass
                    conn = None
                    break
                if resp.status not in (200, 206):
                    raise HongguoPluginError("媒体分片请求失败 %s" % resp.status)
                _hg_media_ref_ok(url, ref)
                return resp, conn, host
            except Exception as error:  # noqa: BLE001 - 任何失败都换新连接重试
                last_err = error
                try:
                    if conn is not None:
                        conn.close()
                except Exception:
                    pass
                conn = None
    raise last_err or HongguoPluginError("媒体分片请求失败")

def _hg_media_recycle(host: str, conn, alive: bool) -> None:
    """回收连接供复用; alive=False 直接关闭(数据未读完/被截断/出错不能再复用)。"""
    if conn is None:
        return
    if not alive:
        try:
            conn.close()
        except Exception:
            pass
        return
    try:
        with _MEDIA_POOL_LOCK:
            _MEDIA_POOL.setdefault(host, []).append(conn)
    except Exception:
        try:
            conn.close()
        except Exception:
            pass

def _hg_pooled_get(url: str, headers=None, timeout: int = 60):
    """整块 GET(通常带 Range), 复用 _MEDIA_POOL 的 keep-alive 连接。

    返回 _GResp(status, headers, content) —— 与 _gget 同构, 便于替换到既有的
    _range_get 校验逻辑里。每次 urlopen 新建 TLS 连接要 30~50ms 握手, DASH 播放
    一集要拉 86 个分片, 光握手就 3~4s; 复用连接后降为一次握手。
    失败抛异常(由调用方按自己的重试策略处理)。"""
    parsed = urlparse(url)
    host = parsed.netloc
    path = parsed.path or "/"
    if parsed.query:
        path = "%s?%s" % (path, parsed.query)
    hdrs = dict(headers or {})
    last_err: Exception | None = None
    for ref in _hg_media_referers(url, hdrs.get("Referer")):
        hdrs2 = dict(hdrs)
        if ref:
            hdrs2["Referer"] = ref
        else:
            hdrs2.pop("Referer", None)
        conn = None
        with _MEDIA_POOL_LOCK:
            pool = _MEDIA_POOL.get(host)
            if pool:
                conn = pool.pop()
        for _ in range(2):  # 池里的连接可能已被上游关掉 -> 换新连接重试一次
            try:
                if conn is None:
                    conn = http.client.HTTPSConnection(host, timeout=timeout, context=_G_CTX)
                conn.request("GET", path, headers=hdrs2)
                resp = conn.getresponse()
                body = resp.read()
                # dict(Message) 会丢掉大小写不敏感特性, 而 _range_get 里是按
                # "Content-Range"/"Content-Length" 精确取键的 -> 两种写法都补上
                flat: dict = {}
                for name, value in resp.getheaders():
                    flat[name] = value
                    flat[name.title()] = value
                info = _GResp(resp.status, flat, body)
                try:
                    alive = not resp.will_close
                except Exception:
                    alive = True
                _hg_media_recycle(host, conn, alive)
                if resp.status in (401, 403):
                    # 该通道不认这个 Referer: 换下一个候选再试
                    last_err = HongguoPluginError("媒体分片请求失败 %s" % resp.status)
                    break
                _hg_media_ref_ok(url, ref)
                return info
            except Exception as error:  # noqa: BLE001 - 换新连接重试
                last_err = error
                try:
                    if conn is not None:
                        conn.close()
                except Exception:
                    pass
                conn = None
    raise last_err or HongguoPluginError("媒体请求失败")

# 公开 360p 直链 2026-10-24 实测已变成约 10 秒预览片(8/8 样本, 0.6~1.7MB, mvhd=10s,
# 换 Referer/UA 无效; 签名 video_model 的 360p 条目才是全片)。预览片直接播只剩 10 秒
# 进度条、放完即被壳自动切下一集 -> 低于阈值判预览, 一律走签名 CENC 全片。
_HG_PREVIEW_MAX_SECONDS = 30.0
_HG_PREVIEW_MIN_BYTES = 1800000

# ---- 预缓存下一集: 全片保证 (2026-10-24) ----
# 秒开前提 = 本地缓存必须**验证为完整全片**。公开直链退化成 10 秒预览片的先例说明
# "能下下来" != "是全片" -> 落盘后校验 mvhd 时长/体积并写 sidecar 标记(.ok);
# 无标记的遗留文件现场验证(自愈补标记 / 删毒缓存), 有标记但大小不符视为损坏。
_HG_CACHE_VERIFY_HEAD = 2 << 20      # 验证时读取的头部字节(找 moov 足够)
_HG_PRECACHE_IDLE_SECONDS = 8.0      # 播放这么久就预缓存下一集(原20s: 短剧一集约100s, 越早开始越能赶在切集前落盘)
_HG_PRECACHE_BYTES_RATIO = 0.40      # 累计供流比例触发(慢网络按播放进度兜底)
_HG_PRECACHE_MAX_TRIES = 3           # 单集最多尝试次数: 首轮常被取播放模型的频率限制打回, 多给一次机会
_HG_PRECACHE_RETRY_AFTER = 25.0      # 预缓存失败后的重试间隔(秒); 短剧一集约100s, 60s 退避常常来不及重试
_HG_PRECACHE_DEPTH = 2               # 连环观看: 顺集序串行预缓存 2 集(N+1 落盘后自动接 N+2)
# ---- 「秒切下一集」三件套 (2026-10-24) ----
# ① 集序链: 详情页生成线路时记下 vid -> 下一集 vid, 预缓存据此顺着集序多预一集;
# ② 预热会话: 预缓存线程建好的 _StreamSession(已签地址/已探 moov) 先挂 _HG_WARM, 用户切到
#    该集时直接接管 —— 省掉 _video_model(六神签名) + _fetch_moov 两次网络往返, 这是缓存尚未
#    落盘时切集仍要等 1~2 秒的主因;
# ③ 切集抢占: 播放器开始请求某个正在后台预缓存的集 => 用户已经切过来了, 立刻取消该集下载
#    (数据已无意义且抢带宽), 播放优先。
_HG_WARM_TTL = 600.0                 # 预热会话有效期(秒), 过期不接管(签名地址可能失效)
_HG_WARM_MAX = 8                     # 预热会话最多保留数
_HG_WARM_WAIT = 1.2                  # 切集时等"正在建会话"的预热就绪的上限(秒)
_HG_PRECACHE_MAX_EPISODE_BYTES = 120 * 1024 * 1024
# 单集超过 120MB(正常短剧 5~20MB)只预热会话、不整集后台下载: 防止异常内容长期占用带宽

def _toplevel_boxes(buf: bytes) -> list[tuple[int, int, bytes]]:
    boxes: list[tuple[int, int, bytes]] = []
    cursor = 0
    while cursor + 8 <= len(buf):
        size = struct.unpack(">I", buf[cursor : cursor + 4])[0]
        fourcc = bytes(buf[cursor + 4 : cursor + 8])
        if size == 1:
            if cursor + 16 > len(buf):
                break
            size = struct.unpack(">Q", buf[cursor + 8 : cursor + 16])[0]
        if size < 8:
            break
        boxes.append((cursor, size, fourcc))
        cursor += size
    return boxes

def _range_get(url: str, start: int, end: int) -> tuple[bytes, int]:
    headers = dict(MEDIA_HEADERS)
    headers["Range"] = "bytes=%d-%d" % (start, end)
    expected = end - start + 1
    last_error: Exception | None = None
    for attempt in range(_RANGE_FETCH_ATTEMPTS):
        if attempt:
            time.sleep(_RANGE_FETCH_BACKOFF_SECONDS * attempt)
        try:
            response = _hg_pooled_get(url, headers=headers, timeout=60)
        except Exception as error:
            last_error = error
            continue
        if response.status_code not in (200, 206):
            last_error = HongguoPluginError(
                "媒体分片请求失败 %s" % response.status_code
            )
            continue
        body = response.content
        # 上游偶发返回短包；短于请求长度时重试，避免播放器收到截断数据。
        # 但服务端按文件尾截断时(如探测 bytes=0-65535 而文件仅 4KB,
        # 真实 CDN 返回 bytes 0-4621/4622), 应以 Content-Range 实际范围为基准。
        actual_end = end
        content_range = response.headers.get("Content-Range") or ""
        if "/" in content_range:
            head = content_range.rsplit("/", 1)[0].strip()
            if head[5:].strip().split("-")[0].strip().isdigit() and \
                    "-" in head and head.rsplit("-", 1)[1].strip().isdigit():
                actual_end = int(head.rsplit("-", 1)[1].strip())
        expected = min(expected, max(0, actual_end - start + 1))
        if not body or (response.status_code == 206 and len(body) < expected):
            last_error = HongguoPluginError(
                "媒体分片长度不足 %d/%d" % (len(body), expected)
            )
            continue
        total = 0
        content_range = response.headers.get("Content-Range") or ""
        if "/" in content_range:
            tail = content_range.rsplit("/", 1)[1].strip()
            if tail.isdigit():
                total = int(tail)
        if not total:
            length = response.headers.get("Content-Length") or ""
            total = int(length) if length.isdigit() else 0
        return body, total
    raise last_error or HongguoPluginError("媒体分片请求失败")

def _fetch_moov_raw(url: str) -> tuple[int, int, bytes]:
    """取文件头的 moov 盒(总长/起点/内容)。

    ★ 2026-11-19 起播提速(真机探针 v2, 见 TVBox 指南附录二 #19):
      旧实现用 64KB 探测窗口, 而红果的 moov 实测 **122KB** -> 每次建会话发**两次**
      Range GET(真机 1.41s + 0.25s = 1.66s)。后来把窗口提到 256KB, 虽然少一次往返,
      但要多传 52% 的无用字节, 真机实测反而更慢(0.98s vs 0.67s)。

      现在改成: **只读前 8KB 拿盒头**(moov 的 offset 与 size 都在盒头里),
      再**精确**拉 [moov_off, moov_off+moov_size) —— 一次到位, 不多拉一个字节。
      真机实测 0.67s / 126242 B, 是三种方案里最快的。

      兼容性: 万一某个文件的 moov 不在文件头、或前 8KB 里没有 moov 盒头,
      仍会退回「大窗口扫一遍」的旧路径(见下), 保证不会因此拿不到 moov。
    """
    probe, total = _range_get(url, 0, _STREAM_HEAD_PROBE - 1)
    if not total:
        raise HongguoPluginError("媒体总长度未知")
    moov_start = 0
    moov_size = 0
    for offset, size, fourcc in _toplevel_boxes(probe):
        if fourcc == b"moov":
            moov_start = offset
            moov_size = size
            break
    if not moov_size:
        # 小头里没看到 moov 盒头 -> 退回大窗口扫一遍(兼容 moov 不在文件头的文件)
        probe, total2 = _range_get(url, 0, (1 << 18) - 1)
        if total2:
            total = total2
        for offset, size, fourcc in _toplevel_boxes(probe):
            if fourcc == b"moov":
                moov_start = offset
                moov_size = size
                break
        if not moov_size:
            raise HongguoPluginError("未找到 moov 顶层盒")
        if moov_start + moov_size > total:
            raise HongguoPluginError("moov 越界")
        if moov_start + moov_size <= len(probe):
            return total, moov_start, bytes(probe[moov_start : moov_start + moov_size])
        moov, _ = _range_get(url, moov_start, moov_start + moov_size - 1)
        if len(moov) != moov_size:
            raise HongguoPluginError("moov 分片长度不符")
        return total, moov_start, moov
    if moov_start + moov_size > total:
        raise HongguoPluginError("moov 越界")
    if moov_start + moov_size <= len(probe):
        return total, moov_start, bytes(probe[moov_start : moov_start + moov_size])
    # ★ 正常路径: moov 盒头已拿到, 精确拉这一个盒(不浪费一个字节)
    moov, _ = _range_get(url, moov_start, moov_start + moov_size - 1)
    if len(moov) != moov_size:
        raise HongguoPluginError("moov 分片长度不符")
    return total, moov_start, moov

# ★ 2026-11-19 起播提速(真机实证): 建会话里 moov 拉取占 2.47s(131KB, 两次 Range),
#   而预热线程此刻正在为同一集取 model —— 让它顺手把 moov 也拉下来, 用户点播时
#   直接命中缓存, 这一段就归零了。URL 里带签名参数, 10 分钟内不会变。
_HG_MOOV_CACHE = {}
_HG_MOOV_LOCK = threading.Lock()
_HG_MOOV_TTL = 600.0


def _fetch_moov(url: str) -> tuple[int, int, bytes]:
    """取 moov, 带进程内缓存(预热与真实点播共享)。"""
    try:
        _now = time.time()
        with _HG_MOOV_LOCK:
            _hit = _HG_MOOV_CACHE.get(url)
        if _hit and _now - _hit[0] < _HG_MOOV_TTL:
            return _hit[1], _hit[2], _hit[3]
    except Exception:
        pass
    _r = _fetch_moov_raw(url)
    try:
        with _HG_MOOV_LOCK:
            if len(_HG_MOOV_CACHE) > 48:
                _HG_MOOV_CACHE.clear()
            _HG_MOOV_CACHE[url] = (time.time(), _r[0], _r[1], _r[2])
    except Exception:
        pass
    return _r


def _moov_duration(moov: bytes) -> float | None:
    """从 moov 的 mvhd 读时长(秒); 解析失败返回 None。用于识别10秒预览片。
    v1 的 duration 是 8 字节(body[24:32]); 曾按两个 u32 读 body[20:28], 对 v1
    会拿到 (timescale, 时长高32位) -> 时长被误读成 0, 全片反被误判为预览片。"""
    try:
        idx = moov.find(b"mvhd")
        if idx < 0:
            return None
        body = moov[idx + 4:]
        version = body[0] if body else 0
        if version == 1:
            if len(body) < 32:
                return None
            timescale = struct.unpack(">I", body[20:24])[0]
            duration = struct.unpack(">Q", body[24:32])[0]
        else:
            if len(body) < 20:
                return None
            timescale, duration = struct.unpack(">II", body[12:20])
        if not timescale:
            return None
        return duration / timescale
    except Exception:
        return None

def _original_format_near(data: bytearray, entry_pos: int, default: bytes) -> bytes:
    """从 sample entry 后的 sinf/frma 读取原始四字符码（avc1/hvc1/mp4a 等）。"""
    blob = bytes(data[entry_pos : min(len(data), entry_pos + 800)])
    idx = 0
    while True:
        pos = blob.find(b"frma", idx)
        if pos < 0:
            return default
        if pos + 8 <= len(blob):
            fmt = bytes(blob[pos + 4 : pos + 8])
            if fmt not in (b"", b"\x00\x00\x00\x00", b"encv", b"enca") and all(32 <= c < 127 for c in fmt):
                return fmt
        idx = pos + 4

def _restore_cenc_codecs(data: bytearray) -> None:
    """把 encv/enca 还原为 frma 中的真实编码，避免一律改成 hvc1 导致只有声音。"""
    pos = 0
    while True:
        pos = data.find(b"encv", pos)
        if pos < 0:
            break
        data[pos : pos + 4] = _original_format_near(data, pos, b"avc1")
        pos += 4
    pos = 0
    while True:
        pos = data.find(b"enca", pos)
        if pos < 0:
            break
        data[pos : pos + 4] = _original_format_near(data, pos, b"mp4a")
        pos += 4

def _rewrite_moov(moov: bytes) -> bytes:
    result = bytearray(moov)
    _restore_cenc_codecs(result)
    _replace_sinf(result)
    return bytes(result)

def _sample_table(moov: bytes, moov_start: int) -> list[tuple[int, int, bytes]]:
    view = memoryview(moov)
    samples: list[tuple[int, int, bytes]] = []
    track_search = 0
    while True:
        track, track_size = _find_box(view, b"trak", track_search)
        if track < 0:
            break
        track_search = track + max(track_size, 8)
        parsed = _parse_track(view, track)
        if parsed is None:
            continue
        sizes, offsets, chunk_counts, aux_sizes, aux_offset, sample_count = parsed
        aux_length = sum(max(size, 8) for size in aux_sizes)
        aux_local = aux_offset - moov_start
        if aux_local < 0 or aux_local + aux_length > len(moov):
            raise HongguoPluginError("CENC 辅助信息不在 moov 内，无法流式解密")
        aux = moov[aux_local : aux_local + aux_length]
        sample_index = 0
        aux_index = 0
        for chunk_index, chunk_offset in enumerate(offsets):
            current = chunk_offset
            for _ in range(chunk_counts[chunk_index]):
                if sample_index >= sample_count or sample_index >= len(sizes):
                    break
                if sample_index >= len(aux_sizes):
                    raise HongguoPluginError("CENC 辅助信息数量不足")
                entry_size = max(aux_sizes[sample_index], 8)
                initial_vector = bytes(
                    aux[aux_index : aux_index + min(entry_size, 8)]
                ).ljust(8, b"\0") + b"\0" * 8
                samples.append((current, sizes[sample_index], initial_vector))
                current += sizes[sample_index]
                aux_index += entry_size
                sample_index += 1
    if not samples:
        raise HongguoPluginError("moov 中没有可解密的 CENC 样本")
    samples.sort()
    return samples

class _StreamSession:
    """按 Range 逐块拉取加密 MP4，边下边解 CENC，供本地播放器直连。"""

    def __init__(
        self,
        url: str,
        content_key: bytes,
        total: int,
        moov_start: int,
        moov: bytes,
    ) -> None:
        if len(content_key) != 16:
            raise HongguoPluginError("CENC 密钥长度错误")
        self.url = url
        self.content_key = content_key
        self.total = total
        self.moov_start = moov_start
        self.moov_plain = _rewrite_moov(moov)
        self.moov_end = moov_start + len(moov)
        self.samples = _sample_table(moov, moov_start)
        self.offsets = [item[0] for item in self.samples]
        self.created = time.time()
        # ---- 同集预取状态(消除段间空隙) ----
        self._pf_lock = threading.RLock()
        self._pf_buf: dict = {}        # span 起点(绝对偏移) -> 上游原始(加密)字节
        self._pf_target = -1           # 需要预取到的下一个 span 起点
        self._pf_thread = None         # 后台预取线程
        self._pf_last_live = 0.0       # 最近一次播放请求时间(用于空闲退出)

    def expired(self) -> bool:
        return time.time() - self.created > _STREAM_TTL_SECONDS

    def _patch(self, buffer: bytearray, base: int) -> None:
        end = base + len(buffer) - 1
        index = max(bisect.bisect_right(self.offsets, base) - 1, 0)
        while index < len(self.samples):
            offset, size, initial_vector = self.samples[index]
            index += 1
            if offset > end:
                break
            if offset + size <= base:
                continue
            first = max(offset, base)
            last = min(offset + size - 1, end)
            skip = first - offset
            counter = (
                (int.from_bytes(initial_vector, "big") + skip // 16)
                & ((1 << 128) - 1)
            ).to_bytes(16, "big")
            padding = skip % 16
            plain = _aes_ctr_decrypt(
                self.content_key,
                counter,
                b"\0" * padding + bytes(buffer[first - base : last - base + 1]),
            )
            buffer[first - base : last - base + 1] = plain[padding:]
        if base < self.moov_end and end >= self.moov_start:
            first = max(base, self.moov_start)
            last = min(end, self.moov_end - 1)
            buffer[first - base : last - base + 1] = self.moov_plain[
                first - self.moov_start : last - self.moov_start + 1
            ]

    def apply_patch(self, buffer: bytearray, base: int) -> None:
        """供流时按 base 偏移就地解密/替换(由 _serve 流式调用)。"""
        self._patch(buffer, base)

    def read_range(self, start: int, end: int) -> bytes:
        """带外层重试的区间读取。_range_get 内部已有重试, 这里再兜一层抵抗短时
        抖动 —— 快进/拖动时任何一个分片拿不到都会让整条 Range 响应半途而废,
        客户端收到短于 Content-Length 的 body 可能被判定为流结束而跳下一集。"""
        last: Exception | None = None
        for attempt in range(max(1, _STREAM_READ_RETRIES)):
            try:
                raw, _ = _range_get(self.url, start, end)
            except Exception as error:  # noqa: BLE001 - 网络异常统一收敛为重试
                last = error
                if attempt + 1 < _STREAM_READ_RETRIES:
                    time.sleep(_STREAM_READ_BACKOFF * (attempt + 1))
                continue
            if not raw:
                last = HongguoPluginError("媒体分片为空")
                continue
            buffer = bytearray(raw)
            self._patch(buffer, start)
            return bytes(buffer)
        # 播放流真的读不到数据了(带宽在打架/上游抖动): 记一笔, 让预缓存真正让位
        _hg_note_read_fail()
        raise last or HongguoPluginError("媒体分片读取失败")

    def iter_range(self, start: int, end: int):
        cursor = start
        while cursor <= end:
            stop = min(cursor + _STREAM_CHUNK - 1, end)
            block = self.read_range(cursor, stop)
            yield block
            cursor += len(block)

def _session_cache_put(cache_key: str, session: Any) -> None:
    """把会话放进流服务会话表(LRU 上限 _STREAM_MAX_SESSIONS), 供后续 Range 请求复用。"""
    with _STREAM_LOCK:
        sessions = _STREAM_STATE["sessions"]
        while len(sessions) >= _STREAM_MAX_SESSIONS:
            sessions.pop(next(iter(sessions)), None)
        sessions[cache_key] = session


# ★★ 同一 vid 只签一次(2026-10-31 实测服务端约束):
#    同一注册设备对同一 vid 的第二次签名返回**空 200**(body 长度 0), 换设备也未必成功
#    (device_register 有 IP 限流)。而**一次响应就带全部清晰度**(need_all_video_definition),
#    所以换清晰度绝不能再签一次 —— 必须复用同一份 video_model 选档。
#    缓存 TTL 取 600s(模型里的 url_expire 约 30min, 留足余量)。
_HG_MODEL_CACHE: dict = {}
_HG_MODEL_TTL = 600.0
_HG_MODEL_MAX = 40
_HG_MODEL_LOCK = threading.RLock()
_HG_SESSION_INFLIGHT: dict = {}   # cache_key -> Event(正在建会话, 后来者等它就绪)


def _hg_model_get(vid: str) -> dict | None:
    now = time.time()
    with _HG_MODEL_LOCK:
        item = _HG_MODEL_CACHE.get(vid)
        if not item:
            return None
        ts, model = item
        if now - ts > _HG_MODEL_TTL:
            _HG_MODEL_CACHE.pop(vid, None)
            return None
        return model


def _hg_model_put(vid: str, model: Mapping[str, Any]) -> None:
    with _HG_MODEL_LOCK:
        _HG_MODEL_CACHE.pop(vid, None)
        _HG_MODEL_CACHE[vid] = (time.time(), dict(model))
        while len(_HG_MODEL_CACHE) > _HG_MODEL_MAX:
            _HG_MODEL_CACHE.pop(next(iter(_HG_MODEL_CACHE)), None)




# ===== 修复版逐字移植的取流岛 2026-11-18 =====
def _json_response_fx(response: requests.Response) -> Any:
    response.raise_for_status()
    # 上游取流接口偶发 HTTP 200 + 空体（Content-Length: 0），
    # 直接 .json() 只会抛 JSONDecodeError，日志里看不出根因，这里单独点明。
    try:
        body = response.content
    except Exception:
        body = b""
    if not body:
        raise HongguoPluginError(
            "上游取流接口返回空响应（HTTP %s）" % getattr(response, "status_code", "?")
        )
    try:
        return response.json()
    except ValueError as exc:
        raise HongguoPluginError("上游响应不是 JSON") from exc

_HG_TLS_LOCAL = threading.local()
_HG_SHARED_SES = None
_HG_SES_INIT_LOCK = threading.Lock()

# ★ 2026-11-18 起播提速(真机埋点 `FX ... sign=`)：签名是**纯 Python 计算**，
#   同进程多路并发签名时被 GIL 逐个切换，单次从 0.07s 劣化到 1.46~2.26s(20 倍)。
#   真机实录: 一路 0.07 / 并发时 1.46、2.26 / 并发结束又回到 0.07。
#   GIL 不会因为加线程而变快，反而多出线程切换开销 —— 串行排队总账(4×0.07=0.28s)
#   远小于争抢(合计 4s)。这里只闸住「计算签名」这一小段，网络 post 不进闸门，
#   所以不会拖慢真正的网络并发。
_HG_SIGN_SEM = threading.Semaphore(1)


class _HgSignGate:
    """可重入的签名闸门: 同一时刻只允许一条线程算六神签名。

    ★ 2026-11-19 真机实证(见 TVBox 指南附录二 #19):
      原来只有 video_model 一条路径持 _HG_SIGN_SEM, 另外三条(_hg_api_call /
      App 详情 POST / landpage)直接调 _core_sixgod **完全不设防** —— 而后台
      分季预取走的正是后两条。于是预取的签名与用户点播那一路的签名**真正并发**,
      抢同一个 CPU: 真机实测用户那一路签名 0.06s(空闲) -> 1.26s(预取在跑),
      21 倍差, 直接表现成「黑屏 3 秒 + 起播 4 秒」。
      可重入是必须的: _video_model 会在外层持闸门再进 _core_sixgod(见历史实现),
      普通 Semaphore 重入会自锁, 所以这里自己实现 owner/depth 计数。
    """

    def __init__(self) -> None:
        self._sem = threading.Semaphore(1)
        self._guard = threading.Lock()
        self._owner = -1
        self._depth = 0

    def acquire(self, timeout: float | None = None) -> bool:
        me = threading.get_ident()
        with self._guard:
            if self._owner == me:
                self._depth += 1
                return True
        try:
            got = (self._sem.acquire(timeout=timeout) if timeout is not None
                   else self._sem.acquire())
        except Exception:
            return False
        if not got:
            return False
        with self._guard:
            self._owner = me
            self._depth = 1
        return True

    def release(self) -> None:
        me = threading.get_ident()
        with self._guard:
            if self._owner != me:
                return
            self._depth -= 1
            if self._depth > 0:
                return
            self._owner = -1
        try:
            self._sem.release()
        except Exception:
            pass


_HG_SIGN_LOCK = _HgSignGate()


def _hg_http_ses():
    """取流用的**进程级共享**会话(keep-alive + 连接池)。

    ★ 2026-11-18 起播提速(真机埋点): 冷启动后单次 `SESSION_BUILD model` 要 **3.29s**,
      而同一进程内后面几路只要 0.0s(命中缓存)/1.0s。差额不在签名, 在**每条新连接都要
      重新 DNS+TLS** —— 裸 `requests.post()` 是「用一次就扔」的临时会话。壳打开多季剧会
      对每条线路各调一次播放接口, 于是 10 条线路就是 10 次全新握手互相排队。

      这里不用 threading.local: 播放线程/本地流线程每次都是新建的, 线程局部等于不复用。
      改成进程级共享会话 + 连接池(同主机走 keep-alive), 10 条线路共用已建好的连接。
      取流接口的身份靠显式头(device_id/cookie)传递, 不依赖会话 cookie, 共享安全。
    """
    global _HG_SHARED_SES
    if requests is None:
        return None
    ses = _HG_SHARED_SES
    if ses is not None:
        return ses
    with _HG_SES_INIT_LOCK:
        if _HG_SHARED_SES is not None:
            return _HG_SHARED_SES
        try:
            ses = requests.Session()
            ses.trust_env = False
            try:
                from requests.adapters import HTTPAdapter
                _ad = HTTPAdapter(pool_connections=8, pool_maxsize=24, max_retries=0)
                ses.mount("https://", _ad)
                ses.mount("http://", _ad)
            except Exception:
                pass
            _HG_SHARED_SES = ses
            return ses
        except Exception:
            return None


def _hg_http_reset():
    """丢掉共享会话(连接被服务端关掉/网络切换后重建)。"""
    global _HG_SHARED_SES
    try:
        _HG_SHARED_SES = None
    except Exception:
        pass


def _video_model_fx(video_id: str, config: Mapping[str, Any], video_url: str | None = None,
                 sign_mode: str = "sixgod", single: bool = False) -> dict[str, Any]:
    devices = _device_config(config)
    params = {
        "iid": devices["install_id"],
        "device_id": devices["device_id"],
        "ac": "wifi",
        "channel": "update_64",
        "aid": "8662",
        "app_name": "novelread",
        "version_code": "71332",
        "version_name": "7.1.3.32",
        "device_platform": "android",
        "os": "android",
        "ssmix": "a",
        "device_type": "25053RT47C",
        "device_brand": "Redmi",
        "language": "zh",
        "os_api": "36",
        "os_version": "16",
        "manifest_version_code": "71332",
        "resolution": "1280*2772",
        "dpi": "520",
        "update_version_code": "71332",
        "host_abi": "arm64-v8a",
        "dragon_device_type": "phone",
        "pv_player": "71332",
        "compliance_status": "0",
        "need_personal_recommend": "1",
        "player_so_load": "1",
        "is_android_pad_screen": "0",
    }
    payload = {
        "biz_param": {
            "detail_page_version": 0,
            "device_level": 3,
            "disable_digg_stat": False,
            "need_all_video_definition": True,
            "need_mp4_align": False,
            "use_os_player": False,
            "use_server_dns": False,
            "video_platform": 1024,
        },
    }
    if single:
        # video_model/v1/（multi_ 停服后的现行接口）：顶层 video_id
        payload["video_id"] = video_id
    else:
        payload["mixed_video_id_map"] = {"1004": [video_id]}
    request_headers = {
        "User-Agent": APP_UA,
        "Accept": "application/json; charset=utf-8,application/x-protobuf",
        "Content-Type": "application/json; charset=UTF-8",
        "x-xs-from-web": "0",
        "x-ss-req-ticket": str(int(time.time() * 1000)),
        "x-tt-request-tag": "t=0;n=0",
        "sdk-version": "2",
        "passport-sdk-version": "50561",
        "x-vc-bdturing-sdk-version": "3.7.2.cn",
    }
    if devices.get("cookie"):
        request_headers["Cookie"] = devices["cookie"]
    endpoint = video_url or VIDEO_URL
    body = json.dumps(payload, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
    _t_sg0 = time.time()
    # ★ 2026-11-19: 签名闸门已下沉到 _core_sixgod(唯一入口), 这里不再持闸门 ——
    #   否则「签名 + 随后的网络 POST」整段都占着闸门, 白拖住别的签名请求。
    _sig_ok = False
    _t_sgq = time.time()
    try:
        if sign_mode in ("hiker", "hiker_medusa"):
            # 2026-11-10 20:11 同机同网现场：海阔视界能播、狼壳空体。逐字比对两边请求，
            # 参数、UA、body 完全一致，唯一实质差异在签名头：
            #   海阔 FQ.signHeaders(qs, body, false, 8662, 1611921764) 只产出
            #     x-ladon / x-argus / x-ss-stub / x-khronos / x-ss-req-ticket；
            #   我们走 _core_sixgod，额外塞了 x-gorgon / x-medusa / x-helios / x-tt-dt
            #     这类视频接口并不认的六神签名。本函数按海阔那套只签 ladon+argus。
            query = _hiker_query(params)
            _hiker_sig = _dm_sign_headers(
                query,
                body,
                str(devices.get("device_id") or ""),
                str(devices.get("install_id") or ""),
                8662,
                1611921764,
            )
            signed_headers = {
                "User-Agent": APP_UA,
                "Accept": "application/json; charset=utf-8,application/x-protobuf",
                "Content-Type": "application/json",
                "x-xs-from-web": "0",
                "sdk-version": "2",
            }
            signed_headers.update(_hiker_sig)
            if sign_mode == "hiker_medusa":
                # 2026-11-16 实测：只发 ladon/argus 服务端回 200 空体，
                # 在同一 khronos 下再补一个 x-medusa（内联 _gen_medusa，
                # 与六神全套的区别是不发 x-gorgon / x-helios / x-tt-dt），
                # multi_video_model 立即回 19KB 真数据。生成失败时降级为纯海阔。
                try:
                    _medusa_ts = int(_hiker_sig.get("x-khronos") or time.time())
                    _medusa_url, _medusa_params = _get_params_encrypturl(endpoint, params, devices)
                    signed_headers["x-medusa"] = _gen_medusa(
                        _medusa_url, _medusa_params, devices, payload, _medusa_ts, "application/json"
                    )
                except Exception:
                    pass
            if devices.get("cookie"):
                signed_headers["Cookie"] = str(devices["cookie"])
            signed_url = endpoint + "?" + query
        else:
            signed_headers, signed_url = _core_sixgod(
                endpoint,
                params,
                devices,
                payload,
                request_headers,
            )
    finally:
        if _sig_ok:
            try:
                _HG_SIGN_LOCK.release()
            except Exception:
                pass
    try:
        _ses = _hg_http_ses()
        _t_po0 = time.time()
        if _ses is not None:
            try:
                response = _ses.post(
                    signed_url,
                    headers=signed_headers,
                    data=body,
                    timeout=30,
                )
            except Exception:
                # 复用的 keep-alive 连接可能已被服务端关掉: 丢掉会话重连一次。
                # 只重试一次, 且只针对连接层异常 —— 别把真正的签名/风控错误吞掉。
                _hg_http_reset()
                response = requests.post(
                    signed_url,
                    headers=signed_headers,
                    data=body,
                    timeout=30,
                )
        else:
            response = requests.post(
                signed_url,
                headers=signed_headers,
                data=body,
                timeout=30,
            )
    except Exception:
        raise
    try:
        # sign=纯签名计算耗时; wait=等签名闸门(排队)耗时 —— 两者分开才能判断是
        # GIL/CPU 抢不到, 还是闸门排队太久。
        _hg_sd("FX vid=%s sign=%.2f wait=%.2f post=%.2f code=%s pooled=%s" % (
            str(video_id)[-8:], _t_po0 - _t_sgq, _t_sgq - _t_sg0, time.time() - _t_po0,
            getattr(response, "status_code", "?"), _ses is not None))
    except Exception:
        pass
    response_data = _json_response_fx(response)
    data = response_data.get("data") or {}
    if not isinstance(data, Mapping):
        raise HongguoPluginError("video_model 数据为空")
    entry: Any = data.get(video_id)
    if entry is None:
        for value in data.values():
            if isinstance(value, Mapping):
                entry = value
                break
            if isinstance(value, list) and value and isinstance(value[0], Mapping):
                entry = value[0]
                break
    if not isinstance(entry, Mapping):
        entry = data
    raw_model = entry.get("video_model") if isinstance(entry, Mapping) else None
    if raw_model is None:
        raw_model = data.get("video_model")
    if raw_model is None and ("video_list" in data or "dynamic_video_list" in data):
        raw_model = data  # video_model/v1/ 可能直接把播放模型铺在 data 顶层
    if isinstance(raw_model, str):
        try:
            raw_model = json.loads(raw_model)
        except ValueError as exc:
            raise HongguoPluginError("video_model JSON 无效") from exc
    if not isinstance(raw_model, Mapping):
        raise HongguoPluginError("video_model 为空")
    return dict(raw_model)

def _video_model_single(video_id: str, config: Mapping[str, Any], endpoint: str,
                        sign_mode: str = "hiker_medusa") -> dict[str, Any]:
    """video_model/v1 (single) 通道: multi 停服后现行接口, 请求体顶层 video_id。
    2026-11-18 从修复版移植; 签名原语与本文件 AST 级一致, 直接复用。"""
    devices = _device_config(config)
    params = {
        "iid": devices["install_id"], "device_id": devices["device_id"],
        "ac": "wifi", "channel": "update_64", "aid": "8662",
        "app_name": "novelread", "version_code": "71332", "version_name": "7.1.3.32",
        "device_platform": "android", "os": "android", "ssmix": "a",
        "device_type": "25053RT47C", "device_brand": "Redmi", "language": "zh",
        "os_api": "36", "os_version": "16", "manifest_version_code": "71332",
        "resolution": "1280*2772", "dpi": "520", "update_version_code": "71332",
        "host_abi": "arm64-v8a", "dragon_device_type": "phone", "pv_player": "71332",
        "compliance_status": "0", "need_personal_recommend": "1",
        "player_so_load": "1", "is_android_pad_screen": "0",
    }
    payload = {
        "biz_param": {
            "detail_page_version": 0, "device_level": 3, "disable_digg_stat": False,
            "need_all_video_definition": True, "need_mp4_align": False,
            "use_os_player": False, "use_server_dns": False, "video_platform": 1024,
        },
        "video_id": video_id,  # single 端点: 顶层 video_id, 不是 mixed_video_id_map
    }
    body = json.dumps(payload, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
    query = _hiker_query(params)
    dk = str(devices.get("device_id") or "")
    ik = str(devices.get("install_id") or "")
    signed_headers = {
        "User-Agent": APP_UA,
        "Accept": "application/json; charset=utf-8,application/x-protobuf",
        "Content-Type": "application/json", "x-xs-from-web": "0", "sdk-version": "2",
    }
    signed_headers.update(_dm_sign_headers(query, body, dk, ik, 8662, 1611921764))
    if sign_mode == "hiker_medusa":
        try:
            _mts = int(signed_headers.get("x-khronos") or time.time())
            _mu, _mp = _get_params_encrypturl(endpoint, params, devices)
            signed_headers["x-medusa"] = _gen_medusa(_mu, _mp, devices, payload, _mts, "application/json")
        except Exception:
            pass
    if devices.get("cookie"):
        signed_headers["Cookie"] = str(devices["cookie"])
    signed_url = endpoint + "?" + query
    _hg_sd("SINGLE REQ ep=%s host=%s mode=%s bodylen=%d" %
           ("/video_model/v1/", endpoint.split("/")[2], sign_mode, len(body)))
    _t0 = time.time()
    response = _gpost(signed_url, data=body, headers=signed_headers, timeout=15)
    reqd = response.content
    _hg_sd("SINGLE RESP status=%s len=%d elapsed=%.2f head=%r" %
           (response.status_code, len(reqd), time.time() - _t0, reqd[:60]))
    response_data = _json_response(response, signed_url)
    data = response_data.get("data") or {}
    if not isinstance(data, Mapping):
        raise HongguoPluginError("single: data 非对象")
    entry = data.get(video_id)
    if entry is None:
        for value in data.values():
            if isinstance(value, Mapping):
                entry = value; break
            if isinstance(value, list) and value and isinstance(value[0], Mapping):
                entry = value[0]; break
    if not isinstance(entry, Mapping):
        entry = data
    raw_model = entry.get("video_model") if isinstance(entry, Mapping) else None
    if raw_model is None:
        raw_model = data.get("video_model")
    if raw_model is None and ("video_list" in data or "dynamic_video_list" in data):
        raw_model = data  # single 端点可能把 model 铺在 data 顶层
    if isinstance(raw_model, str):
        raw_model = json.loads(raw_model)
    if not isinstance(raw_model, Mapping) or not raw_model:
        raise HongguoPluginError("single: model 为空")
    _hg_sd("SINGLE OK vid=%s modelkeys=%s" % (video_id, list(raw_model)[:6]))
    return dict(raw_model)


# ---------------------------------------------------------------------------
# ★ 2026-11-18 第二次移植: 设备轮换 + 后台续试
# 真机日志(hg_diag.txt 01:56~01:58)铁证: single(video_model/v1) 与 multi 两个端点、
# 两台主机、两种签名全部 HTTP 200 + 0 字节。AST 对比证明签名原语与"能播"的修复版
# 逐字节一致 ⇒ 差异不在端点/签名, 而在修复版独有两件事:
#   1) 每一轮现场注册一台新设备(空包是成波出现的, 同一 vid 5 分钟前一次就回 23KB);
#   2) 失败后挂 180 秒后台线程每 4 秒续试, 命中就把会话写缓存, 用户再点即起播。
# 这里等价移植这两件, 保留本脚本既有六层优化不动。
# ---------------------------------------------------------------------------
_HG_MODEL_BURST_LOCK = threading.Lock()
_HG_MODEL_BURST_ACTIVE: set = set()
_HG_MODEL_BURST_WINDOW = 180.0
_HG_MODEL_BURST_INTERVAL = 4.0


def _hg_model_burst(video_id: str, config: Mapping[str, Any]) -> None:
    """后台续试: 空包高峰期前台死等救不回来, 交给后台线程抓住窗口。"""
    key = str(video_id)
    with _HG_MODEL_BURST_LOCK:
        if key in _HG_MODEL_BURST_ACTIVE or len(_HG_MODEL_BURST_ACTIVE) >= 2:
            return
        _HG_MODEL_BURST_ACTIVE.add(key)

    def _run() -> None:
        deadline = time.time() + _HG_MODEL_BURST_WINDOW
        cfg = dict(config or {})
        try:
            while time.time() < deadline:
                time.sleep(_HG_MODEL_BURST_INTERVAL)
                try:
                    model = _video_model_cached(video_id, cfg, _burst=False)
                    if isinstance(model, Mapping) and model:
                        _hg_sd("BURST OK vid=%s" % str(video_id)[-8:])
                        return
                except Exception:
                    continue
        finally:
            with _HG_MODEL_BURST_LOCK:
                _HG_MODEL_BURST_ACTIVE.discard(key)

    try:
        threading.Thread(target=_run, daemon=True, name="hg-model-burst").start()
        _hg_sd("BURST START vid=%s" % str(video_id)[-8:])
    except Exception:
        with _HG_MODEL_BURST_LOCK:
            _HG_MODEL_BURST_ACTIVE.discard(key)


def _hg_model_try_rotating(video_id: str, config: Mapping[str, Any], rounds: int = 2) -> dict[str, Any]:
    """每轮换一台新注册设备, 再跑 single(2 主机 x 2 签名); 首轮回退 multi 六层通道。"""
    cfg = dict(config or {})
    if not (_text(cfg.get("device_id")) and _text(cfg.get("install_id"))):
        cfg.update(_ensure_registered_pair())
    last_err = None
    # ★ 2026-11-18: 首轮走逐字移植自「能播版」的 multi_video_model/v1 + hiker_medusa
    #   通道(明文 mixed_video_id_map + 简洁签名头)。基线原 multi 被六层优化改成
    #   gzip+多余头+端点池, 实测恒 200/0B; 此通道为真机实证可出 19KB 的取流形态。
    try:
        _fx_cfg = dict(cfg or config or {})
        _m = _video_model_fx(video_id, _fx_cfg, VIDEO_URL, 'hiker_medusa', single=False)
        if isinstance(_m, Mapping) and _m:
            return dict(_m)
    except Exception:
        pass
    for attempt in range(max(1, rounds)):
        if attempt:
            # ★ 2026-11-18 02:0x 修正: 必须**每轮现场注册新设备**, 不先取备身池。
            # 上一版先 `_hg_spare_take()`, 而备身池里正是那台被空包的旧号(尾号 973657),
            # 于是每次都命中备身、永远走不到 `_rotate_stream_device()` —— 日志显示
            # REGISTER 事件 0 条、ROTATE 尾号 20 次全相同, 轮换完全空转。
            # 修复版 `_video_model_rotating` 每轮直接 `_rotate_stream_device()`(现场注册),
            # 这里对齐该行为; 备身池仅保留给其它调用点, 不用于取流轮换。
            nd = None
            try:
                nd = _rotate_stream_device()
            except Exception as _re:
                _hg_sd("ROTATE REGISTER EXC %r" % (str(_re)[:100],))
            if nd and nd.get("device_id") and nd.get("install_id"):
                cfg["device_id"] = str(nd["device_id"])
                cfg["install_id"] = str(nd["install_id"])
                cfg["x_tt_dt"] = str(nd.get("x_tt_dt") or "")
                _hg_sd("ROTATE attempt=%d did=...%s" % (attempt, cfg["device_id"][-6:]))
        for ep in (VIDEO_URL_SINGLE, VIDEO_URL_SINGLE_ALT):
            for mode in ("hiker_medusa", "hiker"):
                try:
                    model = _video_model_single(video_id, cfg, ep, mode)
                    if isinstance(model, Mapping) and model:
                        _hg_sd("ROTATE OK attempt=%d host=%s mode=%s" %
                               (attempt, ep.split("/")[2], mode))
                        return dict(model)
                except Exception as e:
                    last_err = e
                    _hg_sd("SINGLE FAIL attempt=%d host=%s mode=%s err=%r" %
                           (attempt, ep.split("/")[2], mode, str(e)[:100]))
        if attempt == 0:
            try:
                model = _video_model(video_id, cfg)
                if isinstance(model, Mapping) and model:
                    _hg_sd("ROTATE OK attempt=0 via=multi")
                    return dict(model)
            except Exception as e:
                last_err = e
        try:
            time.sleep(0.15 * (attempt + 1))
        except Exception:
            pass
    raise last_err if last_err is not None else HongguoPluginError("video_model 空")


def _video_model_cached(video_id: str, config: Mapping[str, Any], _burst: bool = True) -> dict[str, Any]:
    """取该集的 video_model: 内存命中优先; 失败挂后台续试(修复版 _warm_burst 等价)。"""
    hit = _hg_model_get(video_id)
    if hit is not None:
        return hit
    # ★ 2026-12-13（对照官方 py/红果短剧.py 重定主通道）：App 通道(hiker/medusa)对
    #   video_model/v1 恒回空 200 —— 实测 _hg_model_try_rotating 白耗 4.07s 后抛
    #   「上游响应不是 JSON, Content-Length=0」，而 V5 签名通道 0.57s 就拿到 5 档。
    #   官方正是全程走 V5(其 _stream_session 冷启动实测 0.45s)。原先「先 App 后 V5」让
    #   每一集都先白耗 4s，冷启动建会话 5.2s 直接把**首集**拖过播放器 8s 读超时
    #   （第 2 集起因会话已缓存只需 0.3s，故表现为「第1集一直转圈/连接超时、后面能放」）。
    #   改为 V5 优先；V5 万一失手再回退原有 App 通道兜底，不丢任何路径。
    try:
        _m5 = _v5_model_fallback(video_id, config)
    except Exception as _v5e:
        _m5 = None
        _hg_sd("MODEL v5 first fail vid=%s err=%r" % (str(video_id)[-8:], _v5e))
    if _m5 and (_m5.get("video_list") or _m5.get("video_model")):
        _hg_model_put(video_id, _m5)
        _hg_sd("MODEL v5 first ok vid=%s rows=%d" % (
            str(video_id)[-8:], len(_m5.get("video_list") or [])))
        return _m5
    # ★ 2026-11-27: App 通道处于熔断期(连续空 200)时直接走 V5，省掉一轮注定失败的签名
    #   (实测每集能省 1~3s)。熔断仍按原逻辑自愈，V5 万一失手还会回到 App 通道再确认一次。
    if _hg_app_down():
        try:
            model = _v5_model_fallback(video_id, config)
        except Exception as _v5_err:
            _hg_sd("MODEL v5(down) fail vid=%s err=%r" % (str(video_id)[-8:], _v5_err))
        else:
            _hg_model_put(video_id, model)
            _hg_sd("MODEL v5 fast ok vid=%s rows=%d" % (
                str(video_id)[-8:], len(model.get("video_list") or [])))
            return model
    try:
        model = _hg_model_try_rotating(video_id, config)
    except Exception as _mod_err:
        # 空包计入 App 通道熔断: 连续 2 次后, 后面的集直接走 V5 快速通道
        # (否则每集都要先白等 2~3s 的签名轮换)
        try:
            _hg_app_fail(True)
        except Exception:
            pass
        # ★ 2026-11-27: App 通道(hiker/medusa 551)对 video_model/v1 只回 HTTP 200 + 0 字节,
        #   play-info 再回 400 protected_playback_unavailable —— 整条线路必然 502。
        #   此时改走 V5 签名通道(medusa v5 + 一次性匿名设备注册): 实测返回完整
        #   video_list(360p~1080p) + encrypt_info.spade_a, 字段与既有解码链路同构。
        try:
            model = _v5_model_fallback(video_id, config)
        except Exception as _v5_err:
            _hg_sd("MODEL v5 fail vid=%s err=%r" % (str(video_id)[-8:], _v5_err))
            if _burst:
                _hg_model_burst(video_id, config)
            raise _mod_err
        _hg_model_put(video_id, model)
        _hg_sd("MODEL v5 fallback ok vid=%s rows=%d" % (
            str(video_id)[-8:], len(model.get("video_list") or [])))
        return model
    _hg_model_put(video_id, model)
    try:
        _hg_app_ok()
    except Exception:
        pass
    return model


# ★ 2026-11-19 真机起播提速(真机探针实证, 见 TVBox 指南附录二 #19):
#   建会话的**串行闸门**。壳打开多季剧会对每条线路的第一集各调一次 playerContent,
#   于是一下有 6~11 路 `_stream_session_build` 同时跑。真机实测同一 vid:
#       并发时 model->done = **2.64s**, 空闲时只要 **0.28s**(总 0.50s) —— 差 5 倍。
#   根因是建会话里两段**纯 Python** 重活(_rewrite_moov / _sample_table)在低配
#   Android 上抢 GIL。串行后每路 0.3~0.5s, 全部建完的总时长反而更短。
#   只限「建会话」, 不影响播放期供数(_serve 是另一条路径)。
# ★ 2026-11-19 真机 A/B(指南附录二 #19): 闸门从 1 放宽到 4。
#   原值 1 会把**用户点的那一路**挡在壳的投机拉流后面 —— 真机实测用户那一路
#   build done=2.29s 里 1.86s 全是排队。放宽后同一场景 build done=0.21s。
#   保留 4 而不是完全放开: 壳开多季剧有 11 条线路, 不设上限会 11 路齐飞抢带宽。
_HG_BUILD_SEM = threading.BoundedSemaphore(4)


def _stream_session(video_id: str, config: Mapping[str, Any], quality: str = "1080",
                    cache: bool = True) -> Any:
    quality = quality if quality in _QUALITY_LINE_NAME_TO_Q else "1080"
    cache_key = "%s|%s" % (video_id, quality)
    _hg_sd("SESSION enter vid=%s q=%s" % (str(video_id)[-8:], quality))
    with _STREAM_LOCK:
        sessions = _STREAM_STATE["sessions"]
        for key in [key for key, item in sessions.items() if item.expired()]:
            sessions.pop(key, None)
        session = sessions.get(cache_key) if cache else None
    if session is not None:
        return session
    # ★ 预热线程与播放器可能同时建同一集: 用 in-flight 事件去重,
    #   避免对同一 vid 重复签名(服务端同设备同 vid 二次签名返回空 200)。
    with _HG_MODEL_LOCK:
        inflight = _HG_SESSION_INFLIGHT
        event = inflight.get(cache_key)
        leader = event is None
        if leader:
            event = threading.Event()
            inflight[cache_key] = event
    if not leader:
        try:
            event.wait(20.0)
        except Exception:
            pass
        with _STREAM_LOCK:
            got = _STREAM_STATE["sessions"].get(cache_key) if cache else None
        if got is not None:
            return got
        # 别人也没建成 -> 自己再来一次(可能只是刚好失败)
    try:
        _t_ss = time.time()
        # ★ 2026-11-19: 建会话串行(见 _HG_BUILD_SEM 处的真机实测依据)。
        #   超时 25s: 万一前面的路卡住, 后面的路不至于永久等不到。
        _got_build = False
        try:
            _t_gate = time.time()
            _got_build = _HG_BUILD_SEM.acquire(timeout=25.0)
            _hg_sd("SESSION gate wait=%.2f ok=%s" % (
                time.time() - _t_gate, _got_build))
        except Exception:
            _got_build = False
        try:
            _sess = _stream_session_build(video_id, config, quality, cache, cache_key)
        finally:
            if _got_build:
                try:
                    _HG_BUILD_SEM.release()
                except Exception:
                    pass
        _hg_sd("SESSION_BUILD done vid=%s q=%s t=%.2f" % (
            str(video_id)[-8:], quality, time.time() - _t_ss))
        return _sess
    finally:
        if leader:
            with _HG_MODEL_LOCK:
                _HG_SESSION_INFLIGHT.pop(cache_key, None)
            event.set()


def _hg_session_playable(session) -> bool:
    """会话能不能**真的出画面**: 有视轨 + 视轨编码在可解白名单内。

    判定不确定(解析不出 moov / 会话不带 moov)时一律放行, 绝不误杀可用线路。
    """
    try:
        moov = getattr(session, "moov_plain", None)
        if moov is None:
            return True
        if not _moov_has_video_track(moov):
            return False
        fourcc = _hg_moov_fourcc(moov)
        return (not fourcc) or (fourcc in _DECODABLE_ENTRIES)
    except Exception:
        return True


def _stream_session_build(video_id: str, config: Mapping[str, Any], quality: str,
                          cache: bool, cache_key: str) -> "_StreamSession":
    """按参考版(红果短剧(弹幕 显季)新_修复版)策略挑一条**确认能出画面**的流。

    旧实现直接取「首选档」就建会话: 该档若正好是 bytevc2(红果私有编码)或整条流
    没有视轨, 交出去就是「有声音没画面」, 只能等 _serve 事后发现再补救 —— 白建一次
    会话、白耗 1~3 秒。现在改成建会话前就逐档验码:

      1) 按清晰度顺序逐档尝试, bytevc2 档直接跳过(解了也只有声音);
      2) 每档先验 moov 有没有视轨, 再验视轨四字符码是否可解
         (加密流验解密后的 moov_plain, 未加密流验原始 moov);
      3) 目标档是 bytevc2 / 全部档位走不通 → fallback_api(codec_type=1) 直通兜底
         (该通道不受「每剧前 3 集」限制, 且是标准 hvc1/avc1)。
    """
    _hg_sd("SESSION_BUILD start vid=%s q=%s" % (video_id, quality))
    # ★ 2026-11-18 修正4(真机 `FX sign=1.83` 实证): 建会话（签名+探 moov）期间也要
    #   算"用户在等"。原来只在 playerContent 入口打时间戳, 而建会话在 _serve 线程里、
    #   日志停在 playerContent 那一刻 —— 预取的 1.5s 让路窗口随即过期, 于是预取解析
    #   SSR 页面时抢满 GIL, 用户这一路的签名从 0.05s 抖到 1.83s。
    try:
        _HG_USER_TS[0] = time.time()
    except Exception:
        pass
    _t_sb0 = time.time()
    model = _video_model_cached(video_id, config)
    try:
        _HG_USER_TS[0] = time.time()      # 拿到 model 后仍要继续焐住, 后续还要探 moov
    except Exception:
        pass
    # 分段计时: model(签名+play-info) 与 后续探 moov 分开看, 免得再盲猜慢在哪
    _hg_sd("SESSION_BUILD model vid=%s t=%.2f" % (video_id, time.time() - _t_sb0))
    _t_w = time.time()
    rows = _video_list_from_model(model)
    key_seed = _key_seed_from_model(model) or b""
    quality = quality if quality in _QUALITY_LINE_NAME_TO_Q else "1080"
    wanted = [quality] + [q for q in _QUALITY_ORDER if q != quality]
    seen_urls: set = set()
    reason = "播放模型没有可用清晰度"
    rejected = 0       # 已排除的档位数(无视轨 / 编码不可解)
    fetched = 0        # moov 探测次数上限, 避免一路试到 360 把首播拖长
    plain_tried = False
    # 兜底底线: 新逻辑只在找到「确认识别为可解编码」的流时优于旧版; 若整轮都拿不到
    # 可解流, 就退回旧版「bytevc2 + spade 建 CENC 会话」行为, 绝不把整条线路判死成
    # 『视频数据解析失败』。下面两路分别记录可复用的会话 / 待建参数。
    last_cenc = None            # 已建好的 CENC 会话(bytevc2 私有编码, 旧版可播)
    last_bytevc2 = None         # (url, spade, want): 待退回旧 CENC 路径时再建

    def _store(session):
        if cache:
            _session_cache_put(cache_key, session)
        return session

    def _cenc_build(u, sp, w):
        tot, ms, mv = _fetch_moov(u)
        return _StreamSession(u, derive_content_key(sp), tot, ms, mv)

    for want in wanted:
        _hg_sd("SB try q=%s dt=%.2f" % (want, _t_w - _t_sb0))
        try:
            _, item = _select_quality(rows, want)
        except Exception:
            continue
        if _hg_entry_is_bytevc2(item):
            # 点的那一档就是红果私有编码: 先试 fallback_api 同档直通保住所选清晰度
            if want == quality and not plain_tried:
                plain_tried = True
                try:
                    plain = _hg_plain_session(model, quality)
                except Exception:
                    plain = None
                if plain is not None:
                    return _store(plain)
            # 记一条 bytevc2 + spade 候选作兜底(旧版 CENC 路径能出画面), 不全盘丢弃
            if last_bytevc2 is None:
                try:
                    ru = _media_url(item)
                    if ru and key_seed:
                        try:
                            ru = _decrypt_spade_url_or_raw(ru, key_seed) or ru
                        except HongguoPluginError:
                            pass
                    if ru and ru.startswith("http") and _spade_value(item):
                        last_bytevc2 = (ru, _spade_value(item), want)
                except Exception:
                    pass
            reason = "该清晰度是 bytevc2，壳解不了 q=%s" % want
            continue
        url = _media_url(item)
        if not url:
            reason = "播放模型缺少地址 q=%s" % want
            continue
        if key_seed:
            try:
                # ★ 解密失败仍检查原始地址能否直连(§3.24 步 5)
                url = _decrypt_spade_url_or_raw(url, key_seed) or url
            except HongguoPluginError:
                pass
        if not url.startswith("http") or url in seen_urls:
            continue
        seen_urls.add(url)
        if fetched >= 4:
            reason = "已探测 4 档仍无可解编码"
            break
        fetched += 1
        _t_fm = time.time()
        try:
            total, moov_start, moov = _fetch_moov(url)
        except Exception as err:
            reason = "取 moov 失败 q=%s: %r" % (want, err)
            continue
        _hg_sd("SB moov q=%s dt=%.2f size=%d" % (want, time.time() - _t_fm, len(moov)))
        if not _moov_has_video_track(moov):
            reason = "该清晰度没有视轨 q=%s" % want
            rejected += 1
            if rejected >= 2:
                break
            continue
        spade = _spade_value(item)
        if spade:
            _t_ss = time.time()
            try:
                session = _StreamSession(url, derive_content_key(spade),
                                         total, moov_start, moov)
            except Exception as err:
                reason = "媒体会话创建失败 q=%s: %r" % (want, err)
                continue
            _hg_sd("SB sess q=%s dt=%.2f samples=%d" % (
                want, time.time() - _t_ss, len(session.samples)))
            # 解密后视轨编码可解(hvc1/hev1/avc1) -> 直接出, 这是最优路径
            _t_fc = time.time()
            fourcc = _hg_moov_fourcc(session.moov_plain)
            _hg_sd("SB fourcc q=%s dt=%.2f fc=%r" % (
                want, time.time() - _t_fc, fourcc))
            if fourcc and fourcc not in _DECODABLE_ENTRIES:
                # 私有编码(bv62 等): 当前壳解不了, 记成兜底候选, 继续找可解档,
                # 不要再把它当成「无解」直接判死。
                reason = ("视轨编码 %s 壳解不了 q=%s"
                          % (fourcc.decode("latin-1", "replace"), want))
                if last_cenc is None:
                    last_cenc = session
                continue
            _hg_sd("SB HIT q=%s" % want)
            return _store(session)
        # 无密钥 = 未加密直链: 编码得直接认得, 验过就原样直通
        fourcc = _hg_moov_fourcc(moov)
        if fourcc and fourcc not in _DECODABLE_ENTRIES:
            reason = "视轨编码 %s 壳解不了 q=%s" % (fourcc.decode("latin-1", "replace"), want)
            rejected += 1
            if rejected >= 2:
                break
            continue
        return _store(_PlainSession(url, total))
    # 全部档位走不通: fallback_api 直通兜底(低清在那边也是标准 hvc1/avc1)
    if not plain_tried:
        try:
            plain = _hg_plain_session(model, quality)
        except Exception:
            plain = None
        if plain is not None:
            return _store(plain)
    # ★ 直通只在「取 moov / 中段 206」这类瞬时失败上才可能为空; 这条兜底决定
    #   第 4 集起是「正常出画面」还是「误报需在红果App观看」, 值得再等一次。
    try:
        time.sleep(0.35)
    except Exception:
        pass
    try:
        plain = _hg_plain_session(model, quality)
    except Exception:
        plain = None
    if plain is not None:
        return _store(plain)
    # ★ 兜底底线: 退回旧版「bytevc2 + spade 建 CENC 会话」, 至少恢复可播(旧行为),
    #   不因为 fallback_api 取不到就把整条线路判死成『视频数据解析失败』。
    if last_cenc is not None:
        return _store(last_cenc)
    if last_bytevc2 is not None:
        ru, rspade, _rw = last_bytevc2
        try:
            return _store(_cenc_build(ru, rspade, _rw))
        except Exception as err:
            reason = "bytevc2 兜底 CENC 会话也建不起来: %r" % (err,)
    raise HongguoPluginError(reason)

# ============================================================================
# ★ 2026-10-28 播放链路换代: play-info(DASH 双轨 CENC) -> 单条普通 fMP4
# ----------------------------------------------------------------------------
# 旧 fqnovel 的 video_model / multi_video_model 已被上游整体封杀(空 200 静默丢弃),
# 改用官网自己的接口(免 App 签名):
#   POST https://hongguoduanju.com/api/video/protected/play-info
#        Origin/Referer = hongguoduanju.com
#        {"series_id":剧集ID, "item_id":分集ID, "definition":"720p"}
#   -> play_info{ main_url, backup_url, player_access_key, kid,
#                 init_range, index_range, first_moof_range, size, duration,
#                 audio{ 同结构 } }
# 实测要点(照做):
#   · 剧集ID 与分集ID 必须配套, 只给分集ID -> 403; 档位只认 480p/720p(1080p -> 400)。
#   · 媒体是 DASH 分轨(视频 h264 + 音频 mp4a), 各自 CENC 加密; init/index/first_moof
#     都是**闭区间绝对偏移**, 音频没有 first_moof_range, 由 sidx 末+1 推出。
#   · 密钥: player_access_key 经新版 deriveAccessKey(a=85,b=250, +popcount+21) 派生。
#   · 合成只做三件事: 搬 box / 改音频轨 track_ID / 改音频 trex; 不重编码、不重排时间
#     (CENC 就地等长, 故输出偏移 = 源分片大小累加, 无需逐样本映射)。
# ============================================================================
_PLAY_INFO_URL = "https://hongguoduanju.com/api/video/protected/play-info"
# 官网档位只认 480p / 720p; 1080p 会 400, 故高/中档统一收到 720p。
_PLAY_DEFINITION = {"1080": "720p", "720": "720p", "540": "720p",
                    "480": "480p", "360": "480p"}
# 单会话缓存分片数上限: 顺序观看每 1MB Range 只覆盖 1~2 个分片, 12 片(约 8~10MB)
# 足够消除重复拉取; 再大只是徒增内存(_STREAM_MAX_SESSIONS=4 会话并存)。
_DASH_FRAG_CACHE_MAX = 12
_DASH_BUILD_LOCK = threading.Lock()


def _str_range(text: Any) -> tuple[int, int]:
    """'1277-1824' -> (1277, 1824)。闭区间绝对偏移。"""
    match = re.match(r"^\s*(\d+)\s*-\s*(\d+)\s*$", str(text or ""))
    if not match:
        raise HongguoPluginError("非法媒体区间 %r" % (text,))
    return int(match.group(1)), int(match.group(2))


def _dbox_size(buf: bytes, pos: int) -> int:
    if pos < 0 or pos + 8 > len(buf):
        return 0
    size = struct.unpack(">I", buf[pos:pos + 4])[0]
    if size == 1:
        if pos + 16 > len(buf):
            return 0
        size = struct.unpack(">Q", buf[pos + 8:pos + 16])[0]
    return size


def _dfind(buf: bytes, fourcc: bytes, start: int, end: int | None = None):
    """size-walk 找子盒(避免字符串 .find 误命中), 返回 (pos, size)(pos 含 8 字节头) 或 None。"""
    if end is None:
        end = len(buf)
    pos = max(0, start)
    while pos + 8 <= end:
        size = _dbox_size(buf, pos)
        if size < 8:
            break
        if buf[pos + 4:pos + 8] == fourcc:
            return pos, size
        pos += size
    return None


def _dchildren(buf: bytes, start: int, end: int) -> list:
    out = []
    pos = max(0, start)
    while pos + 8 <= end:
        size = _dbox_size(buf, pos)
        if size < 8:
            break
        out.append((buf[pos + 4:pos + 8], pos, size))
        pos += size
    return out


def _dbody(buf: bytes, box) -> bytes:
    """取 box body(去 8 字节头); box 支持 (pos,size) 与 (fourcc,pos,size)。"""
    if not box:
        return b""
    if len(box) == 3:
        pos, size = box[1], box[2]
    else:
        pos, size = box[0], box[1]
    return buf[pos + 8:pos + size]


def derive_access_key(pak_b64: str) -> bytes:
    """新通道 deriveAccessKey: 与旧 derive_content_key 同族, 两处差异 ——
    种子 b=250(旧 246); 末步 +popcount(i)+21(旧 -21-popcount)。"""
    raw = _b64(pak_b64)
    if len(raw) < 4:
        raise HongguoPluginError("player_access_key 太短")
    v8 = len(raw) - (raw[0] ^ raw[1] ^ raw[2]) + 47
    if v8 <= 0 or 1 + v8 > len(raw):
        v8 = len(raw) - 1
    if v8 < 33:
        raise HongguoPluginError("player_access_key 长度异常")
    value = bytearray(raw[1:1 + v8])
    va, vb = 85, 250
    for index in range(v8):
        previous = va if index & 1 else vb
        if index & 1:
            va = value[index]
        else:
            vb = value[index]
        value[index] = ((previous ^ value[index]) + bin(index).count("1") + 21) & 0xFF
    try:
        return binascii.unhexlify(bytes(value[1:33]).decode("ascii"))
    except (ValueError, binascii.Error) as exc:
        raise HongguoPluginError("player_access_key 密钥材料无效") from exc


def _dash_sidx(buf: bytes, sidx_start: int, sidx_size: int):
    """解析 sidx, 返回 (first_offset, [片段大小...])。
    片段绝对起点 = abs_base + sidx_start + sidx_size + first_offset + 前面累计。"""
    body = buf[sidx_start + 8:sidx_start + sidx_size]
    if len(body) < 12:
        raise HongguoPluginError("sidx 过短")
    ver = body[0]
    pos = 12  # version+flags(4) + reference_ID(4) + timescale(4)
    if ver == 1:
        pos += 8  # earliest_presentation_time(8)
        first_offset = struct.unpack(">Q", body[pos:pos + 8])[0]
        pos += 8
    else:
        pos += 4  # earliest_presentation_time(4)
        first_offset = struct.unpack(">I", body[pos:pos + 4])[0]
        pos += 4
    pos += 2  # reserved
    ref_count = struct.unpack(">H", body[pos:pos + 2])[0]
    pos += 2
    sizes = []
    for _ in range(ref_count):
        packed = struct.unpack(">I", body[pos:pos + 4])[0]
        pos += 4
        pos += 4  # subsegment_duration
        pos += 4  # SAP
        sizes.append(packed & 0x7FFFFFFF)
    return first_offset, sizes


def _dash_segments(buf: bytes, sidx_start: int, sidx_size: int, abs_base: int = 0):
    """由 sidx 推出各分片的 (绝对起点, 大小)。"""
    first_offset, sizes = _dash_sidx(buf, sidx_start, sidx_size)
    cursor = abs_base + sidx_start + sidx_size + first_offset
    segments = []
    for size in sizes:
        segments.append((cursor, size))
        cursor += size
    return segments


def _dash_segments_from_index(idx_buf: bytes, idx_abs_start: int):
    box = _dfind(idx_buf, b"sidx", 0, len(idx_buf))
    if box is None:
        raise HongguoPluginError("DASH index 段缺少 sidx")
    return _dash_segments(idx_buf, box[0], box[1], idx_abs_start)


def _dash_decrypt_fragment(buf: bytes, moof_start: int, key: bytes):
    """解密单个分片(moof 起点), 返回 (moof 原样字节, 已解密 mdat 含头部, track_id)。
    多 trun / 多样本 / 子样本(带明文段)通吃。"""
    moof_size = _dbox_size(buf, moof_start)
    if moof_size < 8:
        raise HongguoPluginError("DASH 分片 moof 越界")
    moof_end = moof_start + moof_size
    moof_bytes = bytes(buf[moof_start:moof_end])
    traf = _dfind(buf, b"traf", moof_start + 8, moof_end)
    if traf is None:
        raise HongguoPluginError("DASH 分片缺少 traf")
    tp, ts = traf[0], traf[1]
    tfhd_box = _dfind(buf, b"tfhd", tp + 8, tp + ts)
    if tfhd_box is None:
        raise HongguoPluginError("DASH 分片缺少 tfhd")
    tfhd_body = _dbody(buf, tfhd_box)
    track_id = struct.unpack(">I", tfhd_body[4:8])[0]
    truns = [c for c in _dchildren(buf, tp + 8, tp + ts) if c[0] == b"trun"]
    # --- senc: 每个样本的 IV 与(可选的)子样本表 ---
    ivs = []
    subs = []
    senc_box = _dfind(buf, b"senc", tp + 8, tp + ts)
    if senc_box is not None:
        sb = _dbody(buf, senc_box)
        sflags = struct.unpack(">I", sb[:4])[0] & 0xFFFFFF
        iv_size = (sflags >> 4) & 0xFF or 16
        scount = struct.unpack(">I", sb[4:8])[0]
        cursor = 8
        for _ in range(scount):
            ivs.append(sb[cursor:cursor + iv_size])
            cursor += iv_size
            if sflags & 0x2:
                nsub = struct.unpack(">H", sb[cursor:cursor + 2])[0]
                cursor += 2
                table = []
                for _ in range(nsub):
                    clear = struct.unpack(">H", sb[cursor:cursor + 2])[0]
                    cursor += 2
                    enc = struct.unpack(">I", sb[cursor:cursor + 4])[0]
                    cursor += 4
                    table.append((clear, enc))
                subs.append(table)
            else:
                subs.append(None)
    # --- trun: 各样本大小与在 mdat 内的绝对起点 ---
    samples = []
    for trun in truns:
        tb = _dbody(buf, trun)
        tflags = struct.unpack(">I", tb[:4])[0] & 0xFFFFFF
        amount = struct.unpack(">I", tb[4:8])[0]
        off = 8
        data_offset = 0
        if tflags & 0x000001:
            data_offset = struct.unpack(">i", tb[off:off + 4])[0]
            off += 4
        if tflags & 0x000004:
            off += 4  # first_sample_flags
        sizes = []
        for _ in range(amount):
            if tflags & 0x000100:
                off += 4  # sample_duration
            size = 0
            if tflags & 0x000200:
                size = struct.unpack(">I", tb[off:off + 4])[0]
                off += 4
            if tflags & 0x000400:
                off += 4  # sample_flags
            if tflags & 0x000800:
                off += 4  # sample_composition_time_offset(视频 trun 实测置位!)
            sizes.append(size)
        cursor = moof_start + data_offset
        for size in sizes:
            samples.append((size, cursor))
            cursor += size
    mdat = _dfind(buf, b"mdat", moof_end, moof_end + 16)
    if mdat is None:
        raise HongguoPluginError("DASH 分片缺少 mdat")
    mp, ms = mdat[0], mdat[1]
    mdat_full = bytearray(buf[mp:mp + ms])
    payload = mp + 8  # mdat payload 在文件内的起点
    for idx, (size, abs_off) in enumerate(samples):
        if not ivs or idx >= len(ivs):
            break
        rel = abs_off - payload
        if rel < 0 or rel + size > ms - 8:
            continue
        iv = (ivs[idx] + b"\x00" * 16)[:16]
        table = subs[idx] if idx < len(subs) else None
        if table is None:
            mdat_full[8 + rel:8 + rel + size] = _aes_ctr_decrypt(
                key, iv, bytes(mdat_full[8 + rel:8 + rel + size]))
        else:
            pos = rel
            for clear, enc in table:
                pos += clear  # 明文段原样保留(就地)
                if enc:
                    seg = bytes(mdat_full[8 + pos:8 + pos + enc])
                    if len(seg) < enc:
                        break
                    mdat_full[8 + pos:8 + pos + enc] = _aes_ctr_decrypt(key, iv, seg)
                    blocks = (enc + 15) // 16
                    value = int.from_bytes(iv[8:16], "big") + blocks
                    iv = iv[:8] + (value & 0xFFFFFFFFFFFFFFFF).to_bytes(8, "big")
                pos += enc
    return moof_bytes, bytes(mdat_full), track_id


def _dash_set_trak_tid(trak_full: bytes, tid: int) -> bytes:
    """改写一条 trak 的 tkhd.track_ID(长度不变, 原地)。"""
    buf = bytearray(trak_full)
    box = _dfind(buf, b"tkhd", 8, len(buf))
    if box is None:
        raise HongguoPluginError("DASH trak 缺少 tkhd")
    body = bytearray(_dbody(buf, box))
    offset = 20 if body[0] == 1 else 12
    struct.pack_into(">I", body, offset, tid)
    buf[box[0] + 8:box[0] + 8 + len(body)] = body
    return bytes(buf)


def _dash_set_moof_tid(moof: bytes, tid: int) -> bytes:
    """改写一个分片 moof 里 tfhd.track_ID(长度不变, 原地)。"""
    if moof[4:8] != b"moof":
        return moof
    traf = _dfind(moof, b"traf", 8, len(moof))
    if traf is None:
        return moof
    tfhd = _dfind(moof, b"tfhd", traf[0] + 8, traf[0] + traf[1])
    if tfhd is None:
        return moof
    buf = bytearray(moof)
    struct.pack_into(">I", buf, tfhd[0] + 8 + 4, tid)  # tfhd body: ver/flags(4)+track_ID(4)
    return bytes(buf)


def _dash_build_moov(v_moov: bytes, a_moov: bytes) -> bytes:
    """把视频 moov 与音频 moov 合成为一个含 2 条 trak 的 moov(视频轨 ID=1, 音频轨 ID=2)。"""
    v_ch = _dchildren(v_moov, 8, len(v_moov))
    a_ch = _dchildren(a_moov, 8, len(a_moov))
    v_mvhd = next((c for c in v_ch if c[0] == b"mvhd"), None)
    v_trak = next((c for c in v_ch if c[0] == b"trak"), None)
    v_mvex = next((c for c in v_ch if c[0] == b"mvex"), None)
    a_trak = next((c for c in a_ch if c[0] == b"trak"), None)
    a_mvex = next((c for c in a_ch if c[0] == b"mvex"), None)
    if not (v_mvhd and v_trak and v_mvex and a_trak and a_mvex):
        raise HongguoPluginError("DASH moov 结构异常")
    a_trex = _dfind(a_moov, b"trex", a_mvex[1] + 8, a_mvex[1] + a_mvex[2])
    v_trex = _dfind(v_moov, b"trex", v_mvex[1] + 8, v_mvex[1] + v_mvex[2])
    if a_trex is None or v_trex is None:
        raise HongguoPluginError("DASH trex 缺失")
    # 两条轨各自生成时 track_ID 都可能是 1, 合进一个 moov 会撞车 -> 视频强制 1、音频强制 2
    vtrak_bytes = _dash_set_trak_tid(v_moov[v_trak[1]:v_trak[1] + v_trak[2]], 1)
    atrak_buf = _dash_set_trak_tid(a_moov[a_trak[1]:a_trak[1] + a_trak[2]], 2)
    atrex_body = bytearray(_dbody(a_moov, a_trex))
    struct.pack_into(">I", atrex_body, 4, 2)  # trex body: version/flags(4) + track_ID(4)
    # 重组 mvex: 视频原有 trex + 新音频 trex
    vmvex_ch = _dchildren(v_moov, v_mvex[1] + 8, v_mvex[1] + v_mvex[2])
    new_mvex_body = b"".join(
        v_moov[c[1]:c[1] + c[2]] for c in vmvex_ch if c[0] != b"trex")
    new_mvex_body += v_moov[v_trex[0]:v_trex[0] + v_trex[1]]
    new_mvex_body += struct.pack(">I", 8 + len(atrex_body)) + b"trex" + bytes(atrex_body)
    new_mvex = struct.pack(">I", 8 + len(new_mvex_body)) + b"mvex" + new_mvex_body
    other = b"".join(
        v_moov[c[1]:c[1] + c[2]] for c in v_ch
        if c[0] not in (b"mvhd", b"trak", b"mvex"))
    body = bytearray()
    body += v_moov[v_mvhd[1]:v_mvhd[1] + v_mvhd[2]]
    body += vtrak_bytes
    body += atrak_buf
    body += new_mvex
    body += other
    struct.pack_into(">I", body, v_mvhd[2] - 4, 3)  # mvhd next_track_ID = 3
    return struct.pack(">I", 8 + len(body)) + b"moov" + bytes(body)


def _dash_fetch(urls, start: int, end: int) -> bytes:
    """按序尝试多个 CDN 地址拉一段闭区间(**keep-alive 池化连接**)。

    会话建立时要抓 43+43 个分片的 moof, 每个都是独立小请求。旧实现走
    _range_get -> _gget -> urllib, 每次新建 TLS 连接: 实测 86 个请求 3.0~6.6s,
    且连续新建连接还会被 CDN 惩罚(第二轮更慢)。复用 _hg_pooled_get 的
    host 连接池后同一批只需 0.3~1.1s。"""
    want = end - start + 1
    headers = dict(MEDIA_HEADERS)
    headers["Range"] = "bytes=%d-%d" % (start, end)
    last: Exception | None = None
    for url in urls:
        try:
            response = _hg_pooled_get(url, headers=headers, timeout=60)
        except Exception as error:  # noqa: BLE001 - 换备用地址
            last = error
            continue
        body = response.content or b""
        if len(body) >= want:
            return body[:want]
        last = HongguoPluginError("DASH 区间长度不足 %d/%d" % (len(body), want))
    raise last or HongguoPluginError("DASH 区间读取失败")


def _dash_urls(entry: Mapping[str, Any]) -> list:
    """DASH 分片地址: 主地址 + 全部备用 URL(§3.24 步 5)。"""
    return _media_urls(entry)


def _dash_check_first(entry: Mapping[str, Any], segments) -> None:
    """若给了 first_moof_range, 校验 sidx 推出的首片段偏移与之一致(防上游改版)。"""
    text = entry.get("first_moof_range")
    if not text or not segments:
        return
    try:
        start, _end = _str_range(text)
    except HongguoPluginError:
        return
    if segments[0][0] != start:
        raise HongguoPluginError(
            "DASH 首片段偏移不符(%d!=%d)" % (segments[0][0], start))


# ============================================================================
# DASH 分片 -> **渐进式 MP4**(完整 stbl 采样表)
# ----------------------------------------------------------------------------
# 为什么要重建成渐进式: ffmpeg/IJK 系播放器对 fragmented MP4 **不信任 mvhd/mehd 的时长**,
# 必须把分片扫一遍才能算总时长。本地流是边解密边喂的, 扫描来不及 -> 只按已读到的分片
# 报时长(实测 5s/10s/15s), 播放器就把整集当"不足10秒"播完。写成带 stbl 的普通 MP4 后,
# 时长与索引都从 moov 里直接读到, 不用扫描(离线验证: 只放 3 组分片、stbl 写全 43 组,
# ffmpeg 仍报 211.833s)。
# 采样表来源: 各分片 moof 的 trun/tfhd/trex(只需 moof 本身, 约 5KB/片)。
# ============================================================================
def _dash_box(box_type: bytes, body: bytes) -> bytes:
    return struct.pack(">I", 8 + len(body)) + box_type + body


def _dash_full_box(box_type: bytes, version: int, flags: int, body: bytes) -> bytes:
    return _dash_box(box_type, bytes([version]) + flags.to_bytes(3, "big") + body)


def _dash_trex_defaults(moov: bytes):
    """视频/音频 moov 的 trex 默认值: (sample_duration, sample_size, sample_flags)。"""
    mvex = _dfind(moov, b"mvex", 8, len(moov))
    if mvex is None:
        return (0, 0, 0)
    trex = _dfind(moov, b"trex", mvex[0] + 8, mvex[0] + mvex[1])
    if trex is None:
        return (0, 0, 0)
    body = _dbody(moov, trex)
    if len(body) < 20:
        return (0, 0, 0)
    return struct.unpack(">III", body[8:20])


def _dash_moof_table(buf: bytes, moof_start: int, trex_defaults) -> tuple:
    """解析一个分片的 moof, 返回 (采样列表[(size, dur, cts)], moof 长度)。
    采样列表按解码顺序; 每片首个采样即 SAP(见 sidx), 供 stss 判定。"""
    moof_size = _dbox_size(buf, moof_start)
    if moof_size < 8:
        raise HongguoPluginError("DASH moof 越界")
    moof_end = moof_start + moof_size
    traf = _dfind(buf, b"traf", moof_start + 8, moof_end)
    if traf is None:
        raise HongguoPluginError("DASH moof 缺少 traf")
    tp, ts = traf[0], traf[1]
    tfhd_box = _dfind(buf, b"tfhd", tp + 8, tp + ts)
    if tfhd_box is None:
        raise HongguoPluginError("DASH moof 缺少 tfhd")
    tfhd = _dbody(buf, tfhd_box)
    tf_flags = struct.unpack(">I", tfhd[:4])[0] & 0xFFFFFF
    pos = 8
    if tf_flags & 0x000001:
        pos += 8
    if tf_flags & 0x000002:
        pos += 4
    default_dur = default_size = 0
    if tf_flags & 0x000008:
        default_dur = struct.unpack(">I", tfhd[pos:pos + 4])[0]
        pos += 4
    if tf_flags & 0x000010:
        default_size = struct.unpack(">I", tfhd[pos:pos + 4])[0]
        pos += 4
    trex_dur, trex_size, _trex_flags = trex_defaults
    samples = []
    for run in [c for c in _dchildren(buf, tp + 8, tp + ts) if c[0] == b"trun"]:
        body = _dbody(buf, run)
        flags = struct.unpack(">I", body[:4])[0] & 0xFFFFFF
        count = struct.unpack(">I", body[4:8])[0]
        off = 8
        if flags & 0x001:
            off += 4
        if flags & 0x004:
            off += 4
        for _ in range(count):
            duration = 0
            if flags & 0x100:
                duration = struct.unpack(">I", body[off:off + 4])[0]
                off += 4
            size = 0
            if flags & 0x200:
                size = struct.unpack(">I", body[off:off + 4])[0]
                off += 4
            if flags & 0x400:
                off += 4
            cts = 0
            if flags & 0x800:
                cts = struct.unpack(">i", body[off:off + 4])[0]
                off += 4
            samples.append((size or default_size or trex_size,
                            duration or default_dur or trex_dur, cts))
    return samples, moof_size


def _dash_fetch_moofs(urls, segs, trex_defaults, workers: int = 8) -> list:
    """并行抓取每个分片的 moof 头(约 5KB), 返回 [(采样列表, moof 长度)]。

    会话建立时一次性拿到全片采样表, 之后供流只需按分片取数据。"""
    out = [None] * len(segs)
    lock = threading.Lock()

    def work(index):
        start, size = segs[index]
        try:
            head = _dash_fetch(urls, start, min(start + 8191, start + size - 1))
            moof_size = _dbox_size(head, 0)
            if moof_size <= 0:
                raise HongguoPluginError("DASH 分片头异常")
            if moof_size + 8 > len(head):
                head = _dash_fetch(urls, start, min(start + moof_size - 1, start + size - 1))
            table = _dash_moof_table(head, 0, trex_defaults)
            with lock:
                out[index] = table
        except Exception:  # noqa: BLE001 - 汇总后统一报错
            with lock:
                out[index] = None

    threads = []
    for index in range(len(segs)):
        while True:
            live = [t for t in threads if t.is_alive()]
            if len(live) < workers:
                break
            time.sleep(0.02)
        thread = threading.Thread(target=work, args=(index,), name="hg-moof-%d" % index)
        thread.daemon = True
        thread.start()
        threads.append(thread)
    for thread in threads:
        thread.join(timeout=30)
    if any(item is None for item in out):
        raise HongguoPluginError("DASH 采样表抓取失败")
    return out


def _dash_stbl(stsd_box: bytes, tables, offsets, is_video: bool) -> bytes:
    """按采样表构造 stbl(stsd 沿用原轨, 仅替换成明文编码类型)。"""
    sizes, durs, ctss, sync = [], [], [], []
    for chunk_index, table in enumerate(tables):
        for sample_index, (size, duration, cts) in enumerate(table):
            sizes.append(size)
            durs.append(duration)
            ctss.append(cts)
            # 每个分片的首个采样是 SAP(sidx 里的 starts_with_SAP); 音频全同步
            sync.append(True if not is_video else sample_index == 0)
    runs = []
    for duration in durs:
        if runs and runs[-1][1] == duration:
            runs[-1][0] += 1
        else:
            runs.append([1, duration])
    stts = _dash_full_box(b"stts", 0, 0, struct.pack(">I", len(runs))
                          + b"".join(struct.pack(">II", n, d) for n, d in runs))
    stss = b""
    if is_video and not all(sync):
        points = [i + 1 for i, flag in enumerate(sync) if flag]
        stss = _dash_full_box(b"stss", 0, 0, struct.pack(">I", len(points))
                              + b"".join(struct.pack(">I", i) for i in points))
    ctts = b""
    if any(ctss):
        negative = any(c < 0 for c in ctss)
        runs = []
        for cts in ctss:
            if runs and runs[-1][1] == cts:
                runs[-1][0] += 1
            else:
                runs.append([1, cts])
        if negative:
            body = struct.pack(">I", len(runs)) + b"".join(
                struct.pack(">Ii", n, c) for n, c in runs)
            ctts = _dash_full_box(b"ctts", 1, 0, body)
        else:
            body = struct.pack(">I", len(runs)) + b"".join(
                struct.pack(">II", n, c) for n, c in runs)
            ctts = _dash_full_box(b"ctts", 0, 0, body)
    stsz = _dash_full_box(b"stsz", 0, 0, struct.pack(">II", 0, len(sizes))
                          + b"".join(struct.pack(">I", s) for s in sizes))
    entries, previous = [], None
    for index, table in enumerate(tables):
        count = len(table)
        if count != previous:
            entries.append((index + 1, count, 1))
            previous = count
    stsc = _dash_full_box(b"stsc", 0, 0, struct.pack(">I", len(entries))
                          + b"".join(struct.pack(">III", a, b, c) for a, b, c in entries))
    if offsets and max(offsets) > 0xFFFFFFFF:
        stco = _dash_full_box(b"co64", 0, 0, struct.pack(">I", len(offsets))
                              + b"".join(struct.pack(">Q", o) for o in offsets))
    else:
        stco = _dash_full_box(b"stco", 0, 0, struct.pack(">I", len(offsets))
                              + b"".join(struct.pack(">I", o) for o in offsets))
    return _dash_box(b"stbl", stsd_box + stts + stss + ctts + stsz + stsc + stco)


def _dash_restore_codecs(trak: bytes) -> bytes:
    """encv->avc1 / enca->mp4a, sinf->free(等长占位); 数据已解密, 不再需要加密信息。"""
    buf = bytearray(trak)
    for encrypted, plain in ((b"encv", b"avc1"), (b"enca", b"mp4a")):
        position = 0
        while True:
            found = buf.find(encrypted, position)
            if found < 0:
                break
            buf[found:found + 4] = plain
            position = found + 4
    _replace_sinf(buf)
    return bytes(buf)


def _dash_build_trak(trak: bytes, tables, offsets, is_video: bool) -> tuple:
    """把一条 trak 的 stbl 换成完整采样表, 返回 (新 trak 字节, 媒体时长, 时间基)。"""
    buf = bytearray(_dash_restore_codecs(trak))
    mdia = _dfind(buf, b"mdia", 8, len(buf))
    if mdia is None:
        raise HongguoPluginError("DASH trak 缺少 mdia")
    minf = _dfind(buf, b"minf", mdia[0] + 8, mdia[0] + mdia[1])
    stbl = _dfind(buf, b"stbl", minf[0] + 8, minf[0] + minf[1]) if minf else None
    if stbl is None:
        raise HongguoPluginError("DASH trak 缺少 stbl")
    stsd = _dfind(buf, b"stsd", stbl[0] + 8, stbl[0] + stbl[1])
    mdhd = _dfind(buf, b"mdhd", mdia[0] + 8, mdia[0] + mdia[1])
    if stsd is None or mdhd is None:
        raise HongguoPluginError("DASH trak 缺少 stsd/mdhd")
    stsd_box = bytes(buf[stsd[0]:stsd[0] + stsd[1]])
    mdhd_body = _dbody(buf, mdhd)
    timescale = (struct.unpack(">I", mdhd_body[20:24])[0] if mdhd_body[0] == 1
                 else struct.unpack(">I", mdhd_body[12:16])[0])
    if not timescale:
        raise HongguoPluginError("DASH mdhd 时间基为 0")
    duration = sum(sample[1] for table in tables for sample in table)
    new_stbl = _dash_stbl(stsd_box, tables, offsets, is_video)
    delta = len(new_stbl) - stbl[1]
    result = bytearray(bytes(buf[:stbl[0]]) + new_stbl + bytes(buf[stbl[0] + stbl[1]:]))
    # stbl 体积变了: trak/mdia/minf 三层的 size 都要跟着改, 否则盒子结构坏掉
    for pos in (0, mdia[0], minf[0]):
        old = struct.unpack(">I", result[pos:pos + 4])[0]
        struct.pack_into(">I", result, pos, old + delta)
    # mdhd 在 mdia 里面, 必须按 mdia 范围找(直接扫 trak 子盒会跳过 mdia 找不到)
    mdia2 = _dfind(result, b"mdia", 8, len(result))
    mdhd2 = _dfind(result, b"mdhd", mdia2[0] + 8, mdia2[0] + mdia2[1]) if mdia2 else None
    if mdhd2 is not None:
        body = bytearray(_dbody(result, mdhd2))
        if body[0] == 1:
            struct.pack_into(">Q", body, 24, duration)
        else:
            struct.pack_into(">I", body, 16, duration)
        result[mdhd2[0] + 8:mdhd2[0] + 8 + len(body)] = body
    return bytes(result), duration, timescale


def _dash_build_progressive_moov(v_moov: bytes, a_moov: bytes, v_tables, a_tables,
                                 v_offsets, a_offsets) -> tuple:
    """合成渐进式 moov(两条 trak + 完整采样表, 无 mvex), 返回 (moov, 时长秒)。"""
    v_trak_box = _dfind(v_moov, b"trak", 8, len(v_moov))
    a_trak_box = _dfind(a_moov, b"trak", 8, len(a_moov))
    v_mvhd_box = _dfind(v_moov, b"mvhd", 8, len(v_moov))
    if v_trak_box is None or a_trak_box is None or v_mvhd_box is None:
        raise HongguoPluginError("DASH moov 结构异常")
    v_trak, v_dur, v_ts = _dash_build_trak(
        v_moov[v_trak_box[0]:v_trak_box[0] + v_trak_box[1]], v_tables, v_offsets, True)
    a_trak, a_dur, a_ts = _dash_build_trak(
        a_moov[a_trak_box[0]:a_trak_box[0] + a_trak_box[1]], a_tables, a_offsets, False)
    mvhd = bytearray(_dbody(v_moov, v_mvhd_box))
    timescale = struct.unpack(">I", mvhd[12:16])[0] if mvhd[0] == 0 else \
        struct.unpack(">I", mvhd[20:24])[0]
    if not timescale:
        timescale = 1000
    seconds = max(v_dur / float(v_ts or 1), a_dur / float(a_ts or 1))
    if mvhd[0] == 1:
        struct.pack_into(">Q", mvhd, 24, int(seconds * timescale))
    else:
        struct.pack_into(">I", mvhd, 16, int(seconds * timescale))
    struct.pack_into(">I", mvhd, len(mvhd) - 4, 3)  # next_track_ID
    # tkhd 时长(电影时间基)也写对, 播放器进度条才准
    def patch_tkhd(trak_bytes: bytes) -> bytes:
        buf = bytearray(trak_bytes)
        tkhd = _dfind(buf, b"tkhd", 8, len(buf))
        if tkhd is None:
            return trak_bytes
        body = bytearray(_dbody(buf, tkhd))
        value = int(seconds * timescale)
        if body and body[0] == 1:
            struct.pack_into(">Q", body, 28, value)
        elif len(body) >= 24:
            struct.pack_into(">I", body, 20, value)
        else:
            return trak_bytes
        buf[tkhd[0] + 8:tkhd[0] + 8 + len(body)] = body
        return bytes(buf)

    v_trak = patch_tkhd(v_trak)
    a_trak = patch_tkhd(a_trak)
    other = b""
    for child in _dchildren(v_moov, 8, len(v_moov)):
        if child[0] not in (b"mvhd", b"trak", b"mvex"):
            other += v_moov[child[1]:child[1] + child[2]]
    moov = _dash_box(b"moov", _dash_box(b"mvhd", bytes(mvhd)) + v_trak + a_trak + other)
    return moov, seconds


class _DashSession:
    """DASH 双轨 CENC -> 单条普通 MP4 的本地供流会话。

    输出布局: [ftyp+moov(完整采样表)+mdat头] 之后按 v0,a0,v1,a1… 交错排列各分片的
    媒体数据(音画同步推进), 分片按需拉取+解密并缓存。CENC 就地等长, 故输出偏移可由
    分片大小直接累加。"""

    def __init__(self, v_urls, a_urls, v_key, a_key, v_segs, a_segs, prefix):
        # segs 元素: (源分片起点, 源分片长度, 输出用媒体数据长度) —— 输出不再带 moof, 只留 mdat 载荷
        self.v_urls = list(v_urls)
        self.a_urls = list(a_urls)
        self.v_key = v_key
        self.a_key = a_key
        self.v_segs = list(v_segs)
        self.a_segs = list(a_segs)
        self.prefix = bytes(prefix)
        self.created = time.time()
        self._lock = threading.RLock()
        self._warming = False
        self._cache: dict = {}
        self._cache_order: list = []
        order = []
        nv, na = len(self.v_segs), len(self.a_segs)
        for i in range(max(nv, na)):
            if i < nv:
                order.append(("v", i))
            if i < na:
                order.append(("a", i))
        parts = [(0, len(self.prefix), "", -1)]
        cursor = len(self.prefix)
        for track, idx in order:
            segs = self.v_segs if track == "v" else self.a_segs
            size = segs[idx][2]
            parts.append((cursor, cursor + size, track, idx))
            cursor += size
        self._parts = parts
        self.total = cursor

    def expired(self) -> bool:
        return time.time() - self.created > _STREAM_TTL_SECONDS

    def _fragment(self, track: str, idx: int) -> bytes:
        key = (track, idx)
        with self._lock:
            cached = self._cache.get(key)
        if cached is not None:
            return cached
        segs = self.v_segs if track == "v" else self.a_segs
        urls = self.v_urls if track == "v" else self.a_urls
        content_key = self.v_key if track == "v" else self.a_key
        start, size, payload = segs[idx]
        raw = b""
        last: Exception | None = None
        for url in urls:
            try:
                raw, _total = _range_get(url, start, start + size - 1)
            except Exception as error:  # noqa: BLE001 - 换备用地址
                last = error
                continue
            if len(raw) >= size:
                break
            last = HongguoPluginError("DASH 分片长度不足 %d/%d" % (len(raw), size))
        if len(raw) < size:
            raise last or HongguoPluginError("DASH 分片读取失败")
        _moof_bytes, mdat_full, _tid = _dash_decrypt_fragment(raw, 0, content_key)
        # 渐进式输出: 丢掉 moof(索引已在 moov 的 stbl 里), 只保留解密的 mdat 载荷
        data = mdat_full[8:] if mdat_full[4:8] == b"mdat" else mdat_full[8:]
        if len(data) != payload:  # 结构自检: 长度必须与采样表一致, 否则整条流会错位
            raise HongguoPluginError("DASH 分片长度异常 %d/%d" % (len(data), payload))
        with self._lock:
            if key not in self._cache:
                if len(self._cache_order) >= _DASH_FRAG_CACHE_MAX:
                    self._cache.pop(self._cache_order.pop(0), None)
                self._cache_order.append(key)
            self._cache[key] = data
        return data

    def read_range(self, start: int, end: int) -> bytes:
        out = bytearray()
        for out_start, out_end, track, idx in self._parts:
            if out_end <= start or out_start > end:
                continue
            data = self._fragment(track, idx) if track else self.prefix
            lo = max(start, out_start) - out_start
            hi = min(end, out_end - 1) - out_start + 1
            out += data[lo:hi]
        return bytes(out)

    def iter_range(self, start: int, end: int, block: int = 64 * 1024):
        """按 parts 顺序**边解密边产出** [start,end] 的数据块(不整体缓冲整段)。

        旧实现用 read_range 一次读满再把整段交给播放器, 只适合 1MB 的小段;
        现在单次响应要给到分片末尾, 整段 30MB 缓冲既费内存又让首字节变晚。"""
        for out_start, out_end, track, idx in self._parts:
            if out_end <= start or out_start > end:
                continue
            data = self._fragment(track, idx) if track else self.prefix
            lo = max(start, out_start) - out_start
            hi = min(end, out_end - 1) - out_start + 1
            chunk = data[lo:hi]
            for i in range(0, len(chunk), block):
                yield chunk[i:i + block]

    def warm_ahead(self, start: int, count: int = 3) -> None:
        """后台预解密紧随 start 的 count 个分片(与写 socket 并行)。

        纯 Python AES 下单个 750KB 分片约 1.5~2s, 若不预取, 播放器读到这里就得干等;
        预取线程填缓存后, 主写入线程直接命中 _cache, 段间不再出现停顿。"""
        todo = []
        for out_start, out_end, track, idx in self._parts:
            if not track or out_end <= start:
                continue
            if (track, idx) in self._cache:
                continue
            todo.append((track, idx))
            if len(todo) >= count:
                break
        if not todo:
            return
        with self._lock:
            if getattr(self, "_warming", False):
                return
            self._warming = True

        def run():
            try:
                for track, idx in todo:
                    try:
                        self._fragment(track, idx)
                    except Exception:
                        return
            finally:
                with self._lock:
                    self._warming = False

        thread = threading.Thread(target=run, name="hg-dash-warm")
        thread.daemon = True
        thread.start()


_PLAY_OPENER = None
_PLAY_CLIENT_LOCK = threading.Lock()
_PLAY_WARMED: set = set()
# 限流负缓存: play-info 连着 403 说明本机 IP 进了封禁窗口, 这段时间内只试一次、
# 快速失败 —— 否则每切一集都要重试 3 次 + 退避 4s, 播放器每集都卡 5~7s 才报错。
_PLAY_BLOCKED_UNTIL = 0.0
_PLAY_BLOCKED_SECONDS = 20.0
# ★★ 锁集缓存(2026-10-31 实测定位「切其他集播不出/线路连接失败」的真正主因):
#   红果网页版对每部剧只免费放前 `_HG_FREE_EPISODES` 集, 第 4 集起 play-info 一律回
#   403 {"error":"protected_playback_unavailable"} —— 与签名/cookie/画质/限流都无关
#   (静置 60s 后单次请求 ep4/ep5 依旧 403, 而同一集连发 6 次全部 200, 故可排除限流)。
#   旧实现把这种 403 当"取流失败"重试 3 次 + 退避, 播放器白等 4~7s 后报"线路连接失败"。
#   现在一旦确认被锁: ① 记住 item_id, 之后同集**零请求**秒回明确原因;
#   ② 详情页把锁住的集标出来, 用户点之前就知道; ③ 不再做无意义的画质回退/公开直链兜底。
_HG_LOCKED_TTL = 21600.0      # 6 小时: 站点锁集规则变动不频繁, 记住可省掉每次点击的 403
_HG_LOCKED_ITEMS: dict = {}   # item_id -> 到期时间戳
_HG_SERIES_INDEX: dict = {}   # series_id -> ({vid: 集序}, 到期时间戳)
_HG_LOCK_FROM: dict = {}      # series_id -> 免费窗口(第一个被锁的集序)
_HG_LOCKED_LOCK = threading.Lock()
_HG_FREE_EPISODES = 3         # 实测(4 部不同长度剧集一致): 每剧前 3 集免费
_HG_LOCKED_MSG = ("第%d集起需红果App授权; 取流接口暂时关闭, 恢复后自动可播"
                  % (_HG_FREE_EPISODES + 1))
# play-info 最小请求间隔: 快速连点选集时 3 次 POST 挤在 4s 内会触发 403(实测 ep3 偶发失败),
# 拉开到 ~0.8s 既不影响切集体验, 又能避免自己把自己打成限流。
_PI_MIN_GAP = 0.8
_PI_LAST_AT = 0.0


class HongguoLockedError(HongguoPluginError):
    """该集被站点锁住(需红果 App 解锁), 不是取流失败 —— 不要重试、不要回退画质。"""


def _hg_note_locked(item_id: str) -> None:
    if not item_id:
        return
    try:
        with _HG_LOCKED_LOCK:
            _HG_LOCKED_ITEMS[str(item_id)] = time.time() + _HG_LOCKED_TTL
            if len(_HG_LOCKED_ITEMS) > 4096:   # 防长跑膨胀
                now = time.time()
                for key in [k for k, exp in _HG_LOCKED_ITEMS.items() if exp <= now]:
                    _HG_LOCKED_ITEMS.pop(key, None)
    except Exception:
        pass


def _hg_item_measured_locked(item_id: str) -> bool:
    """该集是否**实测**被官方锁源(拿到 protected_playback_unavailable 403)。
    ★ 与 _hg_is_locked 的区别: 这里**只认实测记录**, 不含「剧级免费窗口」推断。
      用途: playerContent 的预判快路径 —— 某集真的撞过 403, 就该零请求秒回中文原因,
      不该再让播放器白等一次 403。"""
    if not item_id:
        return False
    try:
        with _HG_LOCKED_LOCK:
            exp = _HG_LOCKED_ITEMS.get(str(item_id))
            if exp is None:
                return False
            if exp > time.time():
                return True
            _HG_LOCKED_ITEMS.pop(str(item_id), None)
            return False
    except Exception:
        return False


def _hg_is_locked(item_id: str, series_id: str = "") -> bool:
    """该集是否已被确认锁住。

    两级判定: ① 单集直接命中(403 实测记住); ② 剧级免费窗口 —— 详情页学到
    "从第 N 集起被锁"后, 同剧所有 >=N 的集都算锁住, 不必逐集去撞 403。"""
    if not item_id:
        return False
    key = str(item_id)
    try:
        with _HG_LOCKED_LOCK:
            now = time.time()
            exp = _HG_LOCKED_ITEMS.get(key)
            if exp is not None:
                if exp > now:
                    return True
                _HG_LOCKED_ITEMS.pop(key, None)
            if series_id:
                entry = _HG_SERIES_INDEX.get(str(series_id))
                start = _HG_LOCK_FROM.get(str(series_id), -1)
                if entry and start >= 0:
                    index_map, exp2 = entry
                    if exp2 > now:
                        index = index_map.get(key)
                        if index is not None and index >= start:
                            return True
            return False
    except Exception:
        return False


def _hg_note_series_window(series_id: str, vids, start: int) -> None:
    """记住某剧「从 start 集起被锁」的窗口 + 集序映射(供剧级判定)。"""
    if not series_id or start < 0:
        return
    try:
        index_map = dict((str(v), i) for i, v in enumerate(vids))
        with _HG_LOCKED_LOCK:
            now = time.time()
            if len(_HG_SERIES_INDEX) >= 32:
                for key in [k for k, val in _HG_SERIES_INDEX.items() if val[1] <= now]:
                    _HG_SERIES_INDEX.pop(key, None)
                while len(_HG_SERIES_INDEX) >= 32:
                    _HG_SERIES_INDEX.pop(next(iter(_HG_SERIES_INDEX)), None)
            _HG_SERIES_INDEX[str(series_id)] = (index_map, now + _HG_LOCKED_TTL)
            _HG_LOCK_FROM[str(series_id)] = int(start)
    except Exception:
        pass


_HG_SERIES_OPEN: dict = {}   # series_id -> 到期时间戳: 第 4 集实测能拿到 play_info


def _hg_note_series_open(series_id: str) -> None:
    """记下「本剧第 4 集实测可取流」, 供 playerContent 免于按集号误拦。
    站点若对某些剧放开更多免费集数, 这里会如实反映, 不会把它们当成锁集。"""
    if not series_id:
        return
    try:
        now = time.time()
        with _HG_LOCKED_LOCK:
            if len(_HG_SERIES_OPEN) > 256:
                for key in [k for k, exp in _HG_SERIES_OPEN.items() if exp <= now]:
                    _HG_SERIES_OPEN.pop(key, None)
            _HG_SERIES_OPEN[str(series_id)] = now + _HG_LOCKED_TTL
    except Exception:
        pass


def _hg_series_open(series_id: str) -> bool:
    """本剧是否被实测确认「第 4 集也能取流」。"""
    if not series_id:
        return False
    try:
        with _HG_LOCKED_LOCK:
            exp = _HG_SERIES_OPEN.get(str(series_id))
            if exp is None:
                return False
            if exp > time.time():
                return True
            _HG_SERIES_OPEN.pop(str(series_id), None)
            return False
    except Exception:
        return False


def _hg_first_locked_index(vids) -> int:
    """在集序里找第一个「已被确认锁住」的下标, 返回 -1 表示尚未观测到锁集。

    锁集是**实测学来**的(播放/预热时拿到 403 才记), 不按集号硬编码 ——
    站点日后若放开免费集数, 标记会自动消失, 不会误导。"""
    try:
        with _HG_LOCKED_LOCK:
            now = time.time()
            for index, vid in enumerate(vids):
                exp = _HG_LOCKED_ITEMS.get(str(vid))
                if exp is not None and exp > now:
                    return index
        return -1
    except Exception:
        return -1


_HG_PROBED: dict = {}   # series_id -> 到期时间戳: 已探过该剧的免费窗口, 不必重复探


def _hg_lock_window(series_id: str, vids) -> int:
    """本剧第一个被锁的集序(-1=未知)。综合「单集命中」与「已记住的剧级窗口」。"""
    found = _hg_first_locked_index(vids)
    start = -1
    try:
        with _HG_LOCKED_LOCK:
            entry = _HG_SERIES_INDEX.get(str(series_id))
            if entry and entry[1] > time.time():
                start = _HG_LOCK_FROM.get(str(series_id), -1)
    except Exception:
        start = -1
    if found < 0:
        return start
    if start < 0:
        return found
    return min(found, start)


def _hg_probe_lock_window(series_id: str, vids, quality: str = "720") -> None:
    """详情页**后台**探一次「第 4 集是否免费」, 提前学到锁集边界。

    这样用户点第 4 集时已经是"已知被锁": playerContent 纯内存秒回原因、
    下次进详情也会标注, 不必靠"点了失败"才发现。
    纯后台线程 + 每剧 30 分钟只探一次 + 只试一次, 绝不阻塞详情返回、不影响播放。"""
    try:
        if not series_id or not vids or len(vids) <= _HG_FREE_EPISODES:
            return
        target = str(vids[_HG_FREE_EPISODES])       # 下标 3 = 第 4 集(免费窗口之外)
        # ★ 2026-11-11: 不管网页窗口是否已学到, 都顺手探一次 App 签名通道 ——
        #   它是「第 4 集起能否出画面」的唯一来源, 也是熔断自动愈合的依据。
        #   放在 _HG_PROBED 早退之前, 否则一旦窗口记下就再也不会复探, 上游恢复后救不回来。
        try:
            threading.Thread(target=_hg_app_probe, args=(target,),
                             name="hg-app-probe", daemon=True).start()
        except Exception:
            pass
        if _hg_is_locked(target):
            return
        now = time.time()
        with _HG_LOCKED_LOCK:
            if _HG_PROBED.get(series_id, 0) > now:
                return
            _HG_PROBED[series_id] = now + 1800
            if len(_HG_PROBED) > 512:
                for key in [k for k, exp in _HG_PROBED.items() if exp <= now]:
                    _HG_PROBED.pop(key, None)

        def _run():
            try:
                # ★ 必须传 definition(720p/480p), 不是内部画质码(720) —— 传错会 400,
                #   探测就永远学不到锁集窗口。
                _play_info(series_id, target,
                           _PLAY_DEFINITION.get(str(quality), "720p"), attempts=1)
            except HongguoLockedError:
                # 确认锁集: 立刻把整部剧的免费窗口记下来, 之后同剧所有锁住的集
                # 都是零请求秒回(不必等下次进详情才更新)。
                _hg_note_series_window(series_id, vids, _HG_FREE_EPISODES)
            except Exception:
                pass   # 网络失败等: 不影响详情页, 结果只用来打标
            else:
                # 第 4 集居然拿到了 play_info -> 本剧免费集数比默认窗口宽,
                # 记下来, 免得 playerContent 按集号把它误拦成「需 App 授权」。
                _hg_note_series_open(series_id)

        threading.Thread(target=_run, name="hg-lock-probe", daemon=True).start()
    except Exception:
        pass


_HG_APP_PROBE_LOCK = threading.Lock()
_HG_APP_PROBE_AT = 0.0


def _hg_app_probe(vid: str) -> None:
    """后台探一次 App 签名通道(不阻塞调用方, 全局 60s 限频)。

    ★ 2026-11-11 实测: 上游 multi_video_model 对**任何**客户端(各 IDC 域名、
      各 aid、带不带 device_token)都返回 HTTP 200 + Content-Length: 0,
      而同签名的 video_detail 正常返回 180KB —— 签名算法没坏, 是该接口被上游
      整体静默下线。于是第 4 集起只剩网页 DASH, 而网页每剧只放前 3 集,
      必然 403 {"error":"protected_playback_unavailable"}。
    这里在详情页后台拿一次结论: 通了就解除熔断(第 4 集起立刻恢复可播),
    空 200 就记熔断, 让 playerContent 能**提前**给出中文原因, 而不是把注定 403
    的本地流地址交给播放器(播放器只会显示 "bad http status")。
    只统计上游空 200, 网络抖动不计入(见 _hg_app_fail)。"""
    global _HG_APP_PROBE_AT
    if not vid:
        return
    now = time.time()
    try:
        with _HG_APP_PROBE_LOCK:
            if now - _HG_APP_PROBE_AT < 60:
                return
            _HG_APP_PROBE_AT = now
    except Exception:
        return
    try:
        pair = _ensure_registered_pair()
    except Exception:
        return
    try:
        _video_model(vid, pair)   # 内部自带 _hg_app_ok()/_hg_app_fail()
    except Exception:
        pass


def _play_opener():
    """play-info 专用的 cookie 会话(进程级复用, 不参与 _net 共享 Session)。"""
    global _PLAY_OPENER
    if _PLAY_OPENER is not None:
        return _PLAY_OPENER
    with _PLAY_CLIENT_LOCK:
        if _PLAY_OPENER is None:
            jar = http.cookiejar.CookieJar()
            _PLAY_OPENER = urllib.request.build_opener(
                urllib.request.HTTPCookieProcessor(jar),
                urllib.request.HTTPSHandler(context=_G_CTX),
            )
    return _PLAY_OPENER


def _play_warm(series_id: str) -> None:
    """访问一次详情页 SSR, 把 ttwid 等 cookie 收进 play-info 的会话。

    只读前 2KB(响应头已带 Set-Cookie), 不下载整页 HTML; 每个剧集每进程一次。"""
    if not series_id or series_id in _PLAY_WARMED:
        return
    try:
        request = urllib.request.Request(
            "%s/detail?series_id=%s" % (SITE, series_id),
            headers={"User-Agent": UA, "Accept": "text/html,application/xhtml+xml,*/*"},
        )
        response = _play_opener().open(request, timeout=15)
        try:
            response.read(2048)
        finally:
            try:
                response.close()
            except Exception:
                pass
    except Exception:
        return  # 预热失败仍让 play-info 试一次(可能服务端此刻不校验)
    with _PLAY_CLIENT_LOCK:
        _PLAY_WARMED.add(series_id)


def _play_info(series_id: str, item_id: str, definition: str = "720p",
               attempts: int = 3) -> dict:
    """调用官网 play-info(免签名)。返回 play_info 字典。

    ★ 必须带 cookie + 详情页 Referer(2026-10-28 实测):
      裸请求(只给 Origin/根路径 Referer、无 cookie)一律
      403 {"error":"protected_playback_unavailable"};
      先用同一个 cookie 会话访问一次 /detail?series_id=... 拿到 ttwid 等 cookie、
      并把 Referer 设成该详情页, 同参数立刻 200 返回真实 play_info。"""
    global _PLAY_BLOCKED_UNTIL, _PI_LAST_AT
    # ★ 已知被锁的集: 零请求秒回(不再浪费 0.7s + 一次 403), 也让连点选集不再触发限流。
    if _hg_is_locked(item_id, series_id):
        raise HongguoLockedError(_HG_LOCKED_MSG)
    body = json.dumps({
        "series_id": str(series_id),
        "item_id": str(item_id),
        "definition": definition,
    }).encode("utf-8")
    referer = "%s/detail?series_id=%s" % (SITE, series_id)
    headers = {
        "Content-Type": "application/json",
        "Accept": "application/json, text/plain, */*",
        "Accept-Language": "zh-CN,zh;q=0.9",
        "User-Agent": UA,
        "Origin": SITE,
        "Referer": referer,
    }
    status, raw = 0, b""
    # ★★ 限流(403)重试必须**快** —— 2026-10-31 实测定位「选集1能播, 切其他集播不出」:
    #   官网 play-info 按 IP 限流, 本机连发 3 次第 3 次即 403(实测 ep1 2.31s / ep2 1.26s /
    #   ep3 6.06s —— 那 6.06s 正是旧退避 6s, 403 后干等)。旧退避 (6,14) 会把本地流请求
    #   挂起 20~40s, 播放器等不到首字节就判「播放不出 / 连接超时」, 而第 1 集已经拿到流
    #   所以正常 —— 症状完全对得上。现改为**短退避 + 总预算封顶**: 要么 1.5~4s 内拿到
    #   (播放器无感), 要么尽快 502 让播放器自己重试/换线, 绝不长时间挂起。
    #   attempts=1 用于后台预热(下一集): 失败完全无害, 不必为它等限流窗口。
    _PI_BACKOFF = (1.2, 3.0)   # 第 2/3 次尝试前的退避秒数
    tries = max(1, min(3, int(attempts)))
    if time.time() < _PLAY_BLOCKED_UNTIL:
        tries = 1   # 刚被判过限流: 只试一次快速失败, 不再叠加退避拖播放器
    deadline = time.time() + 6.0   # 总预算: 超过就尽快失败, 绝不让播放器干等
    for attempt in range(tries):
        if attempt == 0:
            _play_warm(series_id)  # 先取 cookie(每进程每剧一次), 否则必 403
        elif status == 403 and (attempt - 1) < len(_PI_BACKOFF):
            gap = _PI_BACKOFF[attempt - 1]
            if time.time() + gap >= deadline:
                break
            _play_warm(series_id)  # cookie 已过期/失效: 上一轮已 discard, 这里重取
            time.sleep(gap)
        # ★ 与上一次 play-info 至少间隔 _PI_MIN_GAP: 快速连点选集时 3 次 POST 挤在 4s 内
        #   会把自己打成 403(实测 ep3 偶发 502 即此因)。间隔受总预算约束, 绝不超额等待。
        gap = _PI_MIN_GAP - (time.time() - _PI_LAST_AT)
        if gap > 0:
            gap = min(gap, max(0.0, deadline - time.time() - 1.0))
            if gap > 0:
                time.sleep(gap)
        opener = _play_opener()
        request = urllib.request.Request(_PLAY_INFO_URL, data=body, headers=headers, method="POST")
        _PI_LAST_AT = time.time()
        # ★ 单次超时也受总预算约束: 对方挂起(不回 403 也不回 200)时不能再干等 20s,
        #   否则「切集播不出」会以另一种形式复现。
        try:
            response = opener.open(request, timeout=max(3.0, min(6.0, deadline - time.time())))
            raw, status = response.read(), response.status
        except urllib.error.HTTPError as error:
            raw, status = error.read(), error.code
        except Exception as error:  # noqa: BLE001 - 网络异常统一包装
            _hg_sd("PLAYINFO EXC sid=%s item=%s def=%s err=%r" % (str(series_id)[-8:], str(item_id)[-8:], definition, str(error)[:80]))
            raise HongguoPluginError("play-info 请求失败: %r" % (error,)) from error
        _hg_sd("PLAYINFO RESP sid=%s item=%s def=%s status=%s len=%d head=%r" % (
            str(series_id)[-8:], str(item_id)[-8:], definition, status, len(raw), raw[:80]))
        if status in (200, 201):
            try:
                payload = json.loads(raw.decode("utf-8", "replace"), strict=False)
            except ValueError as error:
                raise HongguoPluginError("play-info 响应不是 JSON") from error
            info = (payload or {}).get("play_info") if isinstance(payload, Mapping) else None
            if isinstance(info, Mapping):
                out = dict(info)
                out["kind"] = "dash"
                return out
            # ★ 部分短剧(如《龙主归来！》《退役归来,这个保镖不好惹》《分家没我份,破院枯井全是金条》)
            #   的 720p 只返回 legacy_play_info(旧直链格式, 含 main_url/width/height/duration),
            #   没有 DASH 的 play_info。此 main_url 即 720p 渐进式 mp4 直链, 可直接用
            #   _ClearSession 保住原画质播出(比降到 480p 好)。
            legacy = (payload or {}).get("legacy_play_info") if isinstance(payload, Mapping) else None
            if isinstance(legacy, Mapping) and legacy.get("main_url"):
                return {"kind": "legacy", "url": legacy["main_url"]}
            raise HongguoPluginError("play-info 无 play_info 字段: %s" % raw[:120])
        if status != 403:
            break
        # ★★ 站点锁集(每剧仅前 3 集免费): 不是限流, 重试/换画质/换 cookie 全都无效 ——
        #   立刻记住并抛出专用异常, 让上层秒回明确原因, 不再让播放器白等。
        if b"protected_playback_unavailable" in raw:
            _hg_note_locked(item_id)
            raise HongguoLockedError(_HG_LOCKED_MSG)
        _PLAY_WARMED.discard(series_id)  # cookie 可能过期: 下次循环重新预热
    if status == 403:
        # 记下封禁窗口: 20s 内再来的请求只试一次(快速失败), 不再叠加退避
        _PLAY_BLOCKED_UNTIL = time.time() + _PLAY_BLOCKED_SECONDS
    raise HongguoPluginError("play-info HTTP %s %s" % (status, raw.decode("utf-8", "replace")[:120]))


def _build_dash_session(info: Mapping[str, Any]) -> "_DashSession":
    audio = info.get("audio")
    if not isinstance(audio, Mapping):
        raise HongguoPluginError("play-info 缺少音轨")
    v_urls = _dash_urls(info)
    a_urls = _dash_urls(audio)
    if not v_urls or not a_urls:
        raise HongguoPluginError("play-info 缺少媒体地址")
    pak = _first(info.get("player_access_key"), audio.get("player_access_key"))
    if not pak:
        raise HongguoPluginError("play-info 缺少密钥材料")
    v_key = derive_access_key(pak)
    a_key = derive_access_key(_first(audio.get("player_access_key"), pak))
    v_is, v_ie = _str_range(info.get("init_range"))
    v_xs, v_xe = _str_range(info.get("index_range"))
    a_is, a_ie = _str_range(audio.get("init_range"))
    a_xs, a_xe = _str_range(audio.get("index_range"))
    v_init = _dash_fetch(v_urls, v_is, v_ie)
    v_idx = _dash_fetch(v_urls, v_xs, v_xe)
    a_init = _dash_fetch(a_urls, a_is, a_ie)
    a_idx = _dash_fetch(a_urls, a_xs, a_xe)
    ftyp_box = _dfind(v_init, b"ftyp", 0, len(v_init))
    v_moov_box = _dfind(v_init, b"moov", 0, len(v_init))
    a_moov_box = _dfind(a_init, b"moov", 0, len(a_init))
    if ftyp_box is None or v_moov_box is None or a_moov_box is None:
        raise HongguoPluginError("DASH init 段结构异常")
    ftyp = v_init[ftyp_box[0]:ftyp_box[0] + ftyp_box[1]]
    v_moov = v_init[v_moov_box[0]:v_moov_box[0] + v_moov_box[1]]
    a_moov = a_init[a_moov_box[0]:a_moov_box[0] + a_moov_box[1]]
    v_segs = _dash_segments_from_index(v_idx, v_xs)
    a_segs = _dash_segments_from_index(a_idx, a_xs)
    _dash_check_first(info, v_segs)
    _dash_check_first(audio, a_segs)
    # ★ 用各分片的 moof 采样表, 把双轨重建成**渐进式 MP4**(带完整 stbl):
    #   ffmpeg/IJK 对 fragmented MP4 必须扫全片才能报时长, 本地流来不及 -> 只报 5~15 秒。
    v_tables = _dash_fetch_moofs(v_urls, v_segs, _dash_trex_defaults(v_moov))
    a_tables = _dash_fetch_moofs(a_urls, a_segs, _dash_trex_defaults(a_moov))
    v_samples = [item[0] for item in v_tables]
    a_samples = [item[0] for item in a_tables]
    # 每个分片输出的媒体数据长度以**采样表**为准(个别分片 mdat 头是 16 字节 largesize,
    # 用 分片长度-moof 长度 会差 8 字节, 与 stbl 对不上 -> 整条流错位)
    v_payload = [sum(sample[0] for sample in table) for table in v_samples]
    a_payload = [sum(sample[0] for sample in table) for table in a_samples]

    def layout(prefix_size):
        order, cursor = [], prefix_size
        n = max(len(v_segs), len(a_segs))
        for index in range(n):
            if index < len(v_segs):
                order.append(("v", index))
            if index < len(a_segs):
                order.append(("a", index))
        offsets = {"v": [], "a": []}
        for track, index in order:
            offsets[track].append(cursor)
            cursor += v_payload[index] if track == "v" else a_payload[index]
        return offsets, cursor - prefix_size

    probe_offsets, body_size = layout(len(ftyp) + 200000)
    moov, seconds = _dash_build_progressive_moov(
        v_moov, a_moov, v_samples, a_samples, probe_offsets["v"], probe_offsets["a"])
    # 一个 mdat 包住全部媒体数据: 载荷区在 prefix 之后连续排列
    prefix = ftyp + moov + struct.pack(">I", 8 + body_size) + b"mdat"
    offsets, _body = layout(len(prefix))
    moov, seconds = _dash_build_progressive_moov(
        v_moov, a_moov, v_samples, a_samples, offsets["v"], offsets["a"])
    prefix = ftyp + moov + struct.pack(">I", 8 + body_size) + b"mdat"
    v_parts = [(seg[0], seg[1], v_payload[i]) for i, seg in enumerate(v_segs)]
    a_parts = [(seg[0], seg[1], a_payload[i]) for i, seg in enumerate(a_segs)]
    session = _DashSession(v_urls, a_urls, v_key, a_key, v_parts, a_parts, prefix)
    session.duration = seconds
    return session


def _build_session(info: Mapping[str, Any]):
    """根据 play-info 返回结构(已带 kind 标签)构建播放会话。

    - kind=="dash":   双轨 CENC DASH -> 重建成渐进式 MP4 的 _DashSession;
    - kind=="legacy": 旧直链(720p 渐进式 mp4) -> 直接走 _ClearSession 保住原画质。"""
    if info.get("kind") == "legacy":
        return _ClearSession(info["url"])
    return _build_dash_session(info)


# 画质回退链: 请求档位在 play-info 不可用时, 自动降到更低可用档。
# 部分短剧只有 480p/360p 的 play-info, 直接要 720p 会失败(表现为 1080/720/540 全线播不出),
# 回退后可正常播放(画质降一级)。
_DEF_FALLBACK = {
    "720p": ("480p", "360p"),
    "480p": ("360p",),
    "360p": (),
}


def _is_def_unavailable(err):
    """判断 play-info 失败是否因『该档位不可用』(应回退), 而非限流/网络错(不应回退)。

    仅 200 但无 play_info 字段 / 400 明确拒绝 -> 该清晰度没有 -> 回退;
    403(限流) / 其它网络错 -> 不回退, 交给既有重试。"""
    msg = str(err)
    return ("无 play_info 字段" in msg) or ("HTTP 400" in msg)


def _hg_session_get(cache_key: str):
    """从流服务会话表取会话(顺带清掉过期的)。"""
    with _STREAM_LOCK:
        sessions = _STREAM_STATE["sessions"]
        for key in [k for k, v in sessions.items() if v.expired()]:
            sessions.pop(key, None)
        return sessions.get(cache_key)


# ---- 下一集会话后台预热: 顺序观看时切集直接命中(免 1~3s 建会话 + play-info 限流) ----
_DASH_PF_LOCK = threading.Lock()
_DASH_PF_INFLIGHT: set = set()
_DASH_PF_DELAY = 2.5          # 先让出当前集的取流带宽/play-info 限流窗口


def _hg_dash_prefetch_next(series_id: str, item_id: str, quality: str) -> None:
    """后台把**下一集**的播放会话建好并缓存。

    ★ 只在「本集首块已发给播放器」之后调用, 且只试一次(attempts=1): 预热撞上限流就
      放弃 —— 绝不为预热排队/重试, 更不会拖慢或打断当前这一集的播放。"""
    if not series_id or not item_id:
        return
    if time.time() < _PLAY_BLOCKED_UNTIL:
        return   # 限流封禁窗口内不预热, 免得加重封禁/白占请求额度
    if _hg_is_locked(item_id, series_id):
        return   # 已被站点锁住(每剧仅前3集免费): 预热毫无意义, 只会浪费请求额度
    alias = "epi|%s|%s" % (series_id, item_id)
    with _DASH_PF_LOCK:
        if alias in _DASH_PF_INFLIGHT:
            return
        _DASH_PF_INFLIGHT.add(alias)

    def _run():
        try:
            time.sleep(_DASH_PF_DELAY)
            if _hg_session_get(alias) is not None:
                return
            _dash_session(series_id, item_id, quality, prefetch=True)
        except Exception:
            pass
        finally:
            with _DASH_PF_LOCK:
                _DASH_PF_INFLIGHT.discard(alias)

    try:
        threading.Thread(target=_run, name="hg-dash-pf", daemon=True).start()
    except Exception:
        with _DASH_PF_LOCK:
            _DASH_PF_INFLIGHT.discard(alias)


def _dash_session(series_id: str, item_id: str, quality: str = "720",
                  prefetch: bool = False):
    """取/建播放会话(可能是 DASH 重建会话, 也可能是 legacy 明文直链会话)。

    缓存两级:
      dash|<sid>|<vid>|<档位> —— 具体档位(含回退后的实际档位)
      epi|<sid>|<vid>         —— 剧集别名: 同一集的 1080p/720p/540p 线路共用一份会话。
         ★ 这是限流的关键: 旧实现每换一条清晰度线路就重新 POST 一次 play-info,
           连点几下就 403(表现为「选别的集/换线路就播不出」); 别名缓存后同集只请求一次。
    """
    definition = _PLAY_DEFINITION.get(str(quality), "720p")
    alias_key = "epi|%s|%s" % (series_id, item_id)
    # ★ 已知被站点锁住的集: 直接抛, 不查缓存/不发请求/不降画质(降了同样 403)。
    if _hg_is_locked(item_id, series_id):
        raise HongguoLockedError(_HG_LOCKED_MSG)
    session = _hg_session_get(alias_key)
    if session is not None:
        return session
    last_err = None
    for cand in (definition,) + _DEF_FALLBACK.get(definition, ()):
        cache_key = "dash|%s|%s|%s" % (series_id, item_id, cand)
        session = _hg_session_get(cache_key)
        if session is not None:
            _session_cache_put(alias_key, session)
            return session
        # ★ play-info 按 IP 限流: 并发首请求只允许一次在飞。
        #   拿到构建锁后二次检查缓存(可能已被另一线程/预热建好), 避免重复 POST。
        #   预热走**非阻塞**抢锁: 抢不到说明正在为播放建会话, 直接放弃, 不能排队拖住播放。
        locked = False
        try:
            if prefetch:
                locked = _DASH_BUILD_LOCK.acquire(blocking=False)
                if not locked:
                    raise HongguoPluginError("建会话忙, 预热放弃")
            else:
                _DASH_BUILD_LOCK.acquire()
                locked = True
            session = _hg_session_get(cache_key)
            if session is not None:
                _session_cache_put(alias_key, session)
                return session
            try:
                info = _play_info(series_id, item_id, cand,
                                  attempts=1 if prefetch else 3)
            except HongguoPluginError as e:
                if _is_def_unavailable(e):
                    last_err = e
                    continue   # 该档位不可用 -> 试更低画质
                raise         # 限流/网络错 -> 不回退, 直接抛出
            session = _build_session(info)
            _session_cache_put(cache_key, session)
            _session_cache_put(alias_key, session)
            return session
        finally:
            if locked:
                try:
                    _DASH_BUILD_LOCK.release()
                except Exception:
                    pass
    raise last_err or HongguoPluginError("无可用画质")


_RANGE_UNSATISFIABLE = "unsatisfiable"

def _parse_range(value: str, total: int) -> Any:
    """解析 Range 头。返回 (start, end)、None（忽略）或 _RANGE_UNSATISFIABLE。"""
    text = (value or "").strip().lower()
    if not text.startswith("bytes="):
        return None
    spec = text[6:].split(",")[0].strip()
    if "-" not in spec:
        return None
    left, right = spec.split("-", 1)
    if not left:
        if not right.isdigit():
            return None
        length = min(int(right), total)
        if not length:
            return _RANGE_UNSATISFIABLE
        return total - length, total - 1
    if not left.isdigit():
        return None
    start = int(left)
    end = int(right) if right.isdigit() else total - 1
    end = min(end, total - 1)
    if start >= total or start > end:
        return _RANGE_UNSATISFIABLE
    return start, end

class _ClearSession:
    """明文 mp4 本地代理（360p 公开直链）：补 Content-Length + Accept-Ranges +
    并就地替换(对明文基本为空操作的) moov，使播放器拿到准确总时长并可拖动。
    本身不解密(公开直链已是明文)，按 Range 透传数据。"""

    def __init__(self, url: str) -> None:
        self.url = url
        total, moov_start, moov = _fetch_moov(url)
        if not total:
            raise HongguoPluginError("公开直链无法获取总时长")
        seconds = _moov_duration(moov)
        if seconds is not None and seconds < _HG_PREVIEW_MAX_SECONDS:
            raise HongguoPluginError("公开直链仅为 %.0fs 预览片段" % seconds)
        if seconds is None and total < _HG_PREVIEW_MIN_BYTES:
            raise HongguoPluginError("公开直链体积异常(%dB), 疑似预览片段" % total)
        self.total = total
        self.moov_start = moov_start
        self.moov_plain = _rewrite_moov(moov)  # 明文 moov 为空操作, 仍走统一入口
        self.moov_end = moov_start + len(self.moov_plain)
        self.created = time.time()
        # ---- 同集预取状态(消除段间空隙) ----
        self._pf_lock = threading.RLock()
        self._pf_buf: dict = {}        # span 起点(绝对偏移) -> 上游原始(明文)字节
        self._pf_target = -1           # 需要预取到的下一个 span 起点
        self._pf_thread = None         # 后台预取线程
        self._pf_last_live = 0.0       # 最近一次播放请求时间(用于空闲退出)

    def expired(self) -> bool:
        return time.time() - self.created > _STREAM_TTL_SECONDS

    def _patch_moov(self, buffer: bytearray, base: int) -> None:
        if base < self.moov_end and (base + len(buffer) - 1) >= self.moov_start:
            first = max(base, self.moov_start)
            last = min(base + len(buffer) - 1, self.moov_end - 1)
            buffer[first - base : last - base + 1] = self.moov_plain[
                first - self.moov_start : last - self.moov_start + 1
            ]

    def apply_patch(self, buffer: bytearray, base: int) -> None:
        """供流时按 base 偏移就地替换 moov(由 _serve 流式调用)。"""
        self._patch_moov(buffer, base)

    def read_range(self, start: int, end: int) -> bytes:
        raw, _ = _range_get(self.url, start, end)
        if not raw:
            raise HongguoPluginError("媒体分片为空")
        buffer = bytearray(raw)
        self._patch_moov(buffer, start)
        return bytes(buffer)

    def iter_range(self, start: int, end: int):
        cursor = start
        while cursor <= end:
            stop = min(cursor + _STREAM_CHUNK - 1, end)
            block = self.read_range(cursor, stop)
            yield block
            cursor += len(block)


def _clear_session(video_id: str, host: str, cache: bool = True) -> "_ClearSession":
    """360 公开直链会话(带缓存, 复用流服务会话表)；host 用于拼 /video/public/{vid}/360p.mp4。"""
    cache_key = "clear|%s" % video_id
    with _STREAM_LOCK:
        sessions = _STREAM_STATE["sessions"]
        for key in [k for k, item in sessions.items()
                    if getattr(item, "expired", None) and item.expired()]:
            sessions.pop(key, None)
        session = sessions.get(cache_key) if cache else None
    if session is not None:
        return session
    url = "%s/video/public/%s/360p.mp4" % (host or SITE, video_id)
    session = _ClearSession(url)
    if cache:
        _session_cache_put(cache_key, session)
    return session


# ---- 同集预取(read-ahead): 后台把"下一段"原始字节拉进内存, 消除逐 1MB 段请求的空隙 ----
def _hg_pf_trim(session) -> None:
    """只保留窗口内(最近 _HG_PREFETCH_SPANS 段)的预取, 防止内存膨胀;
    并丢弃已落后于当前播放位置的陈旧段。"""
    with session._pf_lock:
        while len(session._pf_buf) > _HG_PREFETCH_SPANS:
            oldest = min(session._pf_buf)
            session._pf_buf.pop(oldest, None)


def _hg_read_full(resp, cap: int) -> bytes:
    """把响应体整段读入(上限 cap+64KB), 避免 resp.read() 无界。"""
    buf = bytearray()
    limit = cap + (1 << 16)
    while True:
        chunk = resp.read(_MEDIA_WRITE_BLOCK)
        if not chunk:
            break
        buf.extend(chunk)
        if len(buf) >= limit:
            break
    return bytes(buf)


def _hg_prefetch_worker(session) -> None:
    """后台预取线程: 循环把 _pf_target 指向的 span 拉进内存, 直到追平窗口上限、
    播放空闲超时、或会话停止。播放正在供流时主动长让位(带宽优先给当前播放)。"""
    while True:
        try:
            with session._pf_lock:
                s = session._pf_target
            if s < 0 or s >= session.total:
                return
            if time.time() - session._pf_last_live > _HG_PREFETCH_IDLE_EXIT:
                return
            with session._pf_lock:
                already = s in session._pf_buf
            if already:
                # 目标段已缓冲: 若还能再往前缓冲一段就继续, 否则短暂让出 CPU 等 live 推进
                with session._pf_lock:
                    nxt = s + _STREAM_MAX_SPAN
                    if nxt < session.total and nxt not in session._pf_buf \
                            and len(session._pf_buf) < _HG_PREFETCH_SPANS:
                        session._pf_target = nxt
                        continue
                time.sleep(0.15)
                continue
            # 播放正在供流 -> 把带宽让给当前播放(同集预取与播放抢的是同一文件/同一 CDN)
            if _hg_serving() > 0:
                time.sleep(_HG_PRECACHE_YIELD_SERVING)
                continue
            end = min(s + _STREAM_MAX_SPAN - 1, session.total - 1)
            resp, conn, host = _hg_media_open(session.url, s, end)
            raw = _hg_read_full(resp, _STREAM_MAX_SPAN)
            _hg_media_recycle(host, conn, bool(raw))
            if raw:
                with session._pf_lock:
                    session._pf_buf[s] = raw
                    _hg_pf_trim(session)
            else:
                time.sleep(0.3)   # 没读到 -> 退避重试
        except Exception:   # noqa: BLE001 - 任何异常都退避重试, 不退出线程
            time.sleep(0.3)


def _hg_session_prefetch(session, target_start: int) -> None:
    """安排对 target_start 所在 span 的后台预取(顺序播放时 target_start 恰为下一段起点)。
    若已有活跃预取线程则只更新目标(线程会自动跟进取下一 span); 否则拉起新线程。"""
    if target_start < 0 or target_start >= session.total:
        return
    with session._pf_lock:
        session._pf_target = target_start
        session._pf_last_live = time.time()
        t = session._pf_thread
        if t is not None and t.is_alive():
            return
        t = threading.Thread(target=_hg_prefetch_worker, args=(session,), daemon=True)
        session._pf_thread = t
    t.start()


def _hg_session_take_prefetch(session, start: int):
    """尝试从预取缓冲取走 start 所在 span 的原始字节; 命中返回 bytes, 否则 None。
    同时清理落后于当前播放位置的陈旧预取段。"""
    with session._pf_lock:
        pf = session._pf_buf.pop(start, None)
        for k in [k for k in session._pf_buf if k < start]:
            session._pf_buf.pop(k, None)
    return pf


_HG_PRECACHE_TRIGGER: dict = {}   # "vid|q" -> 首次供流时间戳 或 "fired"
_HG_PRECACHE_LOCK = threading.Lock()
# 集序链 / 预热会话 / 抢占取消 (见文件上方「秒切下一集」三件套说明)
_HG_EP_CHAIN: dict = {}                      # vid -> 下一集 vid (详情页下发)
_HG_EP_CHAIN_MAX = 400
_HG_WARM_SESSIONS: dict = {}                 # "vid_q" -> {"session":..., "ts":...}
_HG_PRECACHE_CANCEL: set = set()             # "vid_q" 正在被切集抢占
_HG_PRECACHE_ACTIVE: set = set()             # "vid_q" 正在后台整集预缓存(被 disown/handoff/worker 引用)
_HG_LAST_SIGN_ERR: str = ""                   # 最近一次签名/取播放模型失败原因(供 playerContent 透出诊断)
_HG_PRECACHE_PHASE: dict = {}                # "vid_q" -> "build"(建会话中) / "download"
_HG_WARM_PREPARING: set = set()              # "vid_q" 正在后台建预热会话(不与整集下载互斥)


def _hg_chain_note(vid: str, next_vid: str) -> None:
    """记下集序 (详情页 vod_play_url 本来就是按集序生成的), 供预缓存连环预取。"""
    try:
        vid, next_vid = str(vid or ""), str(next_vid or "")
        if not (vid.isdigit() and next_vid.isdigit()) or vid == next_vid:
            return
        _HG_EP_CHAIN[vid] = next_vid
        if len(_HG_EP_CHAIN) > _HG_EP_CHAIN_MAX:
            for key in list(_HG_EP_CHAIN.keys())[: _HG_EP_CHAIN_MAX // 2]:
                _HG_EP_CHAIN.pop(key, None)
    except Exception:
        pass


def _hg_chain_next(vid: str) -> str:
    try:
        return str(_HG_EP_CHAIN.get(str(vid or ""), "") or "")
    except Exception:
        return ""


def _hg_warm_key(vid: str, quality: str) -> str:
    return "%s_%s" % (vid, quality)


def _hg_warm_publish(key: str, session: Any) -> None:
    """把预缓存线程已建好的会话(地址/密钥/moov 全就绪)挂到预热表, 供切集直接接管。"""
    try:
        with _HG_PRECACHE_LOCK:
            now = time.time()
            for k in [k for k, v in _HG_WARM_SESSIONS.items()
                      if not isinstance(v, dict)
                      or now - float(v.get("ts") or 0) > _HG_WARM_TTL]:
                _HG_WARM_SESSIONS.pop(k, None)
            _HG_WARM_SESSIONS.pop(key, None)
            _HG_WARM_SESSIONS[key] = {"session": session, "ts": now}
            while len(_HG_WARM_SESSIONS) > _HG_WARM_MAX:
                _HG_WARM_SESSIONS.pop(next(iter(_HG_WARM_SESSIONS)), None)
    except Exception:
        pass


def _hg_warm_drop(key: str) -> None:
    try:
        with _HG_PRECACHE_LOCK:
            _HG_WARM_SESSIONS.pop(key, None)
    except Exception:
        pass


def _hg_warm_get(key: str) -> Any:
    """取出(并移除)预热会话; 过期/已失效的一并清掉。"""
    try:
        with _HG_PRECACHE_LOCK:
            item = _HG_WARM_SESSIONS.get(key)
            if not isinstance(item, dict):
                return None
            session = item.get("session")
            stale = time.time() - float(item.get("ts") or 0) > _HG_WARM_TTL
            dead = session is None
            if not dead:
                try:
                    dead = bool(session.expired())
                except Exception:
                    dead = False
            if stale or dead:
                _HG_WARM_SESSIONS.pop(key, None)
                return None
            _HG_WARM_SESSIONS.pop(key, None)
            return session
    except Exception:
        return None


def _hg_warm_peek(key: str) -> Any:
    """只看不取: 给预缓存线程复用已经建好的预热会话, 避免重复签名/探 moov。"""
    try:
        with _HG_PRECACHE_LOCK:
            item = _HG_WARM_SESSIONS.get(key)
            if not isinstance(item, dict):
                return None
            session = item.get("session")
            if session is None:
                return None
            if time.time() - float(item.get("ts") or 0) > _HG_WARM_TTL:
                _HG_WARM_SESSIONS.pop(key, None)
                return None
            try:
                if session.expired():
                    _HG_WARM_SESSIONS.pop(key, None)
                    return None
            except Exception:
                pass
            return session
    except Exception:
        return None


def _hg_warm_prepare(next_vid: str, quality: str, delay: float = 0.8) -> None:
    """★ 点开某一集的瞬间就在后台把**下一集的会话**备好(只建会话, 不下载整集)。
    会话 = 播放地址 + 密钥 + moov(时长/索引)。有了它, 切集时 _serve 能直接接管,
    省掉 _video_model 签名 + _fetch_moov 两次网络往返(实测冷启动 ~0.9s -> 接管 ~0.25s);
    即使预缓存还没落盘, 切集也不会卡在签名上。
    ★ 只建会话不下盘: 两次小请求, 既不抢当前播放的带宽, 也不会把没播的整集提前拉下来。
    用独立的 _HG_WARM_PREPARING 占位, 不与整集下载任务互斥。"""
    if not next_vid or not next_vid.isdigit():
        return
    if quality not in ("1080", "720", "540", "480", "360"):
        return
    key = "%s_%s" % (next_vid, quality)
    with _HG_PRECACHE_LOCK:
        if key in _HG_WARM_PREPARING or isinstance(_HG_WARM_SESSIONS.get(key), dict):
            return
        if _hg_cache_file_complete(next_vid, quality):
            return  # 已落盘: 切集直接走本地缓存, 比接管会话更快
        _HG_WARM_PREPARING.add(key)

    def _worker():
        try:
            if delay > 0:
                time.sleep(delay)  # 避开本集刚开播时的带宽高峰
            if _hg_warm_peek(key) is None:
                with _HG_PRECACHE_LOCK:
                    _HG_PRECACHE_PHASE[key] = "build"  # 让切集时可短暂等它就绪
                did, iid = _fresh_devices()
                session = _stream_session(next_vid, {"device_id": did, "install_id": iid},
                                          quality, cache=False)
                _hg_warm_publish(key, session)
        except Exception:
            pass
        finally:
            with _HG_PRECACHE_LOCK:
                _HG_WARM_PREPARING.discard(key)
                if key not in _HG_PRECACHE_ACTIVE:
                    _HG_PRECACHE_PHASE.pop(key, None)

    threading.Thread(target=_worker, daemon=True).start()


def _hg_precache_disown(vid: str, quality: str) -> None:
    """只抢占(取消该集后台下载), 不接管会话 —— 用于 clear(公开直链)路径, 语义不同不接管。"""
    key = _hg_warm_key(vid, quality)
    try:
        with _HG_PRECACHE_LOCK:
            if key in _HG_PRECACHE_ACTIVE:
                _HG_PRECACHE_CANCEL.add(key)
    except Exception:
        pass


def _hg_precache_handoff(vid: str, quality: str) -> Any:
    """切集瞬间调用: 抢占(取消)该集正在跑的后台预缓存, 并尽可能接管预热会话。
    返回可用会话或 None(None 时调用方照常冷建会话, 行为与改造前一致)。
    只在"该集确实在后台预缓存"时才等待预热: 正在建会话就等最多 _HG_WARM_WAIT,
    还在退避/已进入下载(预热早被取走)则立即返回, 绝不给切集平白加延迟。"""
    key = _hg_warm_key(vid, quality)
    try:
        with _HG_PRECACHE_LOCK:
            busy = key in _HG_PRECACHE_ACTIVE
            building = _HG_PRECACHE_PHASE.get(key) == "build"
            if busy:
                _HG_PRECACHE_CANCEL.add(key)
    except Exception:
        return None
    session = _hg_warm_get(key)
    if session is not None or not building:
        return session
    deadline = time.time() + _HG_WARM_WAIT
    while time.time() < deadline:
        time.sleep(0.05)
        session = _hg_warm_get(key)
        if session is not None:
            return session
        try:
            with _HG_PRECACHE_LOCK:
                if key not in _HG_PRECACHE_ACTIVE:
                    break
        except Exception:
            break
    return _hg_warm_get(key)


def _hg_precache_chain(vid: str, quality: str, depth: int) -> None:
    """顺着集序继续预缓存下一集(最多 _HG_PRECACHE_DEPTH 集, 串行不并发抢带宽)。"""
    try:
        if depth >= _HG_PRECACHE_DEPTH:
            return
        nxt = _hg_chain_next(vid)
        if not nxt or not nxt.isdigit() or nxt == vid:
            return
        if _hg_cache_file_complete(nxt, quality):
            _hg_precache_chain(nxt, quality, depth + 1)
            return
        _hg_precache_next(nxt, quality, None, depth + 1)
    except Exception:
        pass


def _hg_precache_next(next_vid: str, quality: str, status: dict | None = None,
                      depth: int = 1) -> str:
    """后台预下载下一集整集到本地缓存, 下次切集秒开。已缓存/正在下则跳过。
    用 cache=False 建会话, 不占用/不淘汰当前播放的流会话。
    360 也走签名 CENC: 公开直链已是10秒预览(2026-10-24), 缓存预览片会让下一集
    切集后从本地秒开一个10秒片。
    会话一建好就先挂进预热表(_HG_WARM_SESSIONS): 用户此刻切过来可直接接管, 不必再签名/探moov;
    落盘过程中一旦发现被切集抢占(_HG_PRECACHE_CANCEL), 立即中止并丢弃半成品。
    返回 started/cached/active/skip; 落盘并验证为全片后回写 status["ok"]=True,
    失败(网络/内容校验不过)回写 status["fail"]+1, 供 _hg_precache_maybe 有限重试;
    成功后按集序链继续预缓存下一集(depth 上限 _HG_PRECACHE_DEPTH)。"""
    if not next_vid or not next_vid.isdigit() or quality not in ("1080", "720", "540", "480", "360"):
        return "skip"
    if _hg_is_playing(next_vid):
        return "skip"  # 该集正在播放(边下边播), 再开一路预缓存只会抢带宽
    key = "%s_%s" % (next_vid, quality)
    cached = False
    with _HG_PRECACHE_LOCK:
        if key in _HG_PRECACHE_ACTIVE:
            return "active"
        if _hg_cache_file_complete(next_vid, quality):
            cached = True
        else:
            _HG_PRECACHE_ACTIVE.add(key)
            _HG_PRECACHE_CANCEL.discard(key)
    if cached:
        if status is not None:
            status["ok"] = True
        _hg_precache_chain(next_vid, quality, depth)  # 本集已在本地: 继续往后预取
        return "cached"

    def _worker():
        done = False
        cancelled = False
        keep_warm = False
        try:
            _hg_precache_backoff_before_start()  # 先让位, 避免抢占当前播放带宽
            # 若「点开上一集时已备好会话」(_hg_warm_prepare)就用现成的, 不重复签名/探 moov
            session = _hg_warm_peek(key)
            if session is None:
                did, iid = _fresh_devices()
                with _HG_PRECACHE_LOCK:
                    _HG_PRECACHE_PHASE[key] = "build"
                session = _stream_session(next_vid, {"device_id": did, "install_id": iid},
                                          quality, cache=False)
                # 会话(地址/密钥/moov)就绪 -> 先挂预热: 切集可秒接管, 不必重走签名与 moov 探测
                _hg_warm_publish(key, session)
            with _HG_PRECACHE_LOCK:
                _HG_PRECACHE_PHASE[key] = "download"
            if getattr(session, "total", 0) > _HG_PRECACHE_MAX_EPISODE_BYTES:
                # 异常大的单集(正常短剧 5~20MB): 只留预热会话保证切集不卡, 不长期占带宽
                keep_warm = True
                return
            _hg_cache_stream_put(next_vid, quality, session, cancel_key=key)
            done = True
            if status is not None:
                with _HG_PRECACHE_LOCK:
                    status["ok"] = True
        except Exception:
            with _HG_PRECACHE_LOCK:
                cancelled = key in _HG_PRECACHE_CANCEL
            if status is not None and not cancelled:
                with _HG_PRECACHE_LOCK:
                    status["fail"] = int(status.get("fail") or 0) + 1
        finally:
            with _HG_PRECACHE_LOCK:
                _HG_PRECACHE_ACTIVE.discard(key)
                _HG_PRECACHE_CANCEL.discard(key)
                _HG_PRECACHE_PHASE.pop(key, None)
            if not done and not cancelled and not keep_warm:
                _hg_warm_drop(key)  # 建会话/校验失败: 预热会话不可信
        if done:
            _hg_precache_chain(next_vid, quality, depth)

    threading.Thread(target=_worker, daemon=True).start()
    return "started"

def _hg_precache_maybe(vid: str, quality: str, next_vid: str,
                       total: int, served_bytes: int) -> None:
    """播放 ≥8s / 累计供流 ≥40% / ≥95%(本集播放接近完毕) -> 后台预缓存下一集。
    用累计字节而非"单次请求到尾部", 避免播放器读尾部 moov(时长/索引)被误触发。
    有限重试: 预缓存失败(网络抖动/内容校验不过)退避 60s 后最多再试 1 次;
    验证成功(status.ok)后不再触发; 正在下载不消耗尝试次数。"""
    if not next_vid or total <= 0:
        return
    if _hg_is_playing(next_vid):
        return  # 下一集已在播(极少见: 回退到上一集/重复集号), 不预缓存
    key = "%s|%s" % (vid, quality)
    now = time.time()
    with _HG_PRECACHE_LOCK:
        st = _HG_PRECACHE_TRIGGER.get(key)
        if not isinstance(st, dict):
            st = {"ts": now, "bytes": 0, "tries": 0, "ok": False, "last": 0.0}
            _HG_PRECACHE_TRIGGER[key] = st
            if len(_HG_PRECACHE_TRIGGER) > 64:  # 防无限增长
                for k in list(_HG_PRECACHE_TRIGGER.keys())[:32]:
                    _HG_PRECACHE_TRIGGER.pop(k, None)
        if st.get("ok"):
            return
        st["bytes"] += max(0, int(served_bytes))
        idle = (now - st["ts"]) >= _HG_PRECACHE_IDLE_SECONDS
        ratio = st["bytes"] >= _HG_PRECACHE_BYTES_RATIO * total
        played_out = st["bytes"] >= 0.95 * total
        if not (idle or ratio or played_out):
            return
        if int(st.get("tries") or 0) >= _HG_PRECACHE_MAX_TRIES:
            return
        if int(st.get("tries") or 0) and \
                (now - float(st.get("last") or 0.0)) < _HG_PRECACHE_RETRY_AFTER:
            return  # 失败退避期内不重试
        if "%s_%s" % (next_vid, quality) in _HG_PRECACHE_ACTIVE:
            return  # 正在下载: 不消耗尝试次数
        st["tries"] = int(st.get("tries") or 0) + 1
        st["last"] = now
    _hg_precache_next(next_vid, quality, st)


# ---- 供流辅助: 断点续读(2026-10-31) ----
#   整段交付后一次响应可能横跨十几 MB, 上游中途短包/断链的概率随之上升;
#   Content-Length 一旦承诺就不能短交付(会被播放器判成整片结束), 因此这里
#   在 EOF 早于 end 时**从断点重开 Range** 继续读, 而不是直接结束响应。
_HG_MEDIA_READ_RETRIES = 3        # 单次响应内续读次数上限(超过则断连让播放器重取)
_HG_LOCAL_READ_BLOCK = 256 << 10  # 本地缓存文件每次读写的块大小


def _hg_precache_tick(params: dict, total: int, served: int) -> None:
    """按实际交付字节累计「本集已供多少」, 供「播放 8s / 40% / 95% 触发下一集预缓存」。"""
    try:
        _hg_precache_maybe(params.get("vid") or "", params.get("quality") or "1080",
                           params.get("next") or "", total, served)
    except Exception:
        pass


def _hg_media_blocks(session, start: int, end: int):
    """按 [start,end] 顺序产出**已解密**的字节块。

    ① 命中同集预取缓冲 -> 零延迟交付;
    ② 否则从上游按 Range 流式读取, 边读边解密;
    ③ 上游提前 EOF / 断链 -> 从断点续读, 绝不静默短交付(短于 Content-Length
       会被播放器当成整片结束)。重试预算只统计**零进展**的失败: 只要每次续读
       都能推进, 就继续接上; 另外设一个总连接数上限, 防"每次只吐 1 字节"的死循环。
    """
    cursor = start
    stalled = 0        # 连续零进展次数
    opens = 0          # 本响应累计开的上游连接数
    want = end - start + 1
    max_opens = 32 + (want >> 16)   # 平均每连接至少 64KB 才算正常
    while cursor <= end:
        pf = None
        try:
            pf = _hg_session_take_prefetch(session, cursor)
        except Exception:
            pf = None
        if pf:
            block = bytearray(bytes(pf[: end - cursor + 1]))
            session.apply_patch(block, cursor)
            cursor += len(block)
            yield bytes(block)
            stalled = 0
            continue
        opens += 1
        if opens > max_opens:
            _hg_note_read_fail()
            raise HongguoPluginError(
                "媒体分片读取中断(%d/%d, 连接 %d)" % (cursor - start, want, opens))
        before = cursor
        conn = None
        host = ""
        drained = False
        try:
            resp, conn, host = _hg_media_open(session.url, cursor, end)
            while cursor <= end:
                raw = resp.read(_MEDIA_WRITE_BLOCK)
                if not raw:
                    break
                block = bytearray(raw[: end - cursor + 1])
                session.apply_patch(block, cursor)
                cursor += len(block)
                yield bytes(block)
            drained = cursor > end
        except GeneratorExit:
            raise
        except Exception:
            drained = False
        finally:
            try:
                _hg_media_recycle(host, conn, drained)
            except Exception:
                pass
        if cursor > end:
            return
        if cursor > before:
            stalled = 0          # 有推进: 不消耗重试预算, 直接接着读
            continue
        stalled += 1
        if stalled > _HG_MEDIA_READ_RETRIES:
            _hg_note_read_fail()
            raise HongguoPluginError(
                "媒体分片读取中断(%d/%d)" % (cursor - start, want))
        time.sleep(0.15 * stalled)


class _StreamHTTPServer(ThreadingHTTPServer):
    """★ 关掉 allow_reuse_address: HTTPServer 默认 True, 而 Windows 的 SO_REUSEADDR
    允许多个 socket 绑定**同一个** IP:端口(Unix 语义不同), 于是「端口已被占用」
    检测失效 —— 两个服务会静默抢同一端口, 连接被系统随机分配, 表现为播放时
    有时拿到别的实例的数据/时长错乱。关掉后冲突会正常抛 OSError, 端口扫描
    才能正确跳到下一个端口。"""
    allow_reuse_address = False
    daemon_threads = True


class _StreamHandler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"
    server_version = "hg-stream"

    def log_message(self, *args: Any) -> None:
        return None

    def _params(self) -> dict[str, str]:
        parsed = urlparse(self.path)
        query = parse_qs(parsed.query)
        video_id = (query.get("vid") or query.get("id") or [""])[0]
        if not video_id:
            video_id = parsed.path.rsplit("/", 1)[-1].split(".")[0]
        return {
            "vid": video_id if video_id.isdigit() else "",
            "quality": (query.get("q") or ["1080"])[0],
            "sid": (query.get("sid") or [""])[0],
            "dash": (query.get("dash") or ["0"])[0] in ("1", "true", "yes"),
            "device_id": (query.get("did") or [""])[0],
            "install_id": (query.get("iid") or [""])[0],
            "clear": (query.get("clear") or ["0"])[0] in ("1", "true", "yes"),
            "host": (query.get("host") or [SITE])[0],
            "next": (query.get("next") or [""])[0],
        }

    @staticmethod
    def _serving_delta(delta: int) -> None:
        """维护「正在给播放器供流」的计数, 供预缓存判断是否要让出带宽。"""
        try:
            with _STREAM_LOCK:
                _STREAM_STATE["serving"] = max(
                    0, int(_STREAM_STATE.get("serving") or 0) + delta
                )
        except Exception:
            pass

    def _fail(self, code: int, message: bytes) -> None:
        self.send_response(code)
        self.send_header("Content-Type", "text/plain; charset=utf-8")
        self.send_header("Content-Length", str(len(message)))
        self.send_header("Connection", "close")
        self.end_headers()
        try:
            self.wfile.write(message)
        except OSError:
            pass

    def do_HEAD(self) -> None:  # noqa: N802 - 标准库回调命名
        self._serve(body=False)

    def do_GET(self) -> None:  # noqa: N802 - 标准库回调命名
        self._serve(body=True)

    def _serve_danmaku(self, body: bool) -> None:
        """本机弹幕路由：/hg_dm?vid=..&sid=..&fmt=xml|json，/hg_dm_debug 自检。"""
        parsed = urlparse(self.path)
        query = parse_qs(parsed.query)
        vid = (query.get("vid") or query.get("id") or [""])[0]
        sid = (query.get("sid") or [""])[0]
        fmt = ((query.get("fmt") or ["xml"])[0] or "xml").lower()
        if not str(vid).isdigit():
            self._fail(400, b"missing vid")
            return
        if not sid:
            sid = _dm_series_of(vid)
        try:
            _DM_HIT[vid] = time.time()
        except Exception:
            pass
        _prior = _dm_state(vid)
        if not (_prior.get("items") or []) and _prior.get("error"):
            state = _dm_get(vid, sid, wait=min(_DM_WAIT, 10), force=True)
        else:
            state = _dm_get(vid, sid, wait=_DM_WAIT)
        items = state.get("items") or []
        if parsed.path.rstrip("/").endswith("debug"):
            payload = {
                "vid": vid, "sid": sid, "count": len(items),
                "error": state.get("error") or "", "ts": state.get("t") or 0,
                "head": items[:3],
            }
            data = json.dumps(payload, ensure_ascii=False).encode("utf-8")
            ctype = "application/json; charset=utf-8"
        elif fmt == "json":
            data = _dm_to_json(items)
            ctype = "application/json; charset=utf-8"
        else:
            data = _dm_to_xml(vid, items)
            ctype = "application/xml; charset=utf-8"
        self.send_response(200)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Access-Control-Allow-Origin", "*")
        self.send_header("Connection", "close")
        self.end_headers()
        if not body:
            return
        try:
            self.wfile.write(data)
        except OSError:
            pass

    def _serve_plain(self, session, body: bool) -> None:
        """fallback_api 直通流(标准 hvc1/avc1、未加密)按 Range 原样转发。

        这条路**没有 moov 解密/样本表**, 与 _StreamSession 完全不同, 必须走自己的
        供流分支; 若误交给 _hg_media_blocks(它只认 _StreamSession 的 apply_patch),
        会直接 AttributeError -> 502。
        """
        total = int(getattr(session, "total", 0) or 0)
        if total <= 0:
            self._fail(502, b"media session failed")
            return
        try:
            requested = _parse_range(self.headers.get("Range") or "", total)
        except Exception:
            requested = None
        if requested is _RANGE_UNSATISFIABLE:
            self.send_response(416)
            self.send_header("Content-Type", "text/plain; charset=utf-8")
            self.send_header("Content-Range", "bytes */%d" % total)
            self.send_header("Content-Length", "0")
            self.send_header("Connection", "close")
            self.end_headers()
            return
        start, end = requested if requested else (0, total - 1)
        self.send_response(206 if requested else 200)
        self.send_header("Content-Type", "video/mp4")
        self.send_header("Accept-Ranges", "bytes")
        self.send_header("Content-Length", str(end - start + 1))
        if requested:
            self.send_header("Content-Range", "bytes %d-%d/%d" % (start, end, total))
        self.end_headers()
        if not body:
            return
        try:
            for block in session.iter_range(start, end):
                self.wfile.write(block)
        except (BrokenPipeError, ConnectionResetError):
            self.close_connection = True
        except Exception:
            self.close_connection = True

    def _serve(self, body: bool) -> None:
        _hg_user_mark()                    # ★ 供流线程是用户路径: 永不让路(2026-11-19)
        route = urlparse(self.path).path
        if route.startswith("/hg_dm"):
            self._serve_danmaku(body)
            return
        if not route.endswith(".mp4"):
            self._fail(404, b"not found")
            return
        # ★ 2026-11-19 真机实证(指南附录二 #19): 用户点播这一刻就告诉后台
        #   「有人在了」。之前 _HG_USER_TS 只在 _stream_session_build 里更新
        #   (要等拿到闸门之后), 后台分季探测(SEA fetch)因此不知道用户已经来了,
        #   继续抢 GIL —— 实测用户那一路的六神签名被拖到 1.74s(空闲时 0.06s)。
        try:
            _HG_USER_TS[0] = time.time()
        except Exception:
            pass
        _t_srv0 = time.time()
        params = self._params()
        _hg_sd("SERVE in vid=%s range=%r" % (str(params.get("vid") or "")[-8:],
                                               self.headers.get("Range")))
        if not params["vid"]:
            self._fail(400, b"missing vid")
            return
        try:
            _STREAM_STATE["last_serve"] = time.time()
            _STREAM_STATE["last_vid"] = params["vid"]  # 供预缓存判断"这集正在播, 不要再下一份"
        except Exception:
            pass
        # ★ 2026-11-19: 记下「这部剧本季上次真正播出的一集」, 供下次进详情页精准预热。
        #   只记 body=True(HEAD 探测不算真在看), 且必须带 sid(旧壳/公开直链路径本来就无剧集 ID)。
        #   写内存 + 后台落盘, 不占供流时间。
        if body and params.get("sid"):
            try:
                _hg_last_ep_put(params["sid"], params["vid"])
            except Exception:
                pass
        # ★ 新播放通道(DASH 双轨 CENC -> 单条 fMP4): 走独立的合成会话供流,
        #   不复用旧单轨 _StreamSession / 本地缓存 / 预缓存逻辑(它们围绕旧 fqnovel 通道)。
        if params["dash"]:
            self._serve_dash(params, body)
            return
        # 已有完整本地缓存 -> 直接秒开(准确时长+可拖动, 不经 CDN/解密)
        if params["quality"] in ("1080", "720", "540", "480", "360") and \
                _hg_cache_file_complete(params["vid"], params["quality"]):
            if self._serve_local_file(params, body):
                return
            # 缓存文件在读取前被清理/消失 -> 回落签名会话供流, 不报 502
        # ★ 切集瞬间(缓存还没落盘时): 该集若正在后台预缓存 ——
        #   ① 立刻抢占取消它的下载(数据已无意义, 且会抢走播放启动的带宽);
        #   ② 接管它已建好的会话(地址/密钥/moov 全在), 省掉重新签名 + 探 moov 的 1~2 秒。
        #   条件不满足时 handoff 立即返回 None, 走原冷建会话逻辑, 不额外增加延迟。
        handoff = None
        if params["clear"]:
            # 公开直链路径语义不同(不接管会话), 但同样要把该集后台下载抢占掉
            _hg_precache_disown(params["vid"], params["quality"])
        else:
            try:
                _t_ho = time.time()
                handoff = _hg_precache_handoff(params["vid"], params["quality"])
                _hg_sd("SERVE handoff dt=%.2f got=%s" % (
                    time.time() - _t_ho, handoff is not None))
            except Exception:
                handoff = None
        # ★ 会话(签名+探 moov)可能因签名 API 瞬时抖动/限流失败; 这里重试一次,
        #   给 playerContent 与 _serve 之间那段极短时间的 API 恢复留余地, 避免直接 502 无法播放。
        session = None
        _last_err = ""
        _hg_sd("SERVE pre dt=%.2f" % (time.time() - _t_srv0))
        for _att in range(2):
            try:
                if handoff is not None:
                    session = handoff
                    _session_cache_put("%s|%s" % (params["vid"], params["quality"]), session)
                elif params["clear"]:
                    try:
                        session = _clear_session(params["vid"], params["host"])
                    except Exception:
                        # 公开直链中途变预览片/不可用 -> 自愈回落签名 CENC 全片
                        session = _stream_session(
                            params["vid"],
                            {
                                "device_id": params["device_id"],
                                "install_id": params["install_id"],
                            },
                            params["quality"],
                        )
                else:
                    session = _stream_session(
                        params["vid"],
                        {
                            "device_id": params["device_id"],
                            "install_id": params["install_id"],
                        },
                        params["quality"],
                    )
                break
            except Exception as _se:
                session = None
                _last_err = str(_se)
                # ★ 2026-11-11: App 通道已熔断(连续空 200) -> 整轮重试毫无意义,
                #   多等 0.4s + 一整轮签名(3~5s)只会把播放器拖到「连接超时」。
                _msg = str(_se)
                _empty = ("空 200" in _msg) or ("空回已熔断" in _msg)
                if _att == 0 and not _hg_app_down() and not _empty:
                    time.sleep(0.4)
                    continue
                break
        if (session is None and not _hg_app_down()
                and _hg_model_get(params["vid"]) is None
                and "空 200" not in _last_err and "熔断" not in _last_err):
            # ★ 取址失败不等于「该集要会员」: 设备被限流/接口抖动时换一台新注册设备
            #   往往立刻就能拿到模型 —— 这一步专门用来压掉「第 4 集起被误报成
            #   需在红果App观看」的硬错误。(空 200 已在 _video_model 内部换过设备,
            #   这里不重复, 免得白白多拖一轮。)
            try:
                _nd = _rotate_stream_device()
                if _nd.get("registered"):
                    session = _stream_session(
                        params["vid"],
                        {"device_id": _nd["device_id"],
                         "install_id": _nd["install_id"]},
                        params["quality"],
                        cache=True,
                    )
            except Exception as _se2:
                _last_err = str(_se2)
                session = None
        if session is None:
            # ★ App 签名通道取址失败(注册被限流/上游抖动/该集无模型/只有私有编码) ->
            #   自动回落官网 play-info(DASH 双轨合成)。前 3 集恒可用, 后续集给出
            #   403 + 中文原因, 玩家至少能看到明确提示而不是干等一个只有声音的流。
            if params.get("sid"):
                params = dict(params)
                params["_app_failed"] = "1"
                params["_app_reason"] = _last_err
                self._serve_dash(params, body)
                return
            self._fail(502, b"media session failed")
            return
        # ★ 会话本身就是 fallback_api 直通流(标准 hvc1/avc1, 未加密): 走直通专线。
        #   这是参考版「避免只有音频无视频」的核心 —— 首选档是 bytevc2 时不再把
        #   私有编码丢给播放器, 而是在建会话阶段就换成标准编码直通。
        if isinstance(session, _PlainSession):
            self._serve_plain(session, body)
            return
        # ★ 不可出画兜底: App 通道对部分集返回红果自家 bytevc2 私有编码(bv62), 或整条流
        #   只有音轨 —— 两种情况标准播放器都解不出画面, 表现都是「只有海报+声音、没有影像」。
        #   这类集自动改走 DASH/网页通道(标准 H.264 avc1), 设备可正常出画面; 网页通道仅
        #   每剧前 3 集免费, 第 4 集起锁定(HongguoLockedError) -> 再退 fallback_api 直通;
        #   两者都不可用才保留原会话(至少仍有声音), 不回退成硬错误。
        _hg_playable = _hg_session_playable(session)
        if not _hg_playable and params.get("sid") and not params.get("dash"):
            try:
                # 先试探 DASH 是否可用(网页免费前 3 集); 可用才真正切换, 否则保留原会话不冒险
                _dash_session(params["sid"], params["vid"], "720")
            except HongguoLockedError:
                pass  # 网页通道锁定: 保留原 bytevc2 会话(当前表现: 仅声音)
            except Exception:
                pass  # 其他异常(限流/网络): 保留原会话, 不冒险切换
            else:
                self._serve_dash(dict(params, dash="1", quality="720"), body)
                return
            # ★★ DASH 锁定/失败后二次兜底(2026-11-09 移植自参考版): fallback_api 直通。
            #   官网 fallback_api 对全集开放(不受「每剧前 3 集」限制), codec_type=1 返回
            #   标准 hvc1/avc1 MP4(未加密), 播放器可正常解码出画面; 候选全验不过则保留
            #   原 bytevc2 会话(仅声音), 不回退成硬错误。
            _plain = None
            try:
                _plain = _hg_plain_session_for(params["vid"], params["quality"])
            except Exception:
                _plain = None
            if _plain is not None:
                self._serve_plain(_plain, body)
                return
            # ★ DASH 锁定 + 直通也拿不到: 与其把「只有声音」的流交给播放器(用户只看到
            #   海报+声音, 以为是播放器坏了), 不如回明确原因与可操作建议。
            self._fail(403, (
                "红果: 本集只有红果私有编码(bytevc2)或仅含音轨，标准播放器无法出画面；"
                "官网通道该集又需在红果 App 观看。可换一台设备或稍后重试").encode("utf-8"))
            return
        _hg_sd("SERVE sess dt=%.2f" % (time.time() - _t_srv0))
        raw_range = self.headers.get("Range") or ""
        requested = _parse_range(raw_range, session.total)
        if requested is _RANGE_UNSATISFIABLE:
            self.send_response(416)
            self.send_header("Content-Type", "text/plain; charset=utf-8")
            self.send_header("Content-Range", "bytes */%d" % session.total)
            self.send_header("Content-Length", "0")
            self.send_header("Connection", "close")
            self.end_headers()
            return
        start, end = requested if requested else (0, session.total - 1)
        # ★★ 绝不截断响应(2026-10-31 修复「0-10 秒区间反复重播」):
        #   旧实现把带 Range 的响应封顶到 _STREAM_MAX_SPAN=1MB。实测本源正片
        #   77~100 秒, 首 1MB 只能解出 14~16 秒, 且末尾必切在一个样本中间
        #   (PyAV 报 Invalid data) —— 不会自动续请求的播放器(Exo 系 / 部分 IJK
        #   版本)读到连接 EOF 即当整片结束, 于是回到 0 重播, 每 10 秒左右循环。
        #   DASH 通道 2026-10-28 已按同一结论改为整段交付, 本通道同步:
        #   按请求区间完整交付(open-ended 一路给到文件末尾), 边解密边写。
        #   整段变长带来的短交付风险, 由 _hg_media_blocks 的断点续读兜住。
        want = end - start + 1
        # 预缓存计数: 每次最多按一段累加(整段交付后单次字节可能等于全片, 直接累加
        # 会让 8s/40%/95% 三个阈值立刻全中 -> 一边播一边抢带宽下下一集)。
        _hg_precache_tick(params, session.total, min(want, _STREAM_MAX_SPAN))
        if not body:  # HEAD: 只回头, 不拉媒体
            self.send_response(206 if requested else 200)
            self.send_header("Content-Type", "video/mp4")
            self.send_header("Accept-Ranges", "bytes")
            self.send_header("Content-Length", str(want))
            if requested:
                self.send_header(
                    "Content-Range",
                    "bytes %d-%d/%d" % (start, end, session.total),
                )
            self.end_headers()
            return
        # ★ 承诺 Content-Length 之前必须先拿到第一块: 读不到直接 502(播放器会重试),
        #   绝不发出交不了货的承诺(短交付会被 IJK/Exo 当 EOS -> 自动跳下一集)。
        blocks = _hg_media_blocks(session, start, end)
        try:
            first = next(blocks)
        except StopIteration:
            self._fail(502, b"media read failed")
            return
        except Exception:
            try:
                blocks.close()
            except Exception:
                pass
            self._fail(502, b"media read failed")
            return
        self.send_response(206 if requested else 200)
        self.send_header("Content-Type", "video/mp4")
        self.send_header("Accept-Ranges", "bytes")
        self.send_header("Content-Length", str(want))
        if requested:
            self.send_header(
                "Content-Range",
                "bytes %d-%d/%d" % (start, end, session.total),
            )
        self.end_headers()
        # ★ 边从上游读、边解密、边写给播放器: 播放器持续收数据, 消除「整块缓冲完
        #   才吐」造成的黑屏与 0-10KB/S 速率抖动; 上游 keep-alive 复用省掉握手。
        self._serving_delta(+1)
        written = 0
        pending = 0
        try:
            block = first
            while True:
                self.wfile.write(block)
                if written == 0:
                    _hg_sd("SERVE first_write dt=%.2f" % (time.time() - _t_srv0))
                written += len(block)
                pending += len(block)
                if pending >= _STREAM_MAX_SPAN:
                    _hg_precache_tick(params, session.total, pending)
                    pending = 0
                if written >= want:
                    break
                block = next(blocks)
        except StopIteration:
            pass
        except (BrokenPipeError, ConnectionResetError):
            self.close_connection = True
        except Exception:
            self.close_connection = True
        finally:
            if pending:
                _hg_precache_tick(params, session.total, pending)
            self._serving_delta(-1)
            try:
                blocks.close()
            except Exception:
                pass
        # 播放接近尾部时安排下一段预取(拖动/重播时可直接命中)。
        try:
            _hg_session_prefetch(session, end + 1)
        except Exception:
            pass

    def _serve_dash(self, params: dict, body: bool) -> None:
        """新通道(DASH 双轨 CENC -> 单条 fMP4)按 Range 供流。
        会话在首次请求时构建(init+sidx 四次小请求, 仅约 3KB), 之后分片按需拉取+解密。

        ★★ 绝不截断响应(2026-10-28 实测定位「线路只有不足10秒」):
          旧实现沿用旧单轨链路的 _STREAM_MAX_SPAN=1MB 封顶, 把 `Range: bytes=0-` 的
          206 只给 1MB。ffmpeg/IJK 系播放器读到连接 EOF 即认为**整片结束**(不会自动续
          请求剩余部分), 于是只解出首个分片: 实测 PyAV(ffmpeg 7) 报 duration=5.000s、
          150 个视频包就结束, 表现正是「播放几秒/不足10秒」。整文件本地播放同一份数据
          则正常 211.844s。故此处按请求区间完整交付(open-ended 一直给到文件末尾),
          边解密边写(iter_range), 单次响应不再人为截断。"""
        try:
            session = _dash_session(params["sid"], params["vid"], params["quality"])
        except HongguoLockedError:
            # ★ 站点锁集(每剧仅前 3 集免费): 立刻回明确原因, 不再等 4~7s 才报「线路连接失败」。
            #   也不再做公开 360p 直链兜底 —— 那条链是**整剧第1集**的 10s 预览片,
            #   拿来充当第 N 集只会播错内容, 还白白多花 1~2s。
            #   若是 App 通道先失败才落到这里, 说明是取址/注册被限流, 换个说法免得误导;
            #   若是「只有私有编码」导致的无可出画会话, 直接说明, 免得玩家以为是自己网络问题。
            if params.get("_app_failed"):
                _why = str(params.get("_app_reason") or "")
                if ("bytevc2" in _why) or ("视轨" in _why) or ("编码" in _why):
                    _msg = ("红果: 本集 App 通道只给红果私有编码(bytevc2)，标准播放器解不出画面；"
                            "官网通道该集需在红果 App 观看，暂无可用线路")
                else:
                    # ★ 2026-11-12 校正口径: 这里不是"设备注册被限流"。实测(App 通道 + 官网通道
                    #   双失败) 的真因是上游取流接口 /novel/player/*video_model* 对我们的
                    #   六神签名只回 HTTP 200 + 0 字节 —— 与身份/版本/IP/请求形态无关,
                    #   重试也救不回来。写清原因, 免得用户白等或反复重试。
                    _msg = ("红果: 该集需在红果 App 内观看 —— 上游取流接口(视频模型)只回空包, "
                            "第三方客户端拿不到播放地址; 可改看本站免费集或换剧")
                self._fail(403, _msg.encode("utf-8"))
            else:
                self._fail(403, _HG_LOCKED_MSG.encode("utf-8"))
            return
        except Exception:
            self._fail(502, b"play-info failed")
            return
        raw_range = self.headers.get("Range") or ""
        requested = _parse_range(raw_range, session.total)
        if requested is _RANGE_UNSATISFIABLE:
            self.send_response(416)
            self.send_header("Content-Type", "text/plain; charset=utf-8")
            self.send_header("Content-Range", "bytes */%d" % session.total)
            self.send_header("Content-Length", "0")
            self.send_header("Connection", "close")
            self.end_headers()
            return
        start, end = requested if requested else (0, session.total - 1)
        want = end - start + 1
        if not body:  # HEAD: 只回头
            self.send_response(206 if requested else 200)
            self.send_header("Content-Type", "video/mp4")
            self.send_header("Accept-Ranges", "bytes")
            self.send_header("Content-Length", str(want))
            if requested:
                self.send_header("Content-Range", "bytes %d-%d/%d" % (start, end, session.total))
            self.end_headers()
            return
        # ★ 承诺 Content-Length 之前先把首块攒够(≥192KB 或整段更短时全量):
        #   ① 读不到直接 502, 让播放器重试, 绝不发交不了货的承诺;
        #   ② 播放器一连上就拿到一大段数据(含 moov + 首分片), 探针不会因首分片解密慢而
        #      把整片时长判成 ~5 秒(实测 ffmpeg 就是这样把 211 秒的集当 5 秒播完)。
        chunks = session.iter_range(start, end)
        head = bytearray()
        try:
            for chunk in chunks:
                head += chunk
                if len(head) >= 192 * 1024:
                    break
        except Exception:
            self._fail(502, b"media read failed")
            return
        if not head:
            self._fail(502, b"media empty")
            return
        self.send_response(206 if requested else 200)
        self.send_header("Content-Type", "video/mp4")
        self.send_header("Accept-Ranges", "bytes")
        self.send_header("Content-Length", str(want))
        if requested:
            self.send_header("Content-Range", "bytes %d-%d/%d" % (start, end, session.total))
        self.end_headers()
        try:
            self.wfile.write(bytes(head))
        except (BrokenPipeError, ConnectionResetError):
            self.close_connection = True
            return
        except Exception:
            self.close_connection = True
            return
        # ★ 首块发出后再后台预解密后续分片: 若与首屏解密并发, 纯 Python AES 会互抢 GIL,
        #   实测让首分片慢 3 倍(6.5s), 反而把播放器的探针拖超时。
        #   (legacy 直链走 _ClearSession 时无 warm_ahead, 需容错)
        try:
            if hasattr(session, "warm_ahead"):
                session.warm_ahead(start + len(head), 2)
        except Exception:
            pass
        # ★ 下一集会话后台预热(切集秒开): 顺序观看时用户看到这集开头, 下一集的
        #   play-info + 分片表已经在后台备好, 切过去直接命中缓存 —— 这是「选集1能播、
        #   切其他集播不出」的另一半解法(把建会话的 1~3s 和限流风险挪出切集那一刻)。
        try:
            nxt = str(params.get("next") or "")
            if nxt.isdigit() and nxt != params["vid"]:
                _hg_dash_prefetch_next(params["sid"], nxt, params["quality"])
        except Exception:
            pass
        try:
            for chunk in chunks:
                self.wfile.write(chunk)
            try:
                self.wfile.flush()
            except Exception:
                pass
        except (BrokenPipeError, ConnectionResetError):
            self.close_connection = True
        except Exception:
            # 中途取流失败: 只能断连(Content-Length 已承诺, 短交付会被判 EOS);
            # 播放器通常会带 Range 重新请求剩余部分, 比静默结束安全。
            self.close_connection = True

    def _serve_local_file(self, params: dict, body: bool) -> bool:
        """从本地完整缓存文件按 Range 供流(切集秒开)。
        返回 False = 缓存不可用(调用方回落会话供流); 已开始响应则返回 True。"""
        path = _hg_cache_path(params["vid"], params["quality"])
        try:
            total = os.path.getsize(path)
        except Exception:
            return False  # 读取前被清理/消失: 让调用方走签名会话, 不报502
        # ★ 旧版遗留的 bytevc2 纯音轨缓存不能秒开: 验不过就删掉, 回落新策略取流
        if not _hg_cache_playable(path):
            _hg_cache_remove(path)
            return False
        try:
            os.utime(path, None)  # 读时刷新 mtime, 防被当过期清掉
        except Exception:
            pass
        raw_range = self.headers.get("Range") or ""
        requested = _parse_range(raw_range, total)
        if requested is _RANGE_UNSATISFIABLE:
            # ★ 缓存文件比请求区间还短 = 这份缓存已经写坏/被截断(正常预缓存不会这样)。
            #   此时绝不能拿它给播放器回 416(会把"缓存文件坏"变成"这集播不了"),
            #   清掉这份坏缓存并返回 False, 让调用方回落签名会话按真实长度供流。
            _hg_cache_remove(path)
            return False
        start, end = requested if requested else (0, total - 1)
        # ★ 同样不再按 1MB 截断(原因见 _serve 的 2026-10-31 说明): 本地文件读取可靠,
        #   整段交付即可; 先读首块确认能交付, 再边读边写, 交不足才断连。
        want = end - start + 1
        _hg_precache_tick(params, total, min(want, _STREAM_MAX_SPAN))
        handle = None
        head = b""
        if body:
            _hg_cache_protect(path)
            try:
                handle = open(path, "rb")
                handle.seek(start)
                head = handle.read(min(want, _HG_LOCAL_READ_BLOCK))
            except Exception:
                head = b""
            if not head:
                try:
                    if handle is not None:
                        handle.close()
                except Exception:
                    pass
                _hg_cache_unprotect(path)
                return False  # 缓存无法交付 -> 回落签名会话供流, 不报 502
        self.send_response(206 if requested else 200)
        self.send_header("Content-Type", "video/mp4")
        self.send_header("Accept-Ranges", "bytes")
        self.send_header("Content-Length", str(want))
        if requested:
            self.send_header(
                "Content-Range",
                "bytes %d-%d/%d" % (start, end, total),
            )
        self.end_headers()
        if not body:
            return True
        written = 0
        pending = 0
        try:
            block = head
            while True:
                self.wfile.write(block)
                written += len(block)
                pending += len(block)
                if pending >= _STREAM_MAX_SPAN:
                    _hg_precache_tick(params, total, pending)
                    pending = 0
                if written >= want:
                    break
                block = handle.read(min(_HG_LOCAL_READ_BLOCK, want - written))
                if not block:
                    raise HongguoPluginError("本地缓存交付中断")
        except (BrokenPipeError, ConnectionResetError):
            self.close_connection = True
        except Exception:
            self.close_connection = True  # 承诺长度交不足: 断连让播放器重取
        finally:
            if pending:
                _hg_precache_tick(params, total, pending)
            try:
                if handle is not None:
                    handle.close()
            except Exception:
                pass
            _hg_cache_unprotect(path)
        return True

def _start_stream_server() -> int:
    with _STREAM_LOCK:
        if _STREAM_STATE["port"]:
            return int(_STREAM_STATE["port"])
        for port in range(_STREAM_PORT_RANGE[0], _STREAM_PORT_RANGE[1]):
            try:
                server = _StreamHTTPServer(("127.0.0.1", port), _StreamHandler)
            except OSError:
                continue
            server.daemon_threads = True
            threading.Thread(target=server.serve_forever, daemon=True).start()
            _STREAM_STATE["port"] = port
            _STREAM_STATE["server"] = server
            return port
    return 0
def _b64(value: str) -> bytes:
    text = _text(value)
    text += "=" * (-len(text) % 4)
    try:
        return base64.b64decode(text)
    except (ValueError, binascii.Error):
        return base64.urlsafe_b64decode(text)

def _branch_one_bytes() -> bytes:
    if not hasattr(_branch_one_bytes, "value"):
        _branch_one_bytes.value = lzma.decompress(base64.b85decode(_BRANCH_ONE_B85))
    return _branch_one_bytes.value

_BRANCH_ONE_B85 = (
    '{Wp48S^xk9=GL@E0stWa761SMbT8$j;R-wN{#^houf7QIIVU7<Ew*6C3?&vQR7`VixMIZH9HyzSRN)dgt5HsOFl)*@6hSxGmq5aA'
    'QqcTJ>uEXt3ca?@+^++8<`vdWaS1a!^(@3piHN^UDea^utz&m68PwK)la*43U*mNYT~Az3vWRR9M@u9%`>|`oTuVAm{6Xbi7<B{L'
    '+9%}E{{R4tW;N$iTuuPgJ`u;tZ?qE#6f{J&gM{zloCXZoG-hquoMj#I1srY?B&~p9xgbUzb@!5*4S7ma&y#>iUoW)6rJ_BOyLIpL'
    'xODyDEOHDUy)Hr^$hEEodD$hbGrZQIEu8`Tb_H;~Z>VMWKW5~p-hONtZJoi*u&tO=m69!Z>V7E`+W`F%rB6Z`>9J*SJ%Azqgna;j'
    'pyLxZi;ycJaM~j<o%H|7!w`?YyEm7i6pMnWxuw4z`~B6UKR|wY@2gl<iXrJDd{_1*$qp;ibMN}xIL<*Gi$aI_ToO8niDZ|W6uz1!'
    '%)Ofu3qfRq1h1p__0g|vqG(?;aP76#`-*@WsTbSc98!AL83wt_4q^NHqSkY?D&ko53i_{F9n~l_{x^5C{H|fMAIX4f`wb7ERjZ3y'
    '+#;VMHu5P=Jv3&yp^-ASDTXYC%$TxN7n?j-=xsY0676yMQ)eWeYkG3JD<>_>t{HhAIxC^4(?8&VcUx=ux(qrgcIAXU5Yosc?z1$('
    'FqfP|)2$ve(&}uw;(uxdO>E6dMMn^`79eTmC_B=qkOB^y=1A8sQi<MgW~fDdW0t4{^<IjM^J?x<&Z1M)pYO&uEA!yRw?Np_Eoi{o'
    'V9dD%VA6x*g>j#h5;4}+#ILn~##Qh5V8-%l`Cgcy0u7DR!N$07Q0#BWZ9icP<a5UiL*HS#iW;QiR{)ut8&c9ibCtR^s-hvxT<B5I'
    'pZF*<3Mz685I{5Bn03e7@&D%xea0+oBiI=#Ay^38D377%<QuMZ-O*%Tv;8|=X7k@BR9~m7iE|@?x%zlQ3NE968S;+Y@OKTIO1nRQ'
    '%$PlmG26EWG&hsL(A8Kvzr*S5Ay&gwR^Qs5EP|lmJc;6eX{5+3>-W3P^XQYY)|Xa<5v$^`p|naVLW^*4x>oTf$}?2%{6bD};l{wp'
    'UXx&>{O<J~x}|>(!V18p93xBW_5+H#yeu03vRjESLXD$A9{yVQwj)I(NohO>ORrTjPEA{?DAU0dxSX!K7471{McHXwNi-H;o*fS{'
    'A^u%?y|GH!Rj#yLuLt`!o<Kf)Y(ZpN4Tz3<fO`#$DE7bF-%oqDst*3_DWg8nZiEfL0Og$<i9XRgsx?2^G>t{jYLYX|a)tAG>|ahQ'
    '(CvT4r8nG+e1c=US5#<;4qieQKmF}v#Lir5E|do?DhNZDSa32d|8J@+jja&PG#}{s>QAtW@PV$U?q=(1XE9c#V$_wg+bp&V&B)eE'
    'w|E7%&@=fW46%KQT|hx-6(^7@;GSAuQiVAKWj{$=N<Dko+Tu^~&_g4k&tWyT+RiABes%c{2GlZizn~-ml%l&HeCQ7Y89{*{FhFJ$'
    '%A0T5Ok9YTqU!Y`FOD0Vll<93GAUvEw{f##S5Na@_<&-g^C8;XNP;Jns4P4`9G&OuVy9F{ye}9pZXFBGaV{9GqWseFXXDkv-Jtr#'
    'X`v5*<V}u7WzA@LlIItpV&L%Dnu!B`Tlz^fO$|&4Ecr^f5@l|Pk*?l`Q0k`=`(J9}mTP!oxXK|5+g>iFaV|-^t;>U+e*p}pUxsGg'
    'R<;C@A<@#B?1bIdg$yI+yA6AxY23cPa12A79#Fv)!=h0N+GRs0Kg078`}Jx76kkmF2?7`fU$Lt8m3@5>LUp7)McaOF3%leJQMA(V'
    'z#j;PC$N!2YwiDp$FdZE3B6)aNBYUa(TNaoy8X~=byBHab^*nv9%*}Rf54ca_b0AXoR_G3a@6Q#ZFpU^6?~3S9&n|oyDT=y+-aSh'
    'n_@mxq0;KkI{N4=aOj0w-G;T1{5|jUk~rpYu}~n&xeXONR{x@w=wxoIjOh3^cwp6#*_zNzKwGmt%gS9r?F8cMjKT$lB|br+51yB2'
    '=wZV7fy7D{`(29#`6Q#QIa%hm)is>KD_ry#_H*-F*|Z?%Qv8Wrj@X=do{p=*x3Fz@7wS7@0b~~-n@Ufde^yLqtQCm?0O`Da6nn-j'
    'r9Pog2fjAFwY<gel`&!+$DANDLZf`IKhg4BZGPdEYX1n!8rS+gQ7lP{?{KO45vsUu2dS7*+lGbck?L*-g91mpEav%V%JY1;m@7bb'
    '!~8*@(PmIx$hM4)kQD#-N9l_sU8UpQyq;#!2cR64Gr9}3BImqV(P!p6uw?K%E^%~`2F*P-WIQ3uw-kIk4m<8@RYF5W+XhoQx`p6k'
    '+9I#{E}8>IJkyQ%q6436nF9t#Lsz;}b$hp5{_)$_DwZec8D&xJpU4!-(s}b112NIK72XtvrrGX22}y~3_iro{&MnhETA+DaK?Xi('
    'Q0J_&dFeJ5#7fK#kt7e^e@c1D7iOsd7Y$~wsRTJ#qi|^(h#yWd2}FIU8B9IG^z<X74^tO-6ur(^CZ13AW`UFbC{Pe%@)oIN45MqI'
    'PHdq9D!Kbze*P?h!OC)3qiB!l?49WS?)rHvoGtFxap`)w1=tf8AMQ5IfrG3!9*(uQp>&-907)*(j!(qXjiLbP^#}@|w33k4F~`7m'
    'K~fLbR%d?z%hl(M*M#B6)+ez&D3$JDYg5AF2vDMPEE2G;dt-P!gtE!qaJ41%TjxghS@IBUwUEIbBB|AJ4?hq}BLavJ+^|F^sE80o'
    'uLA?B96n!Yic+9jWQ6baLx|+P0BjCKJP6CmKDt5GssWs1oekHG4ifxLAKG`*ebaE=-5kobMB}Pz;R0REqN-x}q3%W$B*jB?E{A%B'
    '2MhzK1%uoumz1tpa`{9cjKqgYo(@1|z(N)PeGvIibln>rkSAlt;@TjZ46mVE-PxOR1;;0DloppysYZl<liKBRKRt?9$YPa;+3T}O'
    'tk(2rC{(dZQ`ym+rqP^|wr0OI>e6G|A!P|?bB1T7wCbzf01t(nEUGrFWjeMlraZ}~O%Xn~3S`Ij?3XhZJj44r^n=^V1+N&4lbxGo'
    '0!x)@u1Oh2G558Kzoz_xRv^@R+Sg`Cz7G*Hrru<u)3M&MHearUo8*q=Tm|q>F#dZW2&@Gr5H7wXs&LAz?4wE7`UwBTRkeMY-w&~x'
    'xYPt=bzf(89ffpeR@daZBH>+i&9AQXz8Ag>QY~)CA!cmHgH<ADaviZ)5dYJuj+}hxlHaonh`lzE$v|TZ2F?t}1iK6w3;xx3i`k5E'
    '3fT8$h)$9gl59pjn9!Wyy(CiSm)fITqjj_HC6bB*xqNUV@F%^;AJG{&N#upHz)q{2eGtJ{3Vt*~?n6mbI5?3tt&&kjlS^Jk`5AKk'
    'stC&F!}ev&(y?w&Bj#pL<xuFqZlgCPdA=?Pv0St5C9@`p^%+}>PV`CM4&WXiAA=p%;HSE^I8hyHb@HbJlKm9(B<&rvxIdWJ!Ra`W'
    'hBT1d#{e#>cz9y9sU9Z>FD5Whu?djyd$z^Ls@m~rs_#3A*V$?hFlmO6p0uz~8wP--L+&#T9-XiXKJ4AQ%8r0jK1b6h*9Wi$-*5_l'
    'O#gg!K%y%um(KnRmO)=2JlcF+X}hP7Gn{v@AW+9!+?D4&s3dzwJ?<}0CzFsHw)I`q@f#x}7%g)SCviR=d%M!Rmu0E64)p8)od~J;'
    '`uAVx3hx(ZmT&ZB5FN_#N-S9Eo!g%GuzQb%boa1Ar5RHkT*|?FDT530rxbxdzA|UYb0wSBm%7Qn@nee@gz=>xU=<{_-qSfw5uiL;'
    'Mw2t@X*I@v5gyeO;Azw^vnq!jZL<eeC#YGoyR%FFGgKx7>CTY%Y{$jEnTUhmlE>vWa&xR^daeIgtPS9t@UxM+5D(jQtQ_K#m>{iU'
    'O?L(Lsk3<&K&Ums!V4(!0{&6z@!u^0I%2ikvMuCv?M%o^RU4iL9Ul=Tq`Qq@Y|gl{oFV~Pg{3!t#0?>Pb^@f|3o+DkcL3`=U&&99'
    'n1ipU;k(6$Nz26d3+X9kD2Xa;);f=qm`iT8!@&Qu*cJ5i_@Hd;W4ON2#^@~rt|oiREpd1zc0fLvL#d((Kta6BI3vAn-V@xZV6?gw'
    'BF+>*#3Zvm$iZ0&*L4xFf>P65Fs@w&+C#wM^s41lRJlT>3OUK+H|^M(l{gmrAm#*VIo*I{)6)`Nzr6!nmw#7l;a=;Tn6ly2vS7=!'
    '4~fE_r9)9&$7RnSmaUHleEM)gsGR)UePI2Z;ewO0?U{4Hj^NSpP?ZKTS1ny~#up6i*JvMIBxfjm6!LI8GWXS)_4~GP0Tc`k@RHlb'
    '?H*yz0Ro+%R`J|{HtsE%xxbx|k*{5o_xZfD-4bteruCah1ep@1vlv6^uCy1}`{fpW42@`+Mu;V?l$yPujd?<|dg(yXnEsC)#1?($'
    'zKI!)WJ{_o-+z`%>g@GCWa}v981h|wyGx=%oNo$4GCZGs6t-$my{R~~VT)-|t0xOmFH*mG*~zgs#tB&P;ZmopQC~^2%k>{0d<p}3'
    'yiuQU#kl%qM@J@o1s$0?AI$+a`tuRJtV4h2xCDaOMA266*nM}E2{;$JcVMOTdlEtNJv@?I-2L%@2q=VCUrysWM}fF%iaD0e+pt)O'
    '8cDVSi$j093_3X&BFLbb<ehj->IwfZ|8hkc56tni&2PBSpf)>hw3C=z-?+kQb#d26(o17askq>W4Pr};0!JE#@sxOF9my2)h<;cb'
    'qT6pG$%k6+f=FhWam9}cQRXZN5wlU$%U1vcZ{jIriu^h(0M*xQrm~b4xv+A)2*h{|*OUZHRs|f|)GEKa&*g~)W2TtT@sp!Yi~Jp6'
    'wj$ze7Qh-nn-d7f*<Tva>4;;Fh?D`p1icS86F*iA9ztj-WD$>79%gsB#1FbG{_>5LsYa?X69@8s3xd{bEr<N~$Y>`6YU0#ux0)++'
    '_%@p1W~Su8mIu&SDyjn!G5Qr|8K|Nb9}JFJojQ+6p^;w+uT6lnyKtZS=3elR)`hl>nFV_s<6^h;+(3*4)YFb;uPh2sE(;xkw=o({'
    'rYtN4S@zdyB7&z_aWQZ;0%0E*48M`@aATEdR@V13+j;5YhV?niH+U<3IVS)kl|v>n;TU6E(jG84m^*Zt2HF%yZ60921r25wAoevU'
    'fmk@6FhGsIlMK1CsV8Jm4?>-}sW4nU_xov}%a{Q;0GBl>+%-!r4`9mrOw6!D_zy3Kwa6^~rCkp^A1C1|-Jv*l9M=p(toY6>j|X}F'
    '&J*W-E$Lo`K*Nd<EoHO-T}2;3saoc$h$~Cga?D2<*&5Hg46wV3^&u}eJhkX|agkeS8;CBK7iTXMl!@!z3#Xf2x*z*nF)B7N^U=Vx'
    'B1}XSW_z$tJhrx*(Dmrr(Zpe6?bMoEU}Hd$5nq02d;8BUsG-9!=<GO0R|^ib3p+0%`}yu_v~J#U1ypv5yk<wJ>O**eB~TiY`XMSO'
    'jw!2tgE@FcbNS9HRi#}gs*>CRWVgjZ+WHLslM%L{zLlX8<O*U*kHTO10bKQ!rz((U%!zunm{*;U4v`f=tki_GYSn_(WA2Q8P=Uk7'
    'YSNM`v$C{T^NR!Hx9ak32Of6EQM^virk&Mt_!gSCwpt|c<Bx7L(PQoVzQ$tp*1$Qn_;wc}g~yzw-duDWuhv`_SQ;@;W)swM@m4Vb'
    'W8AezVn#N9$eYHZ>k>UAErfG>z6II2{1c-NL1G~)I^m>#6?6%=NdcxVnD#ni3uWui)jx9C4=W~kLY|Oe*bewS|N8*!A|#x($!+mR'
    '&gaDU{A&eA&TJ~XwQ`Fl%NrdX4IS10ui2`WfEQ~bHe>|0ky9r;QeKb->WHB`kP<Z+-rb-v6%0~3m7?si`($DP(UgVNbXscA-z7T&'
    'BXqY|qYp+5s?p-tV9KAT`%Lp&5FG+vd$KsO$q>(B+bZ<Ei~zr+3)btP8>-ZV!rzOtPOZt8Tzpn97eQ+wLh9Tl!))xz{-b2}kkE)X'
    'EJG1G<A2Xjg)~Ie>3IPJPD;I6su@*;N(}z!o7+h>cAl{jEcZ2<pFrdhcbK-&I%8!iASA~9B`vDzLN3vW`c883<BT$M^gS3-#&^WI'
    'LaPGGG|E;t&g46)d;@BlL&Y*3TS~FomoxyY%V}Pk=!S-=MV^{`_4HbM-h9Yp8TC*Z1}*{l<!U)PYL@jc@=-i0{QK6{pE8y3AC#bp'
    'l9ydw1bx^a*@@o{E{{lozQxm*zb2_;&9t(7?XIcrpX$(_zxvcvGE?2(4pMG#-_Z%)u7M(X#=t?VqDUmnx$qkPx5p43&eK|G@e;E*'
    'bjQLK!U%%6Tou#CZjwn|W-T|PT}A8LCPa(L@7n%1m>lfCJ3Ne0NKDBGgit}LYoOSmsl1ef0PEllmj*@Js#r6w08Lh9+bSeom$_*!'
    '5|r6Y4Dx}JPapC_RA{VAT|+ZpKEEoA@4)`4S6pmCKGSZTTrRNRB@V7-ucDbG4nM^oJlA)h97s`h>~c&iC{2ig!d1#Ms|2EpI4<pg'
    '5{k+uapUbX&0|$96o+LU(VI+VYjGtVqIV$Uh3`7JiA?nYTAi`>VS+bD+GS(^tdl5+xK6nJ(&b5xU~owi2wxtJwuQfZM9MOwx0S&Y'
    '0M|tBN1P+_SY#BSCCwPqU4kW7U(8c0F&W4nF1xcA91f)B#zz{gL3*#w7izhnq>*o-vc{mLA5QT^YFI*ri12A+GoT(*4sD|;Di3L;'
    'ddvAmG-l-X;ZAVo5xfgM2m#Lip2TfW%kJ?d*tAJDuo;B0EcW}mr$d+~fQI<{!iGQe0|xatE}eU4w=svBpHR<fP(6WoFy&FT8NGV8'
    '(&Q+7Y;%mbwDXyAtMj{#^RRn?x;8cRw3_SKOUhQYa!+q1OWqIlj)JZrOT^1u$Bu;$Y{3nEyc7#(9Oelrup)4yx6w}}2nJRD4O|)s'
    '%rB{_+nfdK5eNdcBW`Z9BIod+IMwsclUxn(!bp2P0C7SD8_EA1q+IBikyuTHEyw!3xuIJaTvfb8c7EPcg_1Q!C~I+Tu`$dQ^{tD8'
    'gUR^F@;|pVI(>9nV9L4ct5-EG*Q2vOh7|QvY@fsu-mx4=)2$W&H%Bv*6Pkqo!X)sGUjZ*w?($clu1BKNR!cvm&l_A4!QaMjH<)|8'
    'n~62K-9(7nUGvuX);0QFvfsj__uhI8O;kdf<L3V*IPRzzDHf|ly5R+Y${!EQG?PpmLmZcy7n{u5$Ua0QuI(2yZsq;qPVdC}peq^0'
    'z<@pjzs`{sAq=EiGu9Zu+w$ZG0ss(;51f8bw)di87Zb5v+Ng67DfaSH=IO^;AYi6tkt^qUHR;7g(k?Vefu`^xoQN4#U)%-JB;8EM'
    'fQT`aG&H`LFoR8qO}2be^6`gmM;n?H_TU9O4M)BE6(zNvxy&tDQKK}R@Gy?a8rvU7vhZ$)+ei#!QQJ+GjyN1|T=)K-%FGHQA}M(+'
    '{CK+xt4R$YYgYPkZ+(JWiO4IwTumqD+v@f?=)w_CvftQMa>TFkgOHe@qOnFRSEJtXUJpu+LXnR*N4v`Q83l2{m1<!7cv4+eKzRpV'
    '2($w<QJ-5OPeQ6Sbs3`oUsgo-SIo}`aMI5R709Et|3kbwyohKtqkky8-SiNU-g&<Xqi5x&!-HhOoNw8lf3gR}HgICxVvi_#kSC9)'
    'wB!Ay+V?oB77Gr3qCQPEpF`s{=+%{~77M(Qz%mS?J$rj8RIJhq*k~4KsnvBFZi)F2=<j9bv;N`cK71xsd^U=)`imfOGvOI6yCL9t'
    'u&`eXa1#S>pvspU*&UREpagCvg(lKkm+jlKin}pFVycXE6L%w(vH&1}baI9hBwpzi>I<c3v>O466<?IPbZQ=$JR~w7xp*k*VFacd'
    'Ev$B@D+QyksU7=6>7L%@%{_50Sj9%@XzeAAOqip=#fq?ykn4q)2(|F|?HnUV5;G%>lG*m}Au;xPFQ4(+j;)-1SD^9BtFjE^O?z}w'
    'uU|!m6Hy#z2M>UblgTLeaF%`8f16wkT><Ui+TSp}e70Y3l6@Zywj0Dv=uQd*K9?KRag-yLHji0#P!`p}>fnKbEb?e@em~s>XttyK'
    ')TceKHQ-~Tnz{k+grpi-x2T;K=yM_^%S`iDEe!1{lj%g!G~tdPIc}F1V7n8}8Nk*~w27SR70RK(##!BZ^@G6-XQEb<XjCmyJeW|2'
    'XX0>9t|3(uBG74aC&5gMh<}|_L8@RrOvt1qn^KyK5@*eAErDMMa|H4mlpeX~;P@EIw^#%8$Fs3W*5yK!O*hzqcb-^@pHmxbYO?i7'
    '&%4x!c>e_}-F<nWRhBR%3=2)xzCHs^{<K7x*m|<326#w9!z`yerW1}xe5UXui?A2ej9YGoX%gTbL03dT!(E(sf>%GGS6Z3v%bqA9'
    '4&dC6(7GuQAaO7{=>r%0nX@Q*tc%Q^bME5x!^o=9e2DXGmRdV?tK*Ze`U*vd^Cc)i6G=%2lu6SA329j44pM323>Q}aW6O}TIN}PJ'
    '(Y^EKmiAHwt}ZeXj;B$)P;W3qGjf*z6K>R6{s4ufaa%$47e&d32a{7%7`^=alj<NPhZ@hrzhw;a#18X!#z3;X>ldOIo_7_`9PMfV'
    '<86~9RK11O2Dr2@VfeqJ)icEr(oVh{jrh*<GEoJ|tt|5^L>o6W7ZNCf8jo-ka?*2<v*ArvW?28ls)^>>c9zWz4|pJ^$coH__5~}='
    'Mj)2(s#paw69f{;*cw2J!qurM{7Qwa!$noN5)<Y#1iWs;q8UC~2obh<a3<t9LyEgExq<yEfT4Mm(C+LE$m6s3$VS9bKkfQ)EW0|@'
    '!lyspCdGd}*}LySa=mo}lm^U7;%hc6_b*`k*A>PTcp)EoZhP@)Myju?zy}cv6x0d0J+gd~7-ByisLI|O>X~<X^2b7+uyX?^w|Qy#'
    'cod8xtTucA9uQ#BEVOLX@^ZZJDym^TA&G^UOd-BN3&jFO%zpa1qAQBQ$2$KwYFL7gnc?1|NCtBU)c5g*+y+O?9GPn%0BPvtEY&Zk'
    'Y906LZ{vwED1*AK5pGUF)e!*f0FPgD(Ecs+F0R<)qqRk)^WcrAhga_e#QaKU7;tDMj0Qi0)yCV!K&A&}V+zYx9w#aTHoOz6Ws^NO'
    'e}@L5x^ldz@k_mQM9=dhSxYFr*K1pdF&=LR3FTQz=m0rD>HCtJRO%=b97P3M=iYoR9501E+f|zhkdjB-ml5ulYLJmy$;X})JU$+3'
    'zyNT=s|&ZPb^&RRoPE7Wytzt^5i^-iyOFQO{2n1MjAr68i#lYjQNZ>4=eooL+zpM&E4Jkv6N6AKqDj9<zDA8vb>hEF2H3f)Ehqph'
    'I$`&19~xp|KthQK>8t|DOAF0Fq&AUnTMuf6Q`n`VsVE(_4L~E!cl}FQDg=W+@HIkucI9Q2%PY>X`q)7P!lf>fPm4&yX5&a%bZKEy'
    'm}FRrxHg!l1$y9y<eVyWWULXlDoC2j#@XxmXGO+0F>Ss$ukj&~twB;p_?hAab<M?AcX8KE2>Q`}9Mgt9Y23OF3A&X_>oGi<n#;$j'
    'BEXenz0@hx%7?+1$S)@(_&&O+g8x<~E>GXT>tUe>LAG~6d7{>2=VA?$j2svmjI9LncaGVXPfjK{J9fDKJ}7Z+(7%Sy;<ZL>Z?g;K'
    '7rYq|cO>Ma^A(!fsLpc`Ov($85(=_aJTcHz>vfvj)8LIb_vkeqBjdiddaQl$Cgs@;xAk@-%pjZ7;VnIFoD7wecc47Pj<RPokEU=w'
    'k{h%I+G>S4z<AO|;h%k8`JLh<>81ELs8~#u1ku8y@4?1EzR}~D^1Xc-^Z2{`=hMlANbzs{o6#@S2T!_-b^~V`zxQ4kKB^mHF*;r*'
    '6Y@H<<CsJa#Oq9;Y*T66-+(OWBOb*~$-hGY(K7#g?h&LUPT{hU3VT6*2i0(+uiRoUs&{rWb7?y8c*ao7<8qnl%F@!3zh{8F`$Gg&'
    'b6*)k5j6>d&y(Wf(Y&q8zyyKBlvy}_Y&I{%!f#$Dgrs}F>QGh*hn2}#WNst6!Q?wz%p0W6njR>>cz6a+No<0vS!G=N!4Y^o+q-*U'
    'yD$@p!i|$I@`{X;v1fX|k5z*J{TaL8RKb)T!vpi_gd$?mOSdG)%3qc4ix46SfP;eZM#Ii((=+We!%sKq3UCXmEEi`{eY;(`rmdqV'
    '9;(y1{6niqWj$+zPeg4?MY__EReO|KGj2}I%NObBmiEKx{CB!o=SIv4ZU2KJOMhs^ZQqbs7obl9^|8){XqaNp+(039&^000Sa^h&'
    '24%u1SGd{X;_&jh|1^|z3t%L-=xP*V!u%w_`$IegUxv>39@ku+aJiCq1DyW6ayl{SLUVR268{cZ7$oh(Yh~pAabC9C3`>B^8i3jw'
    'cgyaT1*d%;V&x2?QGZSpJyN+@7O?W_)zWXN34Eoez%c<|^4mu<_KPoCRvjokm69iJ4ACJ``8J)wK6{|9dL=2{C6~&fSHc!~4x&mH'
    '_m^imaD|EzFcow!V^y|CI~T6}1`sCH{ZqL`LG|rvl7UeLtOOY@id@bc${0dnFCBGw(}}p5kA*qB*?g^Av553SNeW~CO`9#pr~P~q'
    '%2(z1>q&+-X%*JJebW#_MD4<r^+IaE>N8WZk!u)-rsr(5H2#)1>;iC;@*8I^B<*_|q=T2tOtpm+K=Fe3%P2`ymsz;GR59Gb&>srW'
    'k#lwi!x3Q1M?^Q_<cIisHUzTJY$N3z)A9V)KS%uUyAm9`?zuUXoQ8vEg0n7WrlI?l*AF8zz>enuOH=X*9c}(leKhA-qQ;462_!#*'
    'Pe?r;M_4Nwfd6-`X_Fb!6PT-;zt-+O=^Jz`-JR1V@B4I>eR+ho00s6eD;9FgSLqH1wV%@F^$gs>b_zxfvulv|;zIweZ5Vbbca$B6'
    's@#B6JERzQvsUQ5FOrX6>Ta#RVTbm@km0(utG&Ke1hcv4<CvH{mGy&ILfBTA0o8ZZ1yM{x%H^Or5jf6J?=L-8d`Ya2m=(uTGO(Da'
    '+OM)bRzW@xBd(3xkWyM7Sk5&>&zdr8=7AX+Cb8!iUv`?$Cq*}DTOxb>yY`v7Cd1^lBF*GQTHc<l`m>8cuX*^|dmbpr#7tt6J$t`2'
    'h)c&z03gs}>eWqo9~BsDzYw8VZ6t&9<r_cb_PL<iu1K~&p<x4ObUO@n)&_pV((HP8j(!4Ww}-b-@l3#jzoJ^zW)Jo46N+raSUzhe'
    'o4wrTSZg;LJ1h4I{|#Q%(7-J<6D|@$s3p&ODUo<=7_k%O=0@CARS{8;_fY&6rPJsyQsdN=7DTusc*zmfTSW#9-e%EgiE9KQAk5kw'
    'P#)s%h|B`?%7FRrlADbY5i^sEZ?Mf2zcdq{@_fYD`^h=Lb+Tf><b*ta)$~*?$wYK3e83b!e%;JNFx@0zqOzKQZvWwq$BWy6$9API'
    'VZFw%dKnNS5G{^7$afAKLlLTtPwQCM61v<iaU7i84HGLfXsmQlak5RJ43|%i0sgQ!s?GS>oB-kd;m}c>Izd7vAu#xnYZ<?hz~f&_'
    'MO+7}p@|VlWy(`;rl}eCv@HpK9@mUp=M^5uaE0Z4`=_CWa2@hJV<v*B=N%VWl=bFii>TO{a)*YzAsX^Qw(@XZj})i?G07nV$&I;u'
    '%-}gIAIQPL7P;M2&tpL#^K}aqG%oNFJ061=`7vO4x-ZAbJcX|RkE@67);I>}p(7-Ot61m>5`pjRH#8yI+EnmtUM@g1|3oI-8o7kQ'
    'XFxJ3X{~ep;*5O>;?GCGNf3Ik+hbD|lDo}<_L0>GCo1cOkABa4L!<<fmJ!BQ?Hf-8V!dr8IOEP$F}zZBcRVol^D#-;-~Eq0?l>eU'
    'DiRZy@DdfK8_H;A2RBmyBu5ZmFRm|Kh^9CX2Dc?c6B)~b(4p0LX-x-@DseT}jD`^fcOOR9jVk-wZE`NTC<l2ZQJWS7TvShg%Z(*E'
    'r{T;Db4-Z)Wjw`1c%U1gbN9^OAQQkl>?z!~Skzxz2-410{ur4^P<f)v|DZ}t_132kScw^ni-t%9k9XMrWAC*RoMY0gP2|l7wl?CI'
    'fX=R%qA=dXXCFt;2%Z3h9<+nW(5GWU%O+DyU5xND_xM+(3p4ggSuW|atHu^~y)H0&E|IuYsXqh3h}*P;fn&8WyoXi?V)la^6zOKu'
    '0vPp6HamL%z_>17CZsM5cApJR_U{*36Rh0h1qlg3`kuxmj1&4b_-W|F?OQDMg~ISMnec^>kZuYed)n)eYCT;B;t?v6o&>CS{dIJm'
    'h+srIc=rKUx*PB&ReQB1P*m=|g>X^-8n@c_m4^3iHpF~BR2j1EI74nv+CT=J`mNSK0i?*esv~zHAWK1x+Z%Yz5%)Oas!b@;O^G+P'
    'Scz$&p&^ff`xXeMo?%gXzQkm3#=HuMGK?FzmL!C?%B#M|2k{G&_vC)4OZVM28#w-UaR0hi;XXd01qr7u-w6jPmXxv^G669<bmU^g'
    'k+MH?ay-OD9|W;<mF$7y>9cdq_xA7mS@3B-o8AmW1LfQ1--jU<l8po8B(RMIo!<!Fb{Lh&1{Sgq+Uh1dOGN;4W@+k{BojfHpr&UA'
    'oO%t3YNigNl<aCMd9FH7xz7`w_R8vdsng;ID{aN*OoF$jqkTB3IEb2X4@4`kt`e3B+FVzcN>}%nDEQnRap1LS{?U~c4DpUHhY0S6'
    'A25$sj&A}-vlo!^Aj7uuHfJo4AF9&@aQcBJGxwBs1gSWVx_uERU~L*5S%AWc0x{~y*^HAe`tvS8B{lhL!;4_w)`h|Gd}2C3lNnXv'
    'D%j)-sc+g0Yqn=4?L9(NP}4E9ad&rw1)lI%AV*+j7sEtnt4A5pN*{C(Jf&<7xN1};$2>_POQ;>Il&(22NkLQ`Bou-_`OI(4!JWTL'
    'RXZircVC}Jyq>2M4z=*F(Jj?T{Zv>@X{h!2aAq<jyp7FRb2c9oI^0V46t%WfhFk;cd#qtsl+541VDLDia;TeZg(OgpD#k_6MMBC9'
    'VKMoyj--blBNw>I`O+zniuZIe{-amNawhrOslk5blTTIXyeg)+>r|=?Qr<-t!EHSMqlhJI4%Nkm3hZ_Y-<|;Im_2<>Q?cf3YCTp}'
    'xD9UFPR6GR*P6ZhzS25DiP4&TSD<oQpT!6Gs>7Ce$--6qbV_n?RF?+>$8I2x5+}Wy!@D3%z@X%J!!nS-qms$q)YOrjaNG@3F2JeI'
    'B11G89c#!QRdEil3SS2Dcnx1iDNx4pwR7xdP$NK)7b!FPocY>_k@q|ua8R;6)J3Qk0h+YL_iRENH_!Lu9RP3h3_ksx^LPNmXlY!{'
    '7y`-skrRe=0^nqUEM%ZKm{T+YFg+{ama`H$UfOu|Wo}{~Q`BSA6bB`&x3baJSvimiBd(B5ZRC?ntIf;FDi^~|FS~vN;b7}SAjEQE'
    'NTqu30xy1@Wo%8r|4vgb{Yrd0;iN5E6jIh5Rqv4W^h#gT-7@MKFZ93v`_3A;JN=uCYZaY$MbH~=2QSWKOa(W-8el4Rrqrw}0UqvW'
    'P{g<?Bt(*K@H)3PwgsJ2FAd%whMYD`#D{0sxpx!Y>0e+C5|+DNKFUJcasKKjYAptG%7uRTSR<4>lHQWJAhTvl%mRf9J|F2jA1VCT'
    'gN{3cA?R97Pqm#W3xbIEg_2nC;2x1T=Vnp5tTwP{Ju9N9BufCnfhrWLxnbVa>Nbg9{u4TMXk;+<XO)1>SDrjnN^zdI7K@#L(GW}r'
    '1$=l=ni>jyarNmc<82Z4`)X3yy%w^5i0Y*JfayxJ_Qa-04?vh6Fk8s&`+ej56KkW=49@=^@F07CsUMw7*jhgv%4+P~bl*CSz{!U>'
    '0tv<kS^Y)vpjZ06U*eTPN8;lIA4NNo?DdCQvS8?5w3-@;=+Ev%Ll7Ej!x$LO$sz?n@I4~$|0`L`SQ_;kZ5CSY<Kxa0^i9u|s|~Nw'
    '1~5HbpuddQ^Ls>0M2!hDjcBkR`HCnm|M4_Zd35d!3Jl}iy}c@|KWWRIr=Ay^i6q}#uB|s`G+6{D7!;GO>PnRIcm8C2<lYzvT>lJ%'
    'g-Qxx`=^<B{^573Eqcl#pWtT(pe$O5MQlBxkJGtydEiQN5yXoyI~4#ukHZgC6_hqaouEeiEDV^SV}&gd_|Kg2iBR}rqVapm%xvks'
    '+_d?6R;8{Ne?lt&9&8h|bep_%wskas-S03-<Dd#?cRAcX=fQi)-~%&vdi_wzuc=b0-Cn15PCxDt`9i|kR}P(Ix=cz`W-phCNH*|C'
    '$~;?wMTXi1Wr%iOGm&&`tjV30f-9zi!?Rg$!A5>w8HU%ynm-43nYiihePYn9HOx^R;5HPrpPdt^;t*iC0Of7gK}Chl1FPoEOA`_^'
    'm17c>k;23<nRV#)K<e9zZ=+#20%d|kP6k?-Sme<)C;_s546EzYujIh88D_MVwUz6H?>UIcHHbN9-H*(*c5_<;4{9T#v6(WzF3$t;'
    'EYj9-3GTeJBGZiFNKfZ5l*&M>sm0<WfGpwL!Q2|l$&f=h<<)TL9cRRh%(r#<`*CAPYAhKG_Du3T9W0QY!RxRsj@S+GJ=_sC>VdpN'
    'ME!|1EI0i7DC!}j!F=O0{r#|e;TmN9x9#V+$?D?@8kBrC7+}JyX^5r$l(6F_olq+fQsDS`-zif_4dt3f)<beuhGeLPfZo&KLAPMw'
    'M=(g;79BJhMQwx#5*JRT^S8QQv+p)GzL&Q~$>C5IDd)a9lO|(VGa#SQD6ufB>rh;QXVk#)HCD>Bs=K#9oL`T(odYss>huj7K4c1I'
    'y*S~@u!&`zXR-(oQ+u7y{IB+?57IlVH^Qpk*l7x1?*jwq2@A{)T~eLshb|zTAx>`{)%2h~vcMAj&+PCLt~!4zq7UDMO3ZwxhfGB@'
    'uWYsiL7L8yuzEOYXQt?ICri|!tliMAM+#h@$cAQ#foiQnkY?e-cVsf$aJ>5{r4R(9-Fko?JK&q6ghJ{5f+M(2<vkq0iL(e8$KZw('
    '+d%060x0%>f<piGCLK^r?LNFFyU{k&0k7}RgHx^U4*(d^kWnD*SbySY0(izxtv95wcJ)ipKUj<$3$nTvw%y7=hV%U*$>QefYLGM^'
    'T~Umh53Lk870J46*~Ox!KPnxp`iD#S33?+Kd|fdDS8d4&TD4gepnv>~(u@UL>;eZG!iMVaUqBy@YFr+BNO<I7ZmokXvvew4`hH5G'
    '`oZzpURSOpTv_ICs1AbgE`Wf1DO@q?h+k-gy5v-O_BP%pQCb^qb^$_b+afLiAy%tz@i9@W&!~hx(-SSF%@*d|Gvgc~y>a3HhMq)E'
    '-18&ss>uppRbGFzP^<W{&wIK_2*T;BI?3o7odv~EUP_#eg{Kc>Mpiu=4+^?@;m+KYjDRFo{za}^k{a<U9fkam3lZo%1v(+(w_NXp'
    '?{(sHuPZH_hRsv+fNFL*FW9~I9}$tucVNTGvgamlc2R7|Y{ol52_NKx2%v*FVMH;5OYhA?6*bUhj~*-gkG^4-A@b~K8aja1j&rg`'
    'm#+0wCifK|as_}Wj@L>Q>YyGPAK9M43FD((nusW0IT*+ly}1$@8pI+c%49aac^b+PHy0vf4s;zYuri`)+HO7=O($SHgGK3dRS!R_'
    '%tVlLnUq<~?=(hz;QUB1uYz-PLxKWg2M7b(%hVJ7$NV8KhCqc;KFuEdcZcHS^%5v6TF~?Mu6IMhHgd9(KjXk=NecW=DOiM3<tQ5o'
    'w@B<(`RDmcQ(~Lc&twS%Wznhn@XT#+xB|?X{cSx0QGj>LX6^#%xSC?oJM;`w-lm-8DNY)2jd*QOv;_C3oxj2VQYx$4u9HyCMt*02'
    '>TbVw^KT>+txMSW?gE38;peu{7aJ_#Q%Yp$rngee1j#KQm|po#ODOzV7`HwTx>NJ;z5hg_zSvdevUyE20npPlTB&@&hk^WNw;Qe5'
    '9?rlvL%>R=UeauPL_M2r!3r`F6|@5&=Gu>tPE$PPeJ=-ClQm6vYTe<!0exa-Ou%Xn?eCH==^DbO!7Cy!Ph0f^iQF&cYdj8!hEPe;'
    'lY*1z!QTsLiCu4Z@GGL+`=d>RpRm)aX`JLg+H#}d@`Dq(U|J-fo5Lme&^`s)t=@V`o_maG&Zq|AJW@T;h~R>*pEQJ&!{#3HRzo#v'
    'Q85b|&tv;Rj`J#XLXktDIwu`Fvu(>LYz|eSD(*r9X>q{0Qmny<`$-B&K!owrcmk&`P`DTd()hw;9KPkXSn}lU@+72T*+c9X!p!D='
    '$K*OP!Tq}sEX&>);@WJW3uLVyn^jj0GUq(q>++wMq7wGo1gSc5Nk6TpVG<9)^HcKJ@j)q`BCx3XqFFHGj>TThkZd0*!EYiPI?K+n'
    '^rE;EHs}@#vcp7^SOvg(YD93MwOC3jSB;(x*NRlv{hZ{5&_bsiBgNkFK8i=E-gf+Z(K$POGN<eHgH=$yFkJ|zaN5k_MRt%46gO4S'
    '<F<N#^;cT~IKdf@zcFK;G~a~25u#lX81ig1ux>5XS;%%&fAZA4J}r6bGEb6JF8OBL<11D=ql-*c0LTwkH(ZLaU%+KkthH!!Lp`96'
    '#in#0g;9i?%;TtAR9#r0I{8rj)(5EMizbJN)7~u~uMZ^-L2i?IVB3E|jp1F;)aS#nvGCry<vf3Rch`0)faSg+lp^$s4mD!59s<0#'
    '@|e)#yWSAG#hJm;EX4u*aP>svlwdad9&#wZoPW;99cjSie{SuwaOJ_XgZw`6ze^wDH(y^9itJ)CtrOIjX9L{yN2H2kV%ip^uyh22'
    'vu;BwHd$IZ-rBx^yj=t{?jXCwe-??jLwBgB*b%db9Y@}*SBj7EkRQDLR@!#mD-6sY@7^iVIW;@dl8?vS3FM@%O??6{27M%m@@L{q'
    'bJ|-yyxxY5>y{ETUoKIG34YGX_w7}E=tAk&XI<`T(DJ=vEX8SbX@r<6q4+Dw+%H)v9w+lj-{MzzKZ4fu|J%>^wo;3@KKBlmYN=!n'
    'R^G$2EPlIA2wlQU!5)NYp&hm;-pM}VJ$pj^nzg5fYnWxSxD*%zgZ~iHfX*{}-7U&o46emBoDj$b@*7`qi9q%WV3*+6qalokfCVdX'
    '#+;==oWs6^e)Nv2atQuTi#@>N%pL%GJL<PtLx$5_vX+;X#+5Kz;dCVHX4=;*71k^mLXZ6@MuH~Axo2K@u+98{e@h}w6PA1Z{A>Qc'
    '`JevS0ax!p1P9{~B|h?cLL`=GZ@)OUaL<(V^|Xfnx_>uUv<%F0#rBCV`93{2r-o&h>3i8GUjqH;I+>(+U3_5R{^}+60Na*X`#OfQ'
    '?<l<FAZ0uS9XPEt>=|&|Q}~MxI3z@Y228_}eSbC>I{fnsfzaK@q<sk}EO%#7q)l&+O+_rG0cFqN*eroM4D?lU(e9jJc&T^a1OWyT'
    '$~vt^{@-J!e3g<f(3#ZRhO3yj%*>nZHBa|<G$-e*5AtIQ`#+#w$mxl96E<3p@{e<TmNb1sw_HZenAoH%T0{RtOM0t>xD-3Ms26qF'
    ')qD=~o2rYW7^%FwH(Aw`GMUFqMAIQ78>4ITjp=^q?Y7-DZ!vd<lHt1-7}S7yE3EnT(NlWg0;<Qw)r`|ejP{bFpL`+gl?;{`Q`<is'
    '73)<5iwYB806>2UHeW4twMP2!x7EP{`i*Gb=VtdncHYhU(S%x4vA)gWO9cJ>ev_@q^s$@HuelOqzx^%2oc|<7ftbi&#?l#L`H3*1'
    'AmSV3(ov@c+bG@TE8J$gKTUdKMIyL7A!Z{&w;xBRH9YsAdm7<{z_--GVD+Hh7+GvUj!U<KVqhhEImTMKX8F8DpwD<*-_>Y3A!<%b'
    'pW?3UV(64!EP%Yls1FjvudIFch8XVZgLtr0%q~rTvP4kPv)fdAz(dq3OHLuYPmip({U$-D4y|(d{UbKzbc(jT+2Q&jO%3(}l`u|f'
    'f_-c-`b&Fnnwxo~`jTetvI)s6Onu|bxIp?N>o~S^5`aL3%Mf`Y<r^RZ15xwuRk2j&FDkt+sU7YO`H99o6H7Exc-f}-)Y-aefpr|{'
    '8g22E+sOnDBx(vL^x6EqS0lnd@oFEU-*S6HvL1~yaRaL3_V?Mh8JYev0cy3j-6a2rRBBFLEA8jAzDwrYDz!x9gH@nx5aB9o@)D}s'
    'RX^!ov~^^bi)f?21<h4Dkwth)9OvVs=jH&UupwJ59L&VYjM<66)!!>Af%KTD9;V1{EO0)x!;D-Q1kT>!s1W)P=n@Nz?`iU@pYozO'
    'VpN_br9K_$!Pp?$9&_+l_B;n@rJ(S-%-obrSw{1Fwz_!ujwm(4Rpi9rDwUlz{~cy0-v`_X0il0rImnuoBj0lCNeTFXt%s^&#i|HB'
    '!@6v7N+G|~#1riQr0u<b28$fFD+Lv%dke<?R&I+eds`3<H>!@_W%#i7J1IjkRb03f5w%O*!G%0yD9lR$>Y+7;Y7Us~<NL@TZ9;Bd'
    'Y9*16x?#^=Lr@UAO3dE;{(pJK+AT<JbZe=QVio?1)uS6Y_v%FKD@lq0#lik1hBVrkjr#Vk|7%d@8m3yeY0~M6rj|{e<DPY!kVJ`E'
    'IycP3Etdxbm+u-?f2(yOF@->8p;i#>=rQMMb;z_+*MT8HU{V_A)Qi~18YC1+>}OW6c3x+>6+7_YpazZ-K$NxsJjxeLZ~`&$zxE{!'
    'A^Ie=5~$Rt<s7tV(J!Pjuh8K>O6G;P6l5Yc<n3HnCIZoeTT@TcfVV(iWi0OsTdMPZyk}BPR~DtEl&mL_Rg=9OiF*14c5+xZuv`n-'
    'cdwgFEYPX$xM?e`yJaEpflryM_&R38Imep~7lt9@_T0#Uue42e*QXAK@@GY#?(o{pED@(G&w<lXonJ?7xR;)=1d_catqe^_1V7u7'
    'ob8zzlT0#^@FlhDHC&du84=FEp9WOI+_)*S>3%Unf7~3%0%yU<fBj9PZm}O@%<e>xJ2xEL_^JX!pN|<0|C!gh{HMijCoCr-$W@kc'
    'B+Tt<XX^vmPCnK#A9B#!MOv!CBLh}u=1NM@;*wmTHfBjg&py@arKmVd-jKxI6)gk;n7b44qwwGwMB8ZkwaHlnQ>bV5PST0NmdLIS'
    '2JmUE?0V{l1k{**-iJG2gsj~g@+y2+0PvLpYAlHD);P94gSDuV(hIYC8IxhGI)%1Qe{mjP)4mHGC7U)F$nxy>)39taxgoD&DXz$q'
    'Pb;76%2-ufniA5KYZX2rR&U|X_aRC&SR#fF-+k}c(rH0e;5W0}cPIref*yb}$9yP81_jHWq4A7&tOg@A4}66o>2B?BcyD44JgQNY'
    '+#<@RF=sHtBm!&&8y0b}Qj4LNY?k*`-?Pp$8g39{S$-{i{mp~h6A0lRYq1HkvZ-gaDA;M^GVuHGuu<($c*&}I3hok&01*7;tq6mp'
    'EOVB<fC<(kNj-2i*QtnpJPy#dtSC2{a9TqTNk}L1Ijd0I!ys341)T<e;Cx(~XO9z#f+VbYL=5MNCmtHG=fgM8?pU{YfsBAc04QF1'
    'paQNJvA<12N*iknmAAVOrd7|isR@p`vv)c$Grq7%?BLkHPM@xq-I~zd4ZHjy0_dB$q_>#Crf*BK^DQj^AV7bQHHLYNN+vc_f)w!d'
    'CioL*WE~eU+5%7LAH0a2;*sz|Y1DshF{sqDneAZI9CX?=nEwXQe>yHBD2Qp0Ghb*<dHPXF+=8TQMXK*VMJM7N%}4jzGYF-y@~{WQ'
    'z|wEQgEZLr;g`Ta`)h;UG&9mIa`r*wI$-V4&zq5`TZpV5lnAoAMn(JMTiyO6${`%o3leyFVmpu1EAJd$4tG(a<OQ>@0?#B0%&tCE'
    'UErk2-Jt|*$f}k8l-W(kD4eyQnV|-0s(oDmBz2UIi?%V6Au)ROf!?F4Pu7?6qfyDvslVqiDUF}(Q>u|;Z6h6{7e<LIalS<H1xjH0'
    'l)<%Sx8C%<kOc1WJ&qMGty68S6O!>jTh#$-XLg}5!IIiDP>)6pD6fruQPWy?R2>lvnK<3!;d)o_z?;`A3defn5W0?QT!^Eg#3o*?'
    'h*7bB2!FXn#e^51^xzfCr}EbgIo*+qT`#AWEmm<h_d1idl0n>1VvQ(^8{?qyLaZL53e)-wl_#fGC0e=>L3aot4lP7u@C>Z<ZR^p{'
    'F-!YS9+LWQIvt=K3EZiLn5F^0XWpLf54M0rP^dU;#DnwZaaM7v+z_M_sf8#y10Q9Kze!|yoNv*NNVWti-^eOml#L|=r1n=WFlPN}'
    'c;rwi^RSpkx+_!Ohd;<*Yhu_-P#bVU77h+<jeWUF4n;`LI3&YlSut?>Q2dPT#Bb=B*!*{29i!*_hm=(i>UILY)3m(Y=n*lw8-LJW'
    '@EP8kQKnNMBXo`OJkan>WAzT?kQf}r2N6H%CxiwA5khi$S)r(Uq7m@#WtEYf9^dFj78!-=nw6uw!Yl619#A@CPUb#q00d(*FkhXb'
    'N3dAvhvhl6%^QdFe>M*cpi_h9Jr>BGI&R&06Py?HUbm@X4(SHRN6At!XK@m0+k_8;(Uifw$uZ|Ew%k_i`_Q~07o3D+C4v={T)W(I'
    '-TFS++nEkJ!dzrI%_<ynq1Q!^nOdJuVb~6Nm5u2xE)gLHdtm||EaGfJbkPm*t@*lG4`a%rN+RPyk4oe9<5Kky2}ka~E;!KxC>$K='
    'j!48gUC6<5#6NCF4gM`3;Zl#(BuL)dUb6{@SnpXEqYXwJI0qs_lcP$2=%hfln%P4SU=no%QTpM`EivFGgHiYAD?70xS#(q%Jv%!0'
    'xVg;%7Ot_bq5P4IDq-12K@rql$TJ7Y{jctn5+N$^<@%vs^!rn9U<fmh+=8BhXI?`YmalNkId&f<Yy`=dPBUW|asE*Bz5LH`sN3kJ'
    'cX7E5?x$NfHxufSw>kb$^v}I8w>n<(Y+X#khf$dx<`D+(=yeAg|Jg_EOkf4nXuC{#3{+aVY4m#UY0rH*aXkE)Bxpo?jPCni=p@3?'
    'Y=Z1g%Gh5#FLMe`f9a*b`9dG&2MTf6lwdXS(P4`1sT+Gf^v2k4tGFL2Fwsu;+N<fAR=ku05>wy~Z~ugtt^Q<Bz9I)MLGl!buRJqh'
    ';Fg#9d4$4gKv<8Bw#!H;S-q`JqTV}>8Hv)4^nSpLa02aqKmx7FQh`Ilkl2aQ9QD~t`!oQGL7B4RCM)7)FCwiu-F(~3Wk5>K?v#?i'
    'PhG3`5Pq>9lz-Q!R$|2UA-8Osr@y(^0gld*bGa1e)-#GTO=sC_FxYWrb!CrdgTxAfId36?$wkqB*nNChJRIc_$P8*!edLw?NB#m_'
    'IOj9vccR(-q4#lD@gFhW*N_e44jL1z>4U>}#_0epu=tbIme!p><0%H{W3zh=3_JO-NYLtM|Kg^hL+kZ5A(O!9!&3)s{z}mWCj0w*'
    'X*6EJB1##K_3BZ(qJMV*t_?ies?qcaVQCN4grm!KxpP0Mz~9Ja=RnHwWp83l%^&>epGNRVKl&EGhQ5T%;W9#h@Td@Irmx4xYg4cb'
    'o3<)AgQVV-NerpM1ITi4BkcP13}xrm)vHFXmfh!!0*qto`#oH7kmrjI(48{SeW9@&9NUYf+rRf{@8+BvKvjXYl)7m9E}1qz^DB`%'
    '<$awn^^-bvNx$kieD3hj1b$FJUnhUK0iLk}I0?T2FMhFDB5nsH3g98?Q{`u|Rw=1Hlgqz`f6<|Hg<Caj=VkI|ccbunAPjQzj4s~J'
    'TK_Ff$BsiUD>o@#8KUw>+cJv_YsM;tz1nPIZ)`M}`F=)G+i*p7#5L&0Mne$APjX9$2!dTdJMCxN7c?@^Ry;3Pv9r~Ag1*gV8*Y4j'
    'x!(qmMI-N`y%WS)G8G@xGpy-Z;7{r{iQ`fqy}sm1z2gMy^4j+GI>IN}clTxp?BNc)N77w#@z2lK+U(O}_A*75Zpq80tV`id2wW{}'
    ';nT{5_HMwb=|3sNQ_-ZvW0^kh`lM6Mv%I8zm=M3oJ)(*NxN+9tSb9xnGh!kbSf5TybGnlsQ$VCrm+$KjSE{+OBM9@EmjqrMUx}>+'
    '-8c=@sZ{F%0eSJHn_lX-0w)wWnIOkYYo5(~+?dWQ$Xa<XC*s?WtS;g%9<&z!c2y&Li&dV9T=FnuM#6u*&;7Z~pHT_YRe#G=l3BWJ'
    'QZYFAHODnG1cud&BE}tij6O|dB?HGUYs}>MFe15G4CSPj4}nDKlN1^672=LN@o@;5HM?gD05x|XM*f7`CzG)-E>Ap|&MzLZ8-fli'
    'K`y-TgLip(HQlv7meBuimanXZlcp{K+hUsTOqJA_w;<;SRGZ}*TTR3N=rGV9TR2^ds<+61jUk#A%GJ8dg5KVR3J><2f1x2>%hM8J'
    'K2z$a^u8<D5CVCAlCfq-kIergmml>I0M(nQU-$MzFzMymW=c8pPB|2EaDbE87Xh>R5Ry@toauWkT9d`49kxd-mR<&gkO^Gtj}R!Q'
    'FEK|U3xFlqoSEjcGO8>^;;YqZqr-#PVo9*%gC3a?C51Rm-aCVe;shaTv8`=%RHysx2B%2>c_}FubRjAA+4HuNIzw<N<#n~=rD|Tt'
    '&p1X;iUji#jBUr%Dmq`J<X%~VwDYxhV_m3PX75=nl8NuYjWX5QH>N;+36@+DxQ&7y^ID|tP|ECKnIb)(**9cac`EpQvpm}wvg5?~'
    'G^O_Da@}gO8Iz2C?{Q}02C3COVAmlm+6cdN8I2sw_*xc}K{ZBc)DYlCi6Bm??QPvsOT(=@VX0|r1cF}>Up-eboNAe#G0%%<tWzwW'
    'W6dU-2(`PO)1rC;0~N~j?N&HG{Wmx1qZ_)-?iuD7ST!Lm!X0#GVw-eK{GA0%8x(K|adzWMWhLlWKq&oWQw|<?hgAa(flcdKT>UNN'
    '{j=FI9~I+j7;EBBXCN}KKOSqH(V$ZjG-c=n4g&5I9GS3~?!3d_$qd<`<?_Nw#OOgE6UXHx?7j|Rt-l;Czd|DAP+pu<0kPvfKltQ?'
    'YwK-Z$iA4a86@P5{h~4X@#G)l=cf#8`_oo<S=C|kg$*Eu^>W`T>RpC>0M$zsDDo$ajL9KV;$e)%>1Fqn1LCRKqPtS>`n{sn`3PhX'
    'mQCme6?r{%<}O?y%+v?Fmg$=aQr&iNZQ^IV^rdr{nYEAxJBJlh&=syagaFqR$ws<6<f<I(9JVFA2v+e=x$(LXCyqPMZY^S0SDMlN'
    ')xf6n$=yYpus=i)X~h~<{1C5%wp{}2?|SO51~=nD-K^Njlakp#bJrirmz2#Idb-9gNq&`Xx}jd(z5?6LrG(6*>!@D$bD@-0F?f%<'
    '!+~4!ZvIeAH%!b{@;~>!%KOF=z2~T4{AL)iQ|@z%;G+buZ=+Va^kZ?-s?~8PxxaS!?Rah{dvpI<gvNjif%;;&4j`QlTvgK>2T8UM'
    'Mxnlxx(xdoo{+kF{MiSl9ltA|JOJ_N-ocb?lsI-MuM$@+vGN-jP01CY?!dUaTL8B007-GbYvbG@v8?w7e1YSlD5DUw#V+g_Yt|5{'
    '(hTyL)S$|)N^W{=pu*lVI=$OgQFs0|EGWqpaHP&LhdgM#1n$Q_vR)4GPog05BIh?^Cl9HcQu6PyX^EGvd0|USKQGugpaW7f@r3Uc'
    '?$%(6x9G+8F*8$8E5vaR1<>#f3G^n|0W?nfq<ea1X|9(vSl_wsSFBfQe_)cV5pJG_(V;7RUS?Eqc2L#9Faa!blrV7(Q_}}QE3cN+'
    'gdHw|2)RB>UxK9sq%z~0bG>*EJ5jNB!yz}_c3_&6a6FD{D4P(c;50agU;tT7S`z9^oM)Fps(3-oL;6mu8?kTkyQH!;8|ZG?d}1Cy'
    '*&_rjdHQ6&aF2v=S<6@SZ8+;MJq~C>AHD1n)opmIyR`040!+!g^HVx;s&GV(O86#EI^u&5=j7dZ>+2aET@E!vDiCv;LXM)EuKq2#'
    'Ilf`1!FD{%uYv$QRE)Z&M`?K8_4vCeL2$8~DEgm8!Gkl~-d@BXn<0cg`Y*Jw!E&+Mg^1Q3fTUNV;43~s_|2d*y{9B!{sK$Ic7t8b'
    'ErEKcWG{%fFmmH;6OJlxe8^VhMwt|kwD3)H)O-G`PLI=b4firw*@|fy2@x8;1A&Bdx9aa8C|~FS-s)IGou*x+izxC>LRZwsR6M1='
    '^RqN5+j}|T6Any!0P{>~lTFiH(r1Y9AM<C(*(D2PXP~(usR*=^+qM*}*H%qu48FZN1Seri(nVDC8ZIwHf$uYmT*KP%WZFN(2SoDP'
    ';;``l0bA2-EY^kzd7kR<^4yt~&x)-y9(&Zr3-vEW+}h%c5ZYgJ<Es*eR_<n7WQi-9TL((jlOx!6NtBVQ#k_F6ZZ;1f>AaJaIEoMo'
    'Br{?Ht&8m3DxEwk_t2Kq;ADR;tvqEn8{*aG`qm#wwp{&=$|o%e?PSlP8>yz~J2GoU>-uUAfJbUKk%zIfgHFR^J9ld*aER6poV<j!'
    '81gH=<cdVRz_@n#<F5uEssnNV@z5@85N@r?AX64JouwW}pvs|4%*ppou?*k{OW9dAo}M%c(r|q9e4XEt<d8@6=?EnV+)?%AP|Z7u'
    '0l>O9XSjmJc3Hk2ZZUH$)ujeo@O~L5KA+|lv>7Ioa`EHzWEQd}?PkBpcqJ;}2ikhvxDfHzS>uT^6UFxuPaEFh)vMGhl_C&LngPoy'
    'S&J~2e<HmHpa)jdpBaO#efxfj7$8O&5a;EQH1UHRguZ2o{AH#N1IhBaEf&^g7N;EFth(g~NE%y};D5XnX)-IF;F`tw6n*tN_&&?L'
    'SOFsSVi{>FT$>j}A-g5g#z|mJ?sv(z_(KXMH>9SX?|YQMNjAGa3?7s<cX1XD%!m<0B)nRmcX7&F;sZa-_YaSTFhMMt*i%v#M|_Ae'
    'Av@+CWxTA8h{U-+a@YfPo1hO+`SS`MMlAxLPC3>tnPIj1+GoAf^H<VsWb*56slz53VVmp`&Wg?Fg{>5$h|3R2ZJ4v`mcy0~<IY(&'
    '?U>mzC|3$*z9OLqU@${V@*_c0o(j8Qb#AV`fShD^rc1CjyBTiKM#nIlS2ERo1~Xv7HJ6%+=B#<&Md{X&sjJ=5lAXUd@_juCQW_OB'
    'a4nZNS<vtPqQVbzf2|!DON<IQ7F+>bO*AL?R8YCVUI<%ZNQ*g)Lt6vH?DM_+M+u;qN3<K<gkEq>$Og*ftsicv4Z_AI#qI?!Mc=gd'
    '_=s8)7`jE)&`(9yeN6dOuw~nmD1Z2NcrXlFAn6nFT(5ED)Ym!)1}yg5kR;~ZOC8k4feN1CxbkK$2ROd}=_ag`O0Q4--c37|3g8VX'
    'n32v$?z9RxYtz`pqa@ar4GdFz!HUnD>vw+Fwi)&+a;C?2R#Ox}ozdO@GQ+G^L|r>MsAjNozsGbAu0w)#nUa;i%&1q7WV5sihap58'
    '=lHwZt2p^gVacaFos1w?7O<@HP_-F?6B*@eOz2~{q*X&vRUn;-ss?4w1%lMQ?!bqRin7^U6v=Mpv`fFYm1;68a*Q4G6oqn+`LC~C'
    'ETaJazDD1OwjNE0NfM&Qf2c;Q(^<nL=^!0p$HNiUgn~lucf9rsif?<DS;kc<B9Iq>1}wBwx()L&4lS?YvZav5cQ&?GyRZh7N+lEL'
    '`;-qr-m3Na=AbpNRwBKE_y_E(UhnqP-t>H!ql6cz?kGpXo^f_1l*@rG7wK>l-N6FfY1v237Qv5-Iu{#|Ew1VaGi+YIn&N+yqPb=3'
    '86}=3#P2lxdJ9lJ3HPNDm!AVwOB-gzjPT{mA)82d--w*9m^wxyVGxq70tF8cX2bhe9`_Qzh9g~pOcgUh>4|8TdpAg=Tr7x8PbD0F'
    'hF61<WId4oi7Ii2NFbq#LIlifO9<)*TN<8pRg{j2*=S!i=jET%RrhTqFx8sXp;TGee~CZy&#-NB9ptoIIkY_f`ciXBob{fu-2fas'
    'o`a)#48&}l0!z9vIe(*O#RDT68(@iTWD6%EzAQR8t^`5otmt*-V<~$%3r2kD+h@u+t(C<1+1Bqo)!kh~rRQP8R<1>ZdYK@F>5(R1'
    'QB1Q0ssk-ZMh%bK*GJ}QhFTY3C;!JEMR6*P-W0=D!5?XGROPSWk*DZGti*dfFCj%%MVVBTD}E^$1Z9s@q&FUJJ(|75?P@t6-5hda'
    '2a4Vbbj4o+WCHbnaiD)D^fj%UHjh9YwEZPrp|W$?4$X|w(ew)iD~HwhNFqSv$L6W^nM`KUL>YRvIJVpHPfoSey$a5uh0RNqktmkQ'
    'QvTV+?fGU?dG0Z}S>$bH@VIpanZ?@ojRc~-7f~*5g3!#P*G`I$yu8-Rdh=E8TZ+4`IpNrJ@1xc1ktX8_t7bj5e4U=SjL@{&Zm^_W'
    '#6-R#=#eWqAPuDMS;1u>Ed{nI+66w|R3dh()~Pbv$Ux;Z)GRIN=_>kaRf5c;(m-z-V;5F{l1Jdio>qsLC#;B}t~guxIW3DbtuhU?'
    'T+jR3S(UdT!rM!VLgBH~9$vKdX^3lz@&OC>m<wQniQ9fG{LJnM;m7{~vTfcpdu`F*k?HmKIS8^U|4Xv?5D(ft^}nOd7^P0~xQ0SW'
    '>uxa`KS`heFrEBe+&Cch!B(wSi`bcA08q0-RjC6p`TuM)eiU=2%dTDo{s?lXFK?hjl1sF|sp}hiK`A)f^aBl+?il>sJ8`KwyxHJE'
    'Vx!T>V)Y!em{NWlB)nfQ4C^&dbjGD&FEBJa*XYH$WQXH(1u<%*vDO&Wr{6{Pv0wbk8Bwzbn)JP~nk7Nyir@z~lMX%cX<(Wc*v9i('
    'k(=K>SZZ>QbEK7Oj^;}vD3RG$MKiQ8qV2^=3o?RBvGVw^g+^6P1^HZtWGVR)=LTGbu?UU#v;3y_hV|M6pH?%ZUn5tXpb^UXxz4Fs'
    '5vE`_?xX#ln^B5l;)KS>Q%Z{Sh-VzRBPLyj%rtCbu<;F=->IzMwx)!DW5eG4$+ckhNsTD&0|e1*1-*awdyMwIt1J32j<@Xq@h~)P'
    ';P2MqabP3pw^R(hOL3@-*EI=3*VUo}w((}b3a*=g@u!P*i<F}knzWIaKqBue9!6)yy(;%-*g@yfmxCW22Mtq22on2_)_)q|7}s^m'
    '1L;h9mpJ&LXGdL@%!6p#3{3nC$cx)Ffk34o5IhO*3_$^3*Ku4dB5v0@SzQO~ArvFYU1V@Wm#?(_Lk5t5()?>WI_P!6hc5=x2O@VQ'
    'zG}m^S})!w*|%O7Bd;KNYyTow9US?L!M>7rq3O{D&uE|PD01XtQ{r}0yYc>7P;{UC4_ychk$Y_OD>=Xr)iuZ#AyBqH`}Yu|3|Z3r'
    'j$xJiR-RNV^xXKXHz&X5ED1k|K>aZEqPrl<070gqyr@6V(ll9cIfsSI-|uRqeNAL;dPc{fg&1lT=B>|FJvW=|`bJfitY)_80D`BH'
    '3ghX@fAXXtV{x<QZshq&NYDNTKB5PVD9wQK-Km~IVzH@RF9%h7E~m+JrPyJw9fLlOMB?7oCnIkq94?IA=I63<yFIM#glui*`Gvx2'
    'Hy^#vFAkYM)Y3_A3={JgI&CCWE?J&X_{lu?B20eXm*lkbHjV5jRf|O(;iJF>4hUW&N(uPq%oazy=7Ays{f#&@zq5%=f>K5Jhj_|!'
    ';+&ay!%z}d*A~u`JnMi8&&}$bf`BG)5r(<7#d}j|uF8pFqgA$p%1m@uVG|y#^I2k`${3{(Wj%;Ou<rpOcvxn6Bm18JEa60_w7Z?6'
    '7U`a3zv9eg;$WAbT_r&&n&6}+?R;x)nb6G>3WCO;Vo-435GXi;J}O?;7BMNI>XdSoLCp=5_`;iayadJ@<4EE8HDGq0j4&cbe1UXo'
    'ft&a^1iuClwDeg_n;3`W`Q@BWWS)y@%O`Bixdb6{IUo&UK)hv41-M>sqv7k5=x@4BJc^)KHTDXj0BX8ok2W`mh8ut4`Jc7)H%QjV'
    'pF?1qBW3tP#bYI=J^vzqB@)Svf#-clnw#K_2TQ>(C1uXBYZ#T3BXUy-lDL~^&-n_WaKY+QghVsS$Wg+GlfS(h236bpZR{CtwPijw'
    'abx?UN?T%Ysnj{*bUsdri;q?{jX*Dgx5QPOA$4ow|Dt}7ig;bqjIGSvJL1Sje7BLK$$4n`(~H+UL*-ih#3um+uWem21|I#a3XdJ2'
    '8CM;SD>YRn2RZYtzDW<WdYwZ($U-l;zC_9V({DHcn`r2|s1CR0k@&m<D1NO)GHX0b_yP_7KGoB>+`yP;{i;(64xQ2{3K32DB}l=A'
    'm6>iRj;)rAt~ptjtB;K0%w!Ynq%MFP6YJVPeL|z#1e8ayRhVs$ACE)I)@6qa*?u?B=KD+j7wl!v`Ww-r9Eq%4@4d=Jf5y!*-jYWS'
    '(;rH7>DZXoQf6EH7=8j<9Tb=1JpxKrI7nqPlpN2lDnvasHZ@YIYVn!`<H+H-32qdrYq83USbY6NQP&OD<O$2aW-xLU^r?A~&Sssh'
    'hkYbDZ;np15nRg2R_At?3DS%m)b6H=wt|;|C8zsy^ZuhBP9o{IcmsM<NCD=;yXphr;M9*nMR`X~l2-DwSOT_{wutnurbEve(m;8_'
    '=H9%SbH2#nwLhq;N5zrc(gMeJn&`P@ZD8>YCW{A2HC!Sci01+kJ$M$6=XAPW+nZqaha<3>^%>lT$kekUHrmrxd#O`cD?JgNBKtrl'
    'of!0SvlPOAfMUEsCEx5d4sMx-oQDOfKIP2!A#sL?C?11iB)3R^9d47M`_P*p5<2tw)qB%0co(Ny_ZwatA!9W~23uVsM~qIIY&6~A'
    'QtMR1-GYs)&hmb=@_#~YY}~Lk$%MHLU3b_MLoIpAEI$*WEh4TIacq;e=6J>Cm`HiEd;fz~&-{>O?lg!)u#SuTobm{7U_Lu86Hcc1'
    'Nfs17ZJPeWzSp4h5R$z*<%3p%IaYpV5$=lL0FX_fXdm6lUzPl`8f}9dz`JaCEC~*Q%wF_0U8=u|8R6)F!vk|YRE3buzXxXqI{5YF'
    'h)K@gSWL=bR=-{p3*Q1o=*wv@FggYo1_}B-e(yB;GfnpwWKFEN5H65t2CiKyrL5ViNd((~rn0Be+9*LtYhq5eyEADG3mItMPVN;^'
    'kCfja9ub6};jVo_2DRw@06jd|2jT73m(OU^R%Xut+FYObec`vUZaxP8{nv>&l#o^vI@)Wog&P*xPo_D#cD{hU|5kLbnbCH}O-<Wu'
    'Xi^M*I<@`o+l-N5INbbjfYIN>=NdEKQMBcX%ULmyL~gTgPP3`D9FbA_;>8&xhYj-XFcQ8iZ6%OP>!vHMa0z-$`70cmU<^6o92+M9'
    '+!HzUZ%`O^Pp&nG>qn0pKL1eW>XdN#4vlktqSc|+a0VAn;FpJn?0kqt`<((4w4-|92ArB==_Mf_$`%ubD>o@|0<Rx|Fld@*tO&HJ'
    '3r5+NEL+7sjodcWL=ptlF8b#hVl_rcAAEb6k@JIaJL0z@HBAn2E;Ai{OvJ+@Dov_CrPr7{pg@xt-kP{62omewlCRao_?Eu5nGuuk'
    '3zd6K8tE%(>?~pesO50|Mk2s`h*<G5bf?l(=knk+Vmb|5EnwO<V47|A;4<sW6h-Pdh(NR0srFO4tSVM$=yOlXHaJoQe%8jNW#}iX'
    '^-opejxae<<ICh9q3Nhj){qiY=uXbg*KzM2A!#JC^s!-z5s6%(RuW;;?Erz@7SoKtZ`aQ$JG-Ca%mGsCxM;mlU;$RFjkBho$fP2C'
    '_N6T_z`kAesA2t@X+fxHw%_bW*d^vw;7TX-U;ao3C)Ie8#U_4mKrKMMAOAsz5(C&mfjn@U_(!~%-l&ZN{oa7J^0%Xjne2R7omLmf'
    'x^{=Yv1W0E7R0L&aS8U%XpLOn;c@DCqt1pdZlhQe`Vhl=x+dxqB{C<PU?43_gt%6{1{}BYc;jBTtg*j}c0yW8Dbo1jB#q%y&N(wU'
    'zklzIE72Q-&c@*OMTpD3_*H^eJu(#P4VvtR8sKe9<*p(8kA2%DuMF!g;^Qtr&oxN5TrVa5QV<0KBUGCu1@FcVrogFQiv3a~%Tj(Q'
    'S^XQbwp=Kgn0{b+VULnvt5DW0wvuHjhe!+SNqLF9YW3z)G{X|{oy(ANvP&ubNz7#CanDp@w4bzN7H)_SaHU83K@~gI1Y|bIiGzU{'
    '6(ZbHJe}SFU~WEN65YLiDpF3OqO@(XzE2TO1>ivWoxD^JE33&4^~YSuIF&(%HqeDC=(>Y^HhnI<?Oe*x!G1F5W&k<4<;Twt+gx`2'
    '0&A$r>w^Gh>D{r^6^mA|e(?)!30Gc<l?xT<%+_Oq>Il2Q|Dk^v2SGGr>GH<CKQX(IX>O!I!4Me)fa(@2*>+^zitS$ec6$?`>@`+B'
    's+q*v*h`(MblCnuHB9Eo6$r~WSs=0WWyEu4RJVu7U)s)-2b3cQ@v4;R9$=qIktvF59A~3Zt^cWtgPJJ?Eg(%>dlTfZLka(rhej$;'
    'i>fu&giuj^BbMVGBLJ!fHkmm{N9M>sM(JBw*!`F#Lv$K+A{Jam)9t1D5_E_d4B~1?ZwrE=e@}FtT7M<-vmRh4eyv5)ypXY!dyTSs'
    'HQ611@xcT9H5#bX6>vIep=BrEiSRcqVsrW86raE(bLPu?P{-xRl11U?XjmoKQJM|@aNs8G{5K`MhD6V(BeoHA)b`K78n@p9#xjR8'
    'LuEM`tnn>SEjCK^$xwG+-0Vx#8e)KZ@OHEZVe=m`4~Y4~m3t{~r@n)2%ofUi`dm5lF=w(Ws8MnmX-pDcmuUXl4l)8PX@AXb50QK>'
    '7h?8fEzEd{;cUMgjI9jA`H|i4j&#kk{9DRzf&iMAZvs(r5$}D!vN#$>XLIJw(y4t8{92bm28N6fa$R=u3xZq;P4pf;;Ibqgik%6e'
    'HC-QaLrCO@aL8XoUqMmGjQI#GUUwwe?;_!vh6N|05Oci8U9g(pp?<mZdo~dQtaUjzz{ylCp>IS#o_x{h^#ZdA%!aap&jTSbG`XkY'
    'vy+6i$;PgDl2kvSWBeyzsw6jBKME&A)oF@QoitSwHHeH+EJd$?JgxxNU~r}Fdcqe&uKAJhHdl2``;bz<vX@iMF5S`fkPk10XDj+l'
    'dM*PvN1xSVGyTp<-19JT%|2gq*>$;6HGMR$LyEvd+Vy#xU}7zD+te;Pe@ro-cWvoHER0Fl;njlH+bCWGs4g4Pe|omtz3CUhd^UzL'
    'K=HKrsf$`55nc-i%%Kf1w0ww{HhVPWi#<!2_X$1S48EJK7=N5Y4Jz*(A1&iA1~VXR(|-4sx;G4ZP;vb&=>CG*!0LSX(Dq$uB?D_~'
    'B#M4i0ftxcNJDv4ZWJVo@z^Q>T|Oof*ZT%6!Dm~#lDm^i8iU1tAhK0h^~A9u^DI+gXBv_-#Z;M0qMx0hO4=d{9c#rPJvO%#jM4gM'
    'mHsN*d8$bK`S6T%OqZT_!Rzu~{RTm_iNaSzZ*Vx3K@xk$X}o+4zZc_zR`b7A(`=$_EhVG5@;@)%aH@dGpzmM(5K+MMN>U{Hn^50a'
    '>Y_7?Za<HvMWPK_a(Qa%J?v%(o<~H@!+rnAIzj3QoLG4VhkJ13jxt>=s%N{n0|CuFEZz45#LK_>=dj%<S6J9V+Q<f`@Fe(cW0u>0'
    '#(8lEh?i+AVfPIVu20p;#>q)Gc(sj=$TwX5zUQIGl<BactZ@g5Br->Jci6~uewzgx3je0xXvSCw5~1#mctoUZ`3N>&m9?8Ty0&+$'
    'UL&ei4F>zI%ceT+7eO|wl|uqYaF6PCo1E*xswYpCsH(k2=CCMOGQ4~<4dFV6W!{XDirnh$n(M1P-X)p{@i^Rw;OFQ_yHJkUQkGH-'
    'yGjhD&HojK^ZW@WlnrfZt-pp;6<nzBZs(p;p!Lg7*y->w+JF)#R}rHu<TqpBP20lBe?b;;ylygGC~-ts*!r78Lg~htuP^8W?NuSu'
    'C=R;0i2sY^tO&NK#Y8=4em5)co2eWw*r9*p`H1eRR;mfG`n7cbuN(ey30DcN)?H>W^tZ@yZX@1`;C$JJyfkQ9T>2?>g_#aJzxj4T'
    'H8UhjK2`W~SIh=rrQJ#1iBmzB07@O)^H=hCx}<Z3;&_TT9nsJl!tt1<67O4UGxWu_r7g7iVVPj}e28<1-BAkA4n#^ddOcxe(G#+E'
    'L9+K4XXYb5H}}1j$O0HjiY6Za(ddE)s41r_?d|iPW>+O`yMvi0fEULpuxye?Yuf=ZM&9Sd0epP)qKQ(IF&oiq{RE0I;xaYprAuJa'
    'wp=a;zWE$I(CEjHmiyZcL&`K)CWeQfQ>%ZTsAR(cflBe$1qf=>Q^pVdBo@BOKRG-TlQznN9Jh8#yR|H%I`=mj{_{-gn9$os^bNwC'
    'Q->5_^XzwW8p>i|jbV)_352F6{S2ADY$MZ@myhs_*L@t6Y11@S;B2kAPs<W}7welq9~1)Ok8KeeL2~8;t0&y_JT?G?X$3C#w*qhs'
    'D48t|QM*-kte{^9la;23ED2uqT1z`kWMn)~hBHF)tFq!oSi%ZkgDw4Z^}EkXyIc)=wXUB_>0k`zy?PTqu|X2!61zc?z~%kd-yb;g'
    'e5~hUmB1VF&+wO4Zef?PMWSA5F#({`CSLY*?ZsoHDpf91-Y$~c4?wWemU*GLg$|qfrsw?U7sXU!3GZ2V8&BgH+OcR^F(ec-`#aD5'
    'p%&Uft4}I=_D3R)g<p@u{dtB|KDeRp44Dtei$>V<QSC%K9vt>Im?W!^{*FS_J{Xw~jF$c1&2B;v7PQ<#5JJ4hr(iJ})ww&tUI|P6'
    '7v)^v6^ipk53T_wcX6pdhyfpk?ROmxuX>$f<uA9b2enB9dG(TDU-H%zqV)Bfq4+b)b}wn#SV2qypgh#fNsoqXr?sQR`l|1<pB|mN'
    'kGwMLN;c9Jfy>ceX47E?Mff9D)5x^s&N7w-1UOOBDH}DiZ-^$+R;ra%FLa-n_x&Tl$Rne&aRge`L8t}l2f6XCy1{a!YYcS`ad-KQ'
    'ZL$$Yv32a&2^^lUufA3Jw02heA<iN*EVOMiI|L2y3?=31$YPME$&qzRi)JT?*s>i}U-9f8U{B+nb`Bx{{P@{$G6I-(P9I54njWf*'
    '5NCDW)B7AAu=W?_&UTW6Hq;LwSI;v))PYSqTD7$cC1q*vlse((i6j9S-DUJe(gD9PW&($0em*uj0;Y#l|D`gyoVlStFv*Bugw||C'
    '9K)6<zWt!NlcfcuqJdbXx5_{|@<fzwO@#MDC28=}c&E)>Y#sEPwy@;OOFz<FaVJl<Na^+$e$eW5CnEz_1wRZ$5O$}Fj{qFX{%nNz'
    'Jv}kIuo8QHm=%L-Bo7@BwH_|p_ddwbtTc?B)&8|j2l$f6!?Q^D&?dXO4%qsyes$TF%Cb?#<j0o}!0pdqZ_Wtj*W^PmOFt)&U#R%R'
    'X}A)`&xC3IneG6|dJX=Fg~e4R6E;T*V&(G4(gOl~DH5;K%($zr|5cQin4Ml(pGewSjcc4Pbfm#Ww&10~oxchlBkaGqP$if9JVBsb'
    't&1ZC5Y(LJzcnjn&LG{4I}`F%s|l-V5``WOy#-)%4(VM9Vyc>yUDTSzC8p9^9=f_o9ncgO$kV>?M`E&#rtA_tfMVO+HhW*&$Syig'
    'yn6GU-pQKFF0YH%l!m1*FAc6ypqu+`iGX$4a936uw6#GgHd);=-XkP`W`{$oFQ9>}2pYQWdH-I-N9i~W_WV{%4vEFl-UvdH94mBO'
    'KYGVk2}8pFxmWE6T7E+l04E?Bf2lsb<NCXdPZYuZ7@J$`hhQP=!g7zP<P}87EJ^Dq<Y9K{C;F`nS2$D`-P`r3&v*lWCg@rx?MMtc'
    '<Tq#))3T+63T=k{>lxCf$Z*-5(F9VnNh+T{b<+E<rt1v`weCuli@;H=7{5%alLGmE;>VnY)X8P+-6nkmT=^g-15?3k{2R;?q}yv3'
    'MwOr0G{vHV_dG6E{*NY@%_@oPB~s}0cYv#WZLWPGz#JT6*r;tWtv5kwh-*tWB;x6EA~uM{AOTbsZ2oCqm!N&}8(D@j?2w)nQQ)BP'
    'rX7$nEk}SL<b_&ioPqKUotKMhn8V4;_0V@pC9;!QRj@kGVFzLQpvCkH9H+wf3Wvkyw-nM1+kX<4f!>wWd;W4cok=DRb{BM@lqbr`'
    'EXq}%Cv#S$3b?p2H$u6<4D4wg5RWHNQ50?rl5e`y`91w=cZ7BU48+mZ;@M&K*A*{rZnb~`{N9sWs0D;|tf#6@`~|d7Y=?{I-d0ln'
    '0a&%o7j>MbNj)I4G8P$(i7F4mA95OS+T3<(!Dr5{yv8Y0=W(`$eo}J!RVHaAzpIBhzSpZ8zEcBJsZP(@_zX895S2(UH6AK)MtI7j'
    'uFLqthkTz|B&eA{txq@qP)~_tH6b(a$t2_y@WWn#MsCD$3iTBc>fVYQj<PeHNDlPc!pfq-x3st=8)-{3Z<rFsZ+o4Ew}yqb$6PTH'
    'D$#X$KLI|j)=b<(fIZank3q;YjWn_FyUtl5x*3oDjO+3B8UW*4x%Ce_8}_40OW8%Kx#pUtVofMPB>b=jwJ<-qR|woz9LUYjV<Q60'
    'BLb^b+z%E6g5ur~L=#Y$L|U&Cb!*fszvm8avUi5$wVZGW?yAELRS=k`N`tvxlZ@&r_tP>xfusP07rZPKXZdg2KWFzft)Dp#vZpW2'
    'j*3aM{Hyz3kN~uDO$MG+QJL*`COyRr7E(}`2!9-JOceu&tg-FrniY2{9C~{P|6Nn%Z}DW^ylBN#8zsGo-8x^-3aMTL5l)l)**HL('
    'FLS$Yll_eH(?I?w6y(h7sqo&@dRln2yz-Ci6D{7cFVNESd-<8^-PY=b;Ve@2P<Kyml7SKZ)JnWVuFCu|A@dWUc8&Wh0@@viEN%oI'
    '1nE1+?KSot0=;0?^vzp?`8HAFgf#F5l6ZGgzje@#UX{6wcI!t^z{o)`H|~&Z%3^frDJzp{QNVz&>j%DPn*(PjKx_IsD!x^9Yz*?J'
    'goAs;w?3petUc^yTb_!oO~{5)ND(1iIm#UJTOJwQZBJBy+aEZ(dwT?$PKZ-*0C8cT>W9F@M-V%j{|u}kU|%!-+IXkUI#xzJuElZ7'
    '`hEE@KQNU+yh|b61@k9my>4JgtG;Kv)CdKHcig{Co`j}wV&1>mt<MY;c#4PiboBOuFOF(_xxx!Rgsp6Pk`q+cRNq=@0?og|J)>3J'
    'M?}Ka2cruN8%@oJwKZocb{r)*JFO0i4+$_Fq-&)Ty#vfG36Yk#2bCg9n*y6CJbu_<)g3-0Ild11ZK^+1O*(uOKjTmDg=J_@l`Ah6'
    '9x@1>(`&D&@S100&f~zig01{miL}bfDCeu_!x5mQQHY7hhV<xH{ty#p6Z64CP1{XC`Z5r&RbgX!U+D*Xs8O*f+Jxaf@!?+RxmQ1i'
    'mc)EL2E{_{Poc~lh1>f(VhW?$Fus6>vtpX;cx1mKTx}H@hDP{RVar06SF-+;UC+@%Z-tafHU&o5=1=2*jB2{446UMqAQsr_^)-Qx'
    ')y|9mFu<7xiQgB(*Mm6B0*>yVFFAry7}Yy|LN4+)=qiiVSt;BVJ@Hm1g}7+a`d=h?<_@fQo~{dXfjGqy7~@#JYE?fWgmvs+1UAu6'
    'u=B($WsPctS2Spw<i>uc*S{LL#T7ZIMk)1KS}>^_%I?j4OpK!ihBmVxFOLGKi}j;|XkrHY$c!wO1$BpZMvRnj4+6C3^shUyk?N*8'
    '=z}ur!sKCQE22r@risB^?9h!c7duwKIpo$kmuc}NO)J8hne7aV3RGaqUAJJKjvMLJpaQm@rGsw@McI^7s@Pw+9gD`9C>N?e`_s+e'
    'kM4+dE)gDABx?vssHLSXj2O-5$iGG1NDmsVe-c6EA_POwm3!gKe<G?zENnn&z?&aEPmGYVJD5dymo)lp{Bs%6g^%?~`8+xbc&Px>'
    '+xa<{E8SlR-f299*8?(nMun2oIjzOC<rFE*Eaw6QSV+yYB}pI%uM3aOT_M6VH4Q)EwsTF4!&!LY9Z@St+1fwu$%b1e|Le}Fj%$U%'
    'tkOY-vTR*;h?b>F0d-#i2xo812Oy)5-`YZq>#QutTTbUF>jwEcw59Ab=rpm*-DL_H`Xrshi3ARY7r_>=X@tL3mJB{Mub`_6)Lw6l'
    'jp~gu2^9rlE!y=Z0aK3f3{Ha_`SmXT2|eEwd72Rz<`Hr9^fBd~_JJp}CobTZYxbajESga-#!E$J7#N5cNqgt~D#V~iR5VqR6Purx'
    'GKBrOO=%{$8$?LZ#1H7RMoU&Vq)_pv9M+0;V<<R@Sr&b+M_)xjLr7Zst{VT1lrB5uZLTwl%cg1-J-uOqnyjH`sVwT{;Dfv!%txj%'
    'ez%7QrK>elbC_}hrhxEzUO&ivz4Wr?f+5uVH;r<unC`ul`-Y2keF!|UIaOU}R63d;niCQx@wFq8#c>&DdePhp06i!qn1A6%R5KrI'
    'eJf{C6geGsY+kQPrVG;4?>o)fH!N${Pw|}v09KmATQO_wD;Vpv3WDSa#A1~p0}~!dU;*jBVg$feDv;;UH@42#7=7FTY$b!Exs!i+'
    'PdOt;k%EU|TrE_kizVj=fZ-G)KJ3BWg=T5$EtWkIY~QBJJ;0xDwDEx5I6>poyxVg@Hk6$Tx(5Rh%x+sTnyO`fFT?89+((M!9xjWm'
    '1o(MLAYm{d!W<wm%+@_PgQ_Z4CU(fpC&uW`5<!F5|3SW^pjYZZ%s$1KZ7#*4%)wg_f2bKd;opW<(<_XZIL_o)+@7QayTaH=z|X6b'
    '!1wx$XA-_R+(vi>%p{p+t3g?gFg;0o>+a(XjQ3;Dz}1edl!o9hu)2436tmPzzf2*%^3a7ujr8=bHBX_@-DcpZS_BYDaWG_YAGWXP'
    'HDTE{8FMCz1p}MHj$b+wkUvztnyM7Mwsx7(H9Cy5_vZ)}m|E?>S%#t(S*~ZW#nIV<TSZicn_el4ojso&{61h=C`*#f1!q9P)z~7?'
    'j^ybL+rO>C!F>ONMZHFw?)+C?h>_DMX`hPsOi2!{Qr0?Gl8d^_j$Xs(L9~&nN(zD>^NZz`>d0*ChU|l5JHHGxRtu=PNgt^pO>-%I'
    '^(+_0^LXaS!cnJ=(M3>~yiIFa=Y8Ci2x{dljWG|^sdNsn&qH*A?p}0CAFahmC2>nDj~$`cys~a8H0O0EIcqII@>QLjw40C4CU(6g'
    'ieILwM(9RyANj?&X8w!nW(FRNus89N_|r!@)W@D=6CW~K3usE8*+t^fVUHgId2{%UuEM_?1=-WS9!iEPXan)2Qp35{V(J;^#SfbK'
    '7iJFc&ponTpggf7fj!3Yj2OxCT=4rq5)<4rn1x+-1fZ^&gu4B1pzWjUvEF4+xH6MO_$o@EJ?DVlPJ-;uOw_Z=RQBjjwg`ey;%71u'
    'YX+hII(c7T?ADu(qz!T>5ED%HUu4GhJ_Wl>`C&3vg75^YEZaS}5rYu=MSAIFiw*9`lc_%&1~ut1El$P+gnprc0~llsmGbAF6rF^m'
    'e{H+Kp~R!XAxGwxc`BWFg+ew77SN&~U=!`im3Dv&M^371)GAv5v*r{IX=JezaS!*mEL&WL2u2LxYA?dG6*}z(qQh@XNaPnep0j%#'
    'ItF_{he{Qp1oED*zID}X&l&10X*;mLP%5H4J~P3ay484Q54!~z7V8sFy(m|f_p$%jO^!Hh32Wt2*~fNzKTyNw5yII^j7{O63w4nJ'
    'm$LT6kL5)VvjCaM<;e`x<OyK}Os7m(!GhZ4sIjHt;`vyR`fVwsF)%p@quUu{-v(xt0<xK(K{OoNfPa-!gAIdLfogOMn#|6!W410A'
    'Nn|t-hr<I(VS+OOUF|@Bouu2CSEDLK%K=`%s}4JL(Bi<c)KlfRWZJiX%?ZTsHpsyYaOtm2qdtm6V#b_~H)!9h3C#pam}gMFHaA2G'
    'TxF%b`#^<2dUd?O_o!DuB|hB*j$V8c0upBWmE`*f9gKGLe~y*@2=+tXJ-&|=U4jov>@7J3;*c5t1kIoYuB_dBBRg8%#pF}~&M<bZ'
    'j>6hxEHs?Bo4h~xs>pBnhYP)GZmrE~(CHdCAjx@YD2ZLYy3R?6V`nyrPGwxZ@S|$tOm-zuMFs55MJWYwFuENwV(%^v*){)3r$1TC'
    'w^w4q5VEp>OnaM}d{sw1>rer8EVGk@$Ke!@GgL{G-ao1yrKpu^Z<z#e1^0FZPGZ^l$Rr1U=IAeS5md{_B;DHScyJ!?frD;Bwlw@i'
    'wd;yfUQ{r(wnQwe0w3k<4mQs<z+Ia8irJSR&#fD!lGOQzV-~p7B6zRhR+#mvIcmYf^@}%Z&XU5txhuM@@FM^Z+s_r6==*KYq)1m2'
    'j&@&ObNeRW(teN&r^kAR)6mBWvqmOMIH!ePr(SBPU!yiPgYtyiy!7!Vr4E6_5ksbjB>@QL&n-!ae&??YQbk>5>W4Q|k{XDlDoU3u'
    'Y~VP~zoZv4>Km{@FPqr}AsqgL$cg}PtXe$oy8@K2S>{K}k^aTIW&<U15W=6_F?xsOSa@FYtQbJBBBfN(Sld6io0@^A2Z3rCkxk&e'
    'E_vxrd8#G(-{ZaNDyPY?Hvzb35B%EwwP_I8UGj_)ptS0knbY^#Hvgs=<GV7S1>Gyze@Jn=%3QQmpsp~CGKAf#;x4!`NT<~eRkpke'
    'c>;qOw5L{#qD{fOcj*x*&$KRSw;2dIjR?T(l2Pk^s2x&YR2QQ_LR#wMPai!kOio=aeY3I^Y$LB(NqHB`<NnjuZ!&EJj!Gl_m~V1<'
    '*qbu&*Zk{kyomXXNWWr!-}-zjIpjW_h8ewV4HVOn=Q{~+sZ(iewRpIYbnM0Z_IJKLSE}^ro{^MxmgK(r=t5$DgNeoanQ6aqXvn$@'
    'qmsuVGoLJZQ*1655P&hA7wjEsqQ-Xl72Wj)GnWH2!BnbI#3smYag0S6!PU<N1bi*sLA12&YrMt&2`z(BTt%UB=@!lUKk6mfJ-`Qo'
    '6wE(6JMZU;enUK^1_V308UIfoB|8&^CO&gpBJT4K2Cw+>BVvq?f04a^g->+e^1YOk2nm_II6JQ7Z9q@+<4+^w*ee_iuvC2iS2hQO'
    'ahAw_!RenH;#fRTI35Z({y7#ofa$j=J`Awnx&xD$+j3DXR^lja<9f<9zJ!TOyXim%2!ChiyhDp6ALzIrig8d%bXP6~@K+0n5*EpT'
    'mL*F?ZlM(O$}d#M#g$K|6Q`n+mUuPfPDg4*=`t#)tnuI+O(m3NB@SQjhWUl1af|y^Gsp+0q|Qt9dFtyb41T%(u?_%afWqD2vY%ea'
    't;IFlJ5in3C5$=*OFMMjz{9RZ4>lQ=<U|8I9Lu7+E};kNoEiv;J^xOsR?KxAZEHzfNV{P($!P+#TsmL}oT82Ehj(_*SjK)kp-ej?'
    'obZsa*GTG}Jm;ZOh&=}bItBM{GZ*fD?PCNjKnFIEJ~c7#BTN~Ms9Ds9pe@_W$X0=iPXp*C(fl5Pwl0Y&591darbgO#3`tVfGk-8d'
    '+ZPx0G7x)A7sZ>H1CgIX3DTC$c8gGRHqvy+dZnrqNfE#2;ut978$!}uatmU68YEG(+MdEN3-?LF2&=iV-!##jZITzt4GQ_MvLh~f'
    'h&`Vf_U=A|r{O%gA{^3SzP&DpA3y4URBq_9@c8|z004A?z_^snHnG1Yp@dHp#^gNiC-aKa)i*uGe#cML?D)p$<NSZr$?fj~zG<Qq'
    '=cvyqb31lGQi;>I;%O=UP!@P(uUvr@n#WMvZCJDbFw77bq_<&bU1+>sEpz!Jk?!Giq9;2Jsr1vi_pgDSbg%kKOOYy51OiJNpJ1&I'
    'qpO>8r}ZfWhnKZwEsXW@c`#={^du9eCh0stM~I?v0eOKtD@q7ITUE=SeRtM3yAK}}!p?Zb>Wdsl$Nht_8n9SqhGtn=B(ev=Jc$9W'
    'S-6&OgVGlEaSHuF?!Qv^deT&HlH-UScqFC;^1`V%424I_znjcT$nDijrCX2NoMNiN9!#nYzg%#aCl}43<+74-`ilow@au&JuWZGF'
    '0h<`=7>1QH({_@CbojC&=>rd1@NO4WKrEXO>zxCzj1J9I>Fxl?L-k(wE%rk*=PZY5oac%_OX}XWu9C!U>14wFHy}})ka0L8w?`>7'
    'Qn-({As;$yWK1hlgL9t&o3cr7s+EHA-C_Xi<Lp6*@rp02j)rPexYIQ@mrcw(BrkxMDcbPP3s0V3rVGK2GqbI_`mMyRqi1ZcKz_oY'
    '+zcH(^-)?XQOGz@`V>Z+={PO33xQ|Npw1g18aQNXlN43*9EI^Eq5Bx{&o%ebQ?t!8WndF~S3D@>en=5tp2C5ffB2VZcTuZc==4Ss'
    'dvLs!8W-)WJgZaG^YoI#aootxsHQb5lj4Q~gaVy#j2*E|IYz6Nee~kkt?I?Gk(7=3`QXz&QH^6KnAb6A7A<5HH17*p$lqM2jjrHP'
    '5)Af#<ExXbNH#zS=z}d>>`XpWfj4uY<;H-^b9h($#}Re3N@Xb6?}*P5&10V!inykP*`q=CW{GO@E>Bj@B)cn1`M@lPOb3Vu<Kqbn'
    'vmOepyEt=<r6hZ9S3>s*Xi9!1Th5eVj4b5ham7(rk|?cL4WB?49)s+6?}m2Sb?PIp3tNBc6W)t7xlAu2jO;a(BvFC(QB^jLgMB)s'
    '@1L3A(-6df34C9RiC5~%nDf&X{dVd{-ix#CPuED!u4CRX(P$~?DaY_H9sG{WMiBTwY2XrS*NO%$Y68EaEk}_?4=1GCS7pR%P(JZ~'
    '@^>KiZI$gOZovC}wjeNRB@)U_F(%C7&W7yxYH*br20aIwYe)K%KeidLCTXoW<+%9AX`lD|$kVItp~J*BMtrW#sBra*DKw9<=2!Jk'
    '?cN+D*v2p}+F;a-SmU&;DIBZ9`6A7WH9#wlH3%y8jG%I*CCw1U5c)(x(BrN?)*pjX*~h_Jgd>+1t%rI7aF5K$8Um`NeSw@X-<;D%'
    '6$18E0jPTK(kChh6lilRfb(v&2vkw(=+EY*BcC7rr(zIL=nQ0n*tw<217>ZohUu@i??a^sE$_*`!plg_<6_v$HwFxnxdK$DAz0{m'
    '6A&oKq0a_4{6HoUlG*F2?HR^U2M|<OMID%20WGWRr?%(_I<yLWpfLDm1t-rY&S_~GC-4S&xvqegWax~i9x5WzJs5s6%#K??9MH$C'
    'zIc9Y=dbBmksekqVfDRW#UP{#_~5CriY2Um{S@K2Z&fmOugN77j}y+EFqVH^cU;9UXs5#|RKp5N?`-C;^I^=XO#7<5f{(sdFQw6j'
    '*X6M^-sUYeK-?QT9*3U*Keribaf`dJFTq+YPp4nXLn(I)j;>V0ZIPElpxQj5Sa|7v4?)l_#k4srj^6u8_yS#~<`GWi!rPaB(dzYh'
    '9pVV4Ls7C46Ety6=b<)f%;20?pNwqX7Xee5#m^-W(RZW<uE_O2MevO?Pl1kE;Es%knV7&p_{%LTax_R|6~vjQ%d8uUk@)WRn%o_S'
    '(@Q4-rLAuso25RX+20Rj9$R5&{8mWx7KWnZuF;zwejdt<%dgo6_Xo#k4#54V{e+V~b%Wmhxw+|ElpSI5-8g-zv7`Gpf~ST@=0E(!'
    'Vt?HhNJ6`^z=U*qzQPvn(geFxe$Y*YRXLot0RU75lQQFbLp^=4U$~iT7$({VPGvOfQwH!&V#Je(Qeu>}$#WM+a8u&<!2J4+1zw#?'
    'KUZs?&Or33?8&Eu9>ZF>)aS#5SDlQ7dcs}<6hTlffv+6<HC2>Pd3VUAAsP!bsh9T@ka`Ti*P~vg4<u9SHsZ5YmYqSTkAJomRyaky'
    'dplYd1uw4@m#Ak4apIuBepa7-yqBwA8HB8Ib0@5Z<a-2VU1L`5@|N3c6eH#%^c7Ontt1dLeJVm@blH!sqx{f9rLVHxEi4NpIX`1B'
    'LN1GK6*Cco%K`hcfu=QT274`O(Kmk|Vnu{rGw=nEFH&`FD+1T7LX6r^dO_uA_O^qR6*&S)d@4zb24*r-Ad(|G1OzO?)?s+W+e&@e'
    '6xTFwTU`u7Kqp?S8DGKAm{1}W>j!*C+1?u1-OQany&?`|5{?g%R$fUJ(Cm#7aZ8j6hH2Ed@Eq%M^AwF5l0>y9W5&Z|@H_)3+#Mju'
    '@j<E{oZoc(ae4N9jq%yW40UIQX%ljeEdj^=wq>?!cMo)Bv|zD!3j&Ya_)5hl8c>kO+~?quFyq%2?wg3&AStiuR~&%<J`3DfFwW}?'
    '-zyUSeMi1w5m!AoI>^6<<IJoM@`wG#bbKpi+ngHqghEo#WW?wMsoJSqVn4NcdQfb0u>?ybM0iSp0wYWf;f8+cNy^oq+Byfj1!Wo6'
    '_;lpdruG#XD9}PICcTLtU=4^ZmmS|V<8i}Rki<yO65f%N<b}>di-BJmIfxqCl505D!`up6eRas1LQojgrb6^ZP6<&o(hq~O7q-}$'
    'VVp={Iyf)uAk?b&@Uz3_nxYV}maC_F8hwR`Pb?DH=0am^KBeH%R<AZj0GLU)`pkah`JRCx$v~RAz7NxKWkOTYFVmXYdB4o@K(p{='
    'L><?_sP#bje~=m54;BNz8V1QB*FLgjvq$Eb)p4J;*}4}z2LoIEGy(LW+FKSc^nToU`C(PmY#R&>6Rg=FNC|p$2hc$+&{`m&5U__s'
    'ioIovC5m!NBc0mTFH-zMc57`RJ?5wFwk=myhMi&jS*QP<;%~!_R{O?3`3DP1I9UO&pBlwdKBFv8x*-qncoz3?3g@tU;%MdyMZgO8'
    'q|loP>m(`)Vzj=FHuKA%c1s0w-;GcaR)E|p=C`Zu=+(v|VEbS$98~}2rrKOrub&+uHwF3-O1m6yDF@or5MO*xe(^pVI!rhHV=vN9'
    'C0HMM5hKNE4gS(G(+`GT8Rfg~v+)t|KM0)pYy-C>^@t_?POjHxf*Fw-=9{-OpsHm!rg#kat}8Om%Z{FAyJcV7{z|Ah_B#@!Vj7tF'
    'GiWq}e8r9K{sg-NZ;Rn`<-O3PcP4)_-$@R+$T!Sqge=4jypT(=O&yFTusgNij+w)3QrJZmVlbitH1;V_8p299e0w!4z~?6*i}IHU'
    'iS{s|uAJ0~Ek_6sJpqU=vZ@<r?}hwk)~VKj2Qgv}L{cNj5G7m}WAyt^-wYG<p@}5&F-S>vvL<+|g`PNaaPYFnv}B>Yj!5B>x{PJ~'
    'l{9w&*M9S1gVHxHuZu)Nej#STfCt1jUN>x0-_IY{fFR}RG}wPMz7%1(rJp6nD?#XIuN$fy@su`MW#2GsVE%Ju+Q_%(9mRDi?lpb}'
    '<#hD1o=x|r3lnnqIxiK*WDf>uZE+AkhphtHktKZq%jj)<u6gWqR`8Rzx2G*R!#f=5d$-xY1y6xU@BKd$b{YaIKRZFosudmsoczu('
    'VZSO&;z);l@9*jddhj!aysP&=&U@gi4UF3In&bLF^}R>DAzMp64=Lq^?UKU(<eL4e#NY#iB3}M2W&{M8>F}O=9C!|FPp1v3yUt98'
    '2J0hS)P1_vqAu=E9`pw;AG4J>1TI+&;f%sK9Ft_|Lx`<mqdR4WBn(wrM|`X#LfuWr>L!x7d7503GQYt-cWgan=)89tMRISnWQhJ7'
    'zQvhA?NMBib(+>1H>ZSWd_vLY?^NplJnefHxLfLd3J6}%E}%GhAR>D1FGujsEx`Zx6<BfP=1cE3pw5A<L&BV7kZx%AL0gtN3<WU5'
    'U{!E$15AOEtU{vW;;KRlySHil?=(fDNt=(%by#uEQ=r)IQSGB}?vv7=I1^}j+>bX9%Lq_>fxgF5Y}iErW<Vz@+`wmyVKFc7^oRZZ'
    'i>pY&QVhMxcKFvVlY`!damiV-I+@(KYq*h7Tc#=~VXP`J3ctvL>g6RR0J{l(Zt{p^jq7XCq%&>(8RofIWCDX&H4B0Kj);yP>^##1'
    '*h8(M0dXkTGH8gn`K|U@Fh3$Bxa2&aiu5XOU-G1_;Ng>XQdte!ZVh^9UtvWc>7#aG1W9X1_QiYCdRurSY$Rj)^9E~_#Q!D;amg&y'
    ';$gmk)^9twmr%DNTXI7}7sbvzCtt8zAyBdi!^?KEEB;Ri>5(R%8)<LQTF9g@7HIVHCWzlSw*-5W`*h9cK`M}nY5Ra?G%zIT_omf%'
    '2D@}v<gT<;A=M(}!U5pReuX!tALVI~8-@IsGZt1us`M=wg93Vk&q^kPrVQE(>(^@?;WbU3>Y3E+Z&7|^s7E1a$P8Dv*HA*Q?$h*D'
    'a?a<Bv%Uk=Gn2*3@wkDgF-X#D(?_A9BC4mJV#_yx!-tu#N)94-O`yNj@eP_vlFwcIAUc^+hxFegXNbO?ykSamZb|5~rz<i7>qh>G'
    '_K^jtIj%&I>V3T2nhV`jp?fdd4E$J!yM2aVP_D#8$=+IdSpmIjO!0m#f`p=O0-h{AQ+=?~-ahFMk`6m*GECn4`?*rJwj3BhjM++r'
    '_R{zugKqtB?M-;UDp8l(q}M+qR)Xy?Dc-rN8L~!g?C?sB<957uNfUf>I~->R>R0NR&AR;xilk#%Vk=StIaCNGt6YTULKA2o=nJiO'
    '(dn8%wc@S(EDWPMk5Zj<q{jy+js`dgMcEMab%2Jx%b+CPI_vcvksDWZ=?EMzpKmr)P9U$mtKBW$%$954x+2z3eJ4M`-izHBVbaez'
    '#XEQ$(a|PFw)R+CG<b{~kbl00!-8H<hG%CnjZc&2_dGEuH&2s+4Zl1!#8Vstf)+<5RdfP%jH8Id|Hv8%K#!D8Pr0&@VfuN~N0;ik'
    'H2j$E5#Z+NWL|D>@(~9$mv&~M<T`EXHVAF)q5Q5drw3@NDmxBT6Woa9*p(xE>6=AF&Be@i#2!|^0u>XUyy**@laEUNc0%BKxKbx<'
    'r2Ss1Kt`HWn&jQV?Renut`{1_Lq|f&Y9Zhy4*D@B&M@SBNo+tH{C`xV>00{%&{N9kFf);Ev7I4>uK(<$JOn7$5flZmQq&2Pt?X<q'
    'u6d(Wi1uuC$T&dTL;Df%SgF&-8fF?wwWR$*&y>7}+frf>F0Wu=lmyXqkJ-oB6=NgS-aw?Pg?4$)h36-)=APT9(|+MeaD_j-I17^$'
    'X~u$g)7uv$Zw|{`zq9@vY;1Xgdc@=Lq~4xVZzbFk@YlsLL5Y9>vfoO-4ULXbJHJ4OwnNi_+(pX2=ATLET+JL@XEv92Wc){5_2-wC'
    '498E#0t!sarZ`v<HAR{L+MUW`K~AI4hfzUrM#GPHE%Np+U0Uag?{tV^K&OK5I*XU7u;j=DDmK~~Dm$c*F;DIgk?L#@%Gc(}v%933'
    'cPRU`>-J@(OUKf#JGdo|{8$^Y7TTUIDFbofiwly+y+O1VUAEWn>IObe-(0_ZR3pKb?Iny`g4cLZ`}O6<!im&~q$sE!F6cmE*BRYl'
    'mvVfMc&zy8^ew3YzV=z|*~B=PX;iJ3aEdhwQU0@=7@3c1r};ji1OxZoST2nw!^!+~{0?+&n*hG+<qpV*Q`~z${i3eEbN{EJb20|u'
    'm_Z;6oN5tr-1xC;i%6TNUEI=<#}TE!J~K|u{87iJa?>j#you!c1fvB@5Q@jkTr8dxf#E5;vh)ssuW7AO>sOsOo@BPyrB!W0EAs!C'
    'c}&?h*L3;29bf{`w2GnUy-6`+@ItU#ml=6_&uK8H{^F7=Rg<$i)npFT^)#4-aOhUmdL?rXO!>a%OR*MqED~5-t4^Qvy5MIE0u*Ko'
    'd!0V(kniN5W3n14^NlM6_Smt>XD`LB1Nd+dZ_}JpR(y%&>ssrs+VT$C{(hyx3>o_4Mf@hpf#v~)k;0jQM9w38wHxdap!-J`-P4N9'
    '{(G1{;c;pLT00DbK^mX}^HnT^)^IZdy(q$sM?^~BlbFHmwJY<tFTPNw7$?k-vA-14F}&8+nRqq$4fxnGjc9C!VhS(Is`O=Kqdn~('
    '%`8D7j?;)vA@(ToTycsllQoO6PFIJ+#A5*$^GLKsp9jCQrI{K&qF>3P2g%q|0+~4DfKDmZDu9yS;}Ggy4cpDX{g|Y(Bg$NEt&`O`'
    'C~1Fx3Z;3<Iox1w&&6GryH7#hyliC+f9;&g4F-^J3X5HCN&|^``f(c;2k}IsUL)T`;C6OGo=g90@}`ulrmk%`bY`*gIa_$g7s5}X'
    'OC@kfp->besZv-HL`CFNze^OJvxcm<2}sS?#yGA<wcfwdIad8vijn4h*xg2Be#v!|o?yo0dPg(w)=C=SB};)!Cof3=<>XOlQiw~-'
    '*R(nynCmP#Q&1=?Sm|9J^PrSENvT9Qb~J}*em?0%=W`F(@*oSy76!$5S=7tK_oVG?^Upy`lT!*af3Lm_N!1?MFDn%<QJz{s!V|!7'
    'aG`v-NKy+n;j*Vbffs^}f3aN>M+f)KM~fmI$1*rVWhK1?b6c-;kK!VTo!sUuM-T$(+wvsBJ4`iBK@#Ye_L5m0qkwH)7U{9r*jf<k'
    'iAs~T+-pjsE?FF!mz-PkV24?LcRO=Syrd--`p_{YE~w6;mmv~|#PCmz3H9(fCwJs@{lRwB*LigW55&FIeOR-67T*Nu=00R4jpOw<'
    'Zt$-#`3(`qqO~}Wqs~G!Qs6z*U#80KG*bb=N@wvW_tfiz5W2T8D-dLjzDjsr9(bA#bx(R<|80O;!eHX%ECVv*NPq#@OVN3O*J`P9'
    '>ewj{C_4&{zlw?g+2)RtO5zX~GBI7&JjSfcJRyGG-H3^I$-(1iZ#IG9M{F7<MdMB>8B3XDAskKqL>+93qhCAU!p>9Gnb5qXP~?~n'
    'l_Z4nR%u}0(1LYTGbH$>6ts?is^15dR%8Q+N=l0gl85PN5Lwp;G!WkVt9g8o<uKN&AzBC(nIc(;=;bqKNRC#|kKQhlW-8d4!!668'
    'ZJ|dsA&je@OGq&c(!*LfTZ7ok-(nsp0)X~;he9A#$Dhb$*KOL64Q~&T@OR?V6V`<9iB|(t^1)ER?j`vTSa<~Z^4)vj+^Tlk|J)>R'
    ';#SCj{nwu9TetmJ<e&8i5ONy?zi7P@zvlR8zXe}yW;vU)ZWM&1^nR(x9GZ5;?|f1RD#2$`%qd?2XC_)7>7vXl5|J&qFn$F1g8#kx'
    '?P?e1!otbn&Xg&mJT{Vj>_dM(@i@x>uKGN|y2f%3kPWe?sW7z@2#0xRtaJ<CsU{0ekRm8Htalu{Sd)FlOEd0a;N3{f?MPA-4o8ZL'
    '*{LeAF-{#7|8}5|(7ow#&}j0EWc;b&EZ4Z>jYXy8#Vt~@w<g}vMs5-82HfDftmcvSkYkf|`4$E1S^6FnOF@GH%G_t93$$#gzakTa'
    'KU#4X(`w08uPyi3*QP?B-{J(k8(q);l1Wd&c4}98=1asvH|H+gV~2b@^bV!%rnJ?xk=ZjTG&g^v?&q8oTwuQJ0(hx(m~LTZX(yJ@'
    'WEzBW^Q*(><KO+KxeNsHlltE=NnXs+(RcYH#b%78%muhMPpYdVl3Qte;D;7C_}?YVgXEoV)UGt{02~fv$=|Zq&tBy^ZkIbNZV#l9'
    '3tuEHvn`{>L-?U+SGn={jooxT3odQ*^rf>}OSeK@t%?V|FJ{4&HdvyWW&Ft!gH(>~m%=+EA_RPIyfe)-48mG`=!YX>I_++t7QG~?'
    'e7Ad))?=%~KSpp5Q>YwSHkoWGDN)I-uB*DWiw6p1HMs*CUw*D!3?sS@rRWzGzYp;0mUHL+9~6syI4+q@M@HM}5t~wqSE)cBHE{he'
    '$4>$#`R}LzpOj&<+V&AQJBXk$T@8+{YifM!jDCD7X2lEVz@DY<xcLwbc?Dx2^vF~;-R84Q$4a5~zW-2YagcV4zS7PHTht&Qs4QL+'
    '>&<n0WR?IpZ#_SP9mJi#x8W?*QdN-S%53#UtcCj!V#k3}b-ULI5OHOHBfOmDuHm-kxK~~v;WQ0-QQX*&B-9<ZnAdv4v6kIu-Sp%`'
    '&}i86ef7a;ezb{<B{xi?-H=R<Fr$xWxtTeZ90GJXLAH(%jN-2Z^^)U@*W}frL&_RvPB5)KaT$jutmPW)x*Xop*PD*`Tm{R>mqNIl'
    '8l_p~H4T&H6(?5IcAKTstD&O(?W64h`8h<;j~vc$lEX`-q`2?=wpa)WIX{iSE3v48DXRp`q!tpXzT%CRDYr-5!t<N0b7^qShXn?n'
    '`Q|bdF=hZ@e#ZXgTpgHr^gEl^W%aRYyA{JJU?J4C{+bgvLx78y(KiCnL_%TY9Pfb5TtbSzbjsVnaln}Bl<hj`1=g{s-zAb2p#fy)'
    '?gIY%o}|sTbGJb+{EaOKG}KFmNJgOFZH1-~rE!ucP1;`B@kf!|l~tM7etM4B{Gt}mmv)xc59+tS+`=%@qy@<HxpdRd@!H`4_7jbx'
    'N9Cpc>+!M8)fDfsTj-zje5lK<5z#d_j<&&FXG(wJ-fM@ZiTquoyD5`AL3a4#XWZ3tB6Gbi+EfkulW%g;KQGo3x7h~iE3T1x<k>0H'
    'Ht=HSq139tHpvP(mGTzMLf-Bn%63~tyw0+2@3|X;Y^u9(T^Y1>?^}V+?dI@G8AhtZ<qL+BxGVfQKF=B>6?z6i0p_UTFMKuPo`Thn'
    'f?f>K)@d+`_bbwy`YMlT#4iaqURDMNmqxn^kUAB{51-)B#{}&wseZ|_YAB5JTwZAcl&w486(H&CArd_Rkmc8|!9k_}WuwOa6QA`$'
    'sfr_fG2)3EF9udB>N+b|-j^!eN{4&?mKd05dTva<a1}<M;atf8)iRFSipEZ*2k+#u(b>Inhc?`X8Zut?cb{PPi9+y<#l?qI`=5JY'
    'V<p2j3nF#5ZR7U0byYDRR3<)ICq3XN(Q$2yh==jebO7aw+T%ZJ_}I6~uu3d%9+X$ah~q5?>3H+PB<2KYXsOBm?;B_0x;>@g2Z{Vo'
    '^1J4$3a5W*ZUy-tJ&#Ck5#sZLKM>sh4HqdFD*n@&6yw~xAgQTN=qLz7wOYpM0Dyi}$k-vxXZ~hKFZ1PevZ}-zAIvW=<YqIQv~7p9'
    '^?+k*c~6?VL6}NhUdtzed*d0=I@lkn5?-6x9a_sq^KLJ1nRnIan$JAiH0qCbA-f+y4j&m2ntNax|HZ2?Zc4|yn%7#@eZ)i9%{G#9'
    'uTFtgA~wVxK<359p`&J^5^OO37O--MTIe$1%5U-HW3NY7L1WZ<Q5s-VCh053!buANOinQS3;$C6DxDI1>R8Th+(LLBaxh}djk$=x'
    'M{4PLi;}tH_F4<~BaA#fkR(4cHvGKRhGlAToKga&S4ZX36Rr8f5F4VCZrS*=5DI*ftxW5nWAU%>0iU!_Lcw-&V#Kjs`EmTplKL$>'
    'tO}Jeu==wk=dvhi6>0Np2MwG*=_k%p2S$)w2%W~wzCR3Tttp-%@Z?0pZFKYNAv(&)x5I~Ho^tZ+@5HRNvB<rv-g3fZP3Iz@XLZ~m'
    '!vc-Kz#&IDYcX(Hq5tN^?{5fBIQvPCrsDV3#-t-Mz4LILXaV&y8e=Wa>^tDr7?v2ehFc>_J^YU^8qO*26C-@P4$Tz8#c!8v+A*;s'
    '*VGI;{E`X9i9L_7rE*$e=cg@c)UQ)a6MN~`C&8%wzh4fts8XWgKK{xJw*wpuXivcsMXiH2$O>%ve>xj%qEfd!YoEOx@)T;qXhPuS'
    'm*SYjU|;XtGI_t0MgLC>r*e$?L*Kw`C}~-8t|NRrYFsW-jt_CCJKKs+A`n1X4!W&+YukWK?4%*e{`2(goAX%@GELDo`5TOpoH$<c'
    'wVwaiVxE_JR5uiC%0^e0Ej8^iT)^hN0B2i>+8K5!8@Qtp6E`MjTrAz7?v4Z|&rBa^GiJ=+fU2G!m!|z&DfP!u0x$N{;sO(jrKbZo'
    'dFAfPZ)65i?hVhw>gv!7|H{4zmX!&4c{LSK4U>(}#2aVMx;+Mw#bWj4zi6EQFFrF14f4u1KV4X+f;ns|)L@}sP`ZMr6V47CJW>Y5'
    '2Z{iLbu?S0l35hkUu6VTrG5xfTWRB1EM9|)e!Sn~I1Sv*+igmJ8?OV&5>y7fIX~NEs%nWrqJkMV=$QuAZp8oTWvb(-^C#L<;THLa'
    '8*K9qTyd=|Bm&gK4z6oQ-(=LlP*!fuQ6g$=+6jXM(ePulm8DV#9O<<k^F<$}Ftj=vOjZ4jM*=l~=$U<2g}w}whp!DNLU9jItLE{o'
    'y-Hw5+_VT#uYO-Tpn+=zXo-z6nIAYM8A$Fvta#5ye9l!hoJ5Q@2Z*4#f6wB1(f9g4M2y;NHa$ZDkh~|uzeuOS>qg<_KTPmZKue*f'
    'hAbj~wSz)szh>xkydILXnHl3u_ICk|N2T7N8KJ@uHtQcGCFpmtu`MO(3{#)@l8*3XG^@qmz7h<wG9E!t3Hl5~a#lohhAvUP1_=5e'
    'z*kc1hrGitVeFqn8kV0trKcsmGSJFd?G6DT%Ai^4Qc8jlAY&w$!fH(*k;-dZHXXqg^P3f{)j4(qy@WFGxbp-hF!kc)bh+rcNK)Zv'
    'ddo2xaO1?EIta3ZF29i?Ix=~3ReZ1lHrWHUvKL|WDO+!BuC3tLxV==jvng|o9&Y*BNKhd;F~yZq`+4-DBN5@8hvtqU<N8PNf6)t%'
    '<PL*h-k&j%p2JslPOT=boSF;US@W@vUr(OY4pb+)+P5PU?C_zYBozvhd%d*j+vALUfY@&o(miM!V^;hfiP6|mspBMJ8qa1*RHvX?'
    'xXbTeFt_l#u10Mr+yZ8kUIR9UGVC#C#wx57@oN|5^RzIdc*cs@8w|>;X%VI`U|LmnyG-Of`A-<)?U0{%K%6Bx0$eSJQ~~Zs4WOl;'
    '20K3Ol5cPiq5UqC9_q(VyqTa1H9#Dw)!a?t71?%6?hMkZu(c7;N6=oQ$NH<s(rg>2_~Z2jW+cQ(HOyX(Y2`sZS`x~Qi2nb{c+*v2'
    'zJuFOuPPO7Ib<~-yqr#1ZQfMC?!PyzL3YnA2ca~<xyj2C?q?t5*rwPR6aCl=)y=8@4`Q)bd%3nMQv(5oKl-{}NJJEMM?3#n>=m?a'
    '7!rw4qwk+SU@$WG>M{BR-O<%_`g}J@s?6na1c(6zL1Ywd<`DaJ!EBuT2}@1L;-f`JP`z@z@GO4in#=!zvPk?ZrTbidPj-2bAT`Mq'
    'FoFjjUIj&po%;q;<Kl!`*Y{_@6fW%_ufau5{}5&+dCZZkOEH-PrDJZhGA3$jmk4Bzmb{j6FLOOFjcB0epxTX6(PX?hi>A}PjV)5~'
    '_l|$B=d;PAJVFfGB#7`f{-%`_K2&N7%7&u+QizqoCMlPDkonIvg}rB>smccZbdv{Iqdt6rrV;}MljJM<pEhfw*Aq~)y|A1z;T&(J'
    '+B(CNL1Zrfg^GoE-1s3D`anJjETGa4Ae%p0+_9zYTsOS|y)Z}^Tl)uEOV!GL(nTX6_85C5VDy9Iz#hEzbM`2+$(rfFW?(j5<&O0Z'
    '4>~7OEko2xPkl&?*|%%4<%p=x`9)YeiN}<B4dKY&We_QB%dG~SM%jK^uvu$QEX^>VtW8VlZajMm^AO=06^aLsI%8d4!}$YFV#Eq5'
    '#NgA}3B?j_va;C?|D{zcCwdt~7JuTI2+OfX#M-B?Igv7Y^r*()1Qwm;Xw~Dn?9F4-4~Fu^_t8tNY{tRx&UKCROa7T1Bv?83F%o`Z'
    'A7wfGCHSmSJQkwjRs?2cC)J38U&|&BsECL|AWc>9hwt*gFXlA{w8qEv+&tPyqNhIWc@~kc4r<eQ&$a?3Ye0qWt$&7N17zTMhk|Ox'
    '^4kjHfmS#Om?Fna;U#9`Q(Wp79QOBC`96lacvo#4JRcGBG7{(QuQE(AF%rF?oOT5%J-s}*MdbQ5wj21GChHVr{NnpV+EWEa&V3>z'
    'C7F+jZbT%h^37M-ht&>yJFecFpj@(>sseTGjo~O_A&wz`aV=I8?Q!JN8|4I4h+r(C$!1rB$@y0koTiNcDOA2PRn-%@`NHNGO2&)t'
    'Mg{Ei!87_v+r$so>#gPsuHW<%ANTL@OH_{Aa(?+@LSXbq6hg6mb2&VX;A11~{z)vZtu#A~jY7}T-9WtHEO=kHrM4MSmGz@F$YEq*'
    'o_WRFOgOe}WBuM0D4{QLvFvD*171w7ibWz(%cc~KS^A9+P0lGMV2klaz7nuU$v~v0D12gaa~CNFV~2r5>>gJ(*RFfz(p=6C#BgzJ'
    '9$iu7RP#Ly>$c&mK2zh-J<EQ=NF3w%jGz+*A=h2sFCS6@d$K=LX-ejsgGCf`<tgH7iG9M!`X6vPZf*$53)zRaVjVyS7raTE0le#1'
    'UOxLv&r%%ED(^$N{YY0imu6$RIX_`(^{dy_KYOviTP7!JDjXQ=KiBBlasE^D2~I!;EYEskqi)7~DrYlE^^V57FVrUjp5p(ot#)`?'
    'e<CGz{Mv7JjYz<dRM)3=jlOL?X1;iueA6*~a72L@&|dt^YxXS-36+>#D{iYv4cPgB93<h2UN_-zaJH+|-owH*yYo3ZXv~!%uX_oA'
    'f^^tB-W~jIj6RLWs8mJi5%Xe-DFbM5*t+re@Wy@KxK;;!9%3l+p@DOBy?Oavh`Ux5igL|r{lzfcG*q_pnj~TPpDEPG%2#}f=Tfa)'
    'I*PeY6yvNwUyP7@+#y7JPty2vqtXuMS4R_+QzD~U%xivO2e8O;lt$fCl4Z$WdC*@UN^0vnTzI=Ox>Uoz+gZG9l_qbNW7fJhU*lN='
    'F#QJqtdt{w<^P@f>2Rr82FO}=H*eiTt7`=V!yqQexJGXHbuOfi%)HZyaJ?heCh{Rke2Bp!5HU(P(K%>&$dw@NMc_n)wvzQ@0M5zt'
    '9&+zZMkvdqpE$`O-dLkX%cOvQn+Le<zExi`<8@`Ui$9ZPX~A09y9qBvRF=!XM(0fN9BmliQ+?LfXQ#^FN|pVCO7bep{N^o1iWeuO'
    '-w=ZIHR9*da+3~*oSm?rJcTE-)8A5jm=D^7;4rSWmYrb|UZ<gZV5MieSQ9+GTC+N<(vqKo$ARB0bjeL57~Z%4r&oH#Ldel1a_Rjm'
    '&T4GF-UXXFm$C$r8Z0qoGo4*SHRbN_IjYa<EiGQ3i=cD7Q|Bl6{pLs&d#f_MQz^#W)(cJHWVC9g8sfXEw{W2Vse@*ARm11d#^CI6'
    '>-&{9rkBpL-h2~!I$NzzN6lLOmwK!>QHzzNl=9o@_}rhsbs@tRc_g$%Ar&YLy@s8*$H@Ytamz_#K(ES2Tow3nklFEb5P1<La|b%A'
    '3~zG-i0|B+xzAR~3&YXN7Fj!$s2)c+hWu=`rVy;<_67w*mK#~iNM`CA(x7@iU!w*vQHw_i_L>;$+AYxf;-*Tsr#A`;OP2(zMWhP^'
    'Iy?UE8dY*NvE$`y25pR!F|B|3!DT5e76thELu3r-BideiczfZJ>;o*e-Wj=iXSz#8#*A7?y~1g=N<|4JC{5-TE*1y(iThlQHw62h'
    'AR}RIZ&#AmCD_5M&}>C0mJ|*9Ws{et5{`~&rMjP|gg$47;QR}%Y;W<A<LpmRwfc+0%8AFzs_YC7rb0a}JMIXAsAB}S*(HME#D}qD'
    '5d5W6Kd6j~PgEUaF=`$4<ufFp>Bn<57H~D-IkQwyf5shZaJyj{bk&^r6VP6gtKRgYr0m|{YtTz&eT(R~r}Qv{C<a5OROlri26&J|'
    'Zm1phiHyR@eAYjd<A<QF=6#*e_#n)Hq7+lnKtRDMui>H+J;M)wt(UmrK(GgZIM8&&jSmI49poK$_>*MZp`TEk6MC$^QJuQI1OjLr'
    'tmMXNN-T-W5o1BkTRPM*OAUx2I>|Q+MN#O45;CDYF+;nr@#tEPyH;F(4%7(U`tgkrmpwama>^O**gGm0!~e=BIcpMZ5}bnU?F4`8'
    'n?$!dX)=GMo=C^EJ&;Lyhd!hRl}cJj00h%y{-HWM&A|>vyHu*|*eE0dt685d&g>7BpxUj(=kT#|1y!l9gi=}tRrGZyG?)xzQK<T!'
    'O>gMMhB$Q2Z%4S3s6}nP4)be7JONAKjf3m%Bnpg&9b7@tAk)r;@-D=ISTdrJ!MOoK*B0EEA7<=p$Wxz(d6)CT<l?rG+)4c6&S9Tf'
    'ZW~n+bmrYKhr^m8nyar!?z0OKBT-;%V>ANh0Z6?GY1vPzH@Od|By#o3=cDiL<df>dSi&Titmrd|36BR7L2rWPT`F$@$1=+TJBe?s'
    '$0*5O>DXu9fQsWQULca~4g8r!&_xswRT(8%{Rs8!$2mo)t<tf+8uAbj83sPaRlD|&t|DNq#{)PRr>9Q5OI5?a%3)9?DMbJ`=sgh3'
    '+tqP(0-YaHSxecDpXIsLNLtPB=bBAV0r^DhU}mH;Mj&hK<yBSYbxuWxbM89?7W&Yol7{nDa-VlWf##FNu(TZNZzcFh!bA4k)5>JT'
    'axAHazD-0J3;WDWQ&ibO;#7XWW-%{rVGf*y652d53tK=sgKfSMdZ&%48rDQ#H8M3wBm4{O`Ki{oY+;qh7gH_cq@St0bz5k4KicRT'
    'd}f(q0SA7bmQ@rLIp)%_`&L1I5KYGgzcztLC0$+__0v#tCm>J%E6FFO|G=V7g?@t*{HnAN?&>s=shIbLqg_lqUk47ZNa#ChH7r&k'
    's{*5m)v$+HT?e(8UBla@UvNugS65PT>!4eNHlGJOrThurCMRJCZ(^fWa|fx7R6Fv8!iXhJ3oNX$dKe2*mdw+tq-OyN5DZj-Bfop~'
    ')<D%buGHVsuK(VkNxAvj=Sr(DF8JS?wEhlh!;zw%P-riDkhXvD536mWzP!=X^r3uUwvR5++@8YjBMtOHiF*7uc1j%_-T7xGC*S)s'
    'Zl@p({N}2vTS{%sx}__qV3gq5CnqER14rS;<JOD$NXb+tDMU?49vv$SY5|)NA)-TFI1lR$iI+e@%L3KQ6R8^}w6B(7s0E01yAh4w'
    '^C2<)rh-dCj|K8G)h1?dZF|T7WXLpT9Qj2Q7Z?Y}qM%0^WN5Octy2XDeAzpWoG_bZ7uY_rrcVIi3XZED+n)OO)mq=QOSAKxoLpTk'
    'aTDS`Wu5L!(BUUv)4wH7K1#-Z1q4v>2rP^7&pjqX`XjKQuvNIxdz}}L8QdN8rvG}e9Xei>8k*kr6E$Lst3K0)qHaMyh*uk29b9RE'
    '0MO-H07S^tC$cskj|}8H+}=gEMHn<N>VZDt)l<pG!Wb=^PsmqIpw@>Z*2#*x8A`(XJymeKqCqjjTkfdU=OiYGcvvwYqxNIHG`h<T'
    'IC>}0T;7L!oM%=`bC-6~xz-vN+4lk?SfLl?cT!ZuN_-qOlkFuQqKjU~_623qx1w{ywy}(+^Yp0UAc60}53ygxySN&jGbb3c&A|$1'
    '4aGjFp?UKP0cqQu;$<^fJ^7+SYSTp0;C2sLGG$n8bnWul-#8-yMWv}w!Xamw!Vn&A)jL*}eeMB8wI#gIe#`BXiD@ZLZ;kn?w|=s+'
    'YVA=`gnW3U*H1-+0NVoGn=~G$#I)SmLt&{0>)wPw%dY~z&kQk98}o&M%TeD^fNG6x5?i0q+15rQreNw#>`i1+LoL6Y+J9+cs1<et'
    'y~<LzHs0KarLg-Lj@>kK{06S`*F#-ZZ*q56NE9^i-p+%_=2q6FdEgs9YcNXOd-WItHE0}|4mLRzgX0QyJ1@$F)R=nF?gAKr=4=*|'
    'FR+BrbO^gP!hK<&&wyd#Cem|5Bw}4*Se!Evmv%Oq43qSQlD;l{^$Rn7Ls3+ujG3=KFhB2pK|nndlU6O5)a;z*nf#+?Jc|))ivsnE'
    'Q==xe89L`ovs~&+N;7N=dxV?mUboc`Udt*=z-3X>2#gPv^(p6V0F>agElp3d3y2eKrnzWcDH*DSQ-umS@*wolwZ<tLKs$JK!O)CH'
    'EQlhZ-_(U5h!Arr_L#{I7II`$CFki&y*aQkn8Ua!SjDSEn!P$}{_-Q4t*f_=+1s1I3>B|amIzxCowrQhq8;Bvq`V1-kLA3cr|1<Z'
    '9JmV%dX!3$G)ewVwxXDAjoXPYG8zd=@ROE$=?+BXGTA&DO0|pXjH!_jz(QKUa)zsbO0{R|ZpTr>@>G23l{O9Mo3>P9hA=nIGpb7@'
    '!maG&osw-*3^!(l=iq4|Mj=sIf?s)_F|R2GUIgLLFrmVPdShb*i}Udbr4|RjI#3se%%93)wcz>-#d;6zZ+-pc*m0wvnd=mNaFsC}'
    'k*XXqSYcEm>V$Ey+O{_bwO5kP@ZrN^A{M7EdW0!W|8C`AiK&URQKBtMX8zZv)<Ca}>J*0$c`Ym~14ZXml9TJUa^+OU&<Q+B-t5qa'
    '%ns&;bLEOxgxz9$_ODNRkkE{*CjQg+)1d+}UIi!(Yp3>*H!lJKaBu3f1SV`xS%G%y14e^Nxlg96(qRhjY*;I>%n0hhc41Ebs?`IU'
    'U>g`o8MeG@Fl?;wS*m_$`Bua|V=$5%%bl=qh(nl03Fet3lQu}pC@J+;=9>DT1^4moum&N2%kQ9amDD+fW{!scKzhi+X9j$f89`ec'
    'kyFX?AS`-YoDC)+3tZ}?GoAm7F%R$x%I}<_YZNnjXpa%O5Z8l-xS6oi?+3cQRV9sE<D>uMlAp$0)aE;(4(2k#DQjd6Cn_6mQrs<i'
    'szxsA6JmC}(XYNct7_`~CeFsdYY_DQlb`HL3Qj#0h3H5)dH-*;r@AP3JsLE;6i2d|n(m@&)PEzGqdz+#8Pj@${I_huBP9DPAC~x>'
    'XFsQ`LMufBmNW1JmUY(kWQS6qf&En%++fJE5@3)+w=&Ik6<n0$WHdzvmrDsrNE+I1et&e0s3lM4G^NAIzmJ~?@wh^n#M10aw~feE'
    'BsF$^kKEY!viRe1V?)YZMpQ4q9b<I?#rk?}>fbidlo^IdWab-N|1;ZjdYNFs@(Bk2mZgMJm=DJTG<-CLDo5x#{9%0j&c$0*;`0c2'
    'eXt{nnt}c{U_}5T4u&1BlpnsXW9J+zlu^^jVVn5iDL-%ykFDWiLo=1jGk4*iqk!jT6NX*C)vCfX<!$y^r+l5@CNa~Yhng~PDCg{g'
    'zk`iB5Hn<a{3D%<&N)j-M77YH{=JQ@pIjN$vl)&J<qN?FuxD22Yj8}*Y5(aMkY(k%`ig6E^%(!Cj(}OzK$s5O9!d!&jX4qe0B%31'
    '=+VR67l9vynmG_6sd9(+8T*sN?C%{*WdfIPmreV@lf$Qa?|Ag(WvYs~%y=>=e7oQH0)4geb&uX<uf%NG7tJM^Tf{-+jWDwElLzO5'
    'rh@9DD6NWFW$Rvw!vgem??G6U!RWPnKr2`*skS=?W1ElHujO=Zm9duYsO<xT-<J<@it(Bk%**ChyOsh>l~^TQECz3k%gd00z_O<Y'
    'b$nasu64JG49`=TYDAVnVlQLViDtm(P+=`A3h?o~m=@%`|CKQpK5FnRD#?(1Ua{gidco}9?}z5N=@pO=kbQWK^5<$0L_E5rJ&YjA'
    '!vE(0rCL*Ktwqx`s2<BuiXmkX4*(3prPR`w8&HaOCP-{p`NL9w_uaD*nNzQ<7!7bEi@-D<E<dzz7a#96j1FA+ULPYNM80t-R(ba-'
    '#e5Pq)krvg*s|33uw1dUO4SV%6FRZ!f*ryT*DMFq8AvJzEyrEzQeE975=W708s<eWoJbz5HqcZtB+OvT{&(HmCy4>)3T>*p8^DzB'
    'buIk;4Vzl1B<mg_9Vut5@9`rQdoDfx{<DpW{oILNvwFwpZeKwA-t)D%25LYk)je>U8j>$HmP>~w;`)3%xfgwScC_M>a+WtFf(PO#'
    'VJB!~T4-Jf6l~OncLq+X@z(7yy_wVi1N&%n-GRRJOfLCeVI4_Af1+X^?Va0Hndxq)b+4U+u9US3KVo(8AhB$(c6me`?_$w1gI&NL'
    'yP1qn<w~YY4NWC35Yi1;RnpTOalv}+hVQ-iHvkye_w&u<$f!I_yv1dMyamW_;nl~Dn!!mj{gFnp8#z_p#n!ud^9lu3h|*F_M>}^V'
    'F@XgUX5%UH#+rM$fufz{`(xkCE@ySBl73CrtuUXwsWL5C1{1WEX101I5OA6qH0IE3JK`eppH&+LHK;aEhx7smk0X7t@vlb=`;V(T'
    '(J}Z~ngTP^r|LrSF#tU=tgRY_nB4oo<|x9@oxs==5DPKNz|S_2H*L92m-K&qnG=RFnJEg}QF+1a@?7pc{vE=9xwxne{?0fc_0sW7'
    ';my^6-rnW-oO5Y(QY-kdH3mDipDK~|bso5bJLniskNLYjP2W9|$)Q*JrB-Dr_x~TzTMRKc4@e7*kjgzhuQr<VQXUG@hR!{Mn(jf7'
    '<n<9U0?-6Nrm)oqQDw(@(%fdfenF?9+$Y9_pp&*QR@H{4V#(l<nQ7XxN2=(u_i+7iGEUG#r$4=7!l#6n5%a2zqtHU`!U7W$c<^m$'
    'U~U^<M!#dOY3H%r4U8hm(grT)H)B{54TBvjlnEi4RSpMHqOLgkmCbVW6?424P~S99K4+Sj#Joy%V2%QmH(|mK{;<wx^lBdMo}6Ql'
    '9wzN6l4nfDKnpBws7FUN{2^ibw<rsJB80y=B0USi%A?=I9~F<K`|mbTb0H|NaLF-+3ncUyF$YiNC_u$#V*MUu(UE}54z{MLPPR~>'
    'Cm5{(8rdhZN6hIb(Mr{c!u%-)4n=wrYaaIl3l6=#0o^5l%t7ds)S~9ENNoM`iX+@iw$i&Sd4K9Jm0-zq90Gf|!ywZL>BzK~<*s(>'
    'fl*2PGmbB*$C&+ncoWF4ZUlrJbgj>clOeym$S)(*ne}-j<s4n3Y1N7nRss)FS5bK5O^8x$teTwMnO$7iJ@TLDz-}6nX5k(pH!VCE'
    'tItdWI*_}(NV^$}@GVAI_}nU+HAH{@mb7-$=!PSM8m$;L^V?pm!f!X(DV(L1U?r?uT5GWQp7rzKoWhMx(!i}wtD;=c^?hT2{VZ_a'
    'lOp(jnE7X&Ovk_whV?U%$v_Y3CmMAqWP^^&wK3jgRwVZ2u2-aU+bqc67cn-?SGHQ%-(y!me2{Zj1%*8Owd$d8(xl={e5hxMRc1i='
    'BUaOUZgMd7#DW0F!KY1!L18t09yew}M$*xs4wRsihwZAqsp@15;R?MJLReZ_#|8FDS)^*)oGJSw81LpK%P;g28#6r{(iCT7)lghp'
    'acF=2ymTq5u});r&*uyt*7;^tyM!Jg@^u`?_qssob7of;Vi1j}*Q7=`qJCpOmWFZV&elrUYN~KD$(}BUyWjqd&I~nZ1@D)>UmN6a'
    'rR%g!2Wiu&K8*#-@TFtL+k}v$f})K!mi+-#1oS7`VKPsQuhxS%12rC!l-$sSWkWq#K@F@NLL&aAwM#y`t5LBU@FQ`tIs&5zAoZi<'
    'Jycd^03bF)a5A!a`~?YE@Lz)7wsj+JOGuA#>|J+6L3H6N0O4@pMUG~Fl|tnH?^+<%V&Q00!0B$S9>ded9c-iE-wXIzI*#~OZy1C~'
    'jBjHjC>be_MA)<D1s@TH!LkvT6oYZGIdZ#!!n5dwz|ftNv^N2*Mr~*mkJ(&X1OH@%cb!>A4^*>S6N|Mg%4(eXc#3*f<&>Qn{2=m<'
    'xiG-fa~MZp556^Uyj+m>M1Iots+g3#U1Fh^x!WPZ0}E)kv_-KNMM=4ZBLQ1%K53JCJgF*XK9@9_)fmLndzkt7p^$kTr@sL+4XjD<'
    'TgVg~So-e_jaJgZ^}_sd&YQ^z3iBAi%AtV9s4-VM2`UP_m^?nGHKQ}VF}_Eyu$_swiwQ4a&YnoL1cY^nr<!8jAHlQwxUiy}IQLHh'
    'ZFree@Yc}GU~qsXcy$$v93Bw>G@!06zTuvQ5GtXZ$35n60Zq!ZJ=%m~+%N@uMQ%;RV!r(qFL+kt7vnadMA-u#Pwqx@^=5Sq{h6*I'
    'K669J0kZpvQfG@mPE=YS-%@mlL&__X*y&lk2Fsw?b{A9w-kSf+2MMv0yOU-H+c%vDQ(O~$46j&rpMNx$(7199OdAcK4_q<k002vl'
    '*rc|u?<JuCc2P6He3;vRap3o7efNKY75$P@0|VoU9ezWo3c1b)9{(we@P!Tdir{EA0Zyzx={+Id6IVcSKzgq$LyP!o(G>3Kdb1Ji'
    'O07ex-at)iq#_4oVL$6+5FNvTQ?{TDW{}yFfSD}D`1H|o_j6?(F0n6cE6krXh3uRqs~gw**k+WTZ=UHI@m+edH)0XF{|2WK>U(W3'
    'HYdMo?i;o=z1A$M<K`FJ<l^4k+7qcVJdlw%55dT1{AtNh`D(E+3$b~HGaOTBWGMJ%jpx9MJ!d(I6T(KL{;rW|xJF#o^T`Ey+$sv?'
    'Fclhstd$;rl=!T~Gp!DHOQXGSZieK^qynH83X5~6Ym)EaSk1WZH%c2^=oFbLJi-tJY#8J&be^K+C&I(7?)$)m$L|ff=^ix?@L+F$'
    'QWrcpyr77$(oRs_C{%Jr%cb+)KGrOJQq9>AI|e}<BIcJ6%+kU+N!qozcU6=TbZEu}j~G5WjIQNMGYGgS7l%QIxX72Tx2+BHulX;g'
    'UG2=kA>1_Qf!}Iu_-gS@TBIR?sTLtTo=>8t%WY)|+@+4@p3H>DA)wH>8uWlme|vm#y050?#z%1vVH6xXRl*{|A+a^pvH2mSny==8'
    ';{8@z;kn}o={`}7wPfyAWOP$u3z~fq5!VCd_JDE=3V9yzh6s}TG{ztdUK*Z$eBC*x97ufac2!s@SNQSHVnG27D91a&!c7Z_MUwA;'
    'Pjs5DGLO4>-GTIB$LD#c9*J?T_ne7Uu&HD8Pq`syO^5v4m?N_wgMy&t;Y7k>7<OxR@DXf1E7m`fSO?#mWQ96W%oD6WA05>Fy5fG1'
    '^a&cOQgUK)_js@~0bJ4leS>CM_q-df&nvmIy)qgy)jga8H6dq3!DuDu^;W%_u$LPhv0x%teww&jXv9!Xhx~<N-T*f_Jt)Bn23lJA'
    'p}cR774eYekDA|OjfA1B{KBYX6u~Unlf6sg=yu*aNuFYhe<%B<+tJ3ht?BX6bg^=V@{4&#%IgOl)GKM<UP3j7_ONtQ1nJ&l`~P4m'
    'x44lmO1}Hvkk=66tt4c4Jy?KQde`~WlwirI-&q^21#%sakVQpj(81=?m{;`_0s-j8T81HaZV4+#oH!dd!6-dlDt6TA&EZO2^Vcv5'
    'ki5$BC^f=9C1vd0o$_VHmAJs|)oP5T*qF_a;|D7!R2lcn`1Sq&3fSA&VxU>dG<!|A2x8!2gS?Dya=>g~B^!06u&RFHDtSskRd=rH'
    '6exw)cLv(!a&hmbbD67sQ;&R0?hX(l2%ZUvi$sLZaN2w9Os|<5i<!DXHLdAS7A+9W${P=0V3`2AHmzRhI&NH-j}-85Um-aGDs+%T'
    'kxtsCv5B}Ba^*>o_eJb*AUffoF79^^`qDynhiJTv<9JdOg}BP2w^|mL&hPG_{>UhDaq1EQEV2OP8~uQ$v_h(whCZz_h!H+ws>;PG'
    '!@de=q-w_$t2Z<>%BuoL=u2`kZ5|B-h{_JNbu5V@f5jDe0Q%aAQ1o}X2qe6Ttz#lB)TYF*bX2d;$v$PE%k%;V+FL(8QROi5<XNbo'
    'ZSC}jGT%L_7Q3PYup$+~T9&T<99GO48It@YZN*1Hpc>SWKurNU#y&uEXrzzay~3gjbTiZMZc1=U<os0T@#cZk&LCWwgQ^3dFb3))'
    '^m1#ZYGZJxAtQV!PePcLmmpC7+(SNbG-2l5nc$x>-Nn#O`2;~mL~j2lYq(KlctABS%X*#??AAKZeKHfL5FNhz^v2o|wW`YDpAz55'
    'w$t1Z@VC2RoXxR|IVxSLBjMA=`b2pXXB&cEynbkaZ`a+tR4^ivQlCD)2V3Vy55=dk#ZsA>T}={QG^jJ%#SRMK<fR0R2mZ)eXK~8T'
    'C^2vph)%Xz7ux{0CM?0>ZZ6-KET__Mj|h=liLe&OWg6T;I#tz3$TsR<B9liT<Y*{i&_uKwWNd$5VF@7%=gv0A?f?#CM~zFVa~2Uy'
    '<t~#YcOY7ek0+bf#bR3ZZQjvC)M)*I!>7=^iyxzZc+}}x6L^2GFq&H>%xnmRZ~qK)PEj{L**6zBcsbGanWpiACA-`K7aU`qY|QuV'
    '&pT!45Jd*TC_A~sBLy^`&gnIg_+QDs?H&~OFeU~VV4Xyodb?elq*zHosqs3ZA-Gs77H{^3gf(;Bx&U~C4%z_N0s?J-H8FZ=GI@G6'
    's4N6>xh9x2?nCsNNYM(PHG%t*ajhagjk{<+1*2#U^!jQ~Ue@;>FgAk>-bW)aQE`4a9fO9$V0I^^_)-4X$|8IBEYk@icvZriJ0P_d'
    'B<*c;n0DlG=o*6Qo-#Fog~PSN^(fM!j0}781+)iD;hMUAtA;gE1N1WZY8V9i4CN%{$9=dfFq&qL2jjv2b>HH94MFIjXuk^IOWCfE'
    '=ww@Qmblmej^=2l2P@=q0cAgj`Y4s={st9)YGhY@7i_o$>YiVZ$=%gs?@REn)9t+}aO#XzEP<<>OJtmEG!5+{AvIg?=2E8C+SE7a'
    '-#>gg9ZZrLhC`H_J>U8OoU>1CSlIfSH3!(7IifpL>=d?&b}!gb#?Ry0D7j+J`D8n)F4v9r%RQ5RE)%jgCOnb!13*#xm~R0JCmV>#'
    'YUa#NJAy*bnkQMKx!aV6z@^KnTZ0q@k>A5E^)m7nu>A#R%)0p^^8go=65?Hwr?ctV@UAIiX@N%PdHbk#Tj`3AL9@<lMN7PV<WtR3'
    'J!=mg_(H;x;u1*+-bNNCz5Uf*^D4i~@rNd({@e@`Y0zE6EiS9W$&v|aX_#DRSrC5xS??`1S^PZClBH73NET%2_;PR)3=6=?qIyc<'
    '%LMLK*1gqPdA})>@}6QTZh1H%K|#pV<UZ>xikUj@v|yt&lS)ckyc4-p%`7{wu*6qjNSlgVV=)0QZPwn@W-@#P=p(=@eTEV+6ySxL'
    ';Z55vt8ot#@LW}qKd1zLj)kv-iyk=-*HkM!n@Gh4ene77=vgVKjY#<_g<e{b9*1HL&otM+;Nv&MRMhTsWHDy7J&+HeXAkC&mEF{4'
    'LKU;T3P6J#jX1-q^cO$8DTa{6d%RHmPjg%ynk*TUn^CYc_gls#DdiesZ+22F8O2dk?L>+7>OF<4XqqJW@l^*&Bs@^~#|7!ZYWjjF'
    'E1S6dtyq%EG{V0_IYT9m!dwaRe2O+>+(-_w<|{w5pV+NB<916^jZU{UqVJs`)q)F)q}po!4h^?))2mXs-{ATrS$ayy$>5_>5t|5x'
    '6e~%jY_9p93GLG8ahQ}fjj1!Y`4W5%aPiPobz115w{Ph9WbZO5WDlB|A}_HVdIkaSJeNvMMt5}~ZJoE(J%*y#H<H{iU|i`$C<yYL'
    ';0Y4Ab=k8aKKP(Nst#C7Sf^JGuK<mr<Abubp7DNV6O0=}BJ4qD`^E<Jqp=Jdn*&pEztGp2`wqledj5_l-cBOl3NJ;&46~A;K<4KN'
    '>t_#XE1G)6MA7;UH|aViEHSddDDtD+&ZH`>MTF}`3Y1Nn-AK3IzSL|wKIwUAm)AN4gqfpBA2=X7RtIg37znQUvJSH6*Rj3-#?1qR'
    '7MwFMtbQh~h3L*=cIUNlUnfajY^sjvA+l6!W0dC*oktN(p%OqMY~i5*FGvtHxo<K{2CdZAM=UVS&Qx0diGH;7$VaLVZeqtlKzv&G'
    'F+!KcCBo^9_qk8tX$wUx>OGM6oPUmLlI0;e)e4Nz={b`lzjb-_GnT>b&-CYn%(^89>E;r4bNo6x+c=G$o-JU-eYD6bo{mU~P53V~'
    'Zd4EDKWwCx=uV`dvOGYx27p2GHZQx(H!4I<uc7=RPr5uflcIY!8EN2%8dKn}Jtt?ivfI~g)Mo;EHr?-8A-2N5lyP?!`TS^dFx$<T'
    '!J;UMh616JXAJAFWHef!fUR|O*wdqu5ueoPPbo4|=ywD7G$k@0!2u}4K<!#$;vM$OCl*F-Qt<G#Xcs<mBW1pi!$rf&;PoI$sR(xH'
    'POB3N*6w_9#%MlTyK{(GlW(4F*aN3kPRUAWSuk$sNo%rhD=={0bfv($HXdGro`ZXlHuBHYhv&>~$lN>$ZxlIM2Z=CXV8W+Q-7RfX'
    '$t2y0d?!)LmIT+C#uLa9-g$C}s+rkMUK9!SXSQZ8LQ5&bRQ=RWMzo-qX@)gxFUksii8v$>C`6X77N@V<f@Hn>d#Eif%}~0pnQ}AS'
    '<8arMNR_4i8LE$!8NVsPRykF8;BvWmM@zSyX{;E&NtGCoq7wI?f2hb2>2|(K5o80*SdZoZ<jwG+VQZ<}G)tdl9k5^E?&o*EZe-Cp'
    '(H>w#p_Xb0eP4MWxI;&rH8BC>Aq%10KKHFMBu{#*xS`o&=Ixu*c69K2manElI5+yLaXgA0@tLNS)2dhAq4jQ<#^}NX_u2n1q}%H)'
    'ux*JyMRwdW5R!bv1?G}GXl2~pzK)juV`thdUUwcuf?RxAMm}_FZNg$xQ4J>}1rUd4d1hkY<O55o9sI8hA2Zl!towip+-y;7Wqnv8'
    'T&?FiqbEtk1Ujq0<^a<?FvY}=(upO}@)4i&qqOWd*xfnqpH-wK@jWGnctieD3W4@QA8dhYh3^}@_(dQ6(It_V5lJ>`>vWK)6P6g~'
    '>odgR^w?^JG}Wi>N2A)z*kU*rO)OdT2LufStDL-{=lwg@nY@8y3Y*j0oi8@PV5eg0W>eOIMz@lf=otSdYbbcDcez2p_qzVbmgui_'
    '%4b#E`lm{b(sJ_I)u=8uW`SraQak<U_GQxb+Udmg>S!J<!$Q<Df1W+HvIlOr`H3KZTru4s5nu_v7gqH{-Jz*C{EqN~gV=I=EQ1RN'
    '8rqOq$Jd*rS~H>$o(hSFcWuB4yYb#%ps^>s6Zl#BT{=r1{k*z`t`wb~+0l@Uvb=IG@(J~)IHzT$CAUN5DiM|pv{H&Fe$XME9TYPk'
    'E0QnYhyg$K=;4S*!%jL(NHQ9I4^j?9QiIla(WGUOL2s<y_D>E6`XX95vLF1tz$B7cHTd_duK-3;ig1dmr?l%03`mHic(b9AC8jIf'
    'dusWl46$5IeWa%n*A>bc5lQDT`~3pzZAgQE=O1se7uP*X?iQr39`^b}QcgXUiXJvTD_5!XJR|Fm|C;)D6SYrADwp(?!J)z=5Zd^H'
    'zzsL5R<i5P&=76#S?f&w*-U02Wco%x>bWb$Qg6PA`+n!?%t+jKPrDn_PLz8ZyR*r4hl9fJO4XpqXOiw1;iEPN?N}wYx?Ve7fmUnk'
    'HuxA;=&a$+6tU}L)|zd`4Y{3M)E2pQ2v?5Lj`bMoRBN}B|D<lHeSzAdj94G9&VG>%$QD&o-_(EUeClxX@w(+)mawC&s_z<5$GVR{'
    '9LGNFFh+DF>UgW-Fn<h!{31*KkkF?pS2AbqLd(XA!V8cuz()gO{!b`7C!}>url=`x;u5Ty9hiB*^@y5t`JS?mSq@TDa~O;qyh^C`'
    'kcxj-iJHzro{bBN+jm0nTAl#u({NBOar(6M8oOh1gKJxJGzxA8h-yIv8S^2~nchX;2g_&K>c&BusTI7OfhRg+A;X?*iQ8U`>uM%i'
    '+jO4h>thN#N02g$)n!c=j*|(~`Jm^?&C;eK$7RVyakBK+Abx15P($*9O(Tu+hB8P7ak`7K!2uz<k`d#{r0v?;TYr6x;X_@)b8LrF'
    ')2aFBPpDtrQS`<@l;EjlsbqoACiqR=C@8whmrqqs!KKx_*Nj{VD7QvT?37(Z-0DUv!5P>m91FMb@<$cb&Gd-M6z3RYr}G2Umg`I<'
    'GmnGT%ZSiKRd=lmzv){P>s=3poVlu_AxU%f7kn($J-PoC6Vw=9;QQRm@&*`MbUk(`$~bN3oWzWvLkTrroJ(|9K~YLq`71`~@JqA6'
    '1NqR)HMurdt(Dps`xQ+-Ob1xfBA#PWWR#dSW(rs`Eb*pIv0@eph^OlR=AXd4jBgrF%x1aP%PB5hOgSAGQwv!ICQ(vkKS7FQHz6K&'
    '#k6)wkx?3Z-A~IRmnn5GViS-ilX~~prxfXq!<8ijGy&jF{+~NiqS0AuldE5S7|w{WPJdk%W;T*7=l-{i2{?dIv9_XFb%u_P#~~z}'
    '2qn>=Mkd52M$a$FP3)2*q^2kY*L?RvxeY&r&&Xw7^7}f$Vv=?KoIo53V)VpHWC93j>UuyyUQVzd8Qq7B#uXexLO@*1{f9o7&6xWG'
    'SZ&2^ECp)GjQI*-FRS%7M+>f8m<u5p5e;p5D>-7$gpL8K@eURj_5|FW2mk5+mOUir2(1hFWbW+$!c)5`*__LN^pv;lk>|;m{-RO4'
    'g(d+2ZO?M6Nyq-Jp-dQQ24CbKEb?}udPf?pR(<mp&qGtwglZceB-QOX+Of_iS{EXL#TP>P1xn47F6}Njzr!ndz?9xuEgi4{$FmDR'
    'G{V%59izC1kF>U6&}HPdjIBE{sH6n|R--HGzA&KUhU~A^hXpg?1t`78%q&qo{D3K^sk?cG+qMNL8hqS>?5-P(>FRTtG~zk}G3OLP'
    '{YbcTb|grc0S1e`w}m~tP4*1*KvvD)s%GlFpk_Kl%MWz=sAG(ZOJ_MPLOLgN7+Ax=J2Rq+2f$=b{z+<kkV)53@ZA&NndGW2qKmdJ'
    'S$Cm;VY~NHbY4FQz<8%2DM4g9ZzwG@=SJ)2s_#V?vv&-=PHSm(8Hu*KsQqcFEw5qSM-8lM0%(v6vRbac>*m|SMV7^8XJ>YN2bU%('
    'Z^WQUAUsGE6TfIW&Eo~oLP%S8Z*m`ts?)|PF6?jD^ohyCe-XdpsmSWB<bqW6Hj+I$g30Db&<H5P)ZJ|c%*3&NL1v7%MvxpTS~h#F'
    'lKVIaDI{iAM;+}L?Aj1$hBv{K(xZwUY}=Y@>58PayM|-}4&8fsJT;siTBv;RH!otwz5{Vs%CA62e;a=fE~1dt3m_V#$J$*&m@%L3'
    '_}C=81bCehH8hu3QDj$S=>)jQC{er?f=SxU=}ML(x=yPz*4_~^j1Oic@PXhGuJr?UW)2fe+~?+z0K^-VzYZbE%^?daC-d{_$?8N_'
    'vqGknH61UXEYjeR-|i%f^IL2Tm%B=e0fS?#y0{r$FxApN>KN*uiBZnLE%XIRin)@eDaR=(8HPI31y;y^W;7J$F&)>OOrz_0wx<gF'
    '8XUzJgmH@6x@=&T;>tsV#>3TRg!J*E;O+%1JNpv+HdMh`6mY%oo;U4FKQ0yRJGZaY63{H!34Yr(-@9niS)IdZAUTR_NG7W?h)I3&'
    'J5bdU*b_(gO%WJ1KPqYnmz9;gj_Agjjgm@?Sh$oo{v1~XW+54SDY?V63j2`2M4&a!C+s8cJ`d#MrE*L7c5(YXXVzbe1b^k6>jyNC'
    'HqktEK->Vc0_VZ|f$MR7)Kue`Z8)prgur<Y%xcIAEh)9OX9H<fE;KBe*`#qaZ`{h+(u2PuLCYs~=}5o-#A+)t#_~KXnue(5h3ElW'
    'k$vE1E27hJ;HTzmZq46=PeB2C9X63IRuOs{16|Z<_2CA)dDTye^k%qq%>9<Z_^<Fr-Qc+!lWv74gY*Qw4U|wZ)ZYT0$LBJyc#GW<'
    '`HccbaENJINeYG%+_m91-1+D;BjOUkXcq{0AVi8q`6u6#Yo0Y=se$+uuZW{;<K+lDi`X<4w4l!Qz$WfWZRzI61oEnjxkhW2k2}#{'
    '+N`m?4SruiB-Ab{1wwk^;Byk^rCjxX8%PJN_<hW}i;i*x4As;#g;%%Jh9D@_Y-xr3DAF)7XK6VVRLxz=U#HkRQB6X1-$mm_|BsnU'
    'PX7bE{+eBk`p#;2*3E-MH0vIiTHQ~nVj)aUlb6b5x_2g4;ZFR%0Mzp#6iJGsWO{Uu>6*jOL+W+~mP`ThS?k6#>|8QH!mix4u*H66'
    'B4f#_Ja6qdl}>i-PPB$ip$&cvq{(S~P1zEJZ+Mp$PDkp5O>*+>!Ox$-y<hFCpb%wr`2%82`x?KALSpk_6Uh}TG!t6IaoZb_Sx}7#'
    '+zuoOUhB_*OiqW0eQMg~`HcUUWTR5ekpXR1`cn}(W5E+Ltpp=4WJlafIxjM$Xiz9ywz!f=cYyX^6)Q74<udAXHARiF;@@m!k;i0$'
    'gj#iL)DnjX%Nzb+?q0J|`w`Y}YL9^tb5=)fHEa%7J(qiIVOi=Mv{o(Ivg{qOZ%W1a=Uy`4ZJXi>KkNZpL3HblCz?02Zb;5p?34L7'
    'pXINHOwA5JTEJ=F;97PUt2eX;!S8>8bple;)$OQ;^>+yo61nC??!3y&j7R$?<sC#LGm&?aRqNS(pKP3xr{$S{v-0a{N7O#lBn^%e'
    's>d!F&ciK!ny+5=Tin;~eVf-7P|-S&l2+3^mTzrxzk^jHa_(@=G@BfnJdUZF_%enchK#?qLdaWVxa6#CG88=<Siqq+a-f%tGK*|t'
    '-<AYx2q+GbvmMSD9vp?*tEid|`@@%oxEswySVdLQ^I|d~jXP8T6k%E%glO+dq1CXxVsus{XFMDJy`CkagaXvmJ}@h#XkpEIID;@!'
    'ccFZ1{N>9ly($psgO<h8Ih?HmvzT~0E*#bGQaOXuA&k#eCk^&!kGfn;9=sD}Ac4CoFh}NU?7=Snq5~`PNwpNVftVSyR9A1_vY$br'
    '+iDzw2tn`3`iCMFKb#@?C&deTi}S6hud+dLlP1%-bV*Na5;#8BT}kO&`=`AzFvLBj46VHGB&@GA>TZ<-Cc{y4_hYPE)KW#s9~VoF'
    '4TA~6Rp@niVCP{GU5%)}!(2(lP_tBt@}buLwKetaVy1Zzx9raT5bg-rSpbE4z`lb`R?nT*bvvJS9J$P<z@D`y(=d*`*x<||T~Ct&'
    '`AmPpcPpPFA|V;ZcsK16NUEg%Cj2zQrsQVHteQ-<5y-*v>mSD)egN?L>XaiUY<nrJwJcW2q;kbQpxpjRPXxIB**u-U?C=7w?(@iA'
    't{IOE|5}iMNh7xi!b39m7T$8P*Nf`26fc38P{9*}$CB*@1}vtbtuf{PrIK-&`;6Mo@(<tE)V*f@lI<)%ti%_yO!<o}Co;Ku3GcRa'
    'A;VPcvd(B)_6s*xbR|d%0P@l=P#Aj*<0)|*_G1uDnGH*QSKPSX9EGYTpy7KO7(M6Vj(-<S-F7x=olvrq638e7n?FVvGA|u>QFAQ~'
    'X)&eEg-Wz<&P_}<O{i5@hm=vDms`R;HEc%1IWNi)&zr!zZfA>L_6Sk0MUYGZ0x~9%lJC4(vCW9-0JH9-mfRK3M(dt8i|3q=ZbS?7'
    'r_$KdD??39LW?*dTQ>gTn$ZSJ03cD=PolV$Ha<`!Ygq+e9r)TdThniC*Zvz!aN61v=Q5v&0OraO7^T-TGP}a1AStn$SY&fcfSC{&'
    'pQ<!ngg@BF1hTgssftTToX+H3f?l;~q<e*!Xf=5@)arHdYI*MusKq>NkT8QlCgVc5sbivxEh&hExNI@EsYOCCRGf%a>8|x}0#liR'
    'LTQ|#X!PD7i8^d9XE2%S;nsZ9ujqO!w5(`PFSs<h>E{i@yk$bu?pG1w&FvNNnt|}Zq{QF0V{5U6L>#E-zbiRV$w9^jK1k$;HIG8C'
    '%BU%ofy@*@YA%K(4DPS`MAyEe43Qw;Z!wa1n+wAVuhM{EL~Ky;{>ZX2p{S4`TK7x!3rpkT7ne``z0?>jOB68VuCj6W`v`As(Je?|'
    'Ja@F3Om*&RFN{RjKW98?yl<(|XSa~$+DH(=1rTO>+Rb#%o=wW8gUQ&GT(f#cdO0oF-`7%Fzd$P}|Hyq+NvF4y{JH2$F*(p<rzKKf'
    'Z_Rsc)%&I6KqO*Kt}T8SV-At~n&jeObFVW*XzI7|2w-Skzwp1Yt!Ya<1r{FIEU0>21lGP+zx*N<S%^#}Jh>kezY0bnsKu|mO9M;1'
    'W^Kmn4L-2@r0TDw<hFz`JwXlsbb00hhJZSq&u3oZx9w$3T|A%<J$9zAl$L^7$TtQ$uUn8FkiI#me?ZHv`1RPRERuK76(tNF7@AQZ'
    '3R@t94_^H_CTi%dqc9GwFDr)IG)tzn=3Mrq(G%h!{1dbGxO-oQt5rcW=@hYp>^OmGsrZrxF?RFpuK;|lWm{;%xT7_Rc&b&&%!I2S'
    'zJLoNxf&`}N|9B)jPk7kaI?qLd#XXUB``R&G)R#QNr(TVMlsg({B0M74Lb+$+<TZMN+y{kMy%>OslA}gLCz^3&4Uk64hJyo6^y}G'
    '26edpM4Q3hR9d8So~zY-T%kD8L@hDm2_Bv^x0gI3LE;@!{nlLIMy=*FjBI{Tbq}qaT85YU<Hxz^8a1Qv2a~&d2y|c1<C}tHf)Gaf'
    'Y7CzYk@B$XCQ9eyh-JT1L3w}@jlf<C&fg7ADZBy4Uu(G{dsLCubGufZlnN5_M~y=Rv#CH2Zf;Rg$nT&jZI#vCa#&GK$%yzga$ZR|'
    'NQe{rM1Ec}JK>rw6u`UkG>ExX)IFvP`JN1ZT%IHhKt)wdEL3bG7VM<3Na{0pg(DOW@e4(`$*d^uvKKM`%ZAcjLr6o+BNw&Sd)x<w'
    'A+hEjB|iurU;r20kY8XpWLcfywK=3oBxCSYhTpNVz7WLXiNVG0Vhq1p#dA$5+cZz4N+S_$u{6lzln;I9)wV;O^~2M#Twi*wiTj_9'
    'n;7Lc6B$2&l8XS>X|CAUd9Z@GK8f}4-dGP8$L~#`f+pyu+OJEDiA5NkYB)}IQ~)Cca?GE*@R-4O#~}bd@sv9Q$$O!QQ(T#hOc5+D'
    'l+?J?5hq@?u@e6bSfZ5@Tz|NV&Zd9gyk;5``};>H5y8sCiL3aXOkzId^RyH$@_Q{6m)7MOy0ec=HgY=vUf=X8tYONTM1AbZKRsMV'
    'j<-zYue>1*ZeF2P<bFO58_Enn&58$Hdg9NgI~K4AiI*0xp)(w4Um$KfU$rV)Bb^)ixuFPOmiQeS{hx6M=HL9=@)=uBJt+@f4&9-*'
    'C`_HyB%As^7mEfEDH%EhvlyBNrjNbnqyKYtyj82XwZ-EeISjghmPvO+uwbdJY2e#x?S&3|kqb+JQn$Jlq8_bmF7~#=DNig7KC$wa'
    'c;MFKAQ!?DJmx@vzya~K+_rsl7K{8{Mw%ZIpg3W<3}$awJ4qZ6n+6^nm40Rqmkk~zj!|_ChBt%C*&TWnI=UFoCPPw5CE|eQ7s$U0'
    'y6`fS6VJq1hprC~SzFi7|K21xWegWdURFWdW0;e0h;t0ZbWVa}UgF(gp}70%mrb&B$D8M$c(jND8zWf8ddexh?5d#3<BlWwS|M7N'
    'l|-R`1Oe6Qqcd@V$r!Wn5ptqW<szy<xrtHWw?wT&Yzb&cz<j^U3Zba;HH(+uIQowSC{Fp=gv?gL*9x!FHVHc-C2nhuElHceb9HA`'
    'u=%fcEfuoZJRE2oI!>A}ce$qNK@--%Q-Qtdh$5=49ASI;jRCO*A9yjHu<nB7ht7s8wQ)a;>!xGV>&$zt0;MbCY&OUxnljzLwmJ&x'
    '5f&$)_Qq`EL>Y(LPT3(<$6NOe!B43#N=$zb#wf_X`f6mCuuD&ln^-PZ7_mTFVkRb6_E0-b%qWj~-uC-|h5bR-TD%lezJDjFES(&W'
    '4R1aVe)s29UZ1%Tr%%##i9BA0Y=J!|d!{fsuad!T&QK!OEM0yZLAe-buNmS+l$w>u`i2oX0Ne>qTYlENw3rNUI|%xmV}harPhCPb'
    '?-OE3N6ypK@+Lde=?ky2&Dj5mtpj$_8^$rbf?<|#cSM`Xqi-UPsDu44KdFL+ORM?1u#fWUFsQ`2Snci2<Ku?MYIR~LGfrA>HkZ!1'
    '+cDna+8m&|<NZsbrUMRS<S#yfg>0Gb<K)}#oe=dszOpx4cWy16izQR1p||OKdQgr>P-)$c4|0*l<Ve46BjoDGPnu+;y@@qvj99lR'
    'WPWa#{kXxt`NaBg5Cw(^@BLRW!~p}w>XCEyiy|P-v6OG+W;(9(gxpTy>Xx|J4N{<Ztow2O?r}Et(r5(BPPS-^Eh=v_03Kv@y4@-I'
    'EpEpQJEsB(b?ODh5fP9#iHSz^7f_##2ucDPV`Xes@#r7i=(l>S{-erHkhM7&<4TH~tkMd&gR?xkoc^~rwurjjvlqTp85@0VTo0;C'
    'S*OKHqsV!;u{Wn*LfYsdPI!iQEFCrN`&0ud=Zp{P{+`8Y)!Ih#i8)GZBXAqjV3pH^Q)9K86i9RSAsXuyZ{il5r3Y9n^^HWGhVO0F'
    'yw$M%pWk<;MH_o4LOx5sJdMWa=m}|D)lwI|f(kaU6B(=kx(L}N65MYQNA---eNZVl1w~y<cW%TN!m!U2*vu2xE-S310ST7qgASUe'
    'mrnT_O9N$I%T<`cN+ZlQRfhL>$+8=2sG$!9+xUdK_qh7c6_pThh`(Yz$V_NgAA^)VB$Xa5YIp;lG*W&zfz79=zzd*5lWdP<R*m9k'
    'XjD*VXS-6RLs2m~F5Gm`SieNPlW7gZMxH`XZay|S`}i8G8dSSc;ee(?$Bga$lr5bVM<crFw^-5^(|RZ<6Exr8Upl>nZ?<PUz)exg'
    'P%sH7_M^P5x0yez3=SCv2YyR?sL-r;%xB2kTMYab_jKP|dZ=D5l`P~J$|h33*>KwNCk*nZpw>zK#Z>?ptnhRU6GWfvASD#g9PyDv'
    '+rcH9*CEg~=<u>6cAuUmF3p$Vpb}6?xQ!dlhG&`|t2?HPeDS*PffVVqy($1=XN-=xtjZ>f>bQ>t4^!?nJzcVO0lw~a3t~<bz^G91'
    'TF%XT0qs3NywIxa;)iJnmMX9n9EHpGuXO4?+G;5Sn5ybC!|vu{<vj_20r(8BLmxGjH*Rwo#t#BlgJe!{T^Z>oL;Oayd{b|0XE|-W'
    '1;lOWMv-hn7_{m9%rv}<>dg_x+QAo6!44+4jR7)X45YwqXpCqAx>=#M9sz(Jqe%S)ffBi8n+5y`_VX%R$Iv}aH*iZ!vS24#qgQVF'
    '<X^6+F-Nj~qRW$cZ_+j{1C=7tm`^`fP56VNPZuTVDT~al+r%M7^GDeWU~O!s=Xl=V5MK8qSU|^MDfzMSK~cFYU>UA3vpaYP5r!6-'
    'UKkdYri<<2KaWtP4!orl%ZXXcNbNppr>MPsX)Y_KBZB(;vA{8|Air&rZD||I4N7S#j}2vSklaAIU#fcpCdzg+RJ7({tcqba$l{-}'
    '>o7qBYXC}2!hB~Sh_53Y_ST(WJ8GR*<~k?}U$^<dI@P+8>@2P2yhWKvC9L=ag*KWt=^dkteMAwFVpJy-?k0={D6+z+JDZr$BbepR'
    'DXs6Df}o{0mxnFXupctdE<4<OFQ|_S@a~r@Gp{FbsXoVpm8EcbjlJbG3m$#fWG1;WBjofVRq+`glWV>#=l&45H{zqxGa2^h?|ziF'
    'bY1@_cK-g6{)9MmFPJEC&N(c?H)*Y^G6U(8MvI{pA=(h}e#{??c!Lot?Y8~amk^KlEVD>1lOw|TMe6J=6|eWAWJQ4*5ye}Hc$<VU'
    'A40kRh@v##-QhyikGH{1SE3CVtZgC3XHq|Eb*U;oB0(>IzSR7If`Qf*l9e<s&1GF3npKXPbbf(={wdhMfZ^ci{`fxDnT`@cgW^)#'
    'cqp@8HALKNc($<G1<k^nB>aaT6{8^jC4^lsS(+ujL8@uI=;-Qfse^GOvJr(K0At3gXbQ!iL96ZR>1)usf;+QwhucnLwd8!#Y!fhm'
    '$qErR@r=Oq`RjU}P<di)pmKNu1WKE^;v^FPOFcTPYv%d5k+C28$$y@D84vPnjIL-@g?y*D-w&Nv{Gcl*6hr|5=vQNz6N4v~X%gmh'
    'skgDX47&rmLx^JLR=|giBS@&X7#^DSUV`Qk&gA~AFJMAISK893C790}t+cvRW$8cNp+%g=1PkJHxOIOQK`}<v--C}<=@0Wl;Yt)N'
    '!fEp}UfVg0hDs`(-as)kh@r0o<nXXHNujsKQ$v6E?-5-93ZEJf4Nsc6G(-D|$?e3`tlMnFYZpWB$0=i3yE*dWLZc|-|Ev;ZSZ^mz'
    'bsrycv4e$2frcDWItKbEL`s02{C*|m?dKs}77uxs!?1umsn5*pk0Z}61SGlCTUP%wKhq`5WkPp;&Ez0zD_md}s<Vom-QnMGCGw7s'
    'phYNhok(UWf7tAP6Xa^bw~NWTo6A+KBvUnYc*Aa^LTMLodAK<Qva65@vH#jy>#yAYxi;ddC*%l7NRAAf(TFPN8G*~9vDY6o1LVJi'
    '<bp(giu8w3N9Nv4i5vxI5=@*~b`pfh%Ey6B>Ywpy(##8UV-fb9b7{Ymp8(gkGBzp1&uG1K>2hBzx5*`izudETI5_^PM1~V|9+RtE'
    '2nA=F(BY(_WHZ%Z%Vx=Q!kM}iIk&wDGCq>tQ$24%-*><t6#Eku-7p)9Wz0ZAI$)h<rmK*SPnBHJ6^lwCSr1Dk=W;--VupV>8wNNe'
    '8=@7j<%(1bX0{Ez?=Ov0TYnCpv5pOhh+ar}tokE^x`v3c-9c@b{B;r0MG<$#UjD+wiBYBcrz_P5Rv8(G6y1Yp#F!!gaJ{lp@?&D1'
    'ZePlBvZKqaSJ8-&tFg9R-l{#Wfex9Dmzqk?p_vTa!?3lhC;lp^x;5iL_01!!$UoOXj-(YBzM9&;OoI6p)TQDDT!%NBBG(z(J@-3P'
    '3i2H7s|F|Y(WScb(@KrWp1Bv{r!D@lET#P(NDOKau!pS=12FE!B{Vkb>?v3Cr&bYH^T&bS%>Wz6cu12R2kP@x7;_3II`~Z+=VPh6'
    'PvB81GBAOkZ)XnTiuu}jmij%6u2`QV>hAXC-5vC%#cq{n=q|q{{(L$?C3e4JUZ*J2Bnm$WZ#F)ob;^0OE1toRv<OVL;HC#d&>Y%s'
    'QX#ev%wT%&V+7%?j*$-DUBRXJZk?>(0WU?x4)dU#n1Q#?RoiDekq`4ssU~2J+B}_f;s(IgnLy(i%nL(yWh^P<!k+&QmeHCsh?J#y'
    '^tLd`tjY8J7QqB0g8><iV=V7dI|Bc<dVLw&*z70>gC*Ey&W}ru&f77gjm`U+*am~7pFAlBxftkw{&`KDMLc)YgMXDjJ9k5SoLOs@'
    'mJQY!HEK<w!`q_2*TXh^-)5Zq?=FS#+Z<TUjZvT5WH%fLO!^fs<{R2<!djt3joSk87Ar1;68i+E*EmASny19xgfX5S0!Z(7_+LlE'
    'pL^xELCz9;U~C=UvyoZ1kf9!&F6A93{MX~X8Rz}six1-_kt(fNIQkRxg?#I3ts5yJrvImSAe6xO7GhJjTqw-hS=m<tkH2K$cGI0`'
    'n(%0hEHDL}m`Ec67MnvoBO=Bqi(EpSHNY6mXMF9a!YONMNw{BcF}?=K?PENuyh3CIdrsl%dDv8^%!`F0>@kghkc|aFiEsSguj&<L'
    'E{^-Mj?w-rLNwPvTTnPiePpaH$SrvLLc}Ml>g`#+FMx4Ft7b&Qk+EDfh3B|LTSNab?Q|TvW`4UU5%+x(hw~rLRAsa378hz{{uNw@'
    ')w@*>;ax`dHEau@F!$)J;EP9TYx%8ADCKS`MB(iw4=85u>vz%t4e~9Y0cw>dNXX-obBnfB^DKEM8!1;N*({3o(c~6{77}L$1bO_y'
    'fAcgoXDlW{O~@t1h!jS{Z)g|%?Gl@6Ox(|_a4S;c{02;;cP4YgYs|IQed4l_G#xYGv#-i1j1lX>l^epmpK`~oBV`Cnc^c1fh_l>L'
    'r+#5QSWSK}ua;;E7gKg;@ZV;yk0;UUUl6{@VX3t%{ca3%Q*f$$0v~1EV!YDY<R=j<9FT?bWKA*tY;@acaQTK14p`jEjwll=8dB>2'
    '$?qAhM1F?39aUsBgbb;{><2}OD%i;_uOIep+c|W{OQMH$)h(8J^(5`b3KN+(vFy?`r7LPQedhZ?|6>3-TIhm$RvZSI%7M#Gua#1S'
    '4#An&HsOoebyaC>i}LpTUSYAp2M#*a$5L1tZLRUjo@rRFpC$g_>#0EYTK|qQwXg!tAgcdzJ;s32WGQoI^s#&Mu1zkPGu{KQ04P%V'
    'nq#{|K8uRwNa_tY{mi{2<kVW}0+n~vSxXX?wJ2WSgcKr}_c}++dT;|T=6$=irMTZ7N6k*f;Z{k>8hB!x|Bf(|p>av>(<`=L5E3IQ'
    '66S8^(wP7s`|UiSX&;Lz=0M*GGLQzkg4UBdMIOKUSVp~0clhGN*l8Vll+ifW(IU~lzR><VyRi{hv}~3yb1mNnXdUNu0pPqMj;(*`'
    'TG?ZJ26`(ytNRBQ<fc;L6RGfGHMlMyBAFvKcTzU8%hedL^Kr~wyt<}%!b9eE-{xQ1rYsz9VRfhyHav6G(m=p-hcUw$;{mxY2tYu#'
    'IS1a|Kj)w)b3H(0<m$uXlt&ELZ|vdt=1>Z$xc)G?xYz*EOY+-rU!G{FqYb_Dq~=Fub-o3ag`|jh+&kuU>gLU-nFTybAqcs5y{^Ab'
    'J%yRsq5`Unn~cz+`Rpp|;O2(hOLQ3ACj<Wki%MYbz#b^tI0yVir-DWOY2QGUYKFB#U{(eJ!MCA<M6DKy#i{<KNW?0pz)&kCP)NJj'
    '$81n*8!?*7gJ&4HrgW)GPoghk>N6K2wOUvr_+Hlef+Yy)K{Z-vxei3Y$t-$Fq5v5Iw1H`!1=qZ29ci^Gn!eV{K?!m-yPc$iB{xoN'
    'kZY#Udv9Fpw%4XRAJl#xeQnE04*BX!@UNXCIJhd^;(?^~3UeU|rs>$O$vzGTTO=exCeJGN?F^?C1ltBJC5g+;70WeTvvN2Z@FLpW'
    '69w<E{zXQZk(2=xCc!&fuWWC>NmYr7sr-~^Oit!vWF-rj@8LFLK9B^{UxjBRsAFi+Y08y-5={24MU!kzem6T?qvl*xy=`VvL@_=?'
    '$rsQQb~32y-;f5;qmqv}64vIs2nFgDUeuF+h}V%L)1o+vAc>dBN5eQXMyVb7&1l)a0B8rDq5e6Dx)hN#hW0XVQ9I-7Lf)eSncESg'
    'WP5YS28TXtO%$LF_b)!~g*3M`<rHe}&LKf(rCr(c`M^$6=9Fn|S^3^0bQN^jK8TMUZ>(pKSj7#)RZ?OxF8uQx8UE-#=wt35C}ppl'
    'cnj!Pc5=@+!50%=_AHMnZF!fD46YY2E!j_u8Wy=-G&(Y9N`%SsY$qK%;b_N%&U8GNJY6c+L%@@y^&R|yPXuVy(3Rjf2xh3=(|=~2'
    'iv@%yxuY5{n>98iie7=0@U1T^w(CEz_oC0lKMN7OQaX)t(k|e1!9<#OsZ&VF48dx90B0^Tex^$cpOl_|P{iCybMQR4^eCeM!TKx8'
    'K<_yHv6GiYnf};1Z6S_I<QmL!gLY@IwU1Nexp&06dyWzc-R*yLr}#)CM2f<b-7&)UHVYTov#3gYFySyS`aba=u`In&mmL&zDhJ<)'
    'Xyd5Lfe<oDuUw4GQB;G;JTawwZ13XKUWC+PMMInnos^uZ18hL2$1Enae+WX3TLr{~Dgl;n&P5t1Xvgei=pl=#Y@dAUb_9Jwi9GIe'
    ';MkE1Q&ttewenmR%bW7t4_uP1Qh@tdk|?_(SQXQgQ&zC1x%4bejNO`|6pNJQ2cVNcFQ0@Dox&)~YwXs2rHQLE+Q#xBtEocaXj07*'
    'q+(wjz%Pi4Ni3&}=q~P!oopkTejTR^ZwLh)GU)J~!xVlYs?M*Vjs{;zxh6#&c4C!;`bO9@xw%|#--LNqwy;HxMpnIru$4H4kX+gg'
    'jEGQ#|BT4;bT^_K6^BDHk@p-`yBs=W(dT_qI2x9$!t5ASVo=ksUZl#iM6g#Mk`|^tiUgzN2+B%s=gUqx$*aVhb_Vj6A6VHkybZ4n'
    '#6#QJx?hoVoYi={$m~HwYc|mD4Hy;)_GF(^PZR3B9$>pNAbeFor$g|e9~q+)Qd?gRdV#VbnSFQxdla#yK9Gb>#yb9p7H2kw<&^_?'
    'PZlk>)}EFnJ1JZo+VerzgnDN5txm|zKWyXI<?73wJZPVmo8dxYbF-DsD}&x_<TxWtNzn+q%4-K|I{^+bW}0j*)Wxngd|Z!MBc_#3'
    '7}+F*u)Xe;Q|fic&y89kRG>s>8iN+M#n-L*T#!xzqeX$aE}KZED#`se@o5}HpxjUo&Wm3*5JxAr&&~|oy_NKM!f088eaM#Jx_~eV'
    ')=2X89<KDQEg6hQr1KhM&=U9X3~11%UY?2f;6f)9iQXqzL-aO3cok)OgO(u1t^U4swhP~`Veo2|K=l917mS7ez<*;;_K+tawT`uN'
    '%by}W=2z#m&C?VOr6cBi83)d+ihhZwv&e!~|4rB*TBmy0AoWrm0Z4DQz(b0)EzevHdmqnq2L;XnM2wla8Il~ouw1V?C`=*Ms(N1G'
    'FNE@EiR^=SOyQKH(@xiUGBZbz-fip~nSGQDU-~mCvB+7JZhm>XR1?!w(WbOT0ki$fZ`zD*F>Ma}LGhPh@GCh=-yhx*K<x4?WUoza'
    'sbg$_icI*akqfu-&n`$vvDpI0cY}Itt~)9r{xTL#1Sv@<?QU?4i9;<+LHQe!61_0Y?H-LF`(d(dXKIZexUd2xJlGQ~cnI-jZh4fE'
    'Wz+ve)bWN>GeAG01lmu;!_V|UY~9FZ<-wGXnKr{ZoGq{|*Lb)4N^>n3&8K8U?IkR-8Eg^;xu}bfKJ~kKJT_EKscT{B|6<J?gpo8I'
    'Nn?T#p{^l}(a5w86UMZn;10up$UXxZS^l6hnA(^f6OdfS(nZ07nzSxwR6wAm!^S>;^{Fpa0T82Lje1Q;=jsk9$DH7JlAt%YNh7+#'
    'YQY#@g$U=K5*aYl@>P5!DmRT)d~!0v-4#;JP+H=Mq*4kYhmELAdL<~KOMG-hIhZ=8Zj7p)0uX&b>uCuUR3_OyW{EF?P&YKezuyIW'
    '6U+uY)47Ns&zzuaQ$Y?a^^}`6XF@?tt6#VIM1k^TWsZxG=oaQ*<~;s}CCGc2$(zDij~XP1ZFZ^_-(M9jHyFv#{SJmhc1$yW1+>v}'
    'cz;EWK0$diV<fn3^OqN~j<8OXCC#z_`iIg&AuwvwDzltZL+)rUfVQEgegy5e{D>OcQtw7EFMlOSrJKG;vlD#8Ha1VRf&<S#BJ+#7'
    '@7SPxwHQ8x)WMA{nUiWg%d@zGm2Crz(wc8}I}LrpPz6Ub;Ly<snhyKN74_aSq{PYvZMDa<(8-}jyzIRkuPLkT$D9=T>{x;ad!eDm'
    'wts1jQ<%d^<TEZCYOAT(c9H%C&ln{7g+W5t3!>D(@0QYs@t76A>$K;)o9yd97vF@(E9%;nBrM1{y)<NLo4|FY1+>u&S)co<@)^E8'
    '5Y|Oub@})JLK0;jeDFRP=L6Rs1k^a4OVDfrCYAwilk^rHwmHOgM!uiIpqkjruwEjh9EM6s5e{EvMTrQ!d~^9F7AAH2+m{K`z>Y}T'
    ';l5~f-3o+MbI<Trey}6X@q4mzs$uVzLUJ7IYdSd!Swb{~5~d&Q&~|WUXAI3RzZaJ5a0X40oS0|4MmKr8(rMGQwqB^){!Nz~LP`tB'
    'ZS7DK9mx%yD$%xCEE3O-2oXL;G8+icJ9A&$66V9CJhdA5%my5SCuBlj@5yHRY^e^ig4KY9eSbkl;VC^3bm~;9i-E@{fc!DZqednL'
    '^Jj6MMa~rj55Fy8bGg3M$1+3~t=lrR*F`g!8RQ+&2s#aVzD;0Wq;Gf~Cnl^-b(p@atV)p<{vvedcI#7Ac!BN=#}9A@TT;#2@k81J'
    '@#`pBs!u7M4<^Ej>NJn4Y&f;by6zCO^4D@>zeRDRltBOZ90Ft1*mXv6eo1s2M^u}$v6hWXh-PC^8Xh=Fqv%LJB_vyWQx4ek`XGMk'
    'Smx-eZTkg9kPn@Rj=e0T@;%$GY?3ZOC1L)2NXn_Zl9;*mf?0QoJzcFUhheax;E0HPE5E|d$(!zg)hYbrK?%Pk`<bQ--{P6+Z8jAf'
    'l0)b~rn9~2F*LC4PlJQNT$TsNHTec0@64mWxV@j?6p38#*Gm8bMSy~!agh9h@v<Zxbd!OE2t<LpVIo%J!E~c#TigalO&ffT<+M)f'
    '++gj$VTVIh2aA_JY@Wi;b6!a52t{bL6r1@8<lE=J*d{mUt*a3Z&z5_v)02R#%rv&SE=1$b`I<}9*-|xClnXkA9PIQKzO`a!K=*yY'
    'gNT8=Td1WY%Wc=C6qL8n(l{Av<oRTZg)oW?%-Hd!ONUj1gOB#WW6gg82S?j+?}US!v}p1mS~(iQ-_Nki^FfwkB-P77w$f-~dpzUF'
    'qdL5OC?29ze~7A^9}foi-<VU$b6!DQiY)qwMbkes!7GoRcrggS!7c1ZgAb7}gFCE67(oqW7h!u!mrtl##_%4sGf+wXhCw#kCLzSM'
    'H3K%i8nFCWXhY%?)gA}I-}aTp`><`cX3fLz8FL?)(HlV@thIrmwc<o(I26pI-0k4^KG00p0Wbq^o@E7wYAhyd)l0=1nOvq!0>tS*'
    'aZI8WfUbv=tQzn@w2-zcK)|K5FdS1GA&>pn4i|ysF7-)vV-V6Qu-}~Vd0=Yv4!yTx$yxAoGp9E;ojZcRO^mzi!<lHiUZ^f`6OUWw'
    'q_I5~r!_9Xy)nW0QJn+V29nLU;f-`UM#JRZd2DOqZy^h<Y1C)y`?Y0$q2Bq!2(OBq@oZ%O=qgJTG6cS|IEH#j+!qKy31~ia<NHTc'
    '8G0`*K1~`jy9x#p(u}OUp4de2;5=$^`?u~PzW6u_Vlly9PcA{svGfwOMO=a<G)Fc|4YG)6hl2XehBt|};u|GQu7mCEk&uu`bT42l'
    'EUAW)|6S$Uo=YjI>cx6}meAzW?J@`^V0jBnB7im15eoqR`;88`pGO^)<nNIu+FB1sBcLn`NjZcDyvUljf~s8zsaRZegy6qep~d(6'
    'YR<!+$gKKrtaxXfW&e?y%rI%Mez@ObdpQig0J(brZYpQ?HpG>2-lTsc+$gjU8S8>GIuEg-Nn{oAHuNHY@!vBf`kM<3*ER<u`KFX5'
    'Ee^fwyWO*2yn%?G`<3Ll$rn?D{1#EECe9km1d+6q$39wU_*P~*o0G2Fd1c^T{B54pdUX#T0%n6}g0uq?;{-6H7S(+O$xSXaP*(B)'
    '8>M%-^||>p%GDRJD+LT-L6@anXqg16?7559UH|IXk!JfE*eWR#W3N1h=;+7X*QRcA0a#iVkPp0=&PDF$!Q$#10|oRdQyI38s)PwU'
    '48p0f5ufgx-r6bL_a_xUD{Peor-CZ`-iT|g4m2lW-9-DZwXl5%rZ`XPBjNzoGnjLNhWYB&r}eh#Q6d8Xj@WaEeDY(+h4pJlnO*iF'
    'qdPQFNf$WZuKwetSQ3+jlYOHOt^d^aF+Wh$4J1*Xo3@JPe>f{X*e7iK-DHh^zM(QU)ijA!Dg+!XVJesS0>i^k4@T16r(5k>Wj#vh'
    'i?7;9Z&}vzsAvc_#w1Q>3Vj_k4+F^hFKO8C-Gxw&@q0Ncb%K=?aKdv~bXGZH?|R6^IZHP2dIo*rcT9FT4~A0boVqKNC$Llcjjo4O'
    '+W`%K+j^f_6gvB3_$kh&)|%v84w(b1(8et%p0M+o8@qTDX97%5jF;4Ap+m0sc@?Itq}0`saQP!QL81o&cyX<?yi{MMZqL$|&lcK7'
    'n75af2o@)GZwI%ijJJ0joubz==A3RttL_8R><>j{Y9X674=Le(14n?2ui)<jcC2C^M@;F|F|dIlZ|=2_el{38Bw6cp-{wAq0+EEZ'
    '8Nvx!>J|pcDdhR>^7vmv4Di6Jem_9^%F+?yznIXf5YRA*T$W*;X4WHbS~Do8Zn{eySGsm>9HIfvOdACPB@B!36I}ci(s8IX9=0#_'
    ')Ek8RgsRv#!M|Lqp+6W+<=EeD`kuD^@>XD^bJP4yFDRt!#=`^sZ`B}pV^?Sg0>*|^k593;n1!^)QZ%%>s3twTY?Np8q64*8qA?Wq'
    'q7-TZ0s4TO%d53NGoXAIhS`qXsbXvY3FSzB?B$1I#BFZj!`hNz1ch-@%dx|xtJcwCFnNx=P20!!1V-E|VFy$Sjtw;K?mejyKQ=WB'
    '^j`HDm+Y~rp`N;hSW^qdt1lI5F~+56pN4w~^o4CILAATrf}R^dg4na?|FpmhGt0gQD!_Sv-hTmYc*s+BFTYUYxBu#O1DF38borD*'
    'xLD;NgRDq<zG};|l`PU%D}1}Om-%eS$oHNm##bm<OI`zd!)Xshu?8L{-;MzUAG|<WnzYWOT>Cw%;C0)t80YHA;OA!mF<c1N%1F53'
    'R#g_+eXtZ(4IcS>DhH*e^S6-QPu@7S*7%c+gsgjur_igqa1qo_b?3B)&?qc9cnEcy*BGtD-a+XE_tvVbZh7WaJyfsJ!KEY4=lJ?-'
    'F)R?wV9uo3zh3)Gcn={X-Vn_GzckfQ;W`Wrf!8$gz6i}8?evrdy^+{#IW6+;Hxt07>jyfCDV@t|pripErY?8+bNxW>qbU#GFUD17'
    'oo!3CgV5;@0He~5caEgHj%7$yJGcCSDy$lqHE=^+h$Oqu)oLcM(!kA0Sr6idxIGhs2MKj3kU&CKyx*;B5pK#d=WW8yWYl{e@9b~S'
    'FA{vzWaZspM<aot?NMop+M9{f#cDhf0>0_Ye3jIN0%2yzw4gQeTnr0>;CGV$L209mOo;kFLd<8tS>vv(XX3p9^+~l_(D?@$r_U2s'
    'CN8pZ%RxCMP_|xw$xdhH-bt^D$6nxM%UE5R4mN0@O57217;p|q0=u615biAytKiJDcLAp;;}*fUuXeO3eTDVFe4H{$N#NaN$p(lL'
    'G;K^HfuGa|nfDcG*gHC|X&-sr*d~GNh^N%Ru7)<2pn=Kt-&=qAl1*KbXBrgr&zn)+_~mE^f)yAebk+<ovI50_WGy8PRzf|{|EyNH'
    'Uqi|4?;+2!<1{aQlw>btRk8)@#h*HsdLmOu0?ar{Jj?oNIIK}KrQ$SrF88OYKh@!A_+Bx*L8W4aw&Z;l*B0a%0oX^xCqrcL@FoP('
    'y>@6>oLjQ#B4NbfhFNNhNzlFc7Y8MRks#^+SQ>NU`2OW%o&b~<&d;K$<Xj8gc~f56LUFv$(~PO*7%bsKn`MN&lwEW>gb8WtO^Ae%'
    'aV`({3~P^m?q|?Tt>&OO{u?CHFI~e$)2Dq=9YO<cD&RPVi0;h~p1Q?>>g2<=0?_>mn_mGqfguS3Ww1RD+`kF6C9Ayz`|W0c-7!Tf'
    'a3$!RU4ev=U^r66Ujop{27CZ63sP0q+<CFDBSrtWeYa?UzwahoTjP#|PgJcUiEO8Or&LyH0#gtVMI=j$)tDufH3ik^_2})?s>_(U'
    'pSf}Ja(9@9_2yxCyBZ@bI`IOBR=Dir^fPHSO_{JX8jThkSDyxz`{38~M^$O^P>`BYS4E%K@wl!{;r^>%#P|>6cyy6}=K2Sm0PFFe'
    'm9L+|2cdipP(?f^sw+!ESQ)4XCkw%*bC=b;)o-r~!GoB`;W0`;tHJakds0TJeP4=gYp0#E8qmfBu(dc(IlNRCGl=}z)qRQLrjMCn'
    '(+(1w%m56XXnv9E=W~|<$q@WupBy^w7ZHg=Kq*$DbowA3mCF8tb?rN#>GDA((4x-C(JWeXixnT1Zn3?H_uTP2%9EJprJ5(m)W<bH'
    'pHg;$PH6{9sEkKYc0VclNU@=Z*xj&X6`I)JyX29xUr_#cP1O&u3mbCv#A!FPhta3Xryz9L74JMAZ3Fpaf*aevxZOZR8<_YcHgg#z'
    'JWX06oubjk##{7MRFKl0R9&j&uV-#+3|A^&bW9w(V5QSl8u2Idxj4X8H}G)ww{hUaiZ8|;J00S;Vs2=(v+^0@GJ#=G6cr%Zo!17O'
    'qLPknK@pxmX0e;@Fuz{Hlhl2!iPhENqY+w^){d=_1E+7M1!z=b<61}Wvdr&xk07uwDfe5OiLlhYSxKl;>??l>7gtz7w%41h^q}ze'
    'X{q@g^VKaaO^QYoR$<1#cXtOqRF54QpDisVS{$J=<DV(+o1=Pd(1N_BZsBNacL66f%x=6huj*N;?wpBF|IOKl<&_SJWRs9AP7!lm'
    ')xKD|7&R^)enhecPb8yXz5Q|`RX!k|N?8M+$m;)@TM4f4I?;F~L?01;Sedhf5GZp15Dx(Z$*3oU#wR-mHEbE&&KSG$*wx6a^$Ig?'
    'LFCFB+6l}Sc+?tU`a6&q99v9P44iF<g-*&drJI*;>(Z>ztL1aZzV6=u&Yrh@LL@)W3LA|EYl2sht&CQl?Txp@*5JJhjui&O&@sv+'
    '?nj+K0JC~Q%IXP|H{#yDjEdD_OTQy%PW`SW>1Qb(^-=#NzqEM#u)~0?+Ct1l*5V2FdPum!p1`@lAG+7#{~kX;zupd8`6SUmQJGIu'
    'TvGglaZc>E<vop;c@ae~1ep<PU_b1v0xRUTjNof3q9=A6k=gnx__b+ek)eA+3XaBNaR?s;&u<gOicmYAl&AFfn8CfxzIs306hs%)'
    '>EV>MOwqBC=PaE#4y~KGF0l6-xyZY2qyl|4H3$X$#L0?8hIKSo0XM+&H^NvAHCH|61jPert6L`bScpN-7mR<YsY!2iFEEZQ8oO%@'
    'AmgSNI3l?eY>&W2a&GDV*<QFXM#q(QocGKV{PV~=;lw1UX@aT;MKgG6GD$3?syFaIf`7TrNL{(9F%Wt`tQQo@?4*6L1r7^kYbO$f'
    'PmHCf1kE!Bls5@sL#Mn*(oF7SvXNBgL92j`f~qC(asnBbbTn{qMA}?%{+^{q@i5RCBW4==95|}!0rGTGZrSUGixOoMF(2&DqX#Pi'
    'xhlwHw#~&k=j^-25j5J`P{jYX)XSu<C$Qu=lVnB!)y0wf?^|^Fa<59kbhllQ#c0ZMX>>CPQyOH+6??L@58nb>k)i9YJy5wKI|#lS'
    'zxNZ<JqMmo2YPq#kA2|#!5zq4_}^go#?Q&3-Ir*5ILMxyBTQ8Xz8<wm0Z5m!W5ylM(Z%zGMQ^_5O<x$VWME2xZSKq|?BMc+K&w1u'
    '_VFYt$oWOdYau!%ifqN_Hkf9`9|Z~RjSjZJ1GA!D9Z)eDSy|Y58ddswujnPwil-7udW&7cJpR&2efTh8;)|esHIF&myHfr9{j<Fh'
    '8>avmxdOqTpF|p2nSkmtc|}0Nk46Uh52l+smE7chTSUvKcM4!O^?W_*y$SkGKrSiT9kjVrooHgS9o=dnZ7?YdMC}~Qo~%IrqUs9>'
    'r9BL2qF!+McN*WLKrM#o1YDjUc;+FPLhPFHpe|D`SLF{M(w4L7M5chrY=pY5AvOBxdG2qxwRqHjy5bu<o63dEyyXLyZIm?MKg4GW'
    '%<CMSN;9vJ*Py-86CH4@Y-ca;qvh?F5n3JF@yxwUv+wLUOTM%60vt~UIS^CeE6v<k?Gf9e=OM)OzT0-Vl!^kPOh$xv&n~i4a}rY{'
    'Wm<6;5VmmN^P49w+E*2VZclJIRH!=I#25&>@Hgh5xYrxBUmLfKA;6$F#5ivS<DNIk(KqW7#q_D@#w@NBELN94qfGdd;H`JbGol%Q'
    'JHS2CqIcqN%sb=a$<nQ0nARB$-39t=Rx?(MZvxL8k^tgi;hP>v0DX9`5L~m7(W6fPN!Xc@<sA3{94@nm!FV0}W~Bp)3Q2tf8goJ<'
    'VV>@-sj<3q#-9yH6Ai3xB6LY|SJ&PEj8D%f<imE*)xS)1>iT~g9t+0&tQKz3Kkc3ip({!+;n}cDRORSRP=^Wv6fg++%Sh4Im5J?@'
    '(wjA<4ww&Qvlyo^x;@~S4ac~JpGw>kCwZ$f%Tw8<#=IGB#3g-Cjn8J)eb}THlI?H-7z2KIM9k}Q7@_h~&)$r*bgYBUQLu)C?_o@s'
    '?@hLOg??iWcUG+Enkwaks4{FmS85-=(}FivKOTqt_ZUTOE}P~7*84uI-)rY4W}^=#`$eaaK8|G=pqf%gJ8Wd*u*vdo4hXn^f6Ww_'
    'l2oM&OO!(iChuI!fKH+br*Je>aO^t^O_FQwz^A5<jiR-1W?f=Yu-Knjh7%mvZghQMX5Y(#+Jgrj8d%U-CbTae#>lKXAv#SE9HRnB'
    'M^ckrWl8*Z-hO)tP4tA&jP%`81PDws$WXkaoUnj%Lw;CL{l?`=%5cz2gLXJsF{nZq4U7efkFc|doQ7NY<X+2)9l9J2C^j?Xq}Goi'
    '{gaB~<`Y(=Y%LSN#YFtd12ikPTUynJLZ~d!{k{CWOwBFLyqz{$5{nXP{>ZHYy85!{;dwayE|3p~cRb0xEtubuNsukY_b%P6|Nd#Q'
    '06IwEki9HP@B?(AzT4z&UDjs&o{12$+AfB$6bQtzhC<F-Dg2~L$W8<f4(CM6$IG^NL1H%fiFTPXRml9BHQh3e>Utt<HCnJ8P);})'
    '-62iJZDxHJkx<Jd1f_TpGP0y?r|C>BGb&PuBz3t5Fov*%$HxdZ!pu`+>%KM+B!s;`2GRB8Odd`+12JNKPT1wsnHJAB%>uD>QkHQ5'
    'm%wk;abUhChCRa|>?*Jih_y7nbAHXu`bYSwbudSWd_(prR7Of}AX)h<!RBEey_f8yb?U=z)pogKZD=J~nPeDblT+tNWawVMk^lez'
    '_lN0;xhM^(00FCl1dxCQVU;jKvBYQl0ssI200dcD'
)

class SM3:
    def __init__(self, data=b""):
        if isinstance(data, str):
            data = data.encode("utf-8")
        self._data = bytearray(data)

    def update(self, data):
        self._data.extend(data)

    def digest(self):
        # Chaquopy/FongMi 环境未必带 cryptography；保留纯 Python SM3 回退。
        if hashes is not None and hasattr(hashes, "SM3"):
            digest = hashes.Hash(hashes.SM3())
            digest.update(bytes(self._data))
            return digest.finalize()
        data = bytes(self._data)
        bit_len = len(data) * 8
        data += b"\x80"
        data += b"\x00" * ((56 - len(data) % 64) % 64)
        data += bit_len.to_bytes(8, "big")
        iv = [0x7380166F, 0x4914B2B9, 0x172442D7, 0xDA8A0600,
              0xA96F30BC, 0x163138AA, 0xE38DEE4D, 0xB0FB0E4E]
        def rol32(v, n):
            return ((v << n) | (v >> (32 - n))) & 0xFFFFFFFF
        for off in range(0, len(data), 64):
            block = data[off:off + 64]
            w = [int.from_bytes(block[i:i + 4], "big") for i in range(0, 64, 4)]
            for j in range(16, 68):
                x = w[j - 16] ^ w[j - 9] ^ rol32(w[j - 3], 15)
                w.append((x ^ rol32(x, 15) ^ rol32(x, 23) ^ rol32(w[j - 13], 7) ^ w[j - 6]) & 0xFFFFFFFF)
            w1 = [w[j] ^ w[j + 4] for j in range(64)]
            a, b, c, d, e, f, g, h = iv
            for j in range(64):
                tj = 0x79CC4519 if j < 16 else 0x7A879D8A
                ss1 = rol32((rol32(a, 12) + e + rol32(tj, j % 32)) & 0xFFFFFFFF, 7)
                ss2 = ss1 ^ rol32(a, 12)
                ff = a ^ b ^ c if j < 16 else (a & b) | (a & c) | (b & c)
                gg = e ^ f ^ g if j < 16 else (e & f) | ((~e) & g)
                tt1 = (ff + d + ss2 + w1[j]) & 0xFFFFFFFF
                tt2 = (gg + h + ss1 + w[j]) & 0xFFFFFFFF
                d, c, b, a = c, rol32(b, 9), a, tt1
                h, g, f, e = g, rol32(f, 19), e, (tt2 ^ rol32(tt2, 9) ^ rol32(tt2, 17)) & 0xFFFFFFFF
            iv = [(x ^ y) & 0xFFFFFFFF for x, y in zip(iv, (a, b, c, d, e, f, g, h))]
        return b"".join(x.to_bytes(4, "big") for x in iv)

xtime = lambda a: (((a << 1) ^ 0x1B) & 0xFF) if (a & 0x80) else (a << 1)

def rol(num, shift):
    shift %= 32
    # Perform the left rotation
    return ((num << shift) | (num >> (32 - shift))) & 0xFFFFFFFF

def rl8(x: int, k: int) -> int:
    n = 8
    s = k & (n - 1)
    return ((x << s) | (x >> (n - s))) & 0xff

def ror32(value, count):
    count %= 32
    low = value << (32 - count)
    value >>= count
    value |= low
    value &= 0xFFFFFFFF
    return value

def ror(value, count):
    count %= 64
    low = value << (64 - count)
    value >>= count
    value |= low
    value &= 0xFFFFFFFFFFFFFFFF
    return value

def get_key_hash(key, rand):
    to_hash = bytearray(68)
    to_hash[:32] = key
    to_hash[32:36] = rand.to_bytes(4, byteorder='little')
    to_hash[36:] = key

    d1 = (rand >> 16) & 0x000000ff
    d2 = (d1 << 11) | (rand >> 24)
    d2 ^= (d1 >> 5) ^ d1
    d2 = ~d2 & 0xffffffff

    return SM3(to_hash).digest(), d2.to_bytes(4, "little")

def split_blocks(message, block_size=16, require_padding=True):
    assert len(message) % block_size == 0 or not require_padding
    return [message[i:i + 16] for i in range(0, len(message), block_size)]

def add_round_key(s, k):
    for i in range(4):
        for j in range(4):
            s[i][j] ^= k[i][j]

def add_round_key_con(s, k, con):
    for i in range(4):
        for j in range(4):
            s[i][j] ^= k[i][con[j]]

def bytes2matrix(text):
    """ Converts a 16-byte array into a 4x4 matrix.  """
    return [list(text[i:i + 4]) for i in range(0, len(text), 4)]

def xor_bytes(a, b):
    """ Returns a new byte array with the elements xor'ed. """
    return bytearray(i ^ j for i, j in zip(a, b))

def matrix2bytes(matrix):
    """ Converts a 4x4 matrix into a 16-byte array.  """
    return bytearray(sum(matrix, []))

def mix_single_column(a, i):
    t = a[0][i] ^ a[1][i] ^ a[2][i] ^ a[3][i]
    u = a[0][i]
    a[0][i] ^= t ^ xtime(a[0][i] ^ a[1][i])
    a[1][i] ^= t ^ xtime(a[1][i] ^ a[2][i])
    a[2][i] ^= t ^ xtime(a[2][i] ^ a[3][i])
    a[3][i] ^= t ^ xtime(a[3][i] ^ u)

def mix_columns(s):
    for i in range(4):
        mix_single_column(s, i)

def inv_mix_columns(s):
    for i in range(0, 4):
        inv_mix_single_column(s, i)

def inv_mix_single_column(a, i):
    u = xtime(xtime(a[0][i] ^ a[2][i]))
    v = xtime(xtime(a[1][i] ^ a[3][i]))
    a[0][i] ^= u
    a[1][i] ^= v
    a[2][i] ^= u
    a[3][i] ^= v

    mix_single_column(a, i)

s_box = b''.join([
    b'\xFA\x7D\x08\x6B\x9C\x59\xB3\x4B\x04\x5F\x39\xD0\x38\x4A\x91\x99',
    b'\x00\x67\xA6\x20\x9F\xF5\x4D\x82\x73\x26\xEE\xDF\x18\x66\x83\x33',
    b'\x80\x03\x19\xFB\xD9\xFE\xAE\xAA\xA9\xB0\x52\xC6\x0B\xF3\x79\x25',
    b'\x4E\x78\xB4\x36\xAC\x5D\x1A\x27\x9E\x88\xDB\xBD\x3C\x63\xEC\x49',
    b'\x15\xC1\x30\x1F\xDC\xB8\x56\xD4\x6C\xCD\xCA\x09\x43\xC8\x35\xA3',
    b'\xEF\x1E\xF4\x96\xD2\xFC\x0E\x72\x7B\x94\x84\xD1\xEA\x45\x5A\x62',
    b'\x02\x3F\xD3\x12\x81\x34\x2B\xDD\x7E\xE6\x28\xF2\xA5\x46\x13\x01',
    b'\x3B\x21\xF6\x61\x37\x29\x2A\x0D\xED\x8C\xAF\xBF\x9D\x5C\xBB\x24',
    b'\x76\x0F\x75\xE4\x53\x89\xE1\x98\x8D\xB1\x9A\x65\x70\x4F\x54\x4C',
    b'\x58\xAB\x6E\x6F\x8B\x23\xC4\x07\x11\x0C\xBA\xCF\xA0\xA4\x8E\xD8',
    b'\x05\x3D\x14\xB2\xDA\x74\xC3\xD7\xE7\xBE\xD6\x7F\xDE\x48\x16\x3E',
    b'\x85\x90\xA1\x55\xB7\x77\x42\x22\xC9\x86\x50\x2E\x17\xF9\x64\x31',
    b'\x2C\x9B\xF1\x6D\x1C\x44\x68\xE3\xE9\xA8\x93\x97\xCB\x32\x57\xEB',
    b'\xE5\x71\x6A\xAD\xC0\xCC\xC7\xC5\xFD\x60\x1D\xA2\x2D\x47\xA7\xE2',
    b'\x51\x69\x5E\x7A\xCE\x0A\x41\xB6\x95\x8F\xF7\xB9\x87\xE0\x3A\x06',
    b'\x10\x8A\xB5\xF8\x5B\xD5\xF0\xBC\x92\xFF\x7C\x2F\xC2\xE8\x1B\x40',
    b'\xEC\x1B\xDA\xBD\xBA\x98\x91\x0C\xB2\x2B\x83\x41\x34\x67\xFB\x0A',
    b'\xD8\x76\xB5\x46\x05\x59\x61\x23\x75\x90\x87\x2A\xE3\x50\x15\x4C',
    b'\xAC\xB1\x79\xEB\xAE\xE5\x95\x47\x04\x68\xF0\x86\x3D\x51\x8B\x0F',
    b'\xCA\x8E\xE4\xB9\x4E\xF2\x12\x82\xBC\x0E\xD5\xF7\xEF\x28\x25\xCF',
    b'\x5B\x5D\xE9\x6A\x55\x02\xE1\x33\xBE\x93\xE7\xF5\xAD\x9D\x3E\x39',
    b'\x24\xA8\xE2\xFA\x17\x57\xD0\x7A\x0D\x08\x30\xD6\xB8\xA3\x8D\xFD',
    b'\x07\x9A\xC4\x1E\x6E\x22\x64\x97\xD2\x1D\xB0\xBF\x45\x66\x3F\x6C',
    b'\xDD\xDB\x27\x80\xA7\x11\xDC\xA6\xC5\x52\xF8\xC0\xB6\xC8\x5C\x00',
    b'\x73\x60\x7B\xA0\x19\x13\xAA\xC9\x35\x48\x4B\xD3\xA4\xCD\x9F\x99',
    b'\xF3\x10\x44\x40\x54\x7E\x29\xF4\x06\x1F\xA2\xAB\xA1\x2F\x3C\xF6',
    b'\xAF\x85\x62\x36\x21\x7F\x5E\xDF\x20\x1A\xB3\xB4\xE6\xFF\x72\x84',
    b'\x8F\x65\x26\x94\x5A\x77\xEA\x43\x78\xC7\x4A\xCC\x2C\x14\x6B\xC6',
    b'\xE8\x74\x53\xFC\xD4\x1C\xCE\x31\x70\x03\x18\x8C\x96\x38\x32\x89',
    b'\xF1\x3A\x5F\xD7\xF9\xA9\x69\xB7\x63\x37\x58\xC2\x3B\xC3\x71\xCB',
    b'\x9E\x92\x01\x8A\x0B\x4D\x88\x9B\xBB\x4F\x6D\x6F\xE0\xFE\xA5\x49',
    b'\xDE\x56\x16\x09\xED\x9C\xC1\x2D\xEE\x81\x7D\xD9\x7C\xD1\x2E\x42',
    b'\x5B\x4D\xC1\xA6\x5D\xEA\x44\xFD\x45\x4E\x1B\xA1\x3F\xD1\x89\xE1',
    b'\x7D\x2F\xAA\xDB\xAB\xAD\x59\xCB\xB1\xCE\x9A\x28\xC9\xE0\xF6\x70',
    b'\x39\x4A\xD7\xFF\x30\xF5\xDD\xBC\x57\x3B\x11\x8D\xB2\xEE\x00\xB6',
    b'\xE6\x1A\x5A\x7C\xF9\xDE\xC4\xCD\x2E\x80\xBB\xB9\x4C\xA5\x9F\x84',
    b'\x08\xC6\x6F\x42\x6C\xF0\x27\xE7\x8B\x3A\x9C\x51\xFB\x67\x21\x75',
    b'\x41\x31\xA7\xCA\x20\x43\x2A\xB7\xBF\xD9\x7A\xF2\xB5\xF8\x8C\x2C',
    b'\x23\x83\x4F\x8F\x60\xA0\x04\x13\x37\x14\xE3\x01\xC5\x63\x66\x5C',
    b'\x74\x81\xDF\x58\xBD\x68\x90\x3D\xD2\xB3\x34\xF4\x19\x93\x32\x29',
    b'\xD6\x49\xAE\x0D\x4B\xD8\x07\x9E\xAC\x1E\x2D\x0B\x40\xB8\x72\xBA',
    b'\x76\x10\x71\xA8\xE4\x56\x1D\x48\xFE\xE5\xC2\x47\x91\xDA\x87\x26',
    b'\x9D\x1F\x88\x6B\xC0\x98\xBE\x25\x09\x97\x33\xA3\x85\x16\x5E\x7F',
    b'\xDC\x6E\x54\xE9\xF7\xA9\xC8\xE8\xC3\x77\xD0\x82\x2B\xEC\x02\x62',
    b'\x8A\x92\x0E\x3E\xB0\x0F\x05\xF3\xF1\x96\x78\x38\x86\x36\x18\x3C',
    b'\x24\xCF\x0A\xB4\x53\xCC\x61\x65\xA4\xC7\x94\xD5\x15\x7E\x6D\xEF',
    b'\x79\x22\x35\x12\x6A\x8E\x52\x06\x55\x7B\x46\x64\x50\x95\xE2\x0C',
    b'\xED\xD3\x17\x03\xA2\x9B\x99\xEB\x1C\xFC\xAF\xD4\x73\x69\xFA\x5F',
    b'\xF7\x2C\x1E\xBF\xC8\xE1\xF3\x9F\x76\x80\x71\x48\xAA\x94\xAD\x64',
    b'\xFB\x89\xC6\x60\xC3\x32\xB3\x4D\xD2\xE0\x44\xDD\x5F\xA8\xB1\xC7',
    b'\x68\x23\x34\xC9\x6D\x12\x7F\xB7\xEB\x15\xBE\xA9\xD1\x78\x93\xA0',
    b'\x0C\x92\xA4\xD7\x47\xE3\x8A\xC2\x70\xAB\x26\x41\x9A\x79\xA7\xD8',
    b'\x14\x85\x8F\xC0\x6F\x56\xD0\x8C\x11\xB9\x2E\x3C\xE2\x9D\xCF\x0E',
    b'\xDE\x03\x5D\x46\x3E\xCD\x38\x43\x0F\x33\x5A\xD9\x1A\x65\x6C\x22',
    b'\x3B\xFC\x30\xA6\x88\xEA\x37\xA2\xB4\x8D\x8E\x51\x9C\xD6\x40\xEE',
    b'\xF9\xF8\x84\xF4\xAE\x97\xE9\xCA\x0A\x45\x67\x57\x04\x2F\x83\x5C',
    b'\xD5\xC5\xC4\x82\xB6\xA3\x91\x98\x1F\x4A\xAC\x96\x81\x6E\xCB\x1B',
    b'\x09\x08\xAF\x18\x95\x49\x7D\x54\xED\xFA\x16\x31\x3A\xDA\xB8\x66',
    b'\xF5\xA5\xF1\xFE\x10\x01\x06\x74\xCC\x63\xDF\x7C\x28\x25\xF6\xCE',
    b'\xB2\x4F\x8B\xE5\xBC\x87\x69\xBB\x86\x21\x07\x00\x36\xE7\x0B\x50',
    b'\x59\x9B\x1C\xE8\x62\x58\x19\x61\xF2\xBD\x27\x5E\xBA\x1D\xE6\x99',
    b'\x42\x3D\x0D\x2A\xB5\xDC\x5B\x29\xF0\x2D\x4C\x53\x7B\x6A\x73\x4E',
    b'\x3F\x75\xFF\x4B\xA1\x35\x17\x55\x72\x39\x20\xD3\xB0\xFD\xEF\x02',
    b'\xEC\x77\x7E\xE4\x2B\xDB\x90\xC1\x05\x9E\x7A\xD4\x52\x6B\x24\x13'])

inv_s_box = bytearray(1024)

class AES_V3():
    r_con = [[1, 0, 2, 3], [1, 3, 0, 2], [0, 1, 3, 2], [1, 0, 2, 3]]
    r_con2 = [[1, 0, 2, 3], [2, 0, 3, 1], [0, 1, 3, 2], [1, 0, 2, 3]]
    r_orders = [[0, 9, 14, 11, 4, 13, 2, 7, 8, 1, 6, 15, 12, 5, 10, 3],
                [0, 9, 14, 15, 4, 13, 2, 7, 8, 1, 6, 3, 12, 5, 10, 11],
                [0, 9, 14, 7, 4, 13, 2, 11, 8, 1, 6, 3, 12, 5, 10, 15],
                [0, 9, 14, 11, 4, 13, 2, 7, 8, 1, 6, 15, 12, 5, 10, 3]]

    def __init__(self, aes_key, khronos):
        self.word_size = khronos & 3  # khronos - (khronos & -4)
        self.aes_key = aes_key

        self.s_box = s_box[self.word_size << 8:]
        self.inv_s_box = inv_s_box[self.word_size << 8:]

        self.master_key = self._expand_key()
        self._key_matrices = bytes2matrix(self.master_key)
        self.con = self.r_con[self.word_size]
        self.con2 = self.r_con2[self.word_size]

        self.order = self.r_orders[self.word_size]

    def _expand_key(self):
        init_values = [0xca025ddc, 0x823dc546, 0xc9420583, 0xc298225f]
        init_value = init_values[self.word_size]
        mk = bytearray(init_value.to_bytes(4, "little"))
        mk = mk * 4

        mk = xor_bytes(mk, self.aes_key)
        mk += bytearray(32)

        rounds = 8

        for i in range(4, 12):
            idx = 4 * (i - 1)
            k0, k1, k2, k3 = mk[idx], mk[idx + 1], mk[idx + 2], mk[idx + 3]

            if i & 3 == 0:
                k00 = (init_value >> (rounds & 24)) ^ self.s_box[k1]
                k1 = self.s_box[k2]
                k2 = self.s_box[k3]
                k3 = self.s_box[k0]
                k0 = k00 & 0xff
            rounds += 2

            mk[idx + 4] = k0 ^ mk[idx - 12]
            mk[idx + 5] = k1 ^ mk[idx - 11]
            mk[idx + 6] = k2 ^ mk[idx - 10]
            mk[idx + 7] = k3 ^ mk[idx - 9]
        return mk

    @staticmethod
    def sum_data(data):
        key = bytearray(32)
        for i in range(31):
            idx = i * 8
            n0 = (data[idx] >> 4) & 2
            n1 = n0 | data[idx + 1] & 64
            n2 = n1 | (data[idx + 2] >> 2) & 1
            n3 = n2 | (data[idx + 3] << 3) & -128
            n4 = n3 | (data[idx + 4] >> 1) & 4
            n5 = n4 | (data[idx + 5] << 3) & 16
            n6 = n5 | (data[idx + 6] << 5) & 32
            n7 = n6 | (data[idx + 7] >> 4) & 8
            key[i] = (n7 & 0xff)

        key[31] = 1
        return key

    @staticmethod
    def mix_columns(data, key):
        data = bytearray(data)

        for i in range(31):
            kk = key[i]
            idx = i * 8
            # print(k, data[idx + 1], (data[idx + 1] & -65) | (k & 64))
            data[idx + 0] = (data[idx + 0] & -33) | ((kk << 4) & 0xff & 32)
            data[idx + 1] = (data[idx + 1] & -65) | (kk & 64)
            data[idx + 2] = (data[idx + 2] & -5) | ((kk * 4) & 4)
            data[idx + 3] = (data[idx + 3] & -17) | ((kk >> 3) & 16)
            data[idx + 4] = (data[idx + 4] & -9) | ((kk + kk) & 8)
            data[idx + 5] = (data[idx + 5] & -3) | ((kk >> 3) & 2)
            data[idx + 6] = (data[idx + 6] & -2) | ((kk >> 5) & 1)
            data[idx + 7] = (data[idx + 7] & 127) | ((kk << 4) & 0xff & -128)

        return data

    def encrypt(self, data, iv):
        plaintext = self.sum_data(data)
        blocks = []
        previous = iv
        for plaintext_block in split_blocks(plaintext):
            x = xor_bytes(plaintext_block, previous)
            block = self.encrypt_block(x)
            blocks.append(block)
            previous = block

        key = b''.join(blocks)
        # key = bytes.fromhex('a22c23b05bb4a831d31bbdbd1327c5f84991bca3e7d8df24e52f58b7ac61f2e0')
        # print("sign_key", key.hex())
        data = self.mix_columns(data, key)
        return key[-1:] + data

    def encrypt_block(self, plaintext):
        # print("b000", plaintext.hex())
        plain_state = bytes2matrix(plaintext)

        add_round_key_con(plain_state, self._key_matrices[0:4], self.con2)
        # print("b001", matrix2bytes(plain_state).hex())

        for i in range(1, 3):
            self.sub_bytes(plain_state)
            # print("b003", matrix2bytes(plain_state).hex())
            self.shift_rows(plain_state)
            # print("b004", matrix2bytes(plain_state).hex())
            if i == 1:
                self.shift_rows_con(plain_state, self.con2)
                mix_columns(plain_state)

            add_round_key_con(plain_state, self._key_matrices[i * 4:], self.con2)

        add_round_key(plain_state, self._key_matrices[4:])

        return matrix2bytes(plain_state)

    def decrypt(self, ciphertext, iv, data):
        assert len(iv) == 16

        blocks = []
        previous = iv

        for ciphertext_block in split_blocks(ciphertext):
            dc = xor_bytes(previous, self.decrypt_block(ciphertext_block))
            # dc = matrix2bytes(dcm)
            blocks.append(dc)
            previous = ciphertext_block

        key = b''.join(blocks)
        # print("sign_key", key.hex())
        data = self.mix_columns(data, key)
        return data

    def decrypt_block(self, ciphertext):
        assert len(ciphertext) == 16
        cipher_state = bytes2matrix(ciphertext)

        # print("b000", matrix2bytes(cipher_state).hex())
        add_round_key(cipher_state, self._key_matrices[4:])
        #         print("b001", matrix2bytes(cipher_state).hex())

        for i in range(2, 0, -1):
            add_round_key_con(cipher_state, self._key_matrices[i * 4:], self.con2)
            #             print("b002", i, matrix2bytes(cipher_state).hex())

            if i == 1:
                inv_mix_columns(cipher_state)
                self.shift_rows_con(cipher_state, self.con)

            self.inv_shift_rows(cipher_state)
            #             print("b004", i, matrix2bytes(cipher_state).hex())
            self.inv_sub_bytes(cipher_state)
        #             print("b005", i, matrix2bytes(cipher_state).hex())

        add_round_key_con(cipher_state, self._key_matrices[0:4], self.con2)

        return matrix2bytes(cipher_state)

    def shift_rows_con(self, s, c):
        for i in range(4):
            # c = self.con
            s[i][0], s[i][1], s[i][2], s[i][3] = s[i][c[0]], s[i][c[1]], s[i][c[2]], s[i][c[3]]

    def shift_rows(self, s):
        bs = matrix2bytes(s)
        for i in range(4):
            for j in range(4):
                s[i][j] = bs[self.order[i * 4 + j]]

    def inv_shift_rows(self, s):
        order = bytearray(16)
        for i in range(16):
            order[self.order[i]] = i

        bs = matrix2bytes(s)
        for i in range(4):
            for j in range(4):
                s[i][j] = bs[order[i * 4 + j]]

    def sub_bytes(self, s):
        for i in range(4):
            for j in range(4):
                s[i][j] = self.s_box[s[i][j]]

        s[0], s[1], s[2], s[3] = s[self.con2[0]], s[self.con2[1]], s[self.con2[2]], s[self.con2[3]]

    def inv_sub_bytes(self, s):
        for i in range(4):
            for j in range(4):
                s[i][j] = self.inv_s_box[s[i][j]]
        s[0], s[1], s[2], s[3] = s[self.con[0]], s[self.con[1]], s[self.con[2]], s[self.con[3]]

def leftCircularShift(k, bits):
    bits = bits % 32
    k = k % (2 ** 32)
    upper = (k << bits) % (2 ** 32)
    result = upper | (k >> (32 - (bits)))
    return (result)

def blockDivide(block, chunks):
    result = []
    size = len(block) // chunks
    for i in range(0, chunks):
        result.append(int.from_bytes(block[i * size:(i + 1) * size], byteorder="little"))
    return (result)

def F(X, Y, Z):
    return ((X & Y) | ((~X) & Z))

def G(X, Y, Z):
    return ((X & Z) | (Y & (~Z)))

def H(X, Y, Z):
    return (X ^ Y ^ Z)

def I(X, Y, Z):
    return (Y ^ (X | (~Z))) & 0xffffffff

def FF(a, b, c, d, M, s, t):
    result = b + leftCircularShift((a + F(b, c, d) + M + t), s)

    return (result)

def GG(a, b, c, d, M, s, t):
    result = b + leftCircularShift((a + G(b, c, d) + M + t), s)
    return (result)

def HH(a, b, c, d, M, s, t):
    result = b + leftCircularShift((a + H(b, c, d) + M + t), s)
    return (result)

def II(a, b, c, d, M, s, t):
    result = b + leftCircularShift((a + I(b, c, d) + M + t), s)
    return (result)

def sum_md5(data):
    check_sum = 0x20220420
    for i in range(12):
        if i % 2 == 0:
            temp = (check_sum >> 3) ^ check_sum
            check_sum = data[i] ^ (check_sum << 7)
        else:
            temp = (check_sum >> 5) ^ check_sum
            check_sum = data[i] | (check_sum << 11)
            check_sum ^= 0xffffffff

        check_sum ^= temp
        check_sum &= 0xffffffff

    check_sum |= 4
    check_sum ^= 0x1000000
    return check_sum

SV2 = [0xa7aefe20, 0x7149f1d6, 0x47e4ca07, 0xe9b58f67, 0x93b924de, 0xc614d0f5, 0x38afe0ef, 0xb2bbad73,
       0xe24444c3, 0x9d3aec9b, 0xdf7b37e4, 0xd8b16d40, 0xf8ac31b8, 0x76b9a90b, 0x31d833ee, 0x953fce64,
       0x353595a4, 0x4609c13b, 0x36925008, 0x8c6d0925, 0x5df5c177, 0x1cfbf52b, 0x8a4fa7f0, 0x114ca35e,
       0x8193f984, 0x7a7a8733, 0x316ab4d5, 0x3c20cfc9, 0xa6d84453, 0x3a18500c, 0x798ec47a, 0x97a76b28,
       0x66c4ff96, 0x51716443, 0xdd2fc3b, 0xb5696da7, 0xbbeb3ac5, 0x5c53d204, 0xd32608ce, 0x7279b9ec,
       0xf4188ecf, 0xf7d793db, 0x332cc491, 0xab76ae15, 0x9bebe727, 0x18a01384, 0x5be9f8a7, 0x5f90a754,
       0x39b663c0, 0x36673c83, 0x7c92f514, 0x9d7d94d7, 0xe2e8d9aa, 0x5f7e9ea9, 0x7abd4551, 0x569e05da,
       0x40a25632, 0x3df5a9a5, 0xbab37d80, 0x454286dc, 0x3f5d4e78, 0x3d7b75d, 0xb1fe4af7, 0xa5ab26a3]

def md5sum_v3(msg, count_v2, orders, count_v1, n=0):
    count = count_v2 & 0xff

    sv = [0] * 64
    for i in range(64):
        sv[i] = ror32(SV2[i], count_v1)

    start = [
        ror32(0x79e0f2fb, count),
        ror32(0xc8b52570, count),
        ror32(0xebc2f8cd, count),
        ror32(0x7c104d93, count)
    ]

    count = (count_v2 + 6) & 0xff
    end = [
        ror32(0x19be4866, count),
        ror32(0xe85986b4, count),
        ror32(0xe19b326e, count),
        ror32(0x71d1d7d4, count)
    ]
    A = start[0]  # 0x79e0f2fb
    B = start[1]  # 0xc8b52570
    C = start[2]  # 0xebc2f8cd
    D = start[3]  # 0x7c104d93

    a = A
    b = B
    c = C
    d = D
    block = msg[:64]
    M = blockDivide(block, 16)

    order1 = orders[:16]
    order2 = orders[16:32]
    order3 = orders[32:48]
    order4 = orders[48:]
    # Rounds
    a = FF(a, b, c, d, M[order1[0]], 7, sv[0])
    d = FF(d, a, b, c, M[order1[1]], 12, sv[1])  # 0xb6bc6ddb
    c = FF(c, d, a, b, M[order1[2]], 17, sv[2])  # 0xf80b15d4
    b = FF(b, c, d, a, M[order1[3]], 22, sv[3])
    a = FF(a, b, c, d, M[order1[4]], 7, sv[4])
    d = FF(d, a, b, c, M[order1[5]], 12, sv[5])
    c = FF(c, d, a, b, M[order1[6]], 17, sv[6])
    b = FF(b, c, d, a, M[order1[7]], 22, sv[7])
    a = FF(a, b, c, d, M[order1[8]], 7, sv[8])
    d = FF(d, a, b, c, M[order1[9]], 12, sv[9])
    c = FF(c, d, a, b, M[order1[10]], 17, sv[10])
    b = FF(b, c, d, a, M[order1[11]], 22, sv[11])
    a = FF(a, b, c, d, M[order1[12]], 7, sv[12])
    d = FF(d, a, b, c, M[order1[13]], 12, sv[13])
    c = FF(c, d, a, b, M[order1[14]], 17, sv[14])
    b = FF(b, c, d, a, M[order1[15]], 22, sv[15])

    a = GG(a, b, c, d, M[order2[0]], 5, sv[16])
    d = GG(d, a, b, c, M[order2[1]], 9, sv[17])
    c = GG(c, d, a, b, M[order2[2]], 14, sv[18])
    b = GG(b, c, d, a, M[order2[3]], 20, sv[19])
    a = GG(a, b, c, d, M[order2[4]], 5, sv[20])
    d = GG(d, a, b, c, M[order2[5]], 9, sv[21])
    c = GG(c, d, a, b, M[order2[6]], 14, sv[22])
    b = GG(b, c, d, a, M[order2[7]], 20, sv[23])
    a = GG(a, b, c, d, M[order2[8]], 5, sv[24])
    d = GG(d, a, b, c, M[order2[9]], 9, sv[25])
    c = GG(c, d, a, b, M[order2[10]], 14, sv[26])
    b = GG(b, c, d, a, M[order2[11]], 20, sv[27])
    a = GG(a, b, c, d, M[order2[12]], 5, sv[28])
    d = GG(d, a, b, c, M[order2[13]], 9, sv[29])
    c = GG(c, d, a, b, M[order2[14]], 14, sv[30])
    b = GG(b, c, d, a, M[order2[15]], 20, sv[31])

    a = HH(a, b, c, d, M[order3[0]], 4, sv[32])
    d = HH(d, a, b, c, M[order3[1]], 11, sv[33])
    c = HH(c, d, a, b, M[order3[2]], 16, sv[34])
    b = HH(b, c, d, a, M[order3[3]], 23, sv[35])
    a = HH(a, b, c, d, M[order3[4]], 4, sv[36])
    d = HH(d, a, b, c, M[order3[5]], 11, sv[37])
    c = HH(c, d, a, b, M[order3[6]], 16, sv[38])
    b = HH(b, c, d, a, M[order3[7]], 23, sv[39])
    a = HH(a, b, c, d, M[order3[8]], 4, sv[40])
    d = HH(d, a, b, c, M[order3[9]], 11, sv[41])
    c = HH(c, d, a, b, M[order3[10]], 16, sv[42])
    b = HH(b, c, d, a, M[order3[11]], 23, sv[43])
    a = HH(a, b, c, d, M[order3[12]], 4, sv[44])
    d = HH(d, a, b, c, M[order3[13]], 11, sv[45])
    c = HH(c, d, a, b, M[order3[14]], 16, sv[46])
    b = HH(b, c, d, a, M[order3[15]], 23, sv[47])

    a = II(a, b, c, d, M[order4[0]], 6, sv[48])
    d = II(d, a, b, c, M[order4[1]], 10, sv[49])
    c = II(c, d, a, b, M[order4[2]], 15, sv[50])
    b = II(b, c, d, a, M[order4[3]], 21, sv[51])
    a = II(a, b, c, d, M[order4[4]], 6, sv[52])
    d = II(d, a, b, c, M[order4[5]], 10, sv[53])
    c = II(c, d, a, b, M[order4[6]], 15, sv[54])
    b = II(b, c, d, a, M[order4[7]], 21, sv[55])
    a = II(a, b, c, d, M[order4[8]], 6, sv[56])
    d = II(d, a, b, c, M[order4[9]], 10, sv[57])
    c = II(c, d, a, b, M[order4[10]], 15, sv[58])
    b = II(b, c, d, a, M[order4[11]], 21, sv[59])
    a = II(a, b, c, d, M[order4[12]], 6, sv[60])
    d = II(d, a, b, c, M[order4[13]], 10, sv[61])
    c = II(c, d, a, b, M[order4[14]], 15, sv[62])
    b = II(b, c, d, a, M[order4[15]], 21, sv[63])

    A = (A + a) % (2 ** 32) ^ end[0]
    B = (B + b) % (2 ** 32) ^ end[1]
    C = (C + c) % (2 ** 32) ^ end[2]
    D = (D + d) % (2 ** 32) ^ end[3]

    result = bytearray(
        A.to_bytes(4, "little") + B.to_bytes(4, "little") + C.to_bytes(4, "little") + D.to_bytes(4, "little"))

    result += sum_md5(result).to_bytes(4, "little")
    return result

def bxor(b1, b2):
    b3 = bytearray(len(b1))
    for i in range(len(b1)):
        b3[i] = b1[i] ^ b2[i]
    return b3

def get_iv(iv, data):
    for i in range(len(data)):
        if i & 1 == 0:
            iv = (iv >> 4) ^ iv ^ (iv << 6) ^ data[i]
        else:
            iv = ~((iv >> 7) ^ iv ^ (data[i] | iv << 12))
        iv = iv & 0xffffffff
    return iv

def hash_f13(query_sm3, body_md5_bytes, ts_bytes, khronos):
    iv = get_iv(0x20230928, query_sm3)
    iv = get_iv(iv, body_md5_bytes)
    iv = get_iv(iv, ts_bytes)

    iv_v0 = ((iv & 15) * 171) >> 9
    branch = (iv & 15) - ((iv_v0 * 3) & 0xff)
    if branch == 0:
        return branch_0(iv_v0, khronos, query_sm3, body_md5_bytes, ts_bytes)
    elif branch == 1:
        return branch_1(iv_v0, khronos, query_sm3, body_md5_bytes, ts_bytes)
    elif branch == 2:
        return branch_2(iv, khronos, query_sm3, body_md5_bytes, ts_bytes)
    else:
        raise Exception("no branch: " + str(branch))

def branch_0(iv_v0, khronos, query_sm3, body_md5_bytes, ts_bytes):
    tt01 = [0xc4a78580, 0xb3c0fd39, 0xc58c5686, 0xc9aa3ba7, 0xf5a7adf2, 0x963c2ed1]
    iv_v1 = tt01[iv_v0]

    count_v1 = (iv_v1 + khronos + 1) & 0xff
    count_v2 = (iv_v1 + khronos) & 0xffffffff

    tt02 = [0xebb64faf, 0x7aadcc2, 0xcf3187bf, 0xe01138ff, 0x6d0bfcff, 0x5a30a3be, 0xb41ad638, 0x34180eb8, 0xf233eb6f,
            0xb1a584cc, 0xccc30dc7, 0x47d1db51, 0xd55653de, 0x70a84fa1, 0x57473c12, 0xf76f0288, 0x2c077f0a, 0xda0dcad0,
            0xfbb86f6c, 0xfdc4cf00, 0x688a020d, 0xe676c6a6, 0x8cd6338b, 0x1a3c8d0e, 0xcce8b06b, 0x6ad0ed0b, 0xa0522717,
            0xdc71ac83, 0x2285db71, 0xd5b4dda6, 0x736f8650, 0x6560306c, 0x617ce2a6, 0xe423417e, 0xa40e143, 0x544e4032,
            0x88dffb2a, 0x716c1ae0, 0x4c467a88, 0x5b23bb3, 0xe1d0b866, 0xbaa3dcb8, 0xae3374d3, 0xc3381a50, 0x1702f75b,
            0xfe6da368, 0xf0b4cf48, 0x4e0ffbb8, 0x72aad10d, 0x26c53a3d, 0xf2bce0f6, 0xb4557581, 0x4a257fdd, 0x8c3182a2,
            0xab0b3b86, 0x3d5dfb14, 0x4f103634, 0xd37b52d7, 0x444eff16, 0xeb0a33d1, 0x6ca86f6e, 0x284ba7, 0x8387cfa,
            0x5fb37586]

    tt03 = [0] * 64
    for i in range(0, 64):
        tt03[i] = ror32(tt02[i], count_v1) & 0xffffffff

    n0 = (count_v2 + 2) & 7

    pad = bytearray(4)
    seed = bytes([0xfa, 0x45, 0x61, 0xd7])
    for i in range(4):
        v = int.from_bytes(bytes([seed[i], seed[i]]), 'little')
        v = v >> n0
        pad[i] = v & 0xff

    count_v2 = count_v2 & 0xff
    init_value = [
        ror32(0x7aba4fc8, count_v2), ror32(0x67166507, count_v2),
        ror32(0x6403fa00, count_v2), ror32(0x340f512f, count_v2),
        ror32(984304912, count_v2), ror32(3005047866, count_v2),
        ror32(2874125293, count_v2), ror32(2152413264, count_v2)
    ]

    data = query_sm3 + body_md5_bytes + ts_bytes + pad + bytes.fromhex(' 00 00 00 00 00 00 01 a0')
    di = [0] * (len(data) // 4)
    for i in range(len(data) // 4):
        di[i] = int.from_bytes(data[i * 4:i * 4 + 4], "big")

    di0 = di[0]
    for i in range(112):
        di1, di14 = di[i + 1], di[i + 14]
        r_di1 = rol(di1, 14) ^ rol(di1, 25) ^ (di1 >> 3)
        r_di2 = rol(di14, 13) ^ rol(di14, 15) ^ (di14 >> 10)
        di0 = di0 + di[i + 9] + r_di1 + r_di2
        di.append(di0 & 0xffffffff)
        di0 = di1

    if iv_v0 == 5:
        v_j = branch0_xor(init_value, iv_v1, di, tt03, 100, 2, 0, 3, 5, 4, 6, 7, 2, 1, 5)
    elif iv_v0 == 4:
        v_j = branch0_xor(init_value, iv_v1, di, tt03, 96, 0, 5, 6, 7, 3, 1, 2, 5, 4, 4)
    elif iv_v0 == 3:
        v_j = branch0_xor(init_value, iv_v1, di, tt03, 99, 3, 6, 2, 4, 5, 1, 0, 0, 7, 6)
    elif iv_v0 == 2:
        v_j = branch0_xor(init_value, iv_v1, di, tt03, 96, 7, 6, 2, 1, 4, 0, 5, 4, 3, 5)
    elif iv_v0 == 1:
        v_j = branch0_xor(init_value, iv_v1, di, tt03, 96, 0, 6, 7, 5, 3, 2, 1, 5, 4, 4)
    elif iv_v0 == 0:
        v_j = branch0_xor(init_value, iv_v1, di, tt03, 101, 5, 7, 6, 3, 2, 1, 0, 5, 4, 3)

    ret = bytearray(32)
    for i in range(8):
        ret[i * 4:i * 4 + 4] = ((v_j[i] + init_value[i]) & 0xffffffff).to_bytes(4, 'big')

    ret = bxor(ret[:16], ret[16:])
    sum = sum_md5(ret)
    ret += sum.to_bytes(4, "little")
    return ret

def swap_v0(src, src_xor, tt2, table_f, order1, typ=None):
    da0 = [0] * 8
    ha0 = src_xor[:]
    for i in range(8):
        da0[i] = src[order1[i]] ^ src_xor[i]

    for round in range(10):
        rr_0 = r00(ha0[0], ha0[1], ha0[2], ha0[3], ha0[4], ha0[5], ha0[6], ha0[7], 0, table_f)
        rr_1 = r00(ha0[1], ha0[2], ha0[3], ha0[4], ha0[5], ha0[6], ha0[7], ha0[0], 0, table_f)
        rr_2 = r00(ha0[2], ha0[3], ha0[4], ha0[5], ha0[6], ha0[7], ha0[0], ha0[1], 0, table_f)
        rr_3 = r00(ha0[3], ha0[4], ha0[5], ha0[6], ha0[7], ha0[0], ha0[1], ha0[2], 0, table_f)
        rr_4 = r00(ha0[4], ha0[5], ha0[6], ha0[7], ha0[0], ha0[1], ha0[2], ha0[3], 0, table_f)
        rr_5 = r00(ha0[5], ha0[6], ha0[7], ha0[0], ha0[1], ha0[2], ha0[3], ha0[4], 0, table_f)
        rr_6 = r00(ha0[6], ha0[7], ha0[0], ha0[1], ha0[2], ha0[3], ha0[4], ha0[5], 0, table_f)
        rr_7 = r00(ha0[7], ha0[0], ha0[1], ha0[2], ha0[3], ha0[4], ha0[5], ha0[6], 0, table_f)
        rr_7 = rr_7 ^ tt2[round + 1]

        d0, d1, d2, d3, d4, d5, d6, d7 = da0[0], da0[1], da0[2], da0[3], da0[4], da0[5], da0[6], da0[7]

        da0[0] = r00(d0, d1, d2, d3, d4, d5, d6, d7, rr_0, table_f)
        da0[1] = r00(d1, d2, d3, d4, d5, d6, d7, d0, rr_1, table_f)  # 0xd0a489b35ba678e8
        da0[2] = r00(d2, d3, d4, d5, d6, d7, d0, d1, rr_2, table_f)  # 0x3be5b7f9cfd44654
        da0[3] = r00(d3, d4, d5, d6, d7, d0, d1, d2, rr_3, table_f)
        da0[4] = r00(d4, d5, d6, d7, d0, d1, d2, d3, rr_4, table_f)
        da0[5] = r00(d5, d6, d7, d0, d1, d2, d3, d4, rr_5, table_f)
        da0[6] = r00(d6, d7, d0, d1, d2, d3, d4, d5, rr_6, table_f)
        da0[7] = r00(d7, d0, d1, d2, d3, d4, d5, d6, rr_7, table_f)

        ha0[0], ha0[1], ha0[2], ha0[3], ha0[4], ha0[5], ha0[6], ha0[7] = rr_0, rr_1, rr_2, rr_3, rr_4, rr_5, rr_6, rr_7

    if typ is None:
        src[0] = da0[0] ^ src_xor[0] ^ src[0]
        src[1] = da0[7] ^ src_xor[1] ^ src[1]
        src[2] = da0[6] ^ src_xor[2] ^ src[2]
        src[3] = da0[5] ^ src_xor[3] ^ src[3]
        src[4] = da0[4] ^ src_xor[4] ^ src[4]
        src[5] = da0[3] ^ src_xor[5] ^ src[5]
        src[6] = da0[2] ^ src_xor[6] ^ src[6]
        src[7] = da0[1] ^ src_xor[7] ^ src[7]
    else:
        src[0] = da0[7] ^ typ[1]
        src[1] = da0[6] ^ typ[2]
        src[2] = da0[5] ^ typ[3]
        src[3] = da0[4] ^ typ[4]
        src[4] = da0[3] ^ typ[5]
        src[5] = da0[2] ^ typ[6]
        src[6] = da0[1] ^ typ[7] ^ src[7]
        src[7] = da0[0] ^ typ[0]
    return src

def branch_1(iv_v0, khronos, query_sm3, body_md5_bytes, ts_bytes):
    tt1 = [0x808a9c79, 0xf079807e, 0xbadf79c5, 0xa785d3ff, 0x82d8438c]
    iv_v1 = tt1[iv_v0]

    c_v1 = (iv_v1 + khronos) & 0xff
    c_v1 = ror(khronos, c_v1)

    orders = bytes.fromhex('''05 07 01 02 04 00 06 03 00 05 02 04 01 03 07 06
    05 07 02 04 01 06 03 00 03 00 02 04 06 07 01 05
    04 05 00 03 06 02 01 07 00 00 00 00 00 00 00 00''')

    order1 = orders[iv_v0 * 8:iv_v0 * 8 + 8]

    iv_v1 = (iv_v1 + khronos + 1) & 63
    tt1 = [0x87aeea5dab37cd6b, 0x7ff48becb4f54087, 0xb0724c06706bbd5d, 0x1fe5dfb1143e328d,
           0x1a2331d00af4f1f2, 0xcaff7131bb1e71ba, 0x33385e1042752218, 0xff01ed65d4a441fb,
           0xadb1ec8828c80e8, 0x62475d12f4e06fe7, 0xbd0b238da4fe72]

    tt2 = [0] * 11
    for i in range(0, 11):
        tt2[i] = ror(tt1[i], iv_v1)

    to_sign = bytearray(query_sm3 + body_md5_bytes + ts_bytes + bytes([0x80, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0]))

    src = [0] * (len(to_sign) // 8)
    for i in range(len(to_sign) // 8):
        src[i] = int.from_bytes(to_sign[i * 8:i * 8 + 8], 'big')

    src_xor = [c_v1, c_v1, c_v1, c_v1, c_v1, c_v1, c_v1, c_v1]

    table_f = get_branch_1_table_f(iv_v0)
    swap = swap_v0(src, src_xor, tt2, table_f, order1)
    data = [0] * 8
    data[7] = 416

    src_xor = [swap[4], swap[3], swap[2], swap[1], swap[0], swap[7], swap[6], swap[5]]
    swap = swap_v0(data, src_xor, tt2, table_f, order1, swap)

    ret = bytearray(32)
    n = 0
    for i in range(7, -1, -1):
        pp = swap[i].to_bytes(8, "little")
        ret[n + 0], ret[n + 1], ret[n + 2], ret[n + 3] = pp[1], pp[3], pp[5], pp[6]
        n += 4

    for i in range(16):
        ret[i] ^= ret[i + 16]
    ret = ret[:16]
    sum = sum_md5(ret)
    ret += sum.to_bytes(4, "little")
    return ret

def r00(r0, r1, r2, r3, r4, r5, r6, r7, tt, table_f, v=0):
    x = table_f(8 * (r0 >> 56))
    r1 = (r1 >> 45) & 2040

    if tt > 0:
        x = x ^ tt
    x = x ^ table_f(r1 + 2048)

    r2 = (r2 >> 37) & 2040
    x = x ^ table_f(r2 + 4096)

    r3 = (r3 >> 29) & 2040
    x = x ^ table_f(r3 + 6144)

    r4 = (r4 >> 21) & 2040
    x = x ^ table_f(r4 + 8192)

    r5 = (r5 >> 13) & 2040
    x = x ^ table_f(r5 + 10240)

    r6 = (r6 >> 8) & 255
    x = x ^ table_f(8 * r6 + 12288)

    r7 = r7 & 255
    x = x ^ table_f(8 * r7 + 14336)

    return x

branch_2_orders = bytes.fromhex('''
    0f 07 04 00 09 08 03 0a 06 0b 05 0d 0e 01 0c 02 0f 05 08 0c 00 09 02 01 03 07 0e 06 0b 0a 0d 04 06 05 00 07 0c 00 0a 04 08 0f 01 0b 0d 09 02 0e 06 0b 02 05 04 03 08 01 01 07 0a 00 0d 0c 09 0e
    0d 07 0e 0f 0b 02 08 03 0c 05 09 01 00 04 06 0a 0d 09 02 06 0f 0b 0a 04 08 07 00 0c 05 03 01 0e 0c 09 0f 07 06 0f 03 0e 02 0d 04 05 01 0b 0a 00 0c 05 0a 09 0e 08 02 04 04 07 03 0f 01 06 0b 00
    0b 0f 04 08 02 0a 07 00 09 0d 06 01 0e 03 05 0c 0b 06 0a 05 08 02 0c 03 07 0f 0e 09 0d 00 01 04 09 06 08 0f 05 08 00 04 0a 0b 03 0d 01 02 0c 0e 09 0d 0c 06 04 07 0a 03 03 0f 00 08 01 05 02 0e
    01 00 0d 0f 09 0a 0b 0e 04 02 08 07 03 06 0c 05 01 08 0a 0c 0f 09 05 06 0b 00 03 04 02 0e 07 0d 04 08 0f 00 0c 0f 0e 0d 0a 01 06 02 07 09 05 03 04 02 05 08 0d 0b 0a 06 06 00 0e 0f 07 0c 09 03
    0a 08 04 0f 00 0b 01 06 0d 0c 07 09 03 0e 05 02 0a 07 0b 05 0f 00 02 0e 01 08 03 0d 0c 06 09 04 0d 07 0f 08 05 0f 06 04 0b 0a 0e 0c 09 00 02 03 0d 0c 02 07 04 01 0b 0e 0e 08 06 0f 09 05 00 03
    ''')

def branch_2(iv, khronos, query_sm3, body_md5_bytes, ts_bytes):
    n0 = (iv & 15 - 2) * 86
    iv_v0 = (n0 >> 15 & 0xff) + (n0 >> 8 & 0xff)

    t001 = [0x8980f29b, 0xeb549c7f, 0xb08726db, 0xd40cb5e6, 0xe8f559e4]

    n1 = t001[iv_v0]
    count_v1 = (n1 + khronos + 1) & 0xff
    count_v2 = (n1 + khronos) & 0xffffffff

    n0 = (count_v2 + 5) & 7

    pad = bytearray(8)
    seed = bytes([0x84, 0x96, 0x77, 0x9d, 0xd4, 0x15, 0x0b, 0xf8])
    for i in range(8):
        v = int.from_bytes(bytes([seed[i], seed[i]]), 'little')
        v = v >> n0
        pad[i] = v & 0xff

    data = query_sm3 + body_md5_bytes + ts_bytes + pad + bytes.fromhex('a0 01 00 00')

    idx = iv_v0 << 6
    ret = md5sum_v3(data, count_v2, branch_2_orders[idx:idx + 64], count_v1)

    return ret

def branch0_xor(data, base, di, tt03, round, x1, x2, x3, x4, x5, x6, x7, x8, x9, x10):
    d = data[:]

    for i in range(round):
        offset = base + i
        n0 = di[offset & 127]

        n1 = ((d[x3] ^ d[x4]) & d[x1]) ^ d[x3]

        n2 = rol(d[x1], 26) ^ rol(d[x1], 21) ^ rol(d[x1], 7)
        offset = offset & 63
        n3 = tt03[offset]

        n4 = (n0 + n1 + n2 + n3 + d[x5]) & 0xffffffff

        n5 = rol(d[x2], 30) ^ rol(d[x2], 19) ^ rol(d[x2], 10)
        n6 = (d[x2] & d[x6]) | ((d[x2] | d[x6]) & d[x7])
        n7 = n5 + n6

        o = d[x9]
        d[0], d[1], d[2], d[3], d[4], d[5], d[6], d[7] = d[7], d[0], d[1], d[2], d[3], d[4], d[5], d[6]
        d[x10] = (n7 + n4) & 0xffffffff
        d[x8] = (o + n4) & 0xffffffff
    return d

branch_1_table = None

def get_branch_1_table_f(iv_v0):
    global branch_1_table
    if branch_1_table is None:
        branch_1_table = _branch_one_bytes()

    table = branch_1_table[iv_v0 << 14:]
    def table_f(x):
        return int.from_bytes(table[x:x + 8], 'little')
    return table_f

def _varint(value: int) -> bytes:
    value = int(value)
    if value < 0:
        value &= (1 << 64) - 1
    result = bytearray()
    while value > 0x7F:
        result.append((value & 0x7F) | 0x80)
        value >>= 7
    result.append(value)
    return bytes(result)

def _sint(value: int, bits: int) -> int:
    # 正式 protobuf 编码规则：正数不先截断到有符号范围；
    # 这对 Medusa.rand 等可能大于 2**31 的 sint32 字段很重要。
    value = int(value)
    return (value << 1) if value >= 0 else (value << 1) ^ (~0)

def _proto_field(field: int, value: Any, kind: str) -> bytes:
    if value in (None, "", b"", 0, 0.0, False):
        return b""
    if kind == "sint32":
        return _varint((field << 3) | 0) + _varint(_sint(int(value), 32))
    if kind == "sint64":
        return _varint((field << 3) | 0) + _varint(_sint(int(value), 64))
    if kind == "float":
        return _varint((field << 3) | 5) + struct.pack("<f", float(value))
    if kind == "bytes":
        raw = bytes(value)
    elif kind == "string":
        raw = str(value).encode("utf-8")
    elif kind == "message":
        raw = bytes(value)
    else:
        raise ValueError(f"unknown protobuf field kind: {kind}")
    return _varint((field << 3) | 2) + _varint(len(raw)) + raw

def _proto(fields: list[tuple[int, Any, str]]) -> bytes:
    return b"".join(_proto_field(field, value, kind) for field, value, kind in fields)

def _encode_request() -> bytes:
    return _proto([
        (1, 111, "sint32"),
        (2, 10, "sint32"),
        (3, 694367, "sint32"),
        (5, 586952199, "sint32"),
    ])

def _encode_device(device: Mapping[str, Any]) -> bytes:
    fields = [
        (1, device.get("d1"), "sint32"), (2, device.get("collect_stat"), "sint32"),
        (3, device.get("aid"), "string"), (4, device.get("device_id"), "string"),
        (5, device.get("sec_device_token"), "string"), (6, device.get("app_version"), "string"),
        (7, device.get("battery"), "sint32"), (8, device.get("battery2"), "sint32"),
        (9, device.get("battery_health"), "sint32"), (10, device.get("battery_changed"), "sint32"),
        (11, device.get("network"), "string"), (12, device.get("tz"), "string"),
        (13, device.get("lan"), "string"), (14, device.get("cpu"), "sint32"),
        (15, device.get("resolution"), "string"), (16, device.get("sdcard"), "float"),
        (17, device.get("sdcard_used"), "float"), (18, device.get("memory"), "float"),
        (19, device.get("memory2"), "float"), (20, device.get("data"), "float"),
        (21, device.get("data_used"), "float"), (22, device.get("os_version"), "string"),
        (23, device.get("brightness"), "sint32"), (24, device.get("volume"), "sint32"),
        (25, device.get("ts"), "sint64"), (26, device.get("ts2"), "sint64"),
        (27, device.get("ts3"), "sint64"), (28, device.get("ts4"), "sint64"),
        (29, device.get("usb"), "sint32"), (30, device.get("hw_version"), "string"),
        (31, device.get("brand"), "string"), (32, device.get("board"), "string"),
        (33, device.get("product_name"), "string"), (34, device.get("product_device"), "string"),
        (35, device.get("product_manufacturer"), "string"), (36, device.get("hardware"), "string"),
        (38, device.get("unknown38"), "sint32"), (40, device.get("unknown40"), "sint32"),
    ]
    return _proto(fields)

def _encode_env(env: Mapping[str, Any]) -> bytes:
    fields = [
        (1, env.get("launch_time"), "sint32"), (2, env.get("unknown2"), "sint32"),
        (3, env.get("unknown3"), "sint32"), (5, env.get("unknown5"), "sint32"),
        (6, env.get("version"), "string"), (7, env.get("pid"), "sint32"),
        (12, _encode_device(env.get("device") or {}), "message"),
        (13, _proto([
            (1, (env.get("report") or {}).get("time"), "sint64"),
            (2, (env.get("report") or {}).get("state"), "sint32"),
            (4, (env.get("report") or {}).get("code"), "sint32"),
            (5, (env.get("report") or {}).get("times"), "sint32"),
            (6, (env.get("report") or {}).get("unknown6"), "sint32"),
        ]), "message"),
        (14, env.get("app_version"), "string"),
        (15, env.get("unknown15"), "sint32"), (16, env.get("unknown16"), "sint32"),
        (18, env.get("unknown18"), "sint32"), (19, env.get("unknown19"), "sint32"),
        (20, env.get("unknown20"), "sint32"), (21, env.get("unknown21"), "sint32"),
    ]
    return _proto(fields)

def _encode_medusa(values: Mapping[str, Any]) -> bytes:
    return _proto([
        (1, values.get("magic"), "bytes"), (2, values.get("version"), "sint32"),
        (3, values.get("rand"), "sint32"), (4, values.get("ms_app_id"), "string"),
        (5, values.get("device_id"), "string"), (6, values.get("license_id"), "string"),
        (7, values.get("app_version"), "string"), (8, values.get("sdk_version_str"), "string"),
        (9, values.get("sdk_version"), "sint32"), (10, values.get("xg_seed_bytes"), "bytes"),
        (12, values.get("time"), "sint32"), (13, values.get("query_body_ts_hash"), "bytes"),
        (14, values.get("query_sm3"), "bytes"), (15, _encode_request(), "message"),
        (16, values.get("sec_device_token"), "string"), (17, values.get("time2"), "sint32"),
        (18, values.get("lanusk_hash"), "bytes"), (19, values.get("query_body_hash_sm3"), "bytes"),
        (20, values.get("psk_version"), "string"), (21, values.get("call_type"), "sint32"),
        (23, _encode_env(values.get("env") or {}), "message"),
        (24, values.get("unknown24"), "string"), (26, values.get("original"), "string"),
    ])

def _json_body_md5(data: Any, data_type: str | None = None) -> str:
    """body 的 MD5(大写十六进制) —— X-SS-STUB 与 X-Gorgon 都以它为准。

    ★ 2026-11-12 修: content-type 判定必须**大小写/参数不敏感**。
      旧实现只认字面量 "application/json; charset=UTF-8"; 调用方传
      "application/json; charset=utf-8"(小写, 官方 App 就是这个写法) 或
      "application/json" 时, 会静默退化成 urlencode(dict) —— SS-STUB 与 Gorgon
      同时算错, 上游只回 200 + 0 字节, 表现与"接口被下线"完全一样, 极难定位。
    """
    if not data:
        return ""
    if isinstance(data, str):
        raw = data.encode("utf-8")
    elif isinstance(data, bytes):
        raw = data
    elif "json" in str(data_type or "").lower():
        raw = json.dumps(data, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
    else:
        raw = urlencode(data).encode("utf-8")
    return hashlib.md5(raw).hexdigest().upper()

def _url_encode(value: Mapping[str, Any]) -> str:
    return urlencode(value).replace("+", "%20").replace("%2A", "*")

def _get_params_encrypturl(url: str, params: Mapping[str, Any], devices: Mapping[str, Any]) -> tuple[str, dict[str, Any]]:
    result = dict(params)
    for key, value in devices.items():
        if key in result:
            result[key] = value
        elif key == "device_id" and "did" in result:
            result["did"] = value
    result["ts"] = int(time.time())
    result["_rticket"] = int(time.time() * 1000)
    return url.split("?", 1)[0] + "?" + _url_encode(result), result

def _xg_rc4(data: bytes, key: bytes) -> bytearray:
    table = list(range(256))
    j = 0
    for i in range(256):
        j = (j + table[i] + key[i % len(key)]) % 256
        table[i] = table[j]
    i = j = 0
    result = bytearray(len(data))
    for index, value in enumerate(data):
        i = (i + 1) & 0xFF
        x = table[i]
        j = (j + x) & 0xFF
        y = table[j]
        # 保持正式基线的 RC4 变体：这里只覆盖 S[i]，不交换 S[j]。
        table[i] = y
        result[index] = value ^ table[(y + y) & 0xFF]
    return result

def _reverse_bits(value: int) -> int:
    return int(f"{value:08b}"[::-1], 2)

def _encrypt_gorgon(body: Any, query: str, khronos: int, xg_rand: int, data_type: str) -> str:
    body_md5 = _json_body_md5(body, data_type).lower() if body else ""
    data = bytearray(hashlib.md5(query.encode()).digest()[:4])
    data += bytes.fromhex(body_md5)[:4] if body_md5 else b"\0\0\0\0"
    data += b"\0\0\0\0" + (67503104).to_bytes(4, "little") + khronos.to_bytes(4, "big")
    key = bytes((0x4A, 320 & 0xFF, 0x16, (xg_rand >> 8) & 0xFF, 0x47, 0x6C, 1, xg_rand & 0xFF))
    result = _xg_rc4(data, key)
    for index, value in enumerate(result):
        value = ((value >> 4) | (value << 4)) & 0xFF
        following = result[index + 1] if index + 1 < len(result) else result[0]
        result[index] = (~(_reverse_bits(following ^ value) ^ 20)) & 0xFF
    return (b"\x84\x04" + xg_rand.to_bytes(2, "little") + (320).to_bytes(2, "little") + result).hex()

def _ror64(value: int, count: int) -> int:
    count %= 64
    return ((value >> count) | (value << (64 - count))) & 0xFFFFFFFFFFFFFFFF

def _encrypt_helios(khronos: int, rand_value: int = 0) -> str:
    value = rand_value or random.randint(0, 0xFFFFFFFF)
    seed = value.to_bytes(4, "little") + b"8662"
    digest = hashlib.md5(seed).digest()
    keys = b"".join(f"{item:02x}".encode() for item in digest)
    table = [int.from_bytes(keys[:8], "little")]
    words = [int.from_bytes(keys[i:i + 8], "little") for i in range(0, 32, 8)]
    first, second = words[0], words[1]
    words = words[2:]
    for index in range(0x22):
        value2 = _ror64(second, 8)
        value2 = (value2 + first) & 0xFFFFFFFFFFFFFFFF
        value2 = (value2 ^ index) & 0xFFFFFFFFFFFFFFFF
        words.append(value2)
        value2 ^= _ror64(first, 61)
        value2 &= 0xFFFFFFFFFFFFFFFF
        table.append(value2)
        first, second = value2, words.pop(0)
    raw = (f"{khronos}-1588093228-8662").encode()
    pad = 16 - len(raw) % 16
    raw += bytes([pad]) * pad
    output = bytearray()
    for offset in range(0, len(raw), 16):
        left = int.from_bytes(raw[offset:offset + 8], "little")
        right = int.from_bytes(raw[offset + 8:offset + 16], "little")
        for index in range(0x22):
            right = (table[index] ^ (left + _ror64(right, 8))) & 0xFFFFFFFFFFFFFFFF
            left = (right ^ _ror64(left, 61)) & 0xFFFFFFFFFFFFFFFF
        output += left.to_bytes(8, "little") + right.to_bytes(8, "little")
    return base64.b64encode(value.to_bytes(4, "little") + output).decode()

def _gen_medusa_proto(url: str, url_params: Mapping[str, Any], devices: Mapping[str, Any], data: Any, khronos: int, data_type: str) -> tuple[bytes, bytes, bytes]:
    body_md5 = _json_body_md5(data, data_type).lower() if data else ""
    body_md5_bytes = bytes.fromhex(body_md5) if body_md5 else bytes(16)
    ts_bytes = khronos.to_bytes(4, "little")
    query = url.split("?", 1)[1] if "?" in url else ""
    query_sm3 = SM3(query).digest()
    query_body_hash = SM3(query.encode() + body_md5_bytes + b"none").digest()
    device_id = str(devices.get("device_id", url_params.get("device_id", url_params.get("did", ""))))
    version_name = str(devices.get("version_name", url_params.get("version_name", "7.1.3.32")))
    device_model = str(devices.get("device_model", url_params.get("device_type", "")))
    brand = str(devices.get("device_brand", url_params.get("device_brand", "")))
    sec_device_token = str(devices.get("sec_device_token") or "")
    device_sec_device_token = str(devices.get("device_sec_device_token") or "")
    proto_rand = random.randint(0, 0xFFFFFFFF)
    launch_time = random.randint(100, 120)
    process_id = random.randint(10001, 12000)
    # 这些字段是正式签名实现中的固定环境采样值，不是用户设备标识。
    report_ts = 1728388016635
    report_time = int(time.time())
    device = {
        "d1": 1, "collect_stat": 2, "aid": "8662", "device_id": device_id,
        "sec_device_token": device_sec_device_token,
        "app_version": "!noperm!", "battery": -888888, "battery2": -888888,
        "battery_health": 3, "battery_changed": -888888, "network": "!notset!",
        "tz": "Asia/Shanghai,8", "lan": "zh_CN", "cpu": 4,
        "sdcard": 255.24993896484375, "sdcard_used": 35.58599090576172,
        "memory": 3.467449188232422, "memory2": 3.467449188232422,
        "data": 255.1754913330078, "data_used": 42.17544174194336,
        "os_version": str(devices.get("os_version", url_params.get("os_version", ""))),
        "brightness": 41, "volume": 36, "ts": report_ts, "ts2": report_ts,
        "ts3": report_ts, "ts4": report_ts + 2, "usb": -1, "hw_version": device_model,
        "brand": brand, "board": device_model, "product_name": device_model,
        "product_device": str(devices.get("device_manufacturer", brand)),
        "product_manufacturer": brand, "hardware": brand, "unknown38": 31,
    }
    env = {
        "launch_time": launch_time, "unknown2": 146331399,
        "unknown3": 146331396, "unknown5": 7, "version": "v04.06.04.03-bugfix",
        "pid": process_id, "device": device,
        "report": {"time": report_time, "state": -2, "code": 200, "times": 0, "unknown6": 0},
        "app_version": version_name,
    }
    values = {
        "magic": b"\xf7\xe8_\xfa\xd7\xd7\xdc;\xd6*\xc8pW\xcfa\x18",
        "version": 3, "rand": proto_rand, "ms_app_id": "8662",
        "device_id": device_id, "license_id": "1588093228", "app_version": version_name,
        "sdk_version_str": "v04.06.04-ml-android", "sdk_version": 67503104,
        "xg_seed_bytes": (320).to_bytes(8, "little"), "time": khronos,
        "query_body_ts_hash": hash_f13(query_sm3, body_md5_bytes, ts_bytes, khronos),
        "query_sm3": query_sm3[:6], "sec_device_token": sec_device_token, "time2": khronos,
        "lanusk_hash": b"", "query_body_hash_sm3": query_body_hash, "psk_version": "none",
        "call_type": 312, "env": env,
        "unknown24": '{"cmr":16777216,"cmr2":16777216,"un_h":1879194040,"vpn":0,"kd":0,"fkd":3672518972,"pd":-1872573247,"dyn":"","do":0,"tk":true}',
    }
    return _encode_medusa(values), query_sm3, hash_f13(query_sm3, body_md5_bytes, ts_bytes, khronos)

def _xmxor_two(data: bytes, key: bytes) -> bytearray:
    encoded = bytearray(len(data))
    for index, value in enumerate(data):
        position = (index * 4) & 28
        d0, d1 = key[position], key[position + 1]
        d2 = (rl8(value, 4) + d0) ^ d1
        d2 = rl8((~d2) & 0xFF, 3)
        d2 = ((d2 + d1) & 0xFF) ^ d0
        encoded[-index - 1] = (~d2) & 0xFF
    return encoded

def _xmxor(data: bytes, key: bytes) -> bytearray:
    value = _xmxor_two(data, key)
    last_flag = value[-1] ^ value[-2]
    data0 = value[0]
    value[0] = (~last_flag + value[0]) & 0xFF
    value[1] = ((value[0] ^ value[-1] ^ 254) + value[1]) & 0xFF
    value[2] = (value[2] + ((last_flag - data0) ^ rl8(value[1], 3) ^ 2)) & 0xFF
    for index in range(len(value) - 4):
        temp = rl8(value[index + 2], 3) ^ value[index + 1] ^ (index + 3)
        value[index + 3] = (~temp + value[index + 3]) & 0xFF
    value[-1] ^= value[-2]
    value[0] = ((value[0] ^ value[1]) + sum(value[1:])) & 0xFF
    return value

def _gen_medusa(url: str, url_params: Mapping[str, Any], devices: Mapping[str, Any], data: Any, khronos: int, data_type: str) -> str:
    config_key = b"\xf1Y3vvn\xa9\x8d4\xf3\x1b\x05z\x9d[\xe4"
    config_iv = b"\x1f\xe1\t\xa4\x12R\x83\xf4\x18\xde\x9e\x05\x1a\x96\x9e\x12"
    sign_key = b"\x8e\xbd\xfa8\x06\xec\xc5\xce\xe7\x94#\xe6\x02\x9e\xd8%@\xbc\"\x18\xbb~\xae\xf7\x1c\xb6\x91\xf7\xaa\x8a\xa2\xf5"
    proto, query_sm3, body_sm3 = _gen_medusa_proto(url, url_params, devices, data, khronos, data_type)
    hash_rand = random.randint(0, 0xFFFFFFFF)
    xm_rand = random.randint(0, 0xFFFFFFFF)
    key, seed = get_key_hash(sign_key, hash_rand)
    mixed = _xmxor(proto, key)
    mixed = (320).to_bytes(8, "little") + mixed
    mixed = bytearray(mixed[::-1])
    for index in range(len(mixed)):
        mixed[index] ^= seed[~index & 3]
    hash_bytes = hash_rand.to_bytes(4, "little")
    check_bit = ((query_sm3[0] & 63) << 14) | 0x18000001 | ((body_sm3[0] & 63) << 8)
    mixed = b"\x35" + xm_rand.to_bytes(4, "little") + check_bit.to_bytes(4, "little") + mixed + hash_bytes[2:]
    mixed = AES_V3(config_key, khronos).encrypt(mixed, config_iv)
    version = bytes.fromhex("03 00 00 00 f7 e8 5f fa d7 d7 dc 3b d6 2a c8 70 57 cf 61 18")
    version_or = b"".join((int.from_bytes(version[i:i + 4], "little") ^ khronos).to_bytes(4, "little") for i in range(0, 20, 4))
    return base64.b64encode(version_or + hash_bytes[:2] + (256).to_bytes(2, "little") + mixed).decode()

# ============================================================================
# ★★ 设备身份注册(2026-10-31 复盘: 这才是旧通道「空 video_model」的真正原因)
# ----------------------------------------------------------------------------
# 实测结论(桌面参考实现 + 本轮复测一致):
#   未注册的随机 18 位 device_id 调 multi_video_model 一律返回
#   {"code":0,"data":{}} —— 也就是此前误判成"通道被封杀"的空 200;
#   而先 POST log.snssdk.com/service/2/device_register 注册一台真实设备,
#   用拿回来的 device_id/install_id 再签名, 立刻返回真实 video_model
#   (实测 24696 字节, 含 1080/720 档 + spade 密钥材料)。
#   → 通道从未被封, 缺的只是注册这一步; 注册过之后第 4 集起同样能取到地址,
#     官网 play-info 的「每剧仅前 3 集」限制在 App 通道上不存在。
# ============================================================================
_HG_DEVICE_LOCK = threading.RLock()
#   x_tt_dt: 即 device_register 响应里的 device_token —— 请求头 x-tt-dt 的唯一合法来源。
#   早期版本只存 device_id/install_id, 把 device_token 丢了, 导致 x-tt-dt 恒为 ""
#   (2026-11-11 复测: 注册响应根级确有 device_token, 125 字符, AAA 开头)。
_HG_DEVICE_STATE: dict = {
    "device_id": "", "install_id": "", "x_tt_dt": "", "registered": False}
_HG_DEVICE_REGISTER_URL = "https://log.snssdk.com/service/2/device_register/"
_HG_DEVICE_FILE = "_hg_device.json"
# ★ 2026-11-16 新增: **有界备用身份池**(结构借鉴 PC 链路的 SpareDevice 池, §3.22 一①)
#   设计要点(与 PC 一致, 但实现自写):
#     - 主身份与备用身份**分开持久化**, 备身**不覆盖**主身份
#     - 空响应时**先切备身**(不反复重注册主身份) —— 重注册会打服务端限流, 反而更糟
#     - 池有上限且带时间戳, 避免无限注册
_HG_SPARE_FILE = "_hg_spare_devices.json"
_HG_SPARE_POOL: list[dict] = []
_HG_SPARE_MAX = 3
_HG_SPARE_MIN_INTERVAL = 20.0     # 两次备身注册之间的最小间隔(秒), 防被限流


def _hg_device_file() -> str:
    try:
        return os.path.join(_hg_cache_dir(), _HG_DEVICE_FILE)
    except Exception:
        return ""


def _hg_spare_file() -> str:
    try:
        return os.path.join(_hg_cache_dir(), _HG_SPARE_FILE)
    except Exception:
        return ""


def _hg_spare_load() -> list[dict]:
    """读备用身份池(跨进程复用)。损坏/缺失一律当空池, 绝不抛。"""
    path = _hg_spare_file()
    if not path or not os.path.isfile(path):
        return []
    try:
        with open(path, "r", encoding="utf-8") as fh:
            data = json.load(fh)
        items = data if isinstance(data, list) else []
        out: list[dict] = []
        for item in items:
            if not isinstance(item, Mapping):
                continue
            did = str(item.get("device_id") or "")
            iid = str(item.get("install_id") or "")
            if did.isdigit() and iid.isdigit() and did != "0" and iid != "0":
                out.append({"device_id": did, "install_id": iid,
                            "x_tt_dt": str(item.get("x_tt_dt") or ""),
                            "at": float(item.get("at") or 0.0),
                            "used": int(item.get("used") or 0)})
        return out[:_HG_SPARE_MAX]
    except Exception:
        return []


def _hg_spare_save(pool: list[dict]) -> None:
    path = _hg_spare_file()
    if not path:
        return
    try:
        tmp = path + ".tmp"
        with open(tmp, "w", encoding="utf-8") as fh:
            json.dump(list(pool)[:_HG_SPARE_MAX], fh)
        os.replace(tmp, path)
    except Exception:
        pass


def _hg_spare_take() -> dict | None:
    """取一个备用身份(优先最久没用过的); 没有可用备身返回 None。
    ★ **不注册新设备** —— 注册由调用方按需触发, 且要过最小间隔。"""
    with _HG_DEVICE_LOCK:
        pool = list(_HG_SPARE_POOL)
    if not pool:
        return None
    pool.sort(key=lambda item: (int(item.get("used") or 0), float(item.get("at") or 0.0)))
    chosen = pool[0]
    chosen["used"] = int(chosen.get("used") or 0) + 1
    with _HG_DEVICE_LOCK:
        for index, item in enumerate(_HG_SPARE_POOL):
            if item.get("device_id") == chosen.get("device_id"):
                _HG_SPARE_POOL[index] = chosen
                break
        _hg_spare_save(list(_HG_SPARE_POOL))
    return {"device_id": str(chosen.get("device_id") or ""),
            "install_id": str(chosen.get("install_id") or ""),
            "x_tt_dt": str(chosen.get("x_tt_dt") or ""),
            "registered": True}


def _hg_spare_add(devices: Mapping[str, Any]) -> None:
    """把一个已注册身份收进备用池(不覆盖主身份)。"""
    did = str(devices.get("device_id") or "")
    iid = str(devices.get("install_id") or "")
    if not (did.isdigit() and iid.isdigit()):
        return
    with _HG_DEVICE_LOCK:
        pool = [item for item in _HG_SPARE_POOL
                if item.get("device_id") != did and item.get("install_id") != iid]
        pool.append({"device_id": did, "install_id": iid,
                     "x_tt_dt": str(devices.get("x_tt_dt") or ""),
                     "at": time.time(), "used": 0})
        pool.sort(key=lambda item: float(item.get("at") or 0.0))
        _HG_SPARE_POOL[:] = pool[-_HG_SPARE_MAX:]
        _hg_spare_save(list(_HG_SPARE_POOL))


def _hg_spare_register() -> dict | None:
    """注册一台**备用**设备并入池(带最小间隔保护)。失败返回 None。
    ★ 主身份不动 —— 备身只是「第二个自己的设备」, 绝不覆盖主设备(§3.22 步 4)。"""
    with _HG_DEVICE_LOCK:
        last = max((float(item.get("at") or 0.0) for item in _HG_SPARE_POOL), default=0.0)
    if last and (time.time() - last) < _HG_SPARE_MIN_INTERVAL:
        return None
    registered = _register_device_pair()
    if registered is None:
        return None
    _hg_spare_add(registered)
    return registered


def _hg_device_load() -> dict | None:
    """读上次注册成功的身份(跨进程复用, 省掉每次冷启动 0.6s 注册)。
    ★ device_token 必须一起读回: 它与 device_id/install_id 是**绑定**的,
      换了设备号还沿用旧 token 会被服务端判为不匹配, 反而更糟。"""
    path = _hg_device_file()
    if not path or not os.path.isfile(path):
        return None
    try:
        with open(path, "r", encoding="utf-8") as fh:
            data = json.load(fh)
        did = str(data.get("device_id") or "")
        iid = str(data.get("install_id") or "")
        if did.isdigit() and iid.isdigit() and did != "0" and iid != "0":
            return {"device_id": did, "install_id": iid,
                    "x_tt_dt": str(data.get("device_token") or ""),
                    "registered": True}
    except Exception:
        pass
    return None


def _hg_device_save(did: str, iid: str, dtok: str = "") -> None:
    path = _hg_device_file()
    if not path:
        return
    try:
        tmp = path + ".tmp"
        with open(tmp, "w", encoding="utf-8") as fh:
            json.dump({"device_id": did, "install_id": iid,
                       "device_token": str(dtok or "")}, fh)
        os.replace(tmp, path)
    except Exception:
        pass


def _register_device_pair() -> dict | None:
    """注册一台真实设备, 返回身份字典; 失败返回 None。
    字段: device_id / install_id / x_tt_dt(= device_token, 可能为空串) / registered
    ★ x_tt_dt 与 device_id 一一对应, 必须**同一次注册**一起取走, 不可事后补齐。"""
    try:
        import uuid as _uuid
        openudid = "".join(random.choice("0123456789abcdef") for _ in range(16))
        header = {
            "display_name": "红果免费短剧", "aid": 8662, "app_version": "7.1.3.32",
            "version_code": 71332, "manifest_version_code": 71332,
            "update_version_code": 71332, "channel": "update_64",
            "package": "com.phoenix.read", "app_language": "zh", "os": "Android",
            "os_version": "16", "os_api": 36, "device_model": "25053RT47C",
            "device_brand": "Redmi", "device_manufacturer": "Xiaomi",
            "cpu_abi": "arm64-v8a", "density_dpi": 520,
            "display_density": "xxhdpi", "resolution": "2772x1280", "language": "zh",
            "timezone": 8, "access": "wifi", "openudid": openudid,
            "clientudid": str(_uuid.uuid4()), "cdid": str(_uuid.uuid4()),
            "region": "CN", "tz_name": "Asia/Shanghai", "tz_offset": 28800,
            "sim_region": "cn", "device_platform": "android",
            "not_request_sender": 0, "is_system_app": 0, "sdk_flavor": "china",
            "rom": "OS2.0", "rom_version": "BP2A.250605.031.A3",
        }
        body = json.dumps(
            {"magic_tag": "ss_app_log", "header": header,
             "_gen_time": int(time.time() * 1000)},
            ensure_ascii=False,
        ).encode("utf-8")
        qs = urlencode({"req_id": str(_uuid.uuid4()), "_rticket": int(time.time() * 1000)})
        resp = _gpost(
            _HG_DEVICE_REGISTER_URL + "?" + qs,
            data=body,
            headers={
                "User-Agent": APP_UA,
                "Accept": "application/json",
                "Content-Type": "application/json; charset=utf-8",
            },
            timeout=20,
        )
        _st = getattr(resp, "status_code", 0)
        _rb = bytes(getattr(resp, "content", b"") or b"")
        _hg_sd("REGISTER RESP status=%s len=%d head=%r" % (_st, len(_rb), _rb[:80]))
        if _st != 200:
            return None
        data = json.loads(resp.content.decode("utf-8", "replace"), strict=False)
        did = str(data.get("device_id_str") or data.get("device_id") or "")
        iid = str(data.get("install_id_str") or data.get("install_id") or "")
        # x-tt-dt 的唯一来源: 注册响应根级 device_token。
        # 注意不是 sec_device_token —— 该字段在 device_register 响应中并不存在。
        dtok = str(data.get("device_token") or "")
        if did.isdigit() and iid.isdigit() and did != "0" and iid != "0":
            _hg_sd("REGISTER OK did=...%s iid=...%s dtok=%s" % (did[-6:], iid[-6:], bool(dtok)))
            return {"device_id": did, "install_id": iid, "x_tt_dt": dtok,
                    "registered": True}
        _hg_sd("REGISTER BAD did=%r iid=%r" % (did[:12], iid[:12]))
    except Exception as _e:
        _hg_sd("REGISTER EXC %r" % (str(_e)[:100],))
        pass
    return None


def _rotate_stream_device() -> dict[str, str]:
    """注册一台新设备并写入身份表。
    ★ 注册失败(常见于短时间多次注册被限流)时**沿用现有已注册身份**,
      绝不返回未注册的随机号 —— 随机号调 video_model 恒空, 等于白跑一趟。
    ★ 2026-11-16: 注册成功后**主身份不覆盖备身池**, 但会把新设备收进备身池
      (备身 = 自己的第二台设备, 供空响应时切换; 见 §3.22 步 4)。"""
    registered = _register_device_pair()
    if registered is not None:
        _hg_device_save(registered["device_id"], registered["install_id"],
                        registered.get("x_tt_dt", ""))
        with _HG_DEVICE_LOCK:
            _HG_DEVICE_STATE.update(registered)
        # 把这台设备留一份在备身池里(下次空响应可直接切, 免去再注册)
        _hg_spare_add(registered)
        return dict(registered)
    with _HG_DEVICE_LOCK:
        cur = dict(_HG_DEVICE_STATE)
    if cur.get("registered") and cur.get("device_id") and cur.get("install_id"):
        return {"device_id": str(cur["device_id"]),
                "install_id": str(cur["install_id"]),
                "x_tt_dt": str(cur.get("x_tt_dt") or ""), "registered": True}
    did = str(random.randint(10 ** 17, 10 ** 18 - 1))
    iid = str(random.randint(10 ** 17, 10 ** 18 - 1))
    with _HG_DEVICE_LOCK:
        _HG_DEVICE_STATE.update(
            {"device_id": did, "install_id": iid, "x_tt_dt": "", "registered": False})
    return {"device_id": did, "install_id": iid, "x_tt_dt": "", "registered": False}


def _ensure_registered_pair() -> dict[str, str]:
    """取已注册身份: 内存命中 > 磁盘缓存 > 现注册一次。"""
    with _HG_DEVICE_LOCK:
        if (_HG_DEVICE_STATE.get("registered") and _HG_DEVICE_STATE.get("device_id")
                and _HG_DEVICE_STATE.get("install_id")):
            return {"device_id": str(_HG_DEVICE_STATE["device_id"]),
                    "install_id": str(_HG_DEVICE_STATE["install_id"]),
                    "x_tt_dt": str(_HG_DEVICE_STATE.get("x_tt_dt") or ""),
                    "registered": True}
    cached = _hg_device_load()
    if cached is not None:
        # ★ 初始化备用身份池(跨进程复用; 池空则后续按需注册)
        with _HG_DEVICE_LOCK:
            if not _HG_SPARE_POOL:
                _HG_SPARE_POOL[:] = _hg_spare_load()
        if not cached.get("x_tt_dt"):
            # 旧版本缓存只存了设备号, 没有 device_token(token 与设备号绑定, 无法事后补)。
            # → 重新注册一台带 token 的设备; 注册被限流时退回原身份, 至少不中断播放。
            fresh = _rotate_stream_device()
            if fresh.get("registered"):
                cached = fresh
        with _HG_DEVICE_LOCK:
            _HG_DEVICE_STATE.update(cached)
        return {"device_id": cached["device_id"], "install_id": cached["install_id"],
                "x_tt_dt": str(cached.get("x_tt_dt") or ""), "registered": True}
    return _rotate_stream_device()


def _fresh_devices():
    """兼容旧调用点: 返回一对**已注册**的设备号(注册失败才退回随机号)。
    ★ 绝不能返回未注册的随机号 —— 那样 video_model 恒空(见上方复盘)。"""
    pair = _ensure_registered_pair()
    return pair["device_id"], pair["install_id"]

# ============================================================================
# ★ 2026-11-16 新增: **版本化签名适配器** + **gzip 单次压缩一致性**
# ----------------------------------------------------------------------------
# 借鉴的是 PC 链路的**结构**(§3.22 一②「版本化适配器 + 签名前置自检」), 不是算法:
#   PC = XGorgonV5 / BuildMedusaV5 / HeliosFor / F13 VM / 派生密钥, 随服务端版本迭代;
#   本插件当前是**单一 V4 实现**(_gen_medusa 等), 服务端升代际后一律 200/0B 空包
#   (22:56 实测: 6 主机 × 2 端点 = 12 组合全空包, 与 §3.12 现象一致)。
#   → 这里把签名包成「可插拔适配器 + 版本号 + 自检」, 便于自有实现在不改动调用方
#     的前提下跟上服务端代际; **不预埋任何密钥/算法**(合规 §3.22 路线 D)。
# ============================================================================
_HG_SIGN_VERSION = "V4"          # 当前实现的签名代际
_HG_SIGN_ADAPTERS: dict = {}      # {"V4": fn, "V5": fn, ...} 由后续自有实现注册


def _hg_sign_register(version: str, fn) -> None:
    """注册一个签名代际实现。fn(url, params, devices, data, header) -> (headers, url)"""
    _HG_SIGN_ADAPTERS[str(version)] = fn


def _hg_sign_available(version: str | None = None) -> list[str]:
    if version:
        return [version] if version in _HG_SIGN_ADAPTERS else []
    return sorted(_HG_SIGN_ADAPTERS)


def _hg_sign_preview(url: str, params: Mapping[str, Any], devices: Mapping[str, Any],
                     data: Any, header: Mapping[str, Any]) -> tuple[dict[str, str], str]:
    """签名前置自检: 先算一遍签名并检查必需头是否齐全, 再决定是否真的发请求。
    ★ 目的是「早失败」—— 签名算不出来就别白跑一次网络请求(§3.22 一③)。"""
    headers, signed_url = _core_sixgod(url, params, devices, data, header)
    required = ("x-gorgon", "x-argus", "x-ladon", "x-khronos", "x-helios", "x-medusa")
    missing = [k for k in required if not headers.get(k)]
    if missing:
        raise HongguoPluginError("签名自检失败, 缺头: %s" % ",".join(missing))
    return headers, signed_url


# ★ gzip 请求体开关(默认开)。关掉则回退明文 JSON(保持与改动前完全一致的请求形态)。
#   开启的理由: §3.24 步 2 要求「请求只压缩一次, 签名与发送同一份 gzip 字节」;
#   官方 App 与 0.27.3 都是 GZIP body(§3.15 第 739 行)。
#   但服务端当前对本身份链一律空包(§3.12), **无法据此证明 gzip 一定被接受**,
#   故保留开关, 一旦发现 gzip 形态被拒, 置 False 即可立即回退, 无需改代码。
_HG_GZIP_BODY = True


def _hg_gzip_once(payload: Mapping[str, Any]) -> tuple[bytes, str]:
    """★ 请求体**只压缩一次**, 并返回 (压缩后字节, Content-Encoding)。
    铁律(§3.24 步 2): **签名与实际发送必须是同一份字节** —— 若签名吃的是压缩前 JSON、
    而发送的是压缩后字节, 服务端必然判签名不符 => 空包。
    所以: 先压缩 -> 把**压缩后的字节**交给签名层 -> 再把**同一份字节**发出去。
    返回 (bytes, 'gzip') 或 (bytes, '') (无需压缩时)。"""
    raw = json.dumps(payload, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
    if not _HG_GZIP_BODY:
        return raw, ""
    try:
        import gzip as _gz
        buf = _gz.compress(raw, 6)
    except Exception:
        return raw, ""
    return buf, "gzip"


# ===== 2026-11-18 移植自 PY源/红果修复.py：签名组合自适应（第4集能播真因）=====
# 真因：sixgod 发的六神全套(ladon/argus/gorgon/helios/medusa/tt-dt)被视频接口拒；
#       hiker_medusa 只发 ladon/argus + 单独 x-medusa，回 19KB 真数据。
_SIGN_LOCK = threading.Lock()
_SIGN_PREF: dict[str, str | None] = {"mode": None}
_SIGN_MODES = ("hiker_medusa", "hiker", "sixgod")


def _sign_modes_ordered() -> tuple[str, ...]:
    """自适应签名顺序：最近一次成功的模式下次先试。默认 hiker_medusa 优先。"""
    with _SIGN_LOCK:
        pref = _SIGN_PREF["mode"]
    if pref in _SIGN_MODES:
        return (pref,) + tuple(m for m in _SIGN_MODES if m != pref)
    return _SIGN_MODES


def _sign_pref_mark(mode: str) -> None:
    with _SIGN_LOCK:
        _SIGN_PREF["mode"] = mode


def _hiker_query(params: Mapping[str, Any]) -> str:
    """海阔 hgPhxQuery() 等价实现：原样拼接，不做 URL 编码（resolution 里的 * 保留字面）。"""
    return "&".join("%s=%s" % (k, v) for k, v in params.items())


def _core_sixgod(url: str, params: Mapping[str, Any], devices: Mapping[str, Any], data: Any, header: Mapping[str, Any]) -> tuple[dict[str, str], str]:
    """六神签名唯一入口: 先给用户让路, 再持签名闸门, 然后才是真正的计算。

    ★ 2026-11-19(见 TVBox 指南附录二 #19):
      1) 让路: 预取线程(_HG_SF_TLS.on)在**算签名前**先睡一会, 把 CPU 让给
         正在点播的用户那一路。签名是纯 CPU(QuickJS), 用户那一路实测
         0.06s -> 1.26s, 全是被预取抢的。
      2) 闸门: 预取线程(分季探测走 _hg_api_call / App 详情 POST)与用户那一路
         用同一把锁, 签名不会并发抢 CPU。闸门只包住**计算**, 不包住随后的
         网络 POST —— 那是等 I/O, 占着闸门只会白拖别人。
    """
    try:
        _hg_sf_yield_check()
    except Exception:
        pass
    _sg_ok = False
    try:
        _sg_ok = _HG_SIGN_LOCK.acquire(timeout=8.0)
    except Exception:
        _sg_ok = False
    try:
        return _core_sixgod_inner(url, params, devices, data, header)
    finally:
        if _sg_ok:
            try:
                _HG_SIGN_LOCK.release()
            except Exception:
                pass


def _core_sixgod_inner(url: str, params: Mapping[str, Any], devices: Mapping[str, Any], data: Any, header: Mapping[str, Any]) -> tuple[dict[str, str], str]:
    data_type = str(header.get("content-type", header.get("Content-Type", "")))
    xg_rand = random.randint(0, 0xFFFF)
    encrypted_url, url_params = _get_params_encrypturl(url, params, devices)
    khronos = int(time.time())
    encoded_query = _url_encode(url_params)
    # ★ 2026-11-12 修: x-argus / x-ladon 旧值是 base64(4 字节时间戳) —— 只有 8 字符的
    #   **占位串**, 不是有效签名。同文件里的弹幕通道 (_dm_sign_headers) 用的是真实实现
    #   (_dm_argus_sign = SM3+SIMON+AES-CBC 的 argus 551 封装; _dm_ladon_encrypt = Ladon
    #   的 64 位轮), 实测能被 fqnovel 上游接受。这里改为复用真实实现, 两条通道口径统一。
    #   任何异常都退回旧占位 —— 签名细节绝不能把取数链路带崩。
    stub_hex = ""
    if data:
        try:
            stub_hex = _json_body_md5(data, data_type)
        except Exception:
            stub_hex = ""
    try:
        argus_value = _dm_argus_sign(
            encoded_query, stub_hex, khronos, _DM_SIGN_AID, _DM_SIGN_LICENSE,
            str(devices.get("device_id") or ""),
            str(devices.get("install_id") or devices.get("iid") or ""))
    except Exception:
        argus_value = base64.b64encode(khronos.to_bytes(4, "little")).decode()
    try:
        ladon_value = _dm_ladon_encrypt(
            khronos, _DM_SIGN_LICENSE, _DM_SIGN_AID,
            bytes(random.getrandbits(8) for _ in range(4)))
    except Exception:
        ladon_value = base64.b64encode(khronos.to_bytes(4, "big")).decode()
    values = {
        "khronos": str(khronos),
        "ladon": ladon_value,
        "argus": argus_value,
        "gorgon": _encrypt_gorgon(data, encoded_query, khronos, xg_rand, data_type),
        "helios": _encrypt_helios(khronos, 0),
        "medusa": _gen_medusa(encrypted_url, url_params, devices, data, khronos, data_type),
    }
    signs = {
        "x-ladon": values["ladon"], "x-khronos": values["khronos"],
        "x-argus": values["argus"], "x-gorgon": values["gorgon"],
        "x-helios": values["helios"], "x-medusa": values["medusa"],
    }
    if data:
        signs["x-ss-stub"] = stub_hex or _json_body_md5(data, data_type)
    result_headers = {str(key).lower(): str(value) for key, value in header.items()}
    result_headers.update(signs)
    if devices.get("ua"):
        result_headers["user-agent"] = str(devices["ua"])
    result_headers["x-tt-dt"] = str(devices.get("x_tt_dt", ""))
    return result_headers, encrypted_url

def _device_config(config: Mapping[str, Any]) -> dict[str, str]:
    device_id = _text(config.get("device_id"))
    install_id = _text(config.get("install_id"))
    if not device_id or not install_id:
        raise HongguoPluginError("缺少红果 device_id/install_id 配置")
    # 2026-11-18: 不套用 _HG_DEVICE_STATE 的 x_tt_dt 兜底。真机实证: 取流成功的
    # 请求 x_tt_dt 为空(随机设备不带 token); 兜底翻出旧 token 会使签名失配->空包。
    x_tt_dt = _text(config.get("x_tt_dt"))
    return {
        "device_id": device_id, "iid": install_id, "install_id": install_id,
        "device_brand": "Redmi", "device_model": "25053RT47C", "device_type": "25053RT47C",
        "device_manufacturer": "Xiaomi", "os_version": "16", "version_name": "7.1.3.32",
        "x_tt_dt": x_tt_dt,
        "sec_device_token": _text(config.get("sec_device_token")),
        "device_sec_device_token": _text(config.get("device_sec_device_token")),
        "ua": APP_UA,
    }

# ==================== 第三通道: 短剧 feed 接口 (2026-11-11) ====================
# 这 6 条接口的响应结构没有公开文档, 且不同版本会套不同外层, 故一律用**深度遍历**取字段,
# 不写死路径; 取不到就当兜底没命中, 绝不抛出、绝不影响主链路。
def _hg_api_walk(obj, depth=0, maxdepth=8):
    """深度遍历 JSON, 依次产出每个 dict。"""
    if depth > maxdepth:
        return
    if isinstance(obj, Mapping):
        yield obj
        for value in obj.values():
            yield from _hg_api_walk(value, depth + 1, maxdepth)
    elif isinstance(obj, (list, tuple)):
        for value in obj:
            yield from _hg_api_walk(value, depth + 1, maxdepth)


def _hg_api_find(obj, keys, maxdepth=8):
    """找第一个含指定键的 dict(用于取 video_model 这类内嵌 JSON)。"""
    keys = tuple(keys)
    for node in _hg_api_walk(obj, 0, maxdepth):
        if all(k in node for k in keys):
            return node
    return {}


def _hg_api_video_items(obj, limit=40):
    """深度收集疑似剧集卡片(有 series_id/book_id 且有标题), 按 id 去重。"""
    out, seen = [], set()
    for node in _hg_api_walk(obj or {}):
        sid = node.get("series_id") or node.get("book_id")
        title = node.get("title") or node.get("series_name") or node.get("book_name")
        if not sid or not title:
            continue
        sid = str(sid)
        if sid in seen:
            continue
        seen.add(sid)
        out.append(node)
        if len(out) >= limit:
            break
    return out


def _hg_api_norm_series(node, fallback_id=""):
    """任意短剧接口节点 -> detailContent 认识的 seriesDetail 结构; 认不出返回 {}。"""
    if not isinstance(node, Mapping):
        return {}
    raw_vids = node.get("vid_list") or node.get("episode_list") or node.get("vid_lists") or []
    if isinstance(raw_vids, Mapping):
        raw_vids = list(raw_vids.values())
    if isinstance(raw_vids, str):
        raw_vids = [x for x in re.split(r"[,\s]+", raw_vids) if x]
    vids = []
    for one in raw_vids:
        if isinstance(one, Mapping):
            one = one.get("vid") or one.get("item_id") or one.get("video_id") or ""
        one = str(one or "").strip()
        if re.fullmatch(r"[0-9]{10,}", one):
            vids.append(one)
    sid = str(node.get("series_id") or node.get("book_id") or "").strip() or str(fallback_id or "").strip()
    name = ""
    for key in ("series_name", "book_name", "title"):
        val = node.get(key)
        if isinstance(val, str) and val.strip():
            name = val.strip()
            break
    # 没有自带剧集ID 也没有集链 -> 不是剧集节点, 不认
    if not (node.get("series_id") or node.get("book_id") or vids) or not (name or vids):
        return {}

    def _first(*keys):
        for key in keys:
            val = node.get(key)
            if isinstance(val, str) and val.strip():
                return val.strip()
        return ""

    tags = node.get("tags") or node.get("tag_list") or []
    if isinstance(tags, Mapping):
        tags = list(tags.values())
    tag_names = []
    for tag in tags:
        if isinstance(tag, Mapping):
            tag = tag.get("tag_name") or tag.get("name") or ""
        if isinstance(tag, str) and tag.strip() and tag.strip() not in tag_names:
            tag_names.append(tag.strip())
    celebs = []
    for cel in (node.get("celebrities") or node.get("actor_list") or []):
        if not isinstance(cel, Mapping):
            continue
        nick = cel.get("nickname") or cel.get("name") or cel.get("actor_name") or ""
        if not nick:
            continue
        sub = cel.get("sub_title") or cel.get("role_name") or ""
        celebs.append({"nickname": nick, "sub_title": sub})
    return {
        "series_id": sid,
        "series_name": name,
        "series_cover": _first("series_cover", "cover", "horiz_cover", "thumb_url"),
        "series_intro": _first("series_intro", "intro", "description", "video_desc"),
        "episode_right_text": _first("episode_right_text", "episode_text", "update_status"),
        "vid_list": vids,
        "tags": tag_names,
        "celebrities": celebs,
    }


def _hg_api_pick_series(payload, fallback_id=""):
    """从整份响应里挑"最像剧集详情"的节点(集链最长者优先)。"""
    best, best_score = {}, -1
    for node in _hg_api_walk(payload or {}):
        norm = _hg_api_norm_series(node, fallback_id)
        if not norm:
            continue
        score = len(norm["vid_list"]) + (2 if norm.get("series_name") else 0)
        if score > best_score:
            best, best_score = norm, score
    return best


def _hg_api_base_params(devices):
    """与 _video_model / _hg_params 同一套公共参数(版本口径 7.1.3.32 保持不变)。"""
    return {
        "iid": devices["install_id"], "device_id": devices["device_id"],
        "ac": "wifi", "channel": "update_64", "aid": "8662", "app_name": "novelread",
        "version_code": "71332", "version_name": "7.1.3.32",
        "device_platform": "android", "os": "android", "ssmix": "a",
        "device_type": "25053RT47C", "device_brand": "Redmi", "language": "zh",
        "os_api": "36", "os_version": "16", "manifest_version_code": "71332",
        "resolution": "1280*2772", "dpi": "520", "update_version_code": "71332",
        "host_abi": "arm64-v8a", "dragon_device_type": "phone", "pv_player": "71332",
    }


def _hg_api_call(path, params=None, config=None, timeout=15):
    """六神签名 GET 一条短剧接口; 命中返回 dict, 任何失败返回 None(绝不抛)。"""
    if not _HG_API_ENABLED:
        return None
    try:
        cfg = dict(config or {})
        if not (_text(cfg.get("device_id")) and _text(cfg.get("install_id"))):
            cfg = dict(_ensure_registered_pair())
        devices = _device_config(cfg)
        query = _hg_api_base_params(devices)
        for key, val in (params or {}).items():
            if val is not None and val != "":
                query[key] = val
        headers = {
            "User-Agent": APP_UA,
            "Accept": "application/json; charset=utf-8,application/x-protobuf",
            "Accept-Encoding": "gzip, deflate",
            "sdk-version": "2",
            "passport-sdk-version": "50561",
        }
        # ★ 2026-12-13 修复「只有前3集/无后续集数」：六神全套签名(gorgon/helios/
        #   tt-dt)已被服务端拒(Code 110001 未知异常)，导致详情主通道恒失败、回退
        #   官网 DASH 只剩前 3 集。video_model 通道实测只有 hiker 精简签名
        #   (khronos/ladon/argus/ss-req-ticket)能拿到 code:0 全量详情(36KB)。
        #   两个 host 都先试六神(兼容老版本)，全失败后统一走 hiker 精简签名兜底。
        hiker_payload = None
        for host in (_HG_API_HOST, _HG_API_HOST_ALT):
            try:
                signed_headers, signed_url = _core_sixgod(
                    "https://%s%s" % (host, path), query, devices, b"", headers)
                response = _gget(signed_url, headers=signed_headers, timeout=timeout)
                if int(getattr(response, "status_code", 0) or 0) != 200:
                    continue
                payload = _json_response(response, signed_url)
            except Exception:
                continue
            if isinstance(payload, Mapping) and payload.get("code") == 0:
                return payload
        # hiker 精简签名兜底（与 _video_model_single 同源的签名原语）
        try:
            dk = str(devices.get("device_id") or "")
            ik = str(devices.get("install_id") or "")
            hq = _hiker_query(query)
            hheaders = {
                "User-Agent": APP_UA,
                "Accept": "application/json; charset=utf-8,application/x-protobuf",
                "sdk-version": "2",
            }
            hheaders.update(_dm_sign_headers(hq, b"", dk, ik, 8662, 1611921764))
            for host in (_HG_API_HOST, _HG_API_HOST_ALT):
                try:
                    response = _gget("https://%s%s?%s" % (host, path, hq),
                                     headers=hheaders, timeout=timeout)
                    if int(getattr(response, "status_code", 0) or 0) != 200:
                        continue
                    payload = _json_response(response, "https://%s%s" % (host, path))
                    if isinstance(payload, Mapping) and payload.get("code") == 0:
                        return payload
                except Exception:
                    continue
        except Exception:
            pass
    except Exception:
        pass
    return None


def _hg_api_play_model(video_id, config=None):
    """最后兜底: multi_video_model 空回时, 用 video_detail / video_playback 再取一次 video_model。

    ★ 只认「video_model」形状的返回(与 _video_model 同构), 结构不符一律返回 {},
      绝不把来路不明的播放地址塞进现有 CENC/分片链路。"""
    for path, params in (
        (_HG_API_VIDEO_DETAIL, {"vid": video_id, "video_id": video_id, "need_video_model": "1"}),
        (_HG_API_PACK_FIELDS, {"vid": video_id, "video_id": video_id,
                               "pack_type": "video_playback", "need_video_model": "1"}),
    ):
        payload = _hg_api_call(path, params, config)
        if not payload:
            continue
        node = _hg_api_find(payload, ("video_model",))
        model = node.get("video_model") if node else None
        if isinstance(model, str):
            try:
                model = json.loads(model)
            except ValueError:
                model = None
        if isinstance(model, Mapping) and model:
            return dict(model)
    return {}

# ============================================================================
# ★ 2026-11-11 详情主通道: video_detail/v1 (替换官网 SSR 作为权威来源)
# ----------------------------------------------------------------------------
# 实测(2026-11-11, 同一设备/同一套六神签名):
#   GET /novel/player/video_detail/v1/?series_id=<剧集ID>
#   -> code=0, gzip 6.7KB, 解压 67KB, 一次返回全量分集(该剧 80 集)
#   耗时 0.15~0.19s; 而官网 SSR /detail 需 0.58~1.65s。
# 相比 SSR 的三个明确收益:
#   ① 集数是**服务端权威值**(episode_cnt / video_list 长度), 不再靠 SSR 的
#      seriesDetail —— 它对部分剧缺失, 缺了整部剧就只能退回启发式解析;
#   ② 每集带 disable_play / vid_index / duration, 可**精确**判定哪一集不可播,
#      不必再靠「点一次吃 403 才学到锁集窗口」;
#   ③ 带真实标签(secondary_infos data_type=3)、角标(video_tag_info.text),
#      SSR 的 tags 常为空。
# SSR 从此只在主通道失败时兜底(默认连 related 都不取, 见 _HG_DETAIL_SSR_RELATED)。
# ============================================================================
_HG_VD_LOCK = threading.Lock()
_HG_VD_CACHE: dict = {}           # series_id -> (到期时间戳, 详情dict)
_HG_VD_TTL = 600.0                # 10 分钟: 短剧集数更新不频繁; 预取过的剧在浏览期内持续命中
# 官网 SSR 只提供「猜你喜欢」列表, 实测 0.58~1.65s 才回, 比重签名取详情整段还慢;
# 默认关掉 —— 详情完全由 video_detail 供给, 不再等 SSR。想恢复相关推荐置 True。
_HG_DETAIL_SSR_RELATED = False
_HG_DETAIL_SSR_WAIT = 1.2         # 开了上面那项时, 最多等 SSR 这么久拿 related


def _hg_vd_norm(payload):
    """video_detail/v1 响应 -> detailContent 认识的详情结构(含精确锁集)。

    与 _hg_api_pick_series 的「猜节点」不同: 该接口结构稳定, 直接按
    data.video_data 取, 不做启发式搜索。返回 {} 表示认不出(调用方走旧通道)。
    """
    if not isinstance(payload, Mapping):
        return {}
    data = payload.get("data")
    node = data.get("video_data") if isinstance(data, Mapping) else None
    if not isinstance(node, Mapping):
        return {}
    rows = []
    for item in (node.get("video_list") or []):
        if not isinstance(item, Mapping):
            continue
        vid = str(item.get("vid") or item.get("item_id") or "").strip()
        if not re.fullmatch(r"[0-9]{10,}", vid):
            continue
        try:
            index = int(item.get("vid_index"))
        except (TypeError, ValueError):
            index = len(rows) + 1
        rows.append((index, vid, bool(item.get("disable_play"))))
    if not rows:
        return {}
    rows.sort(key=lambda one: (one[0], one[1]))
    vids, locked, seen = [], [], set()
    for _index, vid, disabled in rows:
        if vid in seen:            # 少数剧有重复的分片行, 只留第一次
            continue
        seen.add(vid)
        if disabled:
            locked.append(len(vids))   # 0 基下标
        vids.append(vid)

    def _pick(*keys):
        for key in keys:
            val = node.get(key)
            if isinstance(val, str) and val.strip():
                return val.strip()
        return ""

    # 标签: secondary_infos 里 data_type=3 才是题材(其它是角色/版权等杂项)
    tags = []
    for info in (node.get("secondary_infos") or []):
        if not isinstance(info, Mapping) or info.get("data_type") != 3:
            continue
        name = info.get("content")
        if isinstance(name, str) and name.strip() and name.strip() not in tags:
            tags.append(name.strip())
    badge = ""
    tag_info = node.get("video_tag_info")
    if isinstance(tag_info, Mapping):
        badge = str(tag_info.get("text") or "").strip()
    try:
        ep_cnt = int(node.get("episode_cnt"))
    except (TypeError, ValueError):
        ep_cnt = 0
    return {
        "series_id": _pick("series_id_str", "series_id"),
        "series_name": _pick("series_title", "series_name"),
        "series_cover": _pick("series_cover", "cover"),
        "series_intro": _pick("series_intro", "intro", "video_desc"),
        "episode_right_text": _pick("episode_right_text"),
        "vid_list": vids,
        "tags": tags,
        "celebrities": [],
        "locked_index": locked,           # 服务端明确标记 disable_play 的集(0 基)
        "episode_cnt": ep_cnt or len(vids),
        "badge": badge,
        "is_multi_season": bool(node.get("is_multi_season")),
        "season_index": node.get("season_index"),
        "source": "video_detail",
    }


def _hg_api_video_detail(series_id):
    """video_detail/v1 取全量详情(带 3 分钟缓存); 任何失败返回 {}。"""
    sid = str(series_id or "").strip()
    if not sid or not _HG_API_ENABLED:
        return {}
    # ★ 2026-11-18 覆盖广度改造的配套: 预取并发化后, 预取自己的 App 详情请求
    #   也要让路 —— 用户正在等结果时, 预取先别去抢六神签名闸门(真机 `wait`(排队)
    #   曾到 0.87~1.38s)。用户线程没有线程局部标记, 这里立即返回, 零开销。
    _hg_sf_yield_check()
    now = time.time()
    try:
        with _HG_VD_LOCK:
            hit = _HG_VD_CACHE.get(sid)
            if hit and hit[0] > now:
                return dict(hit[1])
    except Exception:
        pass
    try:
        payload = _hg_api_call(_HG_API_VIDEO_DETAIL, {"series_id": sid})
    except Exception:
        payload = None
    detail = _hg_vd_norm(payload)
    if not detail:
        return {}
    detail["series_id"] = str(detail.get("series_id") or sid)
    try:
        with _HG_VD_LOCK:
            _HG_VD_CACHE[sid] = (now + _HG_VD_TTL, detail)
            if len(_HG_VD_CACHE) > 256:
                for key in [k for k, val in _HG_VD_CACHE.items() if val[0] <= now]:
                    _HG_VD_CACHE.pop(key, None)
                while len(_HG_VD_CACHE) > 256:
                    _HG_VD_CACHE.pop(next(iter(_HG_VD_CACHE)), None)
    except Exception:
        pass
    return dict(detail)


# ============================================================================
# ★ 2026-11-11 连接超时优化: App 签名通道熔断
# ----------------------------------------------------------------------------
# 现象(实测 2026-11-11): multi_video_model 对短视频返回 HTTP 200 +
# Content-Length: 0 —— 上游**服务端静默丢弃**, 不是网络问题。旧逻辑遇到空回
# 会轮换新设备重签(每轮要注册一台新设备 + 0.6~1.2s 退避), 3 轮还没结果就抛错;
# 而 _serve 外层还会把整轮 build 再重试一次 -> 首字节要等 15s 以上(实测
# 15.86s / 16.47s), 播放器等不到数据直接判「连接超时」。
# 对策: 连续 2 次空回就把 App 通道熔断 120s; 熔断期间只做 1 轮快速确认
# (约 0.8s), 失败立刻交给官网 DASH 通道(实测 1.5~2s 出首字节)。
# 熔断只是「少走弯路」而非「不再尝试」: 每次仍会真发一次请求, 上游恢复后自动愈合。
# ============================================================================
_HG_APP_LOCK = threading.Lock()
_HG_APP_FAILS = 0                 # 连续空回次数
_HG_APP_DOWN_UNTIL = 0.0          # 熔断截止时间戳
_HG_APP_FAIL_LIMIT = 2            # 连续 N 次空回即熔断
_HG_APP_COOLDOWN = 120.0          # 熔断时长(秒)


def _hg_app_down() -> bool:
    with _HG_APP_LOCK:
        return time.time() < _HG_APP_DOWN_UNTIL


def _hg_app_ok() -> None:
    """App 通道出数据: 立刻解除熔断, 后面的集恢复走签名 CENC 全片。"""
    global _HG_APP_FAILS, _HG_APP_DOWN_UNTIL
    with _HG_APP_LOCK:
        _HG_APP_FAILS = 0
        _HG_APP_DOWN_UNTIL = 0.0


def _hg_app_fail(hard: bool = True) -> None:
    """hard=True(空 200: 服务端静默丢弃)才计入熔断。
    网络抖动/超时不算 —— 那种情况 App 通道仍是首选(官网 DASH 每剧只放前 3 集),
    贸然熔断会把第 4 集以后切成「需在红果App观看」的硬错误。"""
    global _HG_APP_FAILS, _HG_APP_DOWN_UNTIL
    if not hard:
        return
    with _HG_APP_LOCK:
        _HG_APP_FAILS += 1
        if _HG_APP_FAILS >= _HG_APP_FAIL_LIMIT:
            _HG_APP_DOWN_UNTIL = time.time() + _HG_APP_COOLDOWN


def _video_model(video_id: str, config: Mapping[str, Any], sign_mode: str = "") -> dict[str, Any]:
    """六神签名取 video_model。
    ★ 必须用**已注册**的 device_id/install_id(未注册恒返回空 data, 见 _register_device_pair)。
    同一注册身份可重复签不同 vid; 空回时轮换一台新注册设备再试(至多 3 轮)。
    ★ 熔断期间只试 1 轮: 空 200 是服务端丢弃, 设备轮换救不回来, 别把播放器拖到超时。"""
    if not (_text(config.get("device_id")) and _text(config.get("install_id"))):
        config = dict(_ensure_registered_pair())
    devices = _device_config(config)
    params = {
        "iid": devices["install_id"],
        "device_id": devices["device_id"],
        "ac": "wifi",
        "channel": "update_64",
        "aid": "8662",
        "app_name": "novelread",
        "version_code": "71332",
        "version_name": "7.1.3.32",
        "device_platform": "android",
        "os": "android",
        "ssmix": "a",
        "device_type": "25053RT47C",
        "device_brand": "Redmi",
        "language": "zh",
        "os_api": "36",
        "os_version": "16",
        "manifest_version_code": "71332",
        "resolution": "1280*2772",
        "dpi": "520",
        "update_version_code": "71332",
        "host_abi": "arm64-v8a",
        "dragon_device_type": "phone",
        "pv_player": "71332",
        "compliance_status": "0",
        "need_personal_recommend": "1",
        "player_so_load": "1",
        "is_android_pad_screen": "0",
    }
    payload = {
        "biz_param": {
            "detail_page_version": 0,
            "device_level": 3,
            "disable_digg_stat": False,
            "need_all_video_definition": True,
            "need_mp4_align": False,
            "use_os_player": False,
            "use_server_dns": False,
            "video_platform": 1024,
        },
        "mixed_video_id_map": {"1004": [video_id]},
    }
    request_headers = {
        "User-Agent": APP_UA,
        "Accept": "application/json; charset=utf-8,application/x-protobuf",
        "Accept-Encoding": "gzip, deflate",
        "Content-Type": "application/json; charset=UTF-8",
        "x-xs-from-web": "0",
        "x-ss-req-ticket": str(int(time.time() * 1000)),
        "x-tt-request-tag": "t=0;n=0",
        "sdk-version": "2",
        "passport-sdk-version": "50561",
        "x-vc-bdturing-sdk-version": "3.7.2.cn",
    }
    # ★ 请求体**只压缩一次**, 且**签名与发送用同一份字节**(§3.24 步 2 铁律)
    body, _content_encoding = _hg_gzip_once(payload)
    response_data = None
    last_err = None
    diag = []
    req_dump = []
    # 熔断中 -> 只留 1 轮快速确认; 刚失败过 -> 少一轮(2 轮); 正常 -> 3 轮
    _down = _hg_app_down()
    rounds = 1 if _down else (2 if _HG_APP_FAILS else 3)
    hard_empty = False
    # ★ 2026-11-16: 端点池 × 主机池 的组合尝试表
    #   端点: player 批量优先 -> multi_video_model 回退(§3.22 步 1)
    #   主机: 失败换主机, 成功主机优先(§3.22 步 3)
    #   身份: 空响应**先切备身**, 不反复重注册主身份(§3.22 步 4)
    _hosts = _hg_host_order()
    _endpoint_index = 0
    for attempt in range(rounds):
        # ★ 2026-11-16 修正: **端点回退优先于身份轮换**。
        #   原逻辑一旦遇到空 200 就跳出(不重签), 于是「换端点」根本没机会生效。
        #   现在把「端点 × 主机」组成尝试表, 逐轮推进:
        #     轮0 = 最优端点(player 批量) × 最优主机
        #     轮1 = 次优端点(multi 回退) × 次优主机   <- 这一轮同时完成端点回退 + 换主机
        #     轮2 = 再退一个端点/主机(端点用完则换身份)
        #   身份轮换(备身优先)放在**端点用尽之后**才做 —— 先换"接口", 再换"设备"。
        _endpoint = _HG_ENDPOINT_POOL[_endpoint_index % len(_HG_ENDPOINT_POOL)]
        _host = _hosts[attempt % len(_hosts)] if _hosts else "api5-normal-sinfonlineb.fqnovel.com"
        if attempt and _endpoint_index < len(_HG_ENDPOINT_POOL):
            # 端点还有没试过的 -> 先换端点, **不换身份**(身份是更重的手段)
            _endpoint_index += 1
            _endpoint = _HG_ENDPOINT_POOL[_endpoint_index % len(_HG_ENDPOINT_POOL)]
        elif attempt:
            # 端点已试完 -> 才切身份(先备身, 免去反复重注册)
            nd = _hg_spare_take()
            if nd is None:
                nd = _hg_spare_register()
            if nd is None:
                nd = _rotate_stream_device()
            if not nd.get("registered"):
                time.sleep(0.5 * attempt)
            else:
                devices = _device_config({
                    "device_id": nd["device_id"],
                    "install_id": nd["install_id"],
                    "x_tt_dt": nd.get("x_tt_dt", ""),
                })
                params["iid"] = nd["install_id"]
                params["device_id"] = nd["device_id"]
        _target = "https://%s%s" % (_host, _endpoint)
        # ★ 签名吃的是 **body**(已 gzip 的最终字节), 与实际发送完全一致
        if sign_mode:
            _mode = sign_mode
        else:
            _modes = _sign_modes_ordered()
            _mode = _modes[min(attempt, len(_modes) - 1)]
        if _mode in ("hiker", "hiker_medusa"):
            # 2026-11-18 移植：海阔精简签名，只发 ladon/argus(+ss-stub)，不发
            # gorgon/helios/tt-dt。此分支 body 用明文且签名/发送同一份字节（§3.24 铁律）。
            _plain = json.dumps(payload, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
            _hq = _hiker_query(params)
            _dk = str(devices.get("device_id") or "")
            _ik = str(devices.get("install_id") or devices.get("iid") or "")
            signed_headers = {
                "User-Agent": APP_UA,
                "Accept": "application/json; charset=utf-8,application/x-protobuf",
                "Content-Type": "application/json",
                "x-xs-from-web": "0",
                "sdk-version": "2",
            }
            signed_headers.update(_dm_sign_headers(_hq, _plain, _dk, _ik, 8662, 1611921764))
            if _mode == "hiker_medusa":
                try:
                    _mts = int(signed_headers.get("x-khronos") or time.time())
                    _mu, _mp = _get_params_encrypturl(_target, params, devices)
                    signed_headers["x-medusa"] = _gen_medusa(
                        _mu, _mp, devices, payload, _mts, "application/json"
                    )
                except Exception:
                    pass
            signed_url = _target + "?" + _hq
            _send_body = _plain
            _mode_encoding = ""
        else:
            signed_headers, signed_url = _core_sixgod(
                _target, params, devices, body, request_headers
            )
            _send_body = body
            _mode_encoding = _content_encoding
        if _mode_encoding:
            signed_headers["content-encoding"] = _mode_encoding
        req_dump.append(
            "轮%d REQ url=%s\n   headers=%s"
            % (attempt, signed_url, dict(signed_headers))
        )
        _t0 = time.time()
        try:
            # ★ 单次超时 30s -> 12s: 上游挂起时 3 轮 30s 会把播放器拖到超时(连接超时主因之一)
            response = _gpost(signed_url, data=_send_body, headers=signed_headers, timeout=12)
            diag.append("轮%d: HTTP %s, %s, body=%d字节, 前48=%r"
                        % (attempt, response.status_code, _hdr_summary(response.headers),
                           len(response.content), response.content[:48]))
            # ★ 落 ledger(§3.22 三: 没有账本就分不清门控/设备/网络/本地四类根因)
            _hg_ledger_add(
                endpoint=_endpoint, host=_host, attempt=attempt,
                device=str(params.get("device_id") or "")[-6:],
                status=int(getattr(response, "status_code", 0) or 0),
                body_len=len(getattr(response, "content", b"") or b""),
                elapsed=round(time.time() - _t0, 3),
                sign_version="V4",
            )
            # 空 200 = 上游静默丢弃: 换设备/重签都救不回来, 本轮之后直接跳出
            if int(getattr(response, "status_code", 0) or 0) == 200 and \
                    not (getattr(response, "content", b"") or b""):
                hard_empty = True
            response_data = _json_response(response, signed_url)
        except Exception as e:
            last_err = e
            diag.append("轮%d 异常: %r" % (attempt, e))
            _hg_ledger_add(endpoint=_endpoint, host=_host, attempt=attempt,
                           device=str(params.get("device_id") or "")[-6:],
                           status="EXC", body_len=0,
                           elapsed=round(time.time() - _t0, 3), sign_version="V4",
                           error=repr(e)[:120])
            response_data = None
            if "Content-Length=0" in str(e) or "前0字节" in str(e):
                hard_empty = True
        data = response_data.get("data") if isinstance(response_data, Mapping) else None
        entry = None
        if isinstance(data, Mapping):
            entry = data.get(video_id)
            if entry is None:
                for value in data.values():
                    if isinstance(value, Mapping):
                        entry = value
                        break
                    if isinstance(value, list) and value and isinstance(value[0], Mapping):
                        entry = value[0]
                        break
            if not isinstance(entry, Mapping):
                entry = data
        raw_model = entry.get("video_model") if isinstance(entry, Mapping) else None
        if raw_model is None and isinstance(data, Mapping):
            raw_model = data.get("video_model")
        if isinstance(raw_model, str):
            try:
                raw_model = json.loads(raw_model)
            except ValueError:
                raw_model = None
        if isinstance(raw_model, Mapping) and raw_model:
            _hg_app_ok()
            try:
                _sign_pref_mark(_mode)
            except Exception:
                pass
            # ★ 成功主机提到队首(下次先试它); 成功端点也前移(§3.22 步 3 成功优先)
            _hg_host_promote(_host)
            with _HG_DEVICE_LOCK:
                if _endpoint in _HG_ENDPOINT_POOL:
                    _HG_ENDPOINT_POOL.remove(_endpoint)
                    _HG_ENDPOINT_POOL.insert(0, _endpoint)
            return dict(raw_model)
        if hard_empty:
            # 空 200 多半与服务端限流/丢弃有关, 但确实存在「这台设备被标记」的情况 ——
            # 参考版就是靠「空回时轮换一台新注册设备」救回来的。这里只多换**一次**
            # (约 +0.5s), 却是把「第4集起被误报成需在红果App观看」救回视频的关键;
            # 熔断期内不再换(此时重签基本无望, 只白白拖慢回落 DASH)。
            if attempt + 1 < rounds and not _hg_app_down():
                hard_empty = False
                diag.append("轮%d: 空 200 -> 推进尝试表(换端点/换主机)" % attempt)
                # ★ 继续下一轮: 尝试表会换端点(优先)或换身份(端点用尽后)
                continue
            diag.append("轮%d: 空 200, 不再重试" % attempt)
            break
        # 非空但没解析出 model: 推进尝试表(换端点优先)再试
        _endpoint_index += 1
        time.sleep(0.6 * (attempt + 1))
    # ★ 第三通道兜底: multi_video_model 空回(风控/接口降级) -> video_detail / video_playback
    try:
        _fallback_model = _hg_api_play_model(video_id, config)
    except Exception:
        _fallback_model = {}
    if _fallback_model:
        diag.append("第三通道 video_detail/video_playback 命中")
        try:
            _hg_model_put(video_id, _fallback_model)
        except Exception:
            pass
        return _fallback_model
    full_diag = " || ".join(diag)
    _hg_app_fail(hard_empty)   # 连续「空 200」达到阈值才熔断(网络抖动不计)
    # 把全量诊断落盘(真机复制长报错不便), 供离线排查; 失败不影响主流程。
    try:
        import tempfile as _tf
        _dp = os.path.join(_tf.gettempdir(), "hg_sign_diag.txt")
        with open(_dp, "a", encoding="utf-8") as _f:
            _f.write(
                "[%s] vid=%s\nRESP=%s\nREQ=\n%s\nBODY=%s\n"
                % (time.strftime("%Y-%m-%d %H:%M:%S"), video_id,
                   full_diag, "\n".join(req_dump),
                   body.decode("utf-8", "replace"))
            )
    except Exception:
        pass
    raise HongguoPluginError(
        "video_model 为空 (%d轮设备重试后仍无%s): %s | 诊断[%s]"
        % (rounds, ", 空回已熔断" if _hg_app_down() else "", last_err, full_diag)
    )

def _video_list_from_model(model: Mapping[str, Any]) -> Any:
    for key in ("video_list", "dynamic_video_list"):
        if model.get(key) is not None:
            return model[key]
    dynamic = model.get("dynamic_video")
    if isinstance(dynamic, Mapping):
        for key in ("dynamic_video_list", "video_list", "list"):
            if dynamic.get(key) is not None:
                return dynamic[key]
    video_info = model.get("video_info")
    if isinstance(video_info, Mapping):
        data = video_info.get("data")
        if isinstance(data, Mapping):
            return _video_list_from_model(data)
    data = model.get("data")
    if isinstance(data, Mapping):
        return _video_list_from_model(data)
    return None

_QUALITY_ORDER = ("2160", "1440", "1080", "720", "576", "540", "480", "360")

def _int(value: Any) -> int:
    match = re.search(r"\d+", _text(value))
    return int(match.group()) if match else 0

def _quality(value: Any) -> str:
    text = _text(value).lower()
    match = re.search(r"(2160|1440|1080|720|576|540|480|360)", text)
    return match.group(1) if match else "1080"

def _select_quality(video_list: Any, wanted: str = "1080") -> tuple[str, dict[str, Any]]:
    def rows_from(value: Any, hinted_quality: str = "") -> list[tuple[str, dict[str, Any]]]:
        if isinstance(value, list):
            result: list[tuple[str, dict[str, Any]]] = []
            for item in value:
                result.extend(rows_from(item, hinted_quality))
            return result
        if not isinstance(value, Mapping):
            return []
        if any(
            key in value
            for key in (
                "main_url",
                "backup_url",
                "backup_url_1",
                "play_addr",
                "spade_a",
                "encrypt_info",
            )
        ):
            return [(hinted_quality, dict(value))]
        result = []
        for key, item in value.items():
            if key in {"dynamic_video", "video_info", "data"} and isinstance(item, Mapping):
                result.extend(rows_from(item, hinted_quality))
                continue
            if key in {"video_list", "dynamic_video_list", "list"}:
                result.extend(rows_from(item, _quality(key)))
                continue
            if isinstance(item, (Mapping, list)):
                result.extend(rows_from(item, _quality(key)))
        return result

    candidates = rows_from(video_list)
    rows: dict[str, dict[str, Any]] = {}
    for hinted_quality, item in candidates:
        definition = _quality(
            item.get("definition")
            or item.get("vheight")
            or (item.get("video_meta") or {}).get("definition")
            or hinted_quality
        )
        rows[definition] = item
    if not rows:
        raise HongguoPluginError("播放模型没有清晰度")
    requested = _quality(wanted)
    order = [requested] + [item for item in _QUALITY_ORDER if item != requested]
    for definition in order:
        if definition in rows:
            return definition, rows[definition]
    definition = max(rows, key=lambda item: _int(item))
    return definition, rows[definition]
def _decrypt_spade_url_or_raw(value: str, key_seed: bytes) -> str:
    """★ 2026-11-16 新增: 解密失败时**回退原始地址**(§3.24 步 5)。
    背景: 部分流地址本就是明文 http(s), 只有部分场景才套了 spade 加密。
      若一律按「解密失败 = 不可用」处理, 会把本来能直连的流误判为死链。
    规则:
      - 解密成功 -> 返回解密结果
      - 解密抛错, 但原值已是 http(s) 开头 -> 返回原值(交由后续探测验证)
      - 否则 -> 抛出原异常(确实无可用地址)"""
    if not value:
        return value
    if not key_seed:
        return value
    try:
        return _decrypt_spade_url(value, key_seed)
    except Exception:
        raw = value.strip()
        if raw.startswith("http://") or raw.startswith("https://"):
            return raw
        raise


def _decrypt_spade_url(value: str, key_seed: bytes) -> str:
    raw = _b64(value)
    if len(raw) < 20 or raw[0] != 0xA8 or raw[2:4] != b"\x01\x00":
        raise HongguoPluginError("spade URL 头无效")
    cipher_data = raw[4 : len(raw) - (len(raw) - 4) % 16]
    if not cipher_data:
        raise HongguoPluginError("spade URL 密文为空")
    constants = bytes.fromhex(
        "4dd4c2e6b83162090e52b3c7a6733ba4"
        "1cb2462b829ab58a196b39db57177524"
        "f49baf7f08e8d68d26a72e37c1a95a2f"
        "1f05a51892aef2949732b62a38aadd58"
    )
    first = hashlib.sha512(key_seed).digest()
    second = hashlib.sha512(first + constants).digest()
    plaintext = _aes_cbc_decrypt(second[:16], second[16:32], cipher_data)
    if plaintext:
        padding = plaintext[-1]
        if 1 <= padding <= 16 and padding <= len(plaintext):
            plaintext = plaintext[:-padding]
    return plaintext.rstrip(b"\0").decode("utf-8", errors="replace")
def _key_seed_from_model(model: Mapping[str, Any]) -> bytes:
    value = _text(model.get("key_seed"))
    if value:
        return _b64(value)
    for key in ("dynamic_video", "video_info", "data"):
        nested = model.get(key)
        if isinstance(nested, Mapping):
            result = _key_seed_from_model(nested)
            if result:
                return result
    return b""

# ---- requests 等价物 (urllib 实现: 壳未带 requests 时整源仍可运行) ----
_G_CTX = ssl.create_default_context()
_G_CTX.check_hostname = False
_G_CTX.verify_mode = ssl.CERT_NONE

class _GResp(object):
    def __init__(self, status, headers, content):
        self.status_code = status
        self.headers = dict(headers or {})
        self.content = content

    def raise_for_status(self):
        if self.status_code >= 400:
            raise RuntimeError("http %s" % self.status_code)

    def json(self):
        return json.loads(self.content.decode("utf-8", "replace"), strict=False)

    @property
    def text(self):
        return self.content.decode("utf-8", "replace")

def _gget(url, headers=None, timeout=60, **kw):
    # ★ 2026-11-18: 改走进程级共享会话(keep-alive)。原来每次 urllib.urlopen 都是
    #   全新连接, App 通道(详情/播放信息/弹幕)每条都要重新 DNS+TLS, 真机实测
    #   连续开第二部剧时详情能抖到 4.1s。共享会话后同一主机走复用连接。
    _h = dict(headers or {})
    _ses = _hg_http_ses()
    if _ses is not None:
        try:
            r = _ses.get(url, headers=_h, timeout=timeout)
            return _GResp(r.status_code, dict(r.headers), r.content)
        except Exception:
            _hg_http_reset()     # 连接被服务端关掉: 丢掉会话, 下面用 urllib 兜底一次
    req = urllib.request.Request(url, headers=_h, method="GET")
    try:
        r = urllib.request.urlopen(req, timeout=timeout, context=_G_CTX)
        return _GResp(r.status, dict(r.headers), r.read())
    except urllib.error.HTTPError as e:
        return _GResp(e.code, dict(e.headers or {}), e.read())

def _gpost(url, data=None, headers=None, timeout=30, **kw):
    body = bytes(data) if isinstance(data, (bytes, bytearray)) else b""
    req = urllib.request.Request(url, data=body, headers=dict(headers or {}), method="POST")
    try:
        r = urllib.request.urlopen(req, timeout=timeout, context=_G_CTX)
        return _GResp(r.status, dict(r.headers), r.read())
    except urllib.error.HTTPError as e:
        return _GResp(e.code, dict(e.headers or {}), e.read())

def _ghead(url, headers=None, timeout=30, **kw):
    req = urllib.request.Request(url, headers=dict(headers or {}), method="HEAD")
    try:
        r = urllib.request.urlopen(req, timeout=timeout, context=_G_CTX)
        return _GResp(r.status, dict(r.headers), b"")
    except urllib.error.HTTPError as e:
        return _GResp(e.code, dict(e.headers or {}), b"")

def _local_proxy(self, param):
    """壳本地代理：优先读缓存；无原生 AES 时避免一上来就解 1080 整集导致超时失败。"""
    import traceback
    param = param or {}
    vid = str(
        param.get("vid")
        or param.get("id")
        or param.get("mediaId")
        or ""
    ).strip()
    if not vid or not str(vid).isdigit():
        for _key, value in param.items():
            text = str(value or "").strip()
            if text.isdigit() and len(text) >= 10:
                vid = text
                break
    if not vid:
        return [400, "text/plain; charset=utf-8", b"missing vid"]

    try:
        _dp, _ip = str(param.get("did") or ""), str(param.get("iid") or "")
        if not (_dp and _ip):
            _dp, _ip = _fresh_devices()
        cfg = {
            "device_id": _dp,
            "install_id": _ip,
        }
        user_q = str(param.get("q") or param.get("quality") or "").strip()
        # 有原生 AES：优先 1080；纯 Python AES 很慢：先 720 保证能播，再尝试更高
        if user_q:
            order = [user_q, "1080", "720", "480", "360"]
        elif _aes_is_fast():
            order = ["1080", "720", "480", "360"]
        else:
            order = ["720", "480", "1080", "360"]
        # dedupe
        seen_q = set()
        quals = []
        for q in order:
            if q and q not in seen_q:
                seen_q.add(q)
                quals.append(q)

        # 缓存命中直接返回。用户指定线路清晰度(user_q)时，只认该清晰度缓存，
        # 不能回退命中其它清晰度缓存（否则请求480会拿到360内容）。
        if user_q:
            primary = [user_q]
        else:
            primary = quals
        for q in primary:
            cached = _hg_cache_get(vid, q)
            if cached:
                return [200, "video/mp4", cached]

        model = _video_model(vid, cfg)
        rows = _video_list_from_model(model)
        if not rows:
            return [500, "text/plain; charset=utf-8", b"empty video list"]

        last_err = None
        for wanted in quals:
            try:
                # 再查一次该清晰度缓存（model 解析后）
                cached = _hg_cache_get(vid, wanted)
                if cached:
                    return [200, "video/mp4", cached]

                _, item = _select_quality(rows, wanted)
                url = _media_url(item)
                spade = _spade_value(item)
                if not url or not spade:
                    last_err = "missing url/spade q=%s" % wanted
                    continue
                try:
                    key_seed = _key_seed_from_model(model)
                    if key_seed:
                        url = _decrypt_spade_url(url, key_seed)
                except Exception:
                    pass

                # 下载超时：纯 AES 环境更短，避免壳端空等后失败
                dl_timeout = 150 if _aes_is_fast() else 90
                media_headers = {
                    "User-Agent": MEDIA_UA,
                    "Referer": "https://novel.snssdk.com/",
                }
                try:
                    body = _multi_download(
                        url,
                        headers=media_headers,
                        timeout=dl_timeout,
                        workers=4 if _aes_is_fast() else 3,
                    )
                except Exception as dl_err:
                    last_err = "download failed q=%s err=%s" % (wanted, dl_err)
                    continue
                if not body:
                    last_err = "empty body q=%s" % wanted
                    continue

                # 纯 AES 且体积过大时跳过超大 1080，减少必超时
                if (not _aes_is_fast()) and wanted in ("1080", "4k") and len(body) > 45 * 1024 * 1024:
                    last_err = "skip large %s without native AES size=%s" % (wanted, len(body))
                    continue

                plain = decrypt_mp4_cenc(body, derive_content_key(spade))
                if len(plain) < 64 or (b"ftyp" not in plain[:64] and b"moov" not in plain[:4096]):
                    last_err = "bad mp4 after decrypt q=%s" % wanted
                    continue
                try:
                    _hg_cache_put(vid, wanted, plain)
                except Exception:
                    pass
                # 壳自带代理(OK影视等)这条路径同样要预缓存下一集: 本集已整集落盘,
                # 就借这次成功播放把下一集预取上, 下次切集才秒开(否则这条路径永远没有预缓存)。
                try:
                    nxt_vid = str(param.get("next") or "").strip()
                    if nxt_vid.isdigit():
                        _hg_precache_maybe(vid, wanted, nxt_vid, len(plain), len(plain))
                except Exception:
                    pass
                return [200, "video/mp4", plain]
            except Exception as one_err:
                last_err = "%s q=%s" % (one_err, wanted)
                continue

        msg = "hg localProxy failed: %s" % last_err
        return [500, "text/plain; charset=utf-8", msg.encode("utf-8")]
    except Exception as exc:
        msg = "hg localProxy failed: %s\n%s" % (exc, traceback.format_exc())
        return [500, "text/plain; charset=utf-8", msg.encode("utf-8")]

# ==================== 分类筛选 (2026-10 逐项实测, 只保留服务端真生效的值) ====================
# 站点筛选有两条互斥路由, 实测结论:
#   A. query 路由  /category?tab=1&sort_type=1&topic=X[&background=Y]&page=N
#      - 仅裸 /category 可用; 挂在任何路径段后 (/category/real-drama?topic=X) 一律 404
#      - tab 只有 1(真人剧)/2(漫画) 两个值有效, tab>=3 回落真人剧; content_type 参数被服务端忽略
#      - topic 只有 7 个值真生效 (其余 22 个被静默忽略, 返回与不筛完全相同的列表)
#      - background 只有 2 个值真生效
#      - setting(45项)/time(4项)/gender/sort_type 全部无效 -> 不下发, 避免"点了没变化"的死筛选器
#      - topic 与 background 同时下发会双双失效(回落基准) -> 只能二选一, 代码里 topic 优先
#   B. 路径段路由 /category/<channel>/<theme-slug>?page=N
#      - 服务端真过滤, 翻页正常 (爱情 romance 实测到第34页, 35页404); 但不能再带 topic/background(404)
#      - 漫剧 / AI剧 各 8 个主题 (站点 selectorList 提取); 漫画频道 0 个主题
#      - 真人剧 24 个主题已做成一级分类, 不再重复做成筛选器
_HG_THEME_FILTER = {
    "comic-drama": [("脑洞", "creative"), ("玄幻", "fantasy"), ("剧情", "drama"), ("末世", "apocalypse"),
                    ("豪门", "wealthy-family"), ("奇幻", "wonder"), ("科幻", "sci-fi"), ("冒险", "adventure")],
    "ai-drama": [("脑洞", "creative"), ("玄幻", "fantasy"), ("剧情", "drama"), ("末世", "apocalypse"),
                 ("豪门", "wealthy-family"), ("奇幻", "wonder"), ("科幻", "sci-fi"), ("冒险", "adventure")],
}
_HG_TOPIC_FILTER = [("奇幻", "cate_1020"), ("玄幻", "cate_1019"), ("悬疑", "cate_165"), ("喜剧", "cate_303"),
                    ("青春", "cate_297"), ("志怪", "cate_1027"), ("科幻", "cate_1092")]
_HG_BACKGROUND_FILTER = [("都市", "cate_1"), ("年代", "cate_79")]

# ==================== 剧场-找剧 (红果APP 内容 API, 2026-10-24 重做分类) ====================
# 逆自参考实现 lisiyuan2018/hongguo_lsy; 签名复用本源 _core_sixgod(六神)。
# 关键实测(2026-10-24):
#   · landpage(首页/热度榜/找剧/新剧/筛选面板) 必须签名 —— 游客态返 200+空;
#     签名节点 sinfonlineb, code=0 出数据。
#   · sort 三值均可深页翻页(8页144条零重复): hot_score=最高热度 / hot_collect=最高收藏 /
#     online_time=最新上架; 三者前12条两两零重合, 互不重复。
#     ★ 不传 sort 的"默认推荐流"翻页是坏的(p2 vs p3 重叠16/18, 推荐池仅~36条) —— 不能用于分类页,
#       故首页取 hot_collect(最高收藏): 确定性榜单, 翻页干净且与热度榜/新剧不重复。
#   · 筛选面板(selector_rows)的 cate_ id 空间会随时间轮换(实测约几分钟一换: 同一名称在不同
#     时段/进程对应不同 id, 拿过期 id 去筛选返 0)。故筛选值一律下发"名称", 查询时用新鲜面板
#     把名称解析成当时有效的 id(_hg_panel_map 90s 短缓存 + 空结果重解析兜底)。
#   · 列表项 series_id 与现有 /detail 链路完全兼容(详情/播放不变)。
# 三大分类 tid 固定: new(新剧·最新上架) / rank(榜单·短剧热度榜) / fenlei(分类·体裁+题材筛选)
_HG_APP_LANDPAGE = "/reading/distribution/category/landpage/v"
_HG_APP_HOST_LP = "api5-normal-sinfonlineb.fqnovel.com"   # landpage 签名主节点
_HG_APP_HOST_ALT = "api5-normal-sinfonlinea.fqnovel.com"  # landpage 备用节点(主节点失败时兜底)
_HG_GENRE = {"真人剧": "short_play", "短剧": "short_play", "漫剧": "comic_series", "AI剧": "ai_series"}
# 稳定枚举维度: 名称 -> 值(不随面板轮换变化)
_HG_SORT_NAME = {"最新上架": "online_time", "最新": "online_time", "最高热度": "hot_score",
                 "热度": "hot_score", "hot": "hot_score", "最高收藏": "hot_collect", "收藏": "hot_collect"}
_HG_GENDER_NAME = {"男频": "1", "男": "1", "女频": "0", "女": "0"}
_HG_DAYS_NAME = {"7天内上新": "days_7", "14天内上新": "days_14", "30天内上新": "days_30", "90天内上新": "days_90"}
# cate 维度: 壳筛选 key -> landpage select_items 键(值需经面板 名称->id 实时解析)
_HG_CATE_DIMS = {"theme": "category_dim_theme", "setting": "category_dim_role",
                 "background": "category_dim_epoch"}
# 榜单类型: 名称 -> (landpage genre 值, sort 值); genre 空串=不传体裁(全站热度总榜)
#   逆自官网 hongguoduanju.com 榜单页(hot-drama 总榜 / hot-real-drama 真人剧 / hot-ai-drama AI剧 / hot-comic-drama 漫剧)
_HG_BOARD = [
    ("热度总榜", ("", "hot_score")),
    ("真人剧榜", ("short_play", "hot_score")),
    ("漫剧榜", ("comic_series", "hot_score")),
    ("AI剧榜", ("ai_series", "hot_score")),
]
# 分类栏(最终顺序): 新剧(最新上架) -> 榜单(热度榜, 可筛体裁) -> 分类(体裁+题材, 可筛选)
#   参考官网 /分类 页(体裁频道 + 题材选择器) 与 /榜单 页(4 个热度榜) 结构制作。
_HG_CATS = [("新剧", "new"), ("榜单", "rank"), ("分类", "fenlei")]

# ---- 第三通道: 短剧 feed 接口兜底 (2026-11-11, 依据 指南 §12.3 真机 logcat) ----
# 真人剧能播是因为它走 ShortSeriesActivity 的 playlet/video_detail 链路, 与书城 landpage 无关。
# 这里把这 6 条接口接成**最后一道兜底**: 只在 landpage / 官网 SSR / multi_video_model
# 全部落空时启用, 任何一条失败都不影响既有主链路。签名复用 _core_sixgod, 不新增算法。
_HG_API_HOST = "api5-normal-sinfonlineb.fqnovel.com"       # 与 multi_video_model 同节点
_HG_API_HOST_ALT = "api5-normal-sinfonlinea.fqnovel.com"   # 备用节点
_HG_API_VIDEO_DETAIL = "/novel/player/video_detail/v1/"
_HG_API_PACK_FIELDS = "/reading/distribution/video_pack_fields/video_playback/v1"
_HG_API_SERIES_DETAIL = "/reading/distribution/content_extra_infos/series_detail_page/v1"
_HG_API_TAG_INFO = "/reading/playlet/shortbuy_api/mget_tag_info/v1/"
_HG_API_AIGC_INIT = "/reading/playlet/shortbuy_api/get_aigc_init_data/v1/"
_HG_API_COMMENT = "/novel/commentapi/comment/list/%s/v1/"
_HG_API_TTL = 300.0          # 兜底结果缓存 5 分钟, 免风控期反复签名
_HG_API_ENABLED = True        # 总开关: 置 False 即回到"只有 landpage + 官网 SSR"的旧行为

# ---- landpage 失败兜底: 官网 SSR 第二通道 (2026-11-09) ----
# 依据 hongguoTV-PC(backend/vendor/hongguo.cjs) 与 HGTV 1.3.5.1 的架构结论:
# 官网 SSR 的 _ROUTER_DATA / /rank/hot-*-drama 不依赖六神签名与设备身份,
# 是与 App API 完全独立的通道。App 侧 landpage 一旦被风控/节点故障/设备注册失败,
# 用官网 SSR 顶上, 首页与三个分类栏就不会整屏空白。
_HG_SSR_BOARD = {                       # 榜单筛选名 -> 官网榜单路由
    "热度总榜": "hot-drama",
    "真人剧榜": "hot-real-drama",
    "漫剧榜": "hot-comic-drama",
    "AI剧榜": "hot-ai-drama",
}
_HG_SSR_GENRE_SLUG = {                  # landpage genre -> 官网频道 slug
    "short_play": "real-drama",
    "comic_series": "comic-drama",
    "ai_series": "ai-drama",
}
_HG_SSR_TTL = 60.0                     # 兜底结果短缓存, 避免风控期每次翻页跑三传输

# ============================================================================
# [2026-11-27 移植] V5 播放签名通道 (medusa v5 / helios / ttEncrypt 设备注册)
# ----------------------------------------------------------------------------
# 来源: D:/A/TVBox/PY源/红果短剧修复-黑大帅.py 第 4180~5302 行（作者原注释保留在下方）
# 背景: 本插件原有的 App 通道(hiker/medusa 551)取 video_model/v1 只回 HTTP 200 + 0 字节，
#       play-info 再回 400 protected_playback_unavailable，整条线路 502 播不出。
#       V5 通道用 medusa v5 签名 + 一次性匿名设备注册，实测能拿到完整 video_model
#       (video_list 5 档 / video_meta.definition / encrypt_info.spade_a)，
#       且字段与本插件既有解码链路完全同构 —— 直接喂给 _stream_session_build 即可。
# 适配: 只把 requests.post 换成插件自带的 urllib 版 _gpost（壳内无 requests 依赖）。
# ============================================================================

# ============================================================================
# v5 播放签名 + ttEncrypt 设备注册（Android v04.10.03 Medusa/Helios/Khronos）
# 2026-11-16 起上游换 a 域名 /novel/player/multi_video_model/player/v1，校验
# v5 medusa/helios/khronos 签名（旧 551 Argus/Ladon 被拒）。移植自
# hongguo-web-main/server/src/core/pure-sign.js 与 service/playback-device.js，
# 已用黄金向量逐字节校准。所有符号加 _v5_ 前缀，避免与既有代码重名。
# ============================================================================

# ---------- from _std_aes.py ----------
# -*- coding: utf-8 -*-
"""标准 AES-128 纯 Python 实现（仅加密），供 ttEncrypt 无第三方库兜底。
算法与主文件已验证的 _PureAES128 一致（扁平 16 字节状态）。"""
_v5_SBOX = (
    99,124,119,123,242,107,111,197,48,1,103,43,254,215,171,118,202,130,201,125,250,89,71,240,
    173,212,162,175,156,164,114,192,183,253,147,38,54,63,247,204,52,165,229,241,113,216,49,21,
    4,199,35,195,24,150,5,154,7,18,128,226,235,39,178,117,9,131,44,26,27,110,90,160,82,59,214,
    179,41,227,47,132,83,209,0,237,32,252,177,91,106,203,190,57,74,76,88,207,208,239,170,251,67,
    77,51,133,69,249,2,127,80,60,159,168,81,163,64,143,146,157,56,245,188,182,218,33,16,255,243,
    210,205,12,19,236,95,151,68,23,196,167,126,61,100,93,25,115,96,129,79,220,34,42,144,136,70,
    238,184,20,222,94,11,219,224,50,58,10,73,6,36,92,194,211,172,98,145,149,228,121,231,200,55,
    109,141,213,78,169,108,86,244,234,101,122,174,8,186,120,37,46,28,166,180,198,232,221,116,31,
    75,189,139,138,112,62,181,102,72,3,246,14,97,53,87,185,134,193,29,158,225,248,152,17,105,
    217,142,148,155,30,135,233,206,85,40,223,140,161,137,13,191,230,66,104,65,153,45,15,176,84,
    187,22)
_v5_RCON = (0x00, 0x01, 0x02, 0x04, 0x08, 0x10, 0x20, 0x40, 0x80, 0x1B, 0x36)
# ShiftRows 置换（与主文件一致）
_v5__SHIFT = (0, 5, 10, 15, 4, 9, 14, 3, 8, 13, 2, 7, 12, 1, 6, 11)


def _v5__expand_key(key):
    w = list(key)
    for i in range(4, 44):
        t0, t1, t2, t3 = w[-4], w[-3], w[-2], w[-1]
        if i % 4 == 0:
            t0, t1, t2, t3 = _v5_SBOX[t1], _v5_SBOX[t2], _v5_SBOX[t3], _v5_SBOX[t0]
            t0 ^= _v5_RCON[i // 4]
        base = (i - 4) * 4
        w.extend((w[base] ^ t0, w[base + 1] ^ t1, w[base + 2] ^ t2, w[base + 3] ^ t3))
    return w


def _v5__xtime(a):
    return ((a << 1) ^ 0x1B) & 0xFF if a & 0x80 else (a << 1) & 0xFF


def _v5_encrypt_block(rk, block):
    s = list(block)
    for i in range(16):
        s[i] ^= rk[i]
    for rnd in range(1, 10):
        s = [_v5_SBOX[b] for b in s]
        s = [s[i] for i in _v5__SHIFT]
        for c in range(4):
            i = c * 4
            a, b, cc, d = s[i], s[i + 1], s[i + 2], s[i + 3]
            t = a ^ b ^ cc ^ d
            u = a
            a ^= t ^ _v5__xtime(a ^ b)
            b ^= t ^ _v5__xtime(b ^ cc)
            cc ^= t ^ _v5__xtime(cc ^ d)
            d ^= t ^ _v5__xtime(d ^ u)
            s[i], s[i + 1], s[i + 2], s[i + 3] = a, b, cc, d
        off = rnd * 16
        for i in range(16):
            s[i] ^= rk[off + i]
    s = [_v5_SBOX[b] for b in s]
    s = [s[i] for i in _v5__SHIFT]
    for i in range(16):
        s[i] ^= rk[160 + i]
    return bytes(s)


def _v5_std_aes_cbc_encrypt(key, iv, data):
    assert len(data) % 16 == 0 and len(key) == 16 and len(iv) == 16
    rk = _v5__expand_key(key)
    prev = iv
    out = bytearray()
    for at in range(0, len(data), 16):
        block = bytes(x ^ y for x, y in zip(data[at:at + 16], prev))
        prev = _v5_encrypt_block(rk, block)
        out.extend(prev)
    return bytes(out)


# ---------- from v5sign.py ----------
# -*- coding: utf-8 -*-
"""红果 v5 播放签名（Android v04.10.03 Medusa/Helios/Khronos）纯 Python 移植。

逐字节对齐 hongguo-web-main/server/src/core/pure-sign.js 的 v5 链路：
  hashF13v5 -> medusaV5(AesV3/V5_SBOX) + heliosV5 + branchV5 -> signPlaybackV5

无第三方依赖：SM3 用 SM3 类兜底，AES 变体 AesV3 用纯 Python 实现。
"""

_v5_U32 = 0xFFFFFFFF
_v5_U64 = (1 << 64) - 1
_v5_M64 = _v5_U64


# ---------------- 32 位运算（对齐 JS `|0` / `>>>`） ----------------
def _v5_u32(x):
    return int(x) & _v5_U32


def _v5_i32(x):
    x = int(x) & _v5_U32
    return x - (1 << 32) if x & 0x80000000 else x


def _v5_rotl(x, n):
    x = _v5_u32(x); k = n & 31
    return _v5_u32((x << k) | (x >> ((32 - k) & 31)))


def _v5_ror(x, n):
    x = _v5_u32(x); k = n & 31
    return _v5_u32((x >> k) | (x << ((32 - k) & 31)))


def _v5_rotl8(x):
    return ((x << 4) | (x >> 4)) & 0xFF


def _v5_rotl8_3(x):
    return ((x << 3) | (x >> 5)) & 0xFF


def _v5_le32(v):
    return struct.pack("<I", _v5_u32(v))


def _v5_be32(v):
    return struct.pack(">I", _v5_u32(v))


def _v5_read_le32(b, off):
    return _v5_i32(int.from_bytes(b[off:off + 4], "little"))


def _v5_read_be32(b, off):
    return _v5_i32(int.from_bytes(b[off:off + 4], "big"))


def _v5_put_be32(buf, off, v):
    buf[off:off + 4] = _v5_be32(v)


def _v5_rotr64(x, n):
    v = int(x) & _v5_M64
    k = n & 63
    if k == 0:
        return v
    return ((v >> k) | (v << (64 - k))) & _v5_M64


def _v5_xor_bytes(a, b):
    bl = len(b)
    return bytes(x ^ b[i % bl] for i, x in enumerate(a))


def _v5_md5(data):
    return hashlib.md5(data).digest()


# ---------------- SM3（纯 Python，TVBox 无 hashlib.sm3） ----------------
def _v5__sm3_rotl(x, k):
    k &= 31
    x &= _v5_U32
    if k == 0:
        return x
    return ((x << k) | (x >> (32 - k))) & _v5_U32


class _v5__SM3Impl:
    _IV = [0x7380166F, 0x4914B2B9, 0x172442D7, 0xDA8A0600,
           0xA96F30BC, 0x163138AA, 0xE38DEE4D, 0xB0FB0E4E]

    def __init__(self, data: bytes):
        h = list(self._IV)
        n = len(data)
        bitlen = n * 8
        msg = bytearray(data)
        msg.append(0x80)
        while len(msg) % 64 != 56:
            msg.append(0)
        msg += bitlen.to_bytes(8, "big")
        for off in range(0, len(msg), 64):
            w = [int.from_bytes(msg[off + i * 4:off + i * 4 + 4], "big") for i in range(16)]
            for j in range(16, 68):
                x = w[j - 16] ^ w[j - 9] ^ _v5__sm3_rotl(w[j - 3], 15)
                w.append(_v5_u32(x ^ _v5__sm3_rotl(x, 15) ^ _v5__sm3_rotl(x, 23)
                             ^ _v5__sm3_rotl(w[j - 13], 7) ^ w[j - 6]))
            w1 = [w[j] ^ w[j + 4] for j in range(64)]
            a, b, c, d, e, f, g, hh = h
            for j in range(64):
                tj = 0x79CC4519 if j < 16 else 0x7A879D8A
                ss1 = _v5__sm3_rotl(_v5_u32(_v5__sm3_rotl(a, 12) + e + _v5__sm3_rotl(tj, j)), 7)
                ss2 = ss1 ^ _v5__sm3_rotl(a, 12)
                if j < 16:
                    ff = a ^ b ^ c
                    gg = e ^ f ^ g
                else:
                    ff = (a & b) | (a & c) | (b & c)
                    gg = (e & f) | ((~e & _v5_U32) & g)
                tt1 = _v5_u32(ff + d + ss2 + w1[j])
                tt2 = _v5_u32(gg + hh + ss1 + w[j])
                d, c, b, a = c, _v5__sm3_rotl(b, 9), a, tt1
                hh, g, f, e = g, _v5__sm3_rotl(f, 19), e, _v5_u32(tt2 ^ _v5__sm3_rotl(tt2, 9) ^ _v5__sm3_rotl(tt2, 17))
            h = [_v5_u32(x ^ y) for x, y in zip(h, [a, b, c, d, e, f, g, hh])]
        self._h = b"".join(x.to_bytes(4, "big") for x in h)

    def digest(self):
        return self._h


def _v5_sm3(data: bytes) -> bytes:
    try:
        return hashlib.new("sm3", data).digest()
    except Exception:
        return _v5__SM3Impl(data).digest()


# ---------------- protobuf 手写编码 ----------------
def _v5_varint(value):
    n = int(value)
    out = bytearray()
    while n > 127:
        out.append((n & 127) | 128)
        n >>= 7
    out.append(n)
    return bytes(out)


def _v5_zigzag(value):
    value = int(value)
    return (-value * 2 - 1) if value < 0 else value * 2


def _v5_proto_field(tag, value, typ):
    if value is None:
        return b""
    if typ == "string" and value == "":
        return b""
    if typ in ("bytes", "message"):
        body = bytes(value)
        head = _v5_varint((tag << 3) | 2) + _v5_varint(len(body))
    elif typ == "string":
        body = str(value).encode("utf-8")
        head = _v5_varint((tag << 3) | 2) + _v5_varint(len(body))
    elif typ == "float":
        body = struct.pack("<f", float(value))
        head = _v5_varint((tag << 3) | 5)
    else:
        v = int(value)
        head = _v5_varint(tag << 3)
        body = _v5_varint(_v5_zigzag(v) if typ == "sint" else v)
    return head + body


def _v5_proto(fields):
    return b"".join(
        _v5_proto_field(f[0], f[1], str(f[2]) if len(f) > 2 else "string")
        for f in fields)


# ---------------- hashF13 家族 ----------------
_v5_HASH_TABLE = [
    0xebb64faf, 0x07aadcc2, 0xcf3187bf, 0xe01138ff, 0x6d0bfcff, 0x5a30a3be, 0xb41ad638, 0x34180eb8,
    0xf233eb6f, 0xb1a584cc, 0xccc30dc7, 0x47d1db51, 0xd55653de, 0x70a84fa1, 0x57473c12, 0xf76f0288,
    0x2c077f0a, 0xda0dcad0, 0xfbb86f6c, 0xfdc4cf00, 0x688a020d, 0xe676c6a6, 0x8cd6338b, 0x1a3c8d0e,
    0xcce8b06b, 0x6ad0ed0b, 0xa0522717, 0xdc71ac83, 0x2285db71, 0xd5b4dda6, 0x736f8650, 0x6560306c,
    0x617ce2a6, 0xe423417e, 0x0a40e143, 0x544e4032, 0x88dffb2a, 0x716c1ae0, 0x4c467a88, 0x05b23bb3,
    0xe1d0b866, 0xbaa3dcb8, 0xae3374d3, 0xc3381a50, 0x1702f75b, 0xfe6da368, 0xf0b4cf48, 0x4e0ffbb8,
    0x72aad10d, 0x26c53a3d, 0xf2bce0f6, 0xb4557581, 0x4a257fdd, 0x8c3182a2, 0xab0b3b86, 0x3d5dfb14,
    0x4f103634, 0xd37b52d7, 0x444eff16, 0xeb0a33d1, 0x6ca86f6e, 0x0284ba7, 0x08387cfa, 0x5fb37586,
]


def _v5_get_iv(iv, data):
    value = _v5_i32(iv)
    for i, d0 in enumerate(data):
        d = d0 & 0xFF
        if (i & 1) == 0:
            value = _v5_i32((_v5_u32(value) >> 4) ^ _v5_u32(value) ^ (value << 6) ^ d)
        else:
            value = _v5_i32(~((_v5_u32(value) >> 7) ^ _v5_u32(value) ^ (d | (value << 12))))
    return value


def _v5_sum_md5(data):
    check = 0x20220420
    for i in range(12):
        temp = ((check >> 3) ^ check) if (i & 1) == 0 else ((check >> 5) ^ check)
        if (i & 1) == 0:
            check = (data[i] & 0xFF) ^ (check << 7)
        else:
            check = (data[i] & 0xFF) | (check << 11)
            check = ~check
        check = (check ^ temp) & _v5_U32
    return _v5_u32(_v5_u32(check | 4) ^ 0x1000000)


def _v5_hash_f13v5(query_sm3: bytes, body_md5: bytes, ts_bytes: bytes, khronos: int) -> bytes:
    iv_v1 = _v5_i32(0x9D4A97C2)
    count_v1 = (iv_v1 + khronos + 1) & 255
    count_v2 = _v5_i32(iv_v1 + khronos)
    tt = [_v5_ror(x, count_v1) for x in _v5_HASH_TABLE]
    n0 = (count_v2 + 2) & 7
    seed = [0xFA, 0x45, 0x61, 0xD7]
    pad = bytes(((s | (s << 8)) >> n0) & 255 for s in seed)
    data = query_sm3 + body_md5 + ts_bytes + pad + bytes.fromhex("00000000000001a0")

    di = [0] * ((len(data) // 4) + 112 + 16)
    di_len = 0
    for i in range(0, len(data) - 3, 4):
        di[di_len] = _v5_read_be32(data, i)
        di_len += 1
    di0 = di[0]
    for i in range(112):
        di1 = di[i + 1]
        di14 = di[i + 14]
        r1 = _v5_rotl(di1, 14) ^ _v5_rotl(di1, 25) ^ (_v5_u32(di1) >> 3)
        r2 = _v5_rotl(di14, 13) ^ _v5_rotl(di14, 15) ^ (_v5_u32(di14) >> 10)
        di[di_len] = _v5_i32(di0 + di[i + 9] + r1 + r2)
        di_len += 1
        di0 = di1

    init_raw = [0x7ABA4FC8, 0x67166507, 0x6403FA00, 0x340F512F,
                984304912, 3005047866, 2874125293, 2152413264]
    init = [_v5_ror(x, count_v2 & 31) for x in init_raw]
    chosen = [96, 1, 3, 4, 0, 6, 5, 2, 0, 7, 7]
    d = list(init)
    for i in range(chosen[0]):
        base = _v5_i32(iv_v1 + i)
        n0v = di[base & 127]
        n1 = ((d[chosen[3]] ^ d[chosen[4]]) & d[chosen[1]]) ^ d[chosen[3]]
        n2 = _v5_rotl(d[chosen[1]], 26) ^ _v5_rotl(d[chosen[1]], 21) ^ _v5_rotl(d[chosen[1]], 7)
        n4 = _v5_i32(n0v + n1 + n2 + tt[base & 63] + d[chosen[5]])
        n5 = _v5_rotl(d[chosen[2]], 30) ^ _v5_rotl(d[chosen[2]], 19) ^ _v5_rotl(d[chosen[2]], 10)
        n6 = (d[chosen[2]] & d[chosen[6]]) | ((d[chosen[2]] | d[chosen[6]]) & d[chosen[7]])
        n7 = _v5_i32(n5 + n6)
        old = d[chosen[9]]
        last = d[-1]
        for k in range(len(d) - 1, 0, -1):
            d[k] = d[k - 1]
        d[0] = last
        d[chosen[10]] = _v5_i32(n7 + n4)
        d[chosen[8]] = _v5_i32(old + n4)
    ret = bytearray(32)
    for i in range(8):
        _v5_put_be32(ret, i * 4, _v5_i32(d[i] + init[i]))
    for i in range(16):
        ret[i] ^= ret[i + 16]
    return bytes(ret[:16]) + _v5_le32(_v5_u32(_v5_sum_md5(bytes(ret[:16])) | 0x20))


# ---------------- AesV3（v5 自定义 S 盒 AES 变体） ----------------
_v5_V5_SBOX_HEX = (
    '53290fe9e51f316f90f74a7e034d367784ab49237cd0135cdc632c322fd3be0e'
    '2624a417ecd9151a7ff64f60730a87f9445ec6ada2f865d22b696c4188f24c0d'
    'f37b75510b939f6bc2fe6883e68bc8c722181ba0bdb08c9871b50c9a16b46ee'
    'a8eed20ba4b8a14e0fcf1468dbbef05a93e5a9d7dcf06898635c1fd99f5de287a'
    '80c594daaab19b6279fbd75070cb52eb2555c456e39e7839853874e2f0013ac0'
    'b64742d8ca10e4b79c955de8b843ce4ed464a6a72ed508091c92e7b3eedd1e1d'
    'd12afac321618fa3d65f9167c982f43d66a53c6a1997585b346dbf9672ff37cd'
    'bc073b2dae11453304df00815476b2a13fccdb30b957a8acafe1274002485912'
    '38922563e36406d37a24100b7902a028044e218453c2a399199c9d13dc40c55b'
    'a67e502273850ebdc1a2e2188b8f2d9e3cb909b8c46a2a9f4a6dd93007eafa65'
    'b7b3a881aa908cc74f0ad76bbbb58617c37012ca05a469fd44e62eecf1e4272c'
    'e860c0ae5eadf99b20d8f0234174006f3f110d7657d01645d4eff8f71471cbfe'
    '1cb2f52648727bf3c9de55153e031b4d61757db63dbf7782eeafe9018a889136'
    '2fb14759ac32bab03b349aeb5a377c5156be4c8dfbe13a684bda39cf836697c8'
    '94545fe0f2491acea9fc6252f4ff1e0fe72bd2df6e67a7f635e5bcc6d1a5dd95'
    '1d89960887a18eb40c785cdb1f80ed42299333ab98cdd67f316cd54346585dcc'
    'd759fb722789b08807cc0fda293f7e5e1819bb0353517020b31d3d00374952be'
    'a2c421e862040a9ec892a05b266b7a0d0cc316f483b81af39715657ffe32ad8d'
    'e0c13077646035236ee5363e5f900e9a7cf850a81cd9960b6df73317226f99ea'
    'a6fff15cec34acb98246639b918ab2851466a7cdfc4ad1b52c2ae95a58d3734e'
    '47ddd5b7560193f644ef9c408b7dee39b4d6aabf4de761e3252d4c7ba3843187'
    '745d55e6a5db05d42b45caed43c0c5d0b64bfa9d94a4a9d8f2f0e1a108dcfd28'
    '8fd2bc1fc7bd675412138169cb09249875ba3b68cfb11180afae104fc9789571'
    'c6dfce02413886796ae21e3c488cc21b9f423a066c2eabf98e2fdeeb5776e4f5'
    'd09a515ba58cbbab3e37b09fd4f6d9244df80512e84cd7956be301cf64f1429d'
    '58577cc241f3a2c655144f81aaf95a4e108da894b38970561ae9002619fbbac9'
    '1fa922ed202bfc62cb08e0de2a7f3631435f8b47c8a3c563b4db4071ce74c46d'
    'a6fa696a9e282d1e825d663b93bfd56c48dce1884bb10fccea063929f746443f'
    'd830a4232e53da21a1f2d1bdfebc3a02c10a1b8ad31d04fd616590d272ac737e'
    '98eb33af60528716bee78ec0ee8699031177277d9cff32542c67caf5f4459168'
    '1335ae0e178f3409a7803db83892dde5b9b7f0c750e24aef077badd678a09b85'
    '0b84ec1597e4963cb5e675df1c0d6fb618496ecd76c35c798325590c2fb27a5e')
_v5_V5_SBOX = bytes.fromhex(_v5_V5_SBOX_HEX)


def _v5__aes_src(data, idx):
    return (data[idx] & 0xFF) if idx < len(data) else 0


def _v5__aes_put(out, idx, value):
    if 0 <= idx < len(out):
        out[idx] = value & 0xFF


def _v5__aes_xt(x):
    return ((x << 1) ^ (0x1B if (x & 128) else 0)) & 0xFF


def _v5__aes_mix(rows):
    for i in range(4):
        t = rows[0][i] ^ rows[1][i] ^ rows[2][i] ^ rows[3][i]
        u = rows[0][i]
        rows[0][i] ^= t ^ _v5__aes_xt(rows[0][i] ^ rows[1][i])
        rows[1][i] ^= t ^ _v5__aes_xt(rows[1][i] ^ rows[2][i])
        rows[2][i] ^= t ^ _v5__aes_xt(rows[2][i] ^ rows[3][i])
        rows[3][i] ^= t ^ _v5__aes_xt(rows[3][i] ^ u)


class _v5_AesV3:
    CON2_TABLE = [[2, 0, 3, 1], [1, 3, 2, 0], [3, 2, 1, 0], [2, 3, 1, 0]]
    ORDER_TABLE = [
        [0, 9, 14, 15, 4, 13, 2, 7, 8, 1, 6, 3, 12, 5, 10, 11],
        [0, 9, 14, 11, 4, 13, 2, 3, 8, 1, 6, 15, 12, 5, 10, 7],
        [0, 9, 14, 3, 4, 13, 2, 15, 8, 1, 6, 11, 12, 5, 10, 7],
        [0, 9, 14, 15, 4, 13, 2, 3, 8, 1, 6, 11, 12, 5, 10, 7],
    ]
    WIRE = [6, 5, 3, 4, 2, 7, 1, 0]
    COMPACT = [1, 7, 3, 6, 2, 0, 4, 5]
    INIT = [0xBBB5DE72, 0xD4638D5B, 0x92A5F73B, 0x89F8A1C9]

    def __init__(self, key: bytes, khronos: int):
        self.word_size = khronos & 3
        ws = self.word_size
        self.box = _v5_V5_SBOX[ws * 256:(ws + 1) * 256]
        self.con2 = self.CON2_TABLE[ws]
        self.order = self.ORDER_TABLE[ws]
        init = self.INIT[ws]
        initial = _v5_le32(init) * 4
        mk = _v5_xor_bytes(initial, key)
        expanded = bytearray(mk + bytes(32))
        rounds = 8
        for i in range(4, 12):
            at = 4 * (i - 1)
            a = expanded[at] & 0xFF
            b = expanded[at + 1] & 0xFF
            c = expanded[at + 2] & 0xFF
            d = expanded[at + 3] & 0xFF
            if (i & 3) == 0:
                t = ((init >> (rounds & 24)) ^ self.box[b]) & 255
                b = self.box[c]
                c = self.box[d]
                d = self.box[a]
                a = t
            rounds += 2
            expanded[at + 4] = a ^ (expanded[at - 12] & 0xFF)
            expanded[at + 5] = b ^ (expanded[at - 11] & 0xFF)
            expanded[at + 6] = c ^ (expanded[at - 10] & 0xFF)
            expanded[at + 7] = d ^ (expanded[at - 9] & 0xFF)
        self.keys = [[expanded[i * 4 + j] & 0xFF for j in range(4)] for i in range(12)]

    def _add(self, rows, key):
        for i in range(4):
            for j in range(4):
                rows[i][j] ^= key[i][j]

    def _add_con(self, rows, ks):
        for i in range(4):
            for j in range(4):
                rows[i][j] ^= ks[i][self.con2[j]]

    def _sub(self, rows):
        for i in range(4):
            for j in range(4):
                rows[i][j] = self.box[rows[i][j]] & 0xFF
        old = [r[:] for r in rows]
        for i in range(4):
            rows[i] = old[self.con2[i]]

    def _shift(self, rows):
        flat = bytes(rows[i][j] & 0xFF for i in range(4) for j in range(4))
        for i in range(16):
            rows[i // 4][i % 4] = flat[self.order[i]] & 0xFF

    def _shift_con(self, rows):
        old = [r[:] for r in rows]
        for i in range(4):
            for j in range(4):
                rows[i][j] = old[i][self.con2[j]]

    def _sub_keys(self, frm):
        return [self.keys[frm + i][:4] for i in range(4)]

    def _block(self, value):
        rows = [[value[i * 4 + j] & 0xFF for j in range(4)] for i in range(4)]
        self._add_con(rows, self._sub_keys(0))
        for i in range(1, 3):
            self._sub(rows)
            self._shift(rows)
            if i == 1:
                self._shift_con(rows)
                _v5__aes_mix(rows)
            self._add_con(rows, self._sub_keys(i * 4))
        self._add(rows, self._sub_keys(4))
        return bytes(rows[i][j] & 0xFF for i in range(4) for j in range(4))

    def encrypt(self, data: bytes, iv: bytes) -> bytes:
        wire, compact = self.WIRE, self.COMPACT
        plaintext = bytearray(32)
        for i in range(31):
            at = i * 8
            acc = 0
            for j in range(8):
                acc |= (((_v5__aes_src(data, at + j) >> wire[j]) & 1) << compact[j])
            plaintext[i] = acc & 0xFF
        plaintext[31] = 1
        blocks = []
        previous = bytes(iv)
        for i in range(0, len(plaintext), 16):
            value = self._block(_v5_xor_bytes(bytes(plaintext[i:i + 16]), previous))
            blocks.append(value)
            previous = value
        key = b"".join(blocks)
        out = bytearray(data)
        for i in range(31):
            at = i * 8
            k = key[i] & 0xFF
            for j in range(8):
                bit = wire[j]
                mask = (1 << bit) & 0xFF
                _v5__aes_put(out, at + j,
                         (_v5__aes_src(out, at + j) & ((~mask) & 0xFF))
                         | (((k >> compact[j]) & 1) << bit))
        return bytes([key[-1]]) + bytes(out)


# ---------------- xmxor / keyHash ----------------
def _v5_xmxor(data: bytes, key: bytes) -> bytes:
    n = len(data)
    encoded = bytearray(n)
    for i in range(n):
        at = (i * 4) & 28
        d0 = key[at] & 0xFF
        d1 = key[at + 1] & 0xFF
        d2 = _v5_rotl8(data[i] & 0xFF) + d0
        d2 = (~d2) ^ d1
        d2 = _v5_rotl8_3(d2 & 0xFF)
        d2 = (d2 + d1) & 255
        d2 = (d2 ^ d0) & 255
        encoded[n - i - 1] = (~d2) & 255
    last = (encoded[-1] ^ encoded[-2]) & 255
    first = encoded[0] & 0xFF
    encoded[0] = ((~last) + first) & 255
    encoded[1] = ((encoded[0] ^ encoded[-1] ^ 254) + encoded[1]) & 255
    encoded[2] = (encoded[2] + (((last - first) ^ _v5_rotl8_3(encoded[1] & 0xFF)) ^ 2)) & 255
    for i in range(n - 4):
        temp = _v5_rotl8_3(encoded[i + 2] & 0xFF) ^ encoded[i + 1] ^ (i + 3)
        encoded[i + 3] = ((~temp) + encoded[i + 3]) & 255
    encoded[-1] = (encoded[-1] ^ encoded[-2]) & 255
    total = sum(encoded[i + 1] & 0xFF for i in range(n - 1))
    encoded[0] = ((encoded[0] ^ encoded[1]) + total) & 255
    return bytes(encoded)


def _v5_key_hash(sign_key: bytes, random: int):
    h = _v5_sm3(sign_key + _v5_le32(random) + sign_key)
    d1 = (random >> 16) & 255
    d2 = (((d1 << 11) | (random >> 24)) ^ (d1 >> 5) ^ d1)
    d2 = ~d2
    return h, _v5_le32(d2)


# ---------------- v5 medusa / helios / branch ----------------
_v5_V5_MAGIC = bytes.fromhex("2d4b4fca49750d433fb5ae2c226dcc56")
_v5_V5_LICENSE = "646637794"
_v5_V5_SIGN_KEY = bytes.fromhex("b23c2a470a20d105dc3f8c4438f8272ed46d6c89ffdcdedd5108698d26e9489d")

# 进程级随机（与 pure-sign.js 一致：模块加载时生成一次）
_v5_PROCESS_NONCE = base64.urlsafe_b64encode(os.urandom(18)).decode().rstrip("=")
_v5_PROCESS_STARTED = int(time.time() * 1000)


def _v5_rnd_int32():
    return int.from_bytes(os.urandom(4), "big")


def _v5_medusa_v5(url: str, body: bytes | None, khronos: int, who: dict) -> str:
    body_md5 = _v5_md5(body) if body else bytes(16)
    qpos = url.find("?")
    query = url[qpos + 1:] if qpos >= 0 else ""
    query_bytes = query.encode("utf-8")
    query_sm3 = _v5_sm3(query_bytes)
    ts = _v5_le32(khronos)
    f13 = _v5_hash_f13v5(query_sm3, body_md5, ts, khronos)

    version = who["version_name"]
    device_info = _v5_proto([
        [1, 1, "sint"], [2, 2, "sint"], [3, "8662"], [4, who["device_id"]],
        [5, _v5_PROCESS_NONCE], [6, "!noperm!"], [12, "Asia/Shanghai,8"], [13, "zh_CN"],
        [22, who["os_version"]], [25, _v5_PROCESS_STARTED, "sint"],
        [30, who["device_type"]], [31, "HONOR"], [32, who["device_type"]], [34, "HONOR"],
    ])
    env = _v5_proto([
        [6, "v04.10.03.04-bugfix"], [8, who["channel"]],
        [12, device_info, "message"], [14, version],
    ])
    message = _v5_proto([
        [1, _v5_V5_MAGIC, "bytes"], [2, 5, "sint"], [3, _v5_rnd_int32(), "sint"],
        [4, "8662"], [5, who["device_id"]], [6, _v5_V5_LICENSE],
        [7, version], [8, "v04.10.03-ml-android"], [9, 0x040A0300, "sint"],
        [10, bytes(8), "bytes"], [12, khronos, "sint"], [13, f13, "bytes"],
        [14, query_sm3[:6], "bytes"],
        [15, _v5_proto([[1, 1, "sint"], [2, 1, "sint"], [3, 1, "sint"], [5, 1, "sint"]]), "message"],
        # 2026-11-23 上游把 v5 medusa 明文 wire field 21 由 377 改为 312；
        # 继续用 377 会被服务端判为无效签名并回 200/0B（本次失效根因）。
        [17, khronos, "sint"], [20, "none"], [21, 312, "sint"], [23, env, "message"],
        [24, '{"cmr":16777216,"cmr2":16777216,"un_h":11,"vpn":0,"kd":0,"dyn":"","do":1,"tk":true}'],
    ])

    nonce = _v5_rnd_int32()
    hash_, seed = _v5_key_hash(_v5_V5_SIGN_KEY, nonce)
    transformed = bytearray(_v5_xmxor(message, hash_))
    transformed = bytearray(8) + transformed
    transformed.reverse()
    for i in range(len(transformed)):
        transformed[i] = (transformed[i] ^ seed[(~i) & 3]) & 0xFF
    check = (((query_sm3[0] & 63) << 14) | 0x18000001 | ((f13[0] & 63) << 8)) & _v5_U32
    xm_rand = _v5_rnd_int32()
    packed = (bytes([0xCA]) + _v5_le32(xm_rand) + _v5_le32(check) + bytes(transformed)
              + bytes([(nonce >> 16) & 255, (nonce >> 24) & 255]))
    encrypted = _v5_AesV3(_v5_md5(_v5_V5_SIGN_KEY[:16]), khronos).encrypt(
        packed, _v5_md5(_v5_V5_SIGN_KEY[16:32]))
    prefix = bytearray(_v5_le32(5) + _v5_V5_MAGIC)
    ts_le = _v5_le32(khronos)
    for i in range(len(prefix)):
        prefix[i] ^= ts_le[i & 3]
    return base64.b64encode(
        bytes(prefix) + bytes([nonce & 255, (nonce >> 8) & 255, 0, 1]) + encrypted
    ).decode("ascii")


def _v5_helios_v5(khronos: int) -> str:
    random = _v5_rnd_int32()
    digest = _v5_md5(_v5_le32(random) + b"8662")
    hex_ascii = digest.hex().encode("ascii")
    words = [int.from_bytes(hex_ascii[i * 8:i * 8 + 8], "little") for i in range(4)]
    queue = deque([words[2], words[3]])
    b0 = words[0]
    b8 = words[1]
    table = [0] * 35
    table[0] = words[0]
    for i in range(34):
        x8 = (_v5_rotr64(b8, 8) + b0) & _v5_M64
        x8 ^= i
        queue.append(x8)
        x8 ^= _v5_rotr64(b0, 61)
        table[i + 1] = x8
        b0 = x8
        b8 = queue.popleft()
    text = ("%d-%s-8662" % (khronos, _v5_V5_LICENSE)).encode("utf-8")
    pad_len = ((len(text) + 1 + 15) // 16) * 16
    pad = bytearray([(16 - (len(text) % 16)) & 0xFF]) * pad_len
    pad[:len(text)] = text
    output = []
    for at in range(0, len(pad), 16):
        a = int.from_bytes(pad[at:at + 8], "little")
        b = int.from_bytes(pad[at + 8:at + 16], "little")
        for i in range(34):
            b = table[i] ^ ((a + _v5_rotr64(b, 8)) & _v5_M64)
            a = b ^ _v5_rotr64(a, 61)
        output.append(a.to_bytes(8, "little") + b.to_bytes(8, "little"))
    return base64.b64encode(_v5_le32(random) + b"".join(output)).decode("ascii")


def _v5_branch_v5(query_str: str, body: bytes | None, khronos: int) -> int:
    body_md5 = _v5_md5(body) if body else bytes(16)
    q = _v5_sm3(query_str.encode("utf-8"))
    iv = _v5_get_iv(_v5_get_iv(_v5_get_iv(0x20230928, q), body_md5), _v5_le32(khronos))
    return 0 if (iv & 15) == 12 else 1


def _v5_encode_v5_query(values: dict) -> str:
    parts = []
    for k, v in values.items():
        parts.append(quote(str(k), safe="*-._~") + "=" + quote(str(v), safe="*-._~"))
    return "&".join(parts)


def _v5_sign_playback_v5(base: str, values: dict, body: bytes | None, now_ms: int):
    ts = now_ms // 1000
    for offset in range(1024):
        ticket = now_ms + offset
        qv = dict(values)
        qv["_rticket"] = str(ticket)
        query = _v5_encode_v5_query(qv)
        if _v5_branch_v5(query, body, ts) != 0:
            continue
        url = base + "?" + query
        headers = {
            "x-khronos": str(ts),
            "x-helios": _v5_helios_v5(ts),
            "x-medusa": _v5_medusa_v5(url, body, ts, values),
        }
        if body:
            headers["Content-Type"] = "application/json; charset=utf-8"
            headers["x-ss-stub"] = _v5_md5(body).hex().upper()
        return url, headers
    raise RuntimeError("无法生成播放签名")


# ---------- from ttreg.py ----------
# -*- coding: utf-8 -*-
"""红果匿名播放设备注册（ttEncrypt 加密），移植自 playback-device.js。

协议：
  body = 746305100000(6B) + random(32B) + AES-128-CBC(sha512(gzip)+gzip)
  key/iv = sha512(sha512(random) + KDF_SALT) 前 32 字节（PKCS7 填充）
"""

_v5_KDF_SALT = bytes.fromhex(
    "4dd4c2e6b83162090e52b3c7a6733ba41cb2462b829ab58a196b39db57177524"
    "f49baf7f08e8d68d26a72e37c1a95a2f1f05a51892aef2949732b62a38aadd58")

_v5_REGISTER_URL = ("https://log5-applog-lf.fqnovel.com/service/2/device_register/"
                "?tt_data=a&cronet_version=8d40f833_2026-03-03&ttnet_version=4.2.243.31-douyin"
                "&use_store_region_cookie=1")
_v5_REGISTER_UA = ("com.phoenix.read/72232 (Linux; U; Android 16; zh_CN; 25053RT47C; "
               "Build/BP2A.250605.031.A3)")


def _v5__pkcs7(data: bytes) -> bytes:
    n = 16 - (len(data) % 16)
    return data + bytes([n]) * n


def _v5__aes_cbc_encrypt(key: bytes, iv: bytes, data: bytes) -> bytes:
    """标准 AES-128-CBC + PKCS7。优先 cryptography，回落 pycryptodome，最后纯 Python。"""
    data = _v5__pkcs7(data)
    try:
        from cryptography.hazmat.primitives.ciphers import Cipher, algorithms, modes
        enc = Cipher(algorithms.AES(key), modes.CBC(iv)).encryptor()
        return enc.update(data) + enc.finalize()
    except Exception:
        pass
    try:
        from Crypto.Cipher import AES
        return AES.new(key, AES.MODE_CBC, iv).encrypt(data)
    except Exception:
        pass
    # 纯 Python：标准 AES-128 兜底（TVBox 壳无第三方库时），用文件内已内联的实现
    return _v5_std_aes_cbc_encrypt(key, iv, data)


def _v5__seal(compressed: bytes, random: bytes) -> bytes:
    """ttEncrypt 封装：magic6 + random32 + AES-CBC-PKCS7(sha512(compressed)+compressed)。"""
    derived = hashlib.sha512(
        hashlib.sha512(random).digest() + _v5_KDF_SALT).digest()
    plaintext = hashlib.sha512(compressed).digest() + compressed
    return bytes.fromhex("746305100000") + random + _v5__aes_cbc_encrypt(derived[:16], derived[16:32], plaintext)


def _v5_build_body(now: int, cdid: str, random: bytes | None = None) -> bytes:
    header = {
        "display_name": "红果免费短剧", "update_version_code": 73932, "manifest_version_code": 73932,
        "app_version_minor": "7.3.9.32", "aid": 8662, "channel": "update_64", "package": "com.phoenix.read",
        "app_version": "7.3.9.32", "version_code": 73932, "sdk_version": "3.7.0-rc.34-fanqie-xiaoshuo",
        "sdk_target_version": 29, "git_hash": "3a88f4e", "os": "Android", "os_version": "16", "os_api": 36,
        "device_model": "25053RT47C", "device_brand": "Redmi", "device_manufacturer": "Redmi",
        "cpu_abi": "arm64-v8a", "release_build": "b5e187f", "density_dpi": 520, "display_density": "mdpi",
        "resolution": "1280x2772", "language": "zh", "timezone": 8, "access": "wifi", "not_request_sender": 0,
        "carrier": "CHINA MOBILE", "mcc_mnc": "46000", "rom": "eng.root.20231116.160340",
        "rom_version": "W528JS release-keys", "cdid": cdid,
        "sig_hash": "56a962410c494bbaf0b58dba20cae56f", "openudid": os.urandom(8).hex(),
        "clientudid": str(uuid.uuid4()), "ipv6_list": [], "region": "CN", "tz_name": "Asia/Shanghai",
        "tz_offset": 28800, "sim_region": "cn", "sim_serial_number": [], "oaid_may_support": False,
        "req_id": str(uuid.uuid4()), "device_platform": "android",
        "custom": {"account_region_src": "fallback", "account_region": "cn", "host_bit": 64,
                   "dragon_device_type": "phone"},
        "pre_installed_channel": "",
        "apk_first_install_time": now, "is_system_app": 0, "sdk_flavor": "china", "guest_mode": 0,
    }
    payload = {"magic_tag": "ss_app_log", "header": header, "_gen_time": now}
    compressed = gzip.compress(
        json.dumps(payload, ensure_ascii=False, separators=(",", ":")).encode("utf-8"),
        mtime=0)
    random = random if random is not None else os.urandom(32)
    return _v5__seal(compressed, random)


def _v5_build_headers(body: bytes, now: int) -> dict:
    return {
        "User-Agent": _v5_REGISTER_UA,
        "Accept": "application/json",
        "Content-Type": "application/octet-stream;tt-data=a",
        "log-encode-type": "gzip",
        "x-ss-dp": "8662",
        "x-ss-req-ticket": str(now),
        "x-vc-bdturing-sdk-version": "4.0.3.cn",
        "lc": "101",
        "sdk-version": "2",
        "passport-sdk-version": "5051452",
        "x-neptune": "-8|50:51:59:30:40:47:49:39",
        "x-ss-stub": hashlib.md5(body).hexdigest().upper(),
    }


def _v5_response_id(response: dict, name: str) -> str:
    value = response.get(name + "_str")
    if value in (None, ""):
        value = response.get(name)
    if isinstance(value, bool):
        return ""
    if isinstance(value, int):
        return str(value) if value > 0 else ""
    if isinstance(value, str):
        return value if value.isdigit() and any(c != "0" for c in value) and len(value) <= 30 else ""
    return ""


def _v5_parse_response(resp_bytes: bytes, status: int) -> dict:
    if status != 200:
        raise RuntimeError("HTTP %d" % status)
    try:
        j = json.loads(resp_bytes.decode("utf-8"))
    except Exception:
        raise RuntimeError("无效的注册响应(JSON)")
    did = _v5_response_id(j, "device_id")
    iid = _v5_response_id(j, "install_id")
    code = int(j.get("code", j.get("Code", 0)) or 0)
    if not did or not iid or code != 0:
        raise RuntimeError("无效的注册响应")
    return {"device_id": did, "iid": iid, "cdid": j.get("cdid", "")}




# ===== v5 取流入口（a 域名 player/v1 + v5 签名 + ttEncrypt 注册） =====
_V5_STATUS = {"cooldown_until": 0.0, "fail_streak": 0}
_V5_COOLDOWN_SECONDS = 180.0   # v5 失败后冷却 3 分钟再自动重探
_V5_FAIL_STREAK_LIMIT = 2

_V5_PLAYER_API = ("https://api5-normal-sinfonlinea.fqnovel.com"
                  "/novel/player/multi_video_model/player/v1")
_V5_PLAYER_UA = ("com.phoenix.read/73932 (Linux; U; Android 12; zh_CN_#Hans; "
                 "PGT-AN10; Build/V417IR;tt-ok/3.12.13.20)")
_V5_PLAYER_DEVICE = {
    "aid": "8662", "app_name": "novelread", "version_code": "74332",
    "version_name": "7.4.3.32", "channel": "vivo_8662_64",
    "device_platform": "android", "device_type": "PGT-AN10",
    "os_version": "12", "update_version_code": "74332",
}


_V5_IDENTITY_CACHE: dict = {}          # 设备身份缓存: 值=(到期时间, dict)
_V5_IDENTITY_TTL = 900.0               # 15 分钟; 官方客户端也是长期复用同一个匿名身份


def _v5_register_identity() -> dict:
    """ttEncrypt 加密注册匿名设备，返回 device_id / iid / cdid。失败抛异常。

    ★ 2026-11-27 加进程内缓存：原实现**每取一集都注册一台新设备**，
      连看 3 集就是 3 次多余注册（每次 0.3~3s，且容易被风控盯上）。
      身份对 V5 签名只是入参，复用完全合法，故按 15 分钟缓存。
    """
    cached = _V5_IDENTITY_CACHE.get("me")
    if cached and cached[0] > time.time() and isinstance(cached[1], dict):
        return dict(cached[1])
    now = int(time.time() * 1000)
    cdid = str(uuid.uuid4())
    body = _v5_build_body(now, cdid)
    headers = _v5_build_headers(body, now)
    resp = _gpost(_v5_REGISTER_URL, data=body, headers=headers, timeout=12)
    identity = _v5_parse_response(resp.content, resp.status_code)
    if isinstance(identity, dict) and identity.get("device_id"):
        _V5_IDENTITY_CACHE["me"] = (time.time() + _V5_IDENTITY_TTL, dict(identity))
    return identity


def _v5_request_model(video_id: str) -> dict:
    """用 v5 链路取单个分集 model，返回 {'video_model': <映射>}。

    每次取流注册全新匿名身份（一次性）；POST gzip body + v5 medusa/helios 签名；
    响应从 data.1004[vid].video_model 提取（1004 缺失退回 data[vid]）。
    """
    vid = _text(video_id)
    if not vid.isdigit():
        raise HongguoPluginError("分集编号无效")
    identity = _v5_register_identity()
    payload = {
        "biz_param": {
            "detail_page_version": 0, "device_level": 1,
            "disable_digg_stat": False, "disable_video_relate_book": False,
            "need_all_video_definition": True, "need_mp4_align": False,
            "use_os_player": False, "use_server_dns": False, "video_platform": 1024,
        },
        "mixed_video_id_map": {"1004": [vid]},
        "dr_scene": "player",
    }
    try:
        body = gzip.compress(
            json.dumps(payload, ensure_ascii=False, separators=(",", ":")).encode("utf-8"),
            mtime=0)
    except TypeError:  # 老版本 Python gzip 无 mtime 参数
        body = gzip.compress(
            json.dumps(payload, ensure_ascii=False, separators=(",", ":")).encode("utf-8"))
    values = dict(_V5_PLAYER_DEVICE)
    values.update({"iid": identity["iid"], "cdid": identity["cdid"],
                   "device_id": identity["device_id"]})
    url, sign_headers = _v5_sign_playback_v5(_V5_PLAYER_API, values, body, int(time.time() * 1000))
    headers = {
        "User-Agent": _V5_PLAYER_UA,
        "Accept": "application/json",
        "Content-Encoding": "gzip",
        "x-ss-dp": "8662",
        "sdk-version": "2",
        "passport-sdk-version": "5051452",
    }
    headers.update(sign_headers)
    resp = _gpost(url, data=body, headers=headers, timeout=20)
    if resp.status_code != 200:
        raise HongguoPluginError("App 接口 HTTP %d" % resp.status_code)
    text = resp.text
    if not text.strip():
        raise HongguoPluginError("App 接口未返回 data（HTTP 200 空响应，原因尚未确认）")
    try:
        j = json.loads(text)
    except Exception as exc:
        raise HongguoPluginError("上游响应不是 JSON") from exc
    code = int(j.get("Code", j.get("code", 0)) or 0)
    data = j.get("data")
    if code != 0 or not isinstance(data, Mapping) or not data:
        raise HongguoPluginError("播放接口未返回 data（code=%s）" % code)
    entries = data.get("1004")
    if not isinstance(entries, Mapping):
        entries = data
    entry = entries.get(vid)
    if not isinstance(entry, Mapping):
        for value in entries.values():
            if isinstance(value, Mapping) and value.get("video_model") is not None:
                entry = value
                break
    if isinstance(entry, Mapping) and entry.get("video_model") is not None:
        raw = entry.get("video_model")
        if isinstance(raw, str):
            try:
                raw = json.loads(raw)
            except ValueError as exc:
                raise HongguoPluginError("v5 video_model JSON 无效") from exc
        if not isinstance(raw, Mapping):
            raise HongguoPluginError("v5 video_model 为空")
        return {"video_model": dict(raw)}
    if data.get("video_model") is not None:
        return {"video_model": dict(data["video_model"])}
    raise HongguoPluginError("播放接口未返回所选分集")


# ---- 2026-11-23 起唯一可用形态：preload（reading.snssdk.com + 7.4.5.32 参数集）----
# 上游失效根因：v5 medusa 明文 wire field 21 由 377 改为 312（全局已改），
# 且播放请求必须配套官方 7.4.5.32 客户端参数集 + /multi_video_model/preload/v1
# （dr_scene=preload / device_level=2）。旧的 player/v1 形态回 200 空体，保留兜底。
_V5_PRELOAD_API = "https://reading.snssdk.com/novel/player/multi_video_model/preload/v1"
_V5_PRELOAD_UA = "okhttp/4.12.0"   # 官方 App 预加载请求用系统默认 UA
_V5_PRELOAD_DEVICE = {
    "aid": "8662", "app_name": "novelread",
    "version_code": "74532", "version_name": "7.4.5.32",
    "update_version_code": "74532", "manifest_version_code": "74532",
    "os": "android", "ssmix": "a", "channel": "update_64",
    "device_platform": "android", "device_type": "25053RT47C",
    "device_brand": "Redmi", "os_version": "16", "os_api": "36",
    "ac": "wifi", "language": "zh", "host_abi": "arm64-v8a",
}


def _v5_preload_model(video_id: str) -> dict:
    """preload 形态取单个分集 model，返回归一化的 {'video_model': <映射>}。"""
    vid = _text(video_id)
    if not vid.isdigit():
        raise HongguoPluginError("分集编号无效")
    identity = _v5_register_identity()
    payload = {
        "biz_param": {
            "detail_page_version": 0, "device_level": 2,
            "disable_digg_stat": False, "disable_video_relate_book": False,
            "need_all_video_definition": True, "need_mp4_align": False,
            "use_os_player": False, "use_server_dns": False, "video_platform": 1024,
        },
        "mixed_video_id_map": {"1004": [vid]},
        "dr_scene": "preload",
    }
    try:
        body = gzip.compress(
            json.dumps(payload, ensure_ascii=False, separators=(",", ":")).encode("utf-8"),
            mtime=0)
    except TypeError:
        body = gzip.compress(
            json.dumps(payload, ensure_ascii=False, separators=(",", ":")).encode("utf-8"))
    values = dict(_V5_PRELOAD_DEVICE)
    values.update({"iid": identity["iid"], "cdid": identity["cdid"],
                   "device_id": identity["device_id"]})
    url, sign_headers = _v5_sign_playback_v5(_V5_PRELOAD_API, values, body, int(time.time() * 1000))
    headers = {
        "User-Agent": _V5_PRELOAD_UA,
        "Accept": "application/json",
        "Content-Encoding": "gzip",
    }
    headers.update(sign_headers)
    resp = _gpost(url, data=body, headers=headers, timeout=20)
    if resp.status_code != 200:
        raise HongguoPluginError("preload 接口 HTTP %d" % resp.status_code)
    text = resp.text
    if not text.strip():
        raise HongguoPluginError("preload 接口未返回 data（HTTP 200 空响应）")
    try:
        j = json.loads(text)
    except Exception as exc:
        raise HongguoPluginError("preload 响应不是 JSON") from exc
    code = int(j.get("Code", j.get("code", 0)) or 0)
    data = j.get("data")
    if code != 0 or not isinstance(data, Mapping) or not data:
        raise HongguoPluginError("preload 播放接口未返回 data（code=%s）" % code)
    rows = data.get("video_model_data")
    if not isinstance(rows, Mapping):
        rows = data
    entry = rows.get(vid)
    if not isinstance(entry, Mapping):
        entry = next((v for v in rows.values()
                      if isinstance(v, Mapping) and v.get("video_model") is not None), None)
    if not isinstance(entry, Mapping) or entry.get("video_model") is None:
        raise HongguoPluginError("preload 播放接口未返回所选分集")
    raw = entry.get("video_model")
    if isinstance(raw, str):
        try:
            raw = json.loads(raw)
        except ValueError as exc:
            raise HongguoPluginError("preload video_model JSON 无效") from exc
    if not isinstance(raw, Mapping):
        raise HongguoPluginError("preload video_model 为空")
    return {"video_model": dict(raw)}


# ---- 2026-11-24 傍晚起新形态：novel/player/video_model/v1/ + body 顶层 video_id ----
# 上游再次切换：preload / player / video_tab 全部回 HTTP 200 空体，只有
# POST /novel/player/video_model/v1/（7.4.5.32 参数集）仍放行；且该接口要求
# gzip body 顶层必须带 video_id，否则回 100001「video_id invalid, param:」。
# 实测（vid=7693917197759958040）带 video_id 后回 24648 字节、5 条 video_list，
# 响应 data.video_model 为 JSON 字符串，结构与 preload 完全一致，下游可直接消费。
_V5_VM_API = "https://api5-normal-sinfonlinea.fqnovel.com/novel/player/video_model/v1/"
_V5_VM_UA = ("com.phoenix.read/74532 (Linux; U; Android 16; zh_CN_#Hans; "
             "25053RT47C; Build/BP2A;tt-ok/3.12.13.20)")


def _v5_vm_model(video_id: str) -> dict:
    """video_model/v1 形态取分集 model（body 顶层带 video_id）。返回 {'video_model': <映射>}。"""
    vid = _text(video_id)
    if not vid.isdigit():
        raise HongguoPluginError("分集编号无效")
    identity = _v5_register_identity()
    payload = {
        "biz_param": {
            "detail_page_version": 0, "device_level": 1,
            "disable_digg_stat": False, "disable_video_relate_book": False,
            "need_all_video_definition": True, "need_mp4_align": False,
            "use_os_player": False, "use_server_dns": False, "video_platform": 1024,
        },
        "mixed_video_id_map": {"1004": [vid]},
        "video_id": vid,          # <-- 11-24 傍晚起必需，缺失回 100001 video_id invalid
        "dr_scene": "player",
    }
    try:
        body = gzip.compress(
            json.dumps(payload, ensure_ascii=False, separators=(",", ":")).encode("utf-8"),
            mtime=0)
    except TypeError:
        body = gzip.compress(
            json.dumps(payload, ensure_ascii=False, separators=(",", ":")).encode("utf-8"))
    values = dict(_V5_PRELOAD_DEVICE)   # 7.4.5.32 / update_64 / 25053RT47C 参数集
    values.update({"iid": identity["iid"], "device_id": identity["device_id"]})
    if identity.get("cdid"):
        values["cdid"] = identity["cdid"]
    url, sign_headers = _v5_sign_playback_v5(_V5_VM_API, values, body, int(time.time() * 1000))
    headers = {
        "User-Agent": _V5_VM_UA, "Accept": "application/json",
        "Content-Encoding": "gzip",
    }
    headers.update(sign_headers)
    resp = _gpost(url, data=body, headers=headers, timeout=20)
    if resp.status_code != 200:
        raise HongguoPluginError("video_model 接口 HTTP %d" % resp.status_code)
    text = resp.text
    if not text.strip():
        raise HongguoPluginError("video_model 接口 HTTP 200 空响应")
    try:
        j = json.loads(text)
    except Exception as exc:
        raise HongguoPluginError("video_model 响应不是 JSON") from exc
    code = int(j.get("Code", j.get("code", j.get("BaseResp", {}).get("StatusCode", 0))) or 0)
    if code != 0:
        raise HongguoPluginError("video_model 接口错误码 %s" % code)
    data = j.get("data")
    if not isinstance(data, Mapping):
        raise HongguoPluginError("video_model 接口未返回 data")
    raw = data.get("video_model")
    if raw is None:
        entries = data.get("1004")
        if isinstance(entries, Mapping):
            entry = entries.get(vid) or next(
                (v for v in entries.values() if isinstance(v, Mapping) and v.get("video_model")), None)
            if isinstance(entry, Mapping):
                raw = entry.get("video_model")
    if isinstance(raw, str):
        try:
            raw = json.loads(raw)
        except ValueError as exc:
            raise HongguoPluginError("video_model JSON 无效") from exc
    if not isinstance(raw, Mapping):
        raise HongguoPluginError("video_model 为空")
    return {"video_model": dict(raw)}


def _v5_video_model(video_id: str) -> dict:
    """归一成下游可直接消费的播放模型 dict。

    形态按近期可用性排序：11-24 傍晚起 video_model/v1（body 带 video_id）是
    唯一存活形态，优先走它；preload（11-23）/ player/v1 依次兜底，上游在
    多种形态间翻转时自动跟随。
    """
    last_err: BaseException | None = None
    for fetch in (_v5_vm_model, _v5_preload_model, _v5_request_model):
        try:
            entry = fetch(video_id)
            raw = entry.get("video_model")
            if isinstance(raw, str):
                raw = json.loads(raw)
            if isinstance(raw, Mapping) and raw:
                return dict(raw)
        except Exception as err:
            last_err = err
    raise HongguoPluginError("v5 video_model 全形态失败") from last_err

xtime = lambda a: (((a << 1) ^ 0x1B) & 0xFF) if (a & 0x80) else (a << 1)



# ==================== 2026-12-26 移植：qist/tvbox py/红果短剧.py 现行 thl 签名 V5 取流 ====================
# 旧 V5 签名/旧参数集已被上游判空包（App 通道 + 旧 V5 双空 -> play-info 403 protected），
# 导致「前 3 集能放、第 4 集起 403」。以下整块为现行形态：
#   device_register 拿 klink_egdi -> video_model/v1（7.4.3.32 pad 参数集 + gzip body）
#   + thl 签名（SM3/Helios/Gorgon，纯 Python 内置表）；失败再退回 multi_video_model/v1。
# 仅把 requests.post 换成本地 urllib 版 _gpost，其余算法常数与 qist 版逐字一致。


def _identity_file_path(name: str) -> str:
    """本地身份文件路径：复用本地缓存目录（与其余状态文件同处）。"""
    try:
        d = _hg_cache_dir()
        if not d:
            return ""
        try:
            os.makedirs(d, exist_ok=True)
        except Exception:
            pass
        return os.path.join(d, name)
    except Exception:
        return ""


# ==================== v5 播放取流（Medusa / Helios / Khronos） ====================
# 2026-11-16 起上游把播放取址从「六神/海阔签名」换成 v5 签名链：
#   POST https://api5-normal-sinfonlinea.fqnovel.com/novel/player/multi_video_model/player/v1
#   body 为 gzip JSON，签名头只有 x-khronos / x-helios / x-medusa，
#   且 query 里的 _rticket 要抖动到 branch 0。设备身份必须先在
#   log5-applog-lf.fqnovel.com/service/2/device_register/ 注册，随机 ID 一律空包。

_V5_VIDEO_MODEL_URL = "https://api5-normal-sinfonlinea.fqnovel.com/novel/player/video_model/v1/"
# 2026-12-23 实测：video_model/v1 会校验 medusa proto 字段 16 令牌，缺失即回 200 空包；
# multi_video_model/v1 旧请求体（mixed_video_id_map + video_platform=1024）不校验该字段，
# 留作 video_model 异常时的兜底。
_V5_MULTI_VIDEO_MODEL_URL = ("https://api5-normal-sinfonlinea.fqnovel.com"
                             "/novel/player/multi_video_model/v1/")


def _v5_encode(value):
    out = []
    for ch in str(value):
        if (ch.isascii() and ch.isalnum()) or ch in "-_.~":
            out.append(ch)
        elif ch == "*":
            out.append("*")
        else:
            out.append("".join("%%%02X" % byte for byte in ch.encode("utf-8")))
    return "".join(out)


_V5_LOCK = threading.Lock()
_V5_STATE: dict[str, Any] = {"identity": None, "stamp": 0.0}
# 匿名设备身份落盘复用：上游注册有风控限额，且设备信任随使用累积；
# 每次取流都重新注册既慢又容易被限，所以跨进程/重启读取缓存，仅在取流
# 明确失败时(fresh=True)才重新注册。
_V5_DEVICE_FILE = "hg_v5_identity.json"
_V5_IDENTITY_MEM_TTL = 3600  # 进程内复用 1 小时，之后回落到磁盘缓存


def _v5_identity_file_path() -> str:
    try:
        return _identity_file_path(_V5_DEVICE_FILE)
    except Exception:
        return ""


def _v5_identity_valid(identity: Any) -> bool:
    if not isinstance(identity, Mapping):
        return False
    did = _text(identity.get("device_id"))
    iid = _text(identity.get("install_id"))
    cdid = _text(identity.get("cdid"))
    return bool(did.isdigit() and iid.isdigit() and cdid and did != "0" and iid != "0")


def _v5_load_cached_identity() -> dict[str, str] | None:
    try:
        path = _v5_identity_file_path()
        if not path or not os.path.isfile(path):
            return None
        with open(path, "r", encoding="utf-8") as fh:
            data = json.load(fh)
        if isinstance(data, Mapping) and _v5_identity_valid(data):
            return {"device_id": _text(data.get("device_id")),
                    "install_id": _text(data.get("install_id")),
                    "cdid": _text(data.get("cdid")),
                    "klink_egdi": _text(data.get("klink_egdi")),
                    "cookie": _text(data.get("cookie"))}
    except Exception:
        pass
    return None


def _v5_persist_identity(identity: Any) -> None:
    if not _v5_identity_valid(identity):
        return
    try:
        path = _v5_identity_file_path()
        if not path:
            return
        tmp = path + ".tmp"
        with open(tmp, "w", encoding="utf-8") as fh:
            json.dump({"device_id": _text(identity.get("device_id")),
                       "install_id": _text(identity.get("install_id")),
                       "cdid": _text(identity.get("cdid")),
                       "klink_egdi": _text(identity.get("klink_egdi")),
                       "cookie": _text(identity.get("cookie")),
                       "registered_at": int(time.time())},
                      fh, ensure_ascii=False)
        os.replace(tmp, path)
    except Exception:
        pass


def _v5_register():
    """匿名播放设备注册（未注册身份打播放接口只会拿到 200 空包）。"""
    import uuid as _uuid
    cdid = str(_uuid.uuid4())
    header = {
        "display_name": "红果免费短剧", "update_version_code": 73932, "manifest_version_code": 73932,
        "app_version_minor": "7.3.9.32", "aid": 8662, "channel": "update_64",
        "package": "com.phoenix.read", "app_version": "7.3.9.32", "version_code": 73932,
        "sdk_version": "3.7.0-rc.34-fanqie-xiaoshuo", "sdk_target_version": 29,
        "os": "Android", "os_version": "16", "os_api": 36, "device_model": "25053RT47C",
        "device_brand": "Redmi", "device_manufacturer": "Redmi", "cpu_abi": "arm64-v8a",
        "density_dpi": 520, "display_density": "mdpi", "resolution": "1280x2772",
        "language": "zh", "timezone": 8, "access": "wifi", "not_request_sender": 0,
        "cdid": cdid, "openudid": "%016x" % random.getrandbits(64),
        "clientudid": str(_uuid.uuid4()), "ipv6_list": [], "region": "CN",
        "tz_name": "Asia/Shanghai", "tz_offset": 28800, "sim_region": "cn",
        "device_platform": "android", "is_system_app": 0, "sdk_flavor": "china",
        "guest_mode": 0,
    }
    body = json.dumps({"magic_tag": "ss_app_log", "header": header,
                       "_gen_time": int(time.time() * 1000)},
                      ensure_ascii=False, separators=(",", ":")).encode("utf-8")
    qs = urlencode({"req_id": str(_uuid.uuid4()), "_rticket": int(time.time() * 1000)})
    last_error = None
    for base in _V5_REGISTER_URLS:
        try:
            resp = _gpost(
                base + "?" + qs,
                data=body,
                headers={"User-Agent": _V5_REGISTER_UA, "Accept": "application/json",
                         "Content-Type": "application/json; charset=utf-8"},
                timeout=15,
            )
            if resp.status_code != 200:
                last_error = "device_register HTTP %s" % resp.status_code
                continue
            data = resp.json()
            did = str(data.get("device_id_str") or data.get("device_id") or "")
            iid = str(data.get("install_id_str") or data.get("install_id") or "")
            code = int(data.get("code") or 0)
            if did.isdigit() and iid.isdigit() and did != "0" and iid != "0" and code == 0:
                # klink_egdi / 会话 Cookie 取流时要回传（2026-11-23 抓包确认）
                try:
                    # _GResp(urllib) 没有 requests 的 cookie jar，从 Set-Cookie 头取
                    _sc = resp.headers.get("Set-Cookie") or resp.headers.get("set-cookie") or ""
                    cookie = "; ".join(_p.split(";", 1)[0].strip() for _p in _sc.split(",") if "=" in _p) if _sc else ""
                except Exception:
                    cookie = ""
                return {"device_id": did, "install_id": iid, "cdid": cdid,
                        "klink_egdi": str(data.get("klink_egdi") or ""),
                        "cookie": cookie}
            last_error = "device_register 响应无效"
        except Exception as err:
            last_error = "%s" % err
    raise HongguoPluginError("匿名播放设备注册失败：%s" % (last_error or "未知错误"))


def _v5_identity(fresh=False):
    now = time.time()
    if not fresh:
        with _V5_LOCK:
            identity = _V5_STATE.get("identity")
            # 旧缓存没有 klink_egdi：现行取流要带它，视为过期重新注册一次
            if (_v5_identity_valid(identity) and identity.get("klink_egdi")
                    and now - _V5_STATE.get("stamp", 0) < _V5_IDENTITY_MEM_TTL):
                # 清缓存后磁盘身份没了：内存里还有就补写回持久目录
                _v5_persist_identity(identity)
                return identity
        cached = _v5_load_cached_identity()
        if cached is not None and cached.get("klink_egdi"):
            with _V5_LOCK:
                _V5_STATE["identity"] = cached
                _V5_STATE["stamp"] = now
            return cached
    try:
        identity = _v5_register()
    except Exception:
        # 注册接口临时不可用：沿用已落盘身份，避免整条取流直接失败
        cached = _v5_load_cached_identity()
        if cached is not None:
            with _V5_LOCK:
                _V5_STATE["identity"] = cached
                _V5_STATE["stamp"] = now
            return cached
        raise
    _v5_persist_identity(identity)
    with _V5_LOCK:
        _V5_STATE["identity"] = identity
        _V5_STATE["stamp"] = now
    return identity


def _v5_app_payload(video_id, content_type=1001):
    """App 现行请求体（video_model/v1，gzip JSON）。"""
    return {
        "biz_param": {
            "detail_page_version": 0, "device_level": 3, "disable_digg_stat": False,
            "disable_video_relate_book": False, "from_video_id": "",
            "need_all_video_definition": True, "need_mp4_align": False, "source": 1,
            "use_os_player": False, "use_server_dns": False, "video_platform": 3,
        },
        "content_type": int(content_type),
        "video_id": str(video_id),
    }


def _v5_app_values(identity):
    """video_model/v1 的 query 设备参数（含注册下发的 klink_egdi）。"""
    return {
        "device_platform": "android", "os": "android", "ssmix": "a",
        "cdid": identity["cdid"], "channel": "seo_laxin_pc_android", "aid": "8662",
        "app_name": "novelread", "version_code": "74332", "version_name": "7.4.3.32",
        "manifest_version_code": "74332", "update_version_code": "74332",
        "resolution": "3840*2160", "dpi": "540", "device_type": "2211133C",
        "device_brand": "Xiaomi", "language": "zh", "os_api": "35", "os_version": "15",
        "ac": "wifi", "host_abi": "arm64-v8a", "dragon_device_type": "pad",
        "pv_player": "74332", "compliance_status": "0", "need_personal_recommend": "1",
        "player_so_load": "1", "is_android_pad_screen": "1",
        "rom_version": "V417IR release-keys",
        "iid": identity["install_id"], "device_id": identity["device_id"],
        "klink_egdi": _text(identity.get("klink_egdi")),
    }


# 取流签名已完全内置（_hgthl_sign），不再依赖 192.168.100.128:8912 的 Node 服务
_APP_CONTENT_TYPE = {}
_APP_VIDS_CACHE = {}
_APP_FEED_URL = ("https://api5-normal-sinfonlinea.fqnovel.com"
                 "/reading/distribution/book_pack_fields/inner_feed_detail/v1")
_APP_ALBUM_URL = "https://api5-normal-sinfonlinea.fqnovel.com/novel/player/album_detail/v1/"
# 2026-12-23 实测：reading.snssdk.com 的 video_detail/v1 回 200 空包，api5 网关正常
_APP_VIDEO_DETAIL_URLS = (
    "https://api5-normal-sinfonlinea.fqnovel.com/novel/player/video_detail/v1/",
    "https://api5-normal-sinfonlineb.fqnovel.com/novel/player/video_detail/v1/",
)
_V5_APP_UA = ("com.phoenix.read/74332 (Linux; U; Android 15; zh_CN_#Hans; "
              "2211133C; Build/V417IR;tt-ok/3.12.13.20)")

# v5 匿名设备注册地址：清缓存/无缓存时 _v5_identity 必须能现场注册，
# 否则 _app_query/_app_video_detail 全拿不到身份，详情只剩网页源的前 3 集。
_V5_REGISTER_URLS = (
    "https://log5-applog-lf.fqnovel.com/service/2/device_register/",
    "https://log.snssdk.com/service/2/device_register/",
)
_V5_REGISTER_UA = _V5_APP_UA


import base64, hashlib, json, os, random, struct, zlib

_hgthl__CONST_B64 = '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'
_hgthl__C = json.loads(zlib.decompress(base64.b64decode(_hgthl__CONST_B64)))
_hgthl_ALGORITHM = _hgthl__C['algorithm']
_hgthl_THIRD = {int(x['selector']): x for x in _hgthl__C['third']}
_hgthl_TABLES = {int(k): [bytes.fromhex(row) for row in rows] for k, rows in _hgthl__C['tableData']}
_hgthl_LITERAL_ROWS = [tuple(v) for v in _hgthl__C['literalRows']]
_hgthl_CONFIG_ID = base64.b64decode(_hgthl__C['config']['id'])
_hgthl_MATERIAL = base64.b64decode(_hgthl__C['config']['material'])

_hgthl_MASK = 0xFFFFFFFF


def _hgthl_u32(x):
    return int(x) & _hgthl_MASK


def _hgthl_rol32(value, count):
    value = _hgthl_u32(value)
    count &= 31
    if not count:
        return value
    return _hgthl_u32((value << count) | (value >> (32 - count)))


def _hgthl_le32(x):
    return struct.pack('<I', _hgthl_u32(x))


def _hgthl_be32(x):
    return struct.pack('>I', _hgthl_u32(x))


def _hgthl_word64(v):
    return _hgthl_u32(v >> 32), _hgthl_u32(v)


def _hgthl_word_xor(a, b):
    return _hgthl_u32(a[0] ^ b[0]), _hgthl_u32(a[1] ^ b[1])


def _hgthl_word_byte(v, shift):
    return (v[1] if shift < 32 else v[0]) >> (shift & 31) & 0xFF


def _hgthl_readword(data, state, invalid='V5_PROTO_VARINT', truncated='V5_PROTO_TRUNCATED'):
    high = low = 0
    for i in range(10):
        if state[0] >= len(data):
            raise ValueError(truncated)
        byte = data[state[0]]
        state[0] += 1
        bits = byte & 127
        shift = i * 7
        if i == 9 and bits > 1:
            raise ValueError(invalid)
        if shift < 32:
            low = _hgthl_u32(low | (bits << shift))
            if shift > 25:
                high = _hgthl_u32(high | (bits >> (32 - shift)))
        else:
            high = _hgthl_u32(high | (bits << (shift - 32)))
        if byte < 128:
            return high, low
    raise ValueError(invalid)


def _hgthl_encode_varint(value):
    if isinstance(value, int):
        high, low = _hgthl_u32(value >> 32), _hgthl_u32(value)
    else:
        high, low = value
    out = []
    while high or low > 127:
        out.append((low & 127) | 128)
        low = _hgthl_u32((low >> 7) | (high << 25))
        high >>= 7
    out.append(low)
    return bytes(out)


def _hgthl_profile_bytes(field, value):
    if isinstance(value, str):
        data = value.encode('utf-8')
    else:
        data = bytes(value)
    return _hgthl_encode_varint(field * 8 + 2) + _hgthl_encode_varint(len(data)) + data


def _hgthl_profile_integer(field, value):
    text = str(value)
    neg = text.startswith('-')
    n = int(text[1:] if neg else text)
    high, low = _hgthl_u32(n >> 32), _hgthl_u32(n)
    high = _hgthl_u32((high << 1) | (low >> 31))
    low = _hgthl_u32(low << 1)
    if neg and (high or low):
        if not low:
            high = _hgthl_u32(high - 1)
        low = _hgthl_u32(low - 1)
    return _hgthl_encode_varint(field * 8 + 0) + _hgthl_encode_varint((high, low))


def _hgthl_decode_fields(data):
    state = [0]
    fields = {}
    while state[0] < len(data):
        tag = _hgthl_readword(data, state)
        tag_v = (tag[0] << 32) | tag[1]
        field, wire = tag_v >> 3, tag_v & 7
        if wire == 0:
            fields[field] = _hgthl_readword(data, state)
        elif wire == 2:
            ln = _hgthl_readword(data, state)
            ln = (ln[0] << 32) | ln[1]
            if ln > len(data) - state[0]:
                raise ValueError('V5_PROTO_LENGTH')
            fields[field] = data[state[0]:state[0] + ln]
            state[0] += ln
        else:
            raise ValueError('V5_PROTO_WIRE')
    return fields


def _hgthl_ce(r, data):
    t = _hgthl_u32(r)
    for n, b in enumerate(data):
        if n & 1 == 0:
            t = _hgthl_u32((t >> 4) ^ t ^ (t << 6) ^ b)
        else:
            t = _hgthl_u32(~(_hgthl_u32((t >> 7) ^ t ^ (b | (t << 12)))))
    return t


def _hgthl_sm3(data):
    return SM3(data).digest()


def _hgthl_sel(query_hex, body_hex, epoch):
    q = bytes.fromhex(query_hex)
    b = bytes.fromhex(body_hex)
    t = _hgthl_ce(539167016, q)
    t = _hgthl_ce(t, b)
    t = _hgthl_ce(t, _hgthl_le32(epoch))
    return t & 15


def _hgthl_zi(material_hex, nonce):
    material = bytes.fromhex(material_hex)
    n = _hgthl_sm3(material + _hgthl_le32(nonce) + material)
    i = (nonce >> 16) & 255
    o = _hgthl_u32(~_hgthl_u32(((i << 11) | (nonce >> 24)) ^ (i >> 5) ^ i))
    return n, _hgthl_le32(o)


def _hgthl_xmxor(data, key):
    # 与 JS Xi 一致：+s -> ^u -> rotl3 -> +u -> ^s
    out = bytearray(len(data))
    for a, value in enumerate(data):
        c = (a * 4) & 28
        s, u = key[c], key[c + 1]
        f = (((value << 4) | (value >> 4)) & 255) + s
        f = (~f ^ u) & 255
        f = (((f & 255) << 3) | ((f & 255) >> 5)) & 255
        f = (f + u) & 255
        f = (f ^ s) & 255
        out[len(data) - a - 1] = (~f) & 255
    last = out[-1] ^ out[-2]
    data0 = out[0]
    out[0] = ((~last) + out[0]) & 255
    out[1] = (((out[0] ^ out[-1] ^ 254) + out[1])) & 255
    out[2] = (out[2] + (((last - data0) ^ _hgthl_rotl8(out[1], 3) ^ 2))) & 255
    for i in range(len(out) - 4):
        temp = _hgthl_rotl8(out[i + 2], 3) ^ out[i + 1] ^ (i + 3)
        out[i + 3] = ((~temp) + out[i + 3]) & 255
    out[-1] ^= out[-2]
    out[0] = ((out[0] ^ out[1]) + sum(out[1:])) & 255
    return bytes(out)


def _hgthl_rotl8(v, n):
    v &= 255
    n &= 7
    return ((v << n) | (v >> (8 - n))) & 255 if n else v


def _hgthl_raw_checksum(data, seed=0, count=None):
    e = _hgthl_u32(seed)
    nbytes = len(data) if count is None else count
    for i in range(nbytes):
        n = (e >> 5) ^ e if i & 1 else (e >> 3) ^ e
        v = (~(data[i] | (e << 11))) if i & 1 else (data[i] ^ (e << 7))
        e = _hgthl_u32(v ^ n)
    return e


def _hgthl_ror_word(v, n):
    n &= 63
    if not n:
        return v
    if n >= 32:
        v = (v[1], v[0])
        n -= 32
    if not n:
        return v
    return (_hgthl_u32((v[0] >> n) | (v[1] << (32 - n))),
            _hgthl_u32((v[1] >> n) | (v[0] << (32 - n))))


def _hgthl_big_read(data, at, little=False):
    high = low = 0
    for i in range(8):
        value = data[at + (7 - i) if little else at + i]
        if i < 4:
            high = _hgthl_u32((high << 8) | value)
        else:
            low = _hgthl_u32((low << 8) | value)
    return high, low


def _hgthl_tables_for(selector):
    out = []
    for row in _hgthl_TABLES[selector]:
        out.append([_hgthl_big_read(row, i * 8, True) for i in range(256)])
    return out


def _hgthl_third_head(selector, data, epoch):
    prof = _hgthl_THIRD[selector]
    C = int(prof['publicScalar'])
    T = _hgthl_tables_for(selector)
    h = [_hgthl_ror_word(_hgthl_word64(epoch), (epoch + C - 1) & 63) for _ in range(8)]
    rc = [_hgthl_ror_word(v, (epoch + C) & 63) for v in _hgthl_LITERAL_ROWS]
    padded = bytearray(data + bytes([128]) + bytes(43) + bytes(32))
    padded[126] = 1
    padded[127] = 160

    def transform(v):
        res = []
        for i in range(8):
            acc = (0, 0)
            for j, t in enumerate(T):
                acc = _hgthl_word_xor(acc, t[_hgthl_word_byte(v[(i - j) & 7], 56 - 8 * j)])
            res.append(acc)
        return res

    for index in range(2):
        block = [_hgthl_big_read(padded, index * 64 + i * 8) for i in range(8)]
        key = [h[i] for i in prof['paddedBlockKeyHashPermutation']] if index else h[:]
        state = key[:] if index else [_hgthl_word_xor(key[i], block[prof['firstBlockInputPermutation'][i]]) for i in range(8)]
        if index:
            idx = prof['paddedBlockLengthXorCanonicalIndex']
            state[idx] = _hgthl_word_xor(state[idx], (0, 416))
        for i in range(1, 11):
            key = transform(key)
            key[0] = _hgthl_word_xor(key[0], rc[i])
            state = [_hgthl_word_xor(v, k) for v, k in zip(transform(state), key)]
        h = [_hgthl_word_xor(_hgthl_word_xor(h[i], state[i]), block[(i + 1) & 7]) for i in range(8)]
    packed = bytes(
        _hgthl_word_byte(v, s) for v in reversed(h) for s in (8, 24, 40, 48)
    )
    return bytes(packed[i] ^ packed[i + 16] for i in range(16))


# hash F13 的 branch 0（SHA 分支）常量。视频取流只要 branch 1，搜索族却只认
# branch 0：_rticket 抖到 branch 1 时接口照样 200，但 body 是 0 字节，看着像下线。
_HGTHL_BRANCH0_TT = (
    0xebb64faf, 0x7aadcc2, 0xcf3187bf, 0xe01138ff, 0x6d0bfcff, 0x5a30a3be,
    0xb41ad638, 0x34180eb8, 0xf233eb6f, 0xb1a584cc, 0xccc30dc7, 0x47d1db51,
    0xd55653de, 0x70a84fa1, 0x57473c12, 0xf76f0288, 0x2c077f0a, 0xda0dcad0,
    0xfbb86f6c, 0xfdc4cf00, 0x688a020d, 0xe676c6a6, 0x8cd6338b, 0x1a3c8d0e,
    0xcce8b06b, 0x6ad0ed0b, 0xa0522717, 0xdc71ac83, 0x2285db71, 0xd5b4dda6,
    0x736f8650, 0x6560306c, 0x617ce2a6, 0xe423417e, 0x0a40e143, 0x544e4032,
    0x88dffb2a, 0x716c1ae0, 0x4c467a88, 0x05b23bb3, 0xe1d0b866, 0xbaa3dcb8,
    0xae3374d3, 0xc3381a50, 0x1702f75b, 0xfe6da368, 0xf0b4cf48, 0x4e0ffbb8,
    0x72aad10d, 0x26c53a3d, 0xf2bce0f6, 0xb4557581, 0x4a257fdd, 0x8c3182a2,
    0xab0b3b86, 0x3d5dfb14, 0x4f103634, 0xd37b52d7, 0x444eff16, 0xeb0a33d1,
    0x6ca86f6e, 0x00284ba7, 0x08387cfa, 0x5fb37586,
)
_HGTHL_BRANCH0_IV1 = (0xc4a78580, 0xb3c0fd39, 0xc58c5686, 0xc9aa3ba7, 0xf5a7adf2, 0x963c2ed1)
_HGTHL_BRANCH0_TAIL = bytes.fromhex('00000000000001a0')
_HGTHL_BRANCH0_MASK = (
    (101, 5, 7, 6, 3, 2, 1, 0, 5, 4, 3),
    (96, 0, 6, 7, 5, 3, 2, 1, 5, 4, 4),
    (96, 7, 6, 2, 1, 4, 0, 5, 4, 3, 5),
    (99, 3, 6, 2, 4, 5, 1, 0, 0, 7, 6),
    (96, 0, 5, 6, 7, 3, 1, 2, 5, 4, 4),
    (100, 2, 0, 3, 5, 4, 6, 7, 2, 1, 5),
)


def _hgthl_hash_iv(value, data):
    value = _hgthl_u32(value)
    for index, byte in enumerate(data):
        if index & 1:
            value = _hgthl_u32(~_hgthl_u32((value >> 7) ^ value ^ (byte | (value << 12))))
        else:
            value = _hgthl_u32((value >> 4) ^ value ^ (value << 6) ^ byte)
    return value


def _hgthl_sum_md5(data):
    check = 0x20220420
    for index in range(12):
        byte = data[index] if index < len(data) else 0
        temp = (check >> 3) ^ check if not (index & 1) else (check >> 5) ^ check
        if index & 1:
            check = _hgthl_u32(byte | (check << 11))
            check = _hgthl_u32(~check)
        else:
            check = _hgthl_u32(byte ^ (check << 7))
        check = _hgthl_u32(check ^ temp)
    return _hgthl_u32((check | 4) ^ 0x1000000)


def _hgthl_branch0_hash(iv, iv_v0, query_hash, body_hash, ts_bytes, epoch):
    iv_v1 = _HGTHL_BRANCH0_IV1[iv_v0]
    count_v1 = (iv_v1 + epoch + 1) & 0xFF
    count_v2 = _hgthl_u32(iv_v1 + epoch)
    rotate = count_v1 & 31
    table = [v if not rotate else _hgthl_u32((v >> rotate) | (v << (32 - rotate)))
             for v in _HGTHL_BRANCH0_TT]
    shift = (count_v2 + 2) & 7
    pad = bytes(((v | (v << 8)) >> shift) & 0xFF for v in (0xFA, 0x45, 0x61, 0xD7))
    data = query_hash + body_hash + ts_bytes + pad + _HGTHL_BRANCH0_TAIL
    words = [int.from_bytes(data[i:i + 4], 'big') for i in range(0, len(data), 4)]
    first = words[0]
    for index in range(112):
        n1 = words[index + 1]
        n14 = words[index + 14]
        r1 = _hgthl_rol32(n1, 14) ^ _hgthl_rol32(n1, 25) ^ (n1 >> 3)
        r2 = _hgthl_rol32(n14, 13) ^ _hgthl_rol32(n14, 15) ^ (n14 >> 10)
        words.append(_hgthl_u32(first + words[index + 9] + r1 + r2))
        first = n1
    initial = [
        _hgthl_u32((v >> (count_v2 & 31)) | (v << (32 - (count_v2 & 31)))) if count_v2 & 31 else v
        for v in (0x7ABA4FC8, 0x67166507, 0x6403FA00, 0x340F512F,
                  984304912, 3005047866, 2874125293, 2152413264)
    ]
    chosen = _HGTHL_BRANCH0_MASK[iv_v0]
    state = initial[:]
    for index in range(chosen[0]):
        base = iv_v1 + index
        n0 = words[base & 127]
        n1 = ((state[chosen[3]] ^ state[chosen[4]]) & state[chosen[1]]) ^ state[chosen[3]]
        n2 = _hgthl_rol32(state[chosen[1]], 26) ^ _hgthl_rol32(state[chosen[1]], 21) ^ _hgthl_rol32(state[chosen[1]], 7)
        n4 = _hgthl_u32(n0 + n1 + n2 + table[base & 63] + state[chosen[5]])
        n5 = _hgthl_rol32(state[chosen[2]], 30) ^ _hgthl_rol32(state[chosen[2]], 19) ^ _hgthl_rol32(state[chosen[2]], 10)
        n6 = (state[chosen[2]] & state[chosen[6]]) | ((state[chosen[2]] | state[chosen[6]]) & state[chosen[7]])
        old = state[chosen[9]]
        state.insert(0, state.pop())
        state[chosen[10]] = _hgthl_u32(_hgthl_u32(n5 + n6) + n4)
        state[chosen[8]] = _hgthl_u32(old + n4)
    mixed = bytearray(32)
    for index in range(8):
        struct.pack_into('>I', mixed, index * 4, _hgthl_u32(state[index] + initial[index]))
    folded = bytes(a ^ b for a, b in zip(mixed[:16], mixed[16:]))
    mixed[:16] = folded
    return bytes(mixed[:16]) + _hgthl_le32(_hgthl_sum_md5(bytes(mixed[:16])))


def _hgthl_components(query_hex, body_hex, epoch, material_hex=None, nonce=None, proto_hex=None, normal_jni=False):
    q = _hgthl_sm3(bytes.fromhex(query_hex)).hex()
    selector = _hgthl_sel(q, body_hex, epoch)
    if selector % 3 == 2:
        raise ValueError('PUBLIC_MD5_BRANCH')
    if selector % 3 == 0:
        query_hash = bytes.fromhex(q)
        body_hash = bytes.fromhex(body_hex)
        ts_bytes = _hgthl_le32(epoch)
        iv = _hgthl_hash_iv(_hgthl_hash_iv(_hgthl_hash_iv(0x20230928, query_hash), body_hash), ts_bytes)
        low = iv & 15
        head = _hgthl_branch0_hash(iv, (low * 171) >> 9, query_hash, body_hash, ts_bytes, epoch)
        digest_hex = head.hex()
    else:
        head = _hgthl_third_head(selector, bytes.fromhex(q) + bytes.fromhex(body_hex) + _hgthl_le32(epoch), epoch)
        checksum = _hgthl_raw_checksum(head, 539100192, 12 if normal_jni else 8)
        checksum = _hgthl_u32((checksum | 4 | 32) ^ 16777216) if normal_jni else _hgthl_u32((checksum & ~4 & ~32) ^ 16777216)
        digest_hex = (head + _hgthl_le32(checksum)).hex()
    result = {'queryHashHex': q, 'selector': selector, 'mixedDigestHex': digest_hex}
    if material_hex is not None:
        material = bytes.fromhex(material_hex)
        seed, key = _hgthl_zi(material_hex, nonce)
        result.update(prefixFlag=_hgthl_raw_checksum(material) & 255, streamSeedHex=seed.hex(), streamKeyHex=key.hex())
        if proto_hex is not None:
            result['xiHex'] = _hgthl_xmxor(bytes.fromhex(proto_hex), seed).hex()
    return result


def _hgthl_planes_extract(data):
    out = []
    for plane in _hgthl_ALGORITHM['planes']:
        mapping = plane['outputBitToSourceBit']
        for word in range(len(data) // 8):
            value = 0
            for d, s in mapping.items():
                value |= ((data[word * 8 + int(s) // 8] >> (int(s) % 8)) & 1) << int(d)
            out.append(value)
            if len(out) == 31:
                return bytes(out)
    return bytes(out)


def _hgthl_planes_embed(data, coded):
    out = bytearray(data)
    index = 0
    for plane in _hgthl_ALGORITHM['planes']:
        mapping = plane['outputBitToSourceBit']
        for word in range(len(data) // 8):
            for d, s in mapping.items():
                at = word * 8 + int(s) // 8
                mask = 1 << (int(s) % 8)
                out[at] = (out[at] & ~mask) | (((coded[index] >> int(d)) & 1) * mask)
            index += 1
            if index == 31:
                return bytes(out)
    return bytes(out)


def _hgthl_expand_key(key, substitution, scalar):
    output = bytearray(48)
    for i in range(16):
        output[i] = key[i] ^ ((scalar >> ((i % 4) * 8)) & 255)
    counter = 8
    for word in range(4, 12):
        prev = 4 * (word - 1)
        a, b, c, d = output[prev:prev + 4]
        if word % 4 == 0:
            a, b, c, d = (_hgthl_u32((scalar >> (counter & 24)) ^ substitution[b]) & 255,
                          substitution[c], substitution[d], substitution[a])
        counter += 2
        for i, v in enumerate((a, b, c, d)):
            output[prev + 4 + i] = v ^ output[prev - 12 + i]
    return bytes(output)


def _hgthl_cipher_block(data, key, profile):
    box = bytes.fromhex(profile['publicSubstitutionHex'])
    keys = _hgthl_expand_key(key, box, int(profile['keyExpansionScalar'], 16))
    perm = profile['permutationDerivedFromOriginalInitialState']
    middle = profile['middleColumnPermutationDerivedFromOriginalWriteStates']
    shift = profile['subShiftDerivedFromOriginalWriteStates']
    state = list(data)

    def add(start):
        for r in range(4):
            for c in range(4):
                state[r * 4 + c] ^= keys[(start + r) * 4 + perm[c]]

    add(0)
    for rnd in range(1, 3):
        state = [box[state[i]] for i in shift]
        if rnd == 1:
            state = [state[(i // 4) * 4 + middle[i % 4]] for i in range(16)]

            def twice(v):
                return _hgthl_u32((v << 1) ^ (0x1B if v & 128 else 0)) & 255

            for c in range(4):
                total = state[c] ^ state[4 + c] ^ state[8 + c] ^ state[12 + c]
                first = state[c]
                for r in range(3):
                    state[r * 4 + c] ^= total ^ twice(state[r * 4 + c] ^ state[(r + 1) * 4 + c])
                state[12 + c] ^= total ^ twice(state[12 + c] ^ first)
        add(rnd * 4)
    for r in range(4):
        for c in range(4):
            state[r * 4 + c] ^= keys[(4 + r) * 4 + c]
    return bytes(state)


def _hgthl_cipher(data, key, iv, profile):
    padding = 16 - len(data) % 16
    data = data + bytes([padding]) * padding
    result = bytearray()
    prev = iv
    for i in range(0, len(data), 16):
        block = bytes(v ^ prev[j] for j, v in enumerate(data[i:i + 16]))
        prev = _hgthl_cipher_block(block, key, profile)
        result += prev
    return bytes(result)


def _hgthl_packet(proto_hex, material_hex, randoms, query_hex, body_hash_hex, epoch):
    proto = bytes.fromhex(proto_hex)
    material = bytes.fromhex(material_hex)
    fields = _hgthl_decode_fields(proto)
    assert _hgthl_word64(10) == fields.get(2)
    assert _hgthl_word64(randoms[0] * 2) == fields.get(3)
    assert _hgthl_word64(epoch * 2) == fields.get(12)
    digest = _hgthl_components(query_hex, body_hash_hex, epoch)
    if digest['mixedDigestHex'] != fields[13].hex():
        digest = _hgthl_components(query_hex, body_hash_hex, epoch, normal_jni=True)
    assert digest['mixedDigestHex'] == fields[13].hex()
    assert digest['queryHashHex'][:12] == fields[14].hex()
    nonce = randoms[1]
    stream = _hgthl_components(query_hex, body_hash_hex, epoch, material_hex=material_hex,
                        nonce=nonce, proto_hex=proto_hex)
    prefix = fields[10]
    seed = bytes.fromhex(stream['streamKeyHex'])
    body = (prefix + bytes.fromhex(stream['xiHex']))[::-1]
    body = bytes(v ^ seed[~i & 3] for i, v in enumerate(body))
    q = bytes.fromhex(digest['queryHashHex'])
    d = bytes.fromhex(digest['mixedDigestHex'])
    flags = _hgthl_u32(((q[0] & 63) << 14) | 402653185 | ((d[0] & 63) << 8))
    head = bytearray(9)
    head[0] = stream['prefixFlag']
    head[1:5] = _hgthl_le32(randoms[2])
    head[5:9] = _hgthl_le32(flags)
    tail = _hgthl_le32(nonce)
    data = bytes(head) + body + tail[2:]
    extracted = _hgthl_planes_extract(data)
    assert len(extracted) == 31
    key1 = hashlib.md5(material[:16]).digest()
    key2 = hashlib.md5(material[16:32]).digest()
    coded = _hgthl_cipher(extracted, key1, key2, _hgthl_ALGORITHM['cipherProfiles'][epoch & 3])
    header = bytearray(bytes([5, 0, 0, 0]) + fields[1])
    for i in range(0, 20, 4):
        header[i:i + 4] = _hgthl_le32(_hgthl_u32(struct.unpack('<I', bytes(header[i:i + 4]))[0] ^ epoch))
    meta = bytearray(4)
    meta[0:2] = struct.pack('<H', nonce & 0xFFFF)
    meta[3] = len(coded) - 31
    return base64.b64encode(bytes(header) + bytes(meta) + coded[31:] + _hgthl_planes_embed(data, coded)).decode()


def _hgthl_public_helios(epoch, public_id, nonce=None):
    nonce = random.getrandbits(32) if nonce is None else nonce
    t = _hgthl_le32(nonce) + b'8662'
    n = hashlib.md5(t).digest().hex().encode('ascii')
    words = [(int.from_bytes(n[i:i + 4], 'little'), int.from_bytes(n[i + 4:i + 8], 'little'))
             for i in range(0, 32, 8)]
    o = words[:]
    a = [o[0]]
    c, s = o[0], o[1]
    o = o[2:]
    for d in range(34):
        x = _hgthl_add64(_hgthl_ft64(s, 8), c)
        x = (x[0] ^ d, x[1])
        o.append(x)
        x = _hgthl_word_xor(x, _hgthl_ft64(c, 61))
        a.append(x)
        c = x
        s = o.pop(0)
    msg = ('%d-%s-8662' % (epoch, public_id.decode('ascii'))).encode()
    pad = 16 - len(msg) % 16
    buf = bytearray(msg + bytes([pad]) * pad)
    out = bytearray()
    for i in range(0, len(buf), 16):
        x = (int.from_bytes(buf[i:i + 4], 'little'), int.from_bytes(buf[i + 4:i + 8], 'little'))
        y = (int.from_bytes(buf[i + 8:i + 12], 'little'), int.from_bytes(buf[i + 12:i + 16], 'little'))
        for f in range(34):
            y = _hgthl_word_xor(a[f], _hgthl_add64(x, _hgthl_ft64(y, 8)))
            x = _hgthl_word_xor(y, _hgthl_ft64(x, 61))
        out += _hgthl_le32(x[0]) + _hgthl_le32(x[1]) + _hgthl_le32(y[0]) + _hgthl_le32(y[1])
    return base64.b64encode(_hgthl_le32(nonce) + bytes(out)).decode()


def _hgthl_add64(a, b):
    lo = a[0] + b[0]
    return _hgthl_u32(lo), _hgthl_u32(a[1] + b[1] + (1 if lo >= 4294967296 else 0))


def _hgthl_ft64(v, n):
    a, b = v
    n &= 63
    if n >= 32:
        a, b = b, a
        n -= 32
    if not n:
        return a, b
    return _hgthl_u32((a >> n) | (b << (32 - n))), _hgthl_u32((b >> n) | (a << (32 - n)))


def _hgthl_bit_reverse8(v):
    out = 0
    for i in range(8):
        out = (out << 1) | ((v >> i) & 1)
    return out


def _hgthl_rc4_like(data, key):
    state = list(range(256))
    n = 0
    for i in range(256):
        n = (n + state[i] + key[i % len(key)]) & 255
        state[i], state[n] = state[n], state[i]
    i = n = 0
    out = bytearray()
    for b in data:
        i += 1
        n = (n + state[i]) & 255
        state[i], state[n] = state[n], state[i]
        out.append(b ^ state[(state[i] + state[n]) & 255])
    return bytes(out)


def _hgthl_public_gorgon(query, body, epoch, nonce16):
    const = _hgthl_le32(67764992)
    o = (hashlib.md5(query).digest()[:4] + (hashlib.md5(body).digest()[:4] if body else bytes(4)) +
         bytes(4) + const + _hgthl_be32(epoch))
    key = bytes([74, 64, 22, (nonce16 >> 8) & 255, 71, 108, 1, nonce16 & 255])
    c = bytearray(_hgthl_rc4_like(o, key))
    for s in range(len(c)):
        u = ((c[s] >> 4) | (c[s] << 4)) & 255
        f = c[s + 1] if s + 1 < len(c) else c[0]
        c[s] = (~(_hgthl_bit_reverse8((f ^ u) & 255) ^ 20)) & 255
    return (bytes.fromhex('8404') + bytes([nonce16 & 255, (nonce16 >> 8) & 255, 64, 1]) + c).hex()


_hgthl__counter = 0


def _hgthl_sign(url, body, epoch, device):
    global _hgthl__counter
    _hgthl__counter += 1
    randoms = [random.getrandbits(31) for _ in range(3)]
    p = _hgthl_produce(url, body, epoch, device, randoms, _hgthl__counter)
    query = url.split('?', 1)[1].encode()
    body_hash = hashlib.md5(body).digest() if body else bytes(16)
    return {
        'x-khronos': str(epoch),
        'x-ladon': base64.b64encode(_hgthl_be32(epoch)).decode(),
        'x-argus': base64.b64encode(_hgthl_le32(epoch)).decode(),
        'x-helios': _hgthl_public_helios(epoch, _hgthl_CONFIG_ID),
        'x-gorgon': _hgthl_public_gorgon(query, body_hash, epoch, random.getrandbits(16)),
        'x-medusa': p['signature'],
    }


_HGTHL_TOKEN_CHARS = "ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789-_"
_hgthl_medusa_token = ""


def _hgthl_get_medusa_token():
    """medusa proto 字段 16 的 25 位令牌；2026-12-23 抓包实测缺失或长度不符会被判空包。"""
    global _hgthl_medusa_token
    if not _hgthl_medusa_token:
        _hgthl_medusa_token = "".join(random.choice(_HGTHL_TOKEN_CHARS) for _ in range(25))
    return _hgthl_medusa_token


def _hgthl_produce(url, body, epoch, device, randoms, counter=1):
    query = url.split('?', 1)[1]
    body_hash = hashlib.md5(body).digest() if body is not None else bytes(16)
    did = str(device['device_id'])
    digest = _hgthl_components(query.encode().hex(), body_hash.hex(), epoch)
    state = (_hgthl_profile_integer(1, counter) + _hgthl_profile_integer(2, 694367) +
             _hgthl_profile_integer(3, 694367) + _hgthl_profile_integer(5, 694367))
    proto = b''.join([
        _hgthl_profile_bytes(1, bytes.fromhex('2d4b4fca49750d433fb5ae2c226dcc56')),
        _hgthl_profile_integer(2, 5),
        _hgthl_profile_integer(3, randoms[0]),
        _hgthl_profile_bytes(4, '8662'),
        _hgthl_profile_bytes(5, did),
        _hgthl_profile_bytes(6, _hgthl_CONFIG_ID),
        _hgthl_profile_bytes(7, '7.4.3.32'),
        _hgthl_profile_bytes(8, 'v04.10.03-ml-android'),
        _hgthl_profile_integer(9, 67764992),
        _hgthl_profile_bytes(10, bytes(8)),
        _hgthl_profile_integer(12, epoch),
        _hgthl_profile_bytes(13, bytes.fromhex(digest['mixedDigestHex'])),
        _hgthl_profile_bytes(14, bytes.fromhex(digest['queryHashHex'])[:6]),
        _hgthl_profile_bytes(15, state),
        _hgthl_profile_bytes(16, _hgthl_get_medusa_token()),
        _hgthl_profile_integer(17, epoch),
    ])
    sig = _hgthl_packet(proto.hex(), _hgthl_MATERIAL.hex(), randoms,
                 query.encode().hex(), body_hash.hex(), epoch)
    return {'proto': proto.hex(), 'signature': sig, 'queryHash': digest['queryHashHex'],
            'mixedDigest': digest['mixedDigestHex'], 'selector': digest['selector']}


def _thl_sign_headers(url, body, epoch, identity):
    """纯 Python 便携签名（thl-sign），不再依赖本机 Node 服务。"""
    dev = {"device_id": _text(identity.get("device_id")),
           "iid": _text(identity.get("install_id"))}
    headers = _hgthl_sign(url, body, epoch, dev)
    if not headers.get("x-medusa"):
        raise HongguoPluginError("取流签名缺少 x-medusa")
    return headers


def _thl_sign_url_branch(base, values, body, epoch, identity, branch=1):
    """挑一个 _rticket 让 digest 落在指定分支，返回 (url, headers, ticket)。"""
    body_hash = hashlib.md5(body).digest().hex() if body else hashlib.md5(b"").digest().hex()
    now = int(time.time() * 1000)
    for off in range(512):
        vals = dict(values)
        vals["_rticket"] = str(now + off)
        query = "&".join("%s=%s" % (_v5_encode(k), _v5_encode(v)) for k, v in vals.items())
        url = base + "?" + query
        if _hgthl_sel(_hgthl_sm3(query.encode("utf-8")).hex(), body_hash, epoch) % 3 == branch:
            return url, _thl_sign_headers(url, body, epoch, identity), now + off
    raise HongguoPluginError("签名分支不可用")


def _thl_sign_url(base, values, body, epoch, identity):
    """视频取流沿用 branch 1，保持原调用方不变。"""
    url, headers, _ticket = _thl_sign_url_branch(base, values, body, epoch, identity, 1)
    return url, headers


def _v5_app_request(video_id, identity, content_type=1001):
    body = gzip.compress(json.dumps(_v5_app_payload(video_id, content_type), ensure_ascii=False,
                                    separators=(",", ":")).encode("utf-8"))
    now_ms = int(time.time() * 1000)
    values = dict(_v5_app_values(identity))
    url, headers = _thl_sign_url(_V5_VIDEO_MODEL_URL, values, body, now_ms // 1000, identity)
    headers.update({
        "User-Agent": _V5_APP_UA,
        "Accept": "application/json; charset=utf-8,application/x-protobuf",
        "Content-Encoding": "gzip",
        "x-ss-req-ticket": str(now_ms),
    })
    cookie = _text(identity.get("cookie"))
    if cookie:
        headers["Cookie"] = cookie
    return url, headers, body


def _v5_multi_app_request(video_id, identity, content_type=1004):
    """multi_video_model/v1 旧请求体（2026-12-23 实测仍可用，返回全量清晰度）。"""
    payload = {
        "biz_param": {
            "detail_page_version": 0, "device_level": 3, "disable_digg_stat": False,
            "disable_video_relate_book": False, "need_all_video_definition": True,
            "need_mp4_align": False, "use_os_player": False, "use_server_dns": False,
            "video_platform": 1024,
        },
        "mixed_video_id_map": {str(content_type): [str(video_id)]},
    }
    body = gzip.compress(json.dumps(payload, ensure_ascii=False,
                                    separators=(",", ":")).encode("utf-8"))
    now_ms = int(time.time() * 1000)
    values = dict(_v5_app_values(identity))
    url, headers = _thl_sign_url(_V5_MULTI_VIDEO_MODEL_URL, values, body,
                                 now_ms // 1000, identity)
    headers.update({
        "User-Agent": _V5_APP_UA,
        "Accept": "application/json; charset=utf-8,application/x-protobuf",
        "Content-Type": "application/json; charset=utf-8",
        "Content-Encoding": "gzip",
        "x-ss-req-ticket": str(now_ms),
    })
    cookie = _text(identity.get("cookie"))
    if cookie:
        headers["Cookie"] = cookie
    return url, headers, body


def _v5_model_from(data, video_id):
    if not isinstance(data, Mapping):
        return None
    payload = data.get("data")
    if not isinstance(payload, Mapping):
        return None
    # 2026-11-23 video_model/v1 的响应直接把模型放在 data.video_model（字符串 JSON）
    direct = payload.get("video_model")
    if isinstance(direct, str):
        try:
            direct = json.loads(direct)
        except ValueError:
            direct = None
    if isinstance(direct, Mapping):
        return dict(direct)
    rows = payload.get("video_model_data") if isinstance(payload.get("video_model_data"), Mapping) else payload
    entry = rows.get(str(video_id))
    if not isinstance(entry, Mapping):
        for value in rows.values():
            if isinstance(value, Mapping) and str(video_id) in value:
                entry = value[str(video_id)]
                break
    if not isinstance(entry, Mapping):
        return None
    raw = entry.get("video_model")
    if isinstance(raw, str):
        try:
            raw = json.loads(raw)
        except ValueError:
            return None
    if not isinstance(raw, Mapping):
        return None
    return dict(raw)


def _video_model_v5(video_id, config):
    """App 现行取流：video_model/v1 优先，multi_video_model/v1 兜底（内置 thl 签名）。"""
    last_error = None
    for attempt in range(3):
        # 首次用缓存身份；第 2 次换新身份重试并落盘；第 3 次沿用，避免反复注册
        identity = _v5_identity(fresh=(attempt == 1))
        ct_cached = _APP_CONTENT_TYPE.get(str(video_id))
        # content_type 必须与接口 map 的键一致：短剧 1004、视频 1001，1024 兜底
        types = ([ct_cached] if ct_cached else []) + [
            ct for ct in (1004, 1001, 1024) if ct != ct_cached
        ]
        for ct in types:
            for build in (_v5_app_request, _v5_multi_app_request):
                try:
                    url, headers, body = build(video_id, identity, ct)
                    resp = _gpost(url, data=body, headers=headers, timeout=20)
                    if resp.status_code == 200 and resp.content:
                        try:
                            model = _v5_model_from(resp.json(), video_id)
                        except ValueError:
                            model = None
                        if model:
                            _APP_CONTENT_TYPE[str(video_id)] = ct
                            return model
                        last_error = "video_model 数据为空"
                    else:
                        last_error = "上游取流接口返回空响应（HTTP %s）" % resp.status_code
                except Exception as err:
                    last_error = "%s" % err
    raise HongguoPluginError(last_error or "上游取流接口返回空响应（HTTP 200）")



def _v5_model_fallback(video_id, config=None):
    """V5 通道兜底：返回与 App 通道同构的播放模型（含 video_list）供建会话使用。

    2026-12-26 修复「第4集起播不出」：旧 V5 签名(`_v5_sign_playback_v5`)与旧参数集
    已被上游判空包 —— App(hiker/medusa)与旧 V5 双路都只回 HTTP 200 + 0 字节，随后
    play-info 回 403 protected_playback_unavailable，本地流代理只能回 403。
    现优先走 qist 红果短剧.py 现行 thl 签名形态(video_model/v1 + 7.4.3.32 参数集 +
    注册下发 klink_egdi + medusa/helios/khronos 签名)，失败再退回旧 V5 形态。
    """
    vid = _text(video_id)
    last = None
    try:
        model = _video_model_v5(vid, config or {})
        rows = model.get("video_list")
        if isinstance(rows, list) and rows:
            _hg_sd("V5 thl ok vid=%s rows=%d" % (vid[-8:], len(rows)))
            return dict(model)
        last = HongguoPluginError("V5 thl 通道未返回 video_list")
    except Exception as _e:
        last = _e
        _hg_sd("V5 thl fail vid=%s err=%r" % (vid[-8:], str(_e)[:120]))
    try:
        model = _v5_video_model(vid)
        rows = model.get("video_list")
        if isinstance(rows, list) and rows:
            _hg_sd("V5 legacy ok vid=%s rows=%d" % (vid[-8:], len(rows)))
            return {"video_list": rows}
    except Exception as _e2:
        last = _e2
        _hg_sd("V5 legacy fail vid=%s err=%r" % (vid[-8:], str(_e2)[:120]))
    raise last if last is not None else HongguoPluginError("V5 通道未返回可用的播放模型")


class Spider(_BaseSpider):
    def __init__(self):
        self.name = "红果短剧"
        self.host = "https://hongguoduanju.com"
        self.ua = "Mozilla/5.0 (Linux; Android 12; TV) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/126.0 Safari/537.36"
        self.headers = {
            "User-Agent": self.ua,
            "Referer": self.host,
            "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
            "Accept-Language": "zh-CN,zh;q=0.9",
            # ★ 2026-11-18 首屏提速(真机埋点后实测): 官网 SSR 详情单页 470~530 KB **未压缩**,
            #   多季剧要并发拉 11 个季详情 = 约 5 MB, 这才是「详情黑屏 4~5 秒」的大头
            #   (分季逻辑只占 0.2s)。带上 gzip 后同一页 482KB -> 131KB(实测), 11 季省 3.8MB。
            #   解压见 _fetch/_fetch_urllib 的 Content-Encoding 处理。
            "Accept-Encoding": "gzip",
        }
        self.timeout = 12
        # 榜单页对搜索引擎爬虫 UA 返回 SSR 全量数据 (普通 UA 只给空壳做前端水合)
        self._BOT_UA = "Mozilla/5.0 (compatible; Googlebot/2.1; +http://www.google.com/bot.html)"
        self._ctx = ssl.create_default_context()
        self._ctx.check_hostname = False
        self._ctx.verify_mode = ssl.CERT_NONE
        # 频道分类 (服务端真实路由, 全 TV UA 直连 200 出数据, 实测):
        #   /category/comic=漫画  /category/comic-drama=漫剧
        #   /category/ai-drama=AI剧  /category/real-drama=真人短剧
        self.channels = [
            {"type_name": "漫画", "type_id": "comic"},
            {"type_name": "漫剧", "type_id": "comic-drama"},
            {"type_name": "AI剧", "type_id": "ai-drama"},
            {"type_name": "真人短剧", "type_id": "real-drama"},
        ]
        # 真人短剧 24 主题 (服务端 selectorList 提取; 语法 = 路径段, 全部实测 200 有数据):
        #   /category/real-drama/<slug>?page=N   (数字ID 5000/cate_1021 等全部 404, 勿用)
        self.topics = [
            {"type_name": "爱情", "type_id": "real-drama/romance"},
            {"type_name": "年代", "type_id": "real-drama/period"},
            {"type_name": "逆袭", "type_id": "real-drama/comeback"},
            {"type_name": "传奇", "type_id": "real-drama/legend"},
            {"type_name": "成长", "type_id": "real-drama/growth"},
            {"type_name": "家庭", "type_id": "real-drama/family"},
            {"type_name": "家族", "type_id": "real-drama/clan"},
            {"type_name": "萌宝", "type_id": "real-drama/cute-kids"},
            {"type_name": "悬疑", "type_id": "real-drama/suspense"},
            {"type_name": "惊悚", "type_id": "real-drama/thriller"},
            {"type_name": "恐怖", "type_id": "real-drama/horror"},
            {"type_name": "志怪", "type_id": "real-drama/supernatural"},
            {"type_name": "古装", "type_id": "real-drama/costume"},
            {"type_name": "玄幻", "type_id": "real-drama/fantasy"},
            {"type_name": "奇幻", "type_id": "real-drama/wonder"},
            {"type_name": "都市", "type_id": "real-drama/urban"},
            {"type_name": "青春", "type_id": "real-drama/youth"},
            {"type_name": "喜剧", "type_id": "real-drama/comedy"},
            {"type_name": "科幻", "type_id": "real-drama/sci-fi"},
            {"type_name": "灾难", "type_id": "real-drama/disaster"},
            {"type_name": "动作冒险", "type_id": "real-drama/action-adventure"},
            {"type_name": "战争", "type_id": "real-drama/war"},
            {"type_name": "综艺", "type_id": "real-drama/variety"},
            {"type_name": "剧情", "type_id": "real-drama/drama"},
        ]
        self.categories = self.channels + self.topics
        # 5 组筛选器 (DEX selectorList 提取)
        self._build_filters()
        self._home_cache = None
        self._home_cache_ttl = 600
        # keep-alive 连接池 (按线程隔离, 兼容并行补详情)
        self._conn_tls = threading.local()
        # 最近一次 HTTP 状态码 (诊断卡用, 按线程隔离)
        self._stat_tls = threading.local()

        # 播放层设备号兜底 (实际每次调用现生成, 见 _fresh_devices)
        self.device_id, self.install_id = _fresh_devices()

    # ==================== 壳协议接口 ====================

    def getName(self):
        return self.name

    def init(self, cfg=""):
        # ★ 懒加载：原来这里扫盘清缓存（实测 0.9s），而 TVBox 启动会对每个源跑 init。
        #   缓存清理本来就在写入时做（_hg_cache_put 前后各调一次 _hg_cache_cleanup），
        #   init 里这一次纯属冗余，去掉不影响任何功能。
        return None

    def destroy(self):
        try:
            _hg_cache_cleanup(False)
        except Exception:
            pass

    def getDependence(self):
        # 默影视壳启动时 callAttr 探测, 返回空依赖表
        return {}

    def download(self, path, url):
        # 依赖下载协议: callAttr("download", 本地目标路径, 远程URL)
        try:
            req = urllib.request.Request(url, headers={"User-Agent": self.ua})
            data = urllib.request.urlopen(req, timeout=30, context=self._ctx).read()
            with open(path, "wb") as f:
                f.write(data)
        except Exception:
            pass
        return ""

    def isVPAYard(self, flag):
        return False

    def isVideoFormat(self, url):
        u = str(url or "").lower()
        return (".mp4" in u) or ("video_mp4" in u) or ("m3u8" in u) or ("mime_type=video" in u) or ("qznovelvod" in u) or ("127.0.0.1" in u)

    def manualVideoCheck(self):
        return False

    def proxy(self, param):
        """部分壳调用 proxy 而不是 localProxy。"""
        return self.localProxy(param)

    def localProxy(self, param):
        """壳本地代理 (getProxyUrl 路径): 整集下载 + 解密 + 缓存。"""
        return _local_proxy(self, param)

    def liveContent(self):
        return {}

    # ==================== 筛选器 ====================

    def _build_filters(self):
        """按实测生效值构建筛选器; 无效值一律不下发 (详见文件头 _HG_* 注释)。
        filters 是 dict, key 必须是字符串 tid (壳里 JSONObject 的 key 恒为字符串)。"""
        def _grp(key, name, pairs):
            return {"key": key, "name": name,
                    "value": [{"n": "全部", "v": ""}] + [{"n": n, "v": v} for n, v in pairs]}

        f = {}
        # 漫剧 / AI剧: 主题走路径段 (服务端真过滤, 实测 8/8 生效)
        for tid, themes in _HG_THEME_FILTER.items():
            f[tid] = [_grp("theme", "题材", themes)]
        # 真人短剧: 话题 / 背景 走 query (实测分别 7 / 2 项生效, 两者互斥)
        f["real-drama"] = [_grp("topic", "话题", _HG_TOPIC_FILTER),
                           _grp("background", "背景", _HG_BACKGROUND_FILTER)]
        # 漫画频道 selectorList 为 0 项, 且 tab=2 上 topic/background 实测全无效 -> 不给筛选器
        self.filters = f

    @staticmethod
    def _norm_extend(extend):
        """壳传下来的 extend 可能是 dict / JSON 字符串 / 空, 统一成 dict; 值去空。"""
        if isinstance(extend, str) and extend:
            try:
                extend = json.loads(extend)
            except (ValueError, TypeError):
                extend = {}
        if not isinstance(extend, dict):
            return {}
        out = {}
        for k, v in extend.items():
            s = "" if v is None else str(v).strip()
            if s and s.lower() not in ("all", "0", "null", "undefined"):
                out[str(k)] = s
        return out

    # ==================== 内部工具 ====================

    def _fetch(self, url, retry=1):
        # ★ 2026-11-11: 单个 URL 总预算 14s(含重试)。原来 2 次 × 12s = 24s, 上游一挂起
        #   (不回包也不断开)详情页就干等 24s, 壳侧直接判「连接超时」。现在第二次重试的
        #   超时按剩余预算收缩, 保证一个 URL 最多 14s 一定有结果(成功或快速失败)。
        deadline = time.time() + 14.0
        last_err = None
        for _ in range(retry + 1):
            _remain = deadline - time.time()
            if _remain <= 2.0 and last_err is not None:
                break
            _tmo = max(3.0, min(float(self.timeout), _remain))
            try:
                # keep-alive 连接复用: 免去每次请求的 TCP+TLS 握手 (每次省 0.3~0.4s)
                conn = None
                if hasattr(self, "_conn_tls"):
                    conn = getattr(self._conn_tls, "conn", None)
                reused = False
                if conn is None:
                    conn = http.client.HTTPSConnection(
                        "hongguoduanju.com", timeout=_tmo, context=self._ctx)
                    self._conn_tls.conn = conn
                else:
                    reused = True
                parsed = urllib.parse.urlsplit(url)
                path_q = parsed.path + (("?" + parsed.query) if parsed.query else "")
                final_url = url
                for _hop in range(3):  # 手动跟随 301/302 (http.client 默认不跟, 站点语法变化时防 301 死锁)
                    conn.request("GET", path_q, headers=self.headers)
                    resp = conn.getresponse()
                    code = resp.status
                    setattr(self._stat_tls, "code", code)
                    if code in (301, 302, 303, 307, 308):
                        loc = resp.headers.get("Location") or ""
                        resp.read()  # 排空, 保持连接可复用
                        if not loc:
                            break
                        final_url = loc if loc.startswith("http") else self.host + loc
                        parsed = urllib.parse.urlsplit(final_url)
                        path_q = parsed.path + (("?" + parsed.query) if parsed.query else "")
                        continue
                    break
                raw = resp.read()
                # ★ 2026-11-18: 我们带了 Accept-Encoding: gzip, 必须自己解压(http.client 不代劳)
                try:
                    _enc = (resp.headers.get("Content-Encoding") or "").lower()
                    if "gzip" in _enc:
                        raw = gzip.decompress(raw)
                except Exception:
                    pass
                charset = resp.headers.get("charset") or "utf-8"
                out = raw.decode(charset, errors="replace")
                if reused:
                    self._stat_hits = getattr(self, "_stat_hits", 0) + 1
                else:
                    self._stat_miss = getattr(self, "_stat_miss", 0) + 1
                return out
            except Exception as e:
                last_err = e
                # 连接可能已被服务端关闭: 丢弃并重建
                try:
                    if conn is not None:
                        conn.close()
                except Exception:
                    pass
                if hasattr(self, "_conn_tls"):
                    self._conn_tls.conn = None
        return None

    def _fetch_json(self, url, retry=1):
        html = self._fetch(url, retry)
        if not html:
            return None
        return self._extract_router_data(html)

    # ==================== 多传输抓取 (盒子网络兼容) ====================
    # 盒子出口与本机出口行为可能不同: http.client 可能卡 3xx 重定向循环 / 该站对特定
    # IP 段 TV UA 只给空壳、爬虫 UA 才给 SSR 全量数据 (旧源榜单页已证实)。策略:
    # 哪条传输先出 _ROUTER_DATA 用哪条, 全失败才返回空 (配诊断卡可见)。

    def _fetch_urllib(self, url, ua=None):
        """urllib 直连: 自动跟随 301/302 (盒网下 http.client 可能卡 3xx 循环返空)。"""
        hdrs = {
            "User-Agent": ua or self.ua,
            "Referer": self.host,
            "Accept": "text/html,application/xhtml+xml,application/xml;q=0.8,*/*;q=0.8",
            "Accept-Language": "zh-CN,zh;q=0.9",
            "Accept-Encoding": "gzip",
        }
        _dl = time.time() + 14.0     # 与 _fetch 同一套预算: 两次尝试合计不超过 14s
        for _ in range(2):
            _remain = _dl - time.time()
            if _remain <= 2.0:
                break
            try:
                req = urllib.request.Request(url, headers=hdrs)
                _resp = urllib.request.urlopen(
                    req, timeout=max(3.0, min(float(self.timeout) + 6, _remain)),
                    context=self._ctx)
                raw = _resp.read()
                try:
                    if "gzip" in (_resp.headers.get("Content-Encoding") or "").lower():
                        raw = gzip.decompress(raw)
                except Exception:
                    pass
                setattr(self._stat_tls, "code", 200)
                return raw.decode("utf-8", errors="replace")
            except urllib.error.HTTPError as e:
                setattr(self._stat_tls, "code", e.code)
                if e.code != 404:
                    continue  # 5xx/403 风控: 重试一次再放弃
                return ""
            except Exception:
                setattr(self._stat_tls, "code", "exc")
        return ""

    def _fetch_router(self, url, prefer_bot=False):
        """三传输抓取 + _ROUTER_DATA 提取 (先出数据者胜):
        h1  = http.client keep-alive (TV UA, 最快路径)
        bot = urllib 爬虫 UA (SSR 全量数据, 自动跟 301)
        tv  = urllib TV UA (自动跟 301)
        返回 (data, diag); diag 是各传输状态码, 供诊断卡显示。

        ★ 2026-11-11: 三条传输各有 14s 预算, 全挂起时最坏 42s —— 首页/分类一走
          这条兜底就必超时。加总预算 20s: 前一条用完预算就不再试后一条。"""
        _budget_end = time.time() + 20.0
        diag = []
        html = self._fetch(url, retry=1)
        diag.append("h1:%s" % getattr(self._stat_tls, "code", "?"))
        d = self._extract_router_data(html) if html else None
        if d:
            return d, diag
        if prefer_bot and time.time() < _budget_end:
            html = self._fetch_urllib(url, self._BOT_UA)
            diag.append("bot:%s" % getattr(self._stat_tls, "code", "?"))
            d = self._extract_router_data(html) if html else None
            if d:
                return d, diag
        if time.time() >= _budget_end:
            diag.append("tv:skip(超预算)")
            return None, diag
        html = self._fetch_urllib(url, self.ua)
        diag.append("tv:%s" % getattr(self._stat_tls, "code", "?"))
        d = self._extract_router_data(html) if html else None
        return d, diag

    def _extract_router_data(self, html):
        """从 SSR 页面里抠出 _ROUTER_DATA 的 JSON 对象。

        ★ 2026-11-19 真机提速(见 TVBox 指南附录二 #19):
          原实现是**纯 Python 逐字符扫描**找 JSON 结尾(配对大括号 + 跳过字符串里的
          括号), 再交给 json.loads。SSR 页面 gzip 解压后动辄 500KB~1MB, 这一步在低配
          Android 上要 1~3 秒, 而且**全程占着 GIL** —— 真机实证: 后台预取在解析
          SSR 页面时, 用户点播那一路的六神签名从 0.06s 被拖到 1.26s(21 倍),
          直接表现为「黑屏 3 秒 + 起播 4 秒」。
          现在改用 C 实现的 json.JSONDecoder().raw_decode: 一次扫描同时完成
          「定位结尾 + 解析」, 语义与原实现等价(同样的起点、同样的失败返回 None)。
        """
        if not html:
            return None
        pos = html.find("_ROUTER_DATA")
        if pos < 0:
            return None
        start = html.find("{", pos)
        if start < 0:
            return None
        try:
            obj, _end = json.JSONDecoder().raw_decode(html, start)
        except (json.JSONDecodeError, ValueError):
            return None
        return obj

    def _find_key(self, o, key):
        """递归找 dict/list 里第一个 key (兼容 loaderData 动态键名:
        category_$ / detail_page / player_(sid)/(vid)/page 等, 站点改键名也不破)。"""
        if isinstance(o, dict):
            if key in o:
                return o[key]
            for v in o.values():
                r = self._find_key(v, key)
                if r is not None:
                    return r
        elif isinstance(o, list):
            for it in o:
                r = self._find_key(it, key)
                if r is not None:
                    return r
        return None

    def _parse_video(self, item):
        if not isinstance(item, dict):
            return {}
        vid = str(item.get("series_id", ""))
        name = item.get("series_name") or item.get("series_title") or ""
        cover = item.get("series_cover", "")
        intro = item.get("series_intro", "")
        episode_cnt = item.get("episode_cnt", 0)
        episode_text = item.get("episode_right_text", "")
        return {
            "vod_id": vid,
            "vod_name": name,
            "vod_pic": _hg_pic(cover),
            "vod_remarks": episode_text or ("全%s集" % episode_cnt if episode_cnt else ""),
            "vod_content": intro,
            "vod_tag": "",
        }

    def _fetch_rank_list(self, rank_key, page, full_route=None):
        """榜单页 (20条/页): GET /rank/<route>?page=N
        Googlebot UA 触发 SSR; 超出末页返回 404 => 空列表。
        tab_type 与路由名映射: 首页专区叫 human, 榜单路由叫 real。
        full_route 可直接给完整路由名(如总榜 hot-drama), 供 landpage 兜底复用。"""
        route = full_route or ("hot-%s-drama" % {"human": "real"}.get(rank_key, rank_key))
        url = "%s/rank/%s?page=%d" % (self.host, route, page)
        req = urllib.request.Request(url, headers={"User-Agent": self._BOT_UA,
                                                   "Accept-Language": "zh-CN,zh;q=0.9"})
        try:
            raw = urllib.request.urlopen(req, timeout=self.timeout, context=self._ctx).read()
            html = raw.decode("utf-8", errors="replace")
        except urllib.error.HTTPError as e:
            if e.code == 404:
                return []
            raise
        data = self._extract_router_data(html) or {}
        page_data = {}
        for k, v in (data.get("loaderData") or {}).items():
            if isinstance(v, dict) and "page" in k and "rank" in k:
                page_data = v
                break
        content = page_data.get("content") or {}
        return content.get("rankList") or []

    def _parse_rank_item(self, x):
        """榜单条目 -> 壳视频卡片; seriesId 是真实剧集 ID, 详情/播放链路复用"""
        def _s(v):
            if isinstance(v, (list, tuple)):
                return " ".join(str(t) for t in v if t)
            return str(v) if v else ""
        vid = str(x.get("seriesId") or x.get("id") or "")
        return {
            "vod_id": vid,
            "vod_name": _s(x.get("title")),
            "vod_pic": _hg_pic(_s(x.get("cover"))),
            "vod_remarks": " ".join(t for t in [_s(x.get("statusTags")), _s(x.get("scoreText"))] if t),
            "vod_content": _s(x.get("description")),
            "vod_tag": "",
        }

    def _get_home_data(self):
        now = time.time()
        if self._home_cache and now - self._home_cache[0] < self._home_cache_ttl:
            return self._home_cache[1]
        data = self._fetch_json(self.host)
        if data:
            self._home_cache = (now, data)
        return data

    def _home_sections(self):
        data = self._get_home_data() or {}
        page = data.get("loaderData", {}).get("page", {}) or {}
        return page.get("homeSections", []) or []

    def _home_recommend(self):
        """首页混合推荐: 按 vod_id 去重, 防止同一海报重复刷屏"""
        sections = self._home_sections()
        mixed = []
        seen = set()
        for i in range(10):
            for section in sections:
                videos = section.get("video_list", []) or []
                if i < len(videos):
                    vod = self._parse_video(videos[i])
                    vid = vod.get("vod_id", "")
                    if not vid or vid in seen:
                        continue
                    seen.add(vid)
                    mixed.append(vod)
                    if len(mixed) >= 24:
                        return mixed
        return mixed

    # ==================== 剧场-找剧 (红果APP API) ====================
    @staticmethod
    def _hg_ids(v):
        """筛选值 -> 非空字符串列表 (壳可能传单值/列表/None)。"""
        if v is None or v == "":
            return []
        vals = v if isinstance(v, (list, tuple)) else [v]
        return [str(x).strip() for x in vals if str(x).strip()]

    def _hg_dev(self):
        """会话级复用设备号 (10 分钟 TTL); 签名/榜单共用。"""
        now = time.time()
        c = getattr(self, "_hg_dev_cache", None)
        if c and now - c[0] < 600:
            return c[1]
        did, iid = _fresh_devices()
        dev = _device_config({"device_id": did, "install_id": iid})
        self._hg_dev_cache = (now, (did, iid, dev))
        return (did, iid, dev)

    def _hg_params(self, did, iid, extra=None):
        p = {"iid": iid, "device_id": did, "ac": "wifi", "channel": "update_64", "aid": "8662",
             "app_name": "novelread", "version_code": "71332", "version_name": "7.1.3.32",
             "device_platform": "android", "os": "android", "ssmix": "a", "device_type": "25053RT47C",
             "device_brand": "Redmi", "language": "zh", "os_api": "36", "os_version": "16",
             "manifest_version_code": "71332", "resolution": "1280*2772", "dpi": "520",
             "update_version_code": "71332", "host_abi": "arm64-v8a", "dragon_device_type": "phone",
             "pv_player": "71332"}
        if extra:
            p.update(extra)
        return p

    def _hg_landpage(self, select_items, offset=0, need_panel=False, limit=18):
        """签名 POST landpage。need_panel=True 取筛选面板(selector_rows);
        否则取视频列表(video_data)。返回 (rows/items, has_more); 失败返回 ([], False)。
        节点顺序 sinfonlineb(主, 实测签名出数) -> sinfonlinea; 每次失败换新设备重试。"""
        body = {"filter_ids": "", "req_scene": "default", "offset": offset,
                "need_selector_panel": need_panel, "limit": limit,
                "select_items": select_items, "session_id": "",
                "req_type": "default" if need_panel else "only_content", "client_req_type": 3}
        h = {"User-Agent": APP_UA, "Accept": "application/json; charset=utf-8,application/x-protobuf",
             "Accept-Encoding": "gzip, deflate",
             "Content-Type": "application/json; charset=UTF-8", "x-tt-request-tag": "t=0;n=0",
             "sdk-version": "2", "passport-sdk-version": "50561"}
        data = json.dumps(body, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
        for host in (_HG_APP_HOST_LP, _HG_APP_HOST_ALT):
            for attempt in range(2):
                did, iid, dev = self._hg_dev()
                params = self._hg_params(did, iid)
                try:
                    sh, su = _core_sixgod("https://%s%s" % (host, _HG_APP_LANDPAGE), params, dev, body, h)
                    j = _json_response(_gpost(su, data=data, headers=sh, timeout=30))
                except Exception:
                    j = None
                if isinstance(j, dict) and j.get("code") == 0:
                    d = j.get("data") or {}
                    if need_panel:
                        return d.get("selector_rows") or [], True
                    return d.get("video_data") or [], bool(d.get("has_more"))
                self._hg_dev_cache = None    # 空/失败: 丢设备号, 下轮换新
        return [], False

    def _hg_panel_map(self, genre="short_play", refresh=False):
        """实时筛选面板: {select_items键: {名称: id}}, 按体裁分缓存, TTL 90s。
        面板 cate_ id 空间会随时间轮换 -> 查询时用新鲜面板把名称解析成当时有效的 id。"""
        g = _HG_GENRE.get(genre, genre) or "short_play"
        now = time.time()
        cache = getattr(self, "_hg_panel_cache", None)
        if not isinstance(cache, dict):
            cache = self._hg_panel_cache = {}
        c = cache.get(g)
        if c and not refresh and now - c[0] < 90:
            return c[1]
        rows, _ = self._hg_landpage(self._hg_select({"genre": g}, default_sort="online_time", resolve=False),
                                    need_panel=True, limit=1)
        mp = {}
        for r in rows:
            t = r.get("type")
            if t in _HG_CATE_DIMS.values() or t == "genre":
                mp[t] = {it.get("show_name"): it.get("selector_item_id")
                         for it in (r.get("items") or []) if it.get("selector_item_id")}
        cache[g] = (now, mp)
        return mp

    @staticmethod
    def _hg_has_cate(ext):
        """ext 是否带 cate 维度筛选(主题/设定/背景) —— 用于空结果重解析兜底判断。"""
        return any(ext.get(k) for k in _HG_CATE_DIMS)

    def _hg_select(self, ext, default_sort="online_time", resolve=True, refresh=False, default_genre="short_play"):
        """ext(壳筛选, 值为名称) -> landpage select_items。
        cate 维度(主题/设定/背景)的名称经 _hg_panel_map 解析成当前有效 id;
        排序/受众/时间是稳定枚举, 静态映射; 已是 id/枚举的值原样透传。
        default_sort 传空串 = 不传 sort; default_genre 传空串 = 不传体裁(总榜)。
        ext 显式带 genre 键(含空串"全部")时优先用 ext, 否则用 default_genre。"""
        ext = ext or {}
        if "genre" in ext:
            raw_genre = ext.get("genre") or ""
        else:
            raw_genre = default_genre
        genre = _HG_GENRE.get(raw_genre, raw_genre) if raw_genre else ""
        # 按需才取面板: 无 cate 筛选(首页/排行榜/新剧)不白费一次签名请求
        need = any(not str(v).startswith("cate_")
                   for k in _HG_CATE_DIMS for v in self._hg_ids(ext.get(k)))
        panel = self._hg_panel_map(genre, refresh=refresh) if (resolve and need) else {}

        def _cate(key):
            out = []
            for v in self._hg_ids(ext.get(key)):
                if str(v).startswith("cate_"):
                    out.append(v)                  # 已是 id: 透传
                else:
                    vid = (panel.get(_HG_CATE_DIMS[key]) or {}).get(v)
                    if vid:
                        out.append(vid)            # 名称 -> 当前有效 id
                    # 名称不在当前面板(轮换后已下架): 丢弃该条件, 避免整个查询返 0
            return out

        srt = [_HG_SORT_NAME.get(v, v) for v in self._hg_ids(ext.get("sort"))]
        if not srt and default_sort:
            srt = [default_sort]
        return {"category_dim_epoch": _cate("background"),
                "online_time": [_HG_DAYS_NAME.get(v, v) for v in self._hg_ids(ext.get("online_time"))],
                "gender": [_HG_GENDER_NAME.get(v, v) for v in self._hg_ids(ext.get("gender"))],
                "category_dim_role": _cate("setting"),
                "category_dim_theme": _cate("theme"),
                "genre": [genre] if genre else [],
                "sort": srt}

    def _hg_fenlei_filters(self):
        """分类筛选: 体裁(静态) + 题材/设定/背景/排序/受众/时间(面板实时, 值=名称); 缓存 30 分钟。
        ★ 值一律下发"名称"而非 cate_ id: 面板 id 空间会轮换, 过期 id 筛选返 0;
          查询时 _hg_select 用新鲜面板把名称解析成当时有效的 id。
        参考官网 /分类 页: 体裁频道(真人剧/漫剧/AI剧) + 题材选择器。"""
        now = time.time()
        c = getattr(self, "_hg_fenlei_cache", None)
        if c and now - c[0] < 1800:
            return c[1]
        rows, _ = self._hg_landpage(self._hg_select({"genre": "short_play"}, default_sort="hot_score", resolve=False),
                                    need_panel=True, limit=1)
        key_map = {"category_dim_theme": "theme", "category_dim_role": "setting",
                   "category_dim_epoch": "background", "sort": "sort", "gender": "gender",
                   "online_time": "online_time"}
        name_map = {"category_dim_theme": "题材", "category_dim_role": "设定",
                    "category_dim_epoch": "背景", "sort": "排序", "gender": "受众", "online_time": "时间"}
        groups = [{"key": "genre", "name": "体裁",
                   "value": [{"n": "全部", "v": ""}, {"n": "真人剧", "v": "真人剧"},
                             {"n": "漫剧", "v": "漫剧"}, {"n": "AI剧", "v": "AI剧"}]}]
        for r in rows:
            t = r.get("type")
            if t not in key_map:
                continue
            vals = [{"n": it.get("show_name"), "v": it.get("show_name")}
                    for it in (r.get("items") or []) if it.get("show_name")]
            if not vals:
                continue
            groups.append({"key": key_map[t], "name": name_map[t],
                           "value": [{"n": "全部", "v": ""}] + vals})
        if len(groups) == 1:
            # ★ 筛选面板空(签名被风控) -> 短剧标签接口补「题材」(名称下发, 解析不到就自动丢弃)
            try:
                _hg_tags = self._hg_api_tags()
            except Exception:
                _hg_tags = []
            if _hg_tags:
                groups.append({"key": "theme", "name": "题材",
                               "value": [{"n": "全部", "v": ""}] + [{"n": n, "v": n} for n in _hg_tags]})
        f = {"fenlei": groups}
        self._hg_fenlei_cache = (now, f)
        return f

    @staticmethod
    def _hg_rank_filters():
        """榜单筛选: 榜单类型(静态, 逆自官网 /榜单 页 4 个热度榜)。值=名称, categoryContent 解析。"""
        return {"rank": [{"key": "board", "name": "榜单类型",
                          "value": [{"n": n, "v": n} for n, _ in _HG_BOARD]}]}

    def _hg_card(self, it, rank=0):
        """landpage video_data -> 壳视频卡片 (series_id 兼容现有详情/播放)。
        rank>0 时(热度榜)备注前缀加名次, 热度值(sub_title)跟在名次后。"""
        if not isinstance(it, dict):
            return {}
        sid = str(it.get("series_id") or it.get("book_id") or "")
        subs = [str(s.get("content")) for s in (it.get("sub_title_list") or [])
                if isinstance(s, dict) and s.get("content")]
        remark = " ".join(t for t in subs if t)[:40]
        if not remark:
            ec = it.get("episode_cnt") or 0
            remark = ("全%s集" % ec) if ec else ""
        if rank:
            remark = ("第%d名 %s" % (rank, remark)).strip()[:40]
        return {"vod_id": sid, "vod_name": it.get("title") or "",
                "vod_pic": _hg_pic(it.get("cover") or it.get("horiz_cover") or ""),
                "vod_remarks": remark, "vod_content": (it.get("video_desc") or "")[:200], "vod_tag": ""}

    # ==================== 第三通道: 短剧 feed 接口兜底 (2026-11-11) ====================
    # 指南 §12.3 的 6 条接口。全部是"主链路失败才启用", 命中即短缓存, 失败静默。
    def _hg_api_memo(self, key, fn, ttl=None):
        """兜底结果短缓存(默认 _HG_API_TTL), 避免风控期每个请求都多跑一次签名。"""
        now = time.time()
        cache = getattr(self, "_hg_api_map", None)
        if not isinstance(cache, dict):
            cache = self._hg_api_map = {}
        hit = cache.get(key)
        if hit and now - hit[0] < (ttl or _HG_API_TTL):
            return hit[1]
        try:
            val = fn()
        except Exception:
            val = None
        cache[key] = (now, val)
        return val

    def _hg_api_detail(self, series_id="", vid=""):
        """详情兜底: series_detail_page(优先, 带集链) -> video_detail(按分集补)。

        返回 detailContent 认识的 seriesDetail 结构; 全空返回 {}。"""
        sid = str(series_id or "").strip()
        vid = str(vid or "").strip()
        if not (sid or vid):
            return {}

        def _go():
            if sid:
                payload = _hg_api_call(_HG_API_SERIES_DETAIL, {
                    "series_id": sid, "book_id": sid,
                    "need_episode": "1", "need_vid_list": "1",
                })
                found = _hg_api_pick_series(payload, sid) if payload else {}
                if found.get("vid_list"):
                    return found
            if vid:
                payload = _hg_api_call(_HG_API_VIDEO_DETAIL, {
                    "vid": vid, "video_id": vid, "need_vid_list": "1",
                })
                found = _hg_api_pick_series(payload, sid) if payload else {}
                if found:
                    return found
            return {}

        return self._hg_api_memo("dt:%s:%s" % (sid, vid), _go) or {}

    def _hg_api_cards(self, ext=None, limit=18):
        """列表兜底: 仅 AI 剧走 get_aigc_init_data; 其它体裁该接口没有列表, 直接返回 []。"""
        ext = ext or {}
        ids = self._hg_ids(ext.get("genre"))
        genre = _HG_GENRE.get(ids[0], ids[0]) if ids else "short_play"
        if genre != "ai_series":
            return []

        def _go():
            payload = _hg_api_call(_HG_API_AIGC_INIT, {
                "genre": "ai_series", "offset": 0, "limit": limit,
            })
            if not payload:
                return []
            return [self._hg_card(it) for it in _hg_api_video_items(payload, limit)]

        return self._hg_api_memo("aigc:%d" % limit, _go) or []

    def _hg_api_tags(self, limit=30):
        """筛选兜底: 面板空(签名风控)时用 mget_tag_info 补「题材」名称列表。"""
        def _go():
            payload = _hg_api_call(_HG_API_TAG_INFO, {"genre": "short_play"})
            names, seen = [], set()
            for node in _hg_api_walk(payload or {}):
                tag_id = node.get("tag_id") or node.get("id")
                name = node.get("tag_name") or node.get("show_name") or node.get("name")
                if not tag_id or not (isinstance(name, str) and name.strip()):
                    continue
                name = name.strip()
                if name in seen:
                    continue
                seen.add(name)
                names.append(name)
                if len(names) >= limit:
                    break
            return names

        return self._hg_api_memo("tags", _go) or []

    def _hg_api_intro(self, series_id):
        """简介兜底: 官网简介为空时, 取 comment/list 的前 3 条热评拼一句。"""
        sid = str(series_id or "").strip()
        if not sid:
            return ""

        def _go():
            payload = _hg_api_call(_HG_API_COMMENT % sid, {
                "item_id": sid, "count": 5, "offset": 0,
            })
            texts = []
            for node in _hg_api_walk(payload or {}):
                if not (node.get("comment_id") or node.get("cid")):
                    continue
                text = node.get("comment_text") or node.get("text") or node.get("content")
                if not (isinstance(text, str) and 2 <= len(text.strip()) <= 100):
                    continue
                if text.strip() in texts:
                    continue
                texts.append(text.strip())
                if len(texts) >= 3:
                    break
            return ("热评：" + " / ".join(texts)) if texts else ""

        return self._hg_api_memo("cm:%s" % sid, _go) or ""

    # ==================== 标准接口 ====================
    def homeContent(self, filter=True):
        # 分类栏 = 新剧 / 榜单 / 分类 (删首页与诊断; 新剧排首位)
        cls = [{"type_name": n, "type_id": t} for n, t in _HG_CATS]
        result = {"class": cls, "filters": {}, "list": []}
        # 榜单 + 分类 两套筛选器
        if filter:
            try:
                f = {}
                f.update(self._hg_rank_filters())
                f.update(self._hg_fenlei_filters())
                result["filters"] = f
            except Exception:
                result["filters"] = {}
        # 首页落地 = 新剧(最新上架), 与分类栏首项一致
        try:
            items, _ = self._hg_landpage(self._hg_select({}, default_sort="online_time"), offset=0, limit=24)
            result["list"] = [self._hg_card(it) for it in items]
        except Exception:
            result["list"] = []
        if not result["list"]:
            # ★ landpage 失败 -> 官网首页 SSR 兜底 (不动签名链)
            cards, _ = self._hg_ssr_cards("new", 1, {}, 24)
            result["list"] = cards
        if not result["list"]:
            result["list"] = [{
                "vod_id": "diag",
                "vod_name": "【新剧】暂无数据",
                "vod_pic": "", "vod_remarks": "App 签名失败, 官网兜底也无数据; 稍后重试",
                "vod_tag": "",
            }]
        # HG_SEASON_FIT: 后台预取前 6 部详情+分季, 用户点进来即命中缓存
        _hg_sf_warm(self, result.get("list") or [], 12)
        return result

    def homeVideoContent(self):
        # 首页视频 = 新剧(最新上架), 与 homeContent.list 同源
        try:
            items, _ = self._hg_landpage(self._hg_select({}, default_sort="online_time"), offset=0, limit=24)
            cards = [self._hg_card(it) for it in items]
        except Exception:
            cards = []
        if not cards:
            cards, _ = self._hg_ssr_cards("new", 1, {}, 24)
        return {"list": cards}

    # ==================== landpage 失败兜底: 官网 SSR 第二通道 ====================
    # 只复用既有的 _fetch_router / _fetch_rank_list / _extract_router_data /
    # _find_key / _parse_video / _parse_rank_item, 不改动任何签名算法本体。
    def _hg_ssr_cards(self, tid, page, ext, limit):
        """landpage 无数据时返回 (cards, note); 60s 短缓存避免风控期反复三传输。"""
        ext = ext or {}
        board, genre = "", ""
        if tid == "rank":
            ids = self._hg_ids(ext.get("board"))
            board = ids[0] if ids else "热度总榜"
        elif tid == "fenlei":
            ids = self._hg_ids(ext.get("genre"))
            genre = _HG_GENRE.get(ids[0], ids[0]) if ids else ""
        key = (tid, page, board, genre)
        cache = getattr(self, "_hg_ssr_map", None)
        if not isinstance(cache, dict):
            cache = self._hg_ssr_map = {}
        hit = cache.get(key)
        if hit and time.time() - hit[0] < _HG_SSR_TTL:
            return hit[1], hit[2]
        cards, note = [], "官网SSR"
        try:
            if tid == "rank":
                route = _HG_SSR_BOARD.get(board, "hot-drama")
                rows = self._fetch_rank_list("", page, full_route=route) or []
                cards = [self._parse_rank_item(x) for x in rows if isinstance(x, dict)]
                note = "官网榜单SSR(%s)" % route
            else:
                slug = _HG_SSR_GENRE_SLUG.get(genre, "")
                url = "%s/category/%s" % (self.host, slug) if slug else self.host
                res = self._fetch_router(url, prefer_bot=True)
                data = res[0] if isinstance(res, (tuple, list)) and res else None
                rows = []
                if slug:
                    rows = self._find_key(data, "recommendList") or []
                if not rows:
                    secs = self._find_key(data, "homeSections") or []
                    for sec in secs:
                        if isinstance(sec, dict):
                            rows.extend(sec.get("video_list") or [])
                cards = [self._parse_video(x) for x in rows if isinstance(x, dict)]
                note = "官网频道SSR(%s)" % slug if slug else "官网首页SSR"
        except Exception:
            cards = []
        seen, uniq = set(), []
        for c in cards:
            vid = c.get("vod_id") or ""
            if not vid or vid in seen:
                continue
            seen.add(vid)
            uniq.append(c)
        if tid == "rank":
            out = uniq[:limit]                      # 榜单页自身按 page 分页
        else:
            start = (page - 1) * limit
            out = uniq[start:start + limit]         # 首页/频道 SSR 无分页, 本地切片
        cache[key] = (time.time(), out, note)
        return out, note

    def categoryContent(self, tid, pg=1, filter=1, extend=None):
        try:
            page = int(pg) if pg else 1
        except (TypeError, ValueError):
            page = 1
        if page < 1:
            page = 1
        tid = str(tid or "").strip()
        ext = self._norm_extend(extend)
        # 新剧/榜单/分类 都走 landpage (签名 POST, 18条/页, offset 翻页)
        limit = 18
        offset = (page - 1) * limit
        if tid == "rank":                       # 榜单: 短剧热度榜(可筛体裁); 卡片带名次
            board = self._hg_ids(ext.get("board"))
            board = board[0] if board else ""
            g, srt = "", "hot_score"
            for nm, (gg, ss) in _HG_BOARD:
                if board == nm:
                    g, srt = gg, ss
                    break
            select = self._hg_select({"genre": g} if g else {}, default_sort=srt, default_genre="")
            items, has_more = self._hg_landpage(select, offset=offset, limit=limit)
        elif tid == "fenlei":                   # 分类: 体裁 + 题材/设定/背景/排序/受众/时间(名称->实时id)
            # 默认排序=最新上架(online_time), 避开与榜单总榜(hot_score 全体裁)的内容重合;
            # 用户仍可在「排序」筛选器手动选「最高热度」。
            select = self._hg_select(ext, default_sort="online_time", default_genre="short_play")
            items, has_more = self._hg_landpage(select, offset=offset, limit=limit)
            if not items and page <= 1 and self._hg_has_cate(ext):
                # 面板可能刚轮换(缓存id失效): 强制刷新面板重解析, 再试一次, 避免电视上看到空列表
                select = self._hg_select(ext, default_sort="online_time", default_genre="short_play", refresh=True)
                items, has_more = self._hg_landpage(select, offset=offset, limit=limit)
        else:                                   # 新剧(及其它未知 tid): 固定最新上架
            tid = "new"
            select = self._hg_select({}, default_sort="online_time")
            items, has_more = self._hg_landpage(select, offset=offset, limit=limit)
        ssr_note = ""
        if not items:
            # ★ landpage 无数据(签名被风控/节点故障/设备注册失败) -> 官网 SSR 第二通道
            cards, ssr_note = self._hg_ssr_cards(tid, page, ext, limit)
            if not cards:
                # ★ 第三通道: AI 剧列表接口(仅 genre=ai_series 有效, 其它体裁返回空)
                try:
                    cards = self._hg_api_cards(ext, limit)
                except Exception:
                    cards = []
                if cards:
                    ssr_note = (ssr_note + "+API") if ssr_note else "API"
            self._hg_last_ssr_note = ssr_note     # 供排障读取: 最近一次兜底来源
            has_more = False                      # 兜底数据不声明无限翻页, 让 pagecount 收敛
        elif tid == "rank":                       # 热度榜名次 = 全局 offset + 序号
            cards = [self._hg_card(it, offset + i + 1) for i, it in enumerate(items)]
        else:
            cards = [self._hg_card(it) for it in items]
        result = {"list": cards,
                  "page": page, "pagecount": 1, "limit": limit, "total": offset + len(cards)}
        # 翻页: 本页满且有 has_more -> 还有下一页; 末页/空页收敛 (空页回退一页)
        if result["list"] and len(result["list"]) >= limit and has_more:
            result["pagecount"] = page + 1
        elif result["list"]:
            result["pagecount"] = page
        elif page > 1:
            result["pagecount"] = max(1, page - 1)
        # 第一页全空 -> 断点卡 (App 通道与官网兜底均失败时电视上可见)
        if not result["list"] and page <= 1:
            cname = dict(_HG_CATS).get(tid, tid)
            result["list"] = [{"vod_id": "diag", "vod_name": "【%s】暂无数据" % cname,
                               "vod_pic": "", "vod_remarks": "App 签名失败, 官网兜底也无数据; 稍后重试",
                               "vod_content": "", "vod_tag": ""}]
        # HG_SEASON_FIT: 后台预取本页详情+分季
        _hg_sf_warm(self, result.get("list") or [], 12)
        return result

    def _diag_content(self):
        """诊断分类: 逐项探测, 卡片文字即真实状态 (电视上直接可读)"""
        cards = []
        sample_vid = ""
        # 1) 首页 SSR
        html = self._fetch(self.host, retry=1)
        code1 = getattr(self._stat_tls, "code", None)
        d1 = self._extract_router_data(html) if html else None
        sec = self._find_key(d1, "homeSections") if d1 else None
        cards.append(("1 首页SSR", "http=%s router=%s sections=%s" % (
            code1, "Y" if d1 else "N", len(sec or []))))
        # 2) 频道页三传输
        d2, diag2 = self._fetch_router("%s/category/real-drama" % self.host, prefer_bot=True)
        rows2 = (self._find_key(d2, "recommendList") or []) if d2 else []
        if rows2 and isinstance(rows2[0], dict):
            sample_vid = str(rows2[0].get("series_id") or "")
        cards.append(("2 频道页三传输", "%s => 数据条数=%d" % (" | ".join(diag2), len(rows2))))
        # 3) 榜单页 (旧兜底路径, 爬虫UA)
        try:
            rk = self._fetch_rank_list("human", 1)
            cards.append(("3 榜单页hot-real", "条数=%d" % len(rk)))
        except Exception as e:
            cards.append(("3 榜单页hot-real", "异常=%s" % type(e).__name__))
        # 4) 公开直链 360p (2026-10-24 起已是10秒预览片: 仅全片才值得走明文代理)
        pub_info = "无样例(频道页空)"
        if sample_vid:
            pub = "%s/video/public/%s/360p.mp4" % (self.host, sample_vid)
            try:
                total, _s, moov = _fetch_moov(pub)
                secs = _moov_duration(moov)
                if secs is not None and secs < _HG_PREVIEW_MAX_SECONDS:
                    pub_info = "预览片%.0fs(已弃用,走签名CENC)" % secs
                elif secs is not None:
                    pub_info = "全片%.0fs total=%s(可走明文代理)" % (secs, total)
                else:
                    pub_info = "时长解析失败 total=%s(按体积判定)" % total
            except Exception as e:
                pub_info = "不可用:%s(走签名流)" % str(e)[:40]
        cards.append(("4 公开直链360p", pub_info))
        # 5) CENC 签名API (六神, 每次探测用全新设备号)
        sig_info = "未测试"
        probe_vid = sample_vid or "7686715217652223038"
        try:
            _did, _iid = _fresh_devices()
            t0 = time.time()
            m = _video_model(probe_vid, {"device_id": _did, "install_id": _iid})
            n = len(_video_list_from_model(m) or [])
            sig_info = "OK %.1fs 清晰度线路=%d AES后端=%s" % (time.time() - t0, n, AES_BACKEND)
        except Exception as e:
            sig_info = "失败: %s (免费360直链不受影响, 锁定/高清不可用)" % str(e)[:50]
        cards.append(("5 CENC签名API", sig_info))
        # 6) 本地流服务 (CENC 线路的喂流服务)
        try:
            p = _start_stream_server()
            cards.append(("6 本地流服务", "port=%s" % p if p else "启动失败(CENC线路不可用, 公开直链不受影响)"))
        except Exception as e:
            cards.append(("6 本地流服务", "异常=%s" % e))
        out = []
        for i, (name, info) in enumerate(cards):
            out.append({"vod_id": "diag%d" % i, "vod_name": name,
                        "vod_pic": "", "vod_remarks": str(info)[:80],
                        "vod_content": str(info), "vod_tag": ""})
        return {"list": out, "page": 1, "pagecount": 1, "limit": 6, "total": len(out)}
    def detailContent(self, ids):
        result = {"list": []}
        _t_dc0 = time.time()
        _hg_user_mark()                    # ★ 用户路径: 永不让路(2026-11-19)
        _hg_det_enter()                    # ★ 用户在等详情: 预取队列全程停消费(2026-11-19)
        try:
            _HG_USER_TS[0] = _t_dc0        # 告诉后台预取: 用户在等结果, 让路
        except Exception:
            pass
        try:
            ids_list = ids if isinstance(ids, list) else [ids]
            series_id = str(ids_list[0] if ids_list else "").replace("hg-series-v1:", "")
            if not series_id:
                return result
            # ★ HG_SEASON_FIT: 命中列表页预取的详情+分季缓存 -> 跳过完整分季探测
            _sf_hit = _hg_detail_mem_get(series_id)
            # ★ 2026-11-18 首屏提速(真机埋点: CACHE=False 时点了正在预取的剧, 双方重复跑一遍
            #   3.2s 的 SSR+分季, 用户白等)。若该剧此刻正在后台预取, 就等它 ≤1.2s 拿现成的;
            #   预取没在跑(搜索进入/不在前6部)时零等待, 行为与原来一致。
            if not _sf_hit and _hg_sf_active(series_id):
                # ★ 2026-11-18 修正: 预取线程**刚开始**(<1.2s)时, 它自己还要 2~3s 才算完,
                #   在 1.2s 窗口里根本等不到 —— 真机实测这一等白付了 1.22s
                #   (`DETAIL CACHE=False at=1.22`)。只有已经跑了 1.2s 以上才值得等一会儿。
                try:
                    _age = time.time() - float(_HG_SF_ACTIVE.get(str(series_id)) or 0)
                except Exception:
                    _age = 99.0
                _ev = None
                try:
                    _ev = _HG_SF_EV.get(str(series_id))
                except Exception:
                    _ev = None
                if _ev is not None:
                    # 预取正在跑这一部: 等它这一轮(最多 _HG_SF_WAIT)拿现成结果,
                    # 比双方各拉 12 个详情页快, 也不重复消耗手机带宽。
                    try:
                        _ev.wait(timeout=_HG_SF_WAIT)
                    except Exception:
                        pass
                    _sf_hit = _hg_detail_mem_get(series_id)
                if not _sf_hit and _age >= 1.2:
                    _t_w0 = time.time()
                    while time.time() - _t_w0 < 1.0:
                        _sf_hit = _hg_detail_mem_get(series_id)
                        if _sf_hit or not _hg_sf_active(series_id):
                            break
                        time.sleep(0.05)
            _hg_sd("DETAIL sid=%s CACHE=%s at=%.2f" % (str(series_id)[-8:], bool(_sf_hit), time.time() - _t_dc0))
            # ★ 2026-11-11 主通道: App 签名 video_detail(0.15~0.19s, SSR 需 0.6~1.7s),
            #   集数与锁集都是服务端权威值。SSR 并发先起, 但只用来补「猜你喜欢」与
            #   简介兜底 —— 它失败/超时都不再影响详情, 详情不再依赖官网 SSR。
            _ssr_box = {}

            def _ssr_run():
                try:
                    _ssr_box["data"] = self._fetch_json(
                        "%s/detail?series_id=%s" % (self.host, series_id))
                except Exception:
                    _ssr_box["data"] = None

            _ssr_thr = None
            if _HG_DETAIL_SSR_RELATED:
                try:
                    _ssr_thr = threading.Thread(target=_ssr_run, name="hg-ssr-detail",
                                                daemon=True)
                    _ssr_thr.start()
                except Exception:
                    _ssr_thr = None
            # ★ 2026-11-18 首屏提速: 「标题带季号」的多季剧必须拿 SSR 的 season_info 才能
            #   分季(series_group_id 只有官网 SSR 带)。原来这一步排在 App 详情**之后串行**跑,
            #   真机埋点 `SD-OK at=0.27` -> `SSR at=0.99`, 白等 0.72s 才开始分季。
            #   这里与 App 详情**并发**先起一个 SSR 预热线程, 结果落 _hg_sd 的 5 分钟缓存;
            #   后面真正要用时直接命中, 首屏只等两条通道里慢的那一条。
            _ssr_early = None
            if not _sf_hit:
                try:
                    _ssr_early = threading.Thread(
                        target=lambda: self._hg_sd(series_id), name="hg-ssr-early", daemon=True)
                    _ssr_early.start()
                except Exception:
                    _ssr_early = None
            sd = {}
            if _sf_hit:
                sd = _sf_hit[0]          # 缓存命中: 直接用已算好的完整详情
            if not sd:
                try:
                    sd = _hg_api_video_detail(series_id) or {}
                except Exception:
                    sd = {}
            # 主通道失败 -> SSR 转为必需(等它出结果); 主通道成功 -> 只在开了相关推荐时
            # 短暂等它一下, 等不到也不要紧, 详情本身已经完整。
            if _ssr_thr is not None:
                try:
                    _ssr_thr.join(6.0 if not sd else _HG_DETAIL_SSR_WAIT)
                except Exception:
                    pass
            elif not sd:
                _ssr_run()          # 未起线程(默认)且主通道失败: 同步取 SSR 兜底
            data = _ssr_box.get("data")
            detail_page = ((data or {}).get("loaderData", {}) or {}).get("detail_page", {}) or {}
            if not sd:
                sd = detail_page.get("seriesDetail", {}) or {}
            if not sd:
                sd = self._find_key(data, "seriesDetail") or {}
            if not sd:
                # ★ 第三通道: 官网 /detail 无 seriesDetail -> App 短剧接口补详情
                try:
                    sd = self._hg_api_detail(series_id) or {}
                except Exception:
                    sd = {}
            if not sd:
                _hg_sd("DETAIL sid=%s NOSD at=%.2f" % (str(series_id)[-8:], time.time() - _t_dc0))
                return result
            _hg_sd("DETAIL sid=%s SD-OK at=%.2f src=%s gid=%s" % (
                str(series_id)[-8:], time.time() - _t_dc0,
                str(sd.get("source") or ""), bool(self._hg_group_id(sd))))
            # ★ 2026-11-18 首屏提速(实测有效, 别删): 分季的第一步是「按基名搜索结果页」,
            #   真机冷查询 1.0~1.3s, 而它**只依赖剧名**, 不依赖 SSR 的 series_group_id。
            #   这一步原来排在 SSR 校验之后串行执行, 白等; 这里与 SSR 并发先跑掉,
            #   等 _hg_seasons 真正要用时 `_hg_search_api_v2` 已是缓存命中(0.02s)。
            if not _sf_hit and self._hg_season_no(sd.get("series_name") or u"") > 0:
                def _sea_warm(_nm=sd.get("series_name") or u""):
                    try:
                        _b = self._hg_base_name(_nm)
                        if _b:
                            self._hg_candidates(_b)
                    except Exception:
                        pass
                try:
                    threading.Thread(target=_sea_warm, name="hg-sea-warm", daemon=True).start()
                except Exception:
                    pass
            # ★ 多季合并仍需要 series_group_id —— 只有官网 SSR 的 season_info 带它。
            #   所以只对「标题带季号」的多季剧按需补取一次 SSR(万妖图录传第十四季这种),
            #   单季剧/无季号剧完全不碰, 详情快路径(0.2s)不受影响。
            #   _hg_sd 自带 5 分钟缓存, 反复进同一部剧不会重复请求。
            if str(sd.get("source") or "") == "video_detail" and not self._hg_group_id(sd):
                try:
                    _season_no = self._hg_season_no(sd.get("series_name") or "")
                except Exception:
                    _season_no = 0
                if _season_no > 0:
                    # 与 App 详情并发起的 SSR 预热线程在这里收口: 它 0.72s 基本已跑完,
                    # join 只是保证缓存就绪; 等不到也不阻塞, 直接发自己的请求。
                    # ★ 2026-11-19: 原来在这里**同步**调 self._hg_sd(无超时),
                    #   真机冷态实测要 3.0~3.8s, 把详情页拉到 5.97s。
                    #   现在只等 1.5s, 且只读 SSR 预热线程已落下的缓存 ——
                    #   拿不到 gid 就用「标题主干+简介」宽松分季继续,
                    #   SSR 线程仍在后台跑, 落盘后下次进同一部剧自动升级严格校验。
                    if _ssr_early is not None:
                        try:
                            _ssr_early.join(max(0.2, 1.5 - (time.time() - _t_dc0)))
                        except Exception:
                            pass
                    _ssr_sd = {}
                    try:
                        _hit_ssr = _HG_SEASON_CACHE.get("sd:" + str(series_id))
                        if _hit_ssr:
                            _ssr_sd = _hit_ssr[1] or {}
                    except Exception:
                        _ssr_sd = {}
                    _hg_sd("DETAIL sid=%s SSR at=%.2f si=%s" % (
                        str(series_id)[-8:], time.time() - _t_dc0,
                        bool(isinstance(_ssr_sd, Mapping) and _ssr_sd.get("season_info"))))
                    if isinstance(_ssr_sd, Mapping) and _ssr_sd.get("season_info"):
                        sd = dict(sd)
                        sd["season_info"] = _ssr_sd["season_info"]
            if not sd.get("series_intro"):
                # ★ 简介兜底: 取 comment/list 热评(只在简介为空时启用)
                try:
                    _hg_cm = self._hg_api_intro(str(sd.get("series_id") or series_id))
                except Exception:
                    _hg_cm = ""
                if _hg_cm:
                    sd = dict(sd)
                    sd["series_intro"] = _hg_cm
            vid_list = sd.get("vid_list", []) or []
            # ★ 顺手在后台把设备身份注册好(约 0.5s, 不阻塞详情返回):
            #   playerContent 拿到身份是瞬时的, 首字节只剩签名+探 moov 的 ~1.5s。
            def _warm_device():
                try:
                    _ensure_registered_pair()
                except Exception:
                    pass
            try:
                threading.Thread(target=_warm_device, daemon=True).start()
            except Exception:
                pass
            actor_parts = []
            for cc in sd.get("celebrities", []) or []:
                nick = cc.get("nickname", "")
                sub = cc.get("sub_title", "")
                actor_parts.append("%s(%s)" % (nick, sub) if sub else nick)
            # 清晰度线路: 只有 1080p(App 签名通道 bytevc1/HEVC; 其余档位是 bytevc2 解不了)
            order = tuple(_q for _q, _n in _HG_QUALITY_LINES)
            q_name = dict((_q, n) for _q, n in _HG_QUALITY_LINES)
            # 记录集序链(与清晰度无关): 预缓存据此在 N+1 落盘后自动接 N+2, 连环观看也能秒切
            for _i, _v in enumerate(vid_list):
                if _i + 1 < len(vid_list):
                    _hg_chain_note(_v, vid_list[_i + 1])
            play_from, play_url = [], []
            token_sid = str(sd.get("series_id") or series_id or "").strip()
            # ★ 精确锁集(2026-11-11): video_detail 每集带 disable_play, 第一个 True 的
            #   集序就是本剧免费窗口起点。直接记进剧级窗口, playerContent 之后纯内存
            #   秒判, 不必再"点一次吃 403 才学到"。
            _locked_idx = sd.get("locked_index") or []
            _first_locked = min(_locked_idx) if _locked_idx else -1
            if _first_locked > 0 and str(sd.get("source") or "") == "video_detail":
                try:
                    _hg_note_series_window(token_sid, vid_list, _first_locked)
                except Exception:
                    pass
            elif _first_locked == 0:
                # 第 1 集就不可播: 整部剧锁定, 也用同一窗口表达(从第 1 集起)
                try:
                    _hg_note_series_window(token_sid, vid_list, 0)
                except Exception:
                    pass
            # ★ 弹幕映射：把本季每一集登记到剧集ID（供 /hg_dm 反查 series_id）
            try:
                _dm_series_load()
                for _one in (sd.get("vid_list") or []):
                    _dm_remember_series(str(_one), str(token_sid))
                _dm_series_save()
            except Exception:
                pass
            # ★ 2026-11-19 起播提速: 在**分季探测之前**就把签名引擎焐热。
            #   真机实证: 点播那一路 `FX sign=2.40 post=0.81` -> first_write 4.07s,
            #   而签名引擎第二次只要 0.5s —— 差额是 QuickJS 冷启动。
            #   原来焐签名的 _warm_play 排在详情页**末尾**(分季探测已耗 4.5s),
            #   用户拿到详情 2~3s 就点播, 预热根本来不及跑。这里提前到拿到
            #   vid_list 的那一刻, 用分季探测那几秒把冷启动账付掉。
            #   只焐 1 集、走 _video_model_cached 自带缓存/去重, 不会重复签名。
            # ★ 2026-11-19(用户要求): 首次进入预热**当季第 1 集**;
            #   有历史播放记录时**只预热历史那一集** ——
            #   壳按自己的「继续播放」记忆挑集(真机实测第 3/7 集),
            #   预热第 1 集一定扑空, 白付 0.5s 并抢带宽。
            # ★ 缓存命中时也要看一眼记录(下面逆缩进的那段不再受 _sf_hit 限制):
            #   从榜单点进来时详情常是预取命中(0.02s), 若仍包在
            #   `if not _sf_hit` 里, 「有记录就预热那一集」在主路径上等于没生效。
            #   没记录的首次进入仍跳过(缓存命中本身已够快)。
            _warm_hist = ""
            try:
                _warm_hist = _hg_last_ep_get(str(token_sid))
            except Exception:
                _warm_hist = ""
            if (not _sf_hit) or _warm_hist:
                try:
                    _hist_v = _warm_hist
                    if _hist_v:
                        _pv0 = [_hist_v]
                        _hg_sd("DETAIL WARM-EP src=history sid=%s vid=%s" % (
                            str(token_sid)[-8:], str(_hist_v)[-8:]))
                    else:
                        _pv0 = [str(x) for x in (sd.get("vid_list") or [])[:1] if str(x)]
                        if _pv0:
                            _hg_sd("DETAIL WARM-EP src=first sid=%s vid=%s" % (
                                str(token_sid)[-8:], str(_pv0[0])[-8:]))
                    if _pv0:
                        def _pre_sign(_vs=_pv0):
                            try:
                                _pr = _ensure_registered_pair() or {}
                                _pcfg = {"device_id": _pr.get("device_id") or "",
                                         "install_id": _pr.get("install_id") or ""}
                                # ★ 2026-11-19: 只焐第 1 集不够 —— 壳会按「继续播放」
                                #   记忆挑集(真机实测点的是第 3 集), 用户那一路仍要
                                #   现签名(2.19s)。改为预热第 1 集(实测预热 3 集会抢带宽
                                #   约 0.5s, 详情页 ~3.8s 窗口够跑完; 命中即 ~0.3s。
                                #   _stream_session 自带 in-flight 去重, 不会重复签名。
                                for _v in (_vs or []):
                                    try:
                                        _stream_session(_v, _pcfg, "1080")
                                    except Exception:
                                        pass
                            except Exception:
                                pass
                        threading.Thread(target=_pre_sign, name="hg-pre-sign",
                                         daemon=True).start()
                except Exception:
                    pass
            # ★ 显季分组：能探测到多季（同 group_id + 基名+季号）时，每季一条线路（固定 1080 超清）。
            #   任何探测/网络异常都退化为单季（原 5 档画质），保持线上版现有行为不变。
            seasons = [(0, sd)]
            _seasons_ok = True          # 缓存命中 -> 结果就是当初写进去的, 不动
            if _sf_hit:
                # 缓存命中: 分季结果直接用, 不再跑 9s 探测
                seasons = _sf_hit[1] or [(0, sd)]
            elif _HG_SEASON_ENABLED:
                _st = []
                try:
                    seasons = self._hg_seasons(token_sid, sd, status=_st)
                    _seasons_ok = bool(_st and _st[0])
                except Exception:
                    seasons = [(0, sd)]
                    _seasons_ok = False
                # ★ 2026-11-19 安全阀: 无 gid 的宽松分季一旦凑不出第 2 季
                #   (搜索接口临时空/限流/校验过严), 立刻退回「等 SSR 拿 gid 再探一次」。
                #   宁可慢回原样, 也绝不允许少线路 —— 线路完整性优先于首屏快。
                try:
                    _no_gate = self._hg_season_no(sd.get("series_name") or u"")
                except Exception:
                    _no_gate = 0
                if len(seasons) < 2 and _no_gate > 0 and not self._hg_group_id(sd):
                    try:
                        _ssr_g = self._hg_sd(token_sid)
                    except Exception:
                        _ssr_g = {}
                    if isinstance(_ssr_g, Mapping) and _ssr_g.get("season_info"):
                        sd = dict(sd)
                        sd["season_info"] = _ssr_g["season_info"]
                        try:
                            _HG_SEASON_CACHE.pop("season:" + str(token_sid), None)
                        except Exception:
                            pass
                        _st2 = []
                        try:
                            seasons = self._hg_seasons(token_sid, sd, status=_st2)
                            _seasons_ok = bool(_st2 and _st2[0])
                        except Exception:
                            seasons = [(0, sd)]
                            _seasons_ok = False
                        _hg_sd("DETAIL sid=%s SSR-FALLBACK n=%d at=%.2f" % (
                            str(token_sid)[-8:], len(seasons), time.time() - _t_dc0))
            _hg_sd("DETAIL sid=%s SEASONS n=%d at=%.2f hit=%s" % (
                str(series_id)[-8:], len(seasons), time.time() - _t_dc0, bool(_sf_hit)))
            # HG_SEASON_FIT: 算好后写回进程缓存(命中路径不再重写, 避免刷新时间戳)
            if not _sf_hit and len(seasons) >= 1:
                _hg_detail_mem_put(token_sid, sd, seasons, complete=_seasons_ok)
            # ★ 2026-11-18 起播提速: 详情页后台先把「取流冷账」付掉。
            #   真机埋点: 冷启动后头几路 SESSION_BUILD 要 7.6~11s, 后面同设备只要 0.7~1.2s
            #   —— 差额是 DNS+TLS+首次签名准备 + 首探 moov, 且此时壳正为每条线路各起一路。
            #   这里按线路顺序取前几季的第 1 集, 只**取 model**(不探 moov、不拉视频字节),
            #   用户看剧情介绍这几秒就把账付掉; 走同一把投机闸门, 不抢真实点播资源。
            def _warm_play(_vs=None):
                try:
                    _pair = _ensure_registered_pair() or {}
                    _cfg = {"device_id": _pair.get("device_id") or "",
                            "install_id": _pair.get("install_id") or ""}
                except Exception:
                    _cfg = {}
                for _v in (_vs or []):
                    try:
                        if not _HG_WARM_SEM.acquire(timeout=6.0):
                            return
                        try:
                            # ★ 2026-11-18 (PC 端 A/B 实测, 见附录二 #17):
                            #   预热从「只取 model」升级为「建完整会话(model+moov+CENC)」。
                            #   原先只取 model -> _serve 首请求仍要现建会话(签名+探moov),
                            #   真机实测首字节 0.5~1.9s, 这就是「起播要等几秒」的来源。
                            #   建完整会话后 _serve 直接命中缓存, 首字节降到 0.01~0.05s。
                            #   走 _stream_session 自带 in-flight 去重, 预热与真实点播
                            #   同时命中同一集时只建一次, 不会重复签名。
                            # ★ 2026-11-19 真机 A/B(指南附录二 #19): 预热降级为
                            #   「只取 model」。原为「建完整会话(model+探moov+CENC)」,
                            #   真机实测它会与用户点播那一路抢媒体 CDN 与 GIL, 还占着
                            #   建会话闸门。降级后只付「签名 + 播放接口」的冷账,
                            #   不拉 moov、不建采样表; 用户点的那一集 model 直接命中
                            #   缓存(build model t=0.00), 整路 build 0.21s。
                            _video_model_cached(_v, _cfg)
                        finally:
                            _HG_WARM_SEM.release()
                    except Exception:
                        pass
            # ★ 2026-11-18 修正3: 预热调用移到「选集生成之后」—— 原来用 sd.vid_list[0],
            #   与 vod_play_url 里壳真正会点的首集不是同一个 vid(SSR/App 两套 id 并存),
            #   真机 `FX vid=26867224` 与 `SESSION_BUILD vid=...38159640` 完全对不上,
            #   预热等于白做。现在从 play_url[0] 的第一条 token 里取 vid, 保证 100% 命中。
            # ★ 多季时把其它季的集也登记进弹幕映射(与参考版对齐, 跨季集也有弹幕)
            if len(seasons) > 1:
                try:
                    for _no, _d in seasons:
                        if _d is sd:
                            continue
                        for _one in (_d.get("vid_list") or []):
                            _dm_remember_series(str(_one), token_sid)
                    _dm_series_save()
                except Exception:
                    pass
            if len(seasons) > 1:
                # 多季：一季一条线路（画质固定超清 1080），线路名「第N季 超清」
                used = set()
                seq = sorted(seasons, key=lambda t: (t[0] if t[0] else 1))
                label_of = {}
                for _i, (_no, _d) in enumerate(seq, 1):
                    label_of[id(_d)] = "第%s季" % self._hg_cn(_no if _no else _i)
                # 当前点进来的那一季排第一，壳默认选中就是它，避免点第五季却落在第一季上
                def _is_self(_d):
                    if _d is sd:
                        return True
                    return str(_d.get("series_id") or "") == str(token_sid)
                ordered = [x for x in seq if _is_self(x[1])] + [x for x in seq if not _is_self(x[1])]
                for _no, _d in ordered:
                    _evids = [str(v) for v in (_d.get("vid_list") or []) if str(v).isdigit()]
                    if not _evids or tuple(_evids) in used:
                        continue
                    used.add(tuple(_evids))
                    _label = (label_of.get(id(_d), "红果") + " 超清")
                    if _label in play_from:
                        _label = _label + "2"
                    eps = "#".join(
                        "%d$%s1080:%s:%s" % (i + 1, EPISODE_PREFIX_2,
                                            str(_d.get("series_id") or ""), v)
                        for i, v in enumerate(_evids)
                    )
                    play_from.append(_label)
                    play_url.append(eps)
            else:
                # ★ App 签名通道对全部集数都可用(官网 play-info 的「每剧前 3 集」限制不适用),
                #   故不再标注「（需App）」、也不再后台探锁 —— 少一次无用请求, 选集全部可点。
                for q in order:
                    # token 形如 <集号>$hg-episode-v2:<q>:<剧集ID>:<vid>[:<下一集vid>]；末集不带下一集
                    # (v2 携带剧集ID —— 新 play-info 必须「剧集ID+分集ID」配套, 只给分集ID 会 403)
                    eps = []
                    for i, vid in enumerate(vid_list):
                        nxt = vid_list[i + 1] if i + 1 < len(vid_list) else ""
                        suffix = ":%s" % nxt if nxt else ""
                        label = str(i + 1)
                        eps.append("%s$%s%s:%s:%s%s" % (
                            label, EPISODE_PREFIX_2, q, token_sid, vid, suffix))
                    play_from.append(q_name.get(q, q))
                    play_url.append("#".join(eps))
            # ★ 备注: 集数用服务端权威值(episode_right_text 如「全80集」, 缺失时按
            #   真实分集数拼); 若已知锁集边界, 把边界也写进去 —— 用户点之前就知道。
            # ★ 2026-11-18 修正3: 用「壳真正会点的首集」预热取流通道。
            #   从 play_url[0] 的第一条 token 反解 vid: `<集号>$hg-episode-v2:<q>:<sid>:<vid>[:<next>]`
            #   —— 这样与壳随后调 playerContent 传的 id 完全一致, 预热必命中。
            try:
                # ★ 2026-11-19 真机实证(指南附录二 #19): 只焐第 1 集常常**不命中**。
                #   壳打开剧集会「继续播放」上次那一集(真机: 壳自动起播的是第 2 集,
                #   而第 1 集才是 play_url[0]), 于是预热白做, 用户看的那一路仍要
                #   现场签名(真机 sign 0.44s) + 拉 model(0.15s)。
                #   现在预热**前 3 集**(只取 model, 每次 ~0.1~0.3s), 大概率覆盖
                #   壳真正要起播的那一集, 首路 build 的 model 直接命中缓存(t=0.00)。
                # ★ 2026-11-19 真机 A/B 回退: 试过预热**前 3 集**, 实测没命中壳真正
                #   起播的那一集(壳按「继续播放」记忆挑集, 不一定在前 3 集里),
                #   反而多付一次签名把 CPU 抢高(用户那一路 sign 0.44s -> 0.81s)。
                #   改回只预热 play_url[0](单次签名最省)。
                _wlist = []
                if play_url:
                    for _tok in str(play_url[0]).split("#")[0].split()[:1]:
                        _pp = _tok.split("$")[-1].split(":")
                        if len(_pp) >= 4 and str(_pp[3]).isdigit():
                            _vid = str(_pp[3])
                            if _vid not in _wlist:
                                _wlist.append(_vid)
                if _wlist:
                    threading.Thread(target=_warm_play, kwargs={"_vs": _wlist},
                                     daemon=True).start()
            except Exception:
                pass
            _remarks = str(sd.get("episode_right_text") or "").strip()
            if not _remarks:
                _cnt = int(sd.get("episode_cnt") or len(vid_list) or 0)
                if _cnt > 0:
                    _remarks = "全%d集" % _cnt
            if _first_locked > 0 and str(sd.get("source") or "") == "video_detail":
                _hint = "第%d集起需App" % (_first_locked + 1)
                _remarks = ("%s · %s" % (_remarks, _hint)) if _remarks else _hint
            _tag_words = list(sd.get("tags", []) or [])
            _badge = str(sd.get("badge") or "").strip()
            if _badge and _badge not in _tag_words:
                _tag_words.insert(0, _badge)
            detail = {
                "vod_id": str(sd.get("series_id", "")),
                "vod_name": sd.get("series_name") or sd.get("series_title", ""),
                "vod_pic": _hg_pic(sd.get("series_cover", "")),
                "vod_content": sd.get("series_intro", ""),
                "vod_remarks": _remarks,
                "vod_year": "",
                "vod_area": "",
                "vod_actor": ", ".join(actor_parts),
                "vod_tag": " ".join(_tag_words),
                "vod_play_from": "$$$".join(play_from),
                "vod_play_url": "$$$".join(play_url),
            }
            related = [self._parse_video(v) for v in (detail_page.get("videoList", []) or [])[:10]]
            _hg_sd("DETAIL sid=%s RETURN lines=%d total=%.2f" % (
                str(series_id)[-8:], len(play_from), time.time() - _t_dc0))
            return {"list": [detail] + related}
        except Exception:
            _hg_sd("DETAIL sid=%s EXC at=%.2f %r" % (
                str(series_id)[-8:], time.time() - _t_dc0, str(sys.exc_info()[1])[:120]))
            return result
        finally:
            _hg_det_leave()                # ★ 详情返回(含异常)立即放行预取队列
    def searchContent(self, key, quick=False, pg=1):
        try:
            page = int(pg) if pg else 1
        except (TypeError, ValueError):
            page = 1
        result = {"list": [], "page": page, "pagecount": 1, "limit": "20", "total": 0}
        if page > 1:
            return result
        try:
            url = "%s/incent_resource/suggestion?app_id=8662&web_id=1234567890123456789&query=%s&count=20" % (
                self.host, urllib.parse.quote(key))
            data = json.loads(self._fetch(url) or "{}")
            # 先分流: 直接条目 vs 纯数字ID候选(需补详情)
            entries = []
            pend = []
            for sug in data.get("suggest_list", []) or []:
                vd = sug.get("video_data") or {}
                sid = str(vd.get("series_id") or "")
                name = vd.get("series_title") or sug.get("name") or ""
                cover = vd.get("series_cover") or ""
                intro = vd.get("series_intro") or ""
                remark = vd.get("episode_right_text") or ""
                kw = str(sug.get("keyword") or "")
                # 无 video_data 但 keyword 是纯数字(剧集ID): 拉详情补海报/简介
                if not vd and name and kw.isdigit() and len(kw) >= 10:
                    if not quick and len(pend) < 6:
                        pend.append({"kw": kw, "name": name, "cover": cover,
                                     "intro": intro, "remark": remark, "sd": None})
                    # quick 模式或候选已满: 丢弃 (与旧逻辑一致, 只是更快)
                    continue
                if not sid:
                    continue
                entries.append({"sid": sid, "name": name, "cover": cover,
                                "intro": intro, "remark": remark})
            # 并行补详情 (旧串行 6 次最坏 ~5s, 4 线程 ~1s; 带缓存: 重复搜索免请求)
            if pend:
                cache = getattr(self, "_detail_cache", None)
                if cache is None:
                    cache = self._detail_cache = {}
                now = time.time()
                for e in pend:  # 先吃缓存
                    hit = cache.get(e["kw"])
                    if hit and now - hit[0] < 1800:
                        e["sd"] = hit[1]
                todo = [e for e in pend if e["sd"] is None]
                if todo:
                    try:
                        from concurrent.futures import ThreadPoolExecutor
                    except ImportError:
                        ThreadPoolExecutor = None
                    if ThreadPoolExecutor is not None:
                        def _fetch_sd(e):
                            try:
                                d = self._fetch_json(
                                    "%s/detail?series_id=%s" % (self.host, e["kw"]))
                                return (((d or {}).get("loaderData", {}) or {})
                                        .get("detail_page", {}) or {}).get("seriesDetail") or {}
                            except Exception:
                                return {}
                        with ThreadPoolExecutor(max_workers=4) as ex:
                            for e, sd in zip(todo, ex.map(_fetch_sd, todo)):
                                e["sd"] = sd
                                if sd:
                                    cache[e["kw"]] = (time.time(), sd)
                        if len(cache) > 200:
                            cache.clear()
                    else:
                        for e in todo:  # 无线程库时退回串行
                            d = None
                            try:
                                d = self._fetch_json("%s/detail?series_id=%s" % (self.host, e["kw"]))
                            except Exception:
                                pass
                            e["sd"] = (((d or {}).get("loaderData", {}) or {})
                                       .get("detail_page", {}) or {}).get("seriesDetail") or {}
                            if e["sd"]:
                                cache[e["kw"]] = (time.time(), e["sd"])
            # 合并结果 (保持原始顺序, 统一去重; 只保留真实剧集ID,
            # 热搜词/聚合词一律丢弃, 避免点进去播不了的无关条目)
            items = []
            seen = set()
            for e in entries:
                sid = e["sid"]
                name, cover = e["name"], e["cover"]
                intro, remark = e["intro"], e["remark"]
                if sid in seen:
                    continue
                seen.add(sid)
                items.append({
                    "vod_id": sid,
                    "vod_name": name,
                    "vod_pic": _hg_pic(cover),
                    "vod_remarks": remark,
                    "vod_content": intro,
                    "vod_tag": "",
                })
            for e in pend:
                sd = e.get("sd") or {}
                if not sd:
                    continue
                sid = e["kw"]
                if sid in seen:
                    continue
                seen.add(sid)
                items.append({
                    "vod_id": sid,
                    "vod_name": sd.get("series_name") or sd.get("series_title") or e["name"],
                    "vod_pic": _hg_pic(sd.get("series_cover") or e["cover"]),
                    "vod_remarks": sd.get("episode_right_text") or e["remark"],
                    "vod_content": sd.get("series_intro") or e["intro"],
                    "vod_tag": "",
                })
            result["list"] = items
            result["total"] = len(items)
            # ★ 2026-11-18 对齐修复版: 搜索结果也后台预取分季, 从搜索点进多季剧秒开
            _hg_sf_warm(self, items, 12)
            return result
        except Exception:
            pass
        # 兜底: SSR 搜索页
        try:
            url = "%s/search?keyword=%s" % (self.host, urllib.parse.quote(key))
            data = self._fetch_json(url)
            search_page = (data or {}).get("loaderData", {}).get("search_page", {}) or {}
            videos = [self._parse_video(v) for v in search_page.get("searchList", []) or []]
            if videos:
                result["list"] = videos
                result["total"] = len(videos)
        except Exception:
            pass
        return result

    def _public_360_full(self, pub: str) -> bool:
        """公开 360p 直链是否为全片(而非约10秒预览片)。
        2026-10-24 实测: /video/public/{vid}/360p.mp4 已是10秒预览(8/8样本, mvhd=10s,
        换Referer/UA无效; 签名video_model的360p条目才是全片)。预览片直接播只剩10秒
        进度条、放完即被壳自动切下一集。预览/404(锁定集)/探测失败一律False走签名CENC。"""
        try:
            req = urllib.request.Request(
                pub, headers={"User-Agent": self.ua, "Referer": self.host,
                              "Range": "bytes=0-3"})
            rr = urllib.request.urlopen(req, timeout=self.timeout, context=self._ctx)
            try:
                rr.read(4)
            finally:
                rr.close()
        except Exception:
            return False  # 404=锁定/无公开版; 网络异常也保守走签名流
        try:
            total, _moov_start, moov = _fetch_moov(pub)
        except Exception:
            return False
        seconds = _moov_duration(moov)
        if seconds is not None:
            return seconds >= _HG_PREVIEW_MAX_SECONDS
        return (total or 0) >= _HG_PREVIEW_MIN_BYTES

    def playerContent(self, flag, id, vipFlags=None):
        _hg_user_mark()                    # ★ 用户路径: 永不让路(2026-11-19)
        _hg_sd("playerContent CALL flag=%r id=%r" % (str(flag)[:40], str(id)[:120]))
        try:
            _HG_USER_TS[0] = time.time()   # 同上: 用户要播了, 预取让路
        except Exception:
            pass
        """2026-10-31 播放链路换代(第三次):
        ★ 旧结论「fqnovel video_model 已被上游封杀」是误判 —— 真相是**设备未注册**:
          随机 18 位 device_id 调 multi_video_model 恒返回 {"code":0,"data":{}};
          先 POST log.snssdk.com/service/2/device_register 注册真实设备, 再用它签名,
          立刻返回真实 video_model(实测 24KB, 1080/720 档 + spade 密钥)。
        ★ App 通道没有官网 play-info 的「每剧仅前 3 集」限制, 因此**恢复为主通道**:
          签名取地址 -> CENC 单轨 MP4 -> 本地 127.0.0.1:{port}/hg.mp4 边解密边供流。
        ★ 官网 play-info(DASH 双轨合成)降为兜底: App 通道取址失败时由 _serve 内部回退。
        token: 集号$hg-episode-v2:<清晰度>:<剧集ID>:<分集ID>[:<下一集>]
        本方法只拼本地流地址(瞬时返回, 不联网); 会话在 _serve 首次请求时按需构建。"""
        result = {
            "parse": 0,
            "playUrl": "",
            "url": "",
            "header": json.dumps(
                {"User-Agent": MEDIA_UA, "Referer": "https://hongguoduanju.com/"},
                ensure_ascii=False),
        }
        try:
            token = str(id or "").split("#")[0]
            q, sid, vid, nxt = _split_episode_token(token)
            if not re.fullmatch(r"[0-9]{10,}", vid):
                mm = re.search(r"[0-9]{10,}", token)
                vid = mm.group(0) if mm else ""
            if not vid:
                result["msg"] = "缺少分集ID"
                return result
            # 线路名兜底 (旧壳只传线路名时); 现仅 1080p 一条线路, 其余档位是 bytevc2 解不了
            q = "1080"
            # ★ 2026-11-11: 「注定播不出」的集直接给原因, 别把 403 丢给播放器。
            #   上游 multi_video_model 已对所有客户端返回空 200, 网页 DASH 每剧又只放
            #   前 3 集 —— 第 4 集起两边都不通, 播放器连上本地代理只会显示
            #   "bad http status", 玩家会以为源坏了。这里用**纯内存状态**判定:
            #     无本地缓存 + 无模型缓存 + App 通道已熔断 + 该集确认被锁  -> 秒回原因。
            #   三者任一为"有", 说明还有可能出画面, 照常给地址(宁可试一次也别误伤)。
            try:
                _no_cache = not _hg_cache_file_complete(vid, q)
            except Exception:
                _no_cache = True
            try:
                _no_model = _hg_model_get(vid) is None
            except Exception:
                _no_model = True
            # 锁集判定: ① 剧级免费窗口(详情页后台探到) ② 集号超出免费窗口兜底。
            # ② 只在 App 通道**已熔断**时才用, 且是纯内存判断 —— 目的是让第一次点
            #   第 4 集就拿到中文原因, 而不是先吃一次 403。站点若放开免费集数,
            #   App 通道通常会同时恢复(那时 _hg_app_down() 为假), 不会误伤。
            _locked = False
            try:
                _locked = _hg_is_locked(vid, sid)
            except Exception:
                _locked = False
            if not _locked:
                try:
                    if not _hg_series_open(sid):
                        _head = str(id or "").split("$")[0].strip()
                        if _head.isdigit() and int(_head) > _HG_FREE_EPISODES:
                            _locked = True
                except Exception:
                    pass
            # ★ 2026-11-16 修正: 快路径增加「**该集实测撞过 403**」这一条。
            #   原条件只看 `_hg_app_down()`(全局熔断), 于是 App 通道一旦恢复出数
            #   (熔断解除), 官方锁源的集就失去预判 -> 播放器白等一次 403 才报错。
            #   现在只要**该集自己**实测被拒过, 就零请求秒回中文原因(与熔断无关)。
            _measured_locked = False
            try:
                _measured_locked = _hg_item_measured_locked(vid)
            except Exception:
                _measured_locked = False
            # 2026-11-18 移植修复：移除按集号预判锁源的快路径。
            # 旧逻辑在客户端就把第4集 return 掉（根本没请求服务端），把
            # 「六神全套签名被拒」误判成「官方锁源」，是真·第4集播不出的元凶之一。
            # 现改为不预判：照常起本地流服务，由实际取流结果决定能否播放。
            # _no_cache/_no_model/_measured_locked/_locked 仍计算，供 diag 参考。
            port = _start_stream_server()
            if not port:
                result["msg"] = "本地流服务启动失败"
                return result
            try:
                pair = _ensure_registered_pair()
                did, iid = pair["device_id"], pair["install_id"]
            except Exception:
                did = iid = ""
            # 异步预热会话: 播放器连上来时直接命中, 首字节不必等签名+探 moov(冷启动 1~2s)
            # ★ 2026-11-18 真机实测后**关掉逐线路投机预热**(不要再开):
            #   壳打开多季剧会对每条线路的第一集各调一次 playerContent, 于是 6~11 路
            #   `_warm` 一起排队建会话。冷启动第一条 video_model 要 2.0s, 用户真正点的那一集
            #   排在后面一起抢带宽 —— 实测首次起播 `SESSION_BUILD done t=3.13`(model 就占 2.14s)。
            #   冷账现在改由详情页 `_warm_play` 提前付掉(那几秒用户在看剧情介绍), 真正点播时
            #   连接已焐热, 同一条通道后续 FX 只要 0.16~0.35s。
            _HG_LINE_WARM = False
            def _warm(_vid=vid, _q=q, _did=did, _iid=iid):
                if not _HG_LINE_WARM:
                    return
                try:
                    if not _HG_WARM_SEM.acquire(timeout=8.0):
                        return
                    try:
                        _stream_session(_vid, {"device_id": _did, "install_id": _iid}, _q)
                    finally:
                        _HG_WARM_SEM.release()
                except Exception:
                    pass
            if _HG_LINE_WARM:
                try:
                    threading.Thread(target=_warm, daemon=True).start()
                except Exception:
                    pass
            _hg_sd("playerContent RETURN port=%s did=%r iid=%r" % (port, did, iid))
            next_qs = "&next=%s" % nxt if (nxt and nxt.isdigit()) else ""
            result["url"] = (
                "http://127.0.0.1:%d/hg.mp4?vid=%s&q=%s&sid=%s&did=%s&iid=%s%s"
                % (port, vid, q, sid, did, iid, next_qs)
            )
            # ★ 2026-12-13 修复「首集连接超时」：
            #   官方 py/红果短剧.py 的 playerContent 在**返回 URL 之前同步建好会话**，
            #   其注释实测首集 1.11s。本版原先靠详情页 _warm_play 预热，_HG_LINE_WARM=False
            #   时 playerContent 本身不预热；详情页预热一旦未命中（换集/详情命中磁盘缓存/
            #   App 通道刚恢复），首集只能等 _serve 现建会话。
            #   ★ 但**不能在这里直接建 session**：实测预建的 _StreamSession 放进缓存后，
            #   _serve 命中这份 session 首次读块会 502 media read failed（预建线程与
            #   _serve 并发触发同集预取/连接复用状态不一致）；而同一 session.url 直连上游
            #   是 206 正常的。故这里只**预热 model**（真正慢的一步，V5 签名 0.57s）：
            #   _serve 后续建会话时 model 命中缓存，只剩探 moov(约 0.17s) + 读首块，
            #   首字节从 7.2s 降到 0.3s 量级，且不引入坏会话。
            #   只预热用户真正点的这一集（不做逐线路投机，避免作者记录的 6~11 路抢带宽）。
            try:
                _pb_box = {}

                def _prebuild(_v=vid, _did=did, _iid=iid):
                    try:
                        _pb_box["m"] = _video_model_cached(
                            _v, {"device_id": _did, "install_id": _iid}, _burst=False)
                    except Exception as _pe:
                        _pb_box["e"] = str(_pe)[:80]

                _t_pb = threading.Thread(target=_prebuild, daemon=True)
                _t0 = time.time()
                _t_pb.start()
                _t_pb.join(4.0)
                _hg_sd("PLAYER_WARM model wait=%.2f ok=%s err=%s" % (
                    time.time() - _t0, "m" in _pb_box, _pb_box.get("e", "")))
            except Exception:
                pass
            try:
                result.update(self._danmaku_payload(port, vid))
            except Exception:
                pass
            return result
        except Exception:
            pass
            return result

    def _danmaku_payload(self, port, vid):
        """把本机弹幕地址挂进 playerContent，并顺手预热取数。"""
        if not _DM_ENABLED or not port:
            return {}
        sid = _dm_series_of(vid)
        if not sid:
            try:
                _dm_series_load()
                sid = _dm_series_of(vid)
            except Exception:
                sid = ""
        if not sid:
            return {}
        query = urlencode({
            "vid": vid,
            "sid": sid,
            "fmt": "xml",
        })
        url = "http://127.0.0.1:%d/hg_dm?%s" % (port, query)
        # 不在这里预取：短剧预载会提前替下一集调 playerContent，两集弹幕请求
        # 挤在一起最易撞 103001；由播放器真来取 /hg_dm 时再拉。
        _dm_push_local(url, vid)
        label = "红果弹幕"
        if _DM_IN_PLAYER == "url":
            return {"danmaku": url}
        if _DM_IN_PLAYER == "list":
            return {"danmaku": [{"name": label, "url": url}]}
        return {}

    # ==================== get 前缀别名 ====================

    def getHomeContent(self, filter=True):
        return self.homeContent(filter)

    def getHomeVideoContent(self):
        return self.homeVideoContent()

    def getCategoryContent(self, tid, pg=1, filter=1, extend=None):
        return self.categoryContent(tid, pg, filter, extend)

    def getDetailContent(self, array):
        return self.detailContent(array)

    def getSearchContent(self, key, quick=False, pg=1):
        return self.searchContent(key, quick, pg)

    def getPlayerContent(self, flag, id, vipFlags=None):
        return self.playerContent(flag, id, vipFlags)

    # ==================== 显季分组（移植自参考版，按线上版 v2 token 重写） ====================
    def _hg_num(self, t):
        t = str(t or "")
        if t.isdigit():
            return int(t)
        if t == u"十":
            return 10
        if t.startswith(u"十"):
            return 10 + (_HG_CN.index(t[1]) if len(t) > 1 and t[1] in _HG_CN else 0)
        if u"十" in t:
            a, _, b = t.partition(u"十")
            return _HG_CN.index(a) * 10 + (_HG_CN.index(b) if b and b in _HG_CN else 0)
        return _HG_CN.index(t) if t in _HG_CN else 0

    def _hg_cn(self, n):
        try:
            n = int(n)
        except Exception:
            return str(n)
        if n <= 10:
            return _HG_CN[n]
        if n < 20:
            return u"十" + _HG_CN[n % 10]
        if n < 100:
            return _HG_CN[n // 10] + u"十" + (_HG_CN[n % 10] if n % 10 else u"")
        return str(n)

    def _hg_season_no(self, name):
        m = _HG_SEASON_RE.search(name or "")
        if m:
            return self._hg_num(m.group(1))
        t = _HG_TAIL_RE.search(name or "")
        if t:
            n = self._hg_num(t.group(1))
            return n if 0 < n <= 99 else 0
        return 0

    def _hg_probe_kws(self, base, n, name):
        """缺失季的探测关键词(移植自「红果修复.py」)。

        主标题带季号的写法要按原样拼 —— 只搜基名(如「持械入宋」)搜不到
        「持械入宋：第四季」, 必须搜「持械入宋第四季」这种带序号的写法。
        """
        try:
            if self._hg_bare_style(name):
                return [base + str(n)]
        except Exception:
            pass
        return [base + u"第%s季" % self._hg_cn(n)]

    def _hg_bare_style(self, name):
        return not _HG_SEASON_RE.search(name or u"")

    def _hg_base_name(self, name):
        raw = (name or u"").strip()
        # ★ 2026-11-22 修复「第N季在中间、后面还带副标题」导致少线路:
        #   原标题形如「魏家逆子成首辅第十一季：半朝篇」, 旧写法只 sub 掉「第十一季」,
        #   留下「魏家逆子成首辅：半朝篇」当主干; 兄弟季的副标题各不相同
        #   (翰林篇/春袍篇/始计篇/兵势篇/姑苏篇/魏党篇/谋攻篇), 于是候选季在
        #   `_hg_base_name(nm) != base` 处全被判异剧剔除, 真机只剩 3 条线路。
        #   季号是主干的结束标志, 主干只取季号之前的部分; 无季号时维持旧逻辑。
        #   「持械入宋第九季」「烛九阴第九季」等季号在末尾的剧, 结果与旧版一致。
        _sm = _HG_SEASON_RE.search(raw)
        if _sm:
            b = raw[:_sm.start()].strip(u"：:·-—_ 　")
        else:
            b = _HG_SEASON_RE.sub(u"", raw).strip(u"：:·-—_ 　")
        if b == raw:
            b2 = _HG_TAIL_RE.sub(u"", raw).strip(u"：:·-—_ 　")
            if len(b2) >= 4 and b2 != raw:
                b = b2
        # ★ 2026-11-19 修正(真机实证: 榜单第 10 名「烛九阴第九季」没有「第N季 超清」
        #   多条线路): 原标题**明确带季号**(「第N季/第N部」)是强信号, 此时主干
        #   2~3 字也必须接受。原来一律要求 >= 4 字, 把中文最常见的一类 3 字剧名
        #   全部判空 —— 「烛九阴」「长夜行」「暗河传」「山河枕」「九重紫」的主干
        #   都成了 "", _hg_seasons 第一步就 `if not base: return [(0, sd)]`,
        #   详情页直接退化成单季(只有清晰度线路, 没有分季线路)。
        #   实测同一份榜单里, 4 字以上主干的「凡人百世书/持械入宋/大奉打更人」
        #   正常分季, 3 字主干的全部少线路。
        #   无季号时仍要求 >= 4 字, 避免 2 字短名把无关剧搜进来(误判风险高)。
        _min_len = 2 if _HG_SEASON_RE.search(raw) else 4
        if len(b) < _min_len:
            return u""
        return b

    def _hg_group_id(self, sd):
        si = sd.get("season_info") if isinstance(sd, dict) else None
        if isinstance(si, dict):
            g = si.get("series_group_id")
            if g:
                return str(g)
        return u""

    def _same_series(self, a, b):
        """同系列判定。

        ★ 2026-11-19: 官网 SSR 才带 series_group_id, 而冷态下补 SSR 要 3.0~3.8s
        (真机实测), 详情页整段 5.97s 里近一半耗在等 gid 上。gid 的作用只是
        「同组校验」, 于是这里给出降级路径:

          · 两边都有 gid  -> 严格比较 gid(原有行为, 最可靠)
          · 缺 gid        -> 退化为「标题主干相同 + 简介前缀相同」
            (同一系列的各季, 官方简介通常是同一段; 异名剧简介不同)

        有 gid 时行为与改动前完全一致; 无 gid 时才走兜底, 且结果只短缓存,
        等 SSR 落盘后下次进同一部剧会自动升级为严格校验。
        """
        try:
            ga, gb = self._hg_group_id(a), self._hg_group_id(b)
            if ga and gb:
                return ga == gb
            # ★ 2026-11-19 真机实证: 同一部剧**各季简介本来就不同**(每季剧情不同),
            #   用简介前缀比对会把兄弟季全判成异组 —— 真机日志里 `fetch got=10`
            #   之后仍然退化成单季并触发 SSR 回退。所以以「标题主干」为准:
            #   「凡人百世书第九季」与「凡人百世书第三季」主干都是「凡人百世书」。
            na = self._hg_base_name(str((a or {}).get("series_name") or ""))
            nb = self._hg_base_name(str((b or {}).get("series_name") or ""))
            if na and nb:
                return na == nb
            ia = str((a or {}).get("series_intro") or "").strip()
            ib = str((b or {}).get("series_intro") or "").strip()
            if len(ia) >= 20 and len(ib) >= 20:
                return ia[:40] == ib[:40]
            return False
        except Exception:
            return False

    def _hg_sd(self, sid):
        _hg_sf_yield_check()      # 预取线程: 用户在等就让路(用户线程无标记, 立即返回)
        key = "sd:" + str(sid)
        hit = _HG_SEASON_CACHE.get(key)
        if hit and time.time() - hit[0] < 300:
            return hit[1]
        data = self._fetch_json("%s/detail?series_id=%s" % (self.host, sid))
        sd = (((data or {}).get("loaderData", {}) or {}).get("detail_page", {}) or {}).get("seriesDetail") or {}
        if not sd:
            sd = {}
            _HG_SEASON_CACHE[key] = (time.time() - 240, sd)
            return sd
        _HG_SEASON_CACHE[key] = (time.time(), sd)
        return sd

    def _hg_candidates(self, kw):
        out = []
        seen = set()
        try:
            url = self.host + "/incent_resource/suggestion?app_id=8662&web_id=1234567890123456789&query=" + urllib.parse.quote(kw) + "&count=20"
            data = self._fetch_json(url)
        except Exception:
            return out
        for sug in (data.get("suggest_list") or []) if isinstance(data, dict) else []:
            vd = sug.get("video_data") or {}
            sid = str(vd.get("series_id") or "")
            if not sid.isdigit() or sid in seen:
                continue
            name = vd.get("series_title") or sug.get("name") or ""
            seen.add(sid)
            out.append((sid, str(name)))
            if len(out) >= 40:
                break
        return out

    def _hg_slim(self, sd):
        if not isinstance(sd, dict):
            return {}
        cele = [str(c.get("nickname") or "") for c in (sd.get("celebrities") or []) if isinstance(c, dict)]
        return {
            "series_id": str(sd.get("series_id") or ""),
            "series_name": str(sd.get("series_name") or ""),
            "series_cover": str(sd.get("series_cover") or ""),
            "series_intro": str(sd.get("series_intro") or ""),
            "episode_right_text": str(sd.get("episode_right_text") or ""),
            "episode_cnt": sd.get("episode_cnt") or 0,
            "tags": sd.get("tags") if isinstance(sd.get("tags"), list) else [],
            "celebrities": [{"nickname": n} for n in cele if n],
            "vid_list": [str(x) for x in (sd.get("vid_list") or [])],
            "season_info": sd.get("season_info") if isinstance(sd.get("season_info"), dict) else {},
        }

    def _hg_disk_path(self):
        try:
            d = _hg_cache_dir()
            if d:
                return os.path.join(d, "hg_seasons_cache.json")
        except Exception:
            pass
        return ""

    def _hg_disk_load(self):
        path = self._hg_disk_path()
        if not path:
            return {}
        try:
            with open(path, "r", encoding="utf-8") as f:
                d = json.load(f)
            return d if isinstance(d, dict) else {}
        except Exception:
            return {}

    def _hg_disk_save(self, all_data):
        path = self._hg_disk_path()
        if not path:
            return
        try:
            items = sorted(all_data.items(), key=lambda kv: kv[1].get("ts", 0), reverse=True)[:120]
            with open(path, "w", encoding="utf-8") as f:
                json.dump(dict(items), f, ensure_ascii=False)
        except Exception:
            pass

    def _hg_seasons(self, sid, sd, budget=9.0, status=None):
        """分季探测。status: 可选 list, 结束后 append 一个 bool ——
        本次探测是否**完整**(没超预算、没有待补任务、搜索结果里已知的季都收到了)。
        ★ 2026-11-19: 残缺结果原先照样写 900s 缓存, 真机导致「烛九阴第九季」
        被预取的 3s 预算探成 3~5 季并钉住, 用户点开没有「第N季 超清」多条线路。
        """
        ck = "season:" + str(sid)
        hit = _HG_SEASON_CACHE.get(ck)
        if hit and time.time() - hit[0] < 900:
            return hit[1]
        gid = self._hg_group_id(sd)
        if not gid:
            # ★ 2026-11-19: 缺 gid 不再直接判单季 —— 官网 SSR 才带 gid, 冷态要等 3s+,
            #   而视频详情本身已给出季号。只有当标题也**没有季号**时才确定是单季剧。
            try:
                _no0 = self._hg_season_no(sd.get("series_name") or u"")
            except Exception:
                _no0 = 0
            if _no0 <= 0:
                if status is not None:
                    status.append(True)     # 无季号 + 无 gid = 确实不分季
                return [(0, sd)]
        base = self._hg_base_name(sd.get("series_name") or u"")
        if not base:
            if status is not None:
                status.append(True)     # 剧名提不出主干 = 确实不分季
            return [(0, sd)]
        t_end = time.time() + budget
        _t_s0 = time.time()
        _nm0 = sd.get("series_name") or u""
        _bare = self._hg_bare_style(_nm0)
        known = {(self._hg_season_no(_nm0) or 1): str(sid)}
        extra = []
        try:
            for csid, nm in self._hg_candidates(base, deadline=t_end):
                n = self._hg_season_no(nm)
                if not n:
                    # 裸名(无季号)条目: 只有同基名的才当兄弟季候选, 无关剧不进 extra
                    # ★ 2026-11-22: 同组但用篇名代替季号的剧(如分宗篇=第二季),
                    #   按显式映射占坑, 后面仍要过 SSR 的 group_id 严格校验。
                    _alias = _HG_SEASON_ALIAS.get(str(csid))
                    if _alias:
                        known[_alias] = csid
                    elif self._hg_base_name(nm) == base:
                        extra.append(csid)
                    continue
                # 带季号条目: 异名剧的「第N季」一律不占坑 —— 搜索结果顺序不稳,
                # 「学霸修仙…第一季」这类异名剧会抢走「第一季」的坑, 错占的详情
                # 拉回来必被 gid 过滤剔掉, 真兄弟季却被永久挤丢 -> 线路缺季。
                if n in known or self._hg_base_name(nm) != base:
                    continue
                known[n] = csid
        except Exception:
            pass
        _hg_sd("SEA %s search=%.2f known=%d" % (
            str(sid)[-8:], time.time() - _t_s0, len(known)))
        found = {str(sid): sd}
        pending = {}
        probed = set()
        # ★ 2026-11-19: threading.local **不被并发子线程继承**。把调用者身份
        #   (用户路径 / 预取路径)显式捕获下来, 提交子线程时逐个写入 ——
        #   · 详情页主线程调进来: user=True  -> 子线程不让路(用户正在等这一页)
        #   · 后台预取线程调进来: on=True     -> 子线程照样让路
        #   原来 _sib_detail 硬编码 on=True, 详情页自己的分季子线程全部让路,
        #   9s 预算被 4s 让路窗口吃光 -> 多季剧退化成单季(真机: 少「第N季 超清」线路)。
        _par_user = _hg_user_flag()
        _par_on = bool(getattr(_HG_SF_TLS, "on", False))

        def _inherit():
            try:
                _HG_SF_TLS.user = _par_user
                _HG_SF_TLS.on = _par_on
            except Exception:
                pass

        def _sub_probe(kw, pages, dl):
            """探测子线程: 继承调用者身份后再跑搜索。"""
            _inherit()
            return self._hg_candidates(kw, pages, dl)

        def _sib_detail(_cid):
            """兄弟季详情: 走官网 SSR seriesDetail(带 series_group_id, 可校验同组)。

            ★ 2026-11-18 回滚记录(真机实测, 不要再试): 曾改为「先 App video_detail
              再回退 SSR」, 结果**两边都变差** —— ① 11 季并发各算一次六神签名, 真机
              `SEA fetch` 从 1.2s 涨到 **3.47s**(并发下单次签名 0.17~0.55s, GIL 串行);
              ② App 详情不带 series_group_id, 同名不同剧的季混进来, 真机出现
              「第一季 超清」「第一季 超清2」两条重复线路。「线路一条不少、也不多」
              优先, 详情页这条路保持 SSR 单通道。
            """
            # ★ 2026-11-19: 本函数跑在 ThreadPoolExecutor 的**子线程**里, 而
            #   threading.local 不被子线程继承 —— 这里显式补上预取标记, 让子
            #   线程的 SSR 抓取与 JSON 解析在用户点播期间主动让路。
            _inherit()          # ★ 继承调用者身份(用户路径不让路 / 预取路径让路)
            try:
                return self._hg_sd(_cid)
            except Exception:
                return {}
        # ★ 2026-11-11: 原来是 `with ThreadPoolExecutor(...)`, 退出 with 时会
        #   **等待所有未完成的任务**(shutdown(wait=True)) —— 即便上面的 while 已按
        #   budget 跳出, 详情页仍会被在途的搜索请求拖住(每个最多 2×8s), 实测 15s+。
        #   改成手动管理: 到点先 cancel 未开始的, 再 shutdown(wait=False) 不等待。
        # ★ 2026-11-19 真机起播提速(真机探针实证, 见 TVBox 指南附录二 #19):
        #   原 16 路 -> 11 季详情**全并发**, 但真机(低配 Android + Chaquopy)
        #   上并发抢 GIL 反而更慢: 实测 `SEA fetch` 16 路 **9.00s** / 4 路 **5.70s**,
        #   连带详情页 `RETURN total` 2.40s -> **0.09s**(预取已命中)。
        #   注意这是**分季探测**的并发上限, 与取流建会话的闸门是两回事。
        ex = concurrent.futures.ThreadPoolExecutor(max_workers=8)
        try:
            for cid in list(known.values()) + extra[:1]:
                if cid != str(sid) and cid not in found and cid not in pending:
                    pending[ex.submit(_sib_detail, cid)] = ("detail", cid)
            # ★ 2026-11-18 首屏提速: 首轮「补漏季」探测**立刻发**, 与季详情并发跑。
            #   原逻辑要等第一批详情返回后才在 while 里发探测, 而探测词是冷查询
            #   (真机实测 1.0~1.3s/页), 串在详情后面等于把黑屏拉长一倍:
            #   实测「凡人百世书第九季」分季段 3.86s 里, 有近 2s 就是这段串行等待。
            if (time.time() < t_end
                    and (len(known) >= 2 or self._hg_season_no(_nm0) > 0)):
                _mx0 = max(known) if known else 1
                for _n0 in [x for x in range(1, _mx0 + 2) if x not in known and x not in probed][:4]:
                    probed.add(_n0)
                    _kw0 = base + (str(_n0) if _bare else (u"第%s季" % self._hg_cn(_n0)))
                    pending[ex.submit(_sub_probe, _kw0, 2, t_end)] = ("probe", _n0)
            # ★ 2026-11-19 真机实证(见 TVBox 指南附录二 #19):
            #   预取线程专属: 用户一旦发起真实请求(detailContent/playerContent/
            #   建会话都会更新 _HG_USER_TS), 就**提前收尾** —— 已经在飞的那几路
            #   继续跑完(没法中断), 但不再补发新的探测, 也不再进收尾补漏。
            #   真机日志: 用户 15:21:49 点播, 预取 `SEA fetch=9.04` 一直跑到
            #   15:21:52, 用户的建会话被拖成 3.87s(空闲时只要 0.50s)。
            _prefetch = bool(getattr(_HG_SF_TLS, "on", False))
            while pending and time.time() < t_end:
                if _prefetch:
                    try:
                        # 用户 3s 内有真实请求 -> 预取收手
                        # ★ 2026-11-19: 用户在等详情时**立即收尾**(不再补发探测),
                        #   在飞的几路跑完即止 —— 详情页要的是整块 CPU/GIL。
                        if (_hg_det_waiting()
                                or time.time() - float(_HG_USER_TS[0]) < 3.0):
                            break
                    except Exception:
                        pass
                done = None
                try:
                    done, _ = concurrent.futures.wait(list(pending), timeout=0.1,
                                                      return_when=concurrent.futures.FIRST_COMPLETED)
                except Exception:
                    break
                for f in done:
                    kind, key = pending.pop(f)
                    try:
                        val = f.result(timeout=0.1)
                    except Exception:
                        val = None
                    if kind == "detail":
                        if val:
                            found[key] = val
                            # ★ 2026-11-18 移植自「红果修复.py」(PC 端 A/B 实测, 见附录二 #17):
                            #   同名诱饵(标题像第 N 季但其实是别的剧)抓进来了, 就释放这一季
                            #   的名额, 让下面的缺口探测重新去找真身。
                            #   不做这一步的实测后果: 裸写别名剧(如「持械入宋第四季」)会占住
                            #   第 4 季的坑位, 真身「持械入宋：第四季」永远进不来
                            #   -> 详情页少一条线路(实测 base 10 季 / 补后 11 季)。
                            if str(key) != str(sid) and not self._same_series(sd, val):
                                for _k, _v in list(known.items()):
                                    if str(_v) == str(key):
                                        known.pop(_k, None)
                    else:
                        for csid, nm in (val or [])[:4]:
                            if self._hg_season_no(nm) == key and csid not in found and csid not in known.values():
                                known[key] = csid
                                pending[ex.submit(_sib_detail, csid)] = ("detail", csid)
                                break
                if (len(probed) < 3 and time.time() < t_end
                        and (len(known) >= 2 or self._hg_season_no(_nm0) > 0)):
                    mx = max(known) if known else 1
                    for n in [x for x in range(1, mx + 2) if x not in known and x not in probed][:4]:
                        probed.add(n)
                        _kw = base + (str(n) if _bare else (u"第%s季" % self._hg_cn(n)))
                        # 探测词翻 2 页(必须): 只翻 1 页实测会漏季(「第五季」掉出首页 ->
                        # 线路少一条), 显季完整性优先于省这一次往返
                        pending[ex.submit(_sub_probe, _kw, 2, t_end)] = ("probe", n)
        finally:
            for _f in list(pending):
                try:
                    _f.cancel()
                except Exception:
                    pass
            try:
                ex.shutdown(wait=False, cancel_futures=True)
            except TypeError:      # Python < 3.9 不支持 cancel_futures
                ex.shutdown(wait=False)
        _hg_sd("SEA %s fetch=%.2f got=%d probed=%d" % (
            str(sid)[-8:], time.time() - _t_s0, len(found), len(probed)))
        # ★ 2026-11-19 真机实证(见 TVBox 指南附录二 #19):
        #   预取线程在用户点播时**不做收尾补漏** —— 那段最耗时(定向搜索+详情),
        #   而用户的请求正在等。预取下一轮再来补也一样。
        _prefetch2 = bool(getattr(_HG_SF_TLS, "on", False))
        try:
            if _prefetch2 and time.time() - float(_HG_USER_TS[0]) < 3.0:
                _prefetch2 = True   # 用户在等 -> 跳过补漏
            else:
                _prefetch2 = False
        except Exception:
            _prefetch2 = False
        if _prefetch2:
            found = dict(found)
        # ★ 2026-11-18 移植自「红果修复.py」: 收尾补漏。诱饵被剔除后总会留下空洞,
        #   按 gid 严格过滤算出真实已收季号, 对缺的季号再定向探一次(最多 2 个)。
        #   探测词用 _hg_probe_kws(主标题带季号的写法要按原样拼, 只搜基名搜不到)。
        _have = set()
        for _x, _d in found.items():
            if _d and (str(_x) == str(sid) or self._same_series(sd, _d)):
                _have.add(_HG_SEASON_ALIAS.get(
                    str(_x), self._hg_season_no(_d.get(u"series_name") or u"")))
        _mx = max(_have) if _have else 1
        _need = [x for x in range(1, _mx + 1) if x not in _have][:2]
        if _need and not _prefetch2:
            _cand = {}
            try:
                _kwjobs = []
                for _n in _need:
                    for kw in self._hg_probe_kws(base, _n, _nm0):
                        _kwjobs.append((kw, _n))
                if _kwjobs:
                    with concurrent.futures.ThreadPoolExecutor(max_workers=max(1, len(_kwjobs))) as _ex:
                        _fs = {_ex.submit(_sub_probe, kw, 1, time.time() + 3): _n
                               for kw, _n in _kwjobs}
                        for _f in list(_fs):
                            try:
                                _cand.setdefault(_fs[_f], []).extend(_f.result(timeout=4) or [])
                            except Exception:
                                _cand.setdefault(_fs[_f], [])
            except Exception:
                _cand = {}
            _jobs = []
            for _n, _cl in _cand.items():
                for _cid, _nm in (_cl or [])[:3]:
                    if self._hg_season_no(_nm) == _n and _cid not in found:
                        _jobs.append((_n, _cid))
            if _jobs:
                try:
                    with concurrent.futures.ThreadPoolExecutor(max_workers=min(4, len(_jobs))) as _ex:
                        _fs2 = {_ex.submit(_sib_detail, _cid): _n for _n, _cid in _jobs}
                        _got = set()
                        for _f in list(_fs2):
                            _n = _fs2[_f]
                            if _n in _got:
                                continue
                            try:
                                _d = _f.result(timeout=5)
                            except Exception:
                                continue
                            if _d and self._same_series(sd, _d):
                                found[str(_d.get("series_id") or "")] = _d
                                _got.add(_n)
                except Exception:
                    pass
        # ★ 2026-11-19: 完整性判定 —— 只有「没有待完成任务 + 没超预算 +
        #   没有待补缺口 + 搜索找到的已知季全部收到」才算完整。
        #   预取预算收窄时很容易在这里判残, 残缺就不许钉长缓存。
        try:
            _complete = bool((not pending)
                             and (time.time() < t_end)
                             and (not _need)
                             and all(str(_c) in found for _c in known.values()))
        except Exception:
            _complete = False
        seasons = []
        for x, d in found.items():
            if not d:
                continue
            # ★ 兄弟季详情统一走 SSR, 一定带 series_group_id —— 严格校验同组:
            #   同名不同剧(「持械入宋」/「持械入宋：第二季」)混进来会多出一条重复线路。
            if x != str(sid) and not self._same_series(sd, d):
                continue
            seasons.append((_HG_SEASON_ALIAS.get(
                str(x), self._hg_season_no(d.get("series_name") or u"")), d))
        def _vset(d):
            return set(str(v) for v in (d.get("vid_list") or []))
        _self_v = _vset(sd)
        _uniq = []
        for no, d in seasons:
            v = _vset(d)
            if not v:
                continue
            _is_self = (d is sd) or (str(d.get("series_id") or u"") == str(sid))
            dup = False
            if not _is_self and _self_v:
                small = min(len(v), len(_self_v))
                if small and len(v & _self_v) >= max(1, int(small * 0.5)):
                    dup = True
            if not dup:
                for _n2, _d2 in _uniq:
                    v2 = _vset(_d2)
                    small = min(len(v), len(v2)) if v2 else 0
                    if small and len(v & v2) >= max(1, int(small * 0.5)):
                        dup = True
                        break
            if not dup:
                _uniq.append((no, d))
        seasons = _uniq
        if len(seasons) < 2:
            # 凑不出第二部同组剧就保持单线路原样, 绝不凭空造季; 但探测失败的结果只
            # 短缓存 60s(与 _hg_sd 失败短缓存同技巧), 不把「假单季」钉死 15 分钟。
            _HG_SEASON_CACHE[ck] = (time.time() - 840, [(0, sd)])
            if status is not None:
                status.append(_complete)
            return [(0, sd)]
        seasons.sort(key=lambda t: (t[0] if t[0] else 1))
        if not any((d is sd) or (str(d.get("series_id") or u"") == str(sid)) for _n, d in seasons):
            seasons.insert(0, (0, sd))
        if _complete:
            _HG_SEASON_CACHE[ck] = (time.time(), seasons)
        else:
            # ★ 残缺: 只缓存 60s。用户路径(9s 预算)随后能重探出完整季,
            #   不会被预取的短预算结果钉死 15 分钟。
            _HG_SEASON_CACHE[ck] = (time.time() - 840, seasons)
        if status is not None:
            status.append(_complete)
        return seasons

# ============================================================================
# ============================================================================
# 弹幕 + 显季分组 移植模块（复制自参考版；弹幕签名直接走 _PureAES128，不改动本源全局 AES_BACKEND）
# ============================================================================
_DM_ENABLED = True          # 总开关：关掉则 playerContent 不再挂弹幕
_DM_HOSTS = ("api5-normal-sinfonlinea.fqnovel.com", "api5-normal-lq.fqnovel.com")
_DM_HOST = _DM_HOSTS[0]          # 兼容旧引用
_DM_MIN_GAP = 0.28               # 两次弹幕请求最小间隔，削峰防 103001 限流
_DM_POST_LOCK = threading.Lock()
_DM_POST_LAST = [0.0]
_DM_RETRY_DELAY = 6.0            # 撞上限流后隔多久补一次
# argus / ladon 的真实签名参数(与弹幕、取流两条通道共用同一口径)
_DM_SIGN_AID = 8662             # 红果短剧在番茄侧的 App ID
_DM_SIGN_LICENSE = 1611921764   # argus/ladon 的 license_id
_DM_WINDOW_MS = 30000       # 每个取数窗口（毫秒）
_DM_MAX_WINDOWS = 20        # 最多取 20 个窗口（约 10 分钟，覆盖短剧整集）
_DM_TTL = 1800              # 弹幕缓存有效期（秒）
_DM_WAIT = 18               # 弹幕路由最多等取数完成多少秒
_DM_IN_PLAYER = "list"      # playerContent 里 danmaku 字段形态: list / url / off
_DM_PUSH_LOCAL = True       # 额外用壳的 127.0.0.1:9978/action 推一次（老壳兜底）
_DM_SID_MAP: dict[str, str] = {}
_DM_CACHE: dict[str, dict[str, Any]] = {}
_DM_EVENTS: dict[str, threading.Event] = {}
_DM_LOCKS = threading.Lock()
_DM_PUSHED: set[str] = set()
_DM_HIT: dict[str, float] = {}
_DM_LAST_ERR = ""

_DM_AES_KEY = bytes.fromhex("d31e3718288a1027baab59f146a09a9c")
_DM_AES_IV = bytes.fromhex("ea180a0336ed352fcd24e4d50018ae54")
_DM_SIMON_KEY = bytes.fromhex("fc78e0a9657a0c748ce51559903ccf03510e51d3cff232d71343e88a321c5304")
_DM_M551 = bytes.fromhex("f2f7fcfff2f7fcff")
_DM_TAIL551 = bytes.fromhex("eafb2cfe8568519154")
_DM_PREFIX551 = bytes.fromhex("f281")

_DM_U32 = 0xFFFFFFFF


# ---------------------------- SM3 ----------------------------
_DM_SM3_IV = (0x7380166F, 0x4914B2B9, 0x172442D7, 0xDA8A0600,
              0xA96F30BC, 0x163138AA, 0xE38DEE4D, 0xB0FB0E4E)


def _dm_rotl32(a: int, k: int) -> int:
    k &= 31
    if not k:
        return a & _DM_U32
    return ((a << k) | (a >> (32 - k))) & _DM_U32


def _dm_sm3_cf(v: list, bl: bytes, off: int) -> list:
    w = [((bl[off + i * 4] << 24) | (bl[off + i * 4 + 1] << 16) |
          (bl[off + i * 4 + 2] << 8) | bl[off + i * 4 + 3]) & _DM_U32 for i in range(16)]
    for j in range(16, 68):
        xj = (w[j - 16] ^ w[j - 9] ^ _dm_rotl32(w[j - 3], 15)) & _DM_U32
        w.append((xj ^ _dm_rotl32(xj, 15) ^ _dm_rotl32(xj, 23) ^
                  _dm_rotl32(w[j - 13], 7) ^ w[j - 6]) & _DM_U32)
    w1 = [(w[j] ^ w[j + 4]) & _DM_U32 for j in range(64)]
    a, b, c, d, e, f, g, h = v
    for j in range(64):
        t = 0x79CC4519 if j < 16 else 0x7A879D8A
        ss1 = _dm_rotl32((_dm_rotl32(a, 12) + e + _dm_rotl32(t, j % 32)) & _DM_U32, 7)
        ss2 = ss1 ^ _dm_rotl32(a, 12)
        if j < 16:
            ff = a ^ b ^ c
            gg = e ^ f ^ g
        else:
            ff = (a & b) | (a & c) | (b & c)
            gg = (e & f) | (~e & g)
        tt1 = (ff + d + ss2 + w1[j]) & _DM_U32
        tt2 = (gg + h + ss1 + w[j]) & _DM_U32
        d, c, b, a = c, _dm_rotl32(b, 9), a, tt1
        h, g, f, e = g, _dm_rotl32(f, 19), e, (tt2 ^ _dm_rotl32(tt2, 9) ^ _dm_rotl32(tt2, 17)) & _DM_U32
    return [(a ^ v[0]) & _DM_U32, (b ^ v[1]) & _DM_U32, (c ^ v[2]) & _DM_U32, (d ^ v[3]) & _DM_U32,
            (e ^ v[4]) & _DM_U32, (f ^ v[5]) & _DM_U32, (g ^ v[6]) & _DM_U32, (h ^ v[7]) & _DM_U32]


def _dm_sm3(data: bytes) -> bytes:
    orig = len(data)
    msg = bytearray(data)
    msg.append(0x80)
    reserve = (orig % 64) + 1
    end = 56
    if end < reserve:
        end += 64
    msg.extend(b"\0" * (end - reserve))
    msg.extend(struct.pack(">Q", orig * 8))
    v = list(_DM_SM3_IV)
    for i in range(len(msg) // 64):
        v = _dm_sm3_cf(v, msg, i * 64)
    return b"".join(struct.pack(">I", x) for x in v)


def _dm_sm3_prefix6(data: bytes) -> bytes:
    return _dm_sm3(data)[:6]


# -------------------- 64 位字运算（(hi, lo) 双 32 位） --------------------
def _dm_u64le(b: bytes, off: int) -> tuple:
    lo = (b[off] | b[off + 1] << 8 | b[off + 2] << 16 | b[off + 3] << 24) & _DM_U32
    hi = (b[off + 4] | b[off + 5] << 8 | b[off + 6] << 16 | b[off + 7] << 24) & _DM_U32
    return (hi, lo)


def _dm_u64le_write(v: tuple, out: bytearray) -> None:
    for j in range(8):
        out.append(((v[1] >> (8 * j)) if j < 4 else (v[0] >> (8 * (j - 4)))) & 0xFF)


def _dm_x64(a: tuple, b: tuple) -> tuple:
    return (a[0] ^ b[0], a[1] ^ b[1])


def _dm_add64(a: tuple, b: tuple) -> tuple:
    lo = a[1] + b[1]
    hi = a[0] + b[0] + (1 if lo > _DM_U32 else 0)
    return (hi & _DM_U32, lo & _DM_U32)


def _dm_not64(a: tuple) -> tuple:
    return ((~a[0]) & _DM_U32, (~a[1]) & _DM_U32)


def _dm_rotl64(a: tuple, n: int) -> tuple:
    n = ((n % 64) + 64) % 64
    if n == 0:
        return (a[0], a[1])
    if n == 32:
        return (a[1], a[0])
    if n < 32:
        hi = ((a[0] << n) | (a[1] >> (32 - n))) & _DM_U32
        lo = ((a[1] << n) | (a[0] >> (32 - n))) & _DM_U32
    else:
        m = n - 32
        hi = ((a[1] << m) | (a[0] >> (32 - m))) & _DM_U32
        lo = ((a[0] << m) | (a[1] >> (32 - m))) & _DM_U32
    return (hi, lo)


def _dm_rotr64(a: tuple, n: int) -> tuple:
    return _dm_rotl64(a, (64 - (n % 64)) % 64)


_DM_SZ_HI = 0x3DC94C3A
_DM_SZ_LO = 0x046D678B


def _dm_simon_zbit(k: int) -> int:
    return (_DM_SZ_LO >> k) & 1 if k < 32 else (_DM_SZ_HI >> (k - 32)) & 1


def _dm_simon_expand(k: list) -> list:
    key = list(k)
    for i in range(4, 72):
        tmp = _dm_rotr64(key[i - 1], 3)
        tmp = _dm_x64(tmp, key[i - 3])
        tmp = _dm_x64(tmp, _dm_rotr64(tmp, 1))
        key.append(_dm_x64(_dm_x64(_dm_not64(key[i - 4]), tmp),
                           (0, (_dm_simon_zbit((i - 4) % 62) ^ 3) & _DM_U32)))
    return key


def _dm_simon_encrypt(pt: tuple, key: list) -> tuple:
    x, x1 = pt[0], pt[1]
    for i in range(72):
        t = x1
        r1 = _dm_rotl64(x1, 1)
        r8 = _dm_rotl64(x1, 8)
        f = (r1[0] & r8[0], r1[1] & r8[1])
        x1 = _dm_x64(_dm_x64(x, f), _dm_x64(_dm_rotl64(x1, 2), key[i]))
        x = t
    return (x, x1)


# ---------------------------- AES-CBC（无填充） ----------------------------
# 弹幕签名仅用 AES-CBC 加密, 标准算法输出与 cryptography/pycryptodome 逐字节一致,
# 故直接走纯 Python _PureAES128, 不引用全局 AES_BACKEND(避免覆盖本源视频解密的后端自动检测)。
def _dm_aes_cbc_encrypt(key: bytes, iv: bytes, data: bytes) -> bytes:
    if not data:
        return b""
    if len(data) % 16:
        data = data[:len(data) - (len(data) % 16)]
    aes = _PureAES128(key)
    prev = iv[:16].ljust(16, b"\0")
    out = bytearray()
    for i in range(0, len(data), 16):
        block = bytes(a ^ b for a, b in zip(data[i:i + 16], prev))
        enc = aes.encrypt_block(block)
        out.extend(enc)
        prev = enc
    return bytes(out)


def _dm_pkcs7(data: bytes) -> bytes:
    n = 16 - (len(data) % 16)
    return data + bytes([n]) * n


# ---------------------------- protobuf 写入 ----------------------------
class _DmPbuf:
    """最小的 protobuf 编码器：字段顺序即写入顺序（与 JS 版 Pbuf 一致）。"""

    def __init__(self) -> None:
        self._fields: list = []
        self._blobs: list = []

    def v(self, idx: int, val: int) -> "_DmPbuf":
        self._fields.append((idx, 0, int(val), 0))
        return self

    def _blob(self, idx: int, data: bytes) -> "_DmPbuf":
        self._blobs.append(data)
        self._fields.append((idx, 2, 0, len(self._blobs) - 1))
        return self

    def s(self, idx: int, text: Any) -> "_DmPbuf":
        return self._blob(idx, str(text).encode("utf-8"))

    def raw(self, idx: int, data: bytes) -> "_DmPbuf":
        return self._blob(idx, data)

    def pb(self, idx: int, sub: "_DmPbuf") -> "_DmPbuf":
        return self._blob(idx, sub.to_buf())

    def to_buf(self) -> bytes:
        out = bytearray()
        for idx, kind, val, ref in self._fields:
            _dm_varint(out, idx * 8 + (kind & 7))
            if kind == 0:
                _dm_varint(out, val)
            else:
                blob = self._blobs[ref]
                _dm_varint(out, len(blob))
                out.extend(blob)
        return bytes(out)


def _dm_varint(out: bytearray, value: int) -> None:
    value &= 0xFFFFFFFFFFFFFFFF
    while value >= 128:
        out.append((value % 128) | 128)
        value //= 128
    out.append(value % 128)


# ---------------------------- argus / ladon ----------------------------
def _dm_simon_padded(pb: bytes) -> bytes:
    key = _dm_simon_expand([_dm_u64le(_DM_SIMON_KEY, 0), _dm_u64le(_DM_SIMON_KEY, 8),
                            _dm_u64le(_DM_SIMON_KEY, 16), _dm_u64le(_DM_SIMON_KEY, 24)])
    out = bytearray()
    for i in range(len(pb) // 16):
        off = i * 16
        ct = _dm_simon_encrypt((_dm_u64le(pb, off), _dm_u64le(pb, off + 8)), key)
        _dm_u64le_write(ct[0], out)
        _dm_u64le_write(ct[1], out)
    return bytes(out)


def _dm_argus_encrypt(bean: "_DmPbuf") -> str:
    pb = _dm_pkcs7(bean.to_buf())
    un = _DM_M551 + _dm_simon_padded(pb) + _DM_TAIL551
    buf = bytearray(un[:8])
    for i in range(8, len(un)):
        buf.append((un[i] ^ _DM_M551[i % 8]) & 0xFF)
    buf.reverse()
    body = _dm_pkcs7(bytes(buf) + b"ao")
    return base64.b64encode(_DM_PREFIX551 + _dm_aes_cbc_encrypt(_DM_AES_KEY, _DM_AES_IV, body)).decode()


def _dm_query_param(query: str, name: str) -> str:
    text = str(query or "")
    if text.startswith("?"):
        text = text[1:]
    if "#" in text:
        text = text.split("#", 1)[0]
    for part in text.split("&"):
        if not part:
            continue
        key = part.split("=")
        if key[0] == name:
            return "=".join(key[1:]) if len(key) > 1 else ""
    return ""


def _dm_argus_sign(query: str, stub_hex: str, ts: int, aid: int, license_id: int,
                   device_id: str, install_id: str = "", rand_field: int = 0) -> str:
    if not rand_field:
        rand_field = random.randint(1, 2147483647)
    body_hash = _dm_sm3_prefix6(bytes.fromhex(stub_hex)) if stub_hex else _dm_sm3_prefix6(b"\0" * 16)
    query_hash = _dm_sm3_prefix6(query.encode("utf-8")) if query else _dm_sm3_prefix6(b"\0" * 16)
    bean = _DmPbuf()
    bean.v(1, 1077940818).v(2, 2).v(3, rand_field)
    bean.s(4, aid).s(5, device_id).s(6, license_id)
    bean.s(7, _dm_query_param(query, "version_name"))
    bean.s(8, "v04.04.05-ov-android").v(9, 134744640).raw(10, b"\0" * 8).v(11, 0)
    bean.v(12, ts * 2)
    bean.raw(13, body_hash).raw(14, query_hash)
    bean.pb(15, _DmPbuf().v(1, 1).v(2, 1).v(3, 1).v(7, 0xC792ECCC))
    bean.s(16, install_id).s(20, "none").v(21, 738)
    bean.pb(23, _DmPbuf().s(1, "NX551J").v(2, 8196).v(4, 0x80E0D800))
    bean.v(25, 2)
    return _dm_argus_encrypt(bean)


def _dm_ladon_expand(md5hex: str) -> bytearray:
    ht = bytearray(288)
    for i in range(min(32, len(md5hex))):
        ht[i] = ord(md5hex[i])

    def load(off: int) -> tuple:
        lo = (ht[off] | ht[off + 1] << 8 | ht[off + 2] << 16 | ht[off + 3] << 24) & _DM_U32
        hi = (ht[off + 4] | ht[off + 5] << 8 | ht[off + 6] << 16 | ht[off + 7] << 24) & _DM_U32
        return (hi, lo)

    temp = [load(0), load(8), load(16), load(24)]
    b0, b8 = temp[0], temp[1]
    temp = [temp[2], temp[3]]
    for i in range(34):
        x9 = b0
        x8 = _dm_rotr64(b8, 8)
        x8 = _dm_add64(x8, x9)
        x8 = (x8[0], x8[1] ^ i)
        temp.append(x8)
        x8 = _dm_x64(x8, _dm_rotl64(x9, 3))
        for j in range(8):
            ht[(i + 1) * 8 + j] = ((x8[1] >> (8 * j)) if j < 4 else (x8[0] >> (8 * (j - 4)))) & 0xFF
        b0 = x8
        b8 = temp.pop(0)
    return ht


def _dm_ladon_block(ht: bytearray, src: bytearray, off: int) -> bytes:
    d0 = ((src[off + 4] | src[off + 5] << 8 | src[off + 6] << 16 | src[off + 7] << 24) & _DM_U32,
          (src[off] | src[off + 1] << 8 | src[off + 2] << 16 | src[off + 3] << 24) & _DM_U32)
    d1 = ((src[off + 12] | src[off + 13] << 8 | src[off + 14] << 16 | src[off + 15] << 24) & _DM_U32,
          (src[off + 8] | src[off + 9] << 8 | src[off + 10] << 16 | src[off + 11] << 24) & _DM_U32)
    for i in range(34):
        h0 = (ht[i * 8 + 4] | ht[i * 8 + 5] << 8 | ht[i * 8 + 6] << 16 | ht[i * 8 + 7] << 24) & _DM_U32
        h1 = (ht[i * 8] | ht[i * 8 + 1] << 8 | ht[i * 8 + 2] << 16 | ht[i * 8 + 3] << 24) & _DM_U32
        total = _dm_add64(d0, _dm_rotr64(d1, 8))
        d1 = (h0 ^ total[0], h1 ^ total[1])
        d0 = _dm_x64(d1, _dm_rotl64(d0, 3))
    out = bytearray()
    _dm_u64le_write(d0, out)
    _dm_u64le_write(d1, out)
    return bytes(out)


def _dm_ladon_encrypt_raw(md5hex: str, data: bytes) -> bytes:
    ht = _dm_ladon_expand(md5hex)
    pad = 16 - (len(data) % 16)
    src = bytearray(data) + bytes([pad]) * pad
    out = bytearray()
    for i in range(len(src) // 16):
        out.extend(_dm_ladon_block(ht, src, i * 16))
    return bytes(out)


def _dm_ladon_encrypt(ts: int, license_id: int, aid: int, rand4: bytes) -> str:
    data = ("%d-%d-%d" % (ts, license_id, aid)).encode("utf-8")
    keygen = rand4 + str(aid).encode("utf-8")
    enc = _dm_ladon_encrypt_raw(hashlib.md5(keygen).hexdigest(), data)
    return base64.b64encode(rand4 + enc).decode()


def _dm_sign_headers(query: str, body: bytes, device_id: str, install_id: str = "",
                     aid: int = 8662, license_id: int = 1611921764) -> dict:
    ts = int(time.time())
    stub = hashlib.md5(body).hexdigest() if body else ""
    headers = {
        "x-ss-req-ticket": str(ts * 1000),
        "x-khronos": str(ts),
        "x-ladon": _dm_ladon_encrypt(ts, license_id, aid, bytes(random.getrandbits(8) for _ in range(4))),
        "x-argus": _dm_argus_sign(query, stub, ts, aid, license_id, device_id, ""),
    }
    if stub:
        headers["x-ss-stub"] = stub
    return headers


# ---------------------------- 取数 ----------------------------
def _dm_query(device_id: str) -> str:
    """评论接口的固定 query（与红果 App 7.3.9.32 一致）。"""
    return (
        "device_id=%s&ac=wifi&channel=xiaomi_8662_64&aid=8662"
        "&app_name=novelread&version_code=73932&version_name=7.3.9.32"
        "&device_platform=android&os=android&ssmix=a&device_type=23127PN0CC"
        "&device_brand=xiaomi&language=zh&os_api=34&os_version=14"
        "&manifest_version_code=73932&resolution=1200*2670&dpi=520"
        "&update_version_code=73932&host_abi=arm64-v8a&dragon_device_type=phone"
        "&pv_player=73932&compliance_status=0&need_personal_recommend=1"
        "&player_so_load=1&is_android_pad_screen=0"
    ) % device_id


def _dm_page(vid: str, series_id: str, start_ms: int, device_id: str = "",
             install_id: str = "") -> tuple[list, dict, dict]:
    """取一个时间窗的弹幕，返回 (items, common_list_info, extra)。

    2026-12-26 修复：红果评论接口已切 v5 签名（x-medusa/x-helios/x-khronos），
    旧 x-argus/x-ladon 551 签法线上回 Code=110001 未知异常。复用本源已有的
    V5 匿名身份 + _v5_sign_playback_v5，主域 api5-normal-sinfonlinea，备 lq 兜底。
    device_id/install_id 保留为兼容参数，不参与签名。
    """
    payload = {
        "business_param": {
            "book_id": str(series_id),
            "playlet_item_duration": 0,
            "start_offset_time": int(start_ms),
        },
        "comment_source": 601,
        "comment_type": 20,
        "count": 90,
        "group_id": str(vid),
        "group_type": 30,
        "server_channel": 1000,
        "sort": 1,
    }
    body = json.dumps(payload, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
    now_ms = int(time.time() * 1000)
    ident = _v5_register_identity()
    values = dict(_V5_PRELOAD_DEVICE)
    values.update({"iid": ident.get("iid", ""), "device_id": ident.get("device_id", "")})
    if ident.get("cdid"):
        values["cdid"] = ident["cdid"]
    last_error = None
    for host in _DM_HOSTS:
        try:
            base = "https://%s/novel/commentapi/comment/list/%s/v1/" % (host, vid)
            url, sign_headers = _v5_sign_playback_v5(base, values, body, now_ms)
            headers = {
                "User-Agent": _V5_VM_UA,
                "Accept": "application/json; charset=utf-8,application/x-protobuf",
                "x-ss-req-ticket": str(now_ms),
            }
            headers.update(sign_headers)
            with _DM_POST_LOCK:
                _gap = _DM_MIN_GAP - (time.time() - _DM_POST_LAST[0])
                if _gap > 0:
                    time.sleep(_gap)
                _DM_POST_LAST[0] = time.time()
            response = _gpost(url, data=body, headers=headers, timeout=20)
            data = _json_response(response)
            if isinstance(data, Mapping):
                code = data.get("code", data.get("Code"))
                if code not in (0, None):
                    raise HongguoPluginError(
                        "弹幕接口 code=%s %s"
                        % (code, data.get("message") or data.get("Message") or ""))
            payload_data = (data or {}).get("data") if isinstance(data, Mapping) else None
            payload_data = payload_data if isinstance(payload_data, Mapping) else {}
            items = []
            for row in payload_data.get("data_list") or []:
                if not isinstance(row, Mapping):
                    continue
                comment = row.get("comment") or {}
                common = (comment.get("common") or {}) if isinstance(comment, Mapping) else {}
                text = str(((common.get("content") or {}).get("text")) or "").strip()
                if not text:
                    continue
                expand = (comment.get("expand") or {}) if isinstance(comment, Mapping) else {}
                offset = expand.get("offset_time")
                if offset is None:
                    offset = expand.get("offset")
                try:
                    offset_ms = int(offset or 0)
                except (TypeError, ValueError):
                    offset_ms = 0
                stat = (comment.get("stat") or {}) if isinstance(comment, Mapping) else {}
                items.append({
                    "text": text,
                    "ms": max(0, offset_ms),
                    "like": _int(stat.get("digg_count")),
                    "role": _int(expand.get("playlet_role_type")),
                })
            info = payload_data.get("common_list_info") or {}
            extra = payload_data.get("extra") or {}
            return (items,
                    info if isinstance(info, Mapping) else {},
                    extra if isinstance(extra, Mapping) else {})
        except Exception as exc:
            last_error = exc
            continue
    if last_error is not None:
        raise last_error
    return [], {}, {}


def _dm_fetch(vid: str, series_id: str, device_id: str, install_id: str = "") -> list:
    """按 30s 窗口取整集弹幕（4 路并发，边取边判断片尾），返回按时间排序的 [{text, ms}]。"""
    global _DM_LAST_ERR
    items: list = []
    seen: set = set()
    windows = [i * _DM_WINDOW_MS for i in range(_DM_MAX_WINDOWS)]
    empty_batches = 0
    stop = False
    try:
        pool = concurrent.futures.ThreadPoolExecutor(max_workers=4)
    except Exception:
        pool = None
    try:
        for base in range(0, len(windows), 4):
            if stop:
                break
            batch = windows[base:base + 4]
            if pool is None:
                results = []
                for start in batch:
                    try:
                        results.append(_dm_page(vid, series_id, start, device_id, install_id))
                    except Exception as exc:
                        if not _DM_LAST_ERR:
                            _DM_LAST_ERR = str(exc)
                        results.append(([], {}, {}))
            else:
                futures = [pool.submit(_dm_page, vid, series_id, start, device_id, install_id)
                           for start in batch]
                results = []
                for future in futures:
                    try:
                        results.append(future.result(timeout=25))
                    except Exception as exc:
                        if not _DM_LAST_ERR:
                            _DM_LAST_ERR = str(exc)
                        results.append(([], {}, {}))
            batch_empty = True
            for page, _info, extra in results:
                if page:
                    batch_empty = False
                    for item in page:
                        key = (item["text"], item["ms"] // 500)
                        if key in seen:
                            continue
                        seen.add(key)
                        items.append(item)
                try:
                    next_ms = int(extra.get("next_query_danmaku_list_time") or 0)
                except (TypeError, ValueError):
                    next_ms = 0
                # 空窗 + 片尾时间戳 => 本集已结束，后面窗口不用再问
                if not page and next_ms > 0:
                    stop = True
            empty_batches = empty_batches + 1 if batch_empty else 0
            if empty_batches >= 2:
                break
    finally:
        if pool is not None:
            try:
                pool.shutdown(wait=False)
            except Exception:
                pass
    items.sort(key=lambda x: x["ms"])
    return items


def _dm_rows(items: list) -> list:
    """原始弹幕（含 ms）转成播放器行：time 秒 + type/color/text。"""
    out = []
    for row in items or []:
        if not isinstance(row, Mapping):
            continue
        try:
            ms = int(row.get("ms") or 0)
        except (TypeError, ValueError):
            ms = 0
        text = str(row.get("text") or "").strip()
        if not text:
            continue
        out.append({"time": round(ms / 10.0) / 100.0, "type": 1,
                    "color": 16777215, "text": text})
    return out


def _dm_state(vid: str) -> dict:
    with _DM_LOCKS:
        return dict(_DM_CACHE.get(vid) or {})


def _dm_set_state(vid: str, items: list, error: str = "") -> None:
    with _DM_LOCKS:
        _DM_CACHE[vid] = {"t": time.time(), "items": items, "error": error}
        event = _DM_EVENTS.get(vid)
    if event is not None:
        event.set()


def _dm_get(vid: str, series_id: str = "", device_id: str = "", install_id: str = "",
            wait: float = 0, force: bool = False) -> dict:
    """拿一集弹幕（带缓存 + 后台去重）。wait 秒内没取完就先返回当前状态。"""
    vid = str(vid or "")
    if not vid:
        return {"items": [], "error": "missing vid"}
    series_id = str(series_id or "")
    if not series_id:
        # 没有 series_id（book_id）时接口只会回 103001，别浪费请求
        return {"items": [], "error": "no sid"}
    with _DM_LOCKS:
        state = dict(_DM_CACHE.get(vid) or {})
        _ttl = _DM_TTL if (state.get("items") and not state.get("error")) else 45.0
        if state and (time.time() - float(state.get("t") or 0)) < _ttl:
            return state
        event = _DM_EVENTS.get(vid)
        need_spawn = force or event is None or event.is_set()
        if need_spawn:
            event = threading.Event()
            _DM_EVENTS[vid] = event
    if need_spawn:
        def _worker():
            err = ""
            try:
                items = _dm_fetch(vid, series_id, device_id, install_id)
                if not items:
                    err = _DM_LAST_ERR or "empty"
                if not items and ("103001" in str(err) or "限流" in str(err)):
                    try:
                        time.sleep(_DM_RETRY_DELAY)
                    except Exception:
                        pass
                    items = _dm_fetch(vid, series_id, device_id, install_id)
                    if items:
                        err = ""
                    else:
                        err = _DM_LAST_ERR or "empty"
            except Exception as exc:
                items, err = [], str(exc)
            _dm_set_state(vid, items, err)
        threading.Thread(target=_worker, daemon=True).start()
    if wait > 0:
        try:
            event.wait(wait)
        except Exception:
            pass
    return _dm_state(vid)


def _dm_remember_series(vid: str, series_id: str) -> None:
    if not vid or not series_id:
        return
    _DM_SID_MAP[str(vid)] = str(series_id)


def _dm_series_of(vid: str) -> str:
    return str(_DM_SID_MAP.get(str(vid or "")) or "")


_DM_SERIES_FILE = ""


def _dm_series_path() -> str:
    global _DM_SERIES_FILE
    if not _DM_SERIES_FILE:
        try:
            _DM_SERIES_FILE = os.path.join(_hg_cache_dir(), "series_map.json")
        except Exception:
            _DM_SERIES_FILE = os.path.join(tempfile.gettempdir(), "hg_series_map.json")
    return _DM_SERIES_FILE


def _dm_series_load() -> None:
    if _DM_SID_MAP:
        return
    try:
        with open(_dm_series_path(), "r", encoding="utf-8") as fp:
            data = json.load(fp)
        if isinstance(data, dict):
            for key, value in list(data.items())[:4000]:
                if str(key).isdigit() and str(value).isdigit():
                    _DM_SID_MAP[str(key)] = str(value)
    except Exception:
        pass


def _dm_series_save() -> None:
    try:
        path = _dm_series_path()
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "w", encoding="utf-8") as fp:
            json.dump(_DM_SID_MAP, fp, ensure_ascii=False)
    except Exception:
        pass


def _dm_xml_escape(text: str) -> str:
    return (str(text).replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")
            .replace('"', "&quot;").replace("'", "&apos;"))


def _dm_to_xml(chat_id: str, items: list) -> bytes:
    """B 站 XML 弹幕格式，DanmakuFlameMaster / 各壳原生支持。"""
    body = [
        '<?xml version="1.0" encoding="UTF-8"?>',
        "<i><chatserver>hongguo</chatserver><chatid>%s</chatid><mission>0</mission>"
        "<maxlimit>99999</maxlimit><state>0</state><real_name>0</real_name><source>k-v</source>"
        % _dm_xml_escape(chat_id),
    ]
    for row in _dm_rows(items):
        body.append('<d p="%.2f,1,25,%d,0,0,0,0">%s</d>'
                    % (float(row["time"]), int(row["color"]), _dm_xml_escape(row["text"])))
    body.append("</i>")
    return "".join(body).encode("utf-8")


def _dm_to_json(items: list) -> bytes:
    return json.dumps(_dm_rows(items), ensure_ascii=False).encode("utf-8")


def _dm_push_local(url: str, vid: str) -> None:
    """老壳可能不读 playerContent.danmaku，用壳自己的本地接口再推一次。"""
    global _DM_PUSHED
    if not _DM_PUSH_LOCAL or not url or vid in _DM_PUSHED:
        return
    _DM_PUSHED.add(vid)

    def _run():
        try:
            time.sleep(2.5)
            # 播放器已经自己来取过 /hg_dm 了，就不必再推一遍（免得弹幕闪一下）
            if _DM_HIT.get(vid, 0) > time.time() - 30:
                return
            from urllib.parse import quote as _quote
            target = "http://127.0.0.1:9978/action?do=refresh&type=danmaku&path=" + _quote(url, safe="")
            session = requests.Session()
            session.trust_env = False
            session.get(target, timeout=3)
        except Exception:
            pass
    threading.Thread(target=_run, daemon=True).start()



# ---- 显季分组常量（移植自参考版，线上版 _hg_candidates 已改写用 self._fetch_json） ----
_HG_SEASON_CACHE = {}

# ===== HG_SEASON_FIT 2026-11-18: 详情+分季进程内缓存(不落盘) =====
# 对齐「红果修复.py」: 列表页后台预取详情+分季写缓存, detailContent 命中即
# 跳过完整 _hg_seasons(9s 预算的搜索+并发探测) -> 多季剧首次打开显著更快。
# 用户红线: 只放进程内内存表, 不生成任何本地 json 文件。
_HG_DETAIL_MEM = {}          # sid -> (ts, sd_full, seasons_int_or_slim)
_HG_DETAIL_MEM_TTL = 12 * 3600   # 多季 12h(修复版口径); 单季写 24h
_HG_DETAIL_MEM_LOCK = threading.Lock()
_HG_SF_PRE_LOCK = threading.Lock()
_HG_SF_PRE_RUNNING = [0]
# ★ 2026-11-18: 1 -> 2。真机实测榜单第 1 名要 2~3s 才预取完, 用户 2s 就点第 2 名,
#   单路串行必然赶不上。两路并行后前两名几乎同时就绪(预取是后台, 会让路)。
_HG_SF_PRE_MAX = 3         # 与 _HG_PQ_CONC 对齐(自适应并发时上限按 3 算)
# ★ 2026-11-18: 正在后台预取中的 sid -> 开始时间。detailContent 命中不到缓存、
#   但发现该剧此刻正被预取时, 就等它 ≤1.2s 拿现成结果, 不再双方各跑一遍 3s 的分季。
_HG_SF_ACTIVE = {}
# ★ 2026-11-18: sid -> threading.Event。预取跑完/放弃时 set()。
#   真机实证: 用户从榜单点开「正在被预取的那部」时, 预取与 detailContent 各跑一遍
#   完整分季(日志出现两条 SEA fetch=1.34/1.43, got=12 probed=1 各一份), 24 个详情页
#   白拉。改成共享 Event: 点击方等预取这一轮(≤2.5s)拿现成结果, 不再重复劳动。
_HG_SF_EV = {}
# ★ 2026-11-18: 2.5 -> 3.2。多季剧(11 季)的完整分季预取实测约 2.8s, 窗口 2.5s
#   差一点就等不到现成结果 -> 点击方超时后自己重算, 白拉一遍 11 个详情页。
_HG_SF_WAIT = 3.2
# ★ 2026-11-18 修正(真机 `FX sign=1.89` 实证): 只让「每部剧开工前」让路还不够 ——
#   预取一旦开始拉 12 个季详情页(每页 130KB gzip + JSON 解析), 解析是纯 Python,
#   会把 GIL 占满, 用户正在等的签名从 0.08s 抖到 1.89s。
#   这里给预取线程打线程局部标记, 让它的**每一个** SSR/搜索请求都先看用户是否在等
#   结果(1.5s 静默), 是就 sleep 让出去 —— 请求级让路, 而不是整条预取链永久退出。
_HG_SF_TLS = threading.local()
# ★ 2026-11-19: threading.local **不会被子线程继承** —— 而预取分季的并发探测
#   (_sib_detail / ThreadPoolExecutor 子线程)、_hg_api_call、App 详情 POST 全在
#   子线程里, 它们各自的让路检查全部失效, 后台预取照样跟用户点播抢 CPU
#   (真机: 用户那一路六神签名 0.06s -> 1.26s)。用全局深度计数兜底:
#   只要还有预取任务在跑, 子线程也算「预取」, 一律让路。
_HG_SF_DEPTH = [0]
# 让路窗口: 覆盖「playerContent 返回 → _serve 建会话 → 探 moov」整段(实测 2~3s),
# 否则窗口一过预取就回来抢 GIL, 签名又从 0.05s 抖到 1.8s。
# ★ 2026-11-19: 3.0 -> 4.0。真机实测用户那一路从点播到首字节要 2.5~3.0s
#   (签名 + model + 探 moov), 3 秒窗口会在最要紧的尾巴上失效, 后台又回来抢。
_HG_SF_YIELD_WIN = 4.0

# ★ 2026-11-19 详情等待窗口(真实机遗留问题: 冷路径 + 后台预取队列在跑 -> 详情 10.25s,
#   而预取跑完只要 1.62s。根因是 _HG_PQ_CONC_BUSY=1 只把并发降到 1 路、不清队列,
#   3 路预取 + 排队中的 24 部剧仍在持续抢 GIL/带宽, 详情页的六神签名和 JSON 解析
#   被挤到最慢)。
#   修法: 用户在等 detailContent 的**整段时间**里, 预取 worker 直接不取新任务
#   (_maxc=0), 运行中的预取任务也按请求边界停手。详情一返回立即恢复。
#   用引用计数而不是布尔: 壳有可能并发调多路 detailContent(多线路/巨磁贴预载)。
_HG_DET_CNT = [0]           # 正在执行的 detailContent 路数
_HG_DET_TS = [0.0]          # 最后一路 detailContent 的进入时间(兜底超时用)
_HG_DET_LOCK = threading.Lock()
_HG_DET_WAIT_MAX = 30.0     # 兜底: 异常路径没清计数时, 超过 30s 不再算"用户在等"


def _hg_det_enter():
    """标记「用户进入详情页, 正在等结果」。"""
    try:
        with _HG_DET_LOCK:
            _HG_DET_CNT[0] += 1
        _HG_DET_TS[0] = time.time()
    except Exception:
        pass


def _hg_det_leave():
    """详情页出口(必须放 finally, 异常也要清, 否则预取永久停摆)。"""
    try:
        with _HG_DET_LOCK:
            _HG_DET_CNT[0] = max(0, _HG_DET_CNT[0] - 1)
    except Exception:
        pass


def _hg_det_waiting():
    """用户在等详情吗? 预取据此**完全停手**(不是降并发)。热路径, 只读 list 无锁。"""
    try:
        if _HG_DET_CNT[0] <= 0:
            return False
        return (time.time() - float(_HG_DET_TS[0])) < _HG_DET_WAIT_MAX
    except Exception:
        return False


def _hg_user_mark():
    """★ 2026-11-19 修正(真机实证: 详情页黑屏 7~8s / 起播等 3~4s / 多季剧少线路)。

    把**当前线程**标记为「用户请求路径」。用户路径永不让路。

    为什么必须有这个标记: _hg_sf_yield_check 原来只看「线程局部 on 标记 or 全局
    _HG_SF_DEPTH > 0」。全局深度计数本意是让**预取的并发子线程**也让路, 但它
    分不清调用者是不是用户线程 —— 详情页主线程 / 播放器 HTTP 线程一旦碰上
    后台预取在跑, 就被当成预取, 在 while 里白睡满 _HG_SF_YIELD_WIN(4s)。
    真机后果三连:
      * 用户点播的六神签名先睡 4s          -> 起播等 3~4s
      * 详情页 _hg_seasons 第一步搜索先睡 4s -> 黑屏 7~8s
      * 详情页自己的分季子线程持续让路      -> 9s 预算吃光, 探测残缺 -> 少线路
    用户线程打上本标记后, 以上三处一律立即返回。

    ★ 同时清掉 on: 线程池复用线程时可能残留上一次任务的预取标记。
    """
    try:
        _HG_SF_TLS.user = True
        _HG_SF_TLS.on = False
    except Exception:
        pass


def _hg_user_flag():
    """当前线程是否是用户请求路径(供并发子线程显式继承)。"""
    try:
        return bool(getattr(_HG_SF_TLS, "user", False))
    except Exception:
        return False


def _hg_sf_yield_check():
    """预取线程专用: 用户在等结果时暂停发起新请求(≤5s), 把 GIL/带宽让出去。

    用户线程(带 _HG_SF_TLS.user 标记)调用即返回, 零开销。
    """
    try:
        if getattr(_HG_SF_TLS, "user", False):
            return          # ★ 用户路径永不让路(见 _hg_user_mark 注释)
        if not (getattr(_HG_SF_TLS, "on", False) or _HG_SF_DEPTH[0] > 0):
            return
        _t0 = time.time()
        # ★ 2026-11-19: 除「用户 4s 内有真实请求」外, 用户正在等详情时也一律停手 ——
        #   详情页可能跑 10s 冷路径, _HG_USER_TS 的 4s 窗口在第 4 秒就过期了,
        #   过期之后预取回来抢 GIL, 正好压住详情尾部最贵的那几次请求。
        while ((time.time() - float(_HG_USER_TS[0])) < _HG_SF_YIELD_WIN
               or _hg_det_waiting()):
            if time.time() - _t0 > 8.0:
                return
            time.sleep(0.15)
    except Exception:
        pass
# ★ 2026-11-18: 用户最近一次真实请求的时间戳。后台预取据此**主动让路** ——
#   真机实证: 同一个接口第一次 0.30s, 第二次 3.32s, 差别只是预取正在为 6 部剧
#   各自跑分季(每部最多 11 个详情页), 把手机带宽占满了。预取是"锦上添花",
#   绝不能和用户正在等的请求抢带宽。
_HG_USER_TS = [0.0]
# ★ 2026-11-18 首播提速: 壳打开多季剧会把**每条线路的第一集**都调一次 playerContent,
#   11 季就同时起 11 路建会话(签名+探 moov)。真机日志同秒可见 6 路 SESSION_BUILD 并发,
#   互相抢带宽/CPU, 用户真正点的那一集反而排队。这里只限「投机预热」并发,
#   _serve 的真实播放请求**不受此闸门限制**, 所以永远能优先拿到资源。
# ★ 2026-11-18 首次播放提速(真机埋点实证):
#   多季剧详情页壳会给**每条线路的第一集**都调一次 playerContent, 于是同时起 11 路建会话。
#   埋点实测: 4 路并发时每个 SESSION_BUILD 要 6.95~10.82s, 而同一台机器**独占**建会话只要 0.78s
#   —— 慢的不是签名/网络, 是并发互抢。原来给投机预热放 3 个许可, 仍然三路互踩。
#   收紧到 1: 预热排队串行, 每路回到 0.8s 级; 用户真实点播走 _serve, 不经此闸门, 永远先跑。
_HG_WARM_SEM = threading.BoundedSemaphore(1)


def _hg_detail_mem_get(sid):
    """命中进程内详情缓存 -> (sd, seasons) 或 None。"""
    try:
        k = str(sid)
        with _HG_DETAIL_MEM_LOCK:
            hit = _HG_DETAIL_MEM.get(k)
        if not hit:
            return None
        ts, sd, seasons, ttl = hit
        if time.time() - float(ts) > ttl:
            try:
                with _HG_DETAIL_MEM_LOCK:
                    _HG_DETAIL_MEM.pop(k, None)
            except Exception:
                pass
            return None
        if not isinstance(sd, dict) or not sd:
            return None
        return sd, seasons
    except Exception:
        return None


def _hg_detail_mem_put(sid, sd, seasons, share_group=True, complete=True):
    """写详情+分季缓存; 同组兄弟季各存一份(从搜索点别的季也零请求命中)。

    complete=False: 分季探测没跑完(预算耗尽/被中断)。此时若结果只有一季,
    只缓存 60s —— 否则「探测失败」会被当成「确实单季」钉住 24 小时,
    用户一整天都看不到「第N季 超清」多条线路(真机实例: 烛九阴第九季)。
    """
    try:
        if not isinstance(sd, dict) or not sd:
            return
        seasons = seasons or [(0, sd)]
        if len(seasons) > 1:
            ttl = _HG_DETAIL_MEM_TTL
        elif complete:
            ttl = 24 * 3600
        else:
            ttl = 60
        stamp = time.time()
        with _HG_DETAIL_MEM_LOCK:
            _HG_DETAIL_MEM[str(sid)] = (stamp, sd, seasons, ttl)
            if share_group:
                for _no, _d in seasons:
                    _xid = str((_d or {}).get("series_id") or "")
                    if _xid and _xid != str(sid):
                        _HG_DETAIL_MEM[_xid] = (stamp, sd, seasons, ttl)
            # 简易容量治理, 防止长播会话无限增长
            if len(_HG_DETAIL_MEM) > 400:
                for _k in sorted(_HG_DETAIL_MEM,
                                 key=lambda x: _HG_DETAIL_MEM[x][0])[:160]:
                    _HG_DETAIL_MEM.pop(_k, None)
    except Exception:
        pass


def _hg_sf_active(sid):
    """该剧是否正在后台预取中(用时间戳兜底, 怕预取线程异常退出后标记残留)。"""
    try:
        ts = _HG_SF_ACTIVE.get(str(sid))
        return bool(ts) and time.time() - float(ts) < 30.0
    except Exception:
        return False


# ★ 2026-11-18 覆盖广度改造(PC 端同机 A/B 实测, 见附录二 #18):
#   旧设计「每页起一个线程、只处理该页前 limit 部」的覆盖上限是**单页前 6 部**,
#   而且换页就从头再来 —— 用户在榜单/首页逛 5s, 真正被算好详情的也就 3~4 部,
#   榜单 18 部里第 7 部往后必然走冷路径(当场算分季 2~3s -> 黑屏)。
#   改成**全局队列 + 常驻 worker**: 所有列表页(首页/榜单/分类/搜索)的剧目
#   汇入同一个队列(去重), worker 持续消费, 覆盖范围随「用户逛过的页面」累积,
#   跨页不重置; 队列空 90s 后 worker 自行退出, 不常驻耗电。
_HG_PQ_QUEUE = []          # 待预取 sid (FIFO)
_HG_PQ_SEEN = {}           # sid -> 入队时间 (去重; 30min 后过期允许重预取)
_HG_PQ_LOCK = threading.Lock()
_HG_PQ_WAKE = threading.Event()
_HG_PQ_WORKER = [None]     # worker 线程引用
# ★ 2026-11-18: 2 -> 3。覆盖广度 = 停留时间 × 吞吐, 并发是吞吐的直接倍数。
#   但用户正在等结果时必须让路 —— 所以做成**自适应**: 空闲时 _HG_PQ_CONC 路,
#   用户活跃(3s 内有真实请求)时降到 1 路, 把带宽/GIL 让给用户(见附录二 #16)。
_HG_PQ_CONC = 3            # 空闲时的并发预取部数
_HG_PQ_CONC_BUSY = 1       # 用户活跃时的并发预取部数(让路)
_HG_PQ_MAXQ = 24           # 队列上限, 防无限堆积(约两页的量; 满了淘汰最老)
_HG_PQ_IDLE_EXIT = 60.0    # 队列空 60s 后 worker 自行退出(不留常驻线程)
_HG_PQ_SEEN_TTL = 1800.0   # 去重表 30 分钟过期


def _hg_pq_push(spider, items):
    """把剧目汇入全局预取队列(去重 + 限量 + 多季剧优先), 并确保 worker 在跑。

    items: [(sid, name), ...] 或 [sid, ...]
    绝不阻塞调用方。
    """
    added = []
    try:
        now = time.time()
        with _HG_PQ_LOCK:
            if len(_HG_PQ_SEEN) > 200:      # 去重表定期过期, 允许同一剧很久以后重新预取
                for _k in [x for x, t in list(_HG_PQ_SEEN.items())
                           if now - float(t) > _HG_PQ_SEEN_TTL]:
                    _HG_PQ_SEEN.pop(_k, None)
            _multi = []
            _single = []
            for _it in (items or []):
                if isinstance(_it, (tuple, list)):
                    _s = str(_it[0] or "")
                    _nm = str(_it[1] or "") if len(_it) > 1 else ""
                else:
                    _s = str(_it or "")
                    _nm = ""
                if not _s.isdigit() or _s in _HG_PQ_SEEN:
                    continue
                # 标题带季号 -> 大概率是多季剧(红果多季剧标题都带「第N季」),
                # 与脚本自身的季号解析同一套正则。
                if _nm and (_HG_SEASON_RE.search(_nm) or _HG_TAIL_RE.search(_nm)):
                    _multi.append(_s)
                else:
                    _single.append(_s)
            # ★ 分组: 多季剧冷路径最贵(2~3s)且一部顶 11 部命中, 所以先算;
            #   多季组封顶 4 部, 免得整页多季剧把单季剧全挤掉。
            _g1 = _multi[:4]
            _g3 = _multi[4:]
            _g2 = _single
            # ★ 当前页优先: 新页面的剧插到**队头**, 页内保持原序
            #   (倒序 insert(0) => 最终队头就是原序)。理由: 用户点的就是当前页
            #   前一两行, FIFO 会让新页面的剧排在旧页面那批的队尾, 白等。
            #   队列满时淘汰**队尾最老**的, 并从去重表摘掉 —— 否则用户切回那一页
            #   时会被去重表永久挡住, 再也预取不到。
            for _grp in (_g3, _g2, _g1):        # insert(0) 反序 => 最终顺序 g1+g2+g3
                for _s in reversed(_grp):
                    while len(_HG_PQ_QUEUE) >= _HG_PQ_MAXQ:
                        _old_sid = _HG_PQ_QUEUE.pop()      # 队尾最老
                        _HG_PQ_SEEN.pop(_old_sid, None)
                    _HG_PQ_SEEN[_s] = now
                    _HG_PQ_QUEUE.insert(0, _s)
                    added.append(_s)
    except Exception:
        return
    try:
        _HG_PQ_WAKE.set()
    except Exception:
        pass
    # 拉起 worker(检查+启动放在同一把锁内, 避免两个调用点各起一个)
    try:
        with _HG_PQ_LOCK:
            _w = _HG_PQ_WORKER[0]
            _need = (_w is None) or (not _w.is_alive())
            if _need:
                _t = threading.Thread(target=_hg_pq_worker, args=(spider,),
                                      name="hg-pq-worker", daemon=True)
                _HG_PQ_WORKER[0] = _t
        if _need:
            _t.start()
    except Exception:
        pass


def _hg_pq_one(spider, sid):
    """预取一部剧: 详情 + 完整分季 -> 写进程内缓存(不落盘)。"""
    try:
        _HG_SF_TLS.on = True     # 本线程所有 SSR/搜索/签名请求都走"请求级让路"
        _HG_SF_TLS.user = False  # ★ 线程池复用: 清掉可能残留的用户路径标记
        _HG_SF_DEPTH[0] += 1    # 全局兜底: 让**子线程**也知道现在是预取时段
    except Exception:
        pass
    # ★ 让路: 用户刚点过剧就先让用户(与旧实现同一语义, 只是搬到了队列 worker 里)
    _t_y0 = time.time()
    try:
        # ★ 2026-11-19 真机实证: 原来只让 1.2s, 用户点播后 1.2s 预取又开工
        #   (SEA 62854168 在 15:45:01 仍在跑), 正好撞上用户那一路的签名。
        #   现在与请求级让路用同一个窗口(4s), 放弃上限 6s -> 8s。
        # ★ 2026-11-19 补: 用户正在等详情时也停手。详情冷路径能跑 10s, 4s 窗口
        #   第 4 秒就过期, 过期后这路预取回来正好压住详情最贵的尾部请求。
        #   等不到(>12s)就放弃本次, 并把 sid 从去重表摘掉 —— 用户切回该页还能重新入队,
        #   否则这部剧 30 分钟内再也预取不到。
        while ((time.time() - float(_HG_USER_TS[0])) < _HG_SF_YIELD_WIN
               or _hg_det_waiting()):
            if time.time() - _t_y0 > 12.0:      # 暂停过久就放弃本次预取, 别挂死线程
                try:
                    with _HG_PQ_LOCK:
                        _HG_PQ_SEEN.pop(str(sid), None)
                except Exception:
                    pass
                _hg_sd("SFWARM yield sid=%s waited=%.1f drop" % (
                    str(sid)[-8:], time.time() - _t_y0))
                return
            time.sleep(0.2)
    except Exception:
        pass
    with _HG_SF_PRE_LOCK:
        if _HG_SF_PRE_RUNNING[0] >= _HG_SF_PRE_MAX:
            return
        _HG_SF_PRE_RUNNING[0] += 1
    try:
        if _hg_detail_mem_get(sid):
            return
        # 标记「正在预取这部剧」: 若用户此刻点进来, detailContent 会等这轮结果
        # (≤_HG_SF_WAIT) 而不是自己再跑一遍完整分季(3s+), 也不会重复打同一批请求。
        _HG_SF_EV[str(sid)] = threading.Event()
        _HG_SF_ACTIVE[str(sid)] = time.time()
        # ★ 顺手把 App 详情也灌进 _HG_VD_CACHE(10 分钟) ——
        #   detailContent 的第一选择就是它, 预取过 = 用户点开零请求。
        # SSRSOURCE 2026-11-18: 预取详情源用 SSR(spider._hg_sd), 与修复版
        # _hg_prefetch 一致 —— SSR seriesDetail 自带 season_info/group_id,
        # _hg_seasons 才能正确分季。原用 _hg_api_video_detail 不带 season_info,
        # 且补 SSR 卡在「标题带季号」, 首页新剧无季号 -> 全部退化单季(真机实证)。
        # ★ 2026-11-18 吞吐: 这两条通道互不依赖, 原来串行(签名 0.3s + SSR 0.5s),
        #   改成并发 -> 单部预取成本 1.2s -> ~0.9s, 覆盖广度直接受益。
        def _ssr_task():
            try:
                _HG_SF_TLS.on = True     # 子线程也要走请求级让路
            except Exception:
                pass
            try:
                return spider._hg_sd(sid) or {}
            except Exception:
                return {}
        _ex2 = concurrent.futures.ThreadPoolExecutor(max_workers=1)
        try:
            _f_ssr = _ex2.submit(_ssr_task)
        except Exception:
            _f_ssr = None
        try:
            _hg_api_video_detail(sid)
        except Exception:
            pass
        _d = {}
        if _f_ssr is not None:
            try:
                _d = _f_ssr.result(timeout=25) or {}
            except Exception:
                _d = {}
        try:
            _ex2.shutdown(wait=False)
        except Exception:
            pass
        if not _d.get("vid_list"):
            _d = _hg_api_video_detail(sid) or {}   # SSR 空 -> App 详情回退
        if not _d or not _d.get("vid_list"):
            return
        # SSR 详情自带 season_info 时不补; 仅 App 详情回退时无条件补一次。
        if not spider._hg_group_id(_d):
            try:
                _ssr = spider._hg_sd(sid) or {}
            except Exception:
                _ssr = {}
            if isinstance(_ssr, Mapping) and _ssr.get("season_info"):
                _d = dict(_d)
                _d["season_info"] = _ssr["season_info"]
        try:
            # ★ 2026-11-19 真机实证(见 TVBox 指南附录二 #19):
            #   预取分季用**更小预算**(3s 而非 9s)。真机日志: 用户点播时预取
            #   还在跑 `SEA ... fetch=9.04`, 把 CPU/带宽占满, 建会话从 0.50s
            #   涨到 3.87s。预取是锦上添花, 不值得占用户 9 秒。
            _st2 = []
            _ss = spider._hg_seasons(sid, _d, budget=9.0, status=_st2) or [(0, _d)]
            _ss_ok = bool(_st2 and _st2[0])
        except Exception:
            _ss = [(0, _d)]
            _ss_ok = False
        # ★ 2026-11-19: 预算 3.0 -> 9.0(让路已修好, 用户来了预取会主动收手)。
        #   原来 3s 探不完 9 季剧, 结果却被当完整缓存写进详情缓存并钉住 ——
        #   用户点开只看到 3~5 条线路。现在残缺结果不写详情缓存,
        #   用户路径会用完整预算重新探测。
        if _ss_ok:
            _hg_detail_mem_put(sid, _d, _ss)
            # ★ 2026-11-19: 预取侧补一次「按播放记录预热」。
            #   从榜单/首页点进来时, 详情已被预取写进内存缓存,
            #   detailContent 0.02s 就返回(hit=True), 详情页那段预热根本不会执行。
            #   趁用户还在榜单上滑的时候把账付掉(建会话 0.4~0.6s 完全隐形)。
            #   只预热**历史那一集**: 无记录时不做(首次进入走详情页那段的第 1 集预热);
            #   正在供流时也不做, 预取绝不能和用户抢带宽。
            try:
                _hvid = _hg_last_ep_get(str(sid))
                if _hvid and not int(_STREAM_STATE.get("serving") or 0):
                    _hpr = _ensure_registered_pair() or {}
                    _hcfg = {"device_id": _hpr.get("device_id") or "",
                             "install_id": _hpr.get("install_id") or ""}
                    _stream_session(_hvid, _hcfg, "1080")
                    _hg_sd("WARM-EP prefetch sid=%s vid=%s" % (
                        str(sid)[-8:], str(_hvid)[-8:]))
            except Exception:
                pass
    except Exception:
        pass
    finally:
        try:
            _HG_SF_DEPTH[0] -= 1
        except Exception:
            pass
        with _HG_SF_PRE_LOCK:
            _HG_SF_PRE_RUNNING[0] -= 1
        try:
            _ev = _HG_SF_EV.pop(str(sid), None)
            if _ev is not None:
                _ev.set()
        except Exception:
            pass
        try:
            _HG_SF_ACTIVE.pop(str(sid), None)
        except Exception:
            pass


def _hg_pq_worker(spider):
    """常驻预取 worker: 从全局队列取剧, _HG_PQ_CONC 路并发预取。空闲 90s 后退出。"""
    _last = time.time()
    try:
        # 预热「App 签名通道」: 冷启动后第一条 video_detail 要 1.32s, 多出来的全是
        # DNS+TLS+设备身份/签名初始化的冷账; 原实现只走 SSR(self.host), 没碰
        # api5-normal-*.fqnovel.com, 这笔账就被记在用户点开详情的那一下。
        try:
            _ensure_registered_pair()
        except Exception:
            pass
        _ex = concurrent.futures.ThreadPoolExecutor(max_workers=_HG_PQ_CONC)
        _pend = {}
        _last_hold = False
        try:
            while True:
                for _f in [x for x in list(_pend.keys()) if x.done()]:
                    try:
                        _pend.pop(_f, None)
                    except Exception:
                        pass
                # ★ 自适应并发: 用户 3s 内有真实请求 -> 降到 1 路让路,
                #   否则用满 _HG_PQ_CONC 路。用户空闲时预取全速, 用户点剧时让路。
                try:
                    _busy = (time.time() - float(_HG_USER_TS[0])) < _HG_SF_YIELD_WIN
                except Exception:
                    _busy = False
                # ★ 2026-11-19: 用户正在等详情 -> **0 路, 整个队列停消费**。
                #   原来只降到 1 路(_HG_PQ_CONC_BUSY), 但队列里还压着 20 多部剧,
                #   每部都在算签名/解析 JSON, 详情页仍被抢成 10s(空闲时 1.6s)。
                #   停消费不影响已算好的缓存: 详情返回后 worker 从队头继续。
                _hold = _hg_det_waiting()
                _maxc = 0 if _hold else (_HG_PQ_CONC_BUSY if _busy else _HG_PQ_CONC)
                if _hold != _last_hold:
                    _last_hold = _hold
                    _hg_sd("PQ hold=%d busy=%d conc=%d q=%d run=%d" % (
                        1 if _hold else 0, 1 if _busy else 0, _maxc,
                        len(_HG_PQ_QUEUE), len(_pend)))
                while len(_pend) < _maxc:
                    with _HG_PQ_LOCK:
                        # 从**队头**取: 新页面的剧插在队头, 用户当前最可能点的
                        # 那几部最先被算好详情+分季。
                        _sid = _HG_PQ_QUEUE.pop(0) if _HG_PQ_QUEUE else None
                    if _sid is None:
                        break
                    try:
                        _pend[_ex.submit(_hg_pq_one, spider, _sid)] = _sid
                        _last = time.time()
                    except Exception:
                        pass
                if not _pend:
                    if time.time() - _last > _HG_PQ_IDLE_EXIT:
                        with _HG_PQ_LOCK:
                            if not _HG_PQ_QUEUE:
                                _HG_PQ_WORKER[0] = None
                                return
                        _last = time.time()
                    try:
                        # ★ hold 期间短轮询: 详情一返回就读到新队列(最多晚 0.25s)
                        _HG_PQ_WAKE.wait(timeout=0.25 if _hold else 1.0)
                        _HG_PQ_WAKE.clear()
                    except Exception:
                        time.sleep(0.5)
                    continue
                time.sleep(0.2 if _hold else 0.05)
        finally:
            try:
                _ex.shutdown(wait=False)
            except Exception:
                pass
    except Exception:
        pass


def _hg_sf_warm(spider, vods, limit=8):
    """列表页后台预取: 把前 limit 部剧汇入全局预取队列(worker 常驻消费)。绝不阻塞调用方。"""
    try:
        todo = []
        seen = set()
        for _v in (vods or []):
            if not isinstance(_v, dict):
                continue
            _sid = str(_v.get("vod_id") or "").replace("hg-series-v1:", "")
            if _sid.isdigit() and _sid not in seen:
                seen.add(_sid)
                todo.append((_sid, str(_v.get("vod_name") or "")))
        todo = todo[:limit]
    except Exception:
        return
    if not todo:
        return
    _hg_pq_push(spider, todo)
_HG_SEASON_RE = re.compile(u"第\\s*([0-9]{1,3}|[一二三四五六七八九十]{1,3})\\s*[季部]")
# ★ 2026-11-22: 同 group_id 但标题不带「第N季」的篇名, 按用户确认的顺位补线路。
#   「魏家逆子成首辅分宗篇」(90集) 与半朝篇同 group_id 7655951352136207384,
#   站内无字面「第二季」, 用户确认为第二季 —— 只影响线路名/序号, 不改同组严格校验。
_HG_SEASON_ALIAS = {
    "7654933376318589977": 2,
}
# 标题结尾的裸数字也当季号（如「……我终于发达了7」），数字前不能紧跟数字，避免把年份 1980 当季号
_HG_TAIL_RE = re.compile(u"(?:[\\s·\\-—_：:.、]+)?(?<![0-9])([0-9]{1,3}|[一二三四五六七八九十]{1,3})\\s*$")
_HG_CN = u"零一二三四五六七八九十"
_HG_SEASON_ENABLED = True

# 本地流 HEVC / 无视频轨 检测与清晰度切换（解决「只有声音、无画面 / 黑屏缓冲」）
#   红果播放地址是 127.0.0.1 本地流, _codec.guard 的探针对回环地址直接放行、看不到真实编码,
#   所以在这里(会话已建好、moov 已知)直接判定视频轨编码, 命中 HEVC/无视频轨 时自动换到 AVC 清晰度。
#   同时把「冷建会话」从播放首字节路径挪到 playerContent(加载阶段), 消除黑屏一直缓冲。
# ============================================================================
_HG_FALLBACK_QS = ("1080", "720", "540", "480", "360")


# ★ 壳(OK影视/IJK/ExoPlayer)真正认得的视轨四字符码白名单。
#   bytevc2(bv62/bv02)是红果私有编码, 不在其中 —— 交出去就是「有声音没画面」。
_DECODABLE_ENTRIES = (b"hvc1", b"hev1", b"avc1", b"avc3")
_HG_BAD_FOURCC = (b"bv62", b"bv02", b"bvc2", b"bv60", b"bv61")


def _hg_tracks(moov) -> list:
    """按 size-walk 列出 moov 内每条轨: [(is_video, stsd_fourcc), ...]。

    用 bytes.find(C 速度)而不是逐字节 Python 循环 —— 短剧 moov 几十 KB,
    一次判定耗时可忽略; 逐字节版本在手机上会明显拖慢首播。
    """
    buf = bytes(moov)
    total = len(buf)
    out = []
    pos = 4
    while pos < total - 4:
        pos = buf.find(b"trak", pos)
        if pos < 0:
            break
        box_start = pos - 4
        if box_start < 0:
            break
        size = struct.unpack(">I", buf[box_start : box_start + 4])[0]
        if size == 1 and box_start + 16 <= total:
            size = struct.unpack(">Q", buf[box_start + 8 : box_start + 16])[0]
        if size < 8 or box_start + size > total:
            pos += 4
            continue
        end = box_start + size
        hdlr = buf.find(b"hdlr", pos + 4, end)
        # hdlr box: [size][hdlr][ver/flags 4][pre_defined 4][handler_type 4]
        is_video = bool(hdlr >= 0 and hdlr + 16 <= end
                        and buf[hdlr + 12 : hdlr + 16] == b"vide")
        stsd = buf.find(b"stsd", pos + 4, end)
        fourcc = b""
        # stsd box: [size][stsd][ver/flags 4][entry_count 4][entry_size 4][fourcc 4]
        if stsd >= 0 and stsd + 20 <= end:
            fourcc = buf[stsd + 16 : stsd + 20]
        out.append((is_video, fourcc))
        pos = end
    return out


def _hg_moov_fourcc(moov) -> bytes:
    """取**视轨** stsd 首条目的四字符码; 认不出返回 b""。

    必须按 trak 定位:trak 里音轨排在前面时, 直接取 moov 首个 stsd 会拿到 mp4a,
    把好端端的 hvc1 误判成「解不了」而白白丢掉整条线路。
    """
    fallback = b""
    try:
        tracks = _hg_tracks(moov)
    except Exception:
        return b""
    for is_video, fourcc in tracks:
        if is_video:
            return fourcc
        if not fallback:
            fallback = fourcc
    return fallback


def _moov_has_video_track(moov) -> bool:
    """moov 里是否存在 hdlr='vide' 的轨。没有视轨 = 只有声音, 绝不能交给播放器。"""
    try:
        tracks = _hg_tracks(moov)
    except Exception:
        return True
    if not tracks:
        # 一条 trak 都解析不出来时不敢判死, 交给后续解密/播放流程定夺
        return True
    return any(is_video for is_video, _ in tracks)


def _hg_video_codec(moov) -> str:
    """从(已还原的)moov 判定**视轨**编码:
    bytevc2 = 红果私有编码(bv62/bv02 等), 标准播放器无解码器 -> 只有声音无画面;
    hevc / avc = 标准可解; none = 无视频轨或不可解。"""
    fourcc = _hg_moov_fourcc(moov)
    if fourcc:
        if fourcc in _HG_BAD_FOURCC:
            return "bytevc2"
        if fourcc in (b"hvc1", b"hev1"):
            return "hevc"
        if fourcc in (b"avc1", b"avc3"):
            return "avc"
        return "none"
    d = bytes(moov)
    # ★ 视轨四字符码不可得(异常 moov): 退回整段扫描兜底。
    #   bytevc2 是红果 App 专属, ffmpeg/IJK/ExoPlayer 都没有对应解码器,
    #   表现正是「只有海报+声音、没有影像」。
    if d.find(b"bv62") >= 0 or d.find(b"bv02") >= 0 or d.find(b"bvc2") >= 0:
        return "bytevc2"
    if d.find(b"hvc1") >= 0 or d.find(b"hev1") >= 0:
        return "hevc"
    if d.find(b"avc1") >= 0 or d.find(b"avc3") >= 0:
        return "avc"
    return "none"


# ============================================================================
# ★ fallback_api 标准编码直通(2026-11-09 移植自参考版「弹幕 显季」修复版):
#   DASH 网页通道对每剧仅前 3 集免费, 第 4 集起锁定; 这些集若在 App 通道又是
#   bytevc2 私有编码就只剩声音。官网 play 模型里的 fallback_api 接口对全集开放,
#   按 codec_type=1 请求返回标准 hvc1/avc1 MP4(未加密), Range 原样直通即可出画面。
#   requests / urllib(_gget) 双路实现, 壳未带 requests 时同样可用。
# ============================================================================
_HG_PLAIN_UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
                "(KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36")
_HG_Q_TO_QTYPE = {"1080": "1", "720": "10", "540": "20", "480": "30", "360": "40"}
_HG_PLAIN_CACHE: "dict[str, Any]" = {}
_HG_PLAIN_TTL = 600.0


def _fallback_api_value(value: Any) -> str:
    """从 fallback_api 字段(可能是 URL/JSON 串/嵌套结构)里解出可用的 API 地址。"""
    if isinstance(value, Mapping):
        for _k in ("fallback_api", "url", "api", "data"):
            got = _fallback_api_value(value.get(_k))
            if got:
                return got
        return ""
    if isinstance(value, (list, tuple)):
        for _it in value:
            got = _fallback_api_value(_it)
            if got:
                return got
        return ""
    text = _text(value)
    if not text:
        return ""
    if text.startswith("{"):
        try:
            decoded = json.loads(text)
        except ValueError:
            return ""
        return _fallback_api_value(decoded) if decoded else ""
    return text if text.startswith("http") else ""


def _hg_entry_is_bytevc2(item: Any) -> bool:
    """单个清晰度条目是不是 ByteVC2(壳解不了, 会黑屏只有声音)。"""
    return isinstance(item, Mapping) and "bytevc2" in str(item.get("gear_des_key") or "")


def _hg_plain_fetch(url: str, headers=None, timeout: int = 8):
    if requests is not None:
        return requests.get(url, headers=dict(headers or {}), timeout=timeout)
    return _gget(url, headers=headers, timeout=timeout)


def _hg_plain_candidates(model: Mapping, quality: str = "1080") -> list:
    """fallback_api(codec_type=1) 的标准编码直链候选, 按清晰度优先级排序。
    只收非 bytevc2 且能解出地址的条目; 返回 [(url, size), ...]。"""
    if not isinstance(model, Mapping):
        return []
    fb = _fallback_api_value(model.get("fallback_api"))
    if not fb:
        return []
    api = re.sub(r"codec_type=\d+", "codec_type=1", fb)
    if "codec_type=" not in api:
        api = api + ("&" if "?" in api else "?") + "codec_type=1"
    j = None
    for _i in range(2):
        try:
            r = _hg_plain_fetch(api, headers={"User-Agent": APP_UA})
            if r.status_code == 200:
                j = r.json()
                if isinstance(j, Mapping):
                    break
        except Exception:
            j = None
        try:
            time.sleep(0.3)
        except Exception:
            pass
    if not isinstance(j, Mapping):
        return []
    data = j
    for key in ("video_info", "data"):
        if isinstance(data.get(key), Mapping):
            data = data[key]
    if isinstance(data.get("data"), Mapping):
        data = data["data"]
    raw_list = data.get("video_list") or {}
    items = (list(raw_list.values()) if isinstance(raw_list, Mapping)
             else [x for x in raw_list if isinstance(x, Mapping)])
    if not items:
        return []
    seed = _key_seed_from_model(data)
    first = _HG_Q_TO_QTYPE.get(str(quality), "1")
    order = [first] + [q for q in ("1", "10", "20", "30", "40") if q != first]
    out = []
    seen = set()
    for qt in order:
        for it in items:
            if not isinstance(it, Mapping) or _hg_entry_is_bytevc2(it):
                continue
            if str(it.get("quality_type") or "") != qt:
                continue
            raw = _text(it.get("main_url"))
            pick = raw
            if seed and raw and not raw.startswith("http"):
                try:
                    pick = _decrypt_spade_url(raw, seed) or raw
                except Exception:
                    pick = raw
            if not pick.startswith("http") or pick in seen:
                continue
            seen.add(pick)
            out.append((pick, _int(it.get("size") or 0)))
    return out


class _PlainSession:
    """直通会话: 上游是标准 hvc1/avc1 MP4(未加密), 按 Range 原样转发。"""

    def __init__(self, url: str, total: int) -> None:
        self.url = url
        self.total = int(total)
        self.created = time.time()

    def expired(self) -> bool:
        return time.time() - self.created > _HG_PLAIN_TTL

    def iter_range(self, start: int, end: int, chunk: int = 512 * 1024):
        position = start
        while position <= end:
            stop = min(end, position + chunk - 1)
            headers = {
                "Range": "bytes=%d-%d" % (position, stop),
                "User-Agent": MEDIA_UA,
                "Referer": "https://novel.snssdk.com/",
            }
            response = None
            if requests is not None:
                try:
                    response = requests.get(self.url, headers=headers, timeout=30,
                                            stream=True)
                except Exception:
                    response = None   # MarcoMovie 拒绝 stream=True → 走非流式兜底
                if response is not None:
                    try:
                        if response.status_code not in (200, 206):
                            raise HongguoPluginError(
                                "直通上游返回 %s" % response.status_code)
                        for block in response.iter_content(64 * 1024):
                            if block:
                                yield block
                    finally:
                        response.close()
            if response is None:
                resp = _gget(self.url, headers=headers, timeout=30)
                if resp.status_code not in (200, 206):
                    raise HongguoPluginError(
                        "直通上游返回 %s" % resp.status_code)
                if resp.content:
                    yield bytes(resp.content)
            position = stop + 1


def _hg_plain_session(model: Mapping, quality: str = "1080") -> Any:
    """挑一条确认是标准 hvc1/avc1、**带视轨**、且能按 Range 取中段(可 seek)的直通流。
    候选全验不过返回 None, 绝不把 bytevc2 或纯音轨丢给播放器。"""
    for url, size in _hg_plain_candidates(model, quality)[:3]:
        try:
            total, _moov_start, moov = _fetch_moov(url)
        except Exception:
            continue
        if not _moov_has_video_track(moov):
            continue
        if _hg_video_codec(moov) not in ("hevc", "avc"):
            continue
        mid = max((total or size) // 2, 1024)
        try:
            head = _hg_plain_fetch(
                url, headers={"Range": "bytes=%d-%d" % (mid, mid + 1023),
                              "User-Agent": MEDIA_UA})
            if head.status_code != 206:
                continue
        except Exception:
            continue
        return _PlainSession(url, total or size)
    return None


def _hg_plain_session_for(vid: str, quality: str = "1080") -> Any:
    """按集 vid 建 fallback_api 直通会话(带进程缓存), 供 _serve 在 DASH 锁定时兜底。"""
    key = "plain:%s:%s" % (vid, quality)
    hit = _HG_PLAIN_CACHE.get(key)
    if hit is not None and not hit.expired():
        return hit
    session = None
    try:
        config = {"device_id": "", "install_id": ""}
        try:
            pair = _ensure_registered_pair()
            if isinstance(pair, Mapping):
                config = dict(pair)
        except Exception:
            pass
        model = _video_model_cached(str(vid), config)
        if isinstance(model, Mapping) and model:
            session = _hg_plain_session(model, quality)
    except Exception:
        session = None
    if session is not None:
        _HG_PLAIN_CACHE[key] = session
        try:
            for _k in [k for k, v in _HG_PLAIN_CACHE.items() if v.expired()]:
                _HG_PLAIN_CACHE.pop(_k, None)
        except Exception:
            pass
    return session


# ============================================================================
# ★ 显季搜索修复(2026-11-09 移植自参考版): 官网搜索页已改客户端渲染, 旧 SSR 搜索
#   通道取不到数据 -> _hg_candidates 恒返回空, 兄弟季凑不齐, 多季剧永远单季不分线。
#   改走官网 XHR /api/search/result(带 ttwid 预热, requests/urllib 双路)。
# ★ 2026-11-11 连接超时优化(实测 detailContent 16s -> 目标 2~4s):
#   旧实现**每次调用**都新建 requests.Session 并先 GET 一遍官网首页拿 ttwid。
#   而 _hg_seasons 为一部多季剧要问 6~7 个关键词(每词还翻 2 页), 于是同一个详情页
#   发了 11 次首页 GET —— 实测其中 1 次 10.21s(冷 CDN), 光这一项就吃掉 16s 里的 11s,
#   TVBox 侧表现就是「详情页转圈 → 连接超时」。
#   改为: ① 进程内单例会话(keep-alive + cookie/ttwid 复用), 预热 15 分钟一次;
#         ② 结果按 (关键词, 页码) 缓存 10 分钟(空结果只缓存 45s, 抖动恢复后立刻能补);
#         ③ 单次超时 20s -> 8s, 预热 10s -> 6s, 主流程不再为一次抖动干等 20s。
# ============================================================================
_HG_SES_LOCK = threading.Lock()
_HG_SES = None                     # 复用的官网会话(带 ttwid cookie)
_HG_SES_TS = 0.0                   # 上次预热成功时间
_HG_SES_TTL = 900.0                # ttwid 复用时长
_HG_SEARCH_CACHE: dict = {}        # (key, page) -> (ts, data)
_HG_SEARCH_TTL = 600.0             # 有结果的查询缓存
_HG_SEARCH_MISS_TTL = 45.0         # 空结果缓存(短期, 抗抖动又不钉死)
_HG_SEARCH_T = 8                   # 单次搜索请求超时
_HG_SEARCH_FLIGHT: dict = {}       # (key,page) -> Event, 同一查询单飞
_HG_SEARCH_FLIGHT_LOCK = threading.Lock()
_HG_WARM_T = 6                     # ttwid 预热超时
_HG_OPENER = None                  # 无 requests 时的 urllib 备用会话


def _hg_plain_ses():
    """进程内单例官网会话; 只在新会话或 ttwid 过期时预热一次首页。"""
    global _HG_SES, _HG_SES_TS
    if requests is None:
        return None
    with _HG_SES_LOCK:
        if _HG_SES is not None and time.time() - _HG_SES_TS < _HG_SES_TTL:
            return _HG_SES
        ses = _HG_SES
        if ses is None:
            try:
                ses = requests.Session()
                ses.trust_env = False
                ses.headers.update({
                    "User-Agent": _HG_PLAIN_UA,
                    "Accept": "application/json, text/plain, */*",
                    "Referer": SITE + "/",
                })
            except Exception:
                return None
        _HG_SES = ses
        try:
            ses.get(SITE + "/", timeout=_HG_WARM_T)   # 缺 ttwid 上游只回空列表
            _HG_SES_TS = time.time()
        except Exception:
            # 预热失败: 60s 后再试, 期间会话照用(可能已有旧 cookie)
            _HG_SES_TS = time.time() - _HG_SES_TTL + 60.0
        return ses


def _hg_plain_opener():
    global _HG_OPENER
    if _HG_OPENER is not None:
        return _HG_OPENER
    cj = http.cookiejar.CookieJar()
    op = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(cj))
    op.addheaders = [("User-Agent", _HG_PLAIN_UA), ("Referer", SITE + "/")]
    try:
        op.open(SITE + "/", timeout=_HG_WARM_T)
    except Exception:
        pass
    _HG_OPENER = op
    return op


def _hg_search_api_v2(key: str, page: int = 1) -> dict:
    _hg_sf_yield_check()      # 预取线程让路
    empty = {"searchList": [], "hasMore": False}
    key = str(key or "").strip()
    if not key:
        return empty
    try:
        page = max(1, int(page or 1))
    except (TypeError, ValueError):
        page = 1
    ck = (key, page)
    hit = _HG_SEARCH_CACHE.get(ck)
    if hit:
        ttl = _HG_SEARCH_TTL if (hit[1].get("searchList") if isinstance(hit[1], dict) else False) \
            else _HG_SEARCH_MISS_TTL
        if time.time() - hit[0] < ttl:
            return hit[1]
    # ★ 2026-11-18 单飞(真机实测: 详情页与预取会同时问同一个关键词, 两边各发一次请求,
    #   冷查询 1.3s 变成 1.79s 还互相挤带宽)。同一 (关键词,页码) 只让一个线程发请求,
    #   其它线程等它的结果; 这样"并行预热搜索"才真的省时间, 而不是加倍请求。
    with _HG_SEARCH_FLIGHT_LOCK:
        _ev = _HG_SEARCH_FLIGHT.get(ck)
        _leader = _ev is None
        if _leader:
            _ev = threading.Event()
            _HG_SEARCH_FLIGHT[ck] = _ev
    if not _leader:
        try:
            _ev.wait(timeout=_HG_SEARCH_T + 3.0)
        except Exception:
            pass
        hit = _HG_SEARCH_CACHE.get(ck)
        return hit[1] if hit else empty
    try:
        return _hg_search_fetch(ck, key, page, empty)
    finally:
        _HG_SEARCH_FLIGHT.pop(ck, None)
        try:
            _ev.set()
        except Exception:
            pass


def _hg_search_fetch(ck, key: str, page: int, empty: dict) -> dict:
    url = SITE + "/api/search/result"
    q = urlencode({"aid": "8662", "query": key, "page": str(page)})
    data = None
    for _try in range(2):  # 空结果重试一次, 抗瞬时抖动/限流
        try:
            ses = _hg_plain_ses()
            if ses is not None:
                r = ses.get(url + "?" + q, timeout=_HG_SEARCH_T)
                data = r.json() if r.status_code == 200 else None
            else:
                resp = _hg_plain_opener().open(url + "?" + q, timeout=_HG_SEARCH_T)
                raw = resp.read()
                resp.close()
                data = json.loads(raw.decode("utf-8", "replace"), strict=False)
            rows = data.get("searchList") if isinstance(data, dict) else None
            rows = rows if isinstance(rows, list) else []
            if rows:
                out = {"searchList": rows,
                       "hasMore": bool(isinstance(data, dict) and data.get("hasMore"))}
                if len(_HG_SEARCH_CACHE) > 240:      # 控制内存: 清掉最早的一半
                    for _k in list(_HG_SEARCH_CACHE.keys())[:120]:
                        _HG_SEARCH_CACHE.pop(_k, None)
                _HG_SEARCH_CACHE[ck] = (time.time(), out)
                return out
            if _try:                                  # 第二轮仍空 -> 认命, 但只缓存 45s
                break
        except Exception:
            pass
        try:
            time.sleep(0.25)
        except Exception:
            pass
    _HG_SEARCH_CACHE[ck] = (time.time(), empty)
    return empty


def _hg_candidates_v2(self, kw, pages=2, deadline=None):
    """站内搜索取候选 (sid, name) - 修复版: XHR 接口 + hasMore 翻页。

    ★ 2026-11-18 首屏提速: 翻页改为**并发**。真机埋点显示分季阶段 3.86s 里最贵的是
      搜索 —— 热门词(基名)单页只要 0.15s, 但冷门词/带季号的探测词单页要 1.0~1.3s,
      原来两页串行就直接 2s+。并发取两页把这段压成 "最慢一页" 的时间。
    """
    out = []
    seen = set()
    total_pages = pages or 1

    def _fetch_page(pg):
        if deadline is not None and time.time() > deadline:
            return None
        try:
            return _hg_search_api_v2(kw, pg)
        except Exception:
            return None

    datas = []
    if total_pages <= 1:
        datas.append(_fetch_page(1))
    else:
        _ex = concurrent.futures.ThreadPoolExecutor(max_workers=total_pages)
        try:
            _futs = [_ex.submit(_fetch_page, pg) for pg in range(1, total_pages + 1)]
            _budget = 8.0 if deadline is None else max(0.5, deadline - time.time())
            _done, _ = concurrent.futures.wait(_futs, timeout=_budget)
            for _f in _futs:
                if _f in _done:
                    try:
                        datas.append(_f.result(timeout=0.1))
                    except Exception:
                        datas.append(None)
        finally:
            try:
                _ex.shutdown(wait=False, cancel_futures=True)
            except TypeError:
                _ex.shutdown(wait=False)

    for d in datas:
        if not isinstance(d, Mapping):
            continue
        for it in (d.get("searchList") or []):
            if not isinstance(it, dict):
                continue
            vd = it.get("video_data") if isinstance(it.get("video_data"), dict) else it
            sid = str(vd.get("series_id") or it.get("series_id") or "")
            if not sid.isdigit() or sid in seen:
                continue
            seen.add(sid)
            out.append((sid, str(it.get("name") or vd.get("series_title") or "")))
            if len(out) >= 40:
                return out
    return out


Spider._hg_candidates = _hg_candidates_v2  # 覆盖旧 SSR 搜索(搜索页已无 SSR 数据)


def _hg_pick_quality(spider, vid, did, iid, q, host, result):
    """判定本集视频轨编码; 若为 HEVC / 无视频轨 / 不可解, 尝试切换到其它 AVC 清晰度。
    返回 (did, iid, q, is_clear)。is_clear=True 表示走 360 公开直链明文代理。"""

    def _build(qq, dd, ii):
        if qq == "360":
            pub = "%s/video/public/%s/360p.mp4" % (host, vid)
            if spider._public_360_full(pub):
                return _clear_session(vid, host), True
        return _stream_session(vid, {"device_id": dd, "install_id": ii}, qq), False

    def _codec_of(sess):
        try:
            return _hg_video_codec(sess.moov_plain)
        except Exception:
            return "unknown"

    try:
        global _HG_LAST_SIGN_ERR
        _HG_LAST_SIGN_ERR = ""
        sess, is_clear = _build(q, did, iid)
    except Exception as _e:  # noqa: BLE001 - 签名/探测失败需记录原因便于诊断
        _HG_LAST_SIGN_ERR = "签名/取播放模型失败: %r" % (_e,)
        # 签名/探测失败: 维持原清晰度, 交给 _serve 重试(不劣化原有行为)
        return did, iid, q, False
    codec = _codec_of(sess)
    if codec in ("hevc", "none", "unknown"):
        tried = {q}
        for q2 in _HG_FALLBACK_QS:
            if q2 == q or q2 in tried:
                continue
            tried.add(q2)
            d2, i2 = _fresh_devices()
            try:
                s2, c2_clear = _build(q2, d2, i2)
            except Exception:
                continue
            if _codec_of(s2) == "avc":
                result["msg"] = (
                    "本集 %s 清晰度为 %s（设备无法硬解，只有声音无画面），已自动切换至 %s"
                    % (q, "HEVC 编码" if codec == "hevc" else "无视频轨/无法解码", q2)
                )
                return d2, i2, q2, c2_clear
            if len(tried) >= 3:  # 至多试 2 个备选, 避免 HEVC 全集反复签名拖慢首播
                break
        if codec == "hevc":
            result["msg"] = "该集为 HEVC 编码，当前设备无法硬解（只有声音、无画面），请换设备或清晰度"
    return did, iid, q, is_clear

# ============================================================================
# [自动补丁] 播放线路按实测分辨率/码率排序：3840 > 1920 > 1280 > 1080 > ...
#   1. master m3u8 -> 读 RESOLUTION / BANDWIDTH（最准）
#   2. 媒体列表 m3u8 -> 首片体积 / 时长 估算码率（加密分片同样有效）
#   3. 以上都拿不到 -> 按线路名关键词兜底（4K/蓝光/1080P/720P...）
#   探测并发执行、单条 4s 超时、整体 7s 封顶、结果内存缓存；任何异常自动回退原顺序。
# ============================================================================
_LQ_UA = ('Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 '
          '(KHTML, like Gecko) Chrome/126.0.0.0 Safari/537.36')
_LQ_CACHE = {}
_LQ_TIERS = (3840, 1920, 1280, 1080, 854, 720, 640, 480)

def _lq_urlopen(url, headers=None, timeout=4, n=131072):
    import ssl
    from urllib.request import Request, urlopen, HTTPSHandler, build_opener
    h = {'User-Agent': _LQ_UA}
    if headers:
        try:
            h.update({str(k): str(v) for k, v in headers.items()})
        except Exception:
            pass
    try:
        ctx = ssl._create_unverified_context()
        op = build_opener(HTTPSHandler(context=ctx))
    except Exception:
        op = None
    req = Request(url, headers=h)
    r = op.open(req, timeout=timeout) if op else urlopen(req, timeout=timeout)
    try:
        return r, r.read(n)
    finally:
        try:
            r.close()
        except Exception:
            pass

def _lq_size(url, headers=None, timeout=4):
    """只求分片总字节数：Range 优先，不行再退普通 GET（只读少量就断开）。"""
    import re as _re
    h = {'User-Agent': _LQ_UA, 'Range': 'bytes=0-1023'}
    if headers:
        try:
            h.update({str(k): str(v) for k, v in headers.items()})
        except Exception:
            pass
    for _ in range(2):
        try:
            r, b = _lq_urlopen(url, h, timeout, 1024)
            cr = r.headers.get('Content-Range') or ''
            m = _re.search(r'/(\d+)\s*$', cr)
            if m:
                return int(m.group(1))
            try:
                v = int(r.headers.get('Content-Length') or 0)
            except Exception:
                v = 0
            if v > 0:
                return v
        except Exception:
            pass
    try:
        h2 = {'User-Agent': _LQ_UA}
        if headers:
            try:
                h2.update({str(k): str(v) for k, v in headers.items()})
            except Exception:
                pass
        r, b = _lq_urlopen(url, h2, timeout, 1024)
        return int(r.headers.get('Content-Length') or 0)
    except Exception:
        return 0

class _lqBR(object):
    """位读取器（exp-golomb 解析 SPS 用）"""

    def __init__(self, b):
        self.b = b
        self.p = 0

    def bit(self):
        i = self.p >> 3
        if i >= len(self.b):
            raise EOFError
        v = (self.b[i] >> (7 - (self.p & 7))) & 1
        self.p += 1
        return v

    def u(self, n):
        v = 0
        for _ in range(n):
            v = (v << 1) | self.bit()
        return v

    def ue(self):
        z = 0
        while self.bit() == 0:
            z += 1
            if z > 32:
                raise EOFError
        return 0 if z == 0 else (1 << z) - 1 + self.u(z)

    def se(self):
        k = self.ue()
        return (k + 1) // 2 if k % 2 else -(k // 2)

def _lq_derbsp(b):
    out = bytearray()
    i, n = 0, len(b)
    while i < n:
        if i + 2 < n and b[i] == 0 and b[i + 1] == 0 and b[i + 2] == 3:
            out += b[i:i + 2]
            i += 3
        else:
            out.append(b[i])
            i += 1
    return bytes(out)

def _lq_avc_size(b):
    """H.264 SPS（去掉起始码与 nal header）-> (width, height)"""
    try:
        br = _lqBR(_lq_derbsp(b))
        prof = br.u(8)
        br.u(8)
        br.u(8)
        br.ue()
        chroma = 1
        if prof in (100, 110, 122, 244, 44, 83, 86, 118, 128, 138, 139, 134, 135):
            chroma = br.ue()
            if chroma == 3:
                br.u(1)
            br.ue()
            br.ue()
            br.u(1)
            if br.u(1):
                for i in range(8 if chroma != 3 else 12):
                    if br.u(1):
                        last = nxt = 8
                        for _ in range(16 if i < 6 else 64):
                            if nxt != 0:
                                nxt = (last + br.se() + 256) % 256
                            last = nxt if nxt != 0 else last
        br.ue()
        poc = br.ue()
        if poc == 0:
            br.ue()
        elif poc == 1:
            br.u(1)
            br.se()
            br.se()
            for _ in range(br.ue()):
                br.se()
        br.ue()
        br.u(1)
        wmb = br.ue() + 1
        hmb = br.ue() + 1
        fmo = br.u(1)
        if not fmo:
            br.u(1)
        br.u(1)
        cl = cr = ct = cb = 0
        if br.u(1):
            cl, cr, ct, cb = br.ue(), br.ue(), br.ue(), br.ue()
        cx = 1 if chroma == 0 or chroma == 3 else 2
        cy = (2 - fmo) * (2 if chroma < 3 else 1)
        return max(wmb * 16 - (cl + cr) * cx, 0), max((2 - fmo) * hmb * 16 - (ct + cb) * cy, 0)
    except Exception:
        return None

def _lq_sniff(buf):
    """TS 分片里找分辨率：返回 (w, h, codec)；H.265 只识别不解码 SPS"""
    for pat, off in ((b'\x00\x00\x00\x01', 4), (b'\x00\x00\x01', 3)):
        i = buf.find(pat + b'\x67')
        if i >= 0:
            r = _lq_avc_size(bytes(buf[i + off + 1:i + off + 65]))
            if r and 200 < r[0] < 9000:
                return (r[0], r[1], 'AVC')
    if b'\x00\x00\x00\x01\x40' in buf or b'\x00\x00\x01\x40' in buf:
        return (0, 0, 'HEVC')
    return None

def _lq_probe(url, headers=None):
    """探测播放地址：返回 (width, bandwidth, bps_est, codec)
    master m3u8 -> RESOLUTION；媒体列表 -> 抓首片解 SPS；都不行 -> 用分片体积估码率。"""
    import re as _re
    try:
        r, body = _lq_urlopen(url, headers, 3, 49152)
        txt = body.decode('utf-8', 'ignore')
    except Exception:
        return (0, 0, 0, '')
    w = bw = bps = 0
    res = _re.findall(r'RESOLUTION=(\d+)x(\d+)', txt)
    bws = _re.findall(r'BANDWIDTH=(\d+)', txt)
    if res:
        w = max(int(a) for a, b in res)
    if bws:
        bw = max(int(x) for x in bws)
    if w or bw:
        return (w, bw, bw, '')
    codec = ''
    if txt.lstrip().startswith('#EXTM3U'):
        base = url.rsplit('/', 1)[0] + '/'
        segs = [l.strip() for l in txt.splitlines() if l.strip() and not l.startswith('#')]
        segs = [s if s.startswith('http') else base + s for s in segs]
        durs = [float(x) for x in _re.findall(r'#EXTINF:([0-9.]+)', txt)]
        d = durs[0] if durs and durs[0] > 0 else 10.0
        if segs:
            if '#EXT-X-KEY' in txt:
                # 加密分片解不出 SPS，只取体积估码率
                sz = _lq_size(segs[0], headers)
                if sz > 0:
                    bps = int(sz * 8 / d)
            else:
                # 一次请求同时拿：分片总体积(响应头) + 前 32KB(解 SPS)
                try:
                    r2, tb = _lq_urlopen(segs[0], headers, 3, 32768)
                    cr = r2.headers.get('Content-Range') or ''
                    m = _re.search(r'/(\d+)\s*$', cr)
                    sz = int(m.group(1)) if m else int(r2.headers.get('Content-Length') or 0)
                    if sz > 0:
                        bps = int(sz * 8 / d)
                    sn = _lq_sniff(bytes(tb))
                    if sn:
                        w, codec = sn[0], sn[2]
                except Exception:
                    pass
    return (w, bw, bps, codec)

def _lq_snap(w):
    """实测宽度吸附到档位：3840 > 1920 > 1280 > 1080 > ..."""
    if w >= 3000:
        return 3840
    if w >= 1500:
        return 1920
    if w >= 1150:
        return 1280
    if w >= 900:
        return 1080
    for t in _LQ_TIERS:
        if w >= t:
            return t
    return 0

def _lq_tier_by_bps(bps):
    """实测校准：真 4K 线路 2.3~3.3 Mbps，1080P 约 1.2~1.4 Mbps，720P 约 0.6~1 Mbps"""
    if bps >= 2000000:
        return 3840
    if bps >= 1200000:
        return 1920
    if bps >= 600000:
        return 1280
    return 1080

def _lq_name_tier(name, raw=False):
    """线路名兜底档位。raw=True 时给原始（偏乐观）档位，用于同档内的次级比较。
    实测证明"名字带4K"大量名不副实（如「超级无敌4K」实测仅 1280x534），
    因此兜底时把 4K 名称降一档到 1920，避免假 4K 压住真 4K。"""
    import re as _re
    s = (name or '')
    if _re.search(r'(4K|2160|UHD|3840|原盘)', s, _re.I):
        return 3840 if raw else 1920
    if _re.search(r'(1080\s*[pPiI]|1920|超清|BD|蓝光)', s, _re.I):
        return 1920
    if _re.search(r'(720\s*[pPiI]|1280|高清)', s, _re.I):
        return 1280
    if _re.search(r'(1080|540|标清|流畅)', s, _re.I):
        return 1080
    return 0

def _lq_tier_by_name(name):
    return _lq_name_tier(name, False)

def _lq_metric(w, bw, bps):
    """统一量纲 0~1，供同档位内比较"""
    if w:
        return min(w, 3840) / 3840.0
    if bps:
        return min(bps, 20000000) / 20000000.0
    if bw:
        return min(bw, 20000000) / 20000000.0
    return 0.0

def _lq_key(name, w=0, bw=0, bps=0, codec='', np=0):
    """越小越靠前：(档位序号, 无实测=1, -质量分, -名称原始档位分)
    —— 有实测数据的线路优先于只靠名字猜的线路。
    H.265 线路解析不到 SPS（位解析成本高），改为信任线路名（HEVC+4K 基本就是真 4K）。"""
    has = 1 if (w or bps or bw or codec) else 0
    if w:
        tier = _lq_snap(w)
    elif codec == 'HEVC':
        tier = _lq_name_tier(name, True)
    elif bps:
        tier = _lq_tier_by_bps(bps)
    elif bw:
        tier = _lq_tier_by_bps(bw)
    else:
        tier = _lq_tier_by_name(name)
    try:
        ti = _LQ_TIERS.index(tier) if tier in _LQ_TIERS else 99
    except Exception:
        ti = 99
    # 第 1 键：需要解析(parse!=0)的线路一律排在免解析直链之后，
    # 避免默认播放第一条就去走解析站 -> 解析失败
    return (1 if np else 0, ti, 0 if has else 1, -_lq_metric(w, bw, bps),
            -_lq_name_tier(name, True) / 3840.0)

def _lq_sort(sp, frms, urls):
    """按实测档位重排线路（并发探测，失败保持原相对顺序）"""
    import threading
    n = min(len(frms), len(urls))
    if n < 2:
        return frms, urls
    info = [{'w': 0, 'bw': 0, 'bps': 0, 'codec': '', 'np': 0} for _ in range(n)]

    def work(i):
        try:
            play = (urls[i].split('#')[0].split('$')[-1]).strip()
            if not play:
                return
            ck = (frms[i], play)
            if ck in _LQ_CACHE:
                for _k in ('w', 'bw', 'bps', 'codec', 'np'):
                    info[i][_k] = _LQ_CACHE[ck].get(_k, info[i].get(_k, 0))
                return
            p = sp.playerContent(frms[i], play, [])
            if not isinstance(p, dict):
                return
            if p.get('parse') != 0:
                info[i]['np'] = 1        # 需要解析/嗅探的线路，排序时降到直链之后
                return
            u = p.get('url') or ''
            if not isinstance(u, str) or not u.startswith('http') or '127.0.0.1' in u:
                return
            w, bw, bps, cd = _lq_probe(u, p.get('header'))
            # 逐字段赋值，绝不能整体替换 info[i]（会把 'np' 键弄丢 -> KeyError）
            info[i]['w'], info[i]['bw'] = w, bw
            info[i]['bps'], info[i]['codec'] = bps, cd
            info[i]['np'] = 0
            _LQ_CACHE[ck] = dict(info[i])
        except Exception:
            pass

    import time as _lq_time
    # 只对"名称档位"最高的前 6 条做实测（真 4K 一般名字就带 4K，必在探测范围内），
    # 其余按名称档位排在后面，避免线路多时详情等太久
    cand = sorted(range(n), key=lambda i: (-_lq_name_tier(frms[i], True), i))[:6]
    ths = []
    for i in cand:
        t = threading.Thread(target=work, args=(i,))
        t.daemon = True
        try:
            t.start()
            ths.append(t)
        except Exception:
            work(i)
    # 总时限 3.5 秒（不是每线程各 3.5 秒），超时未返回的线路自动回退到名称档位
    _lq_dl = _lq_time.time() + 3.5
    for t in ths:
        t.join(max(0.05, _lq_dl - _lq_time.time()))
    keys = [_lq_key(frms[i], info[i].get('w', 0), info[i].get('bw', 0),
                    info[i].get('bps', 0), info[i].get('codec', ''),
                    info[i].get('np', 0)) for i in range(n)]
    order = sorted(range(n), key=lambda i: (keys[i], i))
    return [frms[i] for i in order], [urls[i] for i in order]

import json as _lq_json
import os as _lq_os
import tempfile as _lq_tempfile
import threading as _lq_threading

# ----------------------------------------------------------------------------
# 2026-12-26 详情提速重构：详情同步路径零网络探测
# 旧版 _lq_apply → _lq_sort 在详情返回前同步并发探测 6 条线路，实测「爱奇艺」
# 线路 playerContent 单独 2.72s，把详情从原始接口 0.43s 拖到 3.22s（总时限 3.5s）。
# 现改为：① 按「磁盘持久化的实测画质缓存 + 静态线路信誉档位」立即排序，详情零等待；
# ② 只把未缓存的前 3 条高价值候选交给 daemon 线程后台探测，结果写磁盘缓存
#    （tempdir/xpg_lq_cache.json，按线路名，TTL 7 天），后续任何剧集直接命中。
# ----------------------------------------------------------------------------
_LQ_DISK_CACHE = _lq_os.path.join(_lq_tempfile.gettempdir(), 'lq_cache_b1f550ed.json')
_LQ_DISK_TTL = 7 * 86400
_LQ_DISK_LOCK = _lq_threading.Lock()
_LQ_BG_MIN = 3
_LQ_BG_DL = 2.0
# 静态信誉档位（2026-12-26 多条详情实测：zijian/fym 真高码率，Ksvideo/bytedance 常假 4K）
_LQ_SRC_RANK = (
    ('zijianm3u8', 3840), ('fym3u8', 3840), ('bfzym3u8', 1920),
    ('ksvideo', 1280), ('bytedance', 1280),
)


def _lq_disk_load():
    try:
        with _LQ_DISK_LOCK:
            now = __import__("time").time()
            if _lq_os.path.exists(_LQ_DISK_CACHE):
                d = _lq_json.load(open(_LQ_DISK_CACHE, encoding='utf-8'))
                items = d.get('items') or {}
                if isinstance(items, dict):
                    return {k: v for k, v in items.items()
                            if isinstance(v, dict) and now - float(v.get('ts') or 0) < _LQ_DISK_TTL}
    except Exception:
        pass
    return {}


_LQ_DISK = _lq_disk_load()


def _lq_disk_get(name):
    return _LQ_DISK.get(str(name or ''))


def _lq_disk_put(name, info):
    try:
        with _LQ_DISK_LOCK:
            _LQ_DISK[str(name or '')] = dict(info)
            tmp = _LQ_DISK_CACHE + '.tmp'
            with open(tmp, 'w', encoding='utf-8') as f:
                _lq_json.dump({'items': _LQ_DISK}, f)
            _lq_os.replace(tmp, _LQ_DISK_CACHE)
    except Exception:
        pass


def _lq_static_tier(name):
    low = str(name or '').lower()
    for src, tier in _LQ_SRC_RANK:
        if src in low:
            return tier
    # 未知来源按名称档位兜底，无关键词取中性 1920，避免被压到末位
    return _lq_name_tier(name, True) or 1920


def _lq_static_key(name):
    """越小越靠前：实测缓存 > 静态信誉档位 > 名称原始档位（与 _lq_key 同 5 元组口径）"""
    info = _lq_disk_get(name)
    if info:
        return _lq_key(name, info.get('w', 0), info.get('bw', 0),
                       info.get('bps', 0), info.get('codec', ''), info.get('np', 0))
    tier = _lq_static_tier(name)
    try:
        ti = _LQ_TIERS.index(tier) if tier in _LQ_TIERS else 99
    except Exception:
        ti = 99
    return (0, ti, 1, 0.0, -_lq_name_tier(name, True) / 3840.0)


def _lq_bg_probe(sp, frms, urls):
    """后台探测未缓存的高价值线路，不阻塞详情返回"""
    try:
        todo = []
        for i, name in enumerate(frms):
            if _lq_disk_get(name) is not None:
                continue
            play = (urls[i].split('#')[0].split('$')[-1]).strip()
            if play:
                todo.append((i, name, play))
        todo.sort(key=lambda x: (-_lq_static_tier(x[1]), x[0]))
        todo = todo[:_LQ_BG_MIN]
        if not todo:
            return

        def work():
            dl = __import__("time").time() + _LQ_BG_DL
            for _i, name, play in todo:
                if __import__("time").time() > dl:
                    break
                try:
                    p = sp.playerContent(name, play, [])
                    if not isinstance(p, dict) or p.get('parse') != 0:
                        continue
                    u = p.get('url') or ''
                    if not isinstance(u, str) or not u.startswith('http') or '127.0.0.1' in u:
                        continue
                    w, bw, bps, cd = _lq_probe(u, p.get('header'))
                    info = {'w': w, 'bw': bw, 'bps': bps, 'codec': cd, 'np': 0, 'ts': __import__("time").time()}
                    _lq_disk_put(name, info)
                    _LQ_CACHE[(name, play)] = info
                except Exception:
                    continue

        _lq_threading.Thread(target=work, daemon=True).start()
    except Exception:
        pass


def _lq_apply(sp, result):
    if not isinstance(result, dict):
        return result
    lst = result.get('list') or []
    for v in lst:
        try:
            f = v.get('vod_play_from') or ''
            u = v.get('vod_play_url') or ''
            if '$$$' not in f or '$$$' not in u:
                continue
            # 不能用 if x 过滤空段：某条线路没集数时会让「线路名」与「播放值」整体错位，
            # 播放时拿到别的线路的值 -> 解析失败。必须原样切分且要求两段数量相等。
            frms = f.split('$$$')
            urls = u.split('$$$')
            if len(frms) != len(urls):
                continue
            order = sorted(range(len(frms)), key=lambda i: (_lq_static_key(frms[i]), i))
            nf = [frms[i] for i in order]
            nu = [urls[i] for i in order]
            v['vod_play_from'] = '$$$'.join(nf)
            v['vod_play_url'] = '$$$'.join(nu)
            _lq_bg_probe(sp, nf, nu)
        except Exception:
            continue
    return result
try:
    _lq_orig = Spider.detailContent

    def _lq_detailContent(self, ids, _o=_lq_orig):
        r = _o(self, ids)
        try:
            return _lq_apply(self, r)
        except Exception:
            return r

    Spider.detailContent = _lq_detailContent
except Exception:
    pass
# ======================= [自动补丁结束] 线路按码率排序 =======================

# ============================================================================
# [自动补丁] HEVC 换线保护 _HX_HEVC_GUARD
# ----------------------------------------------------------------------------
# 症状：某条线路只有声音、画面 320x240 黑屏 —— 视频轨是 HEVC(H.265)，设备不支持硬解。
# 做法：播放前看流头部（TS 解 PMT / MP4-MKV 看容器头，见 py/_codec.py），
#       命中 HEVC 就改播同集其它线路；探测失败或全线 HEVC 时原样返回，绝不误杀。
# 关闭：把 _codec.SKIP_HEVC 置 0；卸载：删掉本段即可（不改动任何原有代码）。
# ============================================================================
def _hx_install_guard():
    try:
        import _codec as _cx
    except Exception:
        return
    try:
        _sp = Spider
        _d0 = _sp.detailContent
        _p0 = _sp.playerContent
    except Exception:
        return
    if getattr(_sp, "_hx_guarded", False):
        return

    def _hx_scope(self):
        try:
            return str(self.__class__.__module__)
        except Exception:
            return ""

    def _hx_detail(self, *a, **kw):
        r = _d0(self, *a, **kw)
        try:
            _cx.remember(r, _hx_scope(self))
        except Exception:
            pass
        return r

    def _hx_raw(self, f, i):
        try:
            return _p0(self, f, i)
        except TypeError:
            return _p0(self, f, i, None)

    def _hx_play(self, *a, **kw):
        r = _p0(self, *a, **kw)
        try:
            f = a[0] if a else kw.get("flag")
            i = a[1] if len(a) > 1 else kw.get("id")
            r = _cx.guard(r, f, i, lambda f2, i2: _hx_raw(self, f2, i2),
                          scope=_hx_scope(self))
        except Exception:
            pass
        return r

    _sp.detailContent = _hx_detail
    _sp.playerContent = _hx_play
    _sp._hx_guarded = True


_hx_install_guard()

# ============ 播放线路统一后处理 (2026-10-31 / 2026-11-09 多季豁免) ============
# 规则(见 _playlines.py): 4K > 2K > 1080P > 720P 置顶排序; 线路数 > 5 时
# 只保留 5 条优选(高分辨率/高码率/可播), 低分辨率、低速、死链删除;
# 腾讯/爱奇艺/优酷/芒果/bilibili 线路不参与 5 条配额, 始终保留。
def _playlines_hook():
    try:
        import _playlines as _pl
        try:
            base = Spider.detailContent
        except Exception:
            return
        if getattr(Spider, "_pl_hooked", False):
            return

        def detail(self, *a, **kw):
            r = base(self, *a, **kw)
            try:
                for vod in ((r or {}).get("list") or []):
                    if not isinstance(vod, dict):
                        continue
                    pfs = str(vod.get("vod_play_from") or "").split("$$$")
                    pfs = [x for x in pfs if x]
                    # ★ 多季线路豁免(2026-11-09): 每季一条「第N季 超清」, 超过
                    #   MAX_LINES(5) 时共享模块会把靠后的季整条裁掉 -> 多季剧丢季。
                    #   多季线路由本源的显季逻辑排序(当前季固定第一), 不参加裁剪;
                    #   单季 5 档画质仍走共享模块排序/裁剪, 行为不变。
                    if len(pfs) > _pl.MAX_LINES and all("季 超清" in x for x in pfs):
                        continue
                    _pl.process(vod, self)
            except Exception:
                pass
            return r

        Spider.detailContent = detail
        Spider._pl_hooked = True
    except Exception:
        pass


_playlines_hook()
