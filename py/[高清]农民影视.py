# -*- coding: utf-8 -*-
# ==================== 内联依赖 BEGIN (vendor_inline) ====================
# 本段由 D:/tmp/vendor_inline.py 自动生成，请勿手改。
# 作用：把 py/<模块>.py 原文注册进 sys.modules，等价于本地 import，
#      脚本可单文件搬走（缺同目录 .py 也能跑，功能不降级）。
# 涉及的模块：_net, _codec, _playlines, _safe_api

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

'''
农民影视 (站点自称「旺旺影视」, 域名 wwgz)
==============================================================================
本文件由原「糯米APP.py」与原「农民影视.py」**合成**而来 —— 两者指向的是同一站点
`https://vip.wwgz.cn:5200`, 只是实现路线不同。合并时逐项实测取长补短。

----------------------------------------------------------------------------
一、逐项对比(全部实测, 2026-10-23)
----------------------------------------------------------------------------
项            糯米APP.py                    农民影视.py                 合成取舍
站点/域名     vip.wwgz.cn:5200 实测可用      vip.wwgz.cn:5200            同源, 确认合并可行
              (规则里的 m./www. 全不可达)
解析库        lxml + xpath                   pyquery                     用 lxml(依赖更少, 选择器已实测)
分类          5 个: 1/2/3/4/26               6 个: 12/4/1/2/3/26          取农民 6 个, 2026-10-24 按用户
                                                                          要求删掉 12(国产剧) -> 现 5 个
筛选          year/area/by/cateId **全部      cateConfig 每项只有 1 个值    取糯米; 并给 12 分类补挂
              实测与基线不同**               (等于没有筛选, 4 项全同基线)   year/area/by(实测有效)
                                                                          (12 分类已删, 补挂随之取消)
pagecount     解析「当前:x/y页」真页数        恒 9999                      取糯米; 空页回退一页
              (691/447/116/239/798)
vod_id        纯数字 id                      完整详情页 URL               取数字 id(更短更稳)
首页备注      sBottom 过滤纯数字片段          sBottom 原样 -> 带 "0.0" 尾巴 取糯米
详情线路名    .hd ul li(只线路名)             ul li(把集数也算成线路)       取糯米; 农民会让「线路数」= 集数+1
                                              -> 1 条线路被拆成 20 条, 播放错位
集数          .bd .numList 每个 div 一条      .numList li, 同样反转         一致
详情元信息    年代/状态/主演/导演 都能取到    主演/导演取到空, remarks=None  取糯米
vod_content   detail-con                     .detail-con p                取糯米(更全, 283 vs 269 字)
播放          mac_url 一次拿全线路全         /player/{id}.js -> 实测 404   取糯米; 404 兜底改成
              集数, parse=0 直链 m3u8         + 实际 id 里没 @ -> parse=1   丢播放页 URL(不再是裸 id)
图床          img.lzipic.com 等直出          额外把 pic.lzzypic.com 替换   删掉替换(站内已无此域名,
                                             成 img.lzzyimg.com            两个域名实测都连不上, 是死代码)
搜索          GET + globalPicList             POST + #data_list            取 GET(与首页/分类同一套
                                                                           选择器, 实测结果一致 20 条)
线路排序      无                              末尾「按实测分辨率/码率排序」  保留(实测有 2 线路样本;
                                              自动补丁                     单线路时 n<2 直接返回, 零开销)

二、本文件相对规则的实测修正(与 FTY/nmys.json 规则文件不一致的地方)
----------------------------------------------------------------------------
  1. 规则给的 m.wwgz.cn / www.wwgz.cn 实测全部不可达, 真正可用的是 https://vip.wwgz.cn:5200
  2. 首页/分类列表节点是 //div[contains(@class,'globalPicList')]//li
     (规则里的 mod_a globalPadding / picTxt picTxtA 在该站模板下取不到)
  3. 地区值「米国」返回 0 条 -> 站点实际用词是「美国」; 已按实测值下发
  4. 排序 by=time 与不传完全同序(站点默认即按时间) -> 不下发, 只给 人气/评分
  5. 动漫子类 19(动漫片) 恒 0 条 -> 剔除; 18(动漫剧) 与 4(动漫) 结果完全相同 -> 动漫不挂类型筛选
  6. 详情页/播放页结构与规则完全不同:
     - 线路名: #leftTabBox .hd ul li a 文本 (线路①/线路② ...)
     - 集数:   #leftTabBox .bd .numList (每个 div 一条线路, 倒序排列, 需反转)
     - 真实地址: 播放页内联 JS 的 mac_url 变量, 一次给出「全部线路 x 全部集数」,
                形如 第01集$url#第02集$url$$$第01集$url#... ; 与 src/num 参数无关
  7. 分类页有「共N条数据 当前:x/y页」文本 -> 直接解析出真实总页数, 不用 9999
  8. 搜索不支持翻页 (page/p/pg/pageindex 全部无效, 各页返回完全相同) -> pagecount=1
  9. 国产剧(12) 与 电视剧(2) 内容有重叠但 pagecount 不同(116/447), 带 area 筛选后结果
     完全不同 -> 12 是真分类; 但 2026-10-24 用户要求分类栏不再显示国产剧, 已移除顶级
     分类 12(电视剧下的「国产剧」子类型筛选保留, 仍走 tid=12)
 10. 农民版的图床替换规则 pic.lzzypic.com -> img.lzzyimg.com 已失效(站内图床现为
     img.lzipic.com / mg.lzipic.com / img.liangzipic.com, 两个旧域名实测都连不上) -> 已删
 11. ★ 图床修复(2026-10-23): 站内大量封面指向 iimg.lzipic.com, 该域 DNS 解析失败
     (与 mg./pic. 同属死域) -> 首页+分类+搜索实测 38% 的图是黑的。三域同路径在
     img.lzipic.com 上 13/13 全出图 -> _norm_pic 统一镜像到 img.lzipic.com。
     注: 验证图床必须**串行**请求, 并发会被 CDN 防护拦成全失败, 得出反向错误结论。
'''
import re
import sys
import time
import datetime
import requests
from lxml import etree

sys.path.append('..')
try:
    from base.spider import Spider
except Exception:
    class Spider(object):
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

# 共享 keep-alive 连接池(减少同域重复握手); 缺 _net.py 时退化为原 requests 行为
try:
    import _net
except Exception:
    class _net(object):   # 兜底：懒导入 requests，单文件搬走也能跑
        get = staticmethod(lambda *a, **k: __import__('requests').get(*a, **k))
        post = staticmethod(lambda *a, **k: __import__('requests').post(*a, **k))
        head = staticmethod(lambda *a, **k: __import__('requests').head(*a, **k))
        request = staticmethod(lambda *a, **k: __import__('requests').request(*a, **k))
_UA = ('Mozilla/5.0 (Linux; Android 10; LYA-AL00; HMSCore 6.4.0.312; GMSCore 20.15.16) '
       'AppleWebKit/537.36 (KHTML, like Gecko) Chrome/83.0.4103.106 HuaweiBrowser/11.0.4.300 '
       'Mobile Safari/537.36')

# ---------------------------------------------------------------- 筛选常量(全部实测过)
# 电影(1) / 电视剧(2) 的子类型; 动漫(4) 的子类实测与父类相同 -> 不挂。
# 注: 这里的 12(国产剧) 是「电视剧」的子类型筛选值, 与已删除的顶级分类 12 是同一个 tid,
#     作为筛选维度仍然有效(实测结果与电视剧不同), 故保留。
_NM_CATE_SUB = {
    '1': [('动作片', '5'), ('喜剧片', '6'), ('爱情片', '7'), ('科幻片', '8'), ('恐怖片', '9'),
          ('剧情片', '10'), ('战争片', '11'), ('惊悚片', '16'), ('奇幻片', '17')],
    '2': [('国产剧', '12'), ('港台剧', '13'), ('日韩剧', '14'), ('欧美剧', '15')],
}
_NM_AREAS = ['大陆', '香港', '台湾', '美国', '韩国', '日本', '泰国',
             '新加坡', '马来西亚', '印度', '英国', '法国', '加拿大']
_NM_SORTS = [('人气', 'hits'), ('评分', 'score')]
# 2026-10-24 用户要求删掉顶级分类「国产剧」(12) —— 与电视剧(2) 内容重叠, 面板上重复。
# (12 这个 tid 本身仍有效: 电视剧分类下的「国产剧」子类型筛选还在用, 见 _NM_CATE_SUB)
_NM_CLASSES = [
    {'type_name': '电影', 'type_id': '1'},
    {'type_name': '电视剧', 'type_id': '2'},
    {'type_name': '综艺', 'type_id': '3'},
    {'type_name': '动漫', 'type_id': '4'},
    {'type_name': '短剧', 'type_id': '26'},
]
_NM_PAGE_RE = re.compile(r'当前\s*:\s*\d+\s*/\s*(\d+)\s*页')
_NM_DETAIL_RE = re.compile(r'/vod-detail-id-(\d+)')
_NM_PLAY_RE = re.compile(r'/vod-play-id-(\d+)-src-(\d+)-num-(\d+)')
_NM_MAC_RE = re.compile(r"mac_url\s*=\s*'([^']*)'")

# ---------------------------------------------------------------- 图床
# 站内图床是 lzipic 系，多个入口指向同一套存储。
# 2026-10-23 串行实测：img.lzipic.com / img.liangzipic.com 全部可用（同路径字节数一致）；
# iimg.lzipic.com / mg.lzipic.com / pic.lzipic.com DNS 直接解析失败 -> 图全黑。
PIC_HOST_MAIN = 'https://img.lzipic.com'
_NM_PIC_DEAD_RE = re.compile(r'https?://(?:iimg|mg|pic)\.lzipic\.com')

def _nm_txt(node):
    if node is None:
        return ''
    try:
        return re.sub(r'\s+', ' ', ''.join(node.itertext())).strip()
    except Exception:
        return ''

def _nm_first(doc, xpaths):
    for xp in xpaths:
        try:
            r = doc.xpath(xp)
        except Exception:
            r = []
        for x in r:
            if isinstance(x, str):
                s = x.strip()
            else:
                s = _nm_txt(x)
            if s:
                return s
    return ''


class Spider(Spider):

    def init(self, extend=""):
        self.host = 'https://vip.wwgz.cn:5200'
        self.headers = {
            'User-Agent': _UA,
            'Referer': self.host + '/',
            'Accept': 'text/html,application/xhtml+xml',
            'Accept-Language': 'zh-CN,zh;q=0.9',
        }
        self.filters = self._build_filters()
        self._playCache = {}

    # ------------------------------------------------------------ 基础
    def getName(self):
        return '农民影视'

    def isVideoFormat(self, url):
        return False

    def manualVideoCheck(self):
        return False

    def destroy(self):
        try:
            self._playCache.clear()
        except Exception:
            pass

    def _get(self, url, retry=1):
        last = None
        for i in range(retry + 1):
            try:
                r = _net.get(url, headers=self.headers, timeout=12)
                r.encoding = r.apparent_encoding or 'utf-8'
                return r.text
            except Exception as e:
                last = e
                time.sleep(0.4)
        raise last if last else Exception('fetch failed')

    # ------------------------------------------------------------ 筛选表
    @staticmethod
    def _grp(key, name, pairs):
        return {
            'key': key,
            'name': name,
            'value': [{'n': '全部', 'v': ''}] + [{'n': n, 'v': v} for n, v in pairs],
        }

    def _build_filters(self):
        try:
            y0 = datetime.datetime.now().year
        except Exception:
            y0 = 2026
        years = [(str(y), str(y)) for y in range(y0, 2009, -1)]
        areas = [(a, a) for a in _NM_AREAS]
        sorts = list(_NM_SORTS)

        def base():
            return [self._grp('year', '年份', years),
                    self._grp('area', '地区', areas),
                    self._grp('by', '排序', sorts)]

        f = {}
        for tid in ('1', '2', '3', '4', '26'):      # 12 已于 2026-10-24 从分类里移除
            f[tid] = list(base())
        # 电影 / 电视剧 追加子类型(插到最前, 与站内顺序一致)
        for tid, subs in _NM_CATE_SUB.items():
            if tid in f:
                f[tid] = [self._grp('cateId', '类型', subs)] + f[tid]
        return f

    @staticmethod
    def _norm_extend(extend):
        if isinstance(extend, str) and extend:
            try:
                import json
                extend = json.loads(extend)
            except Exception:
                extend = {}
        if not isinstance(extend, dict):
            return {}
        out = {}
        for k, v in extend.items():
            s = '' if v is None else str(v).strip()
            if s and s.lower() not in ('all', '0', 'null', 'undefined'):
                out[str(k)] = s
        return out

    # ------------------------------------------------------------ 列表解析
    def _norm_pic(self, pic):
        """封面归一：补成绝对地址；失效图床入口同路径镜像到 img.lzipic.com。

        ★ 2026-10-23 实测（串行逐个验证，不要用并发——并发会触发图床 CDN 防护，
          把可用域误判成全死，金牌APP 那次就栽在这）：
          lzipic 系是同一套存储的两个可用入口 img.lzipic.com / img.liangzipic.com
          （同路径返回字节数完全一致，各 13/13 成功），而 iimg.lzipic.com /
          mg.lzipic.com / pic.lzipic.com **DNS 直接解析不出来**（gaierror，与站点
          是否可达无关）→ 这三域下的图全黑。实测首页+分类+搜索里 iimg 占 38%，
          就是「部分图标显示不出来」的主因。同路径换到 img.lzipic.com 后 100% 可出图。
        """
        if not pic:
            return ''
        pic = pic.strip()
        if pic.startswith('//'):
            pic = 'https:' + pic
        elif pic.startswith('/'):
            pic = self.host.rstrip('/') + pic
        # 死掉的图床入口 -> 同路径镜像到实测可用的主入口
        if _NM_PIC_DEAD_RE.search(pic):
            pic = _NM_PIC_DEAD_RE.sub(PIC_HOST_MAIN, pic)
        return pic

    def _parse_items(self, doc, limit=0):
        videos = []
        seen = set()
        # 首页顶部有轮播(swiper)条目, 它们没有 sBottom/covericon 备注且会抢先占位,
        # 导致去重后留下的全是"无备注"版本 -> 优先取正文列表区 globalPicList 的节点
        nodes = doc.xpath("//div[contains(@class,'globalPicList')]"
                          "//li//a[contains(@href,'vod-detail-id-')]")
        if not nodes:
            nodes = doc.xpath("//a[contains(@href,'vod-detail-id-')]")
        for a in nodes:
            href = a.get('href') or ''
            m = _NM_DETAIL_RE.search(href)
            if not m:
                continue
            vid = m.group(1)
            if vid in seen:
                continue
            seen.add(vid)
            anc = a.xpath('ancestor::li[1]')
            root = anc[0] if anc else a

            name = (a.get('title') or '').strip()
            if not name:
                name = _nm_first(root, [".//*[contains(@class,'sTit')]"])
            if not name:
                name = (root.xpath('.//img/@alt') or [''])[0].strip()

            pic = ''
            for attr in ('data-src', 'data-echo', 'src'):
                try:
                    v = root.xpath('.//img/@' + attr)
                except Exception:
                    v = []
                if v and v[0].strip():
                    pic = v[0].strip()
                    break
            pic = self._norm_pic(pic)

            # 农民版这里是 sBottom 原样取, 会带上评分的 "0.0" 尾巴 -> 过滤纯数字片段
            rm = ''
            sb = root.xpath(".//*[contains(@class,'sBottom')]")
            if sb:
                parts = [t.strip() for t in sb[0].xpath('.//text()') if t.strip()]
                parts = [p for p in parts if not re.match(r'^[\d.]+$', p)]
                if parts:
                    rm = parts[0]
            if not rm:
                rm = _nm_first(root, [".//*[contains(@class,'covericon')]",
                                      ".//*[contains(@class,'sStyle')]"])
            rm = rm.replace('状态:', '').replace('状态：', '').strip()

            videos.append({'vod_id': vid,
                           'vod_name': name,
                           'vod_pic': pic,
                           'vod_remarks': rm})
            if limit and len(videos) >= limit:
                break
        return videos

    @staticmethod
    def _pagecount(doc, page):
        txt = ''
        try:
            txt = re.sub(r'\s+', '', ''.join(
                doc.xpath("//div[contains(@class,'page')]//text()")))
        except Exception:
            pass
        m = _NM_PAGE_RE.search(txt)
        if m:
            try:
                return max(1, int(m.group(1)))
            except Exception:
                pass
        return page

    # ------------------------------------------------------------ 首页
    def homeContent(self, filter):
        result = {}
        result['class'] = [dict(c) for c in _NM_CLASSES]
        result['filters'] = self.filters if filter else {}
        result['list'] = []
        try:
            doc = etree.HTML(self._get(self.host))
            result['list'] = self._parse_items(doc)
        except Exception:
            pass
        return result

    def homeVideoContent(self):
        return self.homeContent(True).get('list') or []

    # ------------------------------------------------------------ 分类
    def categoryContent(self, tid, pg, filter, extend):
        result = {'list': [], 'page': 1, 'pagecount': 1, 'limit': 30, 'total': 0}
        try:
            page = int(pg)
        except Exception:
            page = 1
        if page < 1:
            page = 1
        result['page'] = page
        try:
            try:
                from urllib.parse import quote
            except Exception:
                from urllib import quote
            ext = self._norm_extend(extend)
            cate = ext.get('cateId') or str(tid)
            by = ext.get('by') or ''
            year = ext.get('year') or ''
            area = ext.get('area') or ''
            url = ('%s/vod-list-id-%s-pg-%d-order--by-%s-class-0-year-%s-letter--area-%s-lang-.html'
                   % (self.host, cate, page, by, year, quote(area.encode('utf-8'))))

            doc = etree.HTML(self._get(url))
            videos = self._parse_items(doc)
            pc = self._pagecount(doc, page)
            if not videos:
                # 空页: 回退一页, 避免 TV 上白屏
                pc = max(1, page - 1) if page > 1 else 1
            result['list'] = videos
            result['pagecount'] = pc
            result['limit'] = len(videos) or 30
            result['total'] = pc * 30
        except Exception:
            result['pagecount'] = max(1, page - 1) if page > 1 else 1
        return result

    # ------------------------------------------------------------ 详情
    def detailContent(self, ids):
        result = {'list': []}
        try:
            sid = str(ids[0])
            m = _NM_DETAIL_RE.search(sid)
            vid = m.group(1) if m else sid.strip('/').split('/')[-1].split('.')[0]
            url = '%s/vod-detail-id-%s.html' % (self.host, vid)
            doc = etree.HTML(self._get(url))

            name = _nm_first(doc, ["//*[@class='title']"])
            if not name:
                t = doc.xpath('//title/text()')
                if t:
                    mm = re.search(r'《(.+?)》', t[0])
                    name = mm.group(1) if mm else t[0].split('-')[0]

            # 元信息: 状态/主演/导演/更新日期/年代/地区
            meta = {}
            for it in doc.xpath("//*[contains(@class,'desc_item')]"):
                t = re.sub(r'\s+', '', _nm_txt(it))
                if ':' in t:
                    k, v = t.split(':', 1)
                elif '：' in t:
                    k, v = t.split('：', 1)
                else:
                    continue
                meta[k.strip()] = v.strip()

            pic = ''
            try:
                v = doc.xpath("//section[contains(@class,'page-hd')]//img/@src")
                if not v:
                    v = doc.xpath('//img/@src')
                if v:
                    pic = v[0].strip()
            except Exception:
                pass
            if pic.startswith('//'):
                pic = 'https:' + pic
            elif pic and pic.startswith('/'):
                pic = self.host + pic
            pic = self._norm_pic(pic)

            content = _nm_first(doc, ["//*[contains(@class,'detail-con')]"])
            content = re.sub(r'^.*?简\s*介[：:]\s*', '', content).strip()

            # ---- 播放线路: #leftTabBox
            # 注意(农民版的坑): 线路名必须只取 .hd 下的 li; 用 tab_box('ul li') 会把
            # numList 里的「第N集」也当成一条线路 -> 1 条线路被拆成 20 条, 播放错位
            froms, urls = [], []
            box = doc.xpath("//*[@id='leftTabBox']")
            if box:
                box = box[0]
                names = [re.sub(r'\s+', '', _nm_txt(x))
                         for x in box.xpath(".//div[contains(@class,'hd')]//li")]
                names = [n for n in names if n]
                blocks = box.xpath(".//div[contains(@class,'bd')]//div[contains(@class,'numList')]")
                if not blocks:
                    blocks = box.xpath(".//div[contains(@class,'bd')]/*")
                for i, blk in enumerate(blocks):
                    eps = []
                    for a in blk.xpath('.//a[@href]'):
                        pm = _NM_PLAY_RE.search(a.get('href') or '')
                        if not pm:
                            continue
                        eps.append('%s$%s-%s-%s' % (
                            re.sub(r'\s+', '', _nm_txt(a)) or ('第%d集' % (len(eps) + 1)),
                            pm.group(1), pm.group(2), pm.group(3)))
                    if not eps:
                        continue
                    eps.reverse()          # 页面是倒序(06..01), 反转为正序
                    froms.append(names[i] if i < len(names) else ('线路%d' % (i + 1)))
                    urls.append('#'.join(eps))

            vod = {
                'vod_id': vid,
                'vod_name': name,
                'vod_pic': pic,
                'type_name': _nm_first(doc, ["//*[@class='type-title']"]),
                'vod_year': meta.get('年代', ''),
                'vod_area': meta.get('地区', ''),
                'vod_remarks': meta.get('状态', ''),
                'vod_actor': meta.get('主演', ''),
                'vod_director': meta.get('导演', ''),
                'vod_content': content,
                'vod_play_from': '$$$'.join(froms),
                'vod_play_url': '$$$'.join(urls),
            }
            result['list'] = [vod]
        except Exception:
            result['list'] = []
        return result

    # ------------------------------------------------------------ 搜索
    def searchContent(self, key, quick, pg="1"):
        result = {'list': [], 'page': 1, 'pagecount': 1, 'limit': 20, 'total': 0}
        try:
            page = int(pg)
        except Exception:
            page = 1
        result['page'] = max(1, page)
        try:
            try:
                from urllib.parse import quote
            except Exception:
                from urllib import quote
            url = '%s/index.php?m=vod-search&wd=%s' % (self.host, quote(key.encode('utf-8')))
            html = self._get(url, retry=1)
            doc = etree.HTML(html)
            videos = self._parse_items(doc)
            if not videos and len(html) < 3000:
                # 站点偶发返回极简页(限流/风控), 重试一次
                time.sleep(0.6)
                doc = etree.HTML(self._get(url, retry=1))
                videos = self._parse_items(doc)
            result['list'] = videos
            result['limit'] = len(videos) or 20
            result['total'] = len(videos)
        except Exception:
            pass
        return result

    # ------------------------------------------------------------ 播放
    def playerContent(self, flag, id, vipFlags):
        # 部分壳(OK影视/FongMi)会把整个选集条目 "名称$token" 直接传给 playerContent
        # (播放内核兼容性测试实测), 不剥集名前缀会解析失败; 仅当 "$" 前是纯集名时才剥,
        # 防止误伤 token 内部合法含 $ 的 URL(前缀含 /:?&= 等 URL 特征则不剥)。
        _ep_raw = str(id or '')
        if '$' in _ep_raw:
            _ep_h, _ep_t = _ep_raw.rsplit('$', 1)
            if _ep_h and len(_ep_h) <= 40 and not any(_c in _ep_h for _c in '/:?&='):
                id = _ep_t
        result = {'parse': 0, 'url': '', 'header': self.headers}
        s = str(id).strip()
        vid = src = num = ''
        try:
            m = re.search(r'(\d+)[-_@]+(\d+)[-_@]+(\d+)', s)
            if not m:
                raise Exception('bad id ' + s)
            vid, src, num = m.group(1), int(m.group(2)), int(m.group(3))

            cache = getattr(self, '_playCache', None)
            if cache is None:
                cache = self._playCache = {}
            mac = cache.get(vid)
            if mac is None:
                # mac_url 与 src/num 无关, 同一 vid 只抓一次即可拿到全部线路全部集数
                html = self._get('%s/vod-play-id-%s-src-1-num-1.html' % (self.host, vid))
                mm = _NM_MAC_RE.search(html)
                if not mm:
                    raise Exception('mac_url not found')
                mac = mm.group(1)
                cache[vid] = mac
                if len(cache) > 60:
                    cache.clear()

            lines = [x for x in mac.split('$$$') if x.strip()]
            if not lines:
                raise Exception('empty mac_url')
            line = lines[src - 1] if 0 < src <= len(lines) else lines[0]
            eps = [x for x in line.split('#') if x.strip()]
            ep = eps[num - 1] if 0 < num <= len(eps) else (eps[0] if eps else '')
            if not ep:
                raise Exception('episode not found')
            i = ep.find('http')
            if i < 0:
                raise Exception('no url in ' + ep[:40])
            result['url'] = ep[i:].strip()
            result['parse'] = 0
            return result
        except Exception:
            # 兜底: 农民版是丢裸 id(壳拿到的是 "35651-1-1", 没有任何意义),
            # 这里还原成完整播放页让壳去嗅探
            if vid:
                result['url'] = '%s/vod-play-id-%s-src-%s-num-%s.html' % (
                    self.host, vid, src or 1, num or 1)
            else:
                result['url'] = s
            result['parse'] = 1
            return result

    def localProxy(self, param):
        return None

    def liveContent(self, url):
        return None

# ============================================================================
# [自动补丁] 播放线路按实测分辨率/码率排序：3840 > 1920 > 1280 > 1080 > ...
#   （保留自农民影视版。该站实测存在「线路①/线路②」双线路, 补丁有意义;
#     只有 1 条线路时 _lq_sort 直接返回(n<2), 不产生额外探测开销。）
#   1. master m3u8 -> 读 RESOLUTION / BANDWIDTH（最准）
#   2. 媒体列表 m3u8 -> 首片体积 / 时长 估算码率（加密分片同样有效）
#   3. 以上都拿不到 -> 按线路名关键词兜底（4K/蓝光/1080P/720P...）
#   探测并发执行、单条 4s 超时、整体 3.5s 封顶、结果内存缓存；任何异常自动回退原顺序。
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
