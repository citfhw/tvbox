# -*- coding: utf-8 -*-
# ==================== 内联依赖 BEGIN (vendor_inline) ====================
# 本段由 D:/tmp/vendor_inline.py 自动生成，请勿手改。
# 作用：把 py/<模块>.py 原文注册进 sys.modules，等价于本地 import，
#      脚本可单文件搬走（缺同目录 .py 也能跑，功能不降级）。
# 涉及的模块：_codec, _playlines, _safe_api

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
=================================================
  刁民制作，仅供测试，测试完毕请于24小时删除。
=================================================

4K影视 TVBox / OK影视 / 影视仓 标准 Python 源。

站点: https://www.4kvms.org (Laravel + Tailwind + ArtPlayer)

特点:
1. 支持 首页/分类/搜索/详情/播放 全流程。
2. 图片直连加载（不走代理，确保分类栏出图）—— 学习星辰影视优点。
3. 多层级卡片解析，data-src 懒加载图片正确提取。
4. 底部筛选器: 支持地区、类型、年份、排序筛选。
5. 播放采用 wasmtime + WASM 直接提取 m3u8 直链（parse:0），无 Node.js 依赖。
   如果 wasmtime 不可用，回退到 parse:1 网页解析。
6. 实时抓取动态域名，防止网站更换域名。
7. 兼容 FongMi/TV (T3) & WebHomeTV / PeekPro (T4)。
"""

import sys
import json
import re
import base64
import time
import os
import tempfile
from urllib.parse import quote, urlencode, urlparse

sys.path.append('..')

try:
    from base.spider import Spider
except ImportError:
    import requests as rq

    class Spider:
        def fetch(self, url, headers=None, **kw):
            kw.pop('timeout', None)
            r = rq.get(url, headers=headers, timeout=15, **kw)
            r.encoding = 'utf-8'
            return r



class Spider(Spider):
    """
    4K影视 Spider
    Laravel + Tailwind + ArtPlayer, HTML 解析
    """

    # 默认域名（会被动态域名覆盖）
    host = 'https://www.4kvms.org'

    # 域名发布页（实时获取最新可用域名）
    _domain_portal = 'https://4kvm.site'

    # 已知备用域名列表（用于动态域名探测兜底）
    _known_domains = [
        'https://www.4kvms.org',
        'https://www.4kvms.com',
        'https://www.4kvm.org',
        'https://www.4kvm.cc',
        'https://www.4kvm.com',
        'https://www.4kvm.me',
        'https://www.4kvm.net',
        'https://www.4kvm.pro',
        'https://www.4kvm.top',
        'https://www.4kvm.tv',
    ]

    # 上次域名探测时间（每小时探测一次）
    _last_domain_check = 0
    _domain_cache_hours = 1

    header = {
        'User-Agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 '
                      '(KHTML, like Gecko) Chrome/120.0 Safari/537.36',
        'Accept': 'text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8',
        'Accept-Language': 'zh-CN,zh;q=0.9',
    }

    # 分类列表 (classify ID 对应 /filter?classify=X)
    classes = [
        {'type_name': '电影', 'type_id': '1'},
        {'type_name': '电视剧', 'type_id': '2'},
        {'type_name': '动漫', 'type_id': '3'}
    ]

    # 筛选器: 地区 (areas 参数对应 /filter?areas=X)
    _filter_area = [
        {'n': '全部', 'v': ''},
        {'n': '中国大陆', 'v': '52'},
        {'n': '中国香港', 'v': '14'},
        {'n': '中国台湾', 'v': '21'},
        {'n': '美国', 'v': '5'},
        {'n': '日本', 'v': '11'},
        {'n': '韩国', 'v': '12'},
        {'n': '英国', 'v': '30'},
        {'n': '法国', 'v': '6'},
        {'n': '加拿大', 'v': '32'},
        {'n': '泰国', 'v': '33'},
        {'n': '印度', 'v': '34'},
    ]

    # 筛选器: 类型 (types 参数)
    _filter_type = [
        {'n': '全部', 'v': ''},
        {'n': '剧情', 'v': '1'},
        {'n': '动作', 'v': '10'},
        {'n': '喜剧', 'v': '5'},
        {'n': '爱情', 'v': '6'},
        {'n': '科幻', 'v': '14'},
        {'n': '悬疑', 'v': '2'},
        {'n': '惊悚', 'v': '4'},
        {'n': '恐怖', 'v': '3'},
        {'n': '犯罪', 'v': '9'},
        {'n': '奇幻', 'v': '12'},
        {'n': '战争', 'v': '16'},
        {'n': '动画', 'v': '11'},
        {'n': '冒险', 'v': '18'},
        {'n': '家庭', 'v': '19'},
        {'n': '纪录', 'v': '20'},
        {'n': '古装', 'v': '27'},
        {'n': '灾难', 'v': '34'},
    ]

    # 筛选器: 年份 (years 参数)
    _filter_year = [
        {'n': '全部', 'v': ''},
        {'n': '2026', 'v': '1'},
        {'n': '2025', 'v': '3'},
        {'n': '2024', 'v': '4'},
        {'n': '2023', 'v': '56'},
        {'n': '2022', 'v': '13'},
        {'n': '2021', 'v': '2'},
        {'n': '2020', 'v': '6'},
        {'n': '2019', 'v': '8'},
        {'n': '2018', 'v': '9'},
        {'n': '2015-2010', 'v': '17'},
        {'n': '2009-2000', 'v': '23'},
        {'n': '更早', 'v': '24'},
    ]

    # 筛选器: 排序 (sort_by 参数)
    _filter_sort = [
        {'n': '最新上映', 'v': 'update_time'},
        {'n': '最受欢迎', 'v': 'hits'},
        {'n': '评分最高', 'v': 'score'},
    ]

    # ===================================================================
    #  动态域名探测
    # ===================================================================

    def _detect_domain(self):
        """实时探测最新可用域名"""
        now = time.time()
        # 每小时探测一次
        if now - self._last_domain_check < self._domain_cache_hours * 3600:
            return self.host

        self._last_domain_check = now

        # ★2026-12-02 提速: 原实现对 _known_domains 里 10 个域名逐个 _test_domain,
        #   每次 timeout=10 —— 域名池全死时最坏 110s, 而壳的搜索总超时只有 30s,
        #   换源时这一站就能把整个等待吃掉。实测 init 5.98s(搜索 0 条)。
        #   现在: 单次探测 3.5s + 整轮预算 5s, 超预算就先用当前 host 试,
        #   反正后面请求失败还会走 _last_domain_check=0 的强制重探。
        _t0 = time.time()
        _budget = 5.0

        # 方法1: 从域名发布页 https://4kvm.site 提取所有域名
        discovered = self._fetch_domains_from_portal()
        for domain in discovered:
            if time.time() - _t0 > _budget:
                return self.host
            if self._test_domain(domain):
                self.host = domain
                return self.host

        # 方法2: 从已知域名列表中探测可用的
        for domain in self._known_domains:
            if time.time() - _t0 > _budget:
                return self.host
            if self._test_domain(domain):
                self.host = domain
                return self.host

        # 方法3: 尝试当前 host 是否还能用
        if self._test_domain(self.host):
            return self.host

        return self.host

    def _fetch_domains_from_portal(self):
        """从域名发布页提取所有可用域名"""
        domains = []
        try:
            r = self.fetch(self._domain_portal, headers=self.header, timeout=4)
            text = r.text if hasattr(r, 'text') else r.content.decode('utf-8', errors='ignore')
            # 提取所有 4kvm 开头的域名
            found = re.findall(r'https?://(www\.4kv[a-z]+\.[a-z]+)', text, re.I)
            for d in found:
                full = 'https://' + d.lower()
                if full not in domains:
                    domains.append(full)
        except Exception:
            pass
        return domains

    def _test_domain(self, domain):
        """测试域名是否可访问且是4K影视站点"""
        try:
            r = self.fetch(domain, headers=self.header, timeout=3.5)
            text = r.text if hasattr(r, 'text') else r.content.decode('utf-8', errors='ignore')
            return r.status_code == 200 and ('4k' in text.lower() or '影视' in text or 'movie-card' in text)
        except Exception:
            return False

    # ===================================================================
    #  基础方法
    # ===================================================================

    def getName(self):
        return '4kvm在线影视'

    def init(self, extend=''):
        if isinstance(extend, list):
            self.extend = ''
        else:
            self.extend = extend or ''
        # 初始化时探测域名
        self._detect_domain()

    def isVideoFormat(self, url):
        return any(x in url for x in ['.m3u8', '.mp4', '.flv', '.avi', '.mkv'])

    def manualVideoCheck(self):
        return False

    def destroy(self):
        pass

    # ===================================================================
    #  请求封装
    # ===================================================================

    def _fetch_html(self, path):
        """获取页面 HTML，自动探测域名"""
        self._detect_domain()
        url = path if path.startswith('http') else self.host + path
        try:
            r = self.fetch(url, headers=self.header, timeout=15)
            text = r.text if hasattr(r, 'text') else r.content.decode('utf-8', errors='ignore')
            if r.status_code == 200:
                return text
            # 域名可能失效，刷新后重试
            self._last_domain_check = 0
            self._detect_domain()
            url = path if path.startswith('http') else self.host + path
            r = self.fetch(url, headers=self.header, timeout=15)
            return r.text if hasattr(r, 'text') else r.content.decode('utf-8', errors='ignore')
        except Exception:
            # 域名可能失效，刷新后重试
            self._last_domain_check = 0
            self._detect_domain()
            url = path if path.startswith('http') else self.host + path
            r = self.fetch(url, headers=self.header, timeout=15)
            return r.text if hasattr(r, 'text') else r.content.decode('utf-8', errors='ignore')

    # ===================================================================
    #  图片处理（学习星辰影视优点：直连不走代理）
    # ===================================================================

    def _wrap_pic(self, pic_url):
        """将图片 URL 处理为可直接加载的 URL（不走代理，加快加载速度）"""
        if not pic_url:
            return ''

        # 清理 URL
        pic_url = pic_url.strip()
        # 去掉引号
        if pic_url.startswith(('"', "'")) and pic_url.endswith(('"', "'")):
            pic_url = pic_url[1:-1]

        # HTML 实体解码
        pic_url = pic_url.replace('&amp;', '&')

        # 如果已经是代理 URL 或 localhost，直接返回
        if '127.0.0.1' in pic_url or 'proxy' in pic_url:
            return pic_url

        # 补全协议头
        if pic_url.startswith('//'):
            pic_url = 'https:' + pic_url
        elif not pic_url.startswith(('http://', 'https://')):
            # 相对路径，补全主域名
            if pic_url.startswith('/'):
                pic_url = self.host + pic_url
            else:
                pic_url = self.host + '/' + pic_url

        # 直接返回图片URL（不经过代理，加快加载速度，确保图片正常显示）
        return pic_url

    # ===================================================================
    #  首页
    # ===================================================================

    def homeContent(self, filter):
        """返回分类列表和筛选器配置"""
        filters = {}
        for c in self.classes:
            tid = c['type_id']
            filters[tid] = [
                {'key': 'areas', 'name': '地区', 'value': self._filter_area},
                {'key': 'types', 'name': '类型', 'value': self._filter_type},
                {'key': 'years', 'name': '年份', 'value': self._filter_year},
                {'key': 'sort_by', 'name': '排序', 'value': self._filter_sort},
            ]
        return {'class': self.classes, 'filters': filters}

    def homeVideoContent(self):
        try:
            html = self._fetch_html('/')
            vod_list = self._parse_cards(html)
            return {'list': vod_list[:30]}
        except Exception:
            return {'list': []}

    # ===================================================================
    #  分类内容
    # ===================================================================

    def categoryContent(self, tid, pg, filter, extend):
        try:
            pg = int(pg or 1)

            # 解析筛选器参数
            ext = {}
            if extend:
                if isinstance(extend, dict):
                    ext = extend
                elif isinstance(extend, str):
                    try:
                        ext = json.loads(extend)
                    except Exception:
                        ext = {}

            areas = ext.get('areas', '')
            types = ext.get('types', '')
            years = ext.get('years', '')
            sort_by = ext.get('sort_by', 'update_time')

            # 构建 /filter URL
            params = {}
            if tid:
                params['classify'] = tid
            if areas:
                params['areas'] = areas
            if types:
                params['types'] = types
            if years:
                params['years'] = years
            if sort_by:
                params['sort_by'] = sort_by
                params['order'] = 'desc'
            if pg > 1:
                params['page'] = pg

            url = '/filter?' + urlencode(params)
            html = self._fetch_html(url)
            vod_list = self._parse_cards(html)
            pagecount = self._parse_pagecount(html)

            return {
                'page': pg,
                'pagecount': pagecount,
                'limit': len(vod_list),
                'total': pagecount * 24 if pagecount < 999 else 99999,
                'list': vod_list,
            }
        except Exception:
            return {'page': pg, 'pagecount': 1, 'limit': 24, 'total': 0, 'list': []}

    def _parse_pagecount(self, html):
        """从分页 HTML 中解析总页数"""
        try:
            # 匹配 "第 X 页 / 共 Y 页" 格式
            m = re.search(r'共\s*(\d+)\s*页', html)
            if m:
                return int(m.group(1))
            # 找分页链接中的页码数字
            nums = re.findall(r'[?&]page=(\d+)', html)
            if nums:
                return max(int(n) for n in nums)
            # 如果有 "下一页" 链接
            if '下一页' in html or 'next' in html.lower():
                return 999
        except Exception:
            pass
        return 1

    # ===================================================================
    #  详情页
    # ===================================================================

    def detailContent(self, ids):
        try:
            vod_id = ids[0] if isinstance(ids, list) else str(ids)
            html = self._fetch_html('/play/%s' % vod_id)

            # 标题 - 从 <title> 提取
            vod_name = ''
            title_match = re.search(r'<title>(.*?)</title>', html, re.S)
            if title_match:
                vod_name = title_match.group(1).strip()
                vod_name = re.sub(r'\s*-\s*第\d+集.*$', '', vod_name)
                vod_name = re.sub(r'\s*-?\s*4k影视.*$', '', vod_name, flags=re.I)
                vod_name = re.sub(r'\s*-\s*4k.*$', '', vod_name, flags=re.I)

            # 从 og:title 提取更干净的标题
            og_title = re.search(r'property="og:title"\s+content="([^"]*)"', html)
            if og_title:
                og_name = og_title.group(1).strip()
                og_name = re.sub(r'\s*-\s*第\d+集.*$', '', og_name)
                if og_name:
                    vod_name = og_name

            # 描述
            vod_content = ''
            desc_m = re.search(r'<meta\s+name="description"\s+content="([^"]*)"', html)
            if desc_m:
                vod_content = desc_m.group(1)

            # 封面图
            vod_pic = ''
            og = re.search(r'<meta\s+property="og:image"\s+content="([^"]*)"', html)
            if og:
                vod_pic = og.group(1)
            if not vod_pic:
                poster_m = re.search(r'data-poster="([^"]*)"', html)
                if poster_m:
                    vod_pic = poster_m.group(1)
            vod_pic = self._wrap_pic(vod_pic)

            # 从 keywords 提取年份和类型
            # 格式: ,消失的人,2026,悬疑,惊悚,犯罪,中国大陆,汉语普通话,程伟豪
            vod_year = ''
            vod_class = ''
            vod_area = ''
            vod_director = ''
            kw_m = re.search(r'<meta\s+name="keywords"\s+content="([^"]*)"', html)
            if kw_m:
                keywords = kw_m.group(1)
                parts = [p.strip() for p in keywords.split(',')]
                if len(parts) > 1:
                    vod_year = parts[1] if re.match(r'\d{4}', parts[1]) else ''
                if len(parts) > 2:
                    type_parts = []
                    for p in parts[2:]:
                        if p in ('中国大陆', '中国香港', '中国台湾', '美国', '日本', '韩国', '英国',
                                 '法国', '加拿大', '泰国', '印度', '汉语普通话', '英语', '日语', '韩语'):
                            break
                        type_parts.append(p)
                    vod_class = ' '.join(type_parts[:4])

            # 从详情信息网格提取更准确的信息
            # 格式: <div class="col-span-1 text-gray-500">导演</div>\n<div class="col-span-2 text-gray-300">程伟豪</div>
            info_pairs = re.findall(
                r'<div class="col-span-1 text-gray-500">(.*?)</div>\s*<div class="col-span-2 text-gray-300">(.*?)</div>',
                html, re.S
            )
            for label, value in info_pairs:
                label = label.strip()
                value = re.sub(r'<[^>]+>', '', value).strip()
                if label == '导演':
                    vod_director = value
                elif label == '主演':
                    pass  # 可扩展
                elif label == '类型':
                    vod_class = value
                elif label == '地区':
                    vod_area = value
                elif label == '上映':
                    year_m = re.search(r'(20\d{2})', value)
                    if year_m:
                        vod_year = year_m.group(1)

            # 演员
            vod_actor = ''
            for label, value in info_pairs:
                if label.strip() == '主演':
                    vod_actor = re.sub(r'<[^>]+>', '', value).strip()
                    break

            # 提取选集
            # 结构: <a href="/play/xxx" @click.prevent="..." data-line="1" data-episode="1" dataid="36869" ...>
            #   <span ...>正片</span> 或 <span ...>1</span>
            # </a>
            # 注意: x-effect 属性值中包含 > 字符，不能用 [^>]*? 匹配属性间内容
            play_from_list = []
            play_url_list = []

            # 按线路分组
            line_eps = {}

            # 方法1: 使用 tempered greedy token 匹配 href 到 data 属性
            # (?:(?!</a>).)*? 确保不会跨越 </a> 边界
            ep_pattern = re.compile(
                r'href="(/play/[^"]+)"((?:(?!</a>).)*?)'
                r'data-line="(\d+)"\s+data-episode="(\d+)"\s+dataid="(\d+)"',
                re.S
            )
            ep_matches = ep_pattern.findall(html)

            for href, _gap, line, ep, dataid in ep_matches:
                if line not in line_eps:
                    line_eps[line] = []

                # 从 dataid 之后到 </a> 之间提取选集名称
                dataid_pos = html.find('dataid="%s"' % dataid)
                if dataid_pos >= 0:
                    end_pos = html.find('</a>', dataid_pos)
                    if end_pos < 0:
                        end_pos = dataid_pos + 500
                    ep_inner = html[dataid_pos:end_pos]
                    # 提取 span 内容
                    span_m = re.search(r'<span[^>]*>(.*?)</span>', ep_inner, re.S)
                    if span_m:
                        clean_name = re.sub(r'<[^>]+>', '', span_m.group(1)).strip()
                    else:
                        clean_name = ''
                else:
                    clean_name = ''

                if not clean_name:
                    clean_name = '第%s集' % ep
                # 格式: 选集名$dataid|/play/vod_slug
                # dataid 通过 | 传递，避免 playerContent 重复抓取页面获取 dataid
                line_eps[line].append('%s$%s|%s' % (clean_name, dataid, href))

            # 构建播放列表
            for line in sorted(line_eps.keys()):
                eps = line_eps[line]
                if eps:
                    play_from_list.append('线路%s' % line)
                    play_url_list.append('#'.join(eps))

            # 如果没有找到选集，至少返回当前播放链接
            if not play_from_list:
                play_from_list.append('4kvm在线影视')
                play_url_list.append('播放$/play/%s' % vod_id)

            vod = {
                'vod_id': vod_id,
                'vod_name': vod_name,
                'vod_pic': vod_pic,
                'type_name': vod_class or '4kvm在线影视',
                'vod_year': vod_year,
                'vod_area': vod_area,
                'vod_actor': vod_actor,
                'vod_director': vod_director,
                'vod_content': vod_content,
                'vod_remarks': '',
                'vod_play_from': '$$$'.join(play_from_list),
                'vod_play_url': '$$$'.join(play_url_list),
            }
            return {'list': [vod]}
        except Exception:
            return {'list': []}

    # ===================================================================
    #  搜索
    # ===================================================================

    def searchContent(self, key, quick, pg=1):
        try:
            pg = int(pg or 1)
            encoded_key = quote(key)
            search_path = '/search?q=%s' % encoded_key
            if pg > 1:
                search_path += '&page=%d' % pg
            html = self._fetch_html(search_path)
            vod_list = self._parse_cards(html)

            return {
                'list': vod_list[:30],
                'page': pg,
            }
        except Exception:
            return {'list': [], 'page': 1}

    def searchContentPage(self, key, quick, pg=1):
        return self.searchContent(key, quick, pg)

    # ===================================================================
    #  播放
    # ===================================================================

    # WASM 二进制缓存路径
    _wasm_binary_path = ''
    _wasm_cache_dir = ''

    def _get_wasm_binary(self, html=''):
        """下载并缓存 WASM 二进制文件。返回文件路径或 None。"""
        try:
            cache_dir = os.path.join(tempfile.gettempdir(), '4kvms_wasm')
            wasm_path = os.path.join(cache_dir, 'nbmovie_wasm_bg.wasm')

            # 检查缓存（文件存在且不超过7天）
            if os.path.exists(wasm_path) and (time.time() - os.path.getmtime(wasm_path) < 7 * 86400):
                self._wasm_binary_path = wasm_path
                self._wasm_cache_dir = cache_dir
                return wasm_path

            # 创建缓存目录
            try:
                os.makedirs(cache_dir, exist_ok=True)
            except Exception:
                pass

            # 从 HTML 中提取 WASM 二进制路径
            wasm_bg_url = ''
            if html:
                m = re.search(r'id="wasm-cfg"[^>]*\s+data-bg="([^"]+)"', html)
                if not m:
                    m = re.search(r'id="wasm-cfg"[^>]*data-bg="([^"]+)"', html)
                if m:
                    wasm_bg_url = m.group(1)

            if not wasm_bg_url:
                # 尝试从首页获取
                page_html = self._fetch_html('/')
                m = re.search(r'id="wasm-cfg"[^>]*data-bg="([^"]+)"', page_html)
                if m:
                    wasm_bg_url = m.group(1)

            if not wasm_bg_url:
                return None

            # 补全 URL
            if not wasm_bg_url.startswith('http'):
                wasm_bg_url = self.host + wasm_bg_url

            # 下载 WASM 二进制
            r = self.fetch(wasm_bg_url, headers=self.header, timeout=30)
            content = r.content if hasattr(r, 'content') else r.text.encode('utf-8')

            if not content or len(content) < 100:
                return None

            with open(wasm_path, 'wb') as f:
                f.write(content)

            self._wasm_binary_path = wasm_path
            self._wasm_cache_dir = cache_dir
            return wasm_path
        except Exception:
            return None

    def _wasm_build_play_url(self, dataid, vod_slug, quality, userlink, nb_st):
        """使用 wasmtime 执行 WASM build_play_url 函数，返回 API URL 字符串或 None。"""
        try:
            import wasmtime
        except ImportError:
            return None

        import struct

        wasm_path = self._wasm_binary_path
        if not wasm_path or not os.path.exists(wasm_path):
            wasm_path = self._get_wasm_binary()
        if not wasm_path or not os.path.exists(wasm_path):
            return None

        try:
            engine = wasmtime.Engine()
            store = wasmtime.Store(engine)

            with open(wasm_path, 'rb') as f:
                wasm_bytes = f.read()

            module = wasmtime.Module(engine, wasm_bytes)

            # JS 对象堆管理（模拟 wasm-bindgen 的对象引用表）
            heap = [None] * 1024
            heap.extend([None, None, True, False])
            heap_next = [len(heap)]
            undefined_sentinel = object()

            def add_heap(obj):
                if heap_next[0] == len(heap):
                    heap.append(len(heap) + 1)
                idx = heap_next[0]
                if isinstance(heap[idx], int):
                    heap_next[0] = heap[idx]
                else:
                    heap_next[0] = len(heap)
                heap[idx] = obj
                return idx

            def get_obj(idx):
                return heap[idx]

            def drop_obj(idx):
                if idx < 1028:
                    return
                heap[idx] = heap_next[0]
                heap_next[0] = idx

            def take_obj(idx):
                r = get_obj(idx)
                drop_obj(idx)
                return r

            # Mock DOM（模拟浏览器环境）
            class MockMeta:
                def __init__(self, content):
                    self.content = content

            class MockDocument:
                def getElementById(self, id_str):
                    if id_str == 'nb-st':
                        return MockMeta(nb_st)
                    if id_str == 'nb-plt':
                        return MockMeta(str(int(time.time() * 1000)))
                    return None

            mock_doc = MockDocument()
            mock_window = {'document': mock_doc}
            window_idx = add_heap(mock_window)

            # 共享状态（实例化后填充）
            state = {'memory': None, 'malloc': None}

            def read_string(ptr, length):
                return state['memory'].read(store, ptr, ptr + length).decode('utf-8')

            def write_string(s):
                encoded = s.encode('utf-8')
                ptr = state['malloc'](store, len(encoded), 1)
                state['memory'].write(store, encoded, ptr)
                return ptr, len(encoded)

            # 定义所有 WASM 导入函数
            i32 = wasmtime.ValType.i32()
            f64 = wasmtime.ValType.f64()

            def fn_is_undefined(a):
                return 1 if get_obj(a) is undefined_sentinel else 0

            def fn_throw(a, b):
                raise Exception(read_string(a, b))

            def fn_get_content(a, b):
                obj = get_obj(b)
                content = getattr(obj, 'content', '') if obj else ''
                encoded = content.encode('utf-8')
                ptr = state['malloc'](store, len(encoded), 1)
                state['memory'].write(store, encoded, ptr)
                state['memory'].write(store, struct.pack('<II', ptr, len(encoded)), a)

            def fn_get_document(a):
                obj = get_obj(a)
                if isinstance(obj, dict) and 'document' in obj:
                    return add_heap(obj['document'])
                if hasattr(obj, 'document'):
                    return add_heap(obj.document)
                return 0

            def fn_get_element_by_id(a, b, c):
                id_str = read_string(b, c)
                doc = get_obj(a)
                if doc is None:
                    return 0
                elem = doc.getElementById(id_str)
                return add_heap(elem) if elem else 0

            def fn_is_meta(a):
                return 1 if isinstance(get_obj(a), MockMeta) else 0

            def fn_is_window(a):
                return 1 if isinstance(get_obj(a), dict) else 0

            def fn_date_now():
                return float(int(time.time() * 1000))

            def fn_get_global():
                return add_heap(globals())

            def fn_get_globalthis():
                return add_heap(globals())

            def fn_get_self():
                return 0

            def fn_get_window():
                return window_idx

            def fn_clone(a):
                return add_heap(get_obj(a))

            def fn_drop(a):
                take_obj(a)

            mod_name = "./nbmovie_wasm_bg.js"
            func_defs = [
                ('__wbg___wbindgen_is_undefined_52709e72fb9f179c', fn_is_undefined, [i32], [i32]),
                ('__wbg___wbindgen_throw_6ddd609b62940d55', fn_throw, [i32, i32], []),
                ('__wbg_content_4373268a6f34e443', fn_get_content, [i32, i32], []),
                ('__wbg_document_c0320cd4183c6d9b', fn_get_document, [i32], [i32]),
                ('__wbg_getElementById_d1f25d287b19a833', fn_get_element_by_id, [i32, i32, i32], [i32]),
                ('__wbg_instanceof_HtmlMetaElement_07f78901e9785572', fn_is_meta, [i32], [i32]),
                ('__wbg_instanceof_Window_23e677d2c6843922', fn_is_window, [i32], [i32]),
                ('__wbg_now_16f0c993d5dd6c27', fn_date_now, [], [f64]),
                ('__wbg_static_accessor_GLOBAL_8adb955bd33fac2f', fn_get_global, [], [i32]),
                ('__wbg_static_accessor_GLOBAL_THIS_ad356e0db91c7913', fn_get_globalthis, [], [i32]),
                ('__wbg_static_accessor_SELF_f207c857566db248', fn_get_self, [], [i32]),
                ('__wbg_static_accessor_WINDOW_bb9f1ba69d61b386', fn_get_window, [], [i32]),
                ('__wbindgen_object_clone_ref', fn_clone, [i32], [i32]),
                ('__wbindgen_object_drop_ref', fn_drop, [i32], []),
            ]

            linker = wasmtime.Linker(engine)
            for name, fn, params, results in func_defs:
                linker.define(store, mod_name, name, wasmtime.Func(store, wasmtime.FuncType(params, results), fn))

            instance = linker.instantiate(store, module)
            exports = instance.exports(store)

            state['memory'] = exports["memory"]
            state['malloc'] = exports["__wbindgen_export"]

            build_play_url = exports["build_play_url"]
            stack_pointer = exports["__wbindgen_add_to_stack_pointer"]
            free_func = exports["__wbindgen_export3"]

            # 调用 build_play_url 生成签名 API URL
            retptr = stack_pointer(store, -16)
            p0, l0 = write_string(dataid)
            p1, l1 = write_string(vod_slug)
            p2, l2 = write_string(quality)
            p3, l3 = write_string(userlink)

            build_play_url(store, retptr, p0, l0, p1, l1, p2, l2, p3, l3)

            r0, r1 = struct.unpack('<ii', state['memory'].read(store, retptr, retptr + 8))
            api_url = read_string(r0, r1)

            stack_pointer(store, 16)
            free_func(store, r0, r1, 1)

            return api_url
        except Exception:
            return None

    def _extract_m3u8_wasm(self, vod_slug, dataid, nb_st, userlink, html=''):
        """
        使用 wasmtime + WASM 提取 m3u8 直链。
        如果 wasmtime 不可用或提取失败，返回 None。
        """
        try:
            # 确保 WASM 二进制可用
            if not self._wasm_binary_path or not os.path.exists(self._wasm_binary_path):
                wasm_path = self._get_wasm_binary(html)
                if not wasm_path:
                    return None

            # 尝试多个画质
            for quality in ['1080', '720', '540', '360', '']:
                api_url = self._wasm_build_play_url(dataid, vod_slug, quality, userlink, nb_st)
                if not api_url:
                    continue

                full_url = self.host + api_url

                # 请求 API 获取 m3u8
                api_headers = {
                    'User-Agent': self.header['User-Agent'],
                    'Referer': self.host + '/play/' + vod_slug,
                    'Accept': 'application/json, text/plain, */*',
                    'X-Requested-With': 'XMLHttpRequest',
                }

                r = self.fetch(full_url, headers=api_headers, timeout=15)
                text = r.text if hasattr(r, 'text') else r.content.decode('utf-8', errors='ignore')

                try:
                    data = json.loads(text)
                    if data.get('code') == 200 and data.get('data', {}).get('quality_urls'):
                        urls = [q for q in data['data']['quality_urls'] if q.get('url') and q['url'] != '1']
                        if urls:
                            return urls[0]['url']
                except Exception:
                    continue

            return None
        except Exception:
            return None

    def playerContent(self, flag, id, vipFlags):
        """
        播放解析。
        优先通过 wasmtime + WASM 提取 m3u8 直链（parse:0 直播）。
        如果 wasmtime 不可用，回退到 parse:1 网页解析。
        """
        try:
            play_id = str(id or '')

            # 解析 vod_slug
            vod_slug = ''
            if '/play/' in play_id:
                slug_m = re.search(r'/play/([a-zA-Z0-9]+)', play_id)
                if slug_m:
                    vod_slug = slug_m.group(1)
            elif play_id.startswith('http'):
                slug_m = re.search(r'/play/([a-zA-Z0-9]+)', play_id)
                if slug_m:
                    vod_slug = slug_m.group(1)
            else:
                vod_slug = play_id

            # 处理 dataid|/play/vod_slug 格式（detailContent 传入）
            dataid = ''
            if '|' in play_id:
                parts = play_id.split('|', 1)
                dataid = parts[0]
                remaining = parts[1] if len(parts) > 1 else ''
                # 从 remaining 中提取 vod_slug
                slug_m = re.search(r'/play/([a-zA-Z0-9]+)', remaining)
                if slug_m:
                    vod_slug = slug_m.group(1)
                elif remaining:
                    vod_slug = remaining

            if not vod_slug:
                return {}

            # 获取播放页 HTML，提取所有必要参数
            html = self._fetch_html('/play/%s' % vod_slug)

            # 提取 dataid
            if not dataid:
                did_m = re.search(r'dataid="(\d+)"', html)
                if did_m:
                    dataid = did_m.group(1)

            # 提取 nb-st（服务器时间戳）
            nb_st = ''
            nb_st_m = re.search(r'id="nb-st"\s+content="([^"]+)"', html)
            if nb_st_m:
                nb_st = nb_st_m.group(1)

            # 提取 userlink（访问令牌）
            userlink = '0'
            userlink_m = re.search(r"userlink:'([^']+)'", html)
            if userlink_m:
                userlink = userlink_m.group(1)

            # 尝试通过 WASM 提取 m3u8 直链
            if dataid and nb_st:
                m3u8 = self._extract_m3u8_wasm(vod_slug, dataid, nb_st, userlink, html)
                if m3u8:
                    return {
                        'parse': 0,
                        'url': m3u8,
                        'header': {
                            'User-Agent': self.header['User-Agent'],
                            'Referer': self.host + '/',
                        },
                    }

            # 回退: parse:1 网页解析
            if play_id.startswith('/play/'):
                url = self.host + play_id
            elif play_id.startswith('http'):
                url = play_id
            else:
                url = self.host + '/play/' + vod_slug

            return {
                'parse': 1,
                'url': url,
                'header': {
                    'User-Agent': self.header['User-Agent'],
                    'Referer': self.host + '/',
                },
            }
        except Exception:
            return {}

    # ===================================================================
    #  本地代理 (图片代理) - 保留备用
    # ===================================================================

    def localProxy(self, param):
        """本地代理: 处理图片加载（备用，正常不走代理）"""
        try:
            if isinstance(param, str):
                from urllib.parse import parse_qs
                param_dict = parse_qs(param)
            else:
                param_dict = param

            do = param_dict.get('do', '')
            if isinstance(do, list):
                do = do[0] if do else ''

            if do == 'img':
                url = param_dict.get('url', '')
                if isinstance(url, list):
                    url = url[0] if url else ''

                if url:
                    try:
                        url = base64.urlsafe_b64decode(url).decode('utf-8')
                    except Exception:
                        pass

                    if url:
                        headers = {
                            'User-Agent': self.header['User-Agent'],
                            'Referer': self.host + '/',
                            'Accept': 'image/webp,image/apng,image/*,*/*;q=0.8',
                        }
                        r = self.fetch(url, headers=headers, timeout=15)
                        content_type = ''
                        if hasattr(r, 'headers'):
                            ct = r.headers.get('Content-Type', '')
                            if ct and 'image' in ct:
                                content_type = ct
                        if not content_type:
                            if '.png' in url:
                                content_type = 'image/png'
                            elif '.webp' in url:
                                content_type = 'image/webp'
                            elif '.gif' in url:
                                content_type = 'image/gif'
                            else:
                                content_type = 'image/jpeg'
                        content = r.content if hasattr(r, 'content') else r.text.encode('utf-8')
                        return [200, content_type, content, {}]
        except Exception:
            pass
        return [404, 'text/plain', '', {}]

    # ===================================================================
    #  卡片解析（学习星辰影视优点：多层级回退，data-src 懒加载支持）
    # ===================================================================

    def _parse_cards(self, html):
        """解析视频卡片列表 - 针对 4kvms Tailwind CSS 结构"""
        vod_list = []
        seen = set()

        # 方法1: 匹配 movie-card 结构 (首页/分类页)
        # <div class="...movie-card..." data-vod-id="xxx">
        #   <div ...><a href="/play/xxx"><div><img data-src="图片URL" alt="标题"></div><h3>标题</h3></a></div>
        #   <div ...>hover预览...</div>
        # </div>
        card_opens = list(re.finditer(
            r'<div[^>]*class="[^"]*movie-card[^"]*"[^>]*data-vod-id="([^"]*)"',
            html
        ))

        for i, m in enumerate(card_opens):
            vid = m.group(1)
            if vid in seen:
                continue
            seen.add(vid)

            # 取当前卡片到下一卡片之间的内容（或最多3000字符）
            start = m.end()
            if i + 1 < len(card_opens):
                end = card_opens[i + 1].start()
            else:
                end = min(start + 3000, len(html))
            inner = html[start:end]

            # 提取标题 - 从第一个 h3 或 alt 属性
            name = ''
            h3_m = re.search(r'<h3[^>]*>(.*?)</h3>', inner, re.S)
            if h3_m:
                name = re.sub(r'<[^>]+>', '', h3_m.group(1)).strip()
            if not name:
                alt_m = re.search(r'alt="([^"]*)"', inner)
                if alt_m:
                    name = alt_m.group(1).strip()

            # 提取海报图片 - 第一个非占位图的 data-src
            pic_url = ''
            for ds_m in re.finditer(r'data-src="([^"]+)"', inner):
                url = ds_m.group(1)
                if 'placeholder' not in url and 'static/images' not in url:
                    pic_url = url
                    break

            # 提取备注 (评分/年份)
            remark = ''
            # 评分: <span class="text-green-500 font-bold">7.2</span>
            score_m = re.search(r'text-green-500[^>]*>([^<]+)', inner)
            if score_m:
                score = score_m.group(1).strip()
                if score and score.replace('.', '').isdigit():
                    remark = score
            # 年份
            if not remark:
                year_m = re.search(r'text-gray-400[^>]*>(20\d{2})', inner)
                if year_m:
                    remark = year_m.group(1)

            pic_url = self._wrap_pic(pic_url)

            vod_list.append({
                'vod_id': vid,
                'vod_name': name,
                'vod_pic': pic_url,
                'vod_remarks': remark,
            })

        # 方法2: 搜索结果页结构 (<div class="group relative"> + <a href="/play/xxx">)
        if not vod_list:
            # 匹配 <a href="/play/xxx" class="block"> 后面的 img data-src 和标题
            # 结构: <div class="group relative">
            #   <a href="/play/xxx" class="block">
            #     <div ...><img data-src="..." alt="标题" ...></div>
            #   </a>
            #   <h3>标题</h3> 或 <a href="/play/xxx"><h3>标题</h3></a>
            # </div>
            search_pattern = re.compile(
                r'<a\s+href="(/play/([a-zA-Z0-9]+))"\s+class="block">',
                re.S
            )
            search_matches = list(search_pattern.finditer(html))

            for i, m in enumerate(search_matches):
                href = m.group(1)
                vid = m.group(2)
                if vid in seen:
                    continue
                seen.add(vid)

                # 取当前链接到下一链接之间的内容
                start = m.end()
                if i + 1 < len(search_matches):
                    end = search_matches[i + 1].start()
                else:
                    end = min(start + 1500, len(html))
                inner = html[start:end]

                # 提取标题
                name = ''
                alt_m = re.search(r'alt="([^"]*)"', inner)
                if alt_m:
                    name = alt_m.group(1).strip()
                if not name:
                    h3_m = re.search(r'<h3[^>]*>(.*?)</h3>', inner, re.S)
                    if h3_m:
                        name = re.sub(r'<[^>]+>', '', h3_m.group(1)).strip()

                # 提取图片
                pic_url = ''
                ds_m = re.search(r'data-src="([^"]+)"', inner)
                if ds_m:
                    url = ds_m.group(1)
                    if 'placeholder' not in url and 'static/images' not in url:
                        pic_url = url
                if not pic_url:
                    src_m = re.search(r'<img[^>]*src="([^"]+)"', inner)
                    if src_m:
                        url = src_m.group(1)
                        if 'placeholder' not in url and 'static/images' not in url:
                            pic_url = url

                # 提取备注 (年份)
                remark = ''
                year_m = re.search(r'>(20\d{2})<', inner)
                if year_m:
                    remark = year_m.group(1)

                pic_url = self._wrap_pic(pic_url)

                vod_list.append({
                    'vod_id': vid,
                    'vod_name': name or vid,
                    'vod_pic': pic_url,
                    'vod_remarks': remark,
                })

        # 方法3: 最宽松的匹配 - 直接找 /play/ 链接 + 附近图片
        if not vod_list:
            pattern3 = re.compile(r'href="/play/([a-zA-Z0-9]+)"', re.S)
            matches3 = list(pattern3.finditer(html))
            for i, m in enumerate(matches3):
                vid = m.group(1)
                if vid in seen:
                    continue
                seen.add(vid)

                start = max(0, m.start() - 200)
                if i + 1 < len(matches3):
                    end = matches3[i + 1].start()
                else:
                    end = min(m.end() + 800, len(html))
                context = html[start:end]

                name = ''
                alt_m = re.search(r'alt="([^"]*)"', context)
                if alt_m:
                    name = alt_m.group(1).strip()

                pic_url = ''
                ds_m = re.search(r'data-src="([^"]+)"', context)
                if ds_m:
                    url = ds_m.group(1)
                    if 'placeholder' not in url and 'static/images' not in url:
                        pic_url = url

                pic_url = self._wrap_pic(pic_url)

                vod_list.append({
                    'vod_id': vid,
                    'vod_name': name or vid,
                    'vod_pic': pic_url,
                    'vod_remarks': '',
                })

        return vod_list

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
