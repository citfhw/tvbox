# -*- coding: utf-8 -*-
# ==================== 内联依赖 BEGIN (vendor_inline) ====================
# 本段由 D:/tmp/vendor_inline.py 自动生成，请勿手改。
# 作用：把 py/<模块>.py 原文注册进 sys.modules，等价于本地 import，
#      脚本可单文件搬走（缺同目录 .py 也能跑，功能不降级）。
# 涉及的模块：_codec, _playcache, _safe_api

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

# jqqzx.one（极速影视 / 剧圈圈）py 源 v1

# 站点: https://www.jqqzx.one  多镜像站群，桌面 UA 全 404，必须使用手机 UA

# CMS: AppleCMS + module 模板 / 路由 rewrite

# 结构:

#   分类   /vodshow/id/{tid}/page/{pg}.html  (每页40条)

#          ⚠ 旧格式 /type/{tid}-{pg}.html 为假分页（仅 title 变页号，列表内容恒为第1页）

#   详情   /vod/{vid}.html

#   播放   /play/{vid}-{sid}-{nid}.html  (播放页 player_aaaa JSON 内含 448 位加密串)

#   搜索   /vodsearch.html?wd=xx 触发 maccms 验证码 -> 兜底 /index.php/ajax/suggest?wd=&mid=1

# 播放解密:

#   1) POST https://www.jqqzx.one/jx/api.php  {vid: 加密串} -> {code:200, data:{url: 二级加密}}

#   2) sign(): Base64解码 -> md5('test')逐字节异或 -> Base64解码

#      -> split('/') 跳前2段拼接 -> Base64解码 -> 两字母表字符映射 -> 真实 m3u8/mp4 签名直链

import re, json

# ---- 兼容 Py2/Py3 ----

try:

    from urllib import quote

    from urllib2 import Request, urlopen, HTTPError

except ImportError:

    from urllib.parse import quote

    from urllib.request import Request, urlopen

    from urllib.error import HTTPError

try:

    import hashlib as _hashlib

except Exception:

    _hashlib = None

try:

    import base64 as _b64

except Exception:

    _b64 = None

# ---- 兼容 OK影视 引擎基类；粘贴/独立加载无 base 包时回退空基类 ----

try:

    from base.spider import Spider as _EngineSpider

except Exception:

    class _EngineSpider(object):

        _instance = None

        def __new__(cls, *args, **kwargs):

            if cls._instance:

                return cls._instance

            cls._instance = super(_EngineSpider, cls).__new__(cls)

            return cls._instance

        def __init__(self):

            self.extend = ''

        def init(self, extend=""):

            pass

        def fetch(self, url, *a, **k):

            return _http(url)

        def log(self, msg):

            print(msg)


SITE = {

    'name': 'jqqzx.one',

    'hosts': ["jqqzx.one", "www.jqqzx.one", "jqqzx.com", "www.jqqzx.com"],

    'base': 'https://www.jqqzx.one',

    'cms': 'applemac',

    'template': 'module',

    'route': 'rewrite',

    'home_path': '/',

    'list_path': '/vodshow/id/{tid}/page/{pg}.html',

    'detail_path': '/vod/{vid}.html',

    'play_path': '/play/{vid}-{sid}-{nid}.html',

    'search_path': '/vodsearch.html',

    'search_key': 'wd',

    'api_path': '/jx/api.php',

    'class': [

        ["dianying", "电影"],

        ["juji", "电视剧"],

        ["dongman", "动漫"],

        ["zongyi", "综艺"],

        ["duanju", "短剧"],

    ],

    # 列表项：<a href=/vod/{id}.html title=片名 class="module-poster-item module-item">，块内 data-original 封面、module-item-note 备注

    'vod_re': [

        r"<a[^>]*href=\"(/vod/(\d+)\.html)\"[^>]*title=\"([^\"]*)\"[^>]*class=\"[^\"]*module-poster-item[^\"]*\"[^>]*>(.*?)</a>",

        r"<a[^>]*class=\"[^\"]*module-poster-item[^\"]*\"[^>]*href=\"(/vod/(\d+)\.html)\"[^>]*title=\"([^\"]*)\"[^>]*>(.*?)</a>",

    ],

}

UA = 'Mozilla/5.0 (iPhone; CPU iPhone OS 16_6 like Mac OS X) AppleWebKit/605.1.15 (KHTML, like Gecko) Version/16.6 Mobile/15E148 Safari/604.1'


# ---------- 基础工具 ----------

def _decode(data, content_type=''):

    enc = content_type or ''

    cs = 'utf-8'

    if 'charset=' in enc:

        cs = enc.split('charset=')[-1].split(';')[0].strip()

    try:

        return data.decode(cs, 'ignore')

    except Exception:

        return data.decode('utf-8', 'ignore')


def _http(url, referer=None, timeout=10, retries=3, method='GET', data=None):

    """带手机 UA 的抓取；jqqzx 桌面 UA 全 404，必须手机 UA"""

    for _ in range(retries):

        h = {'User-Agent': UA, 'Accept-Language': 'zh-CN,zh;q=0.9',

             'Accept': 'text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8'}

        if referer:

            h['Referer'] = referer

        try:

            req = Request(url, headers=h, data=data)

            if method.upper() == 'POST':

                req.get_method = lambda: 'POST'

            r = urlopen(req, timeout=timeout)

            return _decode(r.read(), r.headers.get('content-type', '')), r.getcode()

        except HTTPError as e:

            try:

                return _decode(e.read()), e.code

            except Exception:

                return '', e.code

        except Exception:

            continue

    return '', 0


def _post_json(url, fields, referer=None, timeout=12):

    body = '&'.join('%s=%s' % (quote(str(k)), quote(str(v))) for k, v in fields.items())

    html, code = _http(url, referer=referer, timeout=timeout, method='POST', data=body.encode('utf-8'))

    # 2026-12-05 修复：站端 jx/api.php 在 PHP8 下会往响应前面吐 <br><b>Deprecated</b>
    # 警告（str_split(null)/md5(null) 等），json.loads 从串头解析必失败 → jr=None →
    # 整条线路判定「解密失败」交壳，实际 JSON 本体是好的。剥掉第一个 { 之前的 HTML 警告。
    txt = html or ''
    i = txt.find('{')
    if i > 0:
        txt = txt[i:]

    try:

        return json.loads(txt), code

    except Exception:

        return None, code


def _url(base, path):

    if not path:

        return ''

    if path.startswith('http'):

        return path

    if path.startswith('//'):

        return 'http:' + path

    return base.rstrip('/') + ('' if path.startswith('/') else '/') + path


def _hdec(s):

    if not s:

        return s

    try:

        from html import unescape as _u

        return _u(s)

    except Exception:

        try:

            import HTMLParser

            return HTMLParser.HTMLParser().unescape(s)

        except Exception:

            return s


def _clean(s):

    if not s:

        return ''

    s = re.sub(r'<[^>]+>', '', s)

    s = s.replace('\xa0', ' ').strip()

    return _hdec(s).strip()


def _is_direct(u):

    return bool(re.search(r'\.(m3u8|mp4|flv|ts|m4s)(?=\?|#|$|%|\s|[">\'])', u, re.I))


def _expand_master(u, referer=None):

    """2026-12-05：master m3u8（只有 #EXT-X-STREAM-INF、0 分片）展开为子流直链。

    YZ备用/RY备用 下发的 index.m3u8 仅 96B，是带宽自适应母清单：
        #EXTM3U
        #EXT-X-STREAM-INF:...,RESOLUTION=1920x804
        2200k/hls/mixed.m3u8
    TVBox 部分内核不递归母清单 → 显示「加载失败」。这里取最高带宽子流直接返回。
    非 master（本身有 #EXTINF 分片）或拉取失败时原样返回，绝不误伤。
    """
    try:
        if not str(u).lower().split('?')[0].endswith('.m3u8'):
            return u
        h, _ = _http(u, referer=referer, timeout=8, retries=2)
        if not h or '#EXT-X-STREAM-INF' not in h:
            return u                      # 普通媒体清单/非 m3u8 → 原样
        if re.search(r'#EXTINF\s*:', h):
            return u                      # 母清单不该有 EXTINF；有则是混合清单，别动
        lines = [x.strip() for x in h.splitlines()
                 if x.strip() and not x.startswith('#')]
        if not lines:
            return u
        # 母清单通常只有一条子流；多条时取 #EXT-X-STREAM-INF 里 BANDWIDTH 最大的对应项
        infos = re.findall(r'#EXT-X-STREAM-INF[^\n]*BANDWIDTH\s*=\s*(\d+)', h)
        idx = 0
        if len(lines) > 1 and infos:
            try:
                idx = max(range(min(len(infos), len(lines))), key=lambda k: int(infos[k]))
            except Exception:
                idx = 0
        best = lines[idx]
        # 相对路径补全
        if best.startswith('//'):
            best = 'https:' + best
        elif not best.startswith('http'):
            base = u.split('?')[0].rsplit('/', 1)[0] + '/'
            best = base + best
        return best
    except Exception:
        return u


# ---------- 播放地址二次解密（复刻 /jx/player.php 内 sign()） ----------

def _b64d(s):

    """标准 Base64 解码为 utf-8 字符串"""

    if not s:

        return ''

    try:

        return _b64.b64decode(s).decode('utf-8', 'ignore')

    except Exception:

        return ''


def _sign(url):

    """对 api.php 返回的二级加密串解密，得到真实 m3u8/mp4 直链"""

    if not url or not _hashlib or not _b64:

        return url

    try:

        # 1) Base64 解码 -> 与 md5('test') 逐字节异或 -> Base64 解码

        d = _b64d(url)

        key = _hashlib.md5(b'test').hexdigest()

        code = ''.join(chr(ord(d[i]) ^ ord(key[i % len(key)])) for i in range(len(d)))

        s = _b64d(code)

        parts = s.split('/')

        if len(parts) < 3:

            return url

        # 2) 跳前两段，其余拼接后 Base64 解码

        joined = ''.join(parts[i] + ('/' if i + 1 != len(parts) else '') for i in range(2, len(parts)))

        str3 = _b64d(joined)

        # 3) 两字母表字符映射

        arr_a = json.loads(_b64d(parts[1]))

        arr_b = json.loads(_b64d(parts[0]))

        out = []

        for ch in str3:

            if ch.isalpha() and ch in arr_b:

                out.append(arr_b[arr_a.index(ch)])

            else:

                out.append(ch)

        real = ''.join(out)

        if real.startswith('http'):

            return real

        return url

    except Exception:

        return url


# ---------- 列表解析 ----------

def _vod_list(html):

    out, seen = [], set()

    for pat in SITE['vod_re']:

        if not pat:

            continue

        try:

            ms = re.finditer(pat, html, re.S)

        except re.error:

            continue

        any_hit = False

        for m in ms:

            try:

                href, vid, title, inner = m.groups()

            except Exception:

                continue

            if not href or not title:

                continue

            any_hit = True

            if vid in seen:

                continue

            seen.add(vid)

            pm = re.search(r'(?:data-original|src)="([^"]+)"', inner)

            pic = pm.group(1) if pm else ''

            rm = re.search(r'module-item-note[^>]*>\s*([^<]*?)\s*<', inner)

            remarks = _clean(rm.group(1)) if rm else ''

            out.append({

                'vod_id': vid,

                'vod_name': _hdec(title.strip()),

                'vod_pic': _url(SITE['base'], pic) if pic else '',

                'type_name': '',

                'vod_remarks': remarks,

            })

        if any_hit:

            break

    return out


def home():

    html, _ = _http(SITE['base'] + SITE['home_path'])

    return _vod_list(html)


def _last_page(html, tid):
    """从分类页底部分页链接取真实末页(筛选后页数差异大: 76 vs 1254)"""
    try:
        nums = [int(x) for x in re.findall(r'/vodshow/[^"\']*?/page/(\d+)\.html', html)
                if str(x).isdigit()]
    except Exception:
        nums = []
    return max(nums) if nums else 1


def list_page_full(tid, page=1, extend=None):
    """返回 (列表, 总页数); 总页数优先取页面末页链接, 取不到回退当前页"""
    url = _list_url(tid, page, extend)

    html, _ = _http(url)

    vlist = _vod_list(html)

    pc = _last_page(html, tid) if html else page

    if pc < page:
        pc = page

    return vlist, pc


def list_page(tid, page=1, extend=None):

    return list_page_full(tid, page, extend)[0]


# ---------- 详情解析 ----------

def _field(html, name):

    m = re.search(r'module-info-item-title">\s*%s：\s*</span>\s*<div class="module-info-item-content">\s*(.*?)\s*</div>' % name, html, re.S)

    if m:

        return _clean(m.group(1)).rstrip('/')

    return ''


# ---------- 线路改名 + 固定排序 (2026-12-05 实测, 详见指南 #137) ----------
# 用户需求: 线路按「真实域名官方线路 > 分辨率高 > 缓冲比值低」优先排序,
# 线路名改成真实域名(采集站主域)。数据来自 2026-12-05 对 vid=40《我的山与海》
# 七条线路的实测(分辨率=SPS 实测宽度, 缓冲比=前3片下载耗时/EXTINF 时长, <1 流畅)。
# 排序键: (官方域名, 分辨率档, -缓冲比, 原序)。静态权重，详情页零延迟。
# 键 = 页面 tab 名(线路原始名); 值 = (展示域名, 官方域名?, 分辨率宽度, 缓冲比越低越好)
# 展示名 2026-12-14 由真实域名改为中文采集站名（#94：域名会轮换、站名不会）。
# 域名映射见 #137 实测：cmecloud=移动云(官方)、lfthirtytwo/lzcdn=量子、
# ryplay=如意、feifei=非凡、yzzy=优质、baofeng=暴风、jqqzx=本站交壳。
# playerContent 靠播放页 URL(id) 寻址、flag 仅作缓存键，改名不影响取流。
_JQ_LINE_WEIGHT = {
    'YD蓝光': ('移动云', 1, 1920, 0.90),            # 移动云官方 CDN, mp4 直链 206 可播
    'AC蓝光': ('剧圈本站', 0, 0, 9.0),              # 站端 PHP 故障, 只能交壳(#136) -> 沉底
    'BF备用': ('暴风资源', 0, 1920, 0.984),
    'FF备用': ('非凡资源', 0, 1920, 0.258),
    'YZ备用': ('优质资源', 0, 1920, 0.492),
    'RY备用': ('如意资源', 0, 2576, 0.431),
    'LZ备用': ('量子资源', 0, 2576, 0.067),
}


def _reorder_lines(vod):
    """把线路名改成真实域名并按静态实测权重排序; 任何异常保持原样"""
    try:
        from_s = str(vod.get('vod_play_from') or '').split('$$$')
        from_u = str(vod.get('vod_play_url') or '').split('$$$')
        if len(from_s) != len(from_u) or len(from_s) < 2:
            return vod
        pairs = []
        for i, name in enumerate(from_s):
            w = _JQ_LINE_WEIGHT.get(name)
            if w:
                disp, official, width, ratio = w
                pairs.append((-int(official), -int(width), float(ratio), i, disp, from_u[i]))
            else:
                # 未知线路(站点新增 tab): 真实域名拿不到就保留原名, 排在有权重线路之后
                pairs.append((0, 0, 9.0, i, name, from_u[i]))
        pairs.sort(key=lambda x: (x[0], x[1], x[2], x[3]))
        vod['vod_play_from'] = '$$$'.join(p[4] for p in pairs)
        vod['vod_play_url'] = '$$$'.join(p[5] for p in pairs)
    except Exception:
        pass
    return vod


def detail(vid):

    url = _url(SITE['base'], SITE['detail_path'].format(vid=vid))

    html, _ = _http(url)

    if not html:

        return None

    m = re.search(r'<h1[^>]*>\s*([^<]*?)\s*</h1>', html)

    title = _clean(m.group(1)) if m else vid

    pm = re.search(r'module-info-poster[^>]*>\s*<div[^>]*>\s*<div[^>]*>\s*<img[^>]*(?:data-original|src)="([^"]+)"', html)

    if not pm:

        pm = re.search(r'<img[^>]*class="[^"]*module-item-pic[^"]*"[^>]*(?:data-original|src)="([^"]+)"', html)

    pic = pm.group(1) if pm else ''

    dm = re.search(r'module-info-introduction[^>]*>\s*<p[^>]*>(.*?)</p>', html, re.S)

    desc = _clean(dm.group(1)) if dm else ''

    vod = {

        'vod_id': vid,

        'vod_name': title or vid,

        'vod_pic': _url(SITE['base'], pic) if pic else '',

        'type_name': _field(html, '类型'),

        'vod_actor': _field(html, '主演'),

        'vod_director': _field(html, '导演'),

        'vod_area': _field(html, '地区'),

        'vod_lang': _field(html, '语言'),

        'vod_year': _field(html, '年份'),

        'vod_remarks': _field(html, '更新') or _field(html, '集数'),

        'vod_content': desc,

    }

    # 线路名（tab 顺序）与播放列表块一一对应

    tabs = re.findall(r'data-dropdown-value="([^"]+)"', html)

    blocks = re.split(r'<div class="module-play-list">', html)[1:]

    play_from, play_url = [], []

    for i, b in enumerate(blocks):

        eps = re.findall(r'href="/play/(\d+-\d+-\d+\.html)"[^>]*>\s*<span>([^<]*?)</span>', b)

        if not eps:

            continue

        eps_urls = []

        for e in eps:

            name = _clean(e[1]) or ('第%d集' % (len(eps_urls) + 1))

            eps_urls.append((name, _url(SITE['base'], '/play/' + e[0])))

        fname = tabs[i] if i < len(tabs) and tabs[i] else '线路%d' % (len(play_from) + 1)

        play_from.append(fname)

        play_url.append('#'.join('%s$%s' % (e[0], e[1]) for e in eps_urls))

    vod['vod_play_from'] = '$$$'.join(play_from)

    vod['vod_play_url'] = '$$$'.join(play_url)

    # 2026-12-05: 线路改名真实域名 + 按实测(官方>分辨率>缓冲比)固定排序
    return _reorder_lines(vod)


# ---------- 播放解析 ----------

def _extract_player_json(html):

    """平衡括号提取 player_aaaa JSON 文本"""

    start = html.find('player_aaaa')

    if start < 0:

        return None

    jstart = html.find('{', start)

    if jstart < 0:

        return None

    depth = 0

    i = jstart

    while i < len(html):

        c = html[i]

        if c == '{':

            depth += 1

        elif c == '}':

            depth -= 1

            if depth == 0:

                break

        i += 1

    raw = html[jstart:i + 1]

    try:

        return json.loads(raw)

    except Exception:

        return None


def play(url):

    html, _ = _http(url, referer=SITE['base'])

    if not html:

        return {'parse': 1, 'url': url}

    j = _extract_player_json(html)

    if j:

        enc = j.get('url', '') or ''

        enc = enc.replace('\\/', '/')

        if enc:

            # 调解析接口拿二级加密串
            # 2026-12-05 修复：站端 api.php 随机返回「残缺」响应（enc2 长度 240 左右、
            # 解密后密文段空），约 40% 概率；完整响应长度 648+，可正常解出 http。
            # 实测 YZ/RY 单次成功率仅 ~60%，重试 3 次 ~94%、5 次 ~99%（单次 0.28s，
            # 最坏多 0.56s 可接受）。AC 线路则永远残缺（站端 PHP8 str_split(null) bug），
            # 重试无意义，靠 from 判断只试 1 次。
            api = _url(SITE['base'], SITE['api_path'])
            real = ''
            from_key = str(j.get('from', '') or '')
            _tries = 1 if from_key.lower() == 'ace' else 5
            for _t in range(_tries):
                jr, _ = _post_json(api, {'vid': enc}, referer=url)
                if jr and isinstance(jr, dict) and jr.get('code') == 200:
                    enc2 = (jr.get('data') or {}).get('url', '')
                    if enc2:
                        real = _sign(enc2)
                        if str(real or '').startswith('http'):
                            break

            if not str(real or '').startswith('http'):
                # 所有重试都拿不到 http → 回退到播放页 URL 交壳 WebView 解析（parse=1）
                return {'parse': 1, 'url': url}

            # real 已是 http（上面的重试循环保证）
            if _is_direct(real):

                # 2026-12-05：master m3u8 展开（YZ/RY 下发 96B 母清单，壳不递归→加载失败）
                return {'parse': 0, 'url': _expand_master(real, referer=url)}

            # 非直链则嗅探 m3u8/mp4，失败兜底 WebView

            h2, _ = _http(real, referer=url, timeout=8, retries=2)

            for pat in [r'(https?://[^"\'\s]+\.m3u8[^"\'\s]*)', r'(https?://[^"\'\s]+\.(?:mp4|flv|ts)[^"\'\s]*)']:

                mm = re.search(pat, h2)

                if mm:

                    return {'parse': 0, 'url': _expand_master(mm.group(1), referer=url)}

            # real 是有效 http 播放页时交壳解析；否则也回退到本页
            return {'parse': 1, 'url': real if str(real).startswith('http') else url}

    # 兜底：播放页内任意直链

    m3 = re.search(r'(https?://[^"\'\s]+\.m3u8[^"\'\s]*)', html)

    if m3:

        return {'parse': 0, 'url': _expand_master(m3.group(1), referer=url)}

    m4 = re.search(r'(https?://[^"\'\s]+\.(?:mp4|flv)[^"\'\s]*)', html)

    if m4:

        return {'parse': 0, 'url': m4.group(1)}

    return {'parse': 1, 'url': url}


# ---------- 搜索 ----------

def _search_suggest(wd):

    """maccms 联想接口兜底（搜索页被验证码保护）"""

    url = _url(SITE['base'], '/index.php/ajax/suggest') + '?wd=' + quote(wd) + '&mid=1'

    html, _ = _http(url)

    if not html:

        return []

    try:

        j = json.loads(html)

    except Exception:

        return []

    if not isinstance(j, dict) or j.get('code') != 1:

        return []

    out = []

    for it in j.get('list') or []:

        out.append({

            'vod_id': str(it.get('id', '')),

            'vod_name': it.get('name', ''),

            'vod_pic': it.get('pic', ''),

            'type_name': '',

            'vod_remarks': '',

        })

    return out


def search(key):

    wd = quote(key)

    url = _url(SITE['base'], SITE['search_path']) + '?' + SITE['search_key'] + '=' + wd

    html, _ = _http(url)

    if html and '系统安全验证' not in html:

        lst = _vod_list(html)

        if lst:

            return lst

    # 验证码或空结果 -> 联想接口兜底

    return _search_suggest(key)


# ============ OK影视 / TVBox 顶层标准接口 ============

def _class_list():

    return [{'type_id': tid, 'type_name': name} for tid, name in SITE['class']]


# ---------- 分类筛选 (2026-12-05 实测) ----------
# 站点分类页自带 module-class-item 筛选面板, 三～五组:
#   class(剧情/类型) / area(地区) / lang(语言, 仅综艺) / year(年份) / by(排序)
# URL 形态实测: /vodshow/{组}/{值}/.../id/{tid}/page/{pg}.html
#   多组可任意顺序叠加(美国+喜剧+score 实测生效); by 值是短码 time/hits/score;
#   年份段 year/{y} 放 id 前或后等价; 全部 = 省略该段。
# 各分类组的候选值不同(动漫地区仅3项/短剧无地区年份/综艺多语言), 故按 tid 列静态表。
_JQ_FILTERS = {
    'dianying': [
        ('class', '剧情', [('全部', ''), ('Netflix', 'Netflix'), ('喜剧', '喜剧'), ('爱情', '爱情'), ('恐怖', '恐怖'), ('动作', '动作'), ('科幻', '科幻'), ('剧情', '剧情'), ('战争', '战争'), ('犯罪', '犯罪'), ('动画', '动画'), ('奇幻', '奇幻'), ('武侠', '武侠'), ('冒险', '冒险'), ('枪战', '枪战'), ('悬疑', '悬疑'), ('惊悚', '惊悚'), ('古装', '古装'), ('历史', '历史'), ('家庭', '家庭'), ('同性', '同性'), ('运动', '运动'), ('儿童', '儿童'), ('经典', '经典'), ('青春', '青春'), ('文艺', '文艺'), ('微电影', '微电影'), ('纪录片', '纪录片'), ('网络电影', '网络电影')]),
        ('area', '地区', [('全部', ''), ('大陆', '大陆'), ('美国', '美国'), ('韩国', '韩国'), ('日本', '日本'), ('泰国', '泰国'), ('香港', '香港'), ('台湾', '台湾'), ('新加坡', '新加坡'), ('马来西亚', '马来西亚'), ('印度', '印度'), ('英国', '英国'), ('法国', '法国'), ('德国', '德国'), ('加拿大', '加拿大'), ('西班牙', '西班牙'), ('俄罗斯', '俄罗斯'), ('其它', '其它')]),
        ('year', '年份', [('全部', '')] + [(str(y), str(y)) for y in range(2026, 1979, -1)]),
        ('by', '排序', [('默认', ''), ('时间排序', 'time'), ('人气排序', 'hits'), ('评分排序', 'score')]),
    ],
    'juji': [
        ('class', '剧情', [('全部', ''), ('Netflix', 'Netflix'), ('爱情', '爱情'), ('言情', '言情'), ('都市', '都市'), ('家庭', '家庭'), ('战争', '战争'), ('喜剧', '喜剧'), ('古装', '古装'), ('武侠', '武侠'), ('偶像', '偶像'), ('历史', '历史'), ('悬疑', '悬疑'), ('科幻', '科幻'), ('冒险', '冒险'), ('惊悚', '惊悚'), ('犯罪', '犯罪'), ('运动', '运动'), ('恐怖', '恐怖'), ('剧情', '剧情'), ('奇幻', '奇幻'), ('纪录片', '纪录片'), ('灾难', '灾难'), ('动作', '动作')]),
        ('area', '地区', [('全部', ''), ('大陆', '大陆'), ('美国', '美国'), ('韩国', '韩国'), ('日本', '日本'), ('泰国', '泰国'), ('香港', '香港'), ('台湾', '台湾'), ('新加坡', '新加坡'), ('马来西亚', '马来西亚'), ('印度', '印度'), ('英国', '英国'), ('法国', '法国'), ('德国', '德国'), ('加拿大', '加拿大'), ('西班牙', '西班牙'), ('俄罗斯', '俄罗斯'), ('其它', '其它')]),
        ('year', '年份', [('全部', '')] + [(str(y), str(y)) for y in range(2026, 1979, -1)]),
        ('by', '排序', [('默认', ''), ('时间排序', 'time'), ('人气排序', 'hits'), ('评分排序', 'score')]),
    ],
    'dongman': [
        ('class', '剧情', [('全部', ''), ('Netflix', 'Netflix'), ('奇幻', '奇幻'), ('动作', '动作'), ('科幻', '科幻'), ('喜剧', '喜剧'), ('冒险', '冒险'), ('后宫', '后宫'), ('爱情', '爱情'), ('悬疑', '悬疑'), ('机战', '机战'), ('战争', '战争'), ('其他', '其他')]),
        ('area', '地区', [('全部', ''), ('大陆', '大陆'), ('日本', '日本'), ('美国', '美国')]),
        ('year', '年份', [('全部', '')] + [(str(y), str(y)) for y in range(2026, 1979, -1)]),
        ('by', '排序', [('默认', ''), ('时间排序', 'time'), ('人气排序', 'hits'), ('评分排序', 'score')]),
    ],
    'zongyi': [
        ('class', '剧情', [('全部', ''), ('Netflix', 'Netflix'), ('纪录片', '纪录片'), ('真人秀', '真人秀'), ('音乐', '音乐'), ('喜剧', '喜剧'), ('脱口秀', '脱口秀'), ('文化', '文化'), ('美食', '美食')]),
        ('area', '地区', [('全部', ''), ('大陆', '大陆'), ('美国', '美国'), ('韩国', '韩国'), ('日本', '日本'), ('香港', '香港'), ('台湾', '台湾'), ('印度', '印度'), ('英国', '英国'), ('法国', '法国'), ('德国', '德国'), ('加拿大', '加拿大'), ('西班牙', '西班牙'), ('俄罗斯', '俄罗斯'), ('其它', '其它')]),
        ('lang', '语言', [('全部', ''), ('国语', '国语'), ('英语', '英语'), ('粤语', '粤语'), ('闽南语', '闽南语'), ('韩语', '韩语'), ('日语', '日语'), ('其它', '其它')]),
        ('year', '年份', [('全部', ''), ('2026', '2026'), ('2025', '2025'), ('2024', '2024'), ('2023', '2023'), ('2022', '2022'), ('2021', '2021'), ('2020', '2020'), ('2019', '2019'), ('2018', '2018'), ('2017', '2017'), ('2016', '2016'), ('2015', '2015'), ('2014', '2014'), ('2013', '2013'), ('2012', '2012'), ('2011', '2011'), ('2010', '2010'), ('2009', '2009'), ('2008', '2008'), ('2007', '2007'), ('2006', '2006'), ('2005', '2005'), ('2004', '2004'), ('2003', '2003'), ('2002', '2002'), ('2001', '2001'), ('2000', '2000'), ('1990', '1990'), ('1980', '1980'), ('1970', '1970'), ('1960', '1960'), ('1950', '1950')]),
        ('by', '排序', [('默认', ''), ('时间排序', 'time'), ('人气排序', 'hits'), ('评分排序', 'score')]),
    ],
    'duanju': [
        ('class', '剧情', [('全部', ''), ('都市', '都市'), ('古装', '古装'), ('穿越', '穿越'), ('重生', '重生'), ('逆袭', '逆袭'), ('赘婿', '赘婿'), ('战神', '战神'), ('神医', '神医'), ('甜宠', '甜宠'), ('虐恋', '虐恋'), ('言情', '言情')]),
        ('by', '排序', [('默认', ''), ('时间排序', 'time'), ('人气排序', 'hits'), ('评分排序', 'score')]),
    ],
}


def _filters_for(tid):
    """把静态表转成壳要的 filters 结构: [{key, name, value:[{n, v}]}]"""
    return [{'key': k, 'name': name,
             'value': [{'n': n, 'v': v} for n, v in pairs]}
            for k, name, pairs in _JQ_FILTERS.get(str(tid), [])]


def _list_url(tid, page=1, extend=None):
    """按筛选项拼 /vodshow/{组}/{值}/.../id/{tid}/page/{pg}.html, 空值=全部省略"""
    segs = []
    ext = extend if isinstance(extend, dict) else {}
    for key in ('class', 'area', 'lang', 'year', 'by'):
        v = str(ext.get(key, '') or '').strip()
        if v:
            segs.append('%s/%s' % (key, quote(v)))
    if segs:
        path = '/vodshow/%s/id/%s/page/%s.html' % ('/'.join(segs), tid, page)
    else:
        path = SITE['list_path'].format(tid=tid, pg=page)
    return _url(SITE['base'], path)


def _pick_vid(raw):

    m = re.search(r'(\d+)', str(raw))

    return m.group(1) if m else str(raw)


try:
    from _playcache import PlayCache, SeqPrefetch
except Exception:
    PlayCache = SeqPrefetch = None



class Spider(_EngineSpider):

    def init(self, extend=""):
        # 播放结果缓存 + 集序链预取(秒切); _playcache 缺失时自动降级为原行为
        self._pc = PlayCache(ttl=300, maxsize=120) if PlayCache else None
        self._seq = SeqPrefetch(self._pc, max_inflight=2) if (SeqPrefetch and self._pc) else None

        pass

    def homeContent(self, filter=False):

        # filter=True 时给每个分类挂上筛选面板(静态表, 零请求)
        flt = {tid: _filters_for(tid) for tid, _n in SITE['class']} if filter else {}
        return {'class': _class_list(), 'filters': flt, 'list': home()}

    def homeVideoContent(self):

        return {'list': home()}

    def categoryContent(self, tid, pg, filter=False, extend=""):

        pg = int(pg) if str(pg).isdigit() else 1

        # 壳可能传 dict / JSON 字符串 / 空串, 统一成 dict(空=全部)
        ext = extend
        if isinstance(ext, str):
            try:
                ext = json.loads(ext) if ext.strip().startswith('{') else {}
            except Exception:
                ext = {}
        if not isinstance(ext, dict):
            ext = {}

        vlist, pc = list_page_full(tid, pg, ext)

        # 真实总页数(筛选后差异大), 便于壳显示正确页码; total 仍给估算值
        return {'page': pg, 'pagecount': pc, 'limit': 40, 'total': pc * 40, 'list': vlist}

    def detailContent(self, ids):

        raw = ids[0] if isinstance(ids, list) and ids else ids

        vid = _pick_vid(raw)

        vod = detail(vid)

        if self._seq is not None:
            for _ln, _uu in zip(str(vod.get("vod_play_from") or "").split("$$$"),
                              str(vod.get("vod_play_url") or "").split("$$$")):
                _chain = [x.split('$', 1)[1] if '$' in x else x for x in _uu.split('#') if x]
                if _chain:
                    self._seq.add_chain(_ln, _chain)
                    self._seq.schedule_next(self._resolve_play, _ln, _chain[0])
        return {'list': [vod]} if vod else {'list': []}

    def searchContent(self, key, quick=False, pg="1"):

        return {'list': search(key)}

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

        s = str(id).strip()

        if s.startswith('http'):

            return play(s)

        nums = re.findall(r'\d+', s)

        if len(nums) >= 3:

            u = _url(SITE['base'], SITE['play_path'].format(vid=nums[0], sid=nums[1], nid=nums[2]))

            return play(u)

        if nums:

            u = _url(SITE['base'], SITE['detail_path'].format(vid=nums[0]))

            return {'parse': 1, 'url': u}

        return {'parse': 1, 'url': s}


# 老式 catvod 兼容入口

def homeContent(filter=False):

    return Spider().homeContent(filter)


def homeVideoContent():

    return Spider().homeVideoContent()


def categoryContent(tid, pg, filter=False, extend=""):

    return Spider().categoryContent(tid, pg, filter, extend)


def detailContent(ids):

    return Spider().detailContent(ids)


def searchContent(key, quick=False, pg="1"):

    return Spider().searchContent(key, quick, pg)


def playerContent(flag, id, vipFlags):

    return Spider().playerContent(flag, id, vipFlags)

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

# ============ 播放线路后处理 ============
# 2026-10-31 起接入 _playlines(动态探测+>5条裁剪); 2026-12-05 改为剧圈专用
# 固定排序(见 _reorder_lines / _JQ_LINE_WEIGHT): 线路名已改真实域名, _playlines
# 按名字判档位全 0 且会裁掉 1 条(bf), 与用户「按实测排序」冲突, 故停用其排序,
# 只保留 _safe_api 的返回值兜底(鉴权失效页/异常不让壳崩溃)。排序在 detail() 内完成。
def _playlines_hook():
    try:
        import _safe_api
        _safe_api.install(Spider)
    except Exception:
        pass


_playlines_hook()
