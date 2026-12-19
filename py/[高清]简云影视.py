# ==================== 内联依赖 BEGIN (vendor_inline) ====================
# 本段由 D:/tmp/vendor_inline.py 自动生成，请勿手改。
# 作用：把 py/<模块>.py 原文注册进 sys.modules，等价于本地 import，
#      脚本可单文件搬走（缺同目录 .py 也能跑，功能不降级）。
# 涉及的模块：_net, _codec, _playcache, _playlines, _safe_api

import sys as _v_sys
import types as _v_types


def _v_reg(_v_name, _v_src):
    _v_m = _v_sys.modules.get(_v_name)
    if _v_m is not None:
        return _v_m
    _v_m = _v_types.ModuleType(_v_name)
    _v_m.__dict__["__file__"] = "<inline:%s>" % _v_name
    exec(compile(_v_src, "<inline %s>" % _v_name, "exec"), _v_m.__dict__)
    _v_sys.modules[_v_name] = _v_m
    return _v_m


# ---- inline _net.py  (md5 a7e63066, 141 行) ----
_v_reg('_net', r'''# -*- coding: utf-8 -*-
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
# ★2026-12-19 兼容精简 requests(模拟器 Native CPython 无 requests.exceptions 属性):
#   原 requests.exceptions.Timeout 会在导入期抛 AttributeError, 导致脚本回退 JsEngine 被判失效。
#   显式 import 子模块 + getattr 兜底, 正常环境行为不变, 精简环境降级为空元组(仅失去 stale 复用优化)。
try:
    import requests.exceptions as _rq_exc
    _TIMEOUTS = (getattr(_rq_exc, 'Timeout', ()),) if getattr(_rq_exc, 'Timeout', None) else ()
except Exception:
    _TIMEOUTS = ()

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
''')

# ---- inline _codec.py  (md5 015f59f8, 660 行) ----
_v_reg('_codec', r'''# -*- coding: utf-8 -*-
"""_codec.py —— 视频编码 / 位深探测（通用模块，供各源 playerContent 复用）

用途：定位「有声音 + 画面 320x240 黑屏」这类问题。根因是**视频轨为 HEVC(H.265)，
设备不支持硬解**（音频正常、视频解不出）。判定只看流头部，不需要 ffprobe：

  · TS / HLS 分片 → 解 PAT/PMT，视频 stream_type 0x24=HEVC、0x1b=H.264
  · MP4 / fMP4    → 头部 hvc1/hev1 vs avc1；hvcC 里还能取位深
  · MKV           → 锚 V_MPEGH/ISO/HEVC → CodecPrivate(0x63A2) → 位深
  · m3u8          → 先看 #EXT-X-STREAM-INF 的 CODECS=（hvc1/hev1 即 HEVC，零下载）

★ 探测失败一律返回 None，调用方**必须放行**（宁可放过不可误杀）。
★ 结果按 key 缓存（同线路所有集编码一致），默认 1800s。
★ 绝不解析 HEVC SPS 反推位深（要先去防竞争字节 00 00 03，profile_tier_level 位宽
  v1/v2 还不同，极易错）——位深只从 HEVCDecoderConfigurationRecord 取。
"""

import os
import re
import time
import json
import threading

__all__ = ["probe", "is_hevc", "is_10bit", "cached", "clear", "stats",
           "remember", "same_episode_others", "guard", "set_enabled", "SKIP_HEVC",
           "PROBE_BUDGET"]

# 默认总预算（秒）：探测是尽力而为，超时宁可放行也不拖播放
PROBE_BUDGET = 2.5

_CACHE = {}                     # key -> (expire_ts, result)
_LOCK = threading.Lock()
_MAX_ENTRIES = 512
TTL = 1800
NEG_TTL = 300                   # 探测失败的短缓存（避免每次播放重探）
TS_BYTES = 131072               # PAT/PMT 在 TS 开头，128KB 足够
HEAD_BYTES = 262144             # MP4/MKV 头 256KB
DEFAULT_UA = "okhttp/3.12.1"

_VIDEO_ST = (0x1B, 0x24, 0x02, 0x10)   # H.264 / HEVC / MPEG2 / MPEG4


# ---------------------------------------------------------------- 缓存
def _key(url, key):
    if key:
        return "k:" + str(key)
    try:
        base = url.split("?", 1)[0].split("#", 1)[0]
    except Exception:
        base = str(url)
    return "u:" + base


def cached(key):
    """只查缓存，不发网络。返回 dict / None。"""
    with _LOCK:
        ent = _CACHE.get(str(key))
        if not ent:
            return None
        if ent[0] < time.time():
            _CACHE.pop(str(key), None)
            return None
        return ent[1]


def _put(key, val, ttl=None):
    with _LOCK:
        if len(_CACHE) > _MAX_ENTRIES:
            _CACHE.clear()
        _CACHE[str(key)] = (time.time() + (TTL if ttl is None else ttl), val)


def clear():
    with _LOCK:
        _CACHE.clear()


def stats():
    with _LOCK:
        return {"entries": len(_CACHE)}


# ---------------------------------------------------------------- 取流
_OPENER = None


def _opener():
    """免证书校验的 opener。探测只读几 KB 定编码，不做敏感传输；
    很多 CDN（如 cmecloud）证书链在本机不全，校验会直接失败 → 探不到就放行，
    那是白白丢掉判据，所以这里不校验。"""
    global _OPENER
    if _OPENER is None:
        import ssl
        import urllib.request as _ur
        try:
            ctx = ssl._create_unverified_context()
        except Exception:
            ctx = None
        _OPENER = _ur.build_opener(_ur.HTTPSHandler(context=ctx))
    return _OPENER


def _norm_headers(headers):
    """header 可能是 dict，也可能是『字符串形式的 dict』（部分源直接 str(dict)）"""
    if not headers:
        return {}
    if isinstance(headers, str):
        s = headers.strip()
        if not s or s in ("{}", "None"):
            return {}
        for loader in (json.loads,):
            try:
                v = loader(s)
                if isinstance(v, dict):
                    return v
            except Exception:
                pass
        try:
            import ast
            v = ast.literal_eval(s)
            if isinstance(v, dict):
                return v
        except Exception:
            pass
        return {}
    if isinstance(headers, dict):
        return headers
    return {}


class _Deadline(object):
    """总耗时预算。单次 timeout 管不住「m3u8 → 子播放列表 → 分片」这种串行多次
    请求：慢 CDN 上累计可达 10s+（小山 1080P-3 实测首请求就 11.2s 返回空、
    1080P-2 判个 avc 要 6.7s）。探测只是「尽力而为」，超预算应当放弃并放行，
    绝不能把用户播放卡住。"""
    __slots__ = ("end",)

    def __init__(self, budget=0):
        try:
            self.end = (time.time() + float(budget)) if budget else 0.0
        except Exception:
            self.end = 0.0

    def left(self, cap):
        """本次请求可用的超时（不超过 cap）；已超预算返回 0"""
        if not self.end:
            return cap
        r = self.end - time.time()
        if r <= 0.05:
            return 0
        return min(cap, r)


def _fetch(url, nbytes, headers=None, timeout=10, tail=False, dl=None):
    """读前 nbytes 字节（tail=True 读尾部）。用 Range 避免整片下载；
    服务器不支持 Range 时也只读到上限。dl 为总耗时预算，超预算直接放弃。"""
    import urllib.request as _ur
    if dl is not None:
        timeout = dl.left(timeout)
        if timeout <= 0:
            return b""
    hd = {"User-Agent": DEFAULT_UA,
          "Range": ("bytes=-%d" % nbytes) if tail else ("bytes=0-%d" % (nbytes - 1))}
    for k, v in _norm_headers(headers).items():
        try:
            if str(k).lower() in ("referer", "user-agent", "accept", "origin", "cookie"):
                hd[k] = v
        except Exception:
            pass
    try:
        r = _opener().open(_ur.Request(url, headers=hd), timeout=timeout)
        return r.read(nbytes)
    except Exception:
        return b""


# ---------------------------------------------------------------- TS / PMT
def _ts_video_types(blob):
    """解析 PAT→PMT，返回视频 stream_type 列表；解析不出返回 []"""
    if len(blob) < 188 or blob[0] != 0x47:
        return []
    pmt_pids = []
    for off in range(0, len(blob) - 188, 188):
        if blob[off] != 0x47:
            continue
        if (((blob[off + 1] & 0x1F) << 8) | blob[off + 2]) != 0:   # PID 0 = PAT
            continue
        if not ((blob[off + 1] >> 6) & 1):                        # payload_unit_start
            continue
        s = off + 5 + blob[off + 4]
        if s + 3 > len(blob):
            continue
        slen = ((blob[s + 1] & 0x0F) << 8) | blob[s + 2]
        sec = blob[s:s + 3 + slen]
        p = 8
        while p + 4 <= len(sec) - 4:
            pmt_pids.append(((sec[p + 2] & 0x1F) << 8) | sec[p + 3])
            p += 4
        break
    if not pmt_pids:
        return []
    out = []
    for pmt_pid in pmt_pids:
        for off in range(0, len(blob) - 188, 188):
            if blob[off] != 0x47:
                continue
            if (((blob[off + 1] & 0x1F) << 8) | blob[off + 2]) != pmt_pid:
                continue
            if not ((blob[off + 1] >> 6) & 1):
                continue
            s = off + 5 + blob[off + 4]
            if s + 3 > len(blob) or blob[s] != 0x02:              # table_id 0x02 = PMT
                continue
            slen = ((blob[s + 1] & 0x0F) << 8) | blob[s + 2]
            sec = blob[s:s + 3 + slen]
            if len(sec) < 12:
                continue
            pil = ((sec[10] & 0x0F) << 8) | sec[11]
            p = 12 + pil
            while p + 5 <= len(sec) - 4:
                out.append(sec[p])
                p += 5 + (((sec[p + 3] & 0x0F) << 8) | sec[p + 4])
            break
        if out:
            break
    return [t for t in out if t in _VIDEO_ST]


# ---------------------------------------------------------------- 容器头
def _mp4_codec(head):
    """返回 ('hevc'|'avc'|None, bd)  bd: 8/10/0
    ★ 先确认「确实是 MP4/MKV 容器」再找 codec 标记：网页/JSON 正文里常出现
      hvc1/avc1 字样（如 B 站播放页），直接搜会造成假阳性。"""
    if len(head) < 32:
        return None, 0
    is_mp4 = (b"ftyp" in head[:4096]) or (b"moov" in head) or (b"stsd" in head)
    is_mkv = head[:4] == b"\x1aE\xdf\xa3" or b"V_MPEGH/ISO/HEVC" in head \
        or b"V_MPEG4/ISO/AVC" in head
    if not (is_mp4 or is_mkv):
        return None, 0
    # hvcC: size(4) 'hvcC' 后紧跟 HEVCDecoderConfigurationRecord
    j = head.find(b"hvcC")
    if j >= 0 and j + 4 + 23 <= len(head):
        priv = head[j + 4:j + 4 + 64]
        if priv and priv[0] == 1:
            bd = max((priv[17] & 0x07) + 8, (priv[18] & 0x07) + 8)
            return "hevc", bd
    if b"hvc1" in head or b"hev1" in head or b"V_MPEGH/ISO/HEVC" in head:
        bd = 0
        k = head.find(b"V_MPEGH/ISO/HEVC")
        if k >= 0:
            bd = _mkv_bitdepth(head, k)
        return "hevc", bd
    if b"avc1" in head[:8192] or b"V_MPEG4/ISO/AVC" in head:
        return "avc", 8
    return None, 0


def _flv_codec(head):
    """FLV：遍历 Video Tag，CodecID 7=AVC(H.264)、12=HEVC。返回 'hevc'/'avc'/None"""
    if head[:3] != b"FLV" or len(head) < 13:
        return None
    p = head.find(b"\x00\x00\x00\x00", 9)      # 第一个 PreviousTagSize 后
    p = 13 if p < 0 else p + 4
    found = None
    while p + 11 <= len(head):
        ttype = head[p]
        size = (head[p + 1] << 16) | (head[p + 2] << 8) | head[p + 3]
        body = p + 11
        if ttype == 8 and body < len(head):
            cid = head[body] & 0x0F                 # FrameType<<4 | CodecID
            if cid == 12:
                return "hevc"
            if cid == 7:
                found = "avc"
        p = body + size + 4
    return found


def _vint(buf, i):
    if i >= len(buf):
        return None, 0
    b = buf[i]
    if not b:
        return None, 0
    ln, m = 1, 0x80
    while not (b & m) and ln <= 8:
        m >>= 1
        ln += 1
    if i + ln > len(buf):
        return None, 0
    val = b & (m - 1)
    for k in range(1, ln):
        val = (val << 8) | buf[i + k]
    return val, ln


def _mkv_bitdepth(buf, anchor=None):
    """MKV：从 CodecPrivate(HEVCDecoderConfigurationRecord) 取位深，失败返回 0"""
    if anchor is None:
        anchor = buf.find(b"V_MPEGH/ISO/HEVC")
    if anchor < 0:
        return 0
    j = buf.find(b"\x63\xa2", anchor, anchor + 8192)
    if j < 0:
        return 0
    size, ln = _vint(buf, j + 2)
    if not size or size < 23 or not ln:
        return 0
    priv = buf[j + 2 + ln: j + 2 + ln + size]
    if len(priv) < 23 or priv[0] != 1:
        return 0
    return max((priv[17] & 0x07) + 8, (priv[18] & 0x07) + 8)


# ---------------------------------------------------------------- m3u8
def _looks_mpd(blob):
    """看起来像 MPEG-DASH 的 MPD(XML)？"""
    try:
        h = blob[:4096].lstrip()
        return h[:1] == b"<" and (b"<MPD" in h or b"<mpd" in h.lower())
    except Exception:
        return False


def _mpd_codec(text):
    """MPEG-DASH MPD(XML)：从 codecs= 属性判编码，返回 ('hevc'|'avc'|None, bd)

    ★ MPD 是 XML，被 _looks_text 当网页拦掉是之前的盲区（小山「小哔4K」就只给
      .mpd，4K 线路很可能是 HEVC 却完全探不到）。
    ★ 视频 codecs 形如 hvc1.2.4.L120.90（Main10）/ avc1.640028；
      音频是 mp4a.40.2，不能被误当成视频判据。"""
    if not text:
        return None, 0
    head = text[:8192]
    if "<MPD" not in head and "<mpd" not in head.lower():
        return None, 0
    has_hevc = bool(re.search(r'codecs\s*=\s*"[^"]*(?:hvc1|hev1|hvc3|hev2)', text, re.I))
    has_avc = bool(re.search(r'codecs\s*=\s*"[^"]*(?:avc1|avc3)', text, re.I))
    if has_hevc:
        bd = 0
        m = re.search(r'codecs\s*=\s*"[^"]*(?:hvc1|hev1)\.(\d)', text, re.I)
        if m:
            prof = int(m.group(1))
            bd = 10 if prof == 2 else (8 if prof == 1 else 0)
        return "hevc", bd
    if has_avc:
        return "avc", 8
    return None, 0


def _m3u8_probe(text, base, headers, timeout, depth=0, dl=None):
    """返回 (codec, bd, how)。先看 CODECS=（零下载），再看 EXT-X-MAP / 首片。
    ★ master 播放列表里「第一行非 # 内容」是**子播放列表**而不是分片，
      必须递归下钻一次，否则拿到的还是 m3u8 文本、判定直接失败（追影 NB源 即此）。"""
    if depth > 3 or "#EXTM3U" not in text[:2048]:
        return None, 0, ""
    # 1) master playlist 的 CODECS 属性最省事
    for m in re.finditer(r'#EXT-X-STREAM-INF:[^\n]*', text):
        line = m.group(0)
        c = re.search(r'CODECS="([^"]+)"', line, re.I)
        if c:
            v = c.group(1).lower()
            if "hvc1" in v or "hev1" in v or "hvc" in v:
                return "hevc", 0, "m3u8:codecs"
            if "avc1" in v:
                return "avc", 8, "m3u8:codecs"
    # 2) fMP4 的初始化段
    mp = re.search(r'#EXT-X-MAP:URI="([^"]+)"', text)
    if mp:
        u = mp.group(1)
        if not u.startswith("http"):
            import urllib.parse as _up
            u = _up.urljoin(base, u)
        head = _fetch(u, HEAD_BYTES, headers, timeout, dl=dl)
        if head:
            codec, bd = _mp4_codec(head)
            if codec:
                return codec, bd, "init"
    # 3) 首个分片：TS 解 PMT，fMP4 看头部
    cands = [l.strip() for l in text.split("\n")
             if l.strip() and not l.strip().startswith("#")]
    if not cands:
        return None, 0, ""
    seg = cands[0]
    if not seg.startswith("http"):
        import urllib.parse as _up
        seg = _up.urljoin(base, seg)
    blob = _fetch(seg, TS_BYTES, headers, timeout, dl=dl)
    if not blob:
        return None, 0, ""
    if b"#EXTM3U" in blob[:2048]:                    # 子播放列表 → 递归
        return _m3u8_probe(blob.decode("utf-8", "replace"), seg, headers, timeout,
                           depth + 1, dl)
    if blob[0:1] == b"\x47":
        types = _ts_video_types(blob)
        if types:
            return ("hevc" if 0x24 in types else "avc"), 0, "ts"
        return None, 0, ""
    if blob[4:8] == b"ftyp" or b"ftyp" in blob[:64]:
        codec, bd = _mp4_codec(blob)
        return codec, bd, "mp4"
    return None, 0, ""


# ---------------------------------------------------------------- 对外
def probe(url, key=None, ua=None, headers=None, timeout=10, budget=None):
    """探测编码。返回 {'codec': 'hevc'|'avc'|None, 'bd': 8/10/0, 'how': str}
    None 表示探测失败 → 调用方放行。
    timeout = 单次请求超时；budget = **整个探测的总耗时上限**（秒）。
    串行多次请求的场景必须靠 budget 兜底：只调 timeout 时 m3u8→子列表→分片
    三次累加，慢 CDN 上能到 10s+。budget None=用 PROBE_BUDGET，0=不限。"""
    if not url or not isinstance(url, str):
        return {"codec": None, "bd": 0, "how": ""}
    u = url.strip()
    if not u.lower().startswith("http"):
        return {"codec": None, "bd": 0, "how": ""}
    low = u.lower()
    # 本地代理 / 回环地址探不到真实流，直接放行
    if "127.0.0.1" in low or "localhost" in low or "/proxy?" in low:
        return {"codec": None, "bd": 0, "how": ""}
    ck = _key(u, key)
    hit = cached(ck)
    if hit is not None:
        return hit

    hd = _norm_headers(headers)
    if ua:
        hd["User-Agent"] = ua
    dl = _Deadline(PROBE_BUDGET if budget is None else budget)

    def _looks_text(b):
        """网页 / JSON / XML 一律不当视频流解析"""
        h = b[:1024].lstrip()
        return h[:1] in (b"<", b"{", b"[") or b"<html" in h[:512].lower()
    res = {"codec": None, "bd": 0, "how": ""}
    try:
        path = low.split("?", 1)[0]
        if path.endswith((".m3u8", ".m3u")):
            txt = _fetch(u, 65536, hd, timeout, dl=dl).decode("utf-8", "replace")
            codec, bd, how = _m3u8_probe(txt, u, hd, timeout, dl=dl)
            res = {"codec": codec, "bd": bd, "how": how}
        elif path.endswith((".mpd", ".mpd?")):
            txt = _fetch(u, 65536, hd, timeout, dl=dl).decode("utf-8", "replace")
            codec, bd = _mpd_codec(txt)
            res = {"codec": codec, "bd": bd, "how": "mpd"}
        elif path.endswith((".mp4", ".mkv", ".m4v", ".mov", ".flv", ".ts")):
            head = _fetch(u, HEAD_BYTES, hd, timeout, dl=dl)
            if head[:1] == b"\x47":
                types = _ts_video_types(head)
                if types:
                    res = {"codec": "hevc" if 0x24 in types else "avc",
                           "bd": 0, "how": "ts"}
            elif head[:3] == b"FLV":
                res = {"codec": _flv_codec(head), "bd": 0, "how": "flv"}
            elif head and not _looks_text(head):
                codec, bd = _mp4_codec(head)
                if not codec and b"ftyp" in head[:64]:
                    # moov/stsd 在文件尾部（常见于流式封装的 mp4）→ 补读尾
                    tail = _fetch(u, 524288, hd, timeout, tail=True, dl=dl)
                    if tail:
                        codec, bd = _mp4_codec(tail)
                res = {"codec": codec, "bd": bd, "how": "mp4/mkv"}
        else:
            # 无后缀：先当 m3u8 文本读，不像再当二进制
            blob = _fetch(u, TS_BYTES, hd, timeout, dl=dl)
            if not blob:
                res = {"codec": None, "bd": 0, "how": ""}
            elif blob[:1] == b"\x47":
                types = _ts_video_types(blob)
                res = {"codec": ("hevc" if 0x24 in types else "avc") if types else None,
                       "bd": 0, "how": "ts"}
            elif b"#EXTM3U" in blob[:2048]:
                codec, bd, how = _m3u8_probe(blob.decode("utf-8", "replace"), u, hd,
                                             timeout, dl=dl)
                res = {"codec": codec, "bd": bd, "how": how}
            elif _looks_mpd(blob):
                codec, bd = _mpd_codec(blob.decode("utf-8", "replace"))
                res = {"codec": codec, "bd": bd, "how": "mpd"}
            elif blob[:3] == b"FLV":
                res = {"codec": _flv_codec(blob), "bd": 0, "how": "flv"}
            elif _looks_text(blob):
                res = {"codec": None, "bd": 0, "how": ""}
            else:
                codec, bd = _mp4_codec(blob)
                res = {"codec": codec, "bd": bd, "how": "mp4/mkv"}
    except Exception:
        res = {"codec": None, "bd": 0, "how": ""}

    # 有结论的正常缓存；「探不到」也缓存，但用短 TTL——
    # 否则每次播放都会重探一次（华谊这类要特定 Referer 的源实测每播 +300ms），
    # 而 TTL 又不能给长，免得把一次网络抖动固化成结论。
    if res["codec"]:
        _put(ck, res)
    else:
        _put(ck, res, NEG_TTL)
    return res


def is_hevc(url, key=None, **kw):
    """True=确认 HEVC，False=确认非 HEVC，None=探测失败（调用方放行）"""
    c = probe(url, key, **kw)["codec"]
    if c == "hevc":
        return True
    if c == "avc":
        return False
    return None


def is_10bit(url, key=None, **kw):
    """只在**确认**10bit 时返回 True（未知/8bit 都返回 False，不误杀）"""
    p = probe(url, key, **kw)
    return p["codec"] == "hevc" and p["bd"] >= 10


# ============================================================================
# 换线保护：命中 HEVC 就改播同集其它线路
# ----------------------------------------------------------------------------
# 用法（每个源两处，都是"重命名+包装"，不改原逻辑）：
#   1) detailContent → 把返回值交给 remember()，记下线路/集序
#   2) playerContent → 把返回值交给 guard(res, flag, id, play_fn)，
#      play_fn(flag2, id2) 用来自救（调用源自己的原始解析入口）
# 探测失败一律放行；所有线路都是 HEVC 时回退原结果，不误杀。
# ============================================================================
SKIP_HEVC = 1               # 置 0 可整机关闭换线（排查用）
_DETAIL = {}                # vod_key -> (froms, [[id, ...], ...])
_ORDER = []
MAX_DETAIL = 8


def set_enabled(on):
    global SKIP_HEVC
    SKIP_HEVC = 1 if on else 0


def _split(s, sep):
    return [x for x in str(s or "").split(sep) if x != ""]


def remember(data, scope=""):
    """记住详情里的线路与集序。data 可以是 {'list':[vod]} 或单个 vod dict。
    集 id 统一剥掉「集名$」前缀（壳调 playerContent 传的是纯 id）。
    scope 用于隔离不同源（线路名在各源之间会重名，如都叫「4K线路」）。"""
    scope = str(scope or "")
    try:
        vods = data.get("list") if isinstance(data, dict) else None
        if not isinstance(vods, list):
            vods = [data] if isinstance(data, dict) else []
        for v in vods:
            if not isinstance(v, dict):
                continue
            key = scope + "|" + str(v.get("vod_id") or v.get("vod_name") or "")
            froms = _split(v.get("vod_play_from"), "$$$")
            urls = _split(v.get("vod_play_url"), "$$$")
            if not key or not froms or not urls:
                continue
            ids = []
            for u in urls:
                row = []
                for item in _split(u, "#"):
                    nm, sep, rid = item.partition("$")
                    row.append(str(rid) if sep else str(nm))
                ids.append(row)
            with _LOCK:
                if key in _DETAIL:
                    try:
                        _ORDER.remove(key)
                    except ValueError:
                        pass
                _DETAIL[key] = (scope, froms, ids)
                _ORDER.append(key)
                while len(_ORDER) > MAX_DETAIL:
                    _DETAIL.pop(_ORDER.pop(0), None)
    except Exception:
        pass


def _locate(flag, rid, scope=""):
    """(flag, id) -> (vod_key, 线路序号, 集序号)；找不到返回 None"""
    rid = str(rid or "")
    flag = str(flag or "")
    scope = str(scope or "")
    with _LOCK:
        snap = [(k, _DETAIL[k]) for k in list(_ORDER) if k in _DETAIL]
    for key, (sc, froms, ids) in snap:
        if sc != scope:
            continue
        for i, f in enumerate(froms):
            if f != flag:
                continue
            row = ids[i] if i < len(ids) else []
            for j, x in enumerate(row):
                if x == rid:
                    return key, i, j
    return None


def same_episode_others(flag, rid, limit=4, scope=""):
    """同集其它线路 [(flag2, id2), ...]。找不到详情记忆时返回 []。"""
    loc = _locate(flag, rid, scope)
    if not loc:
        return []
    key, ci, cj = loc
    with _LOCK:
        item = _DETAIL.get(key)
    if not item:
        return []
    _sc, froms, ids = item
    out = []
    for k, f2 in enumerate(froms):
        if k == ci or f2 == flag:
            continue
        row = ids[k] if k < len(ids) else []
        if not row:
            continue
        out.append((f2, row[cj] if cj < len(row) else row[-1]))
        if len(out) >= limit:
            break
    return out


def guard(res, flag, rid, play_fn, headers=None, scope=""):
    """res 为源返回的播放结果。HEVC → 试同集其它线路；失败/未知一律原样返回。"""
    if not SKIP_HEVC or not isinstance(res, dict):
        return res
    if int(res.get("parse", 0) or 0) != 0:
        return res
    url = res.get("url") or ""
    if not str(url).lower().startswith("http"):
        return res
    sc = str(scope or "")
    key = sc + "|" + str(flag or "")
    if is_hevc(url, key=key, headers=headers or res.get("header")) is not True:
        return res
    # 命中 HEVC：逐条试同集其它线路（★ 已知 HEVC 的线路直接跳过，不再换票+探测）
    for f2, i2 in same_episode_others(flag, rid, scope=sc):
        # ★ cached() 返回 dict，用 `is True` 判断永远为假（旧写法让这个
        #   「已知 HEVC 直接跳过」的优化形同虚设，每条候选都白换票+白探测一次）
        _ck2 = cached(sc + "|" + str(f2)) or {}
        if isinstance(_ck2, dict) and _ck2.get("codec") == "hevc":
            continue
        try:
            r2 = play_fn(f2, i2)
        except Exception:
            continue
        if not isinstance(r2, dict) or int(r2.get("parse", 0) or 0) != 0:
            continue
        u2 = r2.get("url") or ""
        if not str(u2).lower().startswith("http"):
            continue
        if is_hevc(u2, key=sc + "|" + str(f2), headers=r2.get("header")) is True:
            continue
        r2 = dict(r2)
        r2["msg"] = "该线路为 HEVC 编码，设备无法硬解，已自动切换其它线路"
        return r2
    res = dict(res)
    if not res.get("msg"):
        res["msg"] = "该线路为 HEVC 编码，设备可能只有声音没有画面"
    return res
''')

# ---- inline _playcache.py  (md5 e4290ed2, 214 行) ----
_v_reg('_playcache', r'''# -*- coding: utf-8 -*-
"""
通用「播放缓存 + 集序链 + 秒切预取」机制 —— 供 py/ 下各本地影视源接入。

设计目标：
  1. 播放结果缓存：playerContent 解析出的结果按 (flag, id) 缓存，TTL + 容量上限，
     同一部剧反复点同一集 / 切回来时直接命中，秒开。
  2. 集序链：detailContent 解析出整部剧的集序列后，记录 (flag, 当前集) -> 下一集，
     用于「秒切下一集」的预取调度。
  3. 预取：打开详情即预取第 1 集；播第 N 集时在后台预取第 N+1 集（daemon 线程，
     并发上限），用户切过去时已就绪。
  4. follow_redirect：很多源只在 playerContent 里为了拿个重定向地址，却把整个视频
     体下载下来（实测单集白下 9.5MB，1.4s）。用 stream=True 只读响应头，0.3s 搞定。
     这是「预取不抢带宽」的关键。

接入方式（每个源 4 处小改，详见底部示例）：
  - Spider.__init__ 里建 self._pc = PlayCache(...) 与 self._seq = SeqPrefetch(self._pc, ...)
  - 把原 playerContent 的解析逻辑抽到 _resolve(flag, id) -> dict 或 None
  - playerContent 改为：查缓存 -> 命中则返回并触发预取；未命中则 _resolve -> 存缓存 -> 预取
  - detailContent 解析完播放列表后：self._seq.add_chain(flag, ids) 并预取第 1 集

注意：
  - 只缓存 "parse==0 且拿到真实 url" 的结果。有时效签名 URL、parse!=0 走壳二次解析的，
    不要入缓存（会拿到失效地址）。
  - 本模块不依赖任何第三方库（requests 仅 follow_redirect 用，且已 try）。
"""
import time
import threading


# =================================================================== 播放结果缓存
def _usable(val):
    """只认"真能播"的结果: dict 且带 url/playUrl。空壳 {'parse':0,'url':''} 视为无效。"""
    if not isinstance(val, dict):
        return False
    return bool(val.get('url') or val.get('playUrl'))


class PlayCache(object):
    def __init__(self, ttl=300.0, maxsize=120):
        self.ttl = ttl
        self.maxsize = maxsize
        self._d = {}
        self._lock = threading.Lock()

    def get(self, key):
        with self._lock:
            e = self._d.get(key)
            if e is None:
                return None
            ts, val = e
            if time.time() - ts > self.ttl or not _usable(val):
                self._d.pop(key, None)   # 过期/空壳结果 -> 当 miss 并清掉
                return None
            return val

    def put(self, key, val):
        if not _usable(val):
            return                       # ★ 绝不缓存失败结果, 否则命中后返回空 url 直接播不了
        with self._lock:
            self._d[key] = (time.time(), val)
            if len(self._d) > self.maxsize:
                old = sorted(self._d, key=lambda k: self._d[k][0])[:len(self._d) - self.maxsize]
                for k in old:
                    self._d.pop(k, None)

    def __contains__(self, key):
        return self.get(key) is not None

    def size(self):
        with self._lock:
            return len(self._d)


# =================================================================== 集序链 + 预取调度
class SeqPrefetch(object):
    def __init__(self, cache, per_vod=150, maxsize=800, ttl=3600.0, max_inflight=2):
        self.cache = cache
        self.per_vod = per_vod      # 单部剧最多建多少条链（番茄小说一部 3200 集，必须限）
        self.maxsize = maxsize      # 全局链上限
        self.ttl = ttl
        self.max_inflight = max_inflight
        self.seq = {}               # (flag, cur_id) -> (ts, next_id)
        self._lock = threading.Lock()
        self.inflight = set()

    def add_chain(self, flag, ids):
        """ids: 有序的集 id 列表，建 (flag, cur) -> next 链。"""
        if not ids:
            return
        with self._lock:
            now = time.time()
            top = min(len(ids), self.per_vod)
            for i in range(top - 1):
                self.seq[(flag, ids[i])] = (now, ids[i + 1])
            # 容量上限：淘汰最旧
            if len(self.seq) > self.maxsize:
                kill = sorted(self.seq, key=lambda x: self.seq[x][0])[:len(self.seq) - self.maxsize]
                for k in kill:
                    self.seq.pop(k, None)

    def touch(self, flag, cur_id):
        """命中正在看的集，续期防止被长篇剧挤掉。"""
        with self._lock:
            e = self.seq.get((flag, cur_id))
            if e:
                self.seq[(flag, cur_id)] = (time.time(), e[1])

    def schedule_next(self, resolve_fn, flag, cur_id):
        """后台预取下一集。resolve_fn(flag, next_id) -> dict 或 None。"""
        nxt = None
        with self._lock:
            e = self.seq.get((flag, cur_id))
            if e:
                if time.time() - e[0] > self.ttl:
                    self.seq.pop((flag, cur_id), None)
                else:
                    nxt = e[1]
            # 正在看的这条链续期（永不被淘汰）
            if (flag, cur_id) in self.seq:
                self.seq[(flag, cur_id)] = (time.time(), self.seq[(flag, cur_id)][1])
        if nxt is None:
            return
        nkey = (flag, nxt)
        with self._lock:
            if nkey in self.inflight or len(self.inflight) >= self.max_inflight:
                return
            if self.cache.get(nkey) is not None:
                return
            self.inflight.add(nkey)
        t = threading.Thread(target=self._do, args=(resolve_fn, flag, nxt, nkey), daemon=True)
        t.start()

    def _do(self, resolve_fn, flag, nxt, nkey):
        try:
            try:
                res = resolve_fn(flag, nxt)
            except Exception:
                res = None
            if _usable(res):
                self.cache.put(nkey, res)
        finally:
            with self._lock:
                self.inflight.discard(nkey)

    def size(self):
        with self._lock:
            return len(self.seq)


# =================================================================== stream 取重定向地址
def follow_redirect(url, headers=None, timeout=15):
    """只取重定向后的最终地址，不下载响应体（stream=True）。返回最终 url 或原 url。"""
    try:
        import requests
        try:
            import urllib3
            urllib3.disable_warnings()
        except Exception:
            pass
        hd = dict(headers or {})
        hd.setdefault('User-Agent', 'Mozilla/5.0 (Linux; Android 12) okhttp/3.12.1')
        r = requests.get(url, headers=hd, timeout=timeout, verify=False,
                         allow_redirects=True, stream=True)
        try:
            return r.url or url
        finally:
            try:
                r.close()
            except Exception:
                pass
    except Exception:
        return url


# =================================================================== 示例（接入参考，不需要运行时）
"""
# ---- 在 Spider 内 ----
from _playcache import PlayCache, SeqPrefetch, follow_redirect

def __init__(self, extend=''):
    ...
    self._pc = PlayCache(ttl=300, maxsize=120)
    self._seq = SeqPrefetch(self._pc, per_vod=150, maxsize=800, ttl=3600, max_inflight=2)

# 把原 playerContent 解析逻辑抽到这里，返回 {parse,url,header} 或 None
def _resolve(self, flag, id):
    # ... 原逻辑（注意：有时效 URL / parse!=0 的源不要在这里被缓存）...
    return {'parse': 0, 'url': real_url}

# playerContent 包一层
def playerContent(self, flag, id, vipFlags):
    key = (str(flag or ''), str(id or ''))
    hit = self._pc.get(key)
    if hit:
        self._seq.touch(key[0], key[1])
        self._seq.schedule_next(self._resolve, key[0], key[1])
        return hit
    res = self._resolve(flag, id)
    if res and res.get('parse') == 0 and res.get('url'):
        self._pc.put(key, res)
    self._seq.schedule_next(self._resolve, key[0], key[1])
    return res or {'parse': 0, 'url': ''}

# detailContent 末尾：解析出 ids 后
def detailContent(self, ids):
    ...
    # ids 是这一部剧按顺序排列的集 id 列表（同一线路/分组的）
    if ids:
        self._seq.add_chain(flag, ids)
        self._seq.schedule_next(self._resolve, flag, ids[0])   # 预取 ids[0] 的下一集(ids[1])：打开详情即备好第2集，播 ids[0] 后秒切
    ...
"""
''')

# ---- inline _playlines.py  (md5 b3d10c05, 402 行) ----
_v_reg('_playlines', r'''#!/usr/bin/env python3
# -*- coding: utf-8 -*-
# ============================================================
# 播放线路统一后处理 (_playlines.py)
# ------------------------------------------------------------
# 目标 (2026-10-31 用户要求):
#   1. 线路排序: 4K > 2K > 1080P > 720P > 其他, 同档按实测码率/可播性优先;
#   2. 线路数 > 5 时: 只留 5 条优选(高分辨率 / 高码率 / 可播),
#      低分辨率、低速、死链一律删掉;
#   3. 腾讯 / 爱奇艺 / 优酷 / 芒果 / bilibili 线路不参与 5 条配额, 始终保留;
#   4. 源文件可声明 PL_PIN = ("手机4K",) 指定线路名关键词, 命中者固定排最前
#      (实测档位/码率一律不参与比较, 且裁剪时绝不被删)。站点线路名/画质实测
#      经常名不副实, 有些线路用户就是认准了要用, 这种情况只能靠"钉住"而不是"算分"。
#
# 用法: 各源文件末尾
#     import _playlines; _playlines.install(Spider)
# 由 install() 猴补丁 detailContent, 对返回的 vod 统一排序 + 裁剪,
# 不改动各源自身逻辑, 出错一律原样返回(绝不让详情页挂掉)。
#
# 探测策略: 只有线路数 > 5 才探测(此时必须知道该删谁), 并发 + 总预算,
#   探测不到按"未知"处理, 绝不误杀; 各源自己的 _LQ_CACHE 命中时直接复用, 不重复联网。
# ============================================================
import time
import urllib.request
import urllib.parse
import urllib.error
import ssl

UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
      "(KHTML, like Gecko) Chrome/126.0.0.0 Safari/537.36")

MAX_LINES = 5            # 非官方线路最多保留几条
PROBE_BUDGET = 2.2       # 探测总预算(秒), 不是每条 —— 详情页不能为了排序等太久
PROBE_TIMEOUT = 1.5      # 单条请求超时
PROBE_CAP = 131072       # 每条最多读 128KB(测速用, 也足够判封装)
PROBE_THREADS = 8        # 并发上限

# 置顶线路(默认无): 各源用 PL_PIN 覆盖, 命中即固定首位且不被裁剪
PIN_NAMES = ()

# 官方线路: 不占 5 条配额, 永远保留
OFFICIAL_KEYS = ("腾讯", "爱奇艺", "奇异", "优酷", "芒果", "bilibili", "哔哩", "b站",
                 "iqiyi", "youku", "mgtv", "qq")

# 名称档位关键字 -> 档位分 (越大越清晰)
_NAME_TIERS = (
    (4, ("4k", "2160", "uhd", "hdr", "杜比", "dolby", "8k")),
    (3, ("2k", "1440", "2560")),
    (2, ("1080", "fhd", "蓝光", "bluray", "blu-ray", "超清", "原画", "蓝光原盘")),
    (1, ("720", "高清", "hd")),
    (0, ("540", "480", "360", "标清", "流畅", "sd")),
)

_CTX = ssl.create_default_context()
_CTX.check_hostname = False
_CTX.verify_mode = ssl.CERT_NONE

_HTML_HEAD = (b"<!doctype", b"<html", b"<pre", b"<head", b"<?xml", b"<script", b"{")
_MEDIA_CT = ("mpegurl", "mp4", "octet-stream", "video/", "dash+xml", "quicktime")


# ---------------------------------------------------------------- 档位判定
def is_official(name):
    """是否官方站线路(腾讯/爱奇艺/优酷/芒果/bilibili)"""
    low = str(name or "").lower()
    return any(k in low for k in OFFICIAL_KEYS)


def is_pinned(name, pins=None):
    """线路名是否命中置顶关键词(忽略大小写与空格)"""
    keys = PIN_NAMES if pins is None else pins
    if not keys:
        return False
    low = str(name or "").lower().replace(" ", "")
    return any(str(k).lower().replace(" ", "") in low for k in keys)


def _pins_of(sp):
    """取源的置顶词表: 优先实例属性, 其次类属性 PL_PIN, 最后模块常量"""
    for src in (sp, type(sp) if sp is not None else None):
        try:
            v = getattr(src, "PL_PIN", None)
            if v:
                return tuple(v) if not isinstance(v, str) else (v,)
        except Exception:
            pass
    return PIN_NAMES


def tier_by_name(name):
    """线路名 -> 档位分: 4=4K 3=2K 2=1080P 1=720P 0=其他/未知"""
    low = str(name or "").lower()
    for score, keys in _NAME_TIERS:
        for k in keys:
            if k in low:
                return score
    return 0


def tier_by_width(w):
    """实测宽度 -> 档位分 (3840/2560/1920/1280 四档, 留余量给变形宽银幕)"""
    try:
        w = int(w or 0)
    except Exception:
        return 0
    if w >= 3000:
        return 4
    if w >= 2200:
        return 3
    if w >= 1600:
        return 2
    if w >= 1100:
        return 1
    return 0


def _tier(name, width=0):
    """实测宽度可信就用实测, 否则信线路名; 两者取较大值(名字写 4K 但实测 720 时
    仍归到实测档 —— 只有实测存在才覆盖)"""
    t_name = tier_by_name(name)
    if width:
        return tier_by_width(width)
    return t_name


# ---------------------------------------------------------------- 探测
def _probe(url, timeout=PROBE_TIMEOUT, cap=PROBE_CAP):
    """真取流: 返回 (state, bps, width)
    state 1=可播 0=确认死链 -1=判断不了
    ★ m3u8 的"下载速度"没有意义(播放列表才几 KB, 算出来是文件大小/延迟),
      所以 m3u8 一律只取 master 里声明的 BANDWIDTH / RESOLUTION;
      mp4/flv/ts 才用 128KB 实测吞吐, 且样本太小(<64KB)时不算数。"""
    t0 = time.time()
    try:
        rq = urllib.request.Request(url)
        rq.add_header("User-Agent", UA)
        rq.add_header("Range", "bytes=0-%d" % (cap - 1))
        with urllib.request.urlopen(rq, timeout=timeout, context=_CTX) as r:
            head = r.read(cap)
            ctype = (r.headers.get("Content-Type") or "").lower()
    except urllib.error.HTTPError as exc:
        return (1, 0, 0) if exc.code == 416 else (0, 0, 0)   # 416 = 端点活着
    except Exception:
        return -1, 0, 0
    dt = max(1e-3, time.time() - t0)
    if head.startswith(b"#EXT"):                       # m3u8 (master / media)
        bw, width = _m3u8_info(head)
        return 1, bw, width
    ok = False
    if head[4:8] == b"ftyp":                           # mp4 / m4a
        ok = True
    elif head[:3] == b"FLV" or head[:4] == b"\x1aE\xdf\xa3":    # flv / mkv
        ok = True
    elif head[:1] == b"\x47" and len(head) > 376:      # mpeg-ts
        ok = True
    elif any(head[:16].lower().startswith(h) for h in _HTML_HEAD):
        return 0, 0, 0                                 # 网页/错误页 -> 死链
    elif any(t in ctype for t in _MEDIA_CT):
        ok = True
    if not ok:
        return -1, 0, 0
    bps = int(len(head) / dt) if len(head) >= 65536 else 0   # 样本太小不测速
    return 1, bps, 0


def _m3u8_info(head):
    """master 播放列表 -> (最大 BANDWIDTH, 最大分辨率高度折算宽度); 普通列表返回 (0,0)"""
    try:
        txt = head.decode("utf-8", "replace")
    except Exception:
        return 0, 0
    if "#EXT-X-STREAM-INF" not in txt.upper():
        return 0, 0                                    # 媒体列表: 无码率/分辨率声明
    bw_best, w_best = 0, 0
    for line in txt.splitlines()[:80]:
        up = line.upper()
        if "BANDWIDTH=" in up:
            for part in line.split(","):
                if "BANDWIDTH=" in part.upper():
                    num = part.split("=", 1)[1].strip().rstrip('"')
                    if num.isdigit():
                        bw_best = max(bw_best, int(num))
        if "RESOLUTION=" in up:
            try:
                wh = line.split("RESOLUTION=", 1)[1].split(",")[0].split()[0].lower()
                a, b = wh.split("x")[:2]
                # 用长短边: 1920x1080 / 1080x1920 都算 1920, 竖屏短剧也能对上档位
                w_best = max(w_best, max(int(a), int(b)))
            except Exception:
                pass
    return bw_best, w_best



def _lq_cache_of(sp):
    """拿源文件自己的 _LQ_CACHE (命中则免探测), 拿不到返回 None"""
    try:
        import sys
        mod = sys.modules.get(type(sp).__module__)
        cache = getattr(mod, "_LQ_CACHE", None) if mod else None
        return cache if isinstance(cache, dict) else None
    except Exception:
        return None


def _first_token(play_url):
    """'第1集$xxxx' -> xxxx ; 已是裸地址则原样返回"""
    head = str(play_url or "").split("#")[0]
    if "$" in head:
        return head.rsplit("$", 1)[1].strip()
    return head.strip()


def _skip_probe_of(sp):
    """源可选声明「这类地址不要探测」的钩子: PL_SKIP_PROBE(flag, token) -> bool

    2026-11-27 影探4K 需要它：4K 直链源站本体整批 404，播放时要靠解析换链才有流，
    直接探原地址必然判死，导致详情页把唯一能播的 4K 线路裁掉。
    未声明该属性的源行为完全不变。
    """
    try:
        fn = getattr(sp, "PL_SKIP_PROBE", None)
        return fn if callable(fn) else None
    except Exception:
        return None


def _probe_line(sp, flag, token, cache):
    """探测一条线路: 返回 dict(state, bps, np, w) ; np=需要解析/嗅探"""
    out = {"state": -1, "bps": 0, "np": 0, "w": 0}
    if cache:
        ce = cache.get((flag, token))
        if isinstance(ce, dict):
            try:
                out["w"] = int(ce.get("w") or 0)
                out["bps"] = int(ce.get("bps") or ce.get("bw") or 0)
                out["np"] = int(ce.get("np") or 0)
                if ce.get("dead"):
                    out["state"] = 0
                elif out["w"] or out["bps"] or out["np"]:
                    out["state"] = 1 if not out["np"] else -1
                return out
            except Exception:
                pass
    url = token
    if not token.startswith("http"):
        # 密文/未知 id: 现场解析一次(与各源 _lq_sort 同样做法)
        try:
            pc = sp.playerContent(flag, token, [])
        except Exception:
            pc = None
        if not isinstance(pc, dict):
            return out
        if pc.get("parse") not in (0, None):
            out["np"] = 1                       # 交给壳嗅探的线路, 不判死
            return out
        url = str(pc.get("url") or "")
        if not url.startswith("http") or "127.0.0.1" in url:
            return out
    state, bps, width = _probe(url)
    out["state"] = state
    out["bps"] = bps
    if width:
        out["w"] = width
    return out


# ---------------------------------------------------------------- 主逻辑
def process(vod, sp=None):
    """对单个 vod 的线路排序 + 裁剪(原地修改)"""
    from_f = str(vod.get("vod_play_from") or "")
    from_u = str(vod.get("vod_play_url") or "")
    if not from_f or not from_u:
        return vod
    F = from_f.split("$$$")
    U = from_u.split("$$$")
    if len(F) != len(U) or len(F) < 2:
        return vod          # 线路名与地址数配不上对: 一律不动, 免得删错
    n = len(F)

    pins = _pins_of(sp)
    pin = [1 if is_pinned(F[i], pins) else 0 for i in range(n)]

    info = [{"state": -1, "bps": 0, "np": 0, "w": 0} for _ in range(n)]
    need_probe = n > MAX_LINES          # 只有要裁的时候才值得联网

    if need_probe:
        cache = _lq_cache_of(sp) if sp is not None else None
        skip = _skip_probe_of(sp)
        import threading
        deadline = time.time() + PROBE_BUDGET

        def work(i):
            try:
                tok = _first_token(U[i])
                if not tok:
                    return
                # 源声明这类地址「不能直接探」(如靠解析换链才能出流的 4K 直链):
                # 保持 state=-1(未知)，既不判死也不占探测时间
                if skip is not None:
                    try:
                        if skip(F[i], tok):
                            return
                    except Exception:
                        pass
                info[i] = _probe_line(sp, F[i], tok, cache)
            except Exception:
                pass

        ths = []
        for i in range(n):
            t = threading.Thread(target=work, args=(i,))
            t.daemon = True
            try:
                t.start()
                ths.append(t)
            except Exception:
                work(i)
            if len(ths) >= PROBE_THREADS:
                for t in ths:
                    t.join(max(0.02, deadline - time.time()))
                ths = []
                if time.time() >= deadline:
                    break
        for t in ths:
            t.join(max(0.02, deadline - time.time()))

    def key(i):
        inf = info[i]
        tier = _tier(F[i], inf.get("w") or 0)
        dead = 1 if inf.get("state") == 0 else 0
        # 置顶线路: 只要没被判死, 就压在所有线路之前(实测档位/码率不参与比较);
        # 万一它真死了, 按普通死链处理沉底, 不能把死链钉在首屏。
        first = 0 if (pin[i] and not dead) else 1
        # 死链沉底 -> 档位高者优先 -> 码率高者优先 -> 原始的稳妥顺序
        return (first, dead, -tier, -int(inf.get("bps") or 0), i)

    order = sorted(range(n), key=key)

    if n > MAX_LINES:
        official = [i for i in order if is_official(F[i])]
        normal = [i for i in order if not is_official(F[i])]
        alive = [i for i in normal if info[i].get("state") != 0]
        # 置顶线路优先占位(保证不因裁剪而消失), 其余名额再按排序补满
        keep = [i for i in alive if pin[i]][:MAX_LINES]
        rest = [i for i in alive if not pin[i]]
        keep += rest[:max(0, MAX_LINES - len(keep))]
        if not keep:
            keep = normal[:MAX_LINES]
        final = sorted(keep + official, key=key)
        if not final:
            final = order[:MAX_LINES]
        # 官方线路之外的死链全部删掉(已在 keep 中被排除)
        order = final

    vod["vod_play_from"] = "$$$".join(F[i] for i in order)
    vod["vod_play_url"] = "$$$".join(U[i] for i in order)
    return vod


def apply(result, sp=None):
    """对 detailContent 的返回值做后处理(容错: 任何异常原样返回)"""
    if not isinstance(result, dict):
        return result
    for vod in (result.get("list") or []):
        if isinstance(vod, dict):
            try:
                process(vod, sp)
            except Exception:
                pass
    return result


def install(sp_cls):
    """给 Spider 打 detailContent 后处理补丁(幂等)

    2026-11-17: 先装返回值安全网，覆盖全部接入本模块的源。
    壳侧用 Gson 解析主方法返回值，源一旦返回纯字符串(鉴权失效页/错误文本)
    或未捕获异常，就会抛 JsonSyntaxException 并在 OkHttp 线程弹崩溃框。
    """
    try:
        import _safe_api
        _safe_api.install(sp_cls)
    except Exception:
        pass
    try:
        if getattr(sp_cls, "_pl_hooked", False):
            return
        base = sp_cls.detailContent
    except Exception:
        return

    def detail(self, *a, **kw):
        r = base(self, *a, **kw)
        try:
            return apply(r, self)
        except Exception:
            return r

    sp_cls.detailContent = detail
    sp_cls._pl_hooked = True
''')

# ---- inline _safe_api.py  (md5 ec7453fa, 169 行) ----
_v_reg('_safe_api', r'''# -*- coding: utf-8 -*-
"""
主方法返回值安全网（TVBox / FongMi Chaquopy Python 源）

背景（2026-11-17 实战记录）：
  某个源在鉴权失效时，把错误页/纯文本当作「选集数据」直接返回。
  壳侧拿到 Python str，序列化成 JSON 字符串字面量 "..."，再用 Gson 按
  Result/Vod 对象反序列化 -> 期望 '{' 却读到 STRING -> JsonSyntaxException。
  整条链没有 try/catch，异常冒泡到 OkHttp Dispatcher 线程，弹崩溃框。
  表面像网络问题（线程名带 OkHttp），实际是返回值类型问题。

本模块在 Spider 类上安装一层薄薄的守卫：
  1. 主方法抛异常 -> 吞掉并记录，返回该方法的合法空结构，绝不让异常冒泡；
  2. 主方法返回纯字符串 / None / 非预期类型 -> 归一化成合法空结构；
  3. 返回「JSON 格式的 object 字符串」-> 解析成 dict 后透传（这两种壳都收）；
  4. localProxy / liveContent 只兜异常，不改返回形态（它们有自己的契约）。

用法：各脚本末尾（在 _playlines.install 之后）
    import _safe_api; _safe_api.install(Spider)

幂等：重复 install 不会重复包裹。零第三方依赖，Chaquopy 可用。
"""

import functools
import json
import time

__all__ = ["install", "normalize"]

# 只允许这些方法的返回值被归一化；其余方法保持原样
_JSON_METHODS = (
    "homeContent",
    "homeVideoContent",
    "categoryContent",
    "detailContent",
    "searchContent",
    "playerContent",
    "action",
)

# 只兜异常、不改返回形态的方法
_PASSTHROUGH_METHODS = (
    "localProxy",
    "proxy",
    "liveContent",
)


def _empty(name):
    """按方法返回壳能解析的空结构（宁可空列表，也不要崩溃）"""
    if name == "playerContent":
        return {"parse": 0, "url": "", "header": {}}
    if name == "action":
        return {"msg": ""}
    if name == "homeContent":
        return {"class": [], "filters": {}, "list": []}
    if name == "homeVideoContent":
        return {"list": []}
    if name == "liveContent":
        return []
    if name == "localProxy" or name == "proxy":
        return [404, "text/plain", b"", None]
    # categoryContent / detailContent / searchContent
    return {"list": []}


_LOG_STATE = {}          # (类名, 方法名) -> [次数, 上次记录时间]
_LOG_LIMIT = 3           # 同一种问题最多记 3 次，避免刷屏
_LOG_INTERVAL = 60.0


def _warn(self, method, reason, exc=None):
    key = (getattr(type(self), "__name__", "Spider"), method)
    now = time.time()
    st = _LOG_STATE.get(key)
    if st is None or now - st[1] > _LOG_INTERVAL:
        st = [0, now]
    if st[0] >= _LOG_LIMIT:
        _LOG_STATE[key] = st
        return
    st[0] += 1
    _LOG_STATE[key] = st
    msg = "[safe_api] %s.%s -> %s" % (key[0], method, reason)
    if exc is not None:
        msg += " | %s: %s" % (type(exc).__name__, exc)
    try:
        log = getattr(self, "log", None)
        if callable(log):
            log(msg)
        else:
            print(msg)
    except Exception:
        try:
            print(msg)
        except Exception:
            pass


def normalize(name, value, spider=None):
    """把主方法返回值收敛成壳能解析的类型；返回 (是否合法, 归一化后的值)"""
    if isinstance(value, dict):
        return True, value

    # ★2026-12-02 修复(#123): homeVideoContent 的合法返回就是 list（TVBox 契约），
    #   旧版这里只认 dict, 把 list 强行换成 {"list": []} → 剧踪影院/文采的
    #   homeContent.list 变成 dict、体检脚本遍历时 str.get 抛 AttributeError,
    #   真实后果是首页推荐全空。list 对这两个方法合法, 直接放行。
    if name in ("homeVideoContent",) and isinstance(value, list):
        return True, value

    if isinstance(value, str):
        s = value.strip()
        if not s:
            if spider is not None:
                _warn(spider, name, "返回空字符串, 已替换为空结构")
            return False, _empty(name)
        # 壳允许 "JSON 对象字符串"，解析后透传，省得 Gson 走两次
        try:
            parsed = json.loads(s)
        except Exception:
            parsed = None
        if isinstance(parsed, dict):
            return True, parsed
        # 纯文本：失效鉴权页 / 错误提示 / HTML —— 正是崩溃元凶
        if spider is not None:
            _warn(spider, name, "返回纯字符串(非JSON对象), 已替换为空结构 | 前80字: %s" % s[:80])
        return False, _empty(name)

    if value is None:
        if spider is not None:
            _warn(spider, name, "返回 None, 已替换为空结构")
        return False, _empty(name)

    # list / bool / int 等：对详情类方法也不是合法对象
    if spider is not None:
        _warn(spider, name, "返回 %s, 已替换为空结构" % type(value).__name__)
    return False, _empty(name)


def _guard(name, fn, normalize_result):
    @functools.wraps(fn)
    def inner(self, *args, **kwargs):
        try:
            result = fn(self, *args, **kwargs)
        except Exception as exc:
            _warn(self, name, "方法抛异常, 已兜住", exc)
            return _empty(name)
        if not normalize_result:
            return result
        ok, value = normalize(name, result, self)
        return value
    return inner


def install(sp_cls):
    """给 Spider 的主方法装守卫（幂等，可重复调用）"""
    if getattr(sp_cls, "_safe_api_hooked", False):
        return sp_cls
    for name in _JSON_METHODS:
        fn = getattr(sp_cls, name, None)
        if callable(fn):
            setattr(sp_cls, name, _guard(name, fn, True))
    for name in _PASSTHROUGH_METHODS:
        fn = getattr(sp_cls, name, None)
        if callable(fn):
            setattr(sp_cls, name, _guard(name, fn, False))
    sp_cls._safe_api_hooked = True
    return sp_cls
''')

# ==================== 内联依赖 END ====================

"""
@header({
  searchable: 1,
  filterable: 1,
  quickSearch: 1,
  title: '简云影视',
  lang: 'hipy'
})
"""

# -*- coding: utf-8 -*-
# 站点: 简云影视  入口 https://jianyunys.com/  实际内容域 https://jisuzhuiju.com/
# 重要: jianyunys.com 的 /detail/*.html 是 SPA 回退（任何路径都返回首页 78569 字节），
#       真实详情页在 jisuzhuiju.com，故本源统一走 jisuzhuiju.com，jianyunys.com 仅作备域
# 程序: 自研（服务端渲染 + JSON-LD）
#   首页  /              含 application/ld+json 的 ItemList（精选推荐）
#   分类  /type/{拼音}.html        例 /type/dianying.html (只有这一屏, 分页是假的)
#   列表  /filter?channel={1-4}&type=&area=&year=&sort=&page=   分类/筛选/翻页全走它
#   详情  /detail/{id}.html
#   线路  <button class="source-tab" data-target="source-{i}">线路名</button>
#   播放  /vodplay/{id}-{线路码}-{n}.html   例 /vodplay/702-bfzym3u8-1.html
#   搜索  /search?keyword={kw}
# 本资源仅可用于个人学习爬虫技术，请勿用于商业用途

import json
import re
import sys
import urllib.parse

import urllib3

urllib3.disable_warnings(urllib3.exceptions.InsecureRequestWarning)
sys.path.append('..')

try:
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
    from _playcache import PlayCache, SeqPrefetch
except Exception:
    PlayCache = SeqPrefetch = None


# 共享 keep-alive 连接池(减少同域重复握手); 缺 _net.py 时退化为原 requests 行为
try:
    import _net
except Exception:
    class _net(object):   # 兜底：懒导入 requests，单文件搬走也能跑
        get = staticmethod(lambda *a, **k: __import__('requests').get(*a, **k))
        post = staticmethod(lambda *a, **k: __import__('requests').post(*a, **k))
        head = staticmethod(lambda *a, **k: __import__('requests').head(*a, **k))
        request = staticmethod(lambda *a, **k: __import__('requests').request(*a, **k))


class Spider(_BaseSpider):
    host = 'https://jisuzhuiju.com'
    backup = 'https://jianyunys.com'
    headers = {
        'User-Agent': ('Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 '
                       '(KHTML, like Gecko) Chrome/126.0.0.0 Safari/537.36'),
        'Referer': 'https://jisuzhuiju.com/',
        'Accept-Language': 'zh-CN,zh;q=0.9',
    }

    categories = [
        ('dianying', '电影'), ('dianshiju', '电视剧'),
        ('dongman', '动漫'), ('zongyi', '综艺'),
    ]

    # ---- 筛选: 站点真正的列表页是 /filter?channel=..&type=..&area=..&year=..&sort=..&page=.. ----
    # 实测(2026-10-23):
    #   channel  1=电视剧 2=电影 3=动漫 4=综艺(取自分类页 /filter 链接的 channel 段)
    #   type     剧情 id, 各频道一段连续区间(取自 /type/{拼音}.html 的 type-filter-tag)
    #   area     地区中文(大陆/香港/台湾/美国/英国/法国/德国/日本/韩国/泰国/印度/其他)
    #   year     年份; -1 = 更早(站点"其他"档)
    #   sort     hot=热度(站点默认, 不传 sort 与 sort=hot 返回完全一致) / time=上映时间 / score=评分
    #   page     页码, 1 起; 越界会被夹到最后一页
    # ★ /type/{拼音}.html?page=N 的分页是假的: page=1/2/3/99 返回字节数与前 48 条完全相同,
    #   真分页只在 /filter, 故 categoryContent 统一走 /filter(代价: 每页 12 条而不是 48 条)
    CHANNEL = {'dianshiju': '1', 'dianying': '2', 'dongman': '3', 'zongyi': '4'}
    PER_PAGE = 12
    # 排序不下发 hot: 它就是站点默认排序, 传与不传返回同一份列表
    SORT_VALS = [('上映时间', 'time'), ('评分', 'score')]
    AREA_VALS = ['大陆', '香港', '台湾', '美国', '英国', '法国', '德国',
                 '日本', '韩国', '泰国', '印度', '其他']
    YEAR_VALS = [('2026', '2026'), ('2025', '2025'), ('2024', '2024'), ('2023', '2023'),
                 ('2022', '2022'), ('2021', '2021'), ('2020', '2020'), ('2019', '2019'),
                 ('2018', '2018'), ('更早', '-1')]
    # 各频道剧情类型 (名称, type id)
    TYPE_VALS = {
        'dianying': [('动作', 43), ('喜剧', 44), ('爱情', 45), ('科幻', 46), ('恐怖', 47),
                     ('剧情', 48), ('战争', 49), ('犯罪', 50), ('惊悚', 51), ('冒险', 52),
                     ('悬疑', 53), ('动画', 54), ('武侠', 55), ('古装', 56), ('历史', 57),
                     ('传记', 58), ('纪录片', 59)],
        'dianshiju': [('剧情', 7), ('古装', 9), ('战争', 10), ('谍战', 11), ('爱情', 12),
                      ('罪案', 13), ('悬疑', 14), ('家庭', 15), ('军旅', 16), ('喜剧', 17),
                      ('都市', 18), ('武侠', 19), ('言情', 20), ('偶像', 21), ('青春', 22),
                      ('农村', 23), ('穿越', 24), ('奇幻', 25), ('历史', 26), ('年代', 27),
                      ('科幻', 28), ('生活', 29), ('励志', 31), ('婚姻', 32), ('警匪', 33),
                      ('犯罪', 34), ('推理', 35), ('商战', 36), ('宫廷', 37), ('仙侠', 38),
                      ('神话', 39), ('动作', 40), ('复仇', 41), ('惊悚', 42)],
        'dongman': [('热血', 60), ('恋爱', 61), ('校园', 62), ('搞笑', 63), ('机甲', 64),
                    ('神魔', 65), ('竞技', 66), ('冒险', 67), ('治愈', 68), ('百合', 69),
                    ('萝莉', 70), ('后宫', 71), ('励志', 72), ('泡面番', 73),
                    ('国产动漫', 74), ('日本动漫', 75), ('欧美动漫', 76)],
        'zongyi': [('选秀', 77), ('情感', 78), ('访谈', 79), ('播报', 80), ('旅游', 81),
                   ('音乐', 82), ('美食', 83), ('纪实', 84), ('曲艺', 85), ('游戏', 86),
                   ('亲子', 87), ('职场', 88), ('脱口秀', 89), ('真人秀', 90), ('晚会', 91)],
    }
    # 实测「真生效但库里 0 条」的项(不是被静默忽略, 是确实没内容) -> 不下发, 免得点进去是空白
    EMPTY = {('dongman', 'area', '印度'), ('dongman', 'type', '泡面番')}

    def init(self, extend=""):
        # 播放结果缓存 + 集序链预取(秒切); _playcache 缺失时自动降级为原行为
        self._pc = PlayCache(ttl=300, maxsize=120) if PlayCache else None
        self._seq = SeqPrefetch(self._pc, max_inflight=2) if (SeqPrefetch and self._pc) else None
        try:
            self.host = (json.loads(extend).get('host') or self.host) if extend else self.host
        except Exception:
            pass

    def _net_mode(self):
        """探测宿主网络接口能力并缓存（各宿主 net 形态不一，绝不假设有 get()）。
        - 'req'      : 修狗TV / FongMi 新接口 RuntimeNet.req(url, {headers, timeout(ms)}) -> {code, content}
        - 'get'      : 老 FongMi net.get(url, headers, timeout) -> Response(.text)
        - 'requests' : 无 net（电脑桩 / 离线自测）
        """
        m = getattr(self, '_net_mode_cache', None)
        if m is not None:
            return m
        net = getattr(self, 'net', None)
        if net is not None and hasattr(net, 'req'):
            m = 'req'
        elif net is not None and hasattr(net, 'get'):
            m = 'get'
        else:
            m = 'requests'
        self._net_mode_cache = m
        return m

    def _get(self, url, timeout=15):
        """取文本，跨宿主兼容：net.req -> net.get -> requests，逐层回退。"""
        mode = self._net_mode()
        if mode == 'req':
            try:
                resp = self.net.req(url, {'headers': self.headers,
                                          'timeout': int(timeout * 1000)})
                if isinstance(resp, dict):
                    code = resp.get('code')
                    content = resp.get('content')
                    if isinstance(code, int) and 200 <= code < 300 and isinstance(content, str):
                        return content
                elif isinstance(resp, str):
                    return resp
                elif resp is not None and hasattr(resp, 'text'):
                    return resp.text
            except Exception:
                pass
        elif mode == 'get':
            try:
                r = self.net.get(url, headers=self.headers, timeout=timeout)
                if r is not None:
                    if hasattr(r, 'text'):
                        return r.text
                    if isinstance(r, str):
                        return r
            except Exception:
                pass
        import requests
        r = _net.get(url, headers=self.headers, timeout=timeout, verify=False)
        r.encoding = 'utf-8'
        return r.text

    def _fix(self, u):
        if not u:
            return ''
        if u.startswith('//'):
            return 'https:' + u
        # Android 9+ 默认禁止明文流量，图床给 http 会加载不出来
        # （本源 m.ykimg.com 有部分就是 http，已实测其 https 可用），统一升 https
        if u.startswith('http://'):
            u = 'https://' + u[len('http://'):]
        if u.startswith('http'):
            return u
        return self.host + '/' + u.lstrip('/')

    # 封面属性优先级：懒加载站点的 src 常是占位图，真封面在 data-original
    _PIC_ATTRS = ('data-original', 'data-src', 'data-echo', 'data-lazy-src', 'src')
    _BAD_PIC = re.compile(r'(load\.gif|load\.png|placeholder|blank|nopic|default\.jpg|logo)', re.I)

    def _img_pic(self, html):
        """取一段 html 里第一张可用封面。
        不能用 `<img[^>]+(?:data-original|src)=".."` 一条正则——`[^>]+` 贪婪会匹配到
        「最后一个」属性，懒加载站点必然取到占位图。这里逐个 <img> 按属性优先级尝试。"""
        for tag in re.finditer(r'<img[^>]*>', html or '', re.I):
            t = tag.group(0)
            for a in self._PIC_ATTRS:
                m = re.search(a + r'="([^"]+)"', t, re.I)
                if not m:
                    continue
                u = (m.group(1) or '').strip()
                if not u or u.startswith('data:') or self._BAD_PIC.search(u):
                    continue
                return u
        return ''

    def _card_pics(self, html):
        """建立 vid -> 封面 的映射。JSON-LD 只有 name/url 不带图，必须回头从卡片补。"""
        pics = {}
        for m in re.finditer(r'<a\s[^>]*href="/detail/(\d+)\.html"[^>]*>(.*?)</a>',
                             html, re.S | re.I):
            vid, blk = m.group(1), m.group(2)
            if vid in pics:
                continue
            u = self._img_pic(blk)
            if u:
                pics[vid] = u
        return pics

    # ---------------- 列表解析 ----------------
    def _parse_list(self, html):
        """优先吃首页 JSON-LD 的 ItemList；没有则退回 a[href=/detail/{id}.html] 卡片。"""
        vods = []
        seen = set()
        # 0) 先从卡片抓封面：JSON-LD 里只有 name/url，没有图片字段，
        #    原来这里直接把 vod_pic 写死成 '' 就 return -> 整个列表页没图。
        pics = self._card_pics(html)
        # 1) JSON-LD
        for m in re.finditer(r'<script type="application/ld\+json">(.*?)</script>', html, re.S):
            try:
                data = json.loads(m.group(1))
            except Exception:
                continue
            graph = data.get('@graph') if isinstance(data, dict) else None
            nodes = graph if graph else ([data] if isinstance(data, dict) else data)
            for node in nodes:
                for item in (node.get('itemListElement') or []):
                    url = (item.get('url') or '') if isinstance(item, dict) else ''
                    name = (item.get('name') or '') if isinstance(item, dict) else ''
                    mm = re.search(r'/detail/(\d+)\.html', url)
                    if not mm or not name:
                        continue
                    vid = mm.group(1)
                    if vid in seen:
                        continue
                    seen.add(vid)
                    vods.append({'vod_id': vid, 'vod_name': name,
                                 'vod_pic': self._fix(pics.get(vid, '')), 'vod_remarks': ''})
        if vods:
            return vods

        # 2) 卡片回退
        for m in re.finditer(r'<a\s[^>]*href="(?:/detail/(\d+)\.html)"[^>]*>(.*?)</a>',
                             html, re.S | re.I):
            vid, blk = m.group(1), m.group(2)
            if vid in seen:
                continue
            tag = m.group(0)
            name = ''
            tm = re.search(r'\stitle="([^"]{1,60})"', tag)
            if tm and tm.group(1).strip():
                name = tm.group(1).strip()
            if not name:
                # /filter 页卡片的名字在 <p class="vod-title mb-0">, 前面是 '-' 不是空格,
                # 所以这里要允许 '-', 否则会掉到 alt="xx封面图片" 拿到带后缀的脏名字
                tm = re.search(r'class="[^"]*(?:^|[\s\-])title[^"]*"[^>]*>\s*([^<]{1,60})', blk)
                if tm:
                    name = tm.group(1).strip()
            if not name:
                tm = re.search(r'alt="([^"]{1,60})"', blk)
                if tm:
                    name = tm.group(1).strip()
            if not name:
                continue
            seen.add(vid)
            pic = self._img_pic(blk)
            vods.append({'vod_id': vid, 'vod_name': name,
                         'vod_pic': self._fix(pic), 'vod_remarks': ''})
        return vods

    # ---------------- 首页 / 分类 ----------------
    def homeContent(self, filter):
        result = {'class': [{'type_id': t, 'type_name': n} for t, n in self.categories]}
        try:
            result['list'] = self._parse_list(self._get(self.host + '/'))
        except Exception:
            try:
                result['list'] = self._parse_list(self._get(self.backup + '/'))
            except Exception:
                result['list'] = []
        if filter:
            try:
                result['filters'] = self._filters()
            except Exception:
                pass
        return result

    def homeVideoContent(self):
        try:
            return {'list': self._parse_list(self._get(self.host + '/'))}
        except Exception:
            return {'list': []}

    # ---------------- 筛选器 ----------------
    def _filters(self):
        """按 /filter 的参数逐组拼。key 必须是字符串 tid, 且与 class 里的 type_id 对得上。"""
        box = {}
        for tid, _n in self.categories:
            groups = []
            tvs = self.TYPE_VALS.get(tid) or []
            if tvs:
                groups.append({'key': 'type', 'name': '类型', 'value':
                               [{'n': '全部', 'v': ''}] +
                               [{'n': n, 'v': str(i)} for n, i in tvs
                                if (tid, 'type', n) not in self.EMPTY]})
            groups.append({'key': 'area', 'name': '地区', 'value':
                           [{'n': '全部', 'v': ''}] +
                           [{'n': a, 'v': a} for a in self.AREA_VALS
                            if (tid, 'area', a) not in self.EMPTY]})
            groups.append({'key': 'year', 'name': '年份', 'value':
                           [{'n': '全部', 'v': ''}] +
                           [{'n': n, 'v': v} for n, v in self.YEAR_VALS
                            if (tid, 'year', v) not in self.EMPTY]})
            groups.append({'key': 'sort', 'name': '排序', 'value':
                           [{'n': '全部', 'v': ''}] +
                           [{'n': n, 'v': v} for n, v in self.SORT_VALS]})
            box[tid] = groups
        return box

    def _url(self, tid, pg=1, ext=None):
        """拼 /filter 的列表 URL: 频道写死 channel, 其余来自筛选参数"""
        q = {'channel': self.CHANNEL.get(tid, ''), 'type': '', 'area': '',
             'year': '', 'sort': '', 'page': str(pg)}
        if isinstance(ext, dict):
            for k in ('type', 'area', 'year', 'sort'):
                q[k] = str(ext.get(k) or '')
        return '%s/filter?%s' % (self.host, urllib.parse.urlencode(q))

    def _pagecount(self, html, pg, n):
        """分页控件的「尾页」就是总页数; 解析不到再按是否满页收敛"""
        mx = 0
        for m in re.finditer(r'/filter\?[^"\']*page=(\d+)', html or ''):
            mx = max(mx, int(m.group(1)))
        if mx:
            return mx
        return pg if n < self.PER_PAGE else pg + 1

    def categoryContent(self, tid, pg, filter, extend):
        pg = int(pg) if str(pg).isdigit() and int(pg) > 0 else 1
        try:
            html = self._get(self._url(tid, pg, extend))
            vods = self._parse_list(html)
            pc = self._pagecount(html, pg, len(vods))
            return {'list': vods, 'page': pg, 'pagecount': pc,
                    'limit': self.PER_PAGE, 'total': pc * self.PER_PAGE}
        except Exception:
            return {'list': [], 'page': pg}

    # ---------------- 详情 ----------------
    def detailContent(self, ids):
        vid = ids[0] if isinstance(ids, list) else ids
        try:
            html = self._get('%s/detail/%s.html' % (self.host, vid))
        except Exception:
            return {'list': []}

        name = ''
        tm = re.search(r'<h1[^>]*class="[^"]*detail-title[^"]*"[^>]*>(.*?)</h1>', html, re.S)
        if not tm:
            tm = re.search(r'<h1[^>]*>(.*?)</h1>', html, re.S)
        if tm:
            seg = re.sub(r'<span[^>]*>.*?</span>', '', tm.group(1), flags=re.S)
            name = re.sub(r'<[^>]+>', '', seg).strip()
        if not name:
            tm = re.search(r'<title>(.*?)\s*(?:动漫|高清).*?-\s*极速追剧', html)
            if tm:
                name = tm.group(1).strip().strip('《》')

        pic = ''
        im = re.search(r'class="[^"]*detail-poster[^"]*"[^>]*>\s*<img[^>]+src="([^"]+)"', html)
        if not im:
            im = re.search(r'<img[^>]+src="([^"]+)"[^>]*alt="[^"]*海报', html)
        if im:
            pic = im.group(1)

        def meta(*labels):
            for lb in labels:
                m = re.search(r'%s[:：]\s*(?:<[^>]+>)*\s*([^<]{1,80})' % lb, html)
                if m and m.group(1).strip():
                    return m.group(1).strip()
            return ''

        desc = ''
        dm = re.search(r'<meta name="description" content="([^"]+)"', html)
        if dm:
            desc = dm.group(1).strip()[:300]

        # 线路：button.source-tab 的 data-target="source-{i}"
        tab_names = {}
        for m in re.finditer(r'data-target="source-(\d+)"[^>]*>([^<]{1,20})<', html):
            tab_names[m.group(1)] = m.group(2).strip()

        from_list, url_list = [], []
        for m in re.finditer(r'id="source-(\d+)"(.*?)(?=id="source-\d+"|\Z)', html, re.S):
            idx, blk = m.group(1), m.group(2)
            eps = re.findall(r'href="(/vodplay/\d+-[\w\-]+-\d+\.html)"[^>]*>\s*([^<]{1,30})\s*</a>',
                             blk)
            if not eps:
                continue
            url_list.append('#'.join('%s$%s' % (t.strip(), u) for u, t in eps))
            from_list.append(tab_names.get(idx, '线路' + str(int(idx) + 1)))

        if self._seq is not None:
            for _ln, _uu in zip(from_list, url_list):
                _chain = [x.split('$', 1)[1] if '$' in x else x for x in str(_uu).split('#') if x]
                if _chain:
                    self._seq.add_chain(_ln, _chain)
                    self._seq.schedule_next(self._resolve_play, _ln, _chain[0])
        return {'list': [{
            'vod_id': vid, 'vod_name': name, 'vod_pic': self._fix(pic),
            'type_name': meta('类型', '分类'),
            'vod_year': meta('年份', '年代'),
            'vod_area': meta('地区', '国家', '产地'),
            'vod_remarks': meta('更新', '状态'),
            'vod_actor': meta('主演', '演员'),
            'vod_director': meta('导演'),
            'vod_content': desc or self._desc(html),
            'vod_play_from': '$$$'.join(from_list),
            'vod_play_url': '$$$'.join(url_list),
        }]}

    def _desc(self, html):
        m = re.search(r'class="[^"]*(?:desc|intro|content|blurb)[^"]*"[^>]*>(.*?)</(?:div|p|span)>',
                      html, re.S)
        if not m:
            return ''
        return re.sub(r'\s+', ' ', re.sub(r'<[^>]+>', '', m.group(1))).strip()[:300]

    # ---------------- 搜索 ----------------
    def searchContent(self, key, quick, pg='1'):
        kw = urllib.parse.quote(str(key))
        url = '%s/search?keyword=%s' % (self.host, kw)
        try:
            return {'list': self._parse_list(self._get(url)), 'page': int(pg)}
        except Exception:
            return {'list': [], 'page': int(pg)}

    # ---------------- 播放 ----------------
    def playerContent(self, flag, id, vipFlags=None):
        _flag = str(flag or '')
        _rid = str(id or '')
        # 归一化: 部分壳(OK影视/FongMi)会把 "集名$id" 整条传进来, 剥前缀后统一作缓存键
        if '$' in _rid:
            _h, _t = _rid.rsplit('$', 1)
            if _h and len(_h) <= 40 and not any(_c in _h for _c in '/:?&='):
                _rid = _t
        _pk = (_flag, _rid)
        if self._pc is not None:
            _hit = self._pc.get(_pk)
            if _hit is not None:
                if self._seq is not None:
                    self._seq.schedule_next(self._resolve_play, _flag, _rid)
                return _hit
        _res = self._resolve_play(flag, id, vipFlags)
        if self._pc is not None and isinstance(_res, dict) and _res.get('url') \
                and int(_res.get('parse', 0) or 0) == 0:
            self._pc.put(_pk, _res)
            if self._seq is not None:
                self._seq.schedule_next(self._resolve_play, _flag, _rid)
        return _res

    def _resolve_play(self, flag, id, vipFlags=None):
        """id 形如 /vodplay/{vodId}-{线路码}-{n}.html

        该站播放地址不在 HTML 里，由 play-router.js 异步请求
        /api/play-url?vodId=&playFrom=&index= 拿（返回 {code,url,mode,headers}）。
        """
        # 部分壳(OK影视/FongMi)会把整个选集条目 "名称$token" 直接传给 playerContent
        # (播放内核兼容性测试实测), 不剥集名前缀会解析失败; 仅当 "$" 前是纯集名时才剥,
        # 防止误伤 token 内部合法含 $ 的 URL(前缀含 /:?&= 等 URL 特征则不剥)。
        _ep_raw = str(id or '')
        if '$' in _ep_raw:
            _ep_h, _ep_t = _ep_raw.rsplit('$', 1)
            if _ep_h and len(_ep_h) <= 40 and not any(_c in _ep_h for _c in '/:?&='):
                id = _ep_t
        path = str(id)
        mm = re.search(r'/vodplay/(\d+)-([\w\-]+)-(\d+)\.html', path)
        result = {'parse': 1, 'playUrl': '', 'url': path if path.startswith('http')
                  else self.host + path, 'header': self.headers}
        if not mm:
            return result
        vod_id, play_from, n = mm.group(1), mm.group(2), mm.group(3)
        for idx in (n, str(int(n) - 1)):
            try:
                api = '%s/api/play-url?vodId=%s&playFrom=%s&index=%s' % (
                    self.host, urllib.parse.quote(vod_id),
                    urllib.parse.quote(play_from), urllib.parse.quote(idx))
                data = json.loads(self._get(api))
                if data.get('code') == 200 and data.get('url'):
                    play = data['url']
                    result.update(self._wrap(play))
                    if data.get('headers'):
                        try:
                            result['header'].update(data['headers'])
                        except Exception:
                            pass
                    return result
            except Exception:
                continue
        return result

    @staticmethod
    def _wrap(play):
        if re.search(r'\.(m3u8|mp4|flv)(\?|$)', play, re.I):
            return {'parse': 0, 'url': play}
        return {'parse': 1, 'url': play}

    def isVideoFormat(self, url):
        return bool(re.search(r'\.(m3u8|mp4|flv)', url, re.I))

    def manualVideoCheck(self):
        return False

    def localProxy(self, param):
        return None

    def destroy(self):
        pass

if __name__ == '__main__':
    pass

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
            nf, nu = _lq_sort(sp, frms, urls)
            v['vod_play_from'] = '$$$'.join(nf)
            v['vod_play_url'] = '$$$'.join(nu)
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

# ============ 播放线路统一后处理 (2026-10-31) ============
# 规则(见 _playlines.py): 4K > 2K > 1080P > 720P 置顶排序; 线路数 > 5 时
# 只保留 5 条优选(高分辨率/高码率/可播), 低分辨率、低速、死链删除;
# 腾讯/爱奇艺/优酷/芒果/bilibili 线路不参与 5 条配额, 始终保留。
def _playlines_hook():
    try:
        import _playlines as _pl
        _pl.install(Spider)
    except Exception:
        pass


_playlines_hook()
