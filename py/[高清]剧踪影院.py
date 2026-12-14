#!/usr/bin/env python3
# -*- coding: utf-8 -*-
# ==================== 内联依赖 BEGIN (vendor_inline) ====================
# 本段由 D:/tmp/vendor_inline.py 自动生成，请勿手改。
# 作用：把 py/<模块>.py 原文注册进 sys.modules，等价于本地 import，
#      脚本可单文件搬走（缺同目录 .py 也能跑，功能不降级）。
# 涉及的模块：_codec, _playcache, _playlines, _safe_api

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
剧踪影院（juzong01.me / juzong02.me / juzong.me）TVBox 本地 PY 源

===========================================================================
站点
===========================================================================
苹果CMS 变体 + stui 模板，自定义路由。发布页 https://juzong.vip 给出域名池：
  主用 juzong01.me / 备用 juzong02.me / 失效 juzong.me
→ 首页弹窗原文「以往的域名都已失效…务必收藏发布页」→ 域名会换，所以这里多域探活。

URL 结构（实测）
  分类   /vodshow/{tid}-{地区}-{排序}---------{年份}/        42 条/页
  分页   /vodshow/1-----------/page/2/
  详情   /voddetail/{id}/
  播放   /vodplay/{id}-{线路}-{集}/
  搜索   /vodsearch/{关键词}-------------/page/{N}/
  ※ 导航里的 /vodtype/{id}/ 也能开，但它不带筛选；统一用 /vodshow/。

★ 必须带 Referer：不带时任何页面只返回 120 字节空壳（nginx 层拦的），
  带了才返回完整页面。这是这个站最容易踩的坑——症状是"全站都是空的"。

===========================================================================
播放：能拿到真实直链（本源最大的价值点）
===========================================================================
播放器不在本站，在 https://jzpic.ok1333.cn ，三步：

  ① /vodplay/{id}-{sid}-{nid}/  → 页面里 var player_data={"url":"juzong1-91da-gupR…","from":"dujiarbx"}
     注意 encrypt=0，那个串不是标准 URL，是给播放器域换真实地址的凭证
  ② https://jzpic.ok1333.cn/?url=<①的url>&name=…&ep=…
     → 页面里 window.WGART_PARSE_TOKEN="1792695643.4c440d0c…."（每次不同）
  ③ https://jzpic.ok1333.cn/wgart/api.php?action=try_json_api
       &video_url=<①的url>&parse_token=<②的token>
     → {"success":true,"data":{"url":"https://lf26-csp-sign.bytetos.com/…mp4?x-expires=…"}}

★ ③ 不带 parse_token 直接 403「无权访问受保护接口」——token 必须现取。
★ 直链带 x-expires，有时效，**不能长缓存**。
★ 不是每条线路都能解：实测 sid=1(dujiarbx/juzong1) 成功，sid=5(dujiarb3/juzong3) 返回
  「所有JSON接口均解析失败」。所以解析失败要**降级 parse=1 丢播放页**给 WebView 兜底。

===========================================================================
筛选（全部实测对比基线 id 序列，均真生效）
===========================================================================
  /vodshow 共 12 段，1=tid 2=地区(URL编码) 3=排序(time/hits) … 12=年份
  地区/年份/排序单独和组合都验证了与基线不同 → 三项都下发。
  类型不进 filters：站点把类型当作 tid（换类型就是换分类），不是附加参数。
"""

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
import requests
import urllib3
try:
    urllib3.disable_warnings()
except Exception:
    pass
from urllib.parse import quote

UA = ('Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 '
      '(KHTML, like Gecko) Chrome/126.0.0.0 Safari/537.36')

HOSTS = [
    'https://www.juzong01.me',
    'https://www.juzong02.me',
    'https://www.juzong.me',
]
PLAYER = 'https://jzpic.ok1333.cn'

# 兜底分类（type_id 就是 /vodshow/ 的第一段 tid）
STATIC_CATS = [
    ('电影', '1'), ('剧集', '2'), ('综艺', '3'), ('动漫', '4'),
    ('动作片', '6'), ('喜剧片', '7'), ('爱情片', '8'), ('科幻片', '9'),
    ('恐怖片', '10'), ('剧情片', '11'), ('战争片', '12'), ('犯罪片', '22'),
    ('动画片', '23'), ('国产剧', '13'), ('港台剧', '14'), ('日韩剧', '15'),
    ('欧美剧', '16'), ('海外剧', '20'),
]

# 线路 from → 显示名（抄自 /static/js/playerconfig.js 的 player_list）

AREA_VALS = [('全部', ''), ('大陆', '大陆'), ('香港', '香港'), ('台湾', '台湾'),
             ('美国', '美国'), ('法国', '法国'), ('英国', '英国'), ('日本', '日本'),
             ('韩国', '韩国'), ('德国', '德国'), ('泰国', '泰国'), ('印度', '印度'),
             ('意大利', '意大利'), ('西班牙', '西班牙'), ('加拿大', '加拿大'), ('其他', '其他')]
BY_VALS = [('默认', ''), ('最新更新', 'time'), ('最近热播', 'hits')]
YEAR_VALS = [('全部', '')] + [(str(y), str(y)) for y in range(2026, 1989, -1)]

PAGE_SIZE = 42          # 分类页每页去重后条数（stui-vodlist 网格布局）
SEARCH_SIZE = 12        # ★ 搜索页是另一种布局（stui-vodlist__media 列表），每页只有 12 条。
                        #   用 PAGE_SIZE 去判断"是否到底"会让搜索永远停在 1 页。
TOKEN_TTL = 20         # parse_token 缓存时长（秒）。解析壳每次进页现签、绑定当次 url，
                       # 旧值 300 会跨集串用 + 用过期 token → 403；20s 只覆盖同集预取。

def _txt(s):
    if not s:
        return ''
    s = re.sub(r'<[^>]+>', ' ', s)
    s = (s.replace('&nbsp;', ' ').replace('&amp;', '&')
          .replace('&quot;', '"').replace('&#8211;', '-'))
    return re.sub(r'\s+', ' ', s).strip()

def _grp(key, name, vals):
    return {'key': key, 'name': name,
            'value': [{'n': n, 'v': v} for n, v in vals]}


class Spider(Spider):

    def __init__(self):
        self.host = HOSTS[0]
        self.s = requests.Session()
        self.s.headers.update({
            'User-Agent': UA,
            'Accept': 'text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8',
            'Accept-Language': 'zh-CN,zh;q=0.9',
        })
        self._cache = {}
        self._tok_cache = ('', 0)
        self._tok_map = {}            # play_url -> (token, ts)，按密文分集缓存
        self._verify_noref = True     # 直链验真结果：是否不能带 Referer（热播② CDN 拒绝 Referer）
        self._cls = None
        self._lock = threading.Lock()
        # 播放缓存(短TTL) + 集序链预取(秒切下一集)
        # ★ 2026-12-14: 热播② 直链带 auth_key 短时效签名, 旧 120s 缓存会命中过期链→403。
        #   25s 仍覆盖「秒切下一集」预取窗口, 但不会把过期签名留太久。
        self._pc = PlayCache(ttl=25, maxsize=80) if PlayCache else None
        self._seq = SeqPrefetch(self._pc, per_vod=150, maxsize=800, ttl=3600, max_inflight=2) if (SeqPrefetch and self._pc) else None

    # ---------- 基础 ----------

    def getName(self):
        return '剧踪影院'

    def init(self, extend=''):
        m = re.search(r'host\s*[=:]\s*["\']?(https?://[^\s"\',;]+)', extend or '')
        if m:
            self.host = m.group(1).rstrip('/')
            self._host_ready = True
            return
        # ★ 懒加载：_pick_host() 要探活主域 + 并发探镜像（实测 2.5s），TVBox 启动会对
        #   每个源跑 init。改为首次请求时才解析（_ensure_host）。
        self._host_ready = False

    def _ensure_host(self):
        """首次请求前才解析真域名（幂等）。★ 必须在拼 URL 之前调用。"""
        if getattr(self, '_host_ready', False):
            return self.host
        self._host_ready = True           # 先置位，防重入
        try:
            alive = self._pick_host()
            if alive:
                self.host = alive
        except Exception:
            pass
        return self.host

    def destroy(self):
        try:
            self.s.close()
        except Exception:
            pass

    def isVideoFormat(self, url):
        return False

    def manualVideoCheck(self):
        return False

    # ---------- 网络 ----------

    def _ok(self, u, timeout=6):
        """探活。
        ★ 三重坑，必须全防：
          1. 不带 Referer → 返回 120 字节空壳（但状态码是 200）
          2. WAF 挑战 → 首次 403 并下发 cookie，重请求才通（session 会自动带）
          3. 备用域 juzong02.me 是**跳转页**（页面里写着 targetUrl=juzong01.me），
             只有 3897 字节且不含任何条目 → 不能只看"含 juzong 字样"就判通过"""
        try:
            txt = self._get(u + '/', timeout=timeout, referer=u + '/', tries=2)
            return '/voddetail/' in txt or 'stui-vodlist__thumb' in txt
        except Exception:
            return False

    def _pick_host(self):
        """主域优先，挂了才并发探镜像（避免随机落到已失效的域上）"""
        if self._ok(HOSTS[0], 6):
            return HOSTS[0]
        box = {}

        def work(u):
            if box.get('ok'):
                return
            if self._ok(u, 6):
                box.setdefault('ok', u)

        ths = [threading.Thread(target=work, args=(u,), daemon=True) for u in HOSTS[1:]]
        for t in ths:
            t.start()
        dl = time.time() + 8
        while time.time() < dl:
            if box.get('ok'):
                break
            if not any(t.is_alive() for t in ths):
                break
            for t in [x for x in ths if x.is_alive()]:
                t.join(0.15)
        return box.get('ok') or ''

    def _get(self, path, timeout=15, referer=None, tries=3, min_len=1500):
        """★ 三个拦截都得绕：
          1. 不带 Referer → 整站返回 120 字节空壳（状态码仍是 200）
          2. WAF cookie 挑战 → 首次请求 403 + Set-Cookie，浏览器靠
             `<script>window.location.href="/"</script>` 重新加载过关。
             requests 的 session 会自动收下 cookie，所以**照原 URL 再请求一次**即可通过。
          3. 抽风短页 → 偶发返回 1000 字节出头的中间页（正常页都 15KB+），
             不能因为它是 200 就当成功，否则列表会是空的。
             → 403 / 空壳 / 过短一律重试。"""
        url = path if path.startswith('http') else (self.host + path)
        hdr = {'Referer': referer or self.host + '/'}
        best = ''
        for i in range(tries):
            try:
                r = self.s.get(url, timeout=timeout, verify=False, headers=hdr)
                if r.status_code == 200:
                    r.encoding = r.apparent_encoding or 'utf-8'
                    if len(r.text) >= min_len:
                        return r.text
                    if len(r.text) > len(best):
                        best = r.text
                # cookie 已进 session，下一次就带上了
                time.sleep(0.35 if i == 0 else 0.6)
            except Exception:
                time.sleep(0.4 + 0.4 * i)
        return best if len(best) >= 500 else ''

    def _cache_get(self, k):
        v = self._cache.get(k)
        if v and time.time() < v[0]:
            return v[1]
        return None

    def _cache_set(self, k, v, ttl=300):
        if len(self._cache) > 120:
            self._cache.clear()
        self._cache[k] = (time.time() + ttl, v)

    # ---------- 列表解析 ----------

    def _cards(self, html):
        """a.stui-vodlist__thumb：href=/voddetail/{id}/ title=片名
        data-original=封面，.pic-text=备注（完结/更新至N集）
        ★ 同一条目在页面里出现 2 次，必须按 id 去重"""
        out, seen = [], set()
        if not html:
            return out
        # ★ class 可能带前后缀: 列表页是 "stui-vodlist__thumb lazyload"，
        #   搜索页是 "v-thumb stui-vodlist__thumb lazyload" —— 只认子串，别写死开头
        for m in re.finditer(r'<a\s[^>]*class="[^"]*stui-vodlist__thumb[^"]*"[^>]*>', html):
            tagv = m.group(0)
            hm = re.search(r'\bhref="([^"]*?/voddetail/(\d+)/?)"', tagv)
            if not hm:
                continue
            vid = hm.group(2)
            if vid in seen:
                continue
            seen.add(vid)
            tm = re.search(r'\btitle="([^"]*)"', tagv)
            im = re.search(r'\bdata-original="([^"]+)"', tagv)
            if not im:
                im = re.search(r'\bsrc="([^"]+)"', tagv)
            # 备注在紧随其后的 <span class="pic-text">
            seg = html[m.end():m.end() + 260]
            pm = re.search(r'<span class="pic-text[^"]*"[^>]*>(.*?)</span>', seg, re.S)
            out.append({
                'vod_id': vid,
                'vod_name': _txt(tm.group(1)) if tm else '',
                'vod_pic': (im.group(1) if im else '').strip(),
                'vod_remarks': _txt(pm.group(1)) if pm else '',
            })
        return out

    @staticmethod
    def _pagecount(html, page, got):
        """本页不足一页 → 到底，收敛到当前页；
        否则给 page+1 让壳能继续翻（站点分页控件没有总页数，只能这样）"""
        if not html or got < PAGE_SIZE:
            return page
        nums = [int(x) for x in re.findall(r'/page/(\d+)/', html)]
        return max(page + 1, max(nums) if nums else 0)

    # ---------- 分类 ----------

    def _classes(self):
        if self._cls:
            return self._cls
        cats = []
        html = self._get('/')
        if html:
            for m in re.finditer(r'href="(/vodtype/(\d+)/)"[^>]*>\s*([^<]{1,12})\s*<', html):
                tid, name = m.group(2), _txt(m.group(3))
                if name and tid not in [c[1] for c in cats]:
                    cats.append((name, tid))
        # 动态取到太少就用静态表（发布页换域名时导航可能在，取不到说明页面结构变了）
        self._cls = cats if len(cats) >= 4 else list(STATIC_CATS)
        return self._cls

    def _filters(self, cls):
        groups = [_grp('area', '地区', AREA_VALS),
                  _grp('year', '年份', YEAR_VALS),
                  _grp('by', '排序', BY_VALS)]
        # ★ filters 的 key 必须是字符串 tid
        return {str(tid): groups for _, tid in cls}

    def homeContent(self, filter=False):
        self._ensure_host()   # 懒加载: 首次请求前才解析真域名
        try:
            cls = self._classes()
        except Exception:
            cls = list(STATIC_CATS)
        result = {
            'class': [{'type_id': tid, 'type_name': n} for n, tid in cls],
            'filters': self._filters(cls) if filter else {},
        }
        try:
            result['list'] = self.homeVideoContent() or []
        except Exception:
            result['list'] = []
        return result

    def homeVideoContent(self):
        self._ensure_host()   # 懒加载: 首次请求前才解析真域名
        c = self._cache_get('home')
        if c is not None:
            return c
        vlist = self._cards(self._get('/'))
        self._cache_set('home', vlist, 600)
        return vlist

    def categoryContent(self, tid, pg, filter=False, extend=None):
        self._ensure_host()   # 懒加载: 首次请求前才解析真域名
        try:
            page = max(1, int(pg or 1))
        except Exception:
            page = 1
        ext = extend or {}
        area = str(ext.get('area') or '')
        year = str(ext.get('year') or '')
        by = str(ext.get('by') or '')

        # /vodshow 共 12 段: 1=tid 2=地区 3=排序 ... 12=年份
        seg = '%s-%s-%s---------%s' % (tid, quote(area, safe=''), by, year)
        path = '/vodshow/%s/' % seg
        if page > 1:
            path += 'page/%d/' % page

        ck = 'c:' + path
        c = self._cache_get(ck)
        if c is not None:
            return c

        html = self._get(path)
        vlist = self._cards(html)
        result = {'list': vlist, 'page': page,
                  'pagecount': self._pagecount(html, page, len(vlist)),
                  'limit': PAGE_SIZE, 'total': 0}
        if vlist:
            self._cache_set(ck, result)
        return result

    # ---------- 详情 ----------

    def detailContent(self, ids):
        self._ensure_host()   # 懒加载: 首次请求前才解析真域名
        vid = ''
        try:
            vid = ids[0] if isinstance(ids, (list, tuple)) else ids
        except Exception:
            pass
        vid = str(vid or '').strip()
        if not vid:
            return {'list': []}
        vm = re.search(r'(\d+)', vid)
        vid = vm.group(1) if vm else vid

        ck = 'd:' + vid
        c = self._cache_get(ck)
        if c is not None:
            return {'list': [c]}

        html = self._get('/voddetail/%s/' % vid)
        if not html:
            return {'list': []}

        def meta(label, stop=r'<span class="split-line"|</p>'):
            m = re.search(label + r'：\s*</span>(.*?)(' + stop + r')', html, re.S)
            return _txt(m.group(1)) if m else ''

        name = ''
        hm = re.search(r'<h1[^>]*>(.*?)</h1>', html, re.S)
        if hm:
            name = _txt(hm.group(1))

        pic = ''
        pm = re.search(r'class="stui-content__thumb".*?data-original="([^"]+)"', html, re.S)
        if not pm:
            pm = re.search(r'class="stui-vodlist__thumb picture[^"]*"[^>]*>\s*<img[^>]*src="([^"]+)"',
                           html, re.S)
        if pm:
            pic = pm.group(1)

        actors = []
        am = re.search(r'主演：\s*</span>(.*?)</p>', html, re.S)
        if am:
            actors = [_txt(x) for x in re.findall(r'>([^<>]{1,20})</a>', am.group(1))]
        actors = [a for a in actors if a]

        content = ''
        cm = re.search(r'class="detail-sketch">(.*?)</span>', html, re.S)
        if cm:
            content = _txt(cm.group(1))

        # 线路: 每个 <ul class="stui-content__playlist"> 一条，
        # 线路名在它**前面**的 <h3 class="title"> 里（如「剧踪独家[热播X]」），
        # 不在 ul 自身上 —— ul 里只有集数链接，没有 from 标识。
        froms, urls = [], []
        for m in re.finditer(r'<ul class="stui-content__playlist[^"]*"[^>]*>(.*?)</ul>',
                             html, re.S):
            blk = m.group(1)
            eps = re.findall(r'href="(/vodplay/(\d+)-(\d+)-(\d+)/)"[^>]*>(.*?)</a>',
                             blk, re.S)
            if not eps:
                continue
            sid = eps[0][2]
            head = html[max(0, m.start() - 1500):m.start()]
            h3s = re.findall(r'<h3 class="title">(?:<img[^>]*>)?(.*?)</h3>', head, re.S)
            nm = _txt(h3s[-1]) if h3s else ''
            fnm = nm or ('线路%s' % sid)
            froms.append(fnm)
            idseq = ['%s$%s-%s-%s' % (_txt(e[4]), e[1], e[2], e[3]) for e in eps]
            urls.append('#'.join(idseq))
            # 建集序链 + 预取第 1 集(秒切下一集)
            # ★ 链用剥离「集名$」前缀的纯 id: TVBox 调 playerContent 时传入的 id 是按 $ 切出来的
            #   纯 id, 若链带前缀, 缓存 key 与查 key 不一致 → 预取变孤儿, 暖播永远 miss
            if self._seq is not None and idseq:
                _chain = [x.split('$', 1)[1] if '$' in x else x for x in idseq]
                self._seq.add_chain(fnm, _chain)
                self._seq.schedule_next(self._resolve_play, fnm, _chain[0])
        if not urls:
            return {'list': []}

        item = {
            'vod_id': vid,
            'vod_name': name,
            'vod_pic': pic,
            'type_name': meta('类型'),
            'vod_year': meta('年份'),
            'vod_area': meta('地区'),
            'vod_remarks': '',
            'vod_actor': ','.join(actors),
            'vod_director': '',
            'vod_content': content,
            'vod_play_from': '$$$'.join(froms),
            'vod_play_url': '$$$'.join(urls),
        }
        self._cache_set(ck, item, 600)
        return {'list': [item]}

    # ---------- 搜索 ----------

    def searchContent(self, key, quick=False, pg='1'):
        self._ensure_host()   # 懒加载: 首次请求前才解析真域名
        kw = (key or '').strip()
        if not kw:
            return {'list': []}
        try:
            page = max(1, int(pg or 1))
        except Exception:
            page = 1

        path = '/vodsearch/%s-------------/' % quote(kw, safe='')
        if page > 1:
            path += 'page/%d/' % page

        ck = 's:' + path
        c = self._cache_get(ck)
        if c is not None:
            return {'list': c, 'page': page, 'pagecount': 1}

        html = self._get(path)
        vlist = self._cards(html)
        if vlist:
            self._cache_set(ck, vlist, 600)
        # 支持翻页，但没有总页数可解析：不足一页就到底
        pc = page if len(vlist) < SEARCH_SIZE else page + 1
        return {'list': vlist, 'page': page, 'pagecount': pc}

    # ---------- 播放 ----------

    def _token(self, play_url, ref_path, force=False):
        """② 拿 WGART_PARSE_TOKEN。
        ★ 2026-12-14 修复：token 是解析壳「每次进页现签」的，绑定当次 url + 时间戳，
          旧版单值缓存 5 分钟会把第 1 集的 token 串到第 2 集、且过期后被复用 → 403。
          改为按 play_url 分别缓存的短 TTL（TOKEN_TTL 秒），跨集/过期一律重取。
          GitHub 同类实现（liuk25290/TVBox_py_spider @a7c0c5、zc1230/tvbox-py @45ba46）
          均为「每集现取、不复用」，这里保留极短 TTL 只为压住同集预取的重复请求。"""
        now = time.time()
        ck = str(play_url)
        if not force:
            hit = self._tok_map.get(ck)
            if hit and now - hit[1] < TOKEN_TTL:
                return hit[0]
        q = ('url=%s&name=&id=&ep=1&source_index=1&episode_title=&year=&type='
             % quote(play_url, safe=''))
        html = self._get(PLAYER + '/?' + q, timeout=12, referer=self.host + ref_path)
        m = re.search(r'WGART_PARSE_TOKEN="([^"]+)"', html or '')
        if m:
            tok = m.group(1)
            self._tok_map[ck] = (tok, now)
            self._tok_cache = (tok, now)      # 兼容旧引用
            return tok
        self._tok_map.pop(ck, None)
        return ''

    def _verify_url(self, url):
        """轻量验真：Range 读首 256B，403/404/空壳 → False。
        ★ 2026-12-14: 热播② 偶发拿到坏节点直链（诊断实测 403），
          加这道闸让坏链在交给播放器前就被换掉，而不是黑屏。"""
        if not url or not url.startswith('http'):
            return False
        # ★ 2026-12-14 实测：热播② 的 blbtgg/kqgfbs CDN 拒绝任何 Referer
        #   （带 Referer→403 text/html；仅 UA+Range→206 合法 m3u8），而别的线路
        #   可能反而要 Referer。两种都试，命中哪种就用哪种 header 交给播放器。
        plans = (({'User-Agent': UA, 'Range': 'bytes=0-255'}, True),
                 ({'User-Agent': UA, 'Referer': PLAYER + '/', 'Range': 'bytes=0-255'}, False))
        for hdr, no_ref in plans:
            try:
                r = self.s.get(url, timeout=8, verify=False, stream=True, headers=hdr)
                try:
                    if r.status_code in (200, 206):
                        self._verify_noref = no_ref   # 记住哪种 header 能播
                        return True
                finally:
                    r.close()
            except Exception:
                continue
        return False

    def _resolve(self, play_url, ref_path, force=False):
        """③ api.php?action=try_json_api → 真实直链。失败返回 ''。"""
        tok = self._token(play_url, ref_path, force=force)
        if not tok:
            return ''
        u = ('%s/wgart/api.php?action=try_json_api&video_url=%s&parse_token=%s'
             % (PLAYER, quote(play_url, safe=''), quote(tok, safe='')))
        for i in range(2):
            try:
                r = self.s.get(u, timeout=15, verify=False,
                               headers={'Referer': PLAYER + '/',
                                        'X-Requested-With': 'XMLHttpRequest'})
                j = r.json() or {}
                if j.get('success') and (j.get('data') or {}).get('url'):
                    return j['data']['url']
            except Exception:
                pass
            self._tok_map.pop(play_url, None)   # token 可能过期，强制重取再试一次
            tok = self._token(play_url, ref_path, force=True)
            if not tok:
                break
            u = ('%s/wgart/api.php?action=try_json_api&video_url=%s&parse_token=%s'
                 % (PLAYER, quote(play_url, safe=''), quote(tok, safe='')))
        return ''

    def _resolve_play(self, flag, id):
        # 部分壳(OK影视/FongMi)会把整个选集条目 "名称$token" 直接传给 playerContent
        # (播放内核兼容性测试实测), 不剥集名前缀会解析失败; 仅当 "$" 前是纯集名时才剥,
        # 防止误伤 token 内部合法含 $ 的 URL(前缀含 /:?&= 等 URL 特征则不剥)。
        _ep_raw = str(id or '')
        if '$' in _ep_raw:
            _ep_h, _ep_t = _ep_raw.rsplit('$', 1)
            if _ep_h and len(_ep_h) <= 40 and not any(_c in _ep_h for _c in '/:?&='):
                id = _ep_t
        self._ensure_host()   # 懒加载: 首次请求前才解析真域名
        """id 形如 61877-1-1（vid-sid-nid）"""
        raw = str(id or '')
        m = re.match(r'^(\d+)-(\d+)-(\d+)$', raw)
        if not m:
            return {}
        play_path = '/vodplay/%s-%s-%s/' % (m.group(1), m.group(2), m.group(3))

        # ① 取 player_data.url
        html = self._get(play_path, timeout=15)
        pdm = re.search(r'var player_data=(\{.*?\})</script>', html or '', re.S)
        play_url = ''
        if pdm:
            try:
                play_url = (json.loads(pdm.group(1)) or {}).get('url') or ''
            except Exception:
                play_url = ''
        if not play_url:
            return {}

        real = self._resolve(play_url, play_path)
        # ★ 2026-12-14: 热播② 偶发拿到坏节点/过期签名直链（实测 403 的黑屏），
        #   验真失败就强制重取 token 再解一次；两次都坏才降级 WebView。
        if real and not self._verify_url(real):
            self._tok_map.pop(play_url, None)
            real = self._resolve(play_url, play_path, force=True) or ''
            if real and not self._verify_url(real):
                real = ''
        if real:
            # 直链带 x-expires，有时效；mp4/m3u8 都直接给壳播
            return {
                'parse': 0,
                'playUrl': '',
                'url': real,
                # 热播② 的字节 CDN 拒绝任何 Referer（带 Referer→403）→ 验真探到的
                # _verify_noref=True 时只给 UA；其他线路需要 Referer 则照旧带上。
                'header': ({'User-Agent': UA} if getattr(self, '_verify_noref', False)
                           else {'User-Agent': UA, 'Referer': PLAYER + '/'}),
            }
        # 降级: 这条线路解不出来（实测 juzong3 之类会失败）→ 丢播放页给 WebView
        return {
            'parse': 1,
            'playUrl': '',
            'url': self.host + play_path,
            'header': {'User-Agent': UA, 'Referer': self.host + '/'},
        }

    def playerContent(self, flag, id, vipFlags=None):
        # 播放结果短 TTL 缓存 + 集序链预取(秒切下一集): 统一走 _playcache 模块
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
