# -*- coding: utf-8 -*-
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

# 懂片帝 - TVBox / 追剧影视 通用 Python 爬虫
# 站点：https://dongpian23.com（canonical: dongpiandi.ai，#200 从 dongpian17 迁移）
# 接口：/v1/* REST API（HMAC-SHA256 请求签名，换行分隔）
# tab：全部(AI找剧)/最近更新/电视剧/电影/动漫/综艺/短剧；筛选按 bootstrap.catalog_ui 落地
import sys
import json
import time
import hmac
import hashlib
import os
import requests
import threading

# ↓↓↓ TVBox Python 插件必需：base 包在上一级目录，这一行不能删 ↓↓↓
sys.path.append('..')

try:
    from base.spider import Spider as BaseSpider
except Exception:
    BaseSpider = None

requests.packages.urllib3.disable_warnings()

if BaseSpider is None:
    class BaseSpider(object):
        def __init__(self):
            self.extend = ''

        def init(self, extend=""):
            pass

        def getName(self):
            return ""

        def isVideoFormat(self, url):
            return False

        def manualVideoCheck(self):
            return False

        def destroy(self):
            pass

        def localProxy(self, param):
            return None

        def fetch(self, url, params=None, headers=None, cookies=None,
                  timeout=15, verify=False, encoding="utf-8", **kwargs):
            resp = _net.get(url, params=params, headers=headers,
                                cookies=cookies, timeout=timeout,
                                verify=verify, **kwargs)
            resp.encoding = encoding
            return resp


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


class Spider(BaseSpider):

    # 请求签名密钥（硬编码于前端 movie-card-runtime，HMAC-SHA256，消息为 方法\n路径+查询\n时间戳\n随机数）
    SIGN_KEY = "8b9a908a05eac640e1ee06f52acaa741bfe4ba9e004eeffdbeb635e532e06666"

    def PL_SKIP_PROBE(self, flag, token):
        """不参与 _playlines 详情页线路探测。
        本源每调一次 playerContent = resolve + resolve-line 两次签名请求；9 条线路并发探测
        同一 token 会让服务端「公开播放标识」互相顶掉（invalid_public_playback_id）并在几秒内
        叠出 429（retry_after_ms 可到 1 小时）。用户点哪条线路，播放时再解析哪条。"""
        return True

    # tab = bootstrap.catalog_ui.channels（对齐站点，#200）
    # 站点 7 个频道：AI找剧(recommend)/最近更新(updates)/电视剧/电影/动漫/综艺/短剧。
    # TVBox 侧用 all 承载「AI找剧」推荐流，updates 单列「最近更新」，其余按 kind。
    KINDS = [
        ("all", "全部"),
        ("updates", "最近更新"),
        ("series", "电视剧"),
        ("movie", "电影"),
        ("anime", "动漫"),
        ("variety", "综艺"),
        ("short_drama", "短剧"),
    ]

    # 筛选清单原样取自 /v1/runtime/bootstrap -> catalog_ui.catalogs（2026-12-15）
    # 各 kind 的「全部」项统一用 v=''（TVBox 硬约定）
    _AREA = [("大陆", "大陆"), ("香港", "香港"), ("台湾", "台湾"), ("日本", "日本"),
             ("韩国", "韩国"), ("欧美", "欧美"), ("英国", "英国"), ("泰国", "泰国"), ("其它", "其它")]
    _LANG = [("国语", "国语"), ("粤语", "粤语"), ("英语", "英语"), ("韩语", "韩语"),
             ("日语", "日语"), ("西班牙语", "西班牙语"), ("法语", "法语"), ("德语", "德语"),
             ("意大利语", "意大利语"), ("泰国语", "泰国语"), ("其它", "其它")]
    _YEAR = [("今年", "今年"), ("去年", "去年"), ("更早", "更早"),
             ("90年代", "90年代"), ("80年代", "80年代"), ("1980年以前", "1980年以前")]
    _SORT = [("最新", "updated_desc"), ("最热", "heat_desc")]
    _STATUS = [("全集", "全集"), ("连载中", "连载中")]
    _ORIENT = [("横屏", "横屏"), ("竖屏", "竖屏")]
    _GENRE = {
        "movie": [("喜剧", "喜剧"), ("爱情", "爱情"), ("动作", "动作"), ("犯罪", "犯罪"),
                  ("科幻", "科幻"), ("奇幻", "奇幻"), ("冒险", "冒险"), ("灾难", "灾难"),
                  ("恐怖", "恐怖"), ("惊悚", "惊悚"), ("剧情", "剧情"), ("战争", "战争"),
                  ("歌舞", "歌舞"), ("经典", "经典"), ("悬疑", "悬疑"), ("动画", "动画"),
                  ("同性", "同性"), ("网络电影", "网络电影")],
        "series": [("偶像", "偶像"), ("爱情", "爱情"), ("言情", "言情"), ("古装", "古装"),
                   ("历史", "历史"), ("玄幻", "玄幻"), ("谍战", "谍战"), ("历险", "历险"),
                   ("都市", "都市"), ("科幻", "科幻"), ("军旅", "军旅"), ("喜剧", "喜剧"),
                   ("武侠", "武侠"), ("江湖", "江湖"), ("罪案", "罪案"), ("青春", "青春"),
                   ("家庭", "家庭"), ("战争", "战争"), ("悬疑", "悬疑"), ("穿越", "穿越"),
                   ("宫廷", "宫廷"), ("神话", "神话"), ("商战", "商战"), ("警匪", "警匪"),
                   ("动作", "动作"), ("惊悚", "惊悚"), ("剧情", "剧情"), ("同性", "同性"), ("奇幻", "奇幻")],
        "anime": [("热血", "热血"), ("格斗", "格斗"), ("机战", "机战"), ("少女", "少女"),
                  ("竞技", "竞技"), ("科幻", "科幻"), ("魔幻", "魔幻"), ("爆笑", "爆笑"),
                  ("推理", "推理"), ("冒险", "冒险"), ("恋爱", "恋爱"), ("校园", "校园"),
                  ("治愈", "治愈"), ("泡面", "泡面"), ("穿越", "穿越"), ("灵异", "灵异"),
                  ("耽美", "耽美"), ("剧场版", "剧场版"), ("其它", "其它")],
        "variety": [("真人秀", "真人秀"), ("选秀", "选秀"), ("网综", "网综"), ("脱口秀", "脱口秀"),
                    ("搞笑", "搞笑"), ("竞技", "竞技"), ("情感", "情感"), ("访谈", "访谈"),
                    ("演唱会", "演唱会"), ("晚会", "晚会"), ("其它", "其它")],
        "short_drama": [("真人剧", "真人剧"), ("漫剧", "comic"), ("偶像", "偶像"), ("爱情", "爱情"),
                        ("言情", "言情"), ("古装", "古装"), ("历史", "历史"), ("玄幻", "玄幻"),
                        ("谍战", "谍战"), ("都市", "都市"), ("历险", "历险"), ("科幻", "科幻"),
                        ("军旅", "军旅"), ("喜剧", "喜剧"), ("武侠", "武侠"), ("江湖", "江湖"),
                        ("罪案", "罪案"), ("青春", "青春"), ("家庭", "家庭"), ("战争", "战争"),
                        ("悬疑", "悬疑"), ("穿越", "穿越"), ("宫廷", "宫廷"), ("神话", "神话"),
                        ("商战", "商战"), ("警匪", "警匪"), ("动作", "动作"), ("惊悚", "惊悚"),
                        ("剧情", "剧情"), ("同性", "同性")],
    }

    def __init__(self):
        try:
            super().__init__()
        except Exception:
            pass
        self.host = "https://dongpian23.com"
        self.name = "懂片帝"
        self.ua = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/151.0.0.0 Safari/537.36"
        self.session = requests.Session()
        self.account = ""
        self.password = ""
        self.cookie_str = ""
        self._logged_in = False
        self._login_lock = threading.Lock()
        self._login_block_until = 0
        # 播放解析：同一集 token 的 _resolve_play 串行化（并发 resolve 会让服务端
        # 公开播放标识互相顶掉 → invalid_public_playback_id），429 后短冷却
        self._tok_locks = {}
        self._tok_locks_guard = threading.Lock()
        self._resolve_block_until = 0
        self._last_resolve_code = ""
        self._last_resolve_err = ""
        self._lines_cache = {}
        self._lines_cache_ts = {}   # token -> 最近一次 GET resolve 的时间（45s 内复用线路/票据，省 3s 起播）
        self._play_good = {}     # token -> 本次解析是否命中「指定的线路」且拿到 url（降级结果不进 _pc 缓存）

    def init(self, extend=""):
        try:
            super().init(extend)
        except Exception:
            pass
        try:
            if not extend:
                extend = getattr(self, 'extend', '')
            if isinstance(extend, str):
                try:
                    ext = json.loads(extend) if extend.strip() else {}
                except Exception:
                    ext = {}
            elif isinstance(extend, dict):
                ext = extend
            else:
                ext = {}
            self.host = ext.get("host", self.host).rstrip("/")
            self.name = ext.get("name", self.name)
            self.ua = ext.get("ua", self.ua)
            # 账号配置：官方线路需登录播放，支持 account/password 或直接给 cookie
            self.account = ext.get("account", self.account)
            self.password = ext.get("password", self.password)
            self.cookie_str = ext.get("cookie", self.cookie_str)
            # 本地加速代理开关（ext 传 accel=0 关闭，回落直链）；只对 wikjdd.cn 线路生效
            self.accel = str(ext.get("accel", "1")).strip().lower() not in ("0", "false", "no", "off")
            if self.cookie_str:
                self._apply_cookie(self.cookie_str)
                self._logged_in = True
            print("懂片帝 init: host={}, name={}".format(self.host, self.name))
        except Exception as e:
            print("懂片帝 init error: {}".format(e))
        # 播放结果缓存 + 集序链预取(秒切); _playcache 缺失时自动降级为原行为
        self._pc = PlayCache(ttl=300, maxsize=120) if PlayCache else None
        self._seq = SeqPrefetch(self._pc, max_inflight=2) if (SeqPrefetch and self._pc) else None

    # ================= 登录会话 =================

    def _apply_cookie(self, cookie_str):
        try:
            for kv in cookie_str.split(";"):
                kv = kv.strip()
                if "=" in kv:
                    k, v = kv.split("=", 1)
                    self.session.cookies.set(k.strip(), v.strip())
        except Exception as e:
            print("懂片帝 apply cookie error: {}".format(e))

    def _login(self):
        """账号密码登录，成功后会话cookie保存在 session 中"""
        if not self.account or not self.password:
            return False
        try:
            path = "/v1/users/password/login"
            headers = self._headers("POST", path, "")
            headers["Content-Type"] = "application/json"
            resp = self.session.post(self.host + path, headers=headers,
                                     json={"account": self.account, "password": self.password},
                                     timeout=15, verify=False)
            data = json.loads(resp.text)
            if resp.status_code == 200 and not data.get("error"):
                self._logged_in = True
                print("懂片帝 login ok: {}".format(self.account))
                return True
            print("懂片帝 login fail: {}".format(resp.text[:200]))
        except Exception as e:
            print("懂片帝 login error: {}".format(e))
        return False

    def _anonymous_login(self):
        """注册匿名(游客)会话：POST /v1/users/anonymous，服务端种 ai_movie_session cookie。
        官方线路按游客账号配额计费，有游客会话即可免登录播放。"""
        try:
            import uuid
            path = "/v1/users/anonymous"
            headers = self._headers("POST", path, "")
            headers["Content-Type"] = "application/json"
            anon_id = "web_{}".format(uuid.uuid4())
            resp = self.session.post(self.host + path, headers=headers,
                                     json={"anonymous_id": anon_id},
                                     timeout=15, verify=False)
            if resp.status_code in (200, 201):
                self._logged_in = True
                self._login_block_until = 0
                print("懂片帝 anonymous session ok: {}".format(anon_id))
                return True
            # 429 限流（retry_after_ms 可能长达 1 小时）：记冷却时间，期间别再打登录口
            if resp.status_code == 429:
                wait = 60
                try:
                    j = resp.json()
                    ra = (j.get("error") or {}).get("retry_after_ms") or j.get("retry_after_ms")
                    if ra:
                        wait = max(30, min(3600, int(ra) // 1000))
                except Exception:
                    pass
                self._login_block_until = time.time() + wait
            print("懂片帝 anonymous fail: {} {}".format(resp.status_code, resp.text[:200]))
        except Exception as e:
            print("懂片帝 anonymous error: {}".format(e))
        return False

    def _ensure_login(self):
        if self._logged_in:
            return True
        if time.time() < getattr(self, "_login_block_until", 0):
            return False
        # 并发去重：详情页 _seq 预取多集会在多个线程同时走到这里，
        # 原实现无锁 → 同屏并发建 4 个匿名会话并触发站点 429。加锁+双检只建一个。
        with self._login_lock:
            if self._logged_in:
                return True
            if time.time() < getattr(self, "_login_block_until", 0):
                return False
            # 优先账号密码登录（配额更高），否则注册匿名游客会话
            if self.account and self.password:
                return self._login()
            return self._anonymous_login()

    # ================= 签名请求 =================

    def _headers(self, method, path, search):
        ts = str(int(time.time() * 1000))
        nonce = os.urandom(16).hex()
        msg = "{}\n{}{}\n{}\n{}".format(method, path, search, ts, nonce)
        sign = hmac.new(self.SIGN_KEY.encode(), msg.encode(), hashlib.sha256).hexdigest()
        return {
            "User-Agent": self.ua,
            "Accept": "application/json",
            "x-ai-movie-client-name": "movie-search-frontend",
            "x-ai-movie-client-version": "1.0.0",
            "x-ai-movie-build-version": "dongpiandi-v2026.12.14.3-episode-fullscreen-fb7a7813c5dd-web",
            "x-ai-movie-protocol-version": "2026-07-05.library-v2.playback-v1",
            "x-ai-movie-timestamp": ts,
            "x-ai-movie-nonce": nonce,
            "x-ai-movie-signature": sign,
        }

    def _note_rate_limit(self, err):
        """接口 429 记短冷却，冷却期内不反复重试（避免把限流打成更久）。"""
        wait = 30
        try:
            ms = err.get("retry_after_ms") or 0
            if ms:
                wait = int(ms) // 1000
        except Exception:
            pass
        wait = max(5, min(300, wait))
        self._resolve_block_until = max(getattr(self, "_resolve_block_until", 0),
                                       time.time() + wait)

    def _get(self, path, search=""):
        try:
            resp = self.session.get(self.host + path + search,
                                    headers=self._headers("GET", path, search),
                                    timeout=15, verify=False)
            d = json.loads(resp.text)
            if isinstance(d, dict) and isinstance(d.get("error"), dict) \
                    and d["error"].get("statusCode") == 429:
                self._note_rate_limit(d["error"])
            return d
        except Exception as e:
            print("懂片帝 _get error {}: {}".format(path, e))
            return {}

    def _get_retry(self, path, search, tries=3):
        """#200：站点对高频请求会临时熔断（200 但 cards/source_statuses 全部 failed）。
        空结果时退避重试，避免筛选/首页误判成空页。"""
        last = {}
        for i in range(tries):
            d = self._get(path, search)
            last = d
            cards = d.get("cards") if isinstance(d, dict) else None
            if cards:
                return d
            # 判定是否熔断：source_statuses 全 failed
            statuses = d.get("source_statuses") or []
            if statuses and all(s.get("status") == "ok" for s in statuses):
                return d  # 服务端确认真的空（不是熔断）
            if i < tries - 1:
                time.sleep(1.5 * (i + 1))  # 熔断退避 1.5s/3s，压站过快时自愈
        return last

    def _post(self, path, search, body):
        try:
            headers = self._headers("POST", path, search)
            headers["Content-Type"] = "application/json"
            resp = self.session.post(self.host + path + search, headers=headers,
                                     json=body, timeout=15, verify=False)
            try:
                d = json.loads(resp.text)
            except Exception:
                print("懂片帝 _post 非JSON {}: status={} body={}".format(
                    path, resp.status_code, resp.text[:120]))
                return {}
            if isinstance(d, dict) and isinstance(d.get("error"), dict) \
                    and d["error"].get("statusCode") == 429:
                self._note_rate_limit(d["error"])
            return d
        except Exception as e:
            print("懂片帝 _post error {}: {}".format(path, e))
            return {}

    def _resolve_line(self, ticket, retried=False):
        """resolve-line 二次解析，遇登录要求时自动登录重试一次"""
        d2 = self._post("/v1/playback/resolve-line", "?view=compact", {"ticket": ticket})
        if d2.get("code") == "playback_user_session_required" and not retried:
            if self._ensure_login():
                d2 = self._post("/v1/playback/resolve-line", "?view=compact", {"ticket": ticket})
        line = d2.get("line", {}) or {}
        self._last_resolve_code = str(d2.get("code") or "")
        _err = d2.get("error") if isinstance(d2.get("error"), dict) else {}
        self._last_resolve_err = str(_err.get("code") or "")
        if not line.get("url"):
            print("懂片帝 resolve-line 无url: code={} err={} msg={}".format(
                d2.get("code"), str(d2.get("error") or "")[:140], str(d2.get("message") or "")[:80]))
        return line

    # ================= TVBox 接口 =================

    def _fvals(self, pairs):
        """把 (标签,值) 列表转成 TVBox 筛选项；「全部」用空值 v=''。"""
        vals = [{"n": "全部", "v": ""}]
        for n, v in pairs:
            vals.append({"n": n, "v": v})
        return vals

    def homeContent(self, filter):
        classes = []
        for tid, tname in self.KINDS:
            classes.append({"type_id": tid, "type_name": tname})

        filters = {}
        if filter:
            for tid, _ in self.KINDS:
                rows = []
                if tid in ("all", "updates"):
                    # 聚合频道：只给排序，避免跨 kind 的分类筛选产生空结果
                    rows.append({"key": "sort", "name": "排序", "value": self._fvals(self._SORT)})
                elif tid in self._GENRE:
                    rows.append({"key": "genre", "name": "分类", "value": self._fvals(self._GENRE[tid])})
                    rows.append({"key": "area", "name": "地区", "value": self._fvals(self._AREA)})
                    rows.append({"key": "language", "name": "语言", "value": self._fvals(self._LANG)})
                    rows.append({"key": "year", "name": "年份", "value": self._fvals(self._YEAR)})
                    if tid == "short_drama":
                        rows.append({"key": "status", "name": "状态", "value": self._fvals(self._STATUS)})
                        rows.append({"key": "orientation", "name": "形式", "value": self._fvals(self._ORIENT)})
                    rows.append({"key": "sort", "name": "排序", "value": self._fvals(self._SORT)})
                filters[tid] = rows
        return {"class": classes, "filters": filters}

    def homeVideoContent(self):
        # 首页推荐：大家都在看（日榜快照）
        data = self._get_retry("/v1/feed/home", "?scope=public&mode=preview&sections=3&cards=12")
        videos = []
        for sec in data.get("sections", []):
            if sec.get("id") == "feed_sec_everyone_watching" or sec.get("type") == "trend":
                for card in sec.get("cards", []):
                    videos.append(self._parse_card(card))
                break
        if not videos:
            for sec in data.get("sections", []):
                for card in sec.get("cards", []):
                    videos.append(self._parse_card(card))
                if videos:
                    break
        return {"list": videos}

    def categoryContent(self, tid, pg, filter, extend):
        # #200：站点筛选值全部走 catalog 查询参数，弃用已失效的 sort=trending&window=day
        from urllib.parse import urlencode
        params = {"intent": "latest_catalog", "page": pg, "limit": 20}
        if tid and tid not in ("all", "updates"):
            params["kind"] = tid
        # 默认排序：最近更新用 updated_desc，其余用 heat 最热
        params["sort"] = "updated_desc" if tid == "updates" else "heat_desc"
        # 站点筛选参数：genre/area/language/year/sort/status/orientation
        if extend:
            for k in ("genre", "area", "language", "year", "sort", "status", "orientation"):
                v = extend.get(k)
                if v:  # 「全部」传空串，跳过
                    params[k] = v

        search = "?" + urlencode(params)
        data = self._get_retry("/v1/browse/catalog", search)

        videos = []
        for card in data.get("cards", []):
            videos.append(self._parse_card(card))

        pagination = data.get("pagination", {}) or {}
        has_more = bool(pagination.get("has_more"))
        try:
            page = int(pg)
        except Exception:
            page = 1
        pagecount = page + 1 if has_more else page

        return {
            "page": page,
            "pagecount": pagecount,
            "limit": 20,
            "total": pagecount * 20,
            "list": videos,
        }

    def detailContent(self, ids):
        vid = ids[0] if isinstance(ids, list) else ids
        data = self._get("/v1/catalog/" + vid)
        card = data.get("card", data) if isinstance(data, dict) else {}

        episodes = card.get("episodes") or []
        # 详情内嵌剧集不全时，走剧集分页接口补齐
        episode_count = card.get("episode_count") or len(episodes)
        if episode_count > len(episodes):
            episodes = self._fetch_all_episodes(vid, episodes)

        play_urls = []
        for ep in episodes:
            title = ep.get("title") or ep.get("display_name") or "第{}集".format(ep.get("number", ""))
            token = ep.get("token", "")
            if token:
                play_urls.append("{}${}".format(title, token))

        vod = self._parse_card(card)
        vod["vod_id"] = vid

        # 用第1集 token 拉取线路列表，把官方线路写到播放来源，可切换播放
        lines = []
        if episodes:
            first_token = episodes[0].get("token", "")
            if first_token:
                rdata = self._get("/v1/playback/resolve/" + first_token, "?view=compact")
                lines = rdata.get("line_options", []) or []
        # 只保留官方线路，屏蔽普通资源站线路
        lines = [ln for ln in lines if self._is_official_line(ln)]
        # 4K线路排到最前面（稳定排序，其余保持接口返回顺序）
        lines.sort(key=lambda ln: 0 if "4K" in (ln.get("label") or "").upper() else 1)

        if lines and play_urls:
            froms = []
            urls_per_line = []
            used_names = {}
            for ln in lines:
                line_id = ln.get("id", "")
                if not line_id:
                    continue
                label = ln.get("label") or ln.get("play_from") or ln.get("provider_id") or "线路"
                label = self._short_line_name(label)
                # 同名线路去重（加序号）
                if label in used_names:
                    used_names[label] += 1
                    label = "{}{}".format(label, used_names[label])
                else:
                    used_names[label] = 1
                froms.append(label)
                eps_urls = []
                for pu in play_urls:
                    title, token = pu.split("$", 1)
                    eps_urls.append("{}${}@@{}".format(title, token, line_id))
                urls_per_line.append("#".join(eps_urls))
            if froms:
                vod["vod_play_from"] = "$$$".join(froms)
                vod["vod_play_url"] = "$$$".join(urls_per_line)
            else:
                vod["vod_play_from"] = self.name
                vod["vod_play_url"] = "#".join(play_urls)
        else:
            vod["vod_play_from"] = self.name
            vod["vod_play_url"] = "#".join(play_urls)
        if self._seq is not None:
            # 只登记集序链（供播放后预取下一集），详情页不再按线路并发预取：
            # 同一集 token 并发 resolve 会让服务端公开播放标识互相顶掉
            # （手机实测 invalid_public_playback_id），并叠出大量 resolve-line 触发 429。
            for _ln, _uu in zip(str(vod.get("vod_play_from") or "").split("$$$"),
                                str(vod.get("vod_play_url") or "").split("$$$")):
                _chain = [x.split('$', 1)[1] if '$' in x else x for x in _uu.split('#') if x]
                if _chain:
                    self._seq.add_chain(_ln, _chain)
        return {"list": [vod]}

    def searchContent(self, key, quick=False, pg=1):
        try:
            from urllib.parse import quote
            q = quote(key)
        except Exception:
            q = key
        # #200：显式给 intent=catalog_search（站点据此选搜索数据源），并抗熔断重试
        data = self._get_retry("/v1/browse/catalog",
                               "?q={}&page={}&limit=20&intent=catalog_search".format(q, pg))
        videos = []
        for card in data.get("cards", []):
            videos.append(self._parse_card(card))
        return {"list": videos}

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
                return _hit
        _res = self._resolve_play(flag, id, vipFlags)
        _good = True
        try:
            _tok = _rid.split("@@", 1)[0]
            with self._tok_locks_guard:
                _good = bool(self._play_good.pop(_tok, True))
        except Exception:
            pass
        # 只有请求的线路真解析成功才缓存：429/失效时降级回退到别的线路的地址不缓存，
        # 免得之后整段时间一直回放兜底地址、不再重试目标线路
        if self._pc is not None and _good and isinstance(_res, dict) and _res.get('url') \
                and int(_res.get('parse', 0) or 0) == 0:
            self._pc.put(_pk, _res)
        return _res

    def _resolve_play(self, flag, id, vipFlags=None):
        token = str(id or "").split("@@", 1)[0]
        lk = None
        try:
            with self._tok_locks_guard:
                lk = self._tok_locks.get(token)
                if lk is None:
                    if len(self._tok_locks) > 64:
                        self._tok_locks.clear()
                    lk = threading.Lock()
                    self._tok_locks[token] = lk
        except Exception:
            lk = None
        if lk is None:
            return self._resolve_play_inner(flag, id, vipFlags)
        with lk:
            return self._resolve_play_inner(flag, id, vipFlags)

    def _resolve_play_inner(self, flag, id, vipFlags=None):
        token = id
        line_id = ""
        # 详情页写入的格式：token@@线路ID（用于切换播放来源）
        if "@@" in id:
            token, line_id = id.split("@@", 1)

        blocked = time.time() < getattr(self, "_resolve_block_until", 0)
        lines = []
        if blocked:
            # 429 冷却期内不再打接口：用该集上次拿到的线路列表直接走直链兜底
            lines = list(self._lines_cache.get(token) or [])
        else:
            _cached = self._lines_cache.get(token)
            try:
                _age = time.time() - float((self._lines_cache_ts or {}).get(token) or 0)
            except Exception:
                _age = 1e9
            if _cached and _age < 45:
                # 同 token 45s 内刚 resolve 过（详情页自动起播/切换线路）：直接复用线路与票据，
                # 省一次 GET resolve（手机实测 2.5~3.5s，壳 18s 无起播自动换线，起播越快越稳）；
                # 票据失效时下面的 invalid_public_playback_id/internal_error 分支会重拉一次新的
                lines = list(_cached)
            else:
                data = self._get("/v1/playback/resolve/" + token, "?view=compact")
                lines = data.get("line_options", []) or []
                if lines:
                    try:
                        if len(self._lines_cache) > 32:
                            self._lines_cache.clear()
                            self._lines_cache_ts.clear()
                        self._lines_cache[token] = list(lines)
                        self._lines_cache_ts[token] = time.time()
                    except Exception:
                        pass
            blocked = time.time() < getattr(self, "_resolve_block_until", 0)

        play_url = ""
        url_kind = ""

        # 指定线路：按 line_id（或 flag 匹配 label）精确选中
        target = None
        if line_id:
            for ln in lines:
                if ln.get("id") == line_id:
                    target = ln
                    break
        if target is None and flag and flag != self.name:
            for ln in lines:
                if (ln.get("label") or "") == flag or (ln.get("play_from") or "") == flag \
                        or self._short_line_name(ln.get("label") or "") == flag:
                    target = ln
                    break

        want_line = bool(line_id) or bool(flag and flag != self.name)
        from_target = False
        if target is not None:
            raw_u = str(target.get("url") or "")
            if raw_u.startswith("resolve://"):
                if not blocked:
                    ticket = raw_u[len("resolve://"):]
                    line = self._resolve_line(ticket)
                    # 公开播放标识被并发/上次请求顶掉（invalid_public_playback_id）或上游 500（internal_error）：
                    # 重拉一次 resolve 换新票据再试一次
                    if not line.get("url") and (self._last_resolve_code == "invalid_public_playback_id"
                                                or self._last_resolve_err == "internal_error") \
                            and time.time() >= getattr(self, "_resolve_block_until", 0):
                        data2 = self._get("/v1/playback/resolve/" + token, "?view=compact")
                        lines2 = data2.get("line_options", []) or []
                        tgt2 = None
                        for ln in lines2:
                            if ln.get("id") == target.get("id"):
                                tgt2 = ln
                                break
                        t2 = str((tgt2 or {}).get("url") or "")
                        if t2.startswith("resolve://") and t2[len("resolve://"):] != ticket:
                            line = self._resolve_line(t2[len("resolve://"):])
                    if line.get("url") and _media_ok(line.get("url"), line.get("url_kind")):
                        play_url = line["url"]
                        url_kind = line.get("url_kind", "")
                        from_target = True
            elif raw_u.startswith("http") and _media_ok(raw_u, target.get("url_kind")):
                # 直链（免解析）：直接播，绝不把直链当 resolve 票据去调 resolve-line
                # （[4K官方C 之外的] 抢先版/正式版 line_options 里官方线给的就是 https 直链，
                #   误当票据提交会返回 invalid_public_playback_id 并白耗限流配额）
                play_url = raw_u
                url_kind = target.get("url_kind") or "m3u8"
                from_target = True

        # 回退候选：官方线路优先，全部失败才轮到普通线路（保证能播）
        official_lines = [ln for ln in lines if self._is_official_line(ln)]
        fallback_lines = official_lines + [ln for ln in lines if ln not in official_lines]

        # 未指定线路或指定线路失败：最多再试 2 条候选（防 429 风暴），限流即停
        if not play_url and not blocked and time.time() >= getattr(self, "_resolve_block_until", 0):
            candidates = [ln for ln in fallback_lines if ln.get("selected")] or fallback_lines
            tried = 0
            for ln in candidates:
                if time.time() < getattr(self, "_resolve_block_until", 0):
                    break
                if ln is target:
                    continue
                raw_u = str(ln.get("url") or "")
                if raw_u.startswith("http"):
                    if _media_ok(raw_u, ln.get("url_kind")):
                        play_url = raw_u
                        url_kind = ln.get("url_kind") or "m3u8"
                        break
                    continue
                if not raw_u.startswith("resolve://"):
                    continue
                tried += 1
                line = self._resolve_line(raw_u[len("resolve://"):])
                if line.get("url") and _media_ok(line.get("url"), line.get("url_kind")):
                    play_url = line["url"]
                    url_kind = line.get("url_kind", "")
                    break
                if tried >= 2:
                    break

        # 最后兜底：免解析的 m3u8 直链线路（普通线路，按返回顺序）
        if not play_url:
            for ln in fallback_lines:
                raw_u = str(ln.get("url") or "")
                if ln.get("url_kind") == "m3u8" and not ln.get("resolve_required") \
                        and _media_ok(raw_u, "m3u8"):
                    play_url = raw_u
                    url_kind = "m3u8"
                    break

        # 4K官方C 等 wikjdd.cn 线路单连接被限速 → 套本地并行加速代理（失败/关闭自动回落直链）
        # 直链 m3u8 路径无 .m3u8 后缀（专享4K-Y / 1080P-专享U）→ 本地中转清单，让播放器按 HLS 解析
        if play_url and getattr(self, "accel", True):
            try:
                play_url = _px_wrap_url(play_url, url_kind)
            except Exception:
                pass

        try:
            with self._tok_locks_guard:
                if len(self._play_good) > 64:
                    self._play_good.clear()
                self._play_good[token] = bool(play_url) and (from_target or not want_line)
        except Exception:
            pass

        return {
            "parse": 0,
            "playUrl": "",
            "url": play_url,
            "header": {"User-Agent": self.ua},
        }

    # ↓↓↓ TVBox 框架 base.spider 抽象方法必须实现，缺失会导致实例化失败 ↓↓↓
    def getName(self):
        return self.name

    def localProxy(self, param):
        pass

    def isVideoFormat(self, url):
        pass

    def manualVideoCheck(self):
        pass

    def destroy(self):
        pass

    # ================= 工具方法 =================

    def _short_line_name(self, label):
        """线路显示名简化：'1080P-官方Z · 普通话' -> '官方Z'；
        含4K的保留4K前缀以区分（'4K海外-官方C' -> '4K官方C'）；其他原样返回"""
        if "官方" in label:
            base = label.split("·")[0].strip()
            for seg in reversed(base.split("-")):
                if "官方" in seg:
                    name = seg.strip()
                    if "4K" in base.upper() and not name.upper().startswith("4K"):
                        name = "4K" + name
                    return name
        return label

    def _is_official_line(self, ln):
        """官方线路：label含"官方"，或 provider_id 为 official-*/bytevod-*"""
        label = ln.get("label") or ""
        provider = (ln.get("provider_id") or "").lower()
        if "官方" in label:
            return True
        if provider.startswith("official") or provider.startswith("bytevod"):
            return True
        return False

    def _fetch_all_episodes(self, vid, inline_eps):
        episodes = list(inline_eps)
        try:
            offset = len(episodes)
            while True:
                data = self._get("/v1/catalog/{}/episodes".format(vid),
                                 "?limit=48&offset={}".format(offset))
                eps = data.get("episodes", []) or []
                if not eps:
                    break
                episodes.extend(eps)
                page_info = data.get("episode_pagination", {}) or {}
                if not page_info.get("has_more"):
                    break
                offset += len(eps)
        except Exception as e:
            print("懂片帝 fetch episodes error: {}".format(e))
        return episodes

    def _parse_card(self, card):
        remarks = card.get("remarks", "") or ""
        heat = card.get("heat_value")
        return {
            "vod_id": str(card.get("id", "")),
            "vod_name": card.get("title", "") or card.get("normalized_title", ""),
            "vod_pic": card.get("poster_url", "") or card.get("backdrop_url", ""),
            "vod_remarks": remarks,
            "vod_year": str(card.get("year", "") or ""),
            "vod_area": card.get("area", "") or "",
            "vod_director": "、".join(card.get("directors", []) or []),
            "vod_actor": "、".join(card.get("actors", []) or []),
            "vod_content": card.get("content", "") or card.get("description", "") or card.get("blurb", ""),
        }


# ============================================================================
# 本地加速代理：分片 Range 分块并行 + 流式回传（2026-12-15，#201）
# ----------------------------------------------------------------------------
# 症状：4K官方C（lf1.wikjdd.cn 清单 + p3.wikjdd.cn 伪 PNG 分片）单连接仅 70~250KB/s，
#       而片源码率 ~515KB/s（4.12GB/143min）→ 播放器缓冲只减不增，频繁卡顿。
# 实测：p3 分片支持 Range（206），同一片拆 3 块并行 2.87MB/13.7s；
#       多连接可叠加（单连接限速，不是本机/单 IP 问题）。
# 实测（手机 WiFi）：p3 单连接 ~50~80KB/s 且波动大；单分片 8 路并发 300~450KB/s，
#       仍与高码率分片(~450KB/s)持平 → 边下边播时缓冲不增，频繁 basePause。
# 做法：
#  1) 分片 [start,end] 切成 96KB 小块（首块 64KB 起播更快）、10 路滑动窗口并行 Range 拉取，
#     按序流式回传（小块避免 384KB 整块被慢连接拖住 = 队头阻塞）；
#  2) 播放器是「一片下完再要下一片」的串行请求：代理在播放位置之后后台预取 2 片
#     （6 路并发，落 LRU 缓存），播放器请求到已预取片时直接内存命中 → 建立多片缓冲；
#  3) 线程本地 Session 复用 TCP+TLS；清单也小块并行拉。
# 开关：ext 里 accel=0 关闭；端口起不来/任何异常自动回落直链。
# ============================================================================
from collections import OrderedDict
from concurrent.futures import ThreadPoolExecutor
from urllib.parse import urljoin
from urllib.request import Request as _PxRequest, urlopen as _px_urlopen
import base64 as _px_b64
import re as _px_re
import ssl as _px_ssl
import socketserver as _px_ss
from http.server import BaseHTTPRequestHandler as _PxBHR

_PX_SSL = _px_ssl._create_unverified_context()
_PX_TLS = threading.local()
_PX_PORT = 0
_PX_LOCK = threading.Lock()
_PX_CHUNK = 96 * 1024           # 当前分片每块 96KB（小块抗单连接慢/抖动，不拖队头）
_PX_FIRST = 64 * 1024           # 首块更小：首字节等待砍半（160KB 实测 1.5~4.4s）
_PX_CONC = 10                   # 当前分片并行连接数
_PX_POOL = None
_PX_WORKERS = 56                # 全局并发上限（当前片 10 + 预取 3 片×9 + 清单分段余量）
_PX_PF_CONC = 9                 # 后台预取分片的并行连接数（C9 实测 6 路拉 4.85MB 用 18.87s=257KB/s < 码率）
_PX_PF_CHUNK = 96 * 1024        # 后台预取每块大小（缩短单请求队头，慢块不拖整片）
_PX_PF_AHEAD = 3                # 后台预取紧跟播放位置之后 3 片（并行 3 片各自 9 路，建多片缓冲）
_PX_SEQ = {}                    # 清单 url -> [(分片 url, 起始偏移, 长度), ...]
_PX_SEQ_LOCK = threading.Lock()
_PX_SEG = OrderedDict()         # (url, start, end) -> bytes（已完成分片 LRU）
_PX_SEG_SIZE = [0]
_PX_SEG_LOCK = threading.Lock()
_PX_SEG_MAX = 6                 # 最多缓存 6 片（当前片 + 预取 3 片 + 余量）
_PX_SEG_BYTES = 44 * 1024 * 1024
_PX_PF = {}                     # 清单 url -> {"last": 播放位置, "next": 下一个待预取索引, "run": bool}
_PX_PF_LOCK = threading.Lock()
_PX_INFLIGHT = {}               # (url, start, end) -> Event（后台预取进行中，前台同片请求等它）
_PX_INFLIGHT_LOCK = threading.Lock()
_PX_PL_CACHE = {}               # 清单 url -> (时间, 原始文本)：60s 内重试/回切秒回，不重复拉 827KB
_PX_PL_TTL = 60
_PX_CACHE_LIMIT = 20 * 1024 * 1024   # 单分片超过 20MB 不落缓存（仍流式回传）
_PX_CT = "application/vnd.apple.mpegurl"
_PX_HOSTS = ("wikjdd.cn",)      # 只对这些 CDN 的线路启用
_PX_UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
          "(KHTML, like Gecko) Chrome/151.0.0.0 Safari/537.36")
_PX_LOGN = [0]


def _px_log(msg):
    """代理诊断日志（只打前若干条，避免刷屏；logcat 里 tag=python.stdout）。"""
    try:
        print("懂片帝 px: " + str(msg))
    except Exception:
        pass


def _px_should_log():
    if _PX_LOGN[0] < 40:
        _PX_LOGN[0] += 1
        return True
    return False


def _px_pool():
    global _PX_POOL
    if _PX_POOL is None:
        _PX_POOL = ThreadPoolExecutor(max_workers=_PX_WORKERS)
    return _PX_POOL


def _px_b64e(s):
    return _px_b64.urlsafe_b64encode(str(s).encode("utf-8")).decode("ascii").rstrip("=")


def _px_b64d(s):
    s = str(s)
    return _px_b64.urlsafe_b64decode((s + "=" * (-len(s) % 4)).encode("ascii")).decode("utf-8")


def _px_cache_get(k):
    with _PX_SEG_LOCK:
        d = _PX_SEG.get(k)
        if d is not None:
            _PX_SEG.move_to_end(k)
        return d


def _px_cache_put(k, data):
    with _PX_SEG_LOCK:
        old = _PX_SEG.pop(k, None)
        if old is not None:
            _PX_SEG_SIZE[0] -= len(old)
        _PX_SEG[k] = data
        _PX_SEG_SIZE[0] += len(data)
        while _PX_SEG and (len(_PX_SEG) > _PX_SEG_MAX or _PX_SEG_SIZE[0] > _PX_SEG_BYTES):
            _k, _v = _PX_SEG.popitem(last=False)
            _PX_SEG_SIZE[0] -= len(_v)


def _px_fetch_seg(u, off, ln, cancel=None):
    """后台预取整片：按 _PX_PF_CHUNK 切块、_PX_PF_CONC 路滑动窗口并行 Range 拉回，按序拼好。
    cancel 置位 → 立刻停手返回 None（预取失败不影响播放，播到该片时照常流式取）。"""
    if ln <= 0 or ln > _PX_CACHE_LIMIT:
        return None
    if cancel is None:
        cancel = threading.Event()
    end = off + ln - 1
    from collections import deque
    pending = deque()
    out = bytearray()
    cur = [off]

    def _fill():
        while len(pending) < _PX_PF_CONC and cur[0] <= end and not cancel.is_set():
            s = cur[0]
            e = min(end, s + _PX_PF_CHUNK - 1)
            pending.append((s, e, _px_pool().submit(_px_get_chunk, u, s, e, cancel)))
            cur[0] = e + 1

    _fill()
    try:
        while pending:
            if cancel.is_set():
                return None
            s, e, fut = pending.popleft()
            try:
                d = fut.result()
            except Exception:
                cancel.set()
                pending.clear()
                return None
            if not d or len(d) != e - s + 1:
                cancel.set()
                pending.clear()
                return None
            out.extend(d)
            _fill()
        if cancel.is_set():
            return None
        return bytes(out) if len(out) == ln else None
    except Exception:
        cancel.set()
        return None


def _px_pf_kick(pl, idx):
    """第 idx 片已交付（流式或缓存命中）后调用：后台并行预取 [idx+1, idx+AHEAD] 片。
    预取只在「当前片已下发完」后才开始，避免和正在看的那片抢带宽（手机实测抢带宽会让起播超时换线）。"""
    if not pl or idx < 0:
        return
    try:
        with _PX_PF_LOCK:
            st = _PX_PF.get(pl)
            if st is None:
                if len(_PX_PF) > 16:
                    _PX_PF.clear()
                st = {"last": idx, "next": idx + 1, "run": False, "stop": None, "gen": 0, "jobs": 0}
                _PX_PF[pl] = st
            if idx > st["last"]:
                st["last"] = idx
            if st["next"] < idx + 1:
                st["next"] = idx + 1
            if st.get("run") and st.get("stop") is not None and not st["stop"].is_set():
                return
            st["gen"] = int(st.get("gen") or 0) + 1
            gen = st["gen"]
            ev = threading.Event()
            st["stop"] = ev
            st["jobs"] = 0
            st["run"] = True
        t = threading.Thread(target=_px_pf_loop, args=(pl, gen, ev))
        t.daemon = True
        t.start()
    except Exception:
        pass


def _px_pf_abort(pl):
    """播放器转向别的分片/断开时停掉后台预取（释放带宽给当前片；下次 kick 从 last+1 重试未取到的片）。"""
    if not pl:
        return
    try:
        with _PX_PF_LOCK:
            st = _PX_PF.get(pl)
            if st is None or not st.get("run"):
                return
            ev = st.get("stop")
            if ev is not None:
                ev.set()
            st["next"] = max(0, int(st.get("last") or 0) + 1)
            st["run"] = False
    except Exception:
        pass


def _px_pf_job(pl, gen, stop, idx, u, off, ln):
    """预取单片的线程：拉完整片落缓存（与其它片的预取并行）。"""
    try:
        if cancel_ok(stop):
            return
        key = (u, off, off + ln - 1)
        if _px_cache_get(key) is not None:
            return
        with _PX_INFLIGHT_LOCK:
            if key in _PX_INFLIGHT:
                return
            ev = threading.Event()
            _PX_INFLIGHT[key] = ev
        t0 = time.time()
        ok = False
        data = None
        try:
            data = _px_fetch_seg(u, off, ln, stop)
            if data is not None and len(data) == ln and not stop.is_set():
                _px_cache_put(key, data)
                ok = True
        except Exception:
            ok = False
        finally:
            with _PX_INFLIGHT_LOCK:
                _PX_INFLIGHT.pop(key, None)
            ev.set()
        if _px_should_log():
            _px_log("prefetch seg%d %.2fs bytes=%d/%d ok=%s" % (
                idx, time.time() - t0, len(data) if ok and data else 0, ln, ok))
    finally:
        try:
            with _PX_PF_LOCK:
                st = _PX_PF.get(pl)
                if st is not None and st.get("gen") == gen:
                    st["jobs"] = max(0, int(st.get("jobs") or 0) - 1)
        except Exception:
            pass


def cancel_ok(stop):
    return stop is not None and stop.is_set()


def _px_pf_loop(pl, gen, stop):
    """预取调度：在播放位置之后 AHEAD 片窗口内，最多 _PX_PF_AHEAD 片同时预取（每片 9 路）。
    这样 CDN 总吞吐 ≈ 27 路并发；C9 实测 3 片×6 路时 4.85MB 大片仍要 18.87s(257KB/s) 拖出 8s 停顿。"""
    try:
        while True:
            spawn = []
            with _PX_PF_LOCK:
                st = _PX_PF.get(pl)
                if st is None or st.get("gen") != gen or stop.is_set():
                    return
                with _PX_SEQ_LOCK:
                    seq = list(_PX_SEQ.get(pl) or [])
                lim = min(len(seq), int(st["last"]) + _PX_PF_AHEAD + 1)
                nxt = st["next"]
                running = int(st.get("jobs") or 0)
                while nxt < lim and running + len(spawn) < _PX_PF_AHEAD:
                    spawn.append(nxt)
                    nxt += 1
                if spawn:
                    st["next"] = nxt
                    st["jobs"] = running + len(spawn)
                if not spawn and running == 0:
                    if nxt >= lim:
                        st["run"] = False
                        return
            for i in spawn:
                if cancel_ok(stop):
                    break
                try:
                    u, off, ln = seq[i]
                except Exception:
                    continue
                if ln <= 0 or ln > _PX_CACHE_LIMIT:
                    with _PX_PF_LOCK:
                        st2 = _PX_PF.get(pl)
                        if st2 is not None and st2.get("gen") == gen:
                            st2["jobs"] = max(0, int(st2.get("jobs") or 0) - 1)
                    continue
                t = threading.Thread(target=_px_pf_job, args=(pl, gen, stop, i, u, off, ln))
                t.daemon = True
                t.start()
            time.sleep(0.12)
    except Exception:
        pass


def _px_session():
    """线程本地 requests.Session：分块/分片之间复用 TCP+TLS 连接。"""
    sess = getattr(_PX_TLS, "sess", None)
    if sess is None:
        sess = requests.Session()
        try:
            ad = requests.adapters.HTTPAdapter(pool_connections=4, pool_maxsize=8,
                                               max_retries=0)
            sess.mount("http://", ad)
            sess.mount("https://", ad)
        except Exception:
            pass
        _PX_TLS.sess = sess
    return sess


def _px_get_text_slow(url):
    last = None
    for _ in range(3):
        try:
            r = _px_urlopen(_PxRequest(url, headers={"User-Agent": _PX_UA}),
                            timeout=20, context=_PX_SSL)
            try:
                return r.read().decode("utf-8", "ignore")
            finally:
                try:
                    r.close()
                except Exception:
                    pass
        except Exception as e:
            last = e
            time.sleep(0.25)
    raise last if last is not None else Exception("playlist fetch failed")


def _px_get_text(url):
    """清单获取：优先单连接 gzip 全文（lf1 实测原文 323KB→压缩 81KB，2.1~2.3s，
    比 26 路分段并行 5.8~9.4s 稳得多）；不支持/失败再退回 32KB 分段并行 Range。"""
    try:
        r = _px_session().get(url, headers={"User-Agent": _PX_UA,
                                            "Accept-Encoding": "gzip, deflate"},
                              timeout=(6, 10), verify=False)
        try:
            if r.status_code == 200 and r.content and len(r.content) > 100:
                t0 = r.content.decode("utf-8", "ignore")
                if t0.lstrip().startswith("#EXTM3U"):
                    return t0
        finally:
            try:
                r.close()
            except Exception:
                pass
    except Exception:
        pass
    try:
        r = _px_session().get(url, headers={"User-Agent": _PX_UA,
                                            "Range": "bytes=0-32767"},
                              timeout=(6, 15), verify=False)
        try:
            st = r.status_code
            head = r.content
            cr = r.headers.get("Content-Range") or ""
        finally:
            try:
                r.close()
            except Exception:
                pass
        if st == 200:
            return head.decode("utf-8", "ignore")
        total = 0
        if st == 206 and "/" in cr:
            try:
                total = int(cr.rsplit("/", 1)[1])
            except Exception:
                total = 0
        if st == 206 and total > len(head):
            cancel = threading.Event()
            parts = [head]
            futs = []
            s = len(head)
            while s < total:
                e = min(total - 1, s + 32767)
                futs.append((s, e, _px_pool().submit(_px_get_chunk, url, s, e, cancel)))
                s = e + 1
            for a, b, f in futs:
                d = f.result()
                if not d or len(d) != b - a + 1:
                    raise Exception("playlist chunk short")
                parts.append(d)
            return b"".join(parts).decode("utf-8", "ignore")
        return head.decode("utf-8", "ignore")
    except Exception:
        return _px_get_text_slow(url)


def _px_fetch_full(url):
    last = None
    for _ in range(3):
        try:
            r = _px_urlopen(_PxRequest(url, headers={"User-Agent": _PX_UA}),
                            timeout=25, context=_PX_SSL)
            try:
                return r.read()
            finally:
                try:
                    r.close()
                except Exception:
                    pass
        except Exception as e:
            last = e
            time.sleep(0.25)
    return None


def _px_get_chunk(url, s, e, cancel):
    """用一条 Range 请求取 [s, e] 字节，3 次重试；cancel 用于播放器断开后尽快停手。
    线程本地 requests.Session：分块/分片之间复用 TCP+TLS（单连接 60~80KB/s，
    每次重新握手会白丢 0.5~1s，必须复用）。"""
    need = e - s + 1
    last = None
    for _ in range(3):
        if cancel.is_set():
            raise Exception("cancelled")
        try:
            r = _px_session().get(url, headers={"User-Agent": _PX_UA,
                                                "Range": "bytes=%d-%d" % (s, e)},
                                  stream=True, timeout=(6, 25), verify=False)
            try:
                st = r.status_code
                buf = bytearray()
                for b in r.iter_content(65536):
                    if cancel.is_set():
                        raise Exception("cancelled")
                    if b:
                        buf.extend(b)
                        if st == 200 and len(buf) > e:
                            break        # 上游忽略 Range 时不必读完整文件
            finally:
                try:
                    r.close()
                except Exception:
                    pass
            if st == 206 and len(buf) == need:
                return bytes(buf)
            if st == 200 and len(buf) > e:
                return bytes(buf[s:e + 1])
            last = Exception("chunk short: %d!=%d" % (len(buf), need))
        except Exception as ex:
            last = ex
        time.sleep(0.25)
    raise last if last is not None else Exception("chunk fetch failed")


def _px_range_of(hdr, total):
    """解析播放器 Range 头 → (start, end, is_partial)，越界自动夹紧。"""
    hdr = str(hdr or "").strip()
    if total <= 0:
        return 0, 0, False
    if hdr.lower().startswith("bytes="):
        v = hdr[6:].split(",")[0].strip()
        try:
            if "-" in v:
                a, b = v.split("-", 1)
                if a == "":
                    n = int(b)
                    a = max(0, total - n)
                    b = total - 1
                else:
                    a = int(a)
                    b = int(b) if b != "" else total - 1
                a = max(0, min(a, total - 1))
                b = max(a, min(b, total - 1))
                return a, b, True
        except Exception:
            pass
    return 0, total - 1, False


def _px_url(u, pl="", idx=-1):
    port = _px_start()
    if not port:
        return u
    path = "/a.m3u8" if idx < 0 else "/s"
    q = "u=" + _px_b64e(u)
    if pl:
        q += "&p=" + _px_b64e(pl) + "&i=" + str(max(0, idx))
    return "http://127.0.0.1:%d%s?%s" % (port, path, q)


def _px_rewrite(txt, base, pl):
    """改写 m3u8 里的分片/URI 为本地代理地址；记录每片 (url, 起始偏移, 长度) 供 /s 流式取片。
    #EXT-X-BYTERANGE 原样保留（播放器仍按它发 Range 请求）。"""
    out = []
    metas = []
    br = None
    last_end = 0
    for line in txt.replace("\r\n", "\n").split("\n"):
        st = line.strip()
        if not st:
            out.append("")
            continue
        if st.startswith("#"):
            if st.startswith("#EXT-X-BYTERANGE:"):
                v = st.split(":", 1)[1].strip()
                try:
                    if "@" in v:
                        ln, off = v.split("@", 1)
                        br = (int(ln), int(off))
                    else:
                        br = (int(v), last_end)
                except Exception:
                    br = None
            elif 'URI="' in st:
                try:
                    st = _px_re.sub(r'URI="([^"]+)"', lambda m: 'URI="%s"' % _px_url(
                        urljoin(base, m.group(1)), pl, -1), st)
                except Exception:
                    pass
            out.append(st)
            continue
        try:
            u = urljoin(base, st)
            i = len(metas)
            if br:
                off, ln = br[1], br[0]
                last_end = off + ln
                metas.append((u, off, ln))
            else:
                metas.append((u, 0, 0))
            br = None
            out.append(_px_url(u, pl, i))
        except Exception:
            out.append(st)
    with _PX_SEQ_LOCK:
        _PX_SEQ[pl] = metas
    return "\n".join(out), metas


def _px_handler():
    class _H(_PxBHR):
        protocol_version = "HTTP/1.1"

        def log_message(self, *a):
            pass

        def do_GET(self):
            self._do(False)

        def do_HEAD(self):
            self._do(True)

        def _begin(self, status, ctype, length, extra=None):
            try:
                self.send_response(status)
                self.send_header("Content-Type", ctype)
                self.send_header("Content-Length", str(length))
                self.send_header("Accept-Ranges", "bytes")
                self.send_header("Access-Control-Allow-Origin", "*")
                self.send_header("Connection", "close")
                for k, v in (extra or []):
                    self.send_header(k, v)
                self.end_headers()
            except Exception:
                pass

        def _do(self, head_only):
            from urllib.parse import urlparse, parse_qs
            self.close_connection = True
            try:
                pr = urlparse(self.path)
                q = parse_qs(pr.query)
                if not q.get("u"):
                    body = b"dongpiandi accel proxy"
                    self._begin(200, "text/plain", len(body))
                    if not head_only:
                        self.wfile.write(body)
                    return
                u = _px_b64d(q["u"][0])
                if pr.path.startswith("/d.m3u8"):
                    # 直链清单中转：只补绝对地址 + 发 HLS 类型（解决 URL 路径无 .m3u8 后缀被当普通文件的问题）
                    _t0 = time.time()
                    txt = ""
                    _hitpl = _PX_PL_CACHE.get(u)
                    if _hitpl and time.time() - _hitpl[0] < _PX_PL_TTL:
                        txt = _hitpl[1]
                    if not txt:
                        try:
                            txt = _px_get_text(u)
                        except Exception:
                            txt = ""
                        if txt.lstrip().startswith("#EXTM3U"):
                            if len(_PX_PL_CACHE) > 8:
                                _PX_PL_CACHE.clear()
                            _PX_PL_CACHE[u] = (time.time(), txt)
                    if txt.lstrip().startswith("#EXTM3U"):
                        body = _px_relay_playlist(txt, u).encode("utf-8")
                        ctype = _PX_CT
                    else:
                        body = txt.encode("utf-8")
                        ctype = "text/plain; charset=utf-8"
                    self._begin(200, ctype, len(body))
                    if not head_only:
                        self.wfile.write(body)
                    if _px_should_log():
                        _px_log("relay %.2fs bytes=%d" % (time.time() - _t0, len(body)))
                    return
                if pr.path.startswith("/a.m3u8"):
                    _t0 = time.time()
                    txt = ""
                    _hitpl = _PX_PL_CACHE.get(u)
                    if _hitpl and time.time() - _hitpl[0] < _PX_PL_TTL:
                        txt = _hitpl[1]
                    if not txt:
                        txt = _px_get_text(u)
                        if txt.lstrip().startswith("#EXTM3U"):
                            if len(_PX_PL_CACHE) > 8:
                                _PX_PL_CACHE.clear()
                            _PX_PL_CACHE[u] = (time.time(), txt)
                    if txt.lstrip().startswith("#EXTM3U"):
                        new_txt, _m = _px_rewrite(txt, u, u)
                        body = new_txt.encode("utf-8")
                        ctype = _PX_CT
                    else:
                        body = txt.encode("utf-8")
                        ctype = "text/plain; charset=utf-8"
                    self._begin(200, ctype, len(body))
                    if not head_only:
                        self.wfile.write(body)
                    if _px_should_log():
                        _px_log("playlist %.2fs bytes=%d segs=%d" % (
                            time.time() - _t0, len(body), len(_PX_SEQ.get(u) or [])))
                    return
                pl = _px_b64d(q["p"][0]) if q.get("p") else ""
                idx = int(q["i"][0]) if q.get("i") else -1
                meta = None
                if pl and idx >= 0:
                    with _PX_SEQ_LOCK:
                        seq = list(_PX_SEQ.get(pl) or [])
                    if idx < len(seq):
                        meta = seq[idx]
                self._serve_seg(u, meta, head_only, idx, pl)
            except Exception as e:
                if _px_should_log():
                    _px_log("err %s" % str(e)[:120])
                try:
                    body = ("proxy error: %s" % e).encode("utf-8")
                    self._begin(502, "text/plain", len(body))
                    if not head_only:
                        self.wfile.write(body)
                except Exception:
                    pass

        def _serve_seg(self, u, meta, head_only, idx=-1, pl=""):
            _t0 = time.time()
            _rng = self.headers.get("Range") or ""
            if meta and meta[2] > 0:
                off, ln = meta[1], meta[2]
                total = off + ln
            else:
                # 没有清单元信息（极少见）：整片拉回再切，保证可用
                full = _px_fetch_full(u)
                if not full:
                    raise Exception("upstream fetch failed")
                total = len(full)
                ra, rb, partial = _px_range_of(self.headers.get("Range"), total)
                part = full[ra:rb + 1]
                if partial:
                    self._begin(206, "video/mp2t", len(part),
                                [("Content-Range", "bytes %d-%d/%d" % (ra, rb, total))])
                else:
                    self._begin(200, "video/mp2t", len(part))
                if not head_only:
                    self.wfile.write(part)
                if _px_should_log():
                    _px_log("seg%d(no-meta) rng=%s %.2fs bytes=%d" % (
                        idx, _rng[:28], time.time() - _t0, len(part)))
                return

            ra, rb, partial = _px_range_of(self.headers.get("Range"), total)
            length = rb - ra + 1
            if head_only:
                if partial:
                    self._begin(206, "video/mp2t", length,
                                [("Content-Range", "bytes %d-%d/%d" % (ra, rb, total))])
                else:
                    self._begin(200, "video/mp2t", length)
                return

            key = (u, ra, rb)

            def _emit_cache(data, tag):
                if partial:
                    self._begin(206, "video/mp2t", len(data),
                                [("Content-Range", "bytes %d-%d/%d" % (ra, rb, total))])
                else:
                    self._begin(200, "video/mp2t", len(data))
                self.wfile.write(data)
                if _px_should_log():
                    _px_log("seg%d %s %.3fs bytes=%d" % (idx, tag, time.time() - _t0, len(data)))
                # 该片已交付：现在才起后面几片的预取（不抢当前片带宽）
                _px_pf_kick(pl, idx)

            # 1) 已完成缓存（预取或上次播过）：内存秒发，并续上下一片预取
            cached = _px_cache_get(key)
            if cached is not None:
                _emit_cache(cached, "cache-hit")
                return
            # 2) 后台正在预取同一片：等它（最多 25s），期间别中止它
            with _PX_INFLIGHT_LOCK:
                ev = _PX_INFLIGHT.get(key)
            if ev is not None:
                ev.wait(25.0)
                cached = _px_cache_get(key)
                if cached is not None:
                    _emit_cache(cached, "pf-hit")
                    return
            # 3) 直接流式取当前片：先停掉可能在拉后续片的预取，避免抢带宽
            _px_pf_abort(pl)

            cancel = threading.Event()
            # 首块到手再发响应头：失败时还能干净回 502 让播放器重试；首块取小一点
            first_e = min(rb, ra + _PX_FIRST - 1)
            first = _px_get_chunk(u, ra, first_e, cancel)
            _tf = time.time() - _t0
            if partial:
                self._begin(206, "video/mp2t", length,
                            [("Content-Range", "bytes %d-%d/%d" % (ra, rb, total))])
            else:
                self._begin(200, "video/mp2t", length)

            from collections import deque
            pending = deque()
            nxt = first_e + 1

            def _fill():
                nonlocal nxt
                while len(pending) < _PX_CONC and nxt <= rb:
                    e = min(rb, nxt + _PX_CHUNK - 1)
                    pending.append((nxt, e, _px_pool().submit(
                        _px_get_chunk, u, nxt, e, cancel)))
                    nxt = e + 1

            _fill()
            buf = bytearray(first) if length <= _PX_CACHE_LIMIT else None
            ok = True
            try:
                self.wfile.write(first)
                while pending:
                    s, e, fut = pending.popleft()
                    try:
                        data = fut.result()
                    except Exception:
                        ok = False
                        break
                    if not data or len(data) != e - s + 1:
                        ok = False
                        break
                    self.wfile.write(data)
                    if buf is not None:
                        buf.extend(data)
                    _fill()
            except Exception:
                ok = False
            finally:
                if not ok:
                    cancel.set()
            if ok and buf is not None and len(buf) == length:
                _px_cache_put(key, bytes(buf))
            if ok:
                # 只在整片下发完后才起后面预取。反例（2026-12-15 手机实测）：首块一发就预取
                # 会和当前片抢带宽，当前片 10.76s 只回了 256KB，壳 20s 超时把线路换走。
                _px_pf_kick(pl, idx)
            if _px_should_log():
                _px_log("seg%d rng=%s:%s dur=%.2fs first=%.2fs bytes=%d/%d ok=%s" % (
                    idx, ra, rb, time.time() - _t0, _tf, len(buf) if buf is not None else 0,
                    length, ok))

    return _H


def _px_start():
    global _PX_PORT
    if _PX_PORT:
        return _PX_PORT
    with _PX_LOCK:
        if _PX_PORT:
            return _PX_PORT
        try:
            srv = _px_ss.ThreadingTCPServer(("127.0.0.1", 0), _px_handler())
            srv.daemon_threads = True
            srv.allow_reuse_address = True
            _PX_PORT = srv.server_address[1]
            t = threading.Thread(target=srv.serve_forever)
            t.daemon = True
            t.start()
        except Exception:
            _PX_PORT = 0
    return _PX_PORT


def _px_relay_playlist(txt, base):
    """直连清单中转：只把相对分片地址补成绝对地址（分片仍由播放器直连源站，不绕代理）。"""
    out = []
    for line in txt.replace("\r\n", "\n").split("\n"):
        st = line.strip()
        if not st:
            out.append("")
            continue
        if st.startswith("#"):
            if 'URI="' in st:
                try:
                    st = _px_re.sub(r'URI="([^"]+)"', lambda m: 'URI="%s"' % urljoin(base, m.group(1)), st)
                except Exception:
                    pass
            out.append(st)
        else:
            try:
                out.append(urljoin(base, st))
            except Exception:
                out.append(st)
    return "\n".join(out)


def _px_relay_url(u):
    port = _px_start()
    if not port:
        return u
    return "http://127.0.0.1:%d/d.m3u8?u=%s" % (port, _px_b64e(u))


def _px_wrap_url(url, kind=""):
    """1) wikjdd.cn 的 m3u8 走 /a.m3u8 本地并行分块加速代理（/s 分片流式回传 + 预取）。
    2) 其它直链 m3u8 若路径不带 .m3u8 后缀（如 auth_key=xxx.m3u8 藏在 query）→ /d.m3u8 本地中转清单：
       播放器按 URL 后缀识别 HLS，无后缀会当普通文件解析（ExtractorException/3003），
       本代理只补绝对地址、分片仍直连源站（110.42 实测 2.6MB/s，不额外加跳）。"""
    try:
        if not url.startswith("http"):
            return url
        path = url.split("?", 1)[0].lower()
        host = url.split("://", 1)[1].split("/", 1)[0].lower()
        if any(h in host for h in _PX_HOSTS) and path.endswith(".m3u8"):
            return _px_url(url, "", -1)
        if not path.endswith(".m3u8"):
            k = str(kind or "").lower()
            if k.startswith("m3u8") or "m3u8" in url.lower():
                return _px_relay_url(url)
        return url
    except Exception:
        return url


_MEDIA_BAD_TOKENS = (".jpg", ".jpeg", ".png", ".webp", ".gif", ".bmp", ".svg", ".ico",
                     ".image", ".html", ".htm", ".txt", ".json")
_MEDIA_BAD_KINDS = ("image", "img", "jpg", "jpeg", "png", "webp", "poster", "cover", "pic", "photo", "thumb")


def _media_ok(url, kind=""):
    """真实播放地址校验：拒绝图片/封面/网页等伪装成线路的兜底地址。
    2026-12-15 手机实测：resolve-line 上游 500（internal_error）时，兜底线路返回 byteimg 的封面
    （...jpg~tplv-...-image.image），播放器把图片当视频拉流必黑屏；兜底只收真流地址。"""
    u = str(url or "").strip()
    if not u.lower().startswith(("http://", "https://")):
        return False
    path = u.split("?", 1)[0].split("#", 1)[0].lower()
    if any(t in path for t in _MEDIA_BAD_TOKENS):
        return False
    k = str(kind or "").lower()
    if any(t in k for t in _MEDIA_BAD_KINDS):
        return False
    return True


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


# 2026-12-15：本源全部线路都是 HEVC（专享4K-Y / 4K官方C 均为 stream_type 0x24），
# 换线保护找不到非 HEVC 线路；且 4K官方C 是伪 PNG 分片探不出 codec（按放行处理），
# 结果手机能硬解 HEVC 却把用户选中的「专享4K-Y」误切成「4K官方C」（手机 logcat 实证 msg）。
# 因此本源不安装 HEVC 换线保护。若将来出现 AVC 线路确需启用，再改回本函数调用。
# _hx_install_guard()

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
