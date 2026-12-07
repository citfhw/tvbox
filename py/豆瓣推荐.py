#coding=utf-8
#!/usr/bin/python
# ==================== 内联依赖 BEGIN (vendor_inline) ====================
# 本段由 D:/tmp/vendor_inline.py 自动生成，请勿手改。
# 作用：把 py/<模块>.py 原文注册进 sys.modules，等价于本地 import，
#      脚本可单文件搬走（缺同目录 .py 也能跑，功能不降级）。
# 涉及的模块：_codec, _safe_api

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

import sys
import json
import re
import urllib.parse
from datetime import date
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

# 全局常量 与JS文件完全对齐
DOUBAN_API = "https://frodo.douban.com/api/v2"
API_KEY = "0ac44ae016490db2204ce0a042db2916"
USER_AGENT = "Mozilla/5.0 (Windows NT 6.1; WOW64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/53.0.2785.143 Safari/537.36 MicroMessenger/7.0.9.501 NetType/WIFI MiniProgramEnv/Windows WindowsWechat"
REFERER = "https://servicewechat.com/wx2f9b06c1de1ccfca/84/page-frame.html"
# 图片防盗链后缀
PIC_SUFFIX = '@Referer=https://api.douban.com/@User-Agent=Mozilla/5.0%20(Windows%20NT%2010.0;%20Win64;%20x64)%20AppleWebKit/537.36%20(KHTML,%20like%20Gecko)%20Chrome/113.0.0.0%20Safari/537.36'
# 今日日期，用于判断是否上映
TODAY = date.today().isoformat()

class Spider(Spider):
    def getName(self):
        return "豆瓣"

    def init(self, extend=""):
        print("============{0}============".format(extend))
        pass

    def isVideoFormat(self, url):
        pass

    def manualVideoCheck(self):
        pass

    # 核心：判断影片是否已上映（对齐JS isReleased）
    def isReleased(self, item):
        if item.get("release_date"):
            return item["release_date"] <= TODAY
        if item.get("date"):
            return item["date"] <= TODAY
        return True

    # 核心：构建标准vod结构 对齐JS buildVod
    def buildVod(self, item):
        # 1. 解析类型 movie/剧集 tv/剧集
        rawType = (item.get("type") or "").strip().lower()
        typeName = ""
        if "movie" in rawType:
            typeName = "电影"
        elif "tv" in rawType:
            typeName = "剧集"

        # 2. 解析年份+地区 card_subtitle格式 2025 / 中国大陆
        card_subtitle = item.get("card_subtitle", "")
        year = ""
        region = ""
        import re
        match = re.match(r"^(\d{4})\s*\/\s*([^\/]+)", card_subtitle)
        if match:
            year = match.group(1)
            region = match.group(2).strip()

        # 3. 评分处理
        rating_val = "暂无"
        rating = item.get("rating")
        if rating and rating.get("value", 0) != 0:
            rating_val = str(rating["value"])

        # 4. 图片处理
        pic_url = ""
        pic = item.get("pic", {})
        if pic and pic.get("normal"):
            pic_url = pic["normal"] + PIC_SUFFIX

        return {
            "vod_id": str(item.get("id", "")),
            "vod_name": item.get("title", ""),
            "vod_pic": pic_url,
            "vod_remarks": f"{typeName}评分 {rating_val}",
            "vod_year": f"{year}{region}" if year else ""
        }

    def homeContent(self, filter):
        result = {}
        cateManual = {
            "热播剧集": "tv_hot",
            "热门电影": "hot_movie",
            "热播综艺": "show_hot",
            "电影筛选": "movie",
            "电视筛选": "tv",
            "电影榜单": "rank_list_movie",
            "电视榜单": "rank_list_tv"
        }
        classes = []
        for k in cateManual:
            classes.append({
                'type_name': k,
                'type_id': cateManual[k]
            })
        result['class'] = classes
        if filter:
            result['filters'] = self.config['filter']
        return result

    # 首页推荐列表（对齐JS homeVod）
    def homeVideoContent(self):
        try:
            params = {
                "apikey": API_KEY,
                "has_schedule": True,
                "count": 30
            }
            query = urllib.parse.urlencode(params)
            url = f"{DOUBAN_API}/subject_collection/subject_real_time_hotest/items?{query}"
            rsp = self.fetch(url, headers=self.header, timeout=4000)
            jo = json.loads(rsp.text)
            joList = jo.get("subject_collection_items", [])
            lists = []
            for item in joList:
                item_type = item.get("type", "")
                if item_type not in ["movie", "tv"]:
                    continue
                # 过滤未上映
                if not self.isReleased(item):
                    continue
                vod = self.buildVod(item)
                if vod["vod_pic"]:
                    lists.append(vod)
            return {"list": lists}
        except Exception as e:
            return {"list": []}

    # 分类列表（对齐JS category）
    def categoryContent(self, tid, pg, filter, extend):
        result = {
            "list": [],
            "page": int(pg),
            "pagecount": 9999,
            "limit": 30,
            "total": 999999
        }
        try:
            start = (int(pg) - 1) * 30
            path = ""
            req_params = {
                "apikey": API_KEY,
                "has_schedule": True,
                "start": start,
                "count": 30
            }
            # 分支逻辑完全对齐JS
            if tid == "hot_movie":
                path = "/movie/hot_gaia"
                req_params["sort"] = extend.get("sort", "recommend")
                req_params["area"] = extend.get("area", "全部")
                data_key = "items"
            elif tid in ["tv_hot", "show_hot"]:
                sub_type = extend.get("type", tid)
                path = f"/subject_collection/{sub_type}/items"
                data_key = "subject_collection_items"
            elif tid == "movie":
                tags = []
                if extend.get("类型"):
                    tags.append(extend["类型"])
                if extend.get("地区"):
                    tags.append(extend["地区"])
                if extend.get("年代"):
                    tags.append(extend["年代"])
                req_params["tags"] = ",".join([t for t in tags if t.strip()])
                req_params["sort"] = extend.get("sort", "T")
                path = "/movie/recommend"
                data_key = "items"
            elif tid == "tv":
                tags = []
                if extend.get("类型"):
                    tags.append(extend["类型"])
                if extend.get("电视剧形式"):
                    tags.append(extend["电视剧形式"])
                if extend.get("综艺形式"):
                    tags.append(extend["综艺形式"])
                if extend.get("地区"):
                    tags.append(extend["地区"])
                if extend.get("年代"):
                    tags.append(extend["年代"])
                if extend.get("平台"):
                    tags.append(extend["平台"])
                req_params["tags"] = ",".join([t for t in tags if t.strip()])
                req_params["sort"] = extend.get("sort", "T")
                path = "/tv/recommend"
                data_key = "items"
            elif tid in ["rank_list_movie", "rank_list_tv"]:
                # 默认榜单ID对齐JS
                default_rank = {
                    "rank_list_movie": "movie_real_time_hotest",
                    "rank_list_tv": "tv_real_time_hotest"
                }[tid]
                rank_id = extend.get("榜单", default_rank)
                path = f"/subject_collection/{rank_id}/items"
                data_key = "subject_collection_items"
            else:
                return result

            # 拼接请求URL
            query_str = urllib.parse.urlencode(req_params)
            url = f"{DOUBAN_API}{path}?{query_str}"
            rsp = self.fetch(url, headers=self.header, timeout=4000)
            jo = json.loads(rsp.text)
            jolist = jo.get(data_key, [])

            videos = []
            for vod_item in jolist:
                if not self.isReleased(vod_item):
                    continue
                vod = self.buildVod(vod_item)
                if vod["vod_pic"]:
                    videos.append(vod)
            result["list"] = videos
            return result
        except Exception as e:
            return result

    # 详情（JS 原版是空实现 -> 点进去一片空白）
    # 说明：豆瓣是影讯库而非视频站，接口只给影视信息、不给播放地址，
    #       所以这里只补全详情字段（简介/演职员/类型/地区/年份/评分/集数），
    #       播放线路保持为空；要看片请用 TVBox 的"全网搜索"跳到其它源。
    def detailContent(self, array):
        result = {"list": []}
        try:
            ids = array if isinstance(array, (list, tuple)) else [array]
            for sid in ids:
                sid = str(sid or "").strip()
                if not sid:
                    continue
                vod = self._detailVod(sid)
                if vod:
                    result["list"].append(vod)
        except Exception as e:
            print("[豆瓣] 详情失败: %s" % e)
        return result

    def _detailRaw(self, sid):
        """取 subject 详情。/movie/{id} 对电影和剧集都有效，失败再试 /tv/{id}"""
        q = urllib.parse.urlencode({"apikey": API_KEY})
        last = None
        for path in ("/movie/%s" % sid, "/tv/%s" % sid):
            try:
                rsp = self.fetch("%s%s?%s" % (DOUBAN_API, path, q),
                                 headers=self.header, timeout=4000)
                text = rsp.text if hasattr(rsp, "text") else str(rsp)
                if not text or len(text) < 50:
                    continue
                jo = json.loads(text)
                if jo.get("title"):
                    return jo
            except Exception as e:
                last = e
        if last:
            raise last
        return {}

    @staticmethod
    def _names(lst):
        """[{'name':xx}] -> 'a,b,c'"""
        out = []
        for x in (lst or []):
            if isinstance(x, dict):
                n = x.get("name")
            else:
                n = x
            if n:
                out.append(str(n).strip())
        return ",".join(out)

    def _detailVod(self, sid):
        item = self._detailRaw(sid)
        if not item:
            return None

        pic = item.get("pic") or {}
        pic_url = pic.get("large") or pic.get("normal") or ""
        if pic_url:
            pic_url = pic_url + PIC_SUFFIX

        rating = item.get("rating") or {}
        rating_val = str(rating.get("value")) if rating.get("value") else "暂无"

        raw_type = (item.get("subtype") or item.get("type") or "").strip().lower()
        type_name = "电影" if "movie" in raw_type else ("剧集" if "tv" in raw_type else "")
        # 豆瓣接口把综艺也归为 tv(subtype 同样是 tv)，只能靠类型标签修正
        if type_name == "剧集":
            gl = item.get("genres") or []
            if any(g in ("真人秀", "脱口秀", "综艺", "歌舞") for g in gl):
                type_name = "综艺"

        # 备注：类型 + 集数 + 评分
        parts = []
        if type_name:
            parts.append(type_name)
        ep = item.get("episodes_count")
        if ep:
            parts.append("共%s集" % ep)
        if rating_val != "暂无":
            parts.append("评分%s" % rating_val)

        # 简介正文：简介 + 片长/上映/语言/又名
        lines = []
        intro = (item.get("intro") or "").strip()
        if intro:
            lines.append(intro)
        meta = []
        if item.get("durations"):
            meta.append("片长：" + "/".join(item["durations"]))
        if item.get("pubdate"):
            meta.append("上映：" + "/".join(item["pubdate"]))
        if item.get("aka"):
            meta.append("又名：" + " / ".join(item["aka"]))
        if meta:
            lines.append("　".join(meta))

        return {
            "vod_id": sid,
            "vod_name": item.get("title") or "",
            "vod_pic": pic_url,
            "vod_remarks": " ".join(parts),
            "vod_year": item.get("year") or "",
            "vod_area": ",".join(item.get("countries") or []),
            "vod_lang": ",".join(item.get("languages") or []),
            "vod_actor": self._names(item.get("actors")),
            "vod_director": self._names(item.get("directors")),
            "vod_writer": self._names(item.get("writers")),
            "vod_content": "\n".join(lines),
            "type_name": ",".join(item.get("genres") or []),
            "vod_play_from": "",
            "vod_play_url": "",
        }

    # 搜索（JS 原版同样是空实现）
    # 返回的是包装层 {layout,target,target_type,...}，
    # 只有 layout=='subject' 才是影视条目（其余是 doulist_cards 片单等，必须跳过）。
    # ★ 端点选型：/search/movie 的 total 准确、翻页收敛正确，以它为主；
    #   /search/weixin 结果更全（还能搜到片单/影人）但更容易被拦 -> 主端点报错时回退它。
    # ★ 已知限制：两个端点都会在被高频请求后返回 {"code":103,"msg":"need_login"}
    #   （HTTP 403）。这是 IP 级临时封禁，正常低频使用不受影响，代码里已按"端点报错"
    #   处理并自动换端点；若两端点同时被封，搜索会暂时为空，隔一段时间自行恢复。
    SEARCH_PATHS = ("/search/movie", "/search/weixin")

    def searchContent(self, key, quick, pg=1):
        result = {"list": [], "page": int(pg or 1), "pagecount": 1,
                  "limit": 20, "total": 0}
        try:
            pg = int(pg or 1)
            start = (pg - 1) * 20
            q = urllib.parse.urlencode({
                "apikey": API_KEY, "q": key, "count": 20, "start": start
            })
            for path in self.SEARCH_PATHS:
                try:
                    rsp = self.fetch("%s%s?%s" % (DOUBAN_API, path, q),
                                     headers=self.header, timeout=4000)
                    text = rsp.text if hasattr(rsp, "text") else str(rsp)
                    if not text or len(text) < 50:
                        continue
                    jo = json.loads(text)
                    # 错误响应（如 weixin 抽风返 code=103 need_login）-> 换下一个端点；
                    # 但"正常响应且确实 0 条"不能回退，否则第 2 页会翻出另一套结果。
                    if jo.get("code") and not jo.get("items"):
                        print("[豆瓣] 搜索 %s 返回错误 code=%s msg=%s"
                              % (path, jo.get("code"), jo.get("msg")))
                        continue
                except Exception as e:
                    print("[豆瓣] 搜索 %s 失败: %s" % (path, e))
                    continue

                vods = []
                for it in (jo.get("items") or []):
                    if not isinstance(it, dict) or it.get("layout") != "subject":
                        continue
                    vod = self._searchVod(it)
                    if vod and vod.get("vod_pic"):
                        vods.append(vod)

                result["list"] = vods
                # 翻页收敛：本页不足一页 = 已是最后一页
                total = jo.get("total")
                if len(vods) < 20:
                    result["pagecount"] = pg
                elif isinstance(total, int) and total > 0:
                    result["pagecount"] = (total + 19) // 20
                    result["total"] = total
                else:
                    result["pagecount"] = pg + 1
                break
        except Exception as e:
            print("[豆瓣] 搜索失败: %s" % e)
        return result

    @staticmethod
    def _poster(cover_url):
        """搜索结果只有横幅裁剪图 cover_url，从中抽 photo id 拼标准海报。
        直接改裁剪参数会拿到 435KB 原图；去掉 query 只返回 12 字节错误占位图。"""
        if not cover_url:
            return ""
        m = re.search(r"/public/(p\d+)\.(?:jpg|png|webp)", cover_url)
        if m:
            return "https://img3.doubanio.com/view/photo/s_ratio_poster/public/%s.jpg" % m.group(1)
        return cover_url

    def _searchVod(self, it):
        """把搜索结果包装层归一化成 buildVod 能吃的结构"""
        t = it.get("target") or {}
        sid = str(t.get("id") or it.get("target_id") or "").strip()
        if not sid:
            return None

        # 类型：包装层的 target_type 最准，没有再从 uri 兜底
        ttype = (it.get("target_type") or "").strip().lower()
        if not ttype:
            uri = t.get("uri") or ""
            ttype = "movie" if "/movie/" in uri else ("tv" if "/tv/" in uri else "")

        # card_subtitle 在搜索结果里没有年份，补上让 buildVod 能解析出年份+地区
        cs = t.get("card_subtitle") or ""
        year = t.get("year") or ""
        if year and not cs.startswith(year):
            cs = ("%s / %s" % (year, cs)) if cs else year

        return self.buildVod({
            "id": sid,
            "title": t.get("title") or "",
            "type": ttype,
            "card_subtitle": cs,
            "rating": t.get("rating") or {},
            "pic": {"normal": self._poster(t.get("cover_url"))},
        })

    def playerContent(self, flag, id, vipFlags):
        return {}

    # 请求头 和JS完全一致
    header = {
        "Host": "frodo.douban.com",
        "Connection": "Keep-Alive",
        "Referer": REFERER,
        "User-Agent": USER_AGENT
    }

    def localProxy(self, param):
        return [200, "video/MP2T", b"", ""]

    # 筛选配置 完全复制JS filters
    config = {
        "player": {},
        "filter": {
            "hot_movie": [
                {"key": "sort", "name": "排序", "value": [
                    {"n": "热度", "v": "recommend"},
                    {"n": "最新", "v": "time"},
                    {"n": "评分", "v": "rank"}
                ]},
                {"key": "area", "name": "地区", "value": [
                    {"n": "全部", "v": "全部"},
                    {"n": "华语", "v": "华语"},
                    {"n": "欧美", "v": "欧美"},
                    {"n": "韩国", "v": "韩国"},
                    {"n": "日本", "v": "日本"}
                ]}
            ],
            "tv_hot": [
                {"key": "type", "name": "分类", "value": [
                    {"n": "综合", "v": "tv_hot"},
                    {"n": "国产剧", "v": "tv_domestic"},
                    {"n": "欧美剧", "v": "tv_american"},
                    {"n": "日剧", "v": "tv_japanese"},
                    {"n": "韩剧", "v": "tv_korean"},
                    {"n": "动画", "v": "tv_animation"}
                ]}
            ],
            "show_hot": [
                {"key": "type", "name": "分类", "value": [
                    {"n": "综合", "v": "show_hot"},
                    {"n": "国内", "v": "show_domestic"},
                    {"n": "国外", "v": "show_foreign"}
                ]}
            ],
            "movie": [
                {"key": "类型", "name": "类型", "value": [
                    {"n": "全部类型", "v": ""}, {"n": "喜剧", "v": "喜剧"}, {"n": "爱情", "v": "爱情"}, {"n": "动作", "v": "动作"}, {"n": "科幻", "v": "科幻"}, {"n": "动画", "v": "动画"}, {"n": "悬疑", "v": "悬疑"}, {"n": "犯罪", "v": "犯罪"}, {"n": "惊悚", "v": "惊悚"}, {"n": "冒险", "v": "冒险"}, {"n": "音乐", "v": "音乐"}, {"n": "历史", "v": "历史"}, {"n": "奇幻", "v": "奇幻"}, {"n": "恐怖", "v": "恐怖"}, {"n": "战争", "v": "战争"}, {"n": "传记", "v": "传记"}, {"n": "歌舞", "v": "歌舞"}, {"n": "武侠", "v": "武侠"}, {"n": "情色", "v": "情色"}, {"n": "灾难", "v": "灾难"}, {"n": "西部", "v": "西部"}, {"n": "纪录片", "v": "纪录片"}, {"n": "短片", "v": "短片"}
                ]},
                {"key": "地区", "name": "地区", "value": [
                    {"n": "全部地区", "v": ""}, {"n": "华语", "v": "华语"}, {"n": "欧美", "v": "欧美"}, {"n": "韩国", "v": "韩国"}, {"n": "日本", "v": "日本"}, {"n": "中国大陆", "v": "中国大陆"}, {"n": "美国", "v": "美国"}, {"n": "中国香港", "v": "中国香港"}, {"n": "中国台湾", "v": "中国台湾"}, {"n": "英国", "v": "英国"}, {"n": "法国", "v": "法国"}, {"n": "德国", "v": "德国"}, {"n": "意大利", "v": "意大利"}, {"n": "西班牙", "v": "西班牙"}, {"n": "印度", "v": "印度"}, {"n": "泰国", "v": "泰国"}, {"n": "俄罗斯", "v": "俄罗斯"}, {"n": "加拿大", "v": "加拿大"}, {"n": "澳大利亚", "v": "澳大利亚"}, {"n": "爱尔兰", "v": "爱尔兰"}, {"n": "瑞典", "v": "瑞典"}, {"n": "巴西", "v": "巴西"}, {"n": "丹麦", "v": "丹麦"}
                ]},
                {"key": "sort", "name": "排序", "value": [
                    {"n": "近期热度", "v": "T"}, {"n": "首映时间", "v": "R"}, {"n": "高分优先", "v": "S"}
                ]},
                {"key": "年代", "name": "年代", "value": [
                    {"n": "全部年代", "v": ""}, {"n": "2026", "v": "2026"}, {"n": "2025", "v": "2025"}, {"n": "2024", "v": "2024"}, {"n": "2023", "v": "2023"}, {"n": "2022", "v": "2022"}, {"n": "2021", "v": "2021"}, {"n": "2020", "v": "2020"}, {"n": "2019", "v": "2019"}, {"n": "2010年代", "v": "2010年代"}, {"n": "2000年代", "v": "2000年代"}, {"n": "90年代", "v": "90年代"}, {"n": "80年代", "v": "80年代"}, {"n": "70年代", "v": "70年代"}, {"n": "60年代", "v": "60年代"}, {"n": "更早", "v": "更早"}
                ]}
            ],
            "tv": [
                {"key": "类型", "name": "类型", "value": [
                    {"n": "不限", "v": ""}, {"n": "电视剧", "v": "电视剧"}, {"n": "综艺", "v": "综艺"}
                ]},
                {"key": "电视剧形式", "name": "电视剧形式", "value": [
                    {"n": "不限", "v": ""}, {"n": "喜剧", "v": "喜剧"}, {"n": "爱情", "v": "爱情"}, {"n": "悬疑", "v": "悬疑"}, {"n": "动画", "v": "动画"}, {"n": "武侠", "v": "武侠"}, {"n": "古装", "v": "古装"}, {"n": "家庭", "v": "家庭"}, {"n": "犯罪", "v": "犯罪"}, {"n": "科幻", "v": "科幻"}, {"n": "恐怖", "v": "恐怖"}, {"n": "历史", "v": "历史"}, {"n": "战争", "v": "战争"}, {"n": "动作", "v": "动作"}, {"n": "冒险", "v": "冒险"}, {"n": "传记", "v": "传记"}, {"n": "剧情", "v": "剧情"}, {"n": "奇幻", "v": "奇幻"}, {"n": "惊悚", "v": "惊悚"}, {"n": "灾难", "v": "灾难"}, {"n": "歌舞", "v": "歌舞"}, {"n": "音乐", "v": "音乐"}
                ]},
                {"key": "综艺形式", "name": "综艺形式", "value": [
                    {"n": "不限", "v": ""}, {"n": "真人秀", "v": "真人秀"}, {"n": "脱口秀", "v": "脱口秀"}, {"n": "音乐", "v": "音乐"}, {"n": "歌舞", "v": "歌舞"}
                ]},
                {"key": "地区", "name": "地区", "value": [
                    {"n": "全部地区", "v": ""}, {"n": "华语", "v": "华语"}, {"n": "欧美", "v": "欧美"}, {"n": "国外", "v": "国外"}, {"n": "韩国", "v": "韩国"}, {"n": "日本", "v": "日本"}, {"n": "中国大陆", "v": "中国大陆"}, {"n": "中国香港", "v": "中国香港"}, {"n": "美国", "v": "美国"}, {"n": "英国", "v": "英国"}, {"n": "泰国", "v": "泰国"}, {"n": "中国台湾", "v": "中国台湾"}, {"n": "意大利", "v": "意大利"}, {"n": "法国", "v": "法国"}, {"n": "德国", "v": "德国"}, {"n": "西班牙", "v": "西班牙"}, {"n": "俄罗斯", "v": "俄罗斯"}, {"n": "瑞典", "v": "瑞典"}, {"n": "巴西", "v": "巴西"}, {"n": "丹麦", "v": "丹麦"}, {"n": "印度", "v": "印度"}, {"n": "加拿大", "v": "加拿大"}, {"n": "爱尔兰", "v": "爱尔兰"}, {"n": "澳大利亚", "v": "Australia"}
                ]},
                {"key": "sort", "name": "排序", "value": [
                    {"n": "近期热度", "v": "T"}, {"n": "首播时间", "v": "R"}, {"n": "高分优先", "v": "S"}
                ]},
                {"key": "年代", "name": "年代", "value": [
                    {"n": "全部", "v": ""}, {"n": "2026", "v": "2026"}, {"n": "2025", "v": "2025"}, {"n": "2024", "v": "2024"}, {"n": "2023", "v": "2023"}, {"n": "2022", "v": "2022"}, {"n": "2021", "v": "2021"}, {"n": "2020", "v": "2020"}, {"n": "2019", "v": "2019"}, {"n": "2010年代", "v": "2010年代"}, {"n": "2000年代", "v": "2000年代"}, {"n": "90年代", "v": "90年代"}, {"n": "80年代", "v": "80年代"}, {"n": "70年代", "v": "70年代"}, {"n": "60年代", "v": "60年代"}, {"n": "更早", "v": "更早"}
                ]},
                {"key": "平台", "name": "平台", "value": [
                    {"n": "全部", "v": ""}, {"n": "腾讯视频", "v": "腾讯视频"}, {"n": "爱奇艺", "v": "爱奇艺"}, {"n": "优酷", "v": "优酷"}, {"n": "湖南卫视", "v": "湖南卫视"}, {"n": "Netflix", "v": "Netflix"}, {"n": "HBO", "v": "HBO"}, {"n": "BBC", "v": "BBC"}, {"n": "NHK", "v": "NHK"}, {"n": "CBS", "v": "CBS"}, {"n": "NBC", "v": "NBC"}, {"n": "tvN", "v": "tvN"}
                ]}
            ],
            "rank_list_movie": [
                {"key": "榜单", "name": "榜单", "value": [
                    {"n": "实时热门电影", "v": "movie_real_time_hotest"},
                    {"n": "一周口碑电影榜", "v": "movie_weekly_best"},
                    {"n": "豆瓣电影Top250", "v": "movie_top250"}
                ]}
            ],
            "rank_list_tv": [
                {"key": "榜单", "name": "榜单", "value": [
                    {"n": "实时热门电视", "v": "tv_real_time_hotest"},
                    {"n": "华语口碑剧集榜", "v": "tv_chinese_best_weekly"},
                    {"n": "全球口碑剧集榜", "v": "tv_global_best_weekly"},
                    {"n": "国内口碑综艺榜", "v": "show_chinese_best_weekly"},
                    {"n": "国外口碑综艺榜", "v": "show_global_best_weekly"}
                ]}
            ]
        }
    }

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

# 2026-11-17: 主方法返回值安全网（防止纯字符串触发 Gson JsonSyntaxException）
try:
    import _safe_api
    _safe_api.install(Spider)
except Exception:
    pass
