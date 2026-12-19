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

'''
荐片磁力 (api.ztcgi.com) —— 由「荐片APP.py」与「荐片P2P.py」合成的单一本地源
==============================================================================
两个源指向同一套接口, 差别在于: 荐片APP.py 是从本地 js 源移植的,
荐片P2P.py 是按饭太硬 csp_JPJGuard 的 jar 解码结果实现的(更贴近官方行为)。

----------------------------------------------------------------------------
一、来源链路(荐片P2P 侧的解码过程, 保留备查)
----------------------------------------------------------------------------
  1. http://www.饭太硬.cc/tv (xn--sss604efuw.cc) **按 UA 分流**:
     - UA=okhttp   -> 返回 100x100 JPEG(20083B, md5 8cb9432e7093),
                      EOI(FF D9) 之后拼了一段 base64 -> 真配置 JSON
     - 浏览器 UA    -> 返回导航页 HTML(12486B)
     与 .net/tv 拿到的字节完全相同 -> 是同一份配置。
  2. 配置里 "荐片" = {"key":"荐片","api":"csp_JPJGuard","type":3,"timeout":10,
     "playerType":2,"changeable":0}, 无 ext。spider jar 是伪装成 .jpg 的 zip,
     解开只有壳 dex + ftyguard_v7/v8.so + ftyshinidie.guard(native 加固, 数据段加密
     且中央目录被砍) -> 静态解不开。
  3. 改从未加固的完整 catvod spider(本地 tvboxTW/本地【九月线路】/lmw.jar)里
     用自写 dex 解析器 dump 出 com/github/catvod/spider/JianPian 的常量,
     拿到原版行为: DNS TXT 动态域名 / Android webview UA / 短剧走 shortList /
     详情 vip_source_list_source 置前 / ftp_list+m3u8_list 是 P2P 通道 /
     搜索带 category_id=88&pageSize=20 / 播放按协议分流。

----------------------------------------------------------------------------
二、逐项对比与合成取舍(全部实测, 2026-10-23)
----------------------------------------------------------------------------
项              荐片APP.py                     荐片P2P.py                   合成取舍
域名            写死 api.ztcgi.com              DNS TXT 动态解析+兜底         取 P2P(TXT+兜底+探活)
UA              Windows Chrome UA              Android webview UA(原版)     取 P2P
分类            7 个(同)                       7 个(同), 有静态兜底表        取 P2P(多一层兜底)
筛选分类        挂 6 个 tid(排除 88/99)         挂 5 个(还排除了 50)          ★都错: 实测 50(纪录片)
                                                                              area/year/type/sort 全有效
                                                                              -> 只排除 99(走 dyTag)
年份            末尾有「2015以前」= v"2015"      纯 id 映射                    ★删掉 "2015": 实测返回 0 条
                                                                              (id 映射: 2026=162 2025=107
                                                                               2024=119 2023=153 2022=101
                                                                               2021=118 2020=16 2019=7
                                                                               2018=2 2017=3 2016=22)
排序            全部/最新/最热/评分              全部/热门/更新/评分           取 P2P(带「全部」)
短剧 67         crumb/list(筛选全可用)          shortList(只吃 sort)          ★改回 crumb/list:
                                                rating==update, 只 2 档           实测 area/year/type/
                                                                                   sort/rating 全部有效,
                                                                                   翻页正常
详情线路        只用 source_list_source         vip 置前 + 合并 + 去重         取 P2P
线路名          带域名后缀 极速蓝光(mv.gzlcl)    纯名 极速蓝光                 取 P2P(纯名, 便于去重)
P2P/磁力通道    未处理                          ftp_list / m3u8_list           ★取 P2P 并修 bug:
                                                                              实测 ftp_list 字段是 **title**
                                                                              (不是 source_name/name),
                                                                              原写法会把集名显示成「第N集」
搜索            ?key=&page=N -> 10 条           +category_id=88&pageSize=20   取 P2P(20 条, 翻页有效)
播放            一律 parse=0                    ftp://->1, tvbox-xg:->0       取 P2P
图床兜底        domains[-1]                     domains[0]                   取 APP(实测前两个域连不上,
                                                                              最后一个 img.cqkgy.com 可出图)
type_name       ''                             top_category                 取 P2P

三、实测要点
----------------------------------------------------------------------------
  * 搜索必须带 category_id=88&pageSize=20: 不带只回 10 条。
  * 图床多域名(img.ypfbj.com,img.bptpw.com,img.cqkgy.com)不能随机挑, 必须用真实
    封面路径探测后选(实测前两个连不上, 只有 img.cqkgy.com 出图)。并发探测, 否则 init 慢。
  * 年份是 **id 映射**, 直接传 "2025"/"2015" 都返回 0 条。
  * sort=hot 与不传时相同(站点默认即热门), update/rating 有效。
  * 每页固定 15 条且不按空页收敛(page=60 仍有数据) -> 有数据就继续给下一页。
  * ftp_list 是**真实可用的磁力/P2P 通道**: 实测《现在就出发 第三季》有 22 条
    ftp://a.gbl.114s.com:20320/... 的 mp4。字段是 id/title/url/need_share/time_data/weight。
  * m3u8_list 当前实测全为空, 代码里保留处理(有数据时才挂线路)。
  * 磁力线路按 LINE_ORDER 排不到关键词 -> _pri=999, 排在最后兜底(FTP 不是所有设备都能播)。
'''
import sys
import re
import json
import time
import threading
try:
    from _playcache import PlayCache, SeqPrefetch
except Exception:
    PlayCache = SeqPrefetch = None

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
try:
    import requests
except Exception:
    requests = None
try:
    import urllib3
    urllib3.disable_warnings()
except Exception:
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

# 原版用的是 Android webview UA
UA = ('Mozilla/5.0 (Linux; Android 7.1.2; V2049A Build/UP1A.231005.007; wv) '
      'AppleWebKit/537.36 (KHTML, like Gecko) Version/4.0 Chrome/81.0.4044.117 '
      'Mobile Safari/537.36')

DNS_TXT_NAME = 'swrdsfeiujo25sw.cc'      # 原版硬编码的「引导域名」: 真域名池在它的 TXT 里
DEFAULT_HOST = 'https://api.whhyn.com'  # 兜底: TXT 查不到 / 池里全挂时用它

# ---------------------------------------------------------------------------
# DNS TXT 动态域名解析(2026-10-23 实测)
#   TXT = "cqxkn.com,hzlfm.com,whhyn.com,cqlzn.com,zxfmj.com"
#   ★ 池里的域名 **裸域没有 A 记录**(DoH 查 A 返回 Status=3 NXDOMAIN),
#     必须带前缀才解析得出 IP —— 直接用裸域会 100% 连不上。
#     实测: www.whhyn.com / www.zxfmj.com 正常出数据; www.cqxkn.com 的 A 是
#     169.254.254.254(APIPA 保留地址, CNAME 指向 offline.specialcdnstatus.com) = 已下线。
#     所以「拿到域名」不等于「能用」, 必须逐个实测。
# ---------------------------------------------------------------------------
DOH_TEMPLATES = [
    'https://dns.alidns.com/resolve?name=%s&type=TXT',
    'https://dns.google/resolve?name=%s&type=TXT',
]
FALLBACK_IMG = 'https://img.cqkgy.com'

TITLE_REMOVE = ['广告', '破解', '群']
LINE_REMOVE = ['广告', '666', 'mymv']
LINE_ORDER = ['蓝光', 'ft', '官', 'ace', '1080p', 'dytt']

# ---------------------------------------------------------------------------
# 线路质量表（2026-11-28 实测《庆余年》46 集；分辨率用 ffmpeg 复核首片，
#   速度用「下载 3 片耗时 / 该 3 片标称时长」的缓冲比，广告看片头 t=2/6/10 秒帧）
#   排序维度：1080P 档 > 无片头广告 > 全面度(集数) > 速度(缓冲比小) > 清晰度
#   序号 线路        集数  分辨率      片头广告  缓冲比
#    1   如意资源     46   1920x1080   无        2.17
#    2   虎牙资源     46   1920x1080   有        0.72
#    3   豪华资源     46   1920x1080   有        0.74
#    4   金鹰资源     46   1920x1080   有        1.40
#    5   量子云资源   46   1080x606    有        2.68
#    6   魔都资源     46   1920x1080   有        2.99
#    7   暴风资源     46   1920x1080   有        5.08
#    8   红牛资源     25   1920x1080   有        0.67
#    9   速播资源     25   1920x1080   有        0.68
#   10   光速资源     25   1920x1080   有        0.97
#   11   速播资源2    25   1920x1080   有        1.11
#   未达标(不进两表)：非凡=1440x810(伪高清且只有 25 集, 长剧缺结局, 宁可降 720P)，
#     极速/爱奇艺/魔爪=分辨率未知或假分片(爱奇艺分片是伪装成 .jpeg 的真图片)，
#     豆瓣/茅台/天空/电影天堂/蓝光池=域名无 A 记录，磁力线路=非 http。
#   HI_ONLY=True：优先只显示 1080P 表(LINE_HI)；整部片一条 1080P 都没有时，
#     L720_FALLBACK=True 自动降到 720P 表(LINE_720)；两级都空才放开全部(防呆)。
# ---------------------------------------------------------------------------
# 1080P 表(主)—— 按上面实测名次排
LINE_HI = ('如意资源', '虎牙资源', '豪华资源', '金鹰资源', '量子云资源',
           '魔都资源', '暴风资源', '红牛资源', '速播资源', '光速资源', '速播资源2')
# 720P 表(二级兜底，2026-11-28 21:00 复核；闪电/最大的 101B m3u8 是多码率 master 不是截断)
#   序号 线路        集数  分辨率      缓冲比  备注
#    1   360资源      46   1280x720    0.47    全场最快, 弱网/老盒子首选
#    2   闪电资源     46   1280x720    1.17    https 走不通(SSLError), 只能 http；分片在 snv1.tscjzy.com
#    3   最大资源     46   1280x720    1.63    与闪电同 CDN 同一批文件
#    4   无尽资源     46   1280x720    3.90
#    5   爱坤采集     46   1280x720    4.11
#    6   索尼资源     46   1280x720    4.25
LINE_720 = ('360资源', '闪电资源', '最大资源', '无尽资源', '爱坤采集', '索尼资源')
HI_ONLY = True
# 720 二级降级开关(False = 1080P 全灭时直接放开全部线路, 不再单独挑 720P 表)
L720_FALLBACK = True
# 720 追加模式(默认开, 置 False 即回到「有 1080P 就只用 1080P」)：True = 720P 作为「1080P 之后的追加候选」一起列出，不做降级而是补充——1080P 都播不动时手上还有备选；
#   代价是详情页线路变多(11→17 条)。若所在环境装了 _playlines.py(MAX_LINES=5)，线路数 >5 会被裁剪，720P 大概率先被砍掉。
L720_WITH_HI = True
CATE_REMOVE = ['推荐', '首页']
PAGE_SIZE = 20

# 原版静态兜底分类(dex 里就是这两串)
STATIC_CATE = [('1', '电影'), ('2', '电视剧'), ('3', '动漫'), ('4', '综艺'), ('67', '短剧')]

# ---------------------------------------------------------------------------
# 筛选器取值。年份是 **id 映射**, 不是年份字符串 —— 用 "2025"/"2015" 去筛返回 0 条(实测)。
# 2026=162 2025=107 2024=119 2023=153 2022=101 2021=118 2020=16 2019=7 2018=2 2017=3 2016=22
# 「2015以前」这类非 id 值已删除(实测 0 条)。
# ---------------------------------------------------------------------------
AREA_VALS = [('全部', ''), ('国产', '1'), ('中国香港', '3'), ('中国台湾', '6'),
             ('美国', '5'), ('韩国', '18'), ('日本', '2')]
YEAR_VALS = [('全部', ''), ('2026', '162'), ('2025', '107'), ('2024', '119'),
             ('2023', '153'), ('2022', '101'), ('2021', '118'), ('2020', '16'),
             ('2019', '7'), ('2018', '2'), ('2017', '3'), ('2016', '22')]
SORT_VALS = [('全部', ''), ('热门', 'hot'), ('更新', 'update'), ('评分', 'rating')]
# 类型(type)原版没下发, 但实测生效, 作为增强保留
TYPE_VALS = [('全部', ''), ('剧情', '1'), ('爱情', '2'), ('动画', '3'), ('喜剧', '4'),
             ('战争', '5'), ('歌舞', '6'), ('古装', '7'), ('奇幻', '8'), ('冒险', '9'),
             ('动作', '10'), ('科幻', '11'), ('悬疑', '12'), ('犯罪', '13'),
             ('家庭', '14'), ('传记', '15'), ('运动', '16'), ('惊悚', '18'),
             ('短片', '20'), ('历史', '21'), ('音乐', '22'), ('西部', '23'),
             ('武侠', '24'), ('恐怖', '25')]

# DoH 结果在进程内缓存 10 分钟: 同一次运行里 home/category/detail 都会用同一个 host,
# 没必要每次都去查 DNS(且 DNS 查询失败会拖慢首屏)
_TXT_CACHE = {'ts': 0, 'doms': []}

def _dns_txt_hosts(name=DNS_TXT_NAME, ttl=600):
    """查引导域名的 TXT 记录拿域名池。多个 DoH 源冗余, 任一成功即可。

    返回示例: ['cqxkn.com', 'hzlfm.com', 'whhyn.com', 'cqlzn.com', 'zxfmj.com']
    注意: 只返回域名, **不含前缀也不保证可用**, 调用方必须再探活。
    """
    now = time.time()
    if _TXT_CACHE['doms'] and now - _TXT_CACHE['ts'] < ttl:
        return _TXT_CACHE['doms']
    out = []
    for tpl in DOH_TEMPLATES:
        try:
            r = _net.get(tpl % name, headers={'User-Agent': UA}, timeout=6)
            j = r.json() or {}
            # Status=0 才有 Answer; Status=3 是该域名的 NXDOMAIN
            if j.get('Status') not in (0, None):
                continue
            for a in (j.get('Answer') or []):
                v = str(a.get('data') or '').strip()
                v = re.sub(r'^"|"$', '', v).replace('\\"', '"')
                # TXT 可能是逗号/分号/空格分隔的多个域名
                for part in re.split(r'[,，;；\s]+', v):
                    p = part.strip().strip('"').rstrip('.').lower()
                    if re.match(r'^[a-z0-9][a-z0-9.\-]*\.[a-z]{2,}$', p) and p not in out:
                        out.append(p)
            if out:
                break
        except Exception:
            continue
    if out:
        _TXT_CACHE['ts'] = now
        _TXT_CACHE['doms'] = out
    return out


class Spider(Spider):

    @staticmethod
    def _is_short_item(it):
        """短剧识别（参考 12.2 荐片.js isShortItem）：接口没有 category_id，
        真实标识散在 categories=[67] / top_category.id / res_categories 里。
        只认入口标记，不按片名猜——普通库与短剧库存在同 id 不同影片。"""
        if not isinstance(it, dict):
            return False
        if str(it.get('category_id') or '') == '67' or str(it.get('cate_id') or '') == '67':
            return True
        if str(it.get('type') or '') == '2' and '短剧' in str(it.get('top_category') or ''):
            return True
        tc = it.get('top_category')
        if isinstance(tc, dict) and str(tc.get('id') or '') == '67':
            return True
        for key in ('res_categories', 'types', 'categories'):
            arr = it.get(key) or []
            if not isinstance(arr, list):
                continue
            for c in arr:
                if isinstance(c, dict):
                    if str(c.get('id') or '') == '67' or '短剧' in str(c.get('name') or c.get('title') or ''):
                        return True
                elif str(c) == '67' or '短剧' in str(c):
                    return True
        return False

    @staticmethod
    def _esc_token(v):
        """$ 分标题/地址，# 分集：标题里的这两个字符会把播放列表结构打乱。"""
        return str(v or '').replace('$', ' ').replace('#', ' ').strip() or '播放'

    def _play_header(self):
        """播放防盗链（参考 12.2 荐片.js）：Referer 取 appAuthConfig.er，
        原实现返回空 header，部分 CDN 直链会 403。只查一次，失败兜底官网。"""
        if getattr(self, '_play_hdr', None):
            return dict(self._play_hdr)
        er = 'www.jianpian.com'
        try:
            cfg = self._get('/api/appAuthConfig')
            data = cfg.get('data') if isinstance(cfg, dict) else None
            if isinstance(data, dict) and data.get('er'):
                er = str(data['er']).strip()
        except Exception:
            pass
        self._play_hdr = {'User-Agent': UA,
                          'Referer': er if er.startswith('http') else 'https://' + er.rstrip('/') + '/'}
        return dict(self._play_hdr)

    def __init__(self):
        self.name = '荐片磁力'
        self.host = DEFAULT_HOST
        self.imghost = ''
        self.timeout = 12
        self._cat = None
        self._cat_ts = 0
        self._img_lock = threading.Lock()
        self._host_ready = False   # 域名是否已解析(懒加载标记)
        # 播放缓存 + 集序链预取(秒切下一集)
        self._pc = PlayCache(ttl=300, maxsize=200) if PlayCache else None
        self._seq = SeqPrefetch(self._pc, per_vod=150, maxsize=800, ttl=3600, max_inflight=2) if (SeqPrefetch and self._pc) else None

    # ------------------------------------------------------------ 壳协议
    def getName(self):
        return self.name

    def init(self, cfg=''):
        # ★ 懒加载：解析真域名要 DNS TXT + 多域并发探活（实测 9.3s），而 TVBox 启动时会
        #   对**每个源**跑一遍 init，29 个源合计被拖到 42.9s。改为：init 只设静态值，
        #   真正的解析放到首次发请求时（_get/_pic -> _ensure_host）。
        #   代价：首次点进本源会多等 1~2 秒，但不再拖慢整个启动。
        self._host_ready = False
        try:
            ext = cfg
            if isinstance(ext, str) and ext:
                try:
                    ext = json.loads(ext)
                except Exception:
                    ext = None
            if isinstance(ext, dict):
                h = (ext.get('host') or ext.get('hosturl') or ext.get('url')
                     or ext.get('site'))
                if h:
                    self.host = str(h).rstrip('/')
                    self._host_ready = True   # 外部指定的域名，无需再解析
        except Exception:
            pass
        return None

    def _ensure_host(self):
        """首次发请求前才解析真域名（幂等，解析过就直接返回）。"""
        if self._host_ready:
            return
        self._host_ready = True          # 先置位，避免并发/重试时重复解析
        try:
            self.host = self._pick_host()
        except Exception:
            self.host = DEFAULT_HOST
        return self.host

    def destroy(self):
        pass

    def isVideoFormat(self, url):
        u = str(url or '').lower()
        return ('.m3u8' in u) or ('.mp4' in u) or ('mime_type=video' in u)

    def manualVideoCheck(self):
        return False

    # ------------------------------------------------------------ 工具
    def _get(self, path, retry=1):
        self._ensure_host()
        url = path if path.startswith('http') else (self.host + path)
        for _ in range(retry + 1):
            try:
                r = _net.get(url, headers={'User-Agent': UA},
                                 timeout=self.timeout, verify=False)
                if r.status_code != 200:
                    continue
                try:
                    return r.json() or {}
                except Exception:
                    return {}
            except Exception:
                continue
        return {}

    PROBE_PATH = '/api/v2/settings/resourceDomainConfig'

    def _alive(self, base, timeout=5):
        """域名可用性快检: 只打一个轻量接口, 超时就算挂"""
        try:
            r = _net.get(base + self.PROBE_PATH,
                             headers={'User-Agent': UA}, timeout=timeout, verify=False)
            return r.status_code == 200
        except Exception:
            return False

    def _race(self, cands, timeout=5, maxwait=6):
        """并发探活一批候选域名, 返回第一个通的(按传入顺序优先)。

        串行探测 5 个域名最坏要 25 秒, 并发后整体只花一个 timeout。
        用 dict 收集结果 + 限时 join, 不依赖线程返回值。
        """
        if not cands:
            return ''
        box = {}

        def work(base):
            if box.get('ok'):
                return
            try:
                r = _net.get(base + self.PROBE_PATH, headers={'User-Agent': UA},
                                 timeout=timeout, verify=False)
                if r.status_code == 200:
                    box.setdefault('ok', base)
            except Exception:
                pass

        ths = []
        for b in cands:
            try:
                t = threading.Thread(target=work, args=(b,))
                t.daemon = True
                t.start()
                ths.append(t)
            except Exception:
                work(b)
        # 早停: 一旦有人成功就立刻返回, 不要陪着剩下的超时线程等满 maxwait
        # (池里常有 169.254.254.254 这种必超时的域名, 不早停会白等好几秒)
        dl = time.time() + maxwait
        while time.time() < dl:
            if box.get('ok'):
                break
            pending = [t for t in ths if t.is_alive()]
            if not pending:
                break
            for t in pending:
                try:
                    t.join(0.12)
                except Exception:
                    pass
        return box.get('ok') or ''

    # 只探活这几个组合: 池里 5 个域名 × 前缀 × 协议 全排开有 60 个,
    # 一次全发会把通道打爆。实测前几轮就能命中, 后面几轮是给异常情况的退路。
    HOST_ROUNDS = [('https', 'www.'), ('https', 'api.'), ('https', ''), ('http', 'www.')]

    def _pick_host(self):
        """DNS TXT 动态解析: 域名池优先, 兜底域垫底。

        池优先 —— 它才是站点当前真正在用的入口; 兜底域只在池全挂时顶上。
        实测池里常有已下线的(A=169.254.254.254), 所以拿到域名后必须探活, 不能盲信。
        整体 15 秒封顶, 超了就用兜底域, 绝不让 init 卡死。
        """
        doms = _dns_txt_hosts()
        if not doms:
            return DEFAULT_HOST
        deadline = time.time() + 15
        for sch, pre in self.HOST_ROUNDS:
            if time.time() > deadline:
                break
            cands = ['%s://%s%s' % (sch, pre, d) for d in doms]
            hit = self._race(cands, timeout=4, maxwait=min(5, max(1, deadline - time.time())))
            if hit:
                return hit
        return DEFAULT_HOST if self._alive(DEFAULT_HOST, 4) else (
            self._race([('%s://%s%s' % ('http', '', d)) for d in doms], timeout=4, maxwait=5)
            or DEFAULT_HOST)

    def _img_domains(self):
        d = self._get('/api/v2/settings/resourceDomainConfig')
        data = d.get('data') or {}
        dom = data.get('imgDomain') if isinstance(data, dict) else None
        return [x.strip() for x in str(dom or '').split(',') if x.strip()]

    def _init_imghost(self):
        """图床: 用真实封面路径探测, 第一个能出图的为准(不能随机挑)"""
        with self._img_lock:
            if self.imghost:
                return
            doms = self._img_domains()
            if not doms:
                self.imghost = FALLBACK_IMG
                return
            sample = ''
            try:
                cats = self._categories()
                tid = cats[0]['type_id'] if cats else '1'
                d = self._get('/api/crumb/list?fcate_pid=%s&category_id=&area=&year='
                              '&type=&sort=&page=1' % tid)
                for it in (d.get('data') or []):
                    p = it.get('path') or it.get('tvimg') or it.get('cover_image')
                    if p:
                        sample = str(p)
                        break
            except Exception:
                pass
            if sample and len(doms) > 1:
                # 并发探测: 域名池里常有连不上的(实测 3 个里前 2 个超时),
                # 串行会白等 8 秒以上, 并发后最坏只花一个 timeout
                pool = doms[:4]
                res = {}

                def _probe(dm):
                    u = 'https://%s%s' % (dm, sample if sample.startswith('/') else '/' + sample)
                    try:
                        r = _net.get(u, headers={'User-Agent': UA}, timeout=4,
                                         verify=False, stream=True)
                        ok = r.status_code == 200
                        try:
                            r.close()
                        except Exception:
                            pass
                        res[dm] = ok
                    except Exception:
                        res[dm] = False

                ths = []
                for d in pool:
                    try:
                        t = threading.Thread(target=_probe, args=(d,))
                        t.daemon = True
                        t.start()
                        ths.append(t)
                    except Exception:
                        _probe(d)
                for t in ths:
                    try:
                        t.join(5)
                    except Exception:
                        pass
                for d in pool:
                    if res.get(d):
                        self.imghost = 'https://' + d
                        return
            # 兜底用最后一個域名: 实测域名池里最后那个往往才是能出图的
            # (img.ypfbj.com,img.bptpw.com,img.cqkgy.com -> 只有 cqkgy 通)
            self.imghost = 'https://' + doms[-1]

    def _pic(self, it):
        p = ''
        if isinstance(it, dict):
            p = it.get('path') or it.get('tvimg') or it.get('thumbnail') or it.get('cover_image') or ''
        p = str(p or '')
        if not p:
            return ''
        if p.startswith('http'):
            return p
        if not p.startswith('/'):
            p = '/' + p
        if not self.imghost:
            self._ensure_host()
            try:
                self._init_imghost()
            except Exception:
                self.imghost = FALLBACK_IMG
        return (self.imghost or FALLBACK_IMG) + p

    @staticmethod
    def _bad_title(name):
        return any(w in str(name or '') for w in TITLE_REMOVE)

    @staticmethod
    def _norm_extend(extend):
        if isinstance(extend, dict):
            return {str(k): str(v or '') for k, v in extend.items()}
        return {}

    def _categories(self):
        now = time.time()
        if self._cat and now - self._cat_ts < 600:
            return self._cat
        d = self._get('/api/v2/settings/homeCategory')
        out = []
        for it in (d.get('data') or []):
            if not isinstance(it, dict):
                continue
            tid = str(it.get('id') or '')
            nm = str(it.get('name') or '')
            if not tid or not nm:
                continue
            if any(re.search(w, nm, re.I) for w in CATE_REMOVE):
                continue
            out.append({'type_id': tid, 'type_name': nm})
        if not out:
            out = [{'type_id': a, 'type_name': b} for a, b in STATIC_CATE]
        self._cat = out
        self._cat_ts = now
        return out

    # ------------------------------------------------------------ 首页
    def homeContent(self, filter=True):
        cls = self._categories()
        result = {'class': cls, 'filters': (self._filters(cls) if filter else {}), 'list': []}
        try:
            result['list'] = (self.homeVideoContent() or {}).get('list') or []
        except Exception:
            result['list'] = []
        return result

    def homeVideoContent(self):
        d = self._get('/api/slide/list?pos_id=88')
        out = []
        for it in (d.get('data') or []):
            if not isinstance(it, dict):
                continue
            jid = it.get('jump_id')
            nm = str(it.get('title') or '')
            if not jid or self._bad_title(nm):
                continue
            out.append({'vod_id': str(jid), 'vod_name': nm or '未知标题',
                        'vod_pic': self._pic(it), 'vod_remarks': ''})
        return {'list': out}

    # ------------------------------------------------------------ 筛选
    @staticmethod
    def _grp(key, name, pairs):
        return {'key': key, 'name': name,
                'value': [{'n': n, 'v': v} for n, v in pairs]}

    def _filters(self, cls):
        """分类/地区/年份/排序 四组。
        只排除 tid=99(Netflix 走 dyTag, 不吃这些参数)。
        ★ 纪录片(50) 与 短剧(67) 实测筛选全部有效, 必须挂上 ——
          荐片P2P 版漏了 50, 荐片APP 版漏了 50 之外的处理, 这里统一补全。
        ★ 电视剧(2) 的默认结果本来就是国产剧, 选「国产」与不选完全相同(实测),
          所以该分类下把这一项去掉, 免得出现「点了没变化」的死选项。"""
        base = [
            self._grp('cateId', '分类', TYPE_VALS),
            self._grp('area', '地区', AREA_VALS),
            self._grp('year', '年份', YEAR_VALS),
            self._grp('sort', '排序', SORT_VALS),
        ]
        out = {}
        for c in cls:
            tid = str(c['type_id'])
            if tid == '99':
                continue
            g = [dict(x) for x in base]
            if tid == '2':
                g[1] = self._grp('area', '地区',
                                 [(n, v) for n, v in AREA_VALS if v != '1'])
            out[tid] = g
        return out

    # ------------------------------------------------------------ 列表
    def categoryContent(self, tid, pg=1, filter=True, extend=None):
        try:
            page = int(pg) if pg else 1
        except (TypeError, ValueError):
            page = 1
        if page < 1:
            page = 1
        tid = str(tid or '')
        ext = self._norm_extend(extend)
        if tid == '99':  # Netflix 专区走 dyTag
            videos = self._dy_tag(70, page)
        else:
            # 短剧(67)也走 crumb/list: 实测 area/year/type/sort/rating 全部有效,
            # 而 shortList 只吃 sort(rating 与 update 同结果, 实际只有 2 档) 且筛选全无效
            d = self._get('/api/crumb/list?fcate_pid=%s&category_id=&area=%s&year=%s'
                          '&type=%s&sort=%s&page=%d'
                          % (tid, ext.get('area', ''), ext.get('year', ''),
                             ext.get('cateId', ''), ext.get('sort', ''), page))
            videos = self._rows(d)
        # 站点每页条数固定且不按空页收敛(page=60 仍有数据), 有数据就继续给下一页
        pagecount = (page + 1) if videos else max(1, page - 1)
        return {'list': videos, 'page': page, 'pagecount': pagecount,
                'limit': len(videos) or PAGE_SIZE, 'total': len(videos)}

    def _rows(self, d):
        out = []
        for it in (d.get('data') or []):
            if not isinstance(it, dict):
                continue
            nm = str(it.get('title') or '')
            if not nm or self._bad_title(nm):
                continue
            vid = str(it.get('id') or '')
            # 分类/首页列表也要打 @67（搜索已打）：短剧 tab 的条目点开必须走
            # /api/detail，否则普通库同 id 是另一部片，出采集站线路或错片。
            if self._is_short_item(it):
                vid += '@67'
            out.append({'vod_id': vid, 'vod_name': nm,
                        'vod_pic': self._pic(it), 'vod_remarks': str(it.get('mask') or '')})
        return out

    def _dy_tag(self, tag_id, pg):
        d = self._get('/api/dyTag/tpl2_data?id=%d&page=%d' % (tag_id, pg))
        return self._rows(d)

    # ------------------------------------------------------------ 详情
    def detailContent(self, ids):
        result = {'list': []}
        try:
            vid = ids if isinstance(ids, str) else (ids[0] if isinstance(ids, list) and ids else '')
            vid = str(vid or '')
            if not vid:
                return result
            is_short = vid.endswith('@67')
            if is_short:
                d = self._get('/api/detail?vid=%s' % vid[:-3])
            else:
                d = self._get('/api/video/detailv2?id=%s' % vid)
            res = d.get('data') or {}
            if not res:
                return result
            groups = []
            if is_short:
                # 短剧走 /api/detail：线路在 playlist / video_list / episodes，
                # 单集缺 url 时用顶层 url 兜底（12.2 荐片.js buildLines 同款）。
                pl = (res.get('playlist') or res.get('video_list') or res.get('episodes') or [])
                if not isinstance(pl, list) and isinstance(pl, dict):
                    pl = pl.get('list') or []
                eps = []
                for i, ep in enumerate(pl if isinstance(pl, list) else []):
                    if not isinstance(ep, dict):
                        continue
                    nm = (ep.get('title') or ep.get('episode_title') or ep.get('episode')
                          or ('第%s集' % ep.get('weight') if ep.get('weight') else '第%d集' % (i + 1)))
                    u = (ep.get('url') or ep.get('video_url') or ep.get('play_url')
                         or ep.get('playUrl') or res.get('url') or '')
                    if u and not str(u).startswith('ftp://'):
                        eps.append('%s$%s' % (self._esc_token(nm), u))
                if eps:
                    groups.append(('短剧', eps))
            else:
                # 原版: vip_source_list_source 置前, 再 source_list_source
                for bucket in (res.get('vip_source_list_source') or [],
                               res.get('source_list_source') or []):
                    if not isinstance(bucket, list):
                        continue
                    for item in bucket:
                        if not isinstance(item, dict):
                            continue
                        form = str(item.get('name') or '未知线路')
                        if any(w.lower() in form.lower() for w in LINE_REMOVE):
                            continue
                        urls = []
                        for s in (item.get('source_list') or []):
                            if not isinstance(s, dict):
                                continue
                            nm, u = s.get('source_name'), s.get('url')
                            if nm and u:
                                urls.append('%s$%s' % (self._esc_token(nm), u))
                        if urls:
                            groups.append((form, urls))

            # ---- 磁力 / P2P 通道 ------------------------------------------
            # 实测: ftp_list 是真实可用的(如《现在就出发 第三季》有 22 条
            #   ftp://a.gbl.114s.com:20320/xxx.mp4), 字段是 id/title/url/...
            #   ★ 注意集数名在 **title** 字段(P2P 版原写法只取 source_name/name,
            #     会把「先导片上」显示成「第1集」), 这里已修。
            #   m3u8_list 当前实测为空, 有数据时同样挂上。
            for key, label in (('ftp_list', '磁力线路'), ('m3u8_list', 'M3U8线路')):
                lst = res.get(key) or []
                if not isinstance(lst, list) or not lst:
                    continue
                urls = []
                for i, s in enumerate(lst):
                    if isinstance(s, dict):
                        u = s.get('url') or ''
                        nm = (s.get('title') or s.get('source_name') or s.get('name')
                              or ('第%d集' % (i + 1)))
                    else:
                        u, nm = str(s), ('第%d集' % (i + 1))
                    if u:
                        urls.append('%s$%s' % (self._esc_token(nm), u))
                if urls:
                    groups.append((label, urls))

            def _pri(name):
                for i, k in enumerate(LINE_ORDER):
                    if k.lower() in name.lower():
                        return i
                return 999   # 磁力/M3U8 线路排最后兜底(FTP 不是所有设备都能播)

            groups.sort(key=lambda x: _pri(x[0]))
            # 同名线路去重(后出现的丢掉): VIP 桶已置前, 免费的会被丢掉
            seen, g2 = set(), []
            for nm, urls in groups:
                if nm in seen:
                    continue
                seen.add(nm)
                # 线路名按真实取源(2026-11-28 实测播放域名 -> 采集站名)
                _blob = ' '.join(u.split('$', 1)[-1] for u in urls[:3]).lower()
                for _k, _v in (('cdnlz', '量子云资源'), ('ryplay', '如意资源'),
                               ('feifei-play', '非凡资源'), ('ffzy-', '非凡资源'),
                               ('dytt-', '电影天堂资源'), ('dyttzy', '电影天堂资源'),
                               ('gsuus', '光速资源'), ('hhuus', '豪华资源'),
                               ('jisuzy', '极速资源'), ('modujx', '魔都资源'),
                               ('wlcdn', '卧龙资源'),
                               ('maowushi', '360资源'), ('bdzybf', '百度资源'),
                               ('rstu6', '索尼资源'), ('kuktxu', '金鹰资源'),
                               ('bfvvs', '红牛资源'),
                               ('huyall', '虎牙资源'), ('mzm3u8', '魔爪资源'),
                               ('xluuss', '速播资源'), ('ppqrrs', '无尽资源'),
                               ('f0cwe', '豆瓣资源'), ('oag7h', '豆瓣资源'),
                               ('yuglf', '飘零资源'), ('dious', '天空资源'),
                               ('ddbbffcdn', '暴风资源'), ('bfllvip', '暴风资源'),
                               ('bfikun', '爱坤采集'), ('subokk', '速播资源'),
                               ('qqqrst', '闪电资源'), ('zuidazy', '最大资源'),
                               # iqzy(爱奇艺资源)：CDN play.ly166.com；命名含「爱奇艺」会被 _playlines
                               # 的 OFFICIAL_KEYS 判为官方线路，实测那只影响裁剪配额、不改 parse，安全
                               ('ly166', '爱奇艺资源'),
                               # mtzy(茅台资源)：主域 title「茅台资源站」，详情页播放域
                               # vodcnd0x/17.tix8opu.cn 与 kunyu.com.cn 同族，聚合站 MT 线路
                               # 用 ygp.tix8opu.cn，路径规则一致
                               ('tix8opu', '茅台资源'), ('kunyu.com.cn', '茅台资源')):
                    if _k in _blob:
                        nm = _v
                        break
                # 同 CDN 双线(SB/XN 均为 xluuss)或同源改名后同名会撞预取 key，统一加序号
                if any(g[0] == nm for g in g2):
                    _i = 2
                    while any(g[0] == '%s%d' % (nm, _i) for g in g2):
                        _i += 1
                    nm = '%s%d' % (nm, _i)
                g2.append((nm, urls))
                # 建集序链 + 预取第 1 集(秒切下一集): urls 是 '集名$url' 序列
                # ★ 链用剥离「集名$」前缀的纯 url: 与 TVBox 调 playerContent 的 id 一致,
                #   否则缓存 key 带前缀、暖播查不带前缀 → 预取变孤儿, 秒切失效
                if self._seq is not None and urls:
                    fnm = nm.replace('常规线路', '边下边播')
                    _chain = [x.split('$', 1)[1] if '$' in x else x for x in urls]
                    self._seq.add_chain(fnm, list(_chain))
                    self._seq.schedule_next(self._resolve_play, fnm, _chain[0])

            # ---- 线路质量排序 + 低清过滤（2026-11-28 实测，见 LINE_HI / LINE_720 注释）----
            # 两级白名单：1080P(LINE_HI) 为主，整部片一条 1080P 都没有时才降到 720P(LINE_720)
            # g2 里名字可能带自动序号(同名双线), 所以按名字查表, 查不到的一律垫底
            # 名次合并成一张 dict：1080P=0..n / 720P=100.. / 其余 999，放开全部时也保持档位顺序
            _rank = dict((n, i) for i, n in enumerate(LINE_HI))
            _rank.update(dict((n, 100 + i) for i, n in enumerate(LINE_720)))
            if HI_ONLY:
                _hi = [g for g in g2 if g[0] in LINE_HI]
                _l720 = [g for g in g2 if g[0] in LINE_720]
                if _hi:
                    if L720_WITH_HI and _l720:
                        # 追加模式: 720P 不抢 1080P 的位置, 只挂在后面当备选
                        _hi = _hi + _l720
                    g2 = _hi
                elif _l720 and L720_FALLBACK:
                    g2 = _l720          # 1080P 全灭: 整组降到 720P
                # 两级都没有(或关掉降级)时不动 g2 = 放开全部, 避免详情页没线路
            g2.sort(key=lambda g: _rank.get(g[0], 999))

            def _join(v):
                # types / actors / directors / top_category 都是 [{'title':..}] 或 {'title':..},
                # 直接 str() 会把整个 dict 塞进字段 -> 屏幕上显示 "{'_id': {'$oid':..."
                def one(x):
                    if isinstance(x, dict):
                        return str(x.get('title') or x.get('name') or x.get('value') or '')
                    return str(x or '')
                if isinstance(v, list):
                    return ', '.join(y for y in (one(x) for x in v) if y)
                return one(v)

            result['list'] = [{
                'vod_id': vid,
                'vod_name': str(res.get('title') or '未知标题'),
                'vod_year': str(res.get('year') or ''),
                'vod_area': str(res.get('area') or ''),
                'vod_remarks': str(res.get('mask') or ''),
                'vod_actor': _join(res.get('actors')),
                'vod_director': _join(res.get('directors')),
                'vod_content': str(res.get('description') or ''),
                'vod_pic': self._pic(res),
                'vod_tag': _join(res.get('types')),
                'type_name': _join(res.get('top_category')) or '',
                'vod_play_from': '$$$'.join(g[0].replace('常规线路', '边下边播') for g in g2),
                'vod_play_url': '$$$'.join('#'.join(g[1]) for g in g2),
            }]
        except Exception:
            pass
        return result

    # ------------------------------------------------------------ 搜索
    def searchContent(self, key, quick=False, pg=1):
        try:
            page = int(pg) if pg else 1
        except (TypeError, ValueError):
            page = 1
        result = {'list': [], 'page': page, 'pagecount': 1, 'limit': PAGE_SIZE, 'total': 0}
        try:
            # 实测: 必须带 category_id=88&pageSize=20, 否则只回 10 条且翻页无效
            d = self._get('/api/v2/search/videoV2?key=%s&category_id=88&page=%d&pageSize=%d'
                          % (str(key).replace(' ', '%20'), page, PAGE_SIZE))
            rows = d.get('data') or []
            if isinstance(rows, dict):
                rows = rows.get('list') or []
            for it in rows:
                if not isinstance(it, dict):
                    continue
                nm = str(it.get('title') or '')
                if not nm or self._bad_title(nm):
                    continue
                result['list'].append({
                    'vod_id': str(it.get('id') or '') + ('@67' if self._is_short_item(it) else ''),
                    'vod_name': nm,
                    'vod_pic': self._pic(it),
                    'vod_remarks': str(it.get('mask') or ''),
                    'vod_content': str(it.get('description') or ''),
                })
            result['pagecount'] = page if len(result['list']) < PAGE_SIZE else page + 1
            result['total'] = len(result['list'])
        except Exception:
            pass
        return result

    # ------------------------------------------------------------ 播放
    def _resolve_play(self, flag, id):
        # 部分壳(OK影视/FongMi)会把整个选集条目 "名称$token" 直接传给 playerContent
        # (播放内核兼容性测试实测), 不剥集名前缀会解析失败; 仅当 "$" 前是纯集名时才剥,
        # 防止误伤 token 内部合法含 $ 的 URL(前缀含 /:?&= 等 URL 特征则不剥)。
        _ep_raw = str(id or '')
        if '$' in _ep_raw:
            _ep_h, _ep_t = _ep_raw.rsplit('$', 1)
            if _ep_h and len(_ep_h) <= 40 and not any(_c in _ep_h for _c in '/:?&='):
                id = _ep_t
        u = str(id or '')
        # 按协议分流: ftp:// 交给壳解析, tvbox-xg: 是壳内建 P2P, 其余 http(s) 直链
        if u.startswith('ftp://'):
            return {'parse': 1, 'playUrl': '', 'url': u, 'header': ''}
        return {'parse': 0, 'playUrl': '', 'url': u, 'header': self._play_header()}

    def playerContent(self, flag, id, vipFlags=None):
        # 播放结果缓存 + 集序链预取(秒切下一集): 统一走 _playcache 模块
        _pk = (str(flag or ''), str(id or ''))
        if self._pc is not None:
            try:
                _hit = self._pc.get(_pk)
                if _hit is not None:
                    if self._seq is not None:
                        self._seq.touch(_pk[0], _pk[1])
                        self._seq.schedule_next(self._resolve_play, _pk[0], _pk[1])
                    return _hit
            except Exception:
                pass
        _res = self._resolve_play(flag, id)
        if self._pc is not None:
            try:
                if isinstance(_res, dict) and _res.get('url'):
                    self._pc.put(_pk, _res)
            except Exception:
                pass
        if self._seq is not None:
            self._seq.schedule_next(self._resolve_play, _pk[0], _pk[1])
        return _res

    def localProxy(self, param):
        return None

    def liveContent(self, url):
        return None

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
