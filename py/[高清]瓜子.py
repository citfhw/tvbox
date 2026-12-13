# -*- coding: utf-8 -*-
# ============================================================================
# [高清]瓜子.py —— 瓜子影视 TVBox / OK影视 Python 源（2026-12-13 修复版）
#
# 本次修复：设备鉴权与取流层整体对齐 PY源/12.13分享单源一批/guazi.py
#   （该版按解包 dex 的方法级规格重写，并参照 瓜子.py / 瓜子(1).py 两份参照版）。
# 根因：旧版 new_key 用 40 位随机 hex、old_key 固定不变、流程写死先 signUp，
#   服务端已不再接受这种设备注册方式 → token 失效 → 列表/详情/取流全空。
# 要点：
#   1. new_key = SHA1(毫秒时间戳 + android_id) 大写 hex（拿不到 android_id 退 SHA1(uuid)）；
#      old_key = 18 字节构造串（秒级时间戳 + 随机 int + 0x03 0x00 + java_hash 链），
#      同时支持 hex 小写与 base64 两种编码，逐方案试；
#   2. 流程 refresh -> signIn，仅 signIn 回 403 才 signUp；401/403 强制重登一次；
#   3. 渠道头三套（3.0.6.5 / 3.0.6.4 / 3.0.4.7）被拒自动轮换，ext 可覆盖；
#   4. 域名由 6 个扩到 20 个，上次可用优先，连续失败的短期跳过；
#   5. 只用标准库（内置 AES-128-CBC 与 RSA PKCS#1 v1.5），有 pycryptodome 则加速；
#   6. 多线路详情（vod_play_from/url 用 $$$ 对齐）+ 全清晰度候选，
#      播放实测校验，vip 试看诱饵域名直接排除（对应指南 #131）；
#   7. vd.wmvbo.com 这类做 UA 白名单的 CDN 走本地 HLS 代理回源
#      （对应指南 #129/#131 判定的『正片链 403』）；
#   8. DNS 污染五家 DoH 直连、手机 VPN 本机代理端口探测。
# 保留：本文件原有的内联依赖(_codec/_playlines/_safe_api)、封面归一化、
#   尾部高清线路排序、HEVC 换线保护、播放线路统一后处理三处钩子。
# ============================================================================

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

# ==================== 主脚本依赖（2026-12-13 修复：对齐参考版） ====================
import base64
import gzip
import hashlib
import hmac
import http.client
import json
import os
import random
import re
import socket
import ssl
import struct
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
import uuid

import html
import sys
try:
    _HTTPServerClass = __import__("http.server", fromlist=["ThreadingHTTPServer"]).ThreadingHTTPServer
except Exception:  # pragma: no cover
    from http.server import HTTPServer as _HTTPServerClass
from http.server import BaseHTTPRequestHandler

# ==================== 临时诊断（修狗适配期，定位完即删） ====================
try:
    from Crypto.Cipher import AES as _CAES  # 壳内若有 pycryptodome 就用它加速
    try:
        from Crypto.Cipher import PKCS1_v1_5 as _CPKCS  # noqa: F401
    except Exception:
        pass
except Exception:
    _CAES = None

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

sys.path.append('..')

# 参考版类体按 _BaseSpider 继承；这里把上面（壳内真实基类或兼容基类）交给它
_BaseSpider = Spider

# ============================================================================
# 封面 URL 归一化（2026-11-10 修复"部分图标显示异常"）
#   全站封面都在 images.67c6c7a.com 一个图床：149 条抽样中 83 条是 WebP(56%)、
#   64 条是真 JPEG。WebP 那批在部分 TVBox/盒子渲染器上不出图 —— 正好对应
#   "部分图标异常"（不是全部）。该图床不支持 x-oss-process 转码参数，
#   只能经 wsrv.nl 转 jpg（实测 200 image/jpeg）。
#   另有少量 vod_pic 只给了域名（"https://images.67c6c7a.com/"），
#   请求恒 403，直接置空交给壳显示占位图，别发这个必败请求。
# ============================================================================
def _pic_host(u):
    m = re.match(r'^https?://([^/]+)', str(u or ''), re.I)
    return m.group(1).lower() if m else ''

def _norm_pic(url):
    if not url:
        return ''
    u = str(url).strip()
    for _ in range(4):                      # 站点偶发多层 &amp; 转义
        n = html.unescape(u)
        if n == u:
            break
        u = n
    if '#' in u:
        u = u.split('#', 1)[0].strip()
    if u.startswith('//'):
        u = 'https:' + u
    if not u.startswith('http'):
        return u
    tail = u.split('://', 1)[1]
    if '/' not in tail or not tail.split('/', 1)[1].strip('/'):
        return ''                            # 只有域名，必然 403
    low = u.lower()
    if 'wsrv.nl/?' in low or 'wesrv.nl/?' in low or 'x-oss-process=' in low:
        return u
    if '.webp' not in low and 'fmt=webp' not in low:
        return u
    return 'https://wsrv.nl/?url=' + urllib.parse.quote(re.sub(r'^https?://', '', u), safe='') + '&output=jpg'

# ============================== 常量 ==============================
# 两份参照版域名并集；「上次可用」的会排到最前
HOSTS = [
    "https://sdapi.wjwyms.com",
    "https://api.w32z7vtd.com",
    "https://apinew.qksov.com",
    "https://apinew.qwepe.com",
    "https://gzapi.45366fut.com",
    "https://gzapi.n55zw7th.com",
    "https://gzapi.tt9butrf.com",
    "https://gzapi.unggfd5u.com",
    "https://apinew.uozvr.com",
    "https://api.h27sq4f.com",
    "https://api.wbhxjjv.com",
    "https://sdapi.e2wu4ht.com",
    "https://sdapi.7wstgq6.com",
    "https://api.nstpsw.com",
    "https://api.anctjd.com",
    "https://sdapi.ug2wcj.com",
    "https://sdapi.r4u3kw.com",
    "https://api.rmedphk.com",
    "https://api.6a7nnf7.com",
    "https://api.umygrx3.com",
]

SIGN_SALT = "*&zvdvdvddbfikkkumtmdwqppp?|4Y!s!2br"
HMAC_KEY = b"d6fc3a4a06adbde89223bvefedc24fecde188aaa9161"
FALLBACK_ANDROID_ID = "1a2b3c4d5e6f7g8h"
RAND_CHARS = "abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789"

RSA_PUBLIC_B64 = (
    "MIGfMA0GCSqGSIb3DQEBAQUAA4GNADCBiQKBgQDUM5+/y8sPsWkd1/RQS64X259EUwxFXFE5HlA65MqrxnPs0JqoSRojSDy5QhwvROlaD6TwRQ"
    "HKMY2OAZ6SnQeUJsChTEFIR9qUkwrs3/MVUMxjsv6JS6Oe/juclyJGTgVmDhB55EafXsD0SQYVj/QXXsxR6ewR5E2kL52yAAD4yQIDAQAB"
)
RSA_PRIVATE_B64 = (
    "MIICdgIBADANBgkqhkiG9w0BAQEFAASCAmAwggJcAgEAAoGAe6hKrWLi1zQmjTT1ozbE4QdFeJGNxubxld6GrFGximxfMsMB6BpJhpcTouAqywAFppiKetUBBbXwYsYU"
    "1wNr648XVmPmCMCy4rY8vdliFnbMUj086DU6Z+/oXBdWU3/b1G0DN3E9wULRSwcKZT3wj/cCI1vsCm3gj2R5SqkA9Y0CAwEAAQKBgAJH+4CxV0/zBVcLiBCHvSANm0l7"
    "HetybTh/j2p0Y1sTXro4ALwAaCTUeqdBjWiLSo9lNwDHFyq8zX90+gNxa7c5EqcWV9FmlVXr8VhfBzcZo1nXeNdXFT7tQ2yah/odtdcx+vRMSGJd1t/5k5bDd9wAvYdI"
    "DblMAg+wiKKZ5KcdAkEA1cCakEN4NexkF5tHPRrR6XOY/XHfkqXxEhMqmNbB9U34saTJnLWIHC8IXys6Qmzz30TtzCjuOqKRRy+FMM4TdwJBAJQZFPjsGC+RqcG5UvVM"
    "iMPhnwe/bXEehShK86yJK/g/UiKrO87h3aEu5gcJqBygTq3BBBoH2md3pr/W+hUMWBsCQQChfhTIrdDinKi6lRxrdBnn0Ohjg2cwuqK5zzU9p/N+S9x7Ck8wUI53DKm8"
    "jUJE8WAG7WLj/oCOWEh+ic6NIwTdAkEAj0X8nhx6AXsgCYRql1klbqtVmL8+95KZK7PnLWG/IfjQUy3pPGoSaZ7fdquG8bq8oyf5+dzjE/oTXcByS+6XRQJAP/5ciy1b"
    "L3NhUhsaOVy55MHXnPjdcTX0FaLi+ybXZIfIQ2P4rb19mVq1feMbCXhz+L1rG8oat5lYKfpe8k83ZA=="
)
# 旧版固定 old_key（18 字节 base64），作为最后一档兼容尝试
LEGACY_OLD_KEY = "aLFBMWpxBrIDAD1Si/KVvm41"

# 三套渠道请求头；主用最新的 3.0.6.5，被拒时轮换
HEADER_PROFILES = [
    {"code": "GZ0055", "version": "2611020",
     "packagename": "com.l80f432b87.m257eee687.kdb80302e720261212",
     "ver": "3.0.6.5"},
    {"code": "GZ0313", "version": "2610029",
     "packagename": "com.x60cfee554.w83230d2f4.uec8ed91b320261202",
     "ver": "3.0.6.4"},
    {"code": "GZ0055", "version": "2604028",
     "packagename": "com.j72416e313.k5597a3177.r29942581220260512",
     "ver": "3.0.4.7"},
]
HDR_UA = "okhttp/3.12.0"
DEFAULT_PHONE_MODEL = "xiaomi-redmi note 8 pro"

PLAY_USER_AGENT = "Lavf/57.83.100"
PROXY_FETCH_UA = ("AppleCoreMedia/1.0.0.24A5390f (iPhone; U; CPU OS 27_0 "
                  "like Mac OS X; zh_cn)")
PLAY_REFERER = "http://WJiZxLXA2.com/"
DANMAKU_URL = "http://127.0.0.1:9978/proxy?do=diydanmu"

# 分类（顺序与 App 导航一致）；sub 为类型筛选（jar2 类目 id）
CATEGORIES = [("1", "电影"), ("2", "电视剧"), ("4", "动漫"), ("3", "综艺"),
              ("64", "短剧"), ("5", "海外剧"), ("74", "AI漫剧"), ("72", "音乐"),
              ("73", "电影解说"), ("70", "电竞解说"), ("71", "体育解说")]
SUBS = {
    "1": [("0", "全部"), ("5", "动作片"), ("29", "悬疑片"), ("6", "喜剧片"),
          ("7", "爱情片"), ("8", "科幻片"), ("9", "恐怖片"), ("10", "剧情片"),
          ("11", "战争片"), ("36", "动画片"), ("20", "纪录片"), ("38", "灾难片"),
          ("61", "犯罪片")],
    "2": [("0", "全部"), ("12", "国产剧"), ("13", "香港剧"), ("14", "台湾剧"),
          ("15", "欧美剧"), ("16", "日本剧"), ("17", "韩国剧"), ("18", "海外剧"),
          ("19", "泰国剧"), ("69", "新加坡剧")],
    "4": [("0", "全部"), ("30", "中国动漫"), ("31", "日本动漫"), ("32", "韩国动漫"),
          ("33", "欧美动漫")],
    "3": [("0", "全部"), ("22", "大陆综艺"), ("23", "港台综艺"), ("24", "日韩综艺"),
          ("25", "欧美综艺"), ("44", "海外综艺")],
}
AREAS = [("0", "全部"), ("大陆", "大陆"), ("香港", "香港"), ("台湾", "台湾"),
         ("欧美", "俄罗斯,加拿大,德国,意大利,法国,欧美,美国,英国,西班牙"),
         ("日本", "日本"), ("韩国", "韩国"), ("泰国", "泰国"),
         ("其他", "其他,印度,新加坡,马来西亚")]
SORTS = [("d_id", "综合"), ("d_addtime", "最新"), ("d_hits", "最热"),
         ("d_score", "高分")]

QUALITY_KEYS = ("3840", "2160", "1440", "1080", "720", "576", "480", "360", "240")
ADULT_RE = re.compile(
    r"(情色|色情|成人|伦理|倫理|理论|理論|三级|三級|无码|無碼|有码|有碼|步兵|"
    r"骑兵|騎兵|福利|自拍|探花|偷拍|露点|露點|激情|肉番|里番|裏番|岛国|島國|"
    r"島国|情欲|情慾|淫|同性)", re.I)
TOKEN_TTL_MS = 1800000  # 30 分钟
CACHE_TTL = 300
API_CONNECT_TIMEOUT = 8
API_READ_TIMEOUT = 18
CTRL_RE = re.compile(r"[\x00-\x1f\x7f]")
_CTX = ssl._create_unverified_context()  # App 的 OkHttp 是 trust-all

# 本机 VPN 代理端口（壳内 Python 不走系统 VPN，需要显式接管）
PROXY_PORTS = (10809, 10808, 7890, 7891, 7897, 8118, 9999, 2080, 20171,
               20170, 10810, 1080, 8888, 9090, 7892, 7893, 25373)
_PROXY_PICKED = [None]          # None=未扫到；"http://127.0.0.1:PORT"
_PROXY_DONE = [False]

# 原版 ext.msg 默认配置（解密 DJ.json 里 csp_Guazi 的 ext.msg 所得），
# 备注 / 线路前缀 / 简介前缀都取自这里；ext 传 msg 时以 msg 为准。
# 默认不再注入营销文案（指南 #94）；ext 传 msg 时按 msg 解析并覆盖。
DEFAULT_JIDUO = {
    "vle": "", "wwn": "", "grm": "瓜子影视", "hnd": "", "zya": "1",
    "nkw": "", "ztl": "", "wca": "", "mgg": "",
}
_EPISODE_TYPES = ("电视剧", "动漫", "综艺", "短剧", "AI漫剧")

# ============================== 基础工具 ==============================
def _clean_str(s):
    if s is None:
        return ""
    return CTRL_RE.sub("", str(s)).strip()

def _java_hash(s):
    h = 0
    for ch in str(s):
        h = (31 * h + ord(ch)) & 0xFFFFFFFF
    if h >= 0x80000000:
        h -= 0x100000000
    return h

def _int4(v):
    v = v & 0xFFFFFFFF
    if v >= 0x80000000:
        v -= 0x100000000
    return struct.pack(">i", v)

def _rand16():
    return "".join(random.choice(RAND_CHARS) for _ in range(16))

def _md5_upper(s):
    return hashlib.md5(s.encode("utf-8")).hexdigest().upper()

def _hex_upper(b):
    return "".join("%02X" % x for x in b)

def _qnum(k):
    """清晰度键 -> 像素高度；无法识别返回 0。"""
    s = str(k).strip().lower()
    m = re.search(r"(\d{3,4})", s)
    if m:
        return int(m.group(1))
    if s in ("4k", "uhd", "2160p", "原画"):
        return 2160
    if s in ("8k", "4320p"):
        return 4320
    if s in ("2k", "1440p"):
        return 1440
    return 0

def _qlabel(n):
    if n >= 2160:
        return "4K"
    if n >= 1440:
        return "2K"
    if n >= 1080:
        return "1080P"
    if n >= 720:
        return "720P"
    if n >= 480:
        return "480P"
    if n > 0:
        return "%dP" % n
    return ""

def _sanitize(name):
    return str(name or "").replace("$", " ").replace("#", " ").replace("|", " ").strip()

# ============================== AES-128-CBC（纯标准库） ==============================
_SBOX = bytes.fromhex(
    "637c777bf26b6fc53001672bfed7ab76ca82c97dfa5947f0add4a2af9ca472c0"
    "b7fd9326363ff7cc34a5e5f171d8311504c723c31896059a071280e2eb27b275"
    "09832c1a1b6e5aa0523bd6b329e32f8453d100ed20fcb15b6acbbe394a4c58cf"
    "d0efaafb434d338545f9027f503c9fa851a3408f929d38f5bcb6da2110fff3d2"
    "cd0c13ec5f974417c4a77e3d645d197360814fdc222a908846eeb814de5e0bdb"
    "e0323a0a4906245cc2d3ac629195e479e7c8376d8dd54ea96c56f4ea657aae08"
    "ba78252e1ca6b4c6e8dd741f4bbd8b8a703eb5664803f60e613557b986c11d9e"
    "e1f8981169d98e949b1e87e9ce5528df8ca1890dbfe6426841992d0fb054bb16")
_INV_SBOX = bytearray(256)
for _i, _v in enumerate(_SBOX):
    _INV_SBOX[_v] = _i
_INV_SBOX = bytes(_INV_SBOX)
_RCON = [0x01, 0x02, 0x04, 0x08, 0x10, 0x20, 0x40, 0x80, 0x1b, 0x36, 0x6c]

def _xtime(a):
    a <<= 1
    if a & 0x100:
        a = (a ^ 0x1b) & 0xff
    return a

def _mul(a, b):
    r = 0
    while b:
        if b & 1:
            r ^= a
        a = _xtime(a)
        b >>= 1
    return r

def _expand_key(key):
    nk = len(key) // 4
    nr = nk + 6
    w = [[key[4 * i], key[4 * i + 1], key[4 * i + 2], key[4 * i + 3]]
         for i in range(nk)]
    for i in range(nk, 4 * (nr + 1)):
        t = list(w[i - 1])
        if i % nk == 0:
            t = t[1:] + t[:1]
            t = [_SBOX[b] for b in t]
            t[0] ^= _RCON[i // nk - 1]
        elif nk > 6 and i % nk == 4:
            t = [_SBOX[b] for b in t]
        w.append([w[i - nk][j] ^ t[j] for j in range(4)])
    return w, nr

def _add_round_key(s, w, rnd):
    for c in range(4):
        k = w[rnd * 4 + c]
        for r in range(4):
            s[r][c] ^= k[r]

def _encrypt_block(block, w, nr):
    s = [[block[r + 4 * c] for c in range(4)] for r in range(4)]
    _add_round_key(s, w, 0)
    for rnd in range(1, nr + 1):
        for r in range(4):
            for c in range(4):
                s[r][c] = _SBOX[s[r][c]]
        for r in range(1, 4):
            s[r] = s[r][r:] + s[r][:r]
        if rnd != nr:
            for c in range(4):
                a0, a1, a2, a3 = s[0][c], s[1][c], s[2][c], s[3][c]
                s[0][c] = _mul(a0, 2) ^ _mul(a1, 3) ^ a2 ^ a3
                s[1][c] = a0 ^ _mul(a1, 2) ^ _mul(a2, 3) ^ a3
                s[2][c] = a0 ^ a1 ^ _mul(a2, 2) ^ _mul(a3, 3)
                s[3][c] = _mul(a0, 3) ^ a1 ^ a2 ^ _mul(a3, 2)
        _add_round_key(s, w, rnd)
    return bytes(s[r][c] for c in range(4) for r in range(4))

def _decrypt_block(block, w, nr):
    s = [[block[r + 4 * c] for c in range(4)] for r in range(4)]
    _add_round_key(s, w, nr)
    for rnd in range(nr - 1, -1, -1):
        for r in range(1, 4):
            s[r] = s[r][-r:] + s[r][:-r]
        for r in range(4):
            for c in range(4):
                s[r][c] = _INV_SBOX[s[r][c]]
        _add_round_key(s, w, rnd)
        if rnd != 0:
            for c in range(4):
                a0, a1, a2, a3 = s[0][c], s[1][c], s[2][c], s[3][c]
                s[0][c] = _mul(a0, 14) ^ _mul(a1, 11) ^ _mul(a2, 13) ^ _mul(a3, 9)
                s[1][c] = _mul(a0, 9) ^ _mul(a1, 14) ^ _mul(a2, 11) ^ _mul(a3, 13)
                s[2][c] = _mul(a0, 13) ^ _mul(a1, 9) ^ _mul(a2, 14) ^ _mul(a3, 11)
                s[3][c] = _mul(a0, 11) ^ _mul(a1, 13) ^ _mul(a2, 9) ^ _mul(a3, 14)
    return bytes(s[r][c] for c in range(4) for r in range(4))

def _pkcs7_pad(data):
    n = 16 - len(data) % 16
    return data + bytes([n]) * n

def _pkcs7_unpad(data):
    if not data:
        return data
    n = data[-1]
    if n < 1 or n > 16 or len(data) < n:
        return data
    return data[:-n]

def aes_encrypt(raw, key, iv):
    if _CAES is not None:  # 有 pycryptodome 时走 C 实现
        try:
            return _CAES.new(key, _CAES.MODE_CBC, iv).encrypt(_pkcs7_pad(raw))
        except Exception:
            pass
    w, nr = _expand_key(key)
    data = _pkcs7_pad(raw)
    out = b""
    prev = iv
    for i in range(0, len(data), 16):
        blk = bytes(x ^ y for x, y in zip(data[i:i + 16], prev))
        prev = _encrypt_block(blk, w, nr)
        out += prev
    return out

def aes_decrypt(raw, key, iv):
    if _CAES is not None:
        try:
            dec = _CAES.new(key, _CAES.MODE_CBC, iv).decrypt(raw)
            return _pkcs7_unpad(dec)
        except Exception:
            pass
    w, nr = _expand_key(key)
    out = b""
    prev = iv
    for i in range(0, len(raw) - len(raw) % 16, 16):
        blk = raw[i:i + 16]
        dec = _decrypt_block(blk, w, nr)
        out += bytes(x ^ y for x, y in zip(dec, prev))
        prev = blk
    return _pkcs7_unpad(out)

# ============================== RSA PKCS#1 v1.5（纯标准库） ==============================
def _der_read(b, i):
    tag = b[i]
    i += 1
    ln = b[i]
    i += 1
    if ln & 0x80:
        n = ln & 0x7f
        ln = int.from_bytes(b[i:i + n], "big")
        i += n
    return tag, b[i:i + ln], i + ln

def _parse_private(der):
    _, seq, _ = _der_read(der, 0)
    i = 0
    _, _ver, i = _der_read(seq, i)
    tag2, _v2, i2 = _der_read(seq, i)
    if tag2 == 0x02:
        pkcs1 = seq
    else:
        _, octets, _ = _der_read(seq, i2)
        _, pkcs1, _ = _der_read(octets, 0)
    j = 0
    _, _v, j = _der_read(pkcs1, j)
    _, n, j = _der_read(pkcs1, j)
    _, e, j = _der_read(pkcs1, j)
    _, d, j = _der_read(pkcs1, j)
    return int.from_bytes(n, "big"), int.from_bytes(e, "big"), int.from_bytes(d, "big")

def _parse_public(der):
    _, spki, _ = _der_read(der, 0)
    i = 0
    _, _alg, i = _der_read(spki, i)
    _, bits, i = _der_read(spki, i)
    if bits and bits[0] == 0:
        bits = bits[1:]
    _, rs, _ = _der_read(bits, 0)
    j = 0
    _, n, j = _der_read(rs, j)
    _, e, j = _der_read(rs, j)
    return int.from_bytes(n, "big"), int.from_bytes(e, "big")

_RSA_PRIV = None
_RSA_PUB = None

def _rsa_private():
    global _RSA_PRIV
    if _RSA_PRIV is None:
        _RSA_PRIV = _parse_private(base64.b64decode(RSA_PRIVATE_B64))
    return _RSA_PRIV

def _rsa_public():
    global _RSA_PUB
    if _RSA_PUB is None:
        _RSA_PUB = _parse_public(base64.b64decode(RSA_PUBLIC_B64))
    return _RSA_PUB

def rsa_encrypt_b64(msg):
    n, e = _rsa_public()
    k = (n.bit_length() + 7) // 8
    ps = bytearray()
    need = k - 3 - len(msg)
    if need < 8:
        raise ValueError("RSA 明文过长")
    while len(ps) < need:
        ps.append(random.randint(1, 255))
    eb = b"\x00\x02" + bytes(ps) + b"\x00" + msg
    return base64.b64encode(pow(int.from_bytes(eb, "big"), e, n)
                            .to_bytes(k, "big")).decode()

def rsa_decrypt_b64(s):
    n, _e, d = _rsa_private()
    k = (n.bit_length() + 7) // 8
    c = base64.b64decode(s)
    em = pow(int.from_bytes(c, "big"), d, n).to_bytes(k, "big")
    if em[0] != 0 or em[1] != 2:
        raise ValueError("RSA 解密填充异常")
    idx = em.find(b"\x00", 2)
    if idx < 0:
        raise ValueError("RSA 解密分隔符缺失")
    return em[idx + 1:]

# ============================== 设备与旧 ext.msg（保留旧版能力） ==============================
def _rc4(key, data):
    s = list(range(256))
    j = 0
    for i in range(256):
        j = (j + s[i] + key[i % len(key)]) & 0xFF
        s[i], s[j] = s[j], s[i]
    out = bytearray()
    i = j = 0
    for b in data:
        i = (i + 1) & 0xFF
        j = (j + s[i]) & 0xFF
        s[i], s[j] = s[j], s[i]
        out.append(b ^ s[(s[i] + s[j]) & 0xFF])
    return bytes(out)

def pwx_decrypt(msg):
    """旧版 ext.msg 解密：AES-CBC + 换位 + g-l 偏移 + RC4。"""
    if msg is None or len(msg) <= 16:
        raise ValueError("msg 长度不足")
    prefix = msg[:16]
    key_iv = prefix.encode("utf-8")
    inner = _pkcs7_unpad(aes_decrypt(base64.b64decode(msg[16:]), key_iv, key_iv))
    if not inner:
        raise ValueError("msg 解密失败")
    text = inner.decode("utf-8")
    chars = list(text)
    if len(chars) <= 32:
        raise ValueError("msg 长度不足")
    chars[23], chars[32] = chars[32], chars[23]
    fixed = "".join(chr(ord(c) - 6) if "g" <= c <= "l" else c for c in chars)
    if len(fixed) % 2 != 0 or not re.fullmatch(r"[0-9a-f]+", fixed):
        raise ValueError("msg hex 非法")
    return _rc4(prefix[:6].encode("utf-8"), bytes.fromhex(fixed)).decode("utf-8")

def parse_jiduo(msg):
    parts = pwx_decrypt(msg).split("@@@")
    if len(parts) != 5:
        raise ValueError("瓜子配置参数错误")
    pair = parts[1].split(",", 1)
    five = parts[4].split("$$$")
    if len(pair) != 2 or len(five) != 5:
        raise ValueError("瓜子配置参数错误")
    hnd = parts[3].replace("------->", "👉")
    if not hnd.endswith("👉"):
        hnd = "需要左滑确认指纹👉"
    return {"vle": pair[0], "wwn": pair[1], "grm": parts[2], "hnd": hnd,
            "zya": five[0], "nkw": five[1], "ztl": five[2], "wca": five[3],
            "mgg": five[4]}

# ============================== DoH（绕 DNS 污染） ==============================
_DOH_PROVIDERS = (
    ("dns.alidns.com", ("223.5.5.5", "223.6.6.6")),
    ("doh.pub", ("119.29.29.29", "119.28.28.28")),
    ("doh.360.cn", ("101.226.4.6", "218.30.118.6")),
    ("cloudflare-dns.com", ("1.1.1.1", "1.0.0.1")),
    ("dns.google", ("8.8.8.8", "8.8.4.4")),
)
_DOH_JSON = ("https://dns.alidns.com/resolve?name=%s&type=1",
             "https://doh.pub/dns-query?name=%s&type=A",
             "https://dns.google/resolve?name=%s&type=A",
             "https://cloudflare-dns.com/dns-query?name=%s&type=A")
_DOH_CACHE = {}
_DOH_FAIL = {}
_LOG_DIRS = ("/sdcard/Download", "/storage/emulated/0/Download", "/sdcard",
             "/storage/emulated/0", "/tmp")

def gz_log(msg):
    for d in _LOG_DIRS:
        try:
            if os.path.isdir(d):
                with open(os.path.join(d, "瓜子日志.txt"), "a",
                          encoding="utf-8") as f:
                    f.write("%s %s\n" % (time.strftime("%H:%M:%S"), msg))
                return
        except Exception:
            continue

def _build_dns_query(host, tid):
    q = struct.pack(">HHHHHH", tid, 0x0100, 1, 0, 0, 0)
    for part in host.split("."):
        q += bytes([len(part)]) + part.encode("ascii")
    q += b"\x00" + struct.pack(">HH", 1, 1)
    return q

def _parse_dns_full(data, tid):
    ips = []
    has_cname = False
    try:
        if len(data) < 12 or struct.unpack(">H", data[0:2])[0] != tid:
            return ips, has_cname
        off = 12
        qd, an = struct.unpack(">HH", data[4:8])
        for _ in range(qd):
            while True:
                ln = data[off]
                if ln == 0:
                    off += 1
                    break
                if ln & 0xC0 == 0xC0:
                    off += 2
                    break
                off += 1 + ln
            off += 4
        for _ in range(an):
            if data[off] & 0xC0 == 0xC0:
                off += 2
            else:
                while data[off] != 0:
                    off += 1 + data[off]
                off += 1
            rtype = struct.unpack(">H", data[off:off + 2])[0]
            rdlen = struct.unpack(">H", data[off + 8:off + 10])[0]
            off += 10
            if rtype == 5:
                has_cname = True
            if rtype == 1 and rdlen == 4:
                ip = socket.inet_ntoa(data[off:off + 4])
                if ip not in ips:
                    ips.append(ip)
            off += rdlen
    except Exception:
        pass
    return ips, has_cname

class _IPDoHConn(http.client.HTTPSConnection):
    def __init__(self, host, port=None, sni_host=None, **kw):
        self._sni_host = sni_host or host
        http.client.HTTPSConnection.__init__(self, host, port, **kw)

    def connect(self):
        self.sock = socket.create_connection(
            (self.host, self.port), self.timeout, self.source_address)
        if self._tunnel_host:
            self._tunnel()
        self.sock = self._context.wrap_socket(
            self.sock, server_hostname=self._sni_host)

class _IPDoHHandler(urllib.request.HTTPSHandler):
    def __init__(self, sni_host):
        urllib.request.HTTPSHandler.__init__(self)
        self.sni_host = sni_host

    def https_open(self, req):
        return self.do_open(_IPDoHConn, req, context=_CTX,
                            sni_host=self.sni_host)

def _doh_ip_resolve(host):
    tid = random.randint(0, 65535)
    q = base64.urlsafe_b64encode(
        _build_dns_query(host, tid)).decode("ascii").rstrip("=")
    suspicious = None
    for sni, ips in _DOH_PROVIDERS:
        opener = urllib.request.build_opener(
            urllib.request.ProxyHandler({}), _IPDoHHandler(sni))
        for ip in ips:
            try:
                req = urllib.request.Request(
                    "https://%s/dns-query?dns=%s" % (ip, q),
                    headers={"Accept": "application/dns-message"})
                with opener.open(req, timeout=3) as resp:
                    got, has_cname = _parse_dns_full(resp.read(), tid)
                if got:
                    if has_cname or len(got) >= 2:
                        return got
                    if suspicious is None:
                        suspicious = got
            except Exception:
                continue
    return suspicious

class _DoHConn(http.client.HTTPSConnection):
    def connect(self):
        ips = doh_resolve(self.host)
        if not ips:
            http.client.HTTPSConnection.connect(self)
            return
        last = None
        for ip in ips[:4]:
            try:
                self.sock = socket.create_connection(
                    (ip, self.port), 8, self.source_address)
                if self._tunnel_host:
                    self._tunnel()
                self.sock = self._context.wrap_socket(
                    self.sock, server_hostname=self.host)
                return
            except Exception as e:
                last = e
                try:
                    if self.sock:
                        self.sock.close()
                except Exception:
                    pass
        if last:
            raise last
        http.client.HTTPSConnection.connect(self)

class _DoHHTTPSHandler(urllib.request.HTTPSHandler):
    def https_open(self, req):
        return self.do_open(_DoHConn, req, context=_CTX)

def doh_resolve(host):
    now = time.time()
    ent = _DOH_CACHE.get(host)
    if ent and ent[1] > now:
        return ent[0]
    if _DOH_FAIL.get(host, 0) > now:
        return None
    ips = _doh_ip_resolve(host)
    if not ips:
        ips = []
        late = []
        for tpl in _DOH_JSON:
            try:
                req = urllib.request.Request(
                    tpl % host, headers={"Accept": "application/dns-json"})
                with urllib.request.urlopen(req, timeout=5, context=_CTX) as resp:
                    data = json.loads(resp.read().decode("utf-8", "ignore"))
                ans = data.get("Answer") or []
                got = [str(a["data"]) for a in ans
                       if a.get("type") == 1 and a.get("data")]
                has_cname = any(a.get("type") == 5 for a in ans)
                for ip in got:
                    if ip not in ips and ip not in late:
                        (ips if has_cname else late).append(ip)
            except Exception:
                continue
        ips = ips + late
    if ips:
        _DOH_CACHE[host] = (ips, now + 600)
    else:
        _DOH_FAIL[host] = now + 60
    return ips

def _doh_opener():
    return urllib.request.build_opener(
        urllib.request.ProxyHandler({}), _DoHHTTPSHandler())

def detect_local_proxy(force=False):
    if _PROXY_PICKED[0]:
        return _PROXY_PICKED[0]
    if _PROXY_DONE[0] and not force:
        return None
    _PROXY_DONE[0] = True
    # 串行扫 16 个端口 × 0.4s ≈ 6.4s：TVBox 加载给得宽，忍得住；修狗的加载看门狗
    # 只给几秒，会被判 "source load cancelled" → SpiderNull → 播放给不出地址。
    # 改成一次性并发连，总耗时不超过一次超时，选中的端口仍按列表优先级。
    found = []
    lock = threading.Lock()

    def _probe(port):
        s = None
        try:
            s = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
            s.settimeout(0.4)
            s.connect(("127.0.0.1", port))
            with lock:
                found.append(port)
        except Exception:
            pass
        finally:
            if s is not None:
                try:
                    s.close()
                except Exception:
                    pass

    threads = [threading.Thread(target=_probe, args=(p,), daemon=True)
               for p in PROXY_PORTS]
    for t in threads:
        t.start()
    deadline = time.time() + 0.6
    for t in threads:
        t.join(max(0.0, deadline - time.time()))
    if found:
        found.sort(key=PROXY_PORTS.index)
        _PROXY_PICKED[0] = "http://127.0.0.1:%d" % found[0]
    return _PROXY_PICKED[0]

def _proxy_opener(proxy):
    return urllib.request.build_opener(
        urllib.request.ProxyHandler({"http": proxy, "https": proxy}))

# ============================== 内嵌 HLS 代理（绕播放器 UA 过滤） ==============================
class _EmbeddedProxyHandler(BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def _reply(self, code, body, ctype):
        if isinstance(body, str):
            body = body.encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Access-Control-Allow-Origin", "*")
        self.end_headers()
        try:
            self.wfile.write(body)
        except Exception:
            pass

    def do_GET(self):
        sp = getattr(self.server, "spider", None)
        if sp is None:
            return self._reply(503, "proxy not ready", "text/plain")
        q = urllib.parse.parse_qs(urllib.parse.urlsplit(self.path).query)
        media_url = (q.get("url") or [None])[0]
        action = (q.get("action") or ["ts"])[0]
        if not media_url or not media_url.startswith("http"):
            return self._reply(400, "missing url", "text/plain")
        host = urllib.parse.urlsplit(media_url).netloc.lower()
        if not sp._is_proxy_allowed_host(host):
            return self._reply(403, "forbidden host", "text/plain")
        r = sp._fetch_media(media_url)
        if r is None:
            return self._reply(502, "upstream error", "text/plain")
        status, headers, body = r
        if status != 200:
            return self._reply(status, "upstream %d" % status, "text/plain")
        if action == "m3u8":
            text = body.decode("utf-8", "replace")
            return self._reply(200, sp._rewrite_m3u8(text, media_url),
                               "application/vnd.apple.mpegurl")
        return self._reply(200, body, sp._sniff_media(
            body, media_url, (headers or {}).get("Content-Type", "")))

# ============================== 主体 ==============================
class Spider(_BaseSpider):
    USE_HLS_PROXY = True
    _UA_BLOCKED_HOSTS = ("vd.wmvbo.com", "wmvbo.com")
    _DECOY_HOSTS = ("wanglaoshi.xn--fiqs8s",)
    _UA_PROBE_TTL = 1800
    _PROXY_OK_TTL = 600
    _PROXY_BAD_TTL = 10
    _PROXY_CANDIDATE_PORTS = (9978, 9979, 9980, 9999, 8964, 8965)
    _EMBEDDED_PROXY_HOST = "127.0.0.1"

    def __init__(self, *args, **kwargs):
        try:
            _BaseSpider.__init__(self)
        except Exception:
            pass
        self.hosts = list(HOSTS)
        self._host_index = 0
        self._bad_hosts = {}           # host -> 跳过截止时间
        self._profile_idx = 0
        self._profile_ok = {}          # profile_idx -> 成功次数
        self.token = ""
        self.token_id = ""
        self.token_time = 0
        self.device_new_key = ""
        self.device_old_key = ""
        self._device_scheme = ""
        self._skip_saved_device = False
        self._renew_at = 0
        self._auth_lock = threading.Lock()
        self._cache = {}
        self._nav_cache = None
        self._uri_lines = {}
        self.proxy_str = ""
        self.use_proxy = True
        self.play_ref = PLAY_REFERER
        self.phone_model = DEFAULT_PHONE_MODEL
        self._meta_loaded = False
        self.jiduo = dict(DEFAULT_JIDUO)
        # HLS 本地代理状态
        self._ua_probe_cache = {}
        self._proxy_cache = {}
        self._embedded_proxy_base = ""
        self._embedded_proxy_lock = threading.Lock()
        self._protected_hosts = set(self._UA_BLOCKED_HOSTS)
        self._init_budget_deadline = 0
        self._call_deadline = 0
        self._auth_block_until = 0
        ext = ""
        if args and args[0] is not None:
            ext = args[0]
        if "ext" in kwargs:
            ext = kwargs["ext"]
        if "extend" in kwargs:
            ext = kwargs["extend"]
        self.init(ext)

    # -------------------- 壳接口 --------------------
    def getName(self, *args, **kwargs):
        return "瓜子影视"

    def getDependence(self, *args, **kwargs):
        return ""

    def setExtendInfo(self, extend=""):
        """部分壳用 setExtendInfo 下发 ext，这里等价于 init。"""
        try:
            self.init(extend)
        except Exception:
            pass

    def isVideoFormat(self, url, *args, **kwargs):
        # 直链无扩展名，必须按 URL 判断为视频，否则壳一直等解析
        return bool(url) and str(url).startswith("http")

    def manualVideoCheck(self, *args, **kwargs):
        return False

    def init(self, extend=""):
        cfg = {}
        if extend:
            try:
                cfg = json.loads(extend) if isinstance(extend, str) else dict(extend)
            except Exception:
                cfg = {}
        if not isinstance(cfg, dict):
            cfg = {}
        for key, attr in (("code", "code"), ("Version", "version"),
                          ("Ver", "ver"), ("PackageName", "packagename")):
            v = _clean_str(cfg.get(key))
            if v:
                prof = dict(HEADER_PROFILES[0])
                prof[key.lower() if key != "Version" else "version"] = v
                HEADER_PROFILES[0] = prof
        sites = _clean_str(cfg.get("sites") or cfg.get("host"))
        if sites:
            lst = [x.strip().rstrip("/") for x in sites.split(",") if x.strip()]
            if lst:
                self.hosts = lst
        proxy = _clean_str(cfg.get("proxy"))
        self.proxy_str = (proxy if "://" in proxy else "http://" + proxy) if proxy \
            else (detect_local_proxy() or "")
        if "use_proxy" in cfg:
            self.use_proxy = bool(cfg.get("use_proxy"))
            self.USE_HLS_PROXY = self.use_proxy
        if cfg.get("msg"):
            try:
                self.jiduo = parse_jiduo(str(cfg["msg"]))
            except Exception:
                self.jiduo = dict(DEFAULT_JIDUO)
        # 改名：ext.msg 解出来的字眼里出现的“集多”统一换成“半糖碎光”。
        if self.jiduo.get("grm", "").find("集多") >= 0:
            self.jiduo = {k: (v.replace("集多", "半糖碎光")
                              if isinstance(v, str) else v)
                          for k, v in self.jiduo.items()}
        self._load_device()
        self._init_budget_deadline = time.time() + 45
        return self.getName()

    # -------------------- 设备身份 --------------------
    def _android_id(self):
        try:
            from java import jclass as _jc
            app = _jc("com.chaquo.python.Python").getPlatform().getApplication()
            aid = _jc("android.provider.Settings$Secure").getString(
                app.getContentResolver(), "android_id")
            if aid:
                return str(aid)
        except Exception:
            pass
        return FALLBACK_ANDROID_ID

    def _real_phone_model(self):
        try:
            from java import jclass as _jc
            build = _jc("android.os.Build")
            model = ("%s-%s" % (build.MANUFACTURER, build.MODEL)).lower()
            if model.strip("-"):
                self.phone_model = model
        except Exception:
            pass
        return self.phone_model

    def _new_key_ms(self):
        now_ms = int(time.time() * 1000)
        return hashlib.sha1(
            (str(now_ms) + self._android_id()).encode("utf-8")
        ).hexdigest().upper()

    def _new_key_uuid(self):
        return hashlib.sha1(str(uuid.uuid4()).encode("utf-8")).hexdigest().upper()

    def _old_key(self, style="aw"):
        """18 字节设备串；style=aw 按嗷呜 dex，style=gz 按 csp_Gz360。"""
        if style == "gz":
            buf = (_int4(int(time.time()))
                   + _int4(random.randint(-0x80000000, 0x7FFFFFFF))
                   + bytes([3, 0])
                   + _int4(_java_hash(self._android_id())))
            mac = hmac.new(HMAC_KEY, buf, hashlib.sha1).digest()
            buf += _int4(_java_hash(base64.b64encode(mac).decode()))
        else:
            rnd_hex = bytes(random.getrandbits(8) for _ in range(8)).hex()
            buf = (_int4(int(time.time()))
                   + _int4(random.randint(-0x80000000, 0x7FFFFFFF))
                   + bytes([3, 0])
                   + _int4(_java_hash(rnd_hex)))
            mac = hmac.new(HMAC_KEY, buf, hashlib.sha1).digest()
            buf += _int4(_java_hash(mac.hex()))
        return buf

    def _schemes(self):
        """候选设备方案：(new_key, old_key, 编码, 记忆标签)。"""
        try:
            remembered = self._device_scheme
        except Exception:
            remembered = ""
        nk_ms = self._new_key_ms()
        nk_uuid = self._new_key_uuid()
        out = []
        if remembered == "501":        # 3.0.6.5 渠道 + base64 设备串
            out.append((nk_uuid, base64.b64encode(self._old_key("gz")).decode(),
                        "b64", "501"))
            out.append((self._new_key_ms(),
                        self._old_key("aw").hex().lower(), "hex", "aw"))
        elif remembered == "aw":       # 嗷呜：hex 设备串
            out.append((nk_ms, self._old_key("aw").hex().lower(), "hex", "aw"))
            out.append((nk_uuid, base64.b64encode(self._old_key("gz")).decode(),
                        "b64", "501"))
        else:
            out.append((nk_ms, self._old_key("aw").hex().lower(), "hex", "aw"))
            out.append((nk_uuid, base64.b64encode(self._old_key("gz")).decode(),
                        "b64", "501"))
            out.append((nk_ms, base64.b64encode(self._old_key("aw")).decode(),
                        "b64", "aw"))
            out.append((nk_uuid, LEGACY_OLD_KEY, "b64", "legacy"))
        return out

    def _device_paths(self):
        dirs = ("/sdcard/Download", "/storage/emulated/0/Download", "/sdcard",
                "/storage/emulated/0", "/tmp",
                os.path.dirname(os.path.abspath(__file__)))
        out = []
        for d in dirs:
            try:
                if os.path.isdir(d):
                    out.append(os.path.join(d, "guazi_device.json"))
            except Exception:
                continue
        return out

    def _load_device(self):
        if self.device_new_key and self.device_old_key:
            return
        if getattr(self, "_skip_saved_device", False):
            return
        for p in self._device_paths():
            try:
                if not os.path.isfile(p):
                    continue
                with open(p, "r", encoding="utf-8") as f:
                    d = json.load(f)
                if d.get("new_key") and d.get("old_key"):
                    self.device_new_key = d["new_key"]
                    self.device_old_key = d["old_key"]
                    self.token = d.get("token", "") or ""
                    self.token_id = d.get("token_id", "") or ""
                    self.token_time = int(d.get("token_time") or 0)
                    self._device_scheme = d.get("scheme", "") or ""
                    return
            except Exception:
                continue

    def _save_device(self):
        data = {"new_key": self.device_new_key,
                "old_key": self.device_old_key,
                "token": self.token, "token_id": self.token_id,
                "token_time": self.token_time,
                "scheme": self._device_scheme}
        for p in self._device_paths():
            try:
                with open(p, "w", encoding="utf-8") as f:
                    json.dump(data, f)
                return
            except Exception:
                continue

    # -------------------- 传输层 --------------------
    def _plain_open(self, req, timeout):
        return urllib.request.build_opener().open(req, timeout=timeout)

    def _post_once(self, opener, url, headers, form, timeout):
        data = urllib.parse.urlencode(form).encode("utf-8")
        req = urllib.request.Request(url, data=data, headers=headers,
                                     method="POST")
        try:
            resp = opener.open(req, timeout=timeout)
            code = int(getattr(resp, "status", 200))
            hdrs = dict(getattr(resp, "headers", {}) or {})
            body = resp.read()
        except urllib.error.HTTPError as he:
            code = int(he.code)
            hdrs = dict(he.headers or {})
            body = he.read()
        if (hdrs.get("Content-Encoding") or "").lower() == "gzip" \
                or body[:2] == b"\x1f\x8b":
            try:
                body = gzip.decompress(body)
            except Exception:
                pass
        return code, body

    def _http_post(self, url, headers, form, timeout=None):
        """返回 (status, bytes)；全部通道失败返回 (None, b"")。"""
        timeout = timeout or (API_CONNECT_TIMEOUT + API_READ_TIMEOUT)
        channels = []
        if self.proxy_str:
            channels.append(("proxy", _proxy_opener(self.proxy_str)))
        channels.append(("plain", urllib.request.build_opener()))
        channels.append(("doh", _doh_opener()))
        if self.proxy_str:
            channels.append(("plain2", urllib.request.build_opener()))
        for name, opener in channels:
            try:
                return self._post_once(opener, url, headers, form, timeout)
            except Exception as e:
                gz_log("post %s %s fail: %s" % (
                    name, url.split("/")[2] if "//" in url else url, str(e)[:90]))
                continue
        return None, b""

    def _http_get(self, url, headers=None, timeout=15, limit=None, follow=True):
        """GET，可限制读取长度；返回 (status, headers, body) 或 (None,{},b"")。"""
        headers = dict(headers or {})
        opener = _doh_opener() if not self.proxy_str else _proxy_opener(self.proxy_str)
        for _ in range(4 if follow else 1):
            try:
                req = urllib.request.Request(url, headers=headers, method="GET")
                resp = opener.open(req, timeout=timeout)
                code = int(getattr(resp, "status", 200))
                hdrs = dict(getattr(resp, "headers", {}) or {})
                body = resp.read(limit) if limit else resp.read()
            except urllib.error.HTTPError as he:
                code = int(he.code)
                hdrs = dict(he.headers or {})
                body = he.read(limit) if limit else he.read()
            except Exception:
                try:
                    resp = urllib.request.build_opener().open(
                        urllib.request.Request(url, headers=headers), timeout=timeout)
                    code = int(getattr(resp, "status", 200))
                    hdrs = dict(getattr(resp, "headers", {}) or {})
                    body = resp.read(limit) if limit else resp.read()
                except Exception:
                    return None, {}, b""
            if code in (301, 302, 303, 307, 308) and follow:
                loc = hdrs.get("Location") or ""
                if not loc:
                    return code, hdrs, body
                url = urllib.parse.urljoin(url, loc)
                continue
            return code, hdrs, body
        return code, hdrs, body

    def _raw_get(self, url, headers=None, timeout=20, limit=None):
        """http.client 直连 GET（不自动跟随重定向，用于媒体探测/代理回源）。"""
        u = urllib.parse.urlsplit(url)
        host = u.hostname
        if not host:
            return None
        port = u.port or (443 if u.scheme == "https" else 80)
        path = (u.path or "/") + (("?" + u.query) if u.query else "")
        try:
            if u.scheme == "https":
                conn = http.client.HTTPSConnection(host, port, timeout=timeout,
                                                   context=_CTX)
            else:
                conn = http.client.HTTPConnection(host, port, timeout=timeout)
            conn.request("GET", path, headers=headers or {})
            resp = conn.getresponse()
            body = resp.read(limit) if limit else resp.read()
            hdrs = dict(resp.getheaders() or {})
            status = resp.status
            try:
                conn.close()
            except Exception:
                pass
            return status, hdrs, body
        except Exception:
            return None

    # -------------------- 加密信封 --------------------
    def _profile_order(self):
        order = [self._profile_idx] + [i for i in range(len(HEADER_PROFILES))
                                       if i != self._profile_idx]
        return order

    def _headers(self, profile_idx, host):
        prof = HEADER_PROFILES[profile_idx]
        return {
            "Cache-Control": "no-cache",
            "lang": "zh_cn",
            "User-Agent": HDR_UA,
            "Content-Type": "application/x-www-form-urlencoded; charset=UTF-8",
            "code": prof["code"],
            "Version": prof["version"],
            "PackageName": prof["packagename"],
            "Ver": prof["ver"],
            "api-ver": prof["ver"],
            "Referer": host,
            "Accept-Encoding": "gzip",
        }

    def _hosts_ordered(self):
        now = time.time()
        good = [h for h in self.hosts
                if self._bad_hosts.get(h, 0) <= now]
        if not good:
            good = list(self.hosts)
        # 上次成功的域名优先
        if self._host_index < len(self.hosts) and self.hosts[self._host_index] in good:
            first = self.hosts[self._host_index]
            good = [first] + [h for h in good if h != first]
        return good

    def _post_envelope(self, profile_idx, path, params):
        aes_key = _rand16()
        aes_iv = _rand16()
        plain = json.dumps(params, ensure_ascii=False,
                           separators=(",", ":")).encode("utf-8")
        request_key = _hex_upper(aes_encrypt(plain, aes_key.encode(),
                                             aes_iv.encode()))
        keys = rsa_encrypt_b64(json.dumps(
            {"key": aes_key, "iv": aes_iv},
            separators=(",", ":")).encode("utf-8"))
        t = str(int(time.time()))
        sign_src = ("token_id=,token=%s,phone_type=1,request_key=%s,"
                    "app_id=1,time=%s,keys=%s%s"
                    % (self.token, request_key, t, keys, SIGN_SALT))
        form = [("token_id", ""), ("token", self.token), ("phone_type", "1"),
                ("request_key", request_key), ("app_id", "1"), ("time", t),
                ("keys", keys), ("signature", _md5_upper(sign_src)),
                ("phone_model", self._real_phone_model()),
                ("ad_version", "1")]
        ordered = self._hosts_ordered()[:6]
        for host in ordered:
            if self._call_deadline and time.time() > self._call_deadline:
                break
            headers = self._headers(profile_idx, host)
            status, body = self._http_post(host + path, headers, form)
            if status is None:
                self._bad_hosts[host] = time.time() + 120
                continue
            try:
                obj = json.loads(body.decode("utf-8", "ignore"))
            except Exception:
                continue
            if not isinstance(obj, dict):
                continue
            try:
                code = int(obj.get("code") or 0)
            except Exception:
                code = 0
            self._host_index = self.hosts.index(host) if host in self.hosts else 0
            return code, obj
        return None, None

    def _envelope(self, path, params, allow_profile_switch=True):
        last = (None, None)
        profiles = self._profile_order() if allow_profile_switch else [self._profile_idx]
        for pi in profiles:
            code, obj = self._post_envelope(pi, path, params)
            if code is None:
                last = (code, obj)
                continue
            if code == 200:
                self._profile_idx = pi
                return code, obj
            last = (code, obj)
            if code in (401, 403):
                continue
            return code, obj
        return last

    def _unwrap(self, outer):
        data = (outer or {}).get("data") if isinstance(outer, dict) else None
        if not isinstance(data, dict):
            return None
        if not data.get("response_key"):
            return data
        try:
            info = json.loads(rsa_decrypt_b64(data.get("keys") or "")
                              .decode("utf-8", "ignore"))
            key = str(info.get("key") or "").encode("utf-8")
            iv = str(info.get("iv") or "").encode("utf-8")
            plain = aes_decrypt(bytes.fromhex(data["response_key"]), key, iv)
            return json.loads(plain.decode("utf-8", "ignore"))
        except Exception:
            return None

    def _apply_auth(self, data):
        if isinstance(data, dict) and data.get("token"):
            self.token = str(data["token"])
            if data.get("app_user_id"):
                self.token_id = str(data["app_user_id"])
            self.token_time = int(time.time() * 1000)
            self._save_device()
            return True
        return False

    def _ensure_auth(self, force=False):
        if not self._auth_lock.acquire(False):
            return False
        try:
            now_ms = int(time.time() * 1000)
            if not force and self.token and now_ms - self.token_time < TOKEN_TTL_MS:
                return True
            if not force and self._auth_block_until > time.time():
                return False
            self._call_deadline = time.time() + 25
            self._load_device()
            if self.token:
                code, outer = self._envelope(
                    "/App/Authentication/Authenticator/refresh", {}, False)
                if code == 200 and self._apply_auth(self._unwrap(outer)):
                    return True
                self.token = ""
            # 已记住的设备先用 refresh/signIn；再尝试各设备派生方案
            schemes = []
            if self.device_new_key and self.device_old_key:
                schemes.append((self.device_new_key, self.device_old_key,
                                "", self._device_scheme or "saved"))
            schemes.extend(self._schemes())
            tried = set()
            for nk, ok, _enc, tag in schemes:
                if (nk, ok) in tried:
                    continue
                tried.add((nk, ok))
                if time.time() > self._init_budget_deadline:
                    break
                params = {"new_key": nk, "old_key": ok}
                code, outer = self._envelope(
                    "/App/Authentication/Device/signIn", params, True)
                if code == 200 and self._apply_auth(self._unwrap(outer)):
                    self.device_new_key, self.device_old_key = nk, ok
                    self._device_scheme = "501" if tag == "501" else (
                        "aw" if tag in ("aw", "saved") else tag)
                    self._save_device()
                    return True
                if code == 403:
                    params["recommend_id"] = ""
                    code2, outer2 = self._envelope(
                        "/App/Authentication/Device/signUp", params, True)
                    if code2 == 200 and self._apply_auth(self._unwrap(outer2)):
                        self.device_new_key, self.device_old_key = nk, ok
                        self._device_scheme = "501" if tag == "501" else (
                            "aw" if tag in ("aw", "saved") else tag)
                        self._save_device()
                        return True
            if not self.token:
                self._auth_block_until = time.time() + 60
            return bool(self.token)
        finally:
            self._call_deadline = 0
            self._auth_lock.release()

    def _api(self, path, params, ttl=0):
        cache_key = None
        if ttl:
            cache_key = path + "|" + json.dumps(params, sort_keys=True,
                                                ensure_ascii=False)
            hit = self._cache.get(cache_key)
            if hit and time.time() - hit[1] < ttl:
                return hit[0]
        if not self._ensure_auth() and not self.token:
            return None
        for attempt in range(2):
            code, outer = self._envelope(path, params)
            if code == 200:
                data = self._unwrap(outer)
                if ttl and data is not None:
                    self._cache[cache_key] = (data, time.time())
                return data
            if code in (401, 403) and attempt == 0:
                self.token = ""
                self._ensure_auth(force=True)
                continue
            gz_log("api %s code=%s" % (path, code))
            return None
        return None

    def _ensure_meta(self):
        if self._meta_loaded:
            return
        self._meta_loaded = True
        try:
            info = self._api("/App/UserInfo/getUserInfo", {}, 600)
            ref = _clean_str((info or {}).get("playRef"))
            if ref.startswith("http"):
                self.play_ref = ref
        except Exception:
            pass

    # -------------------- 列表项 --------------------
    def _fmt_remarks(self, vod_continu):
        """角标：<=0 视为电影；>100000 是日期型 YYMMDD（综艺常见）按 更新至MM/DD；
        其余按 更新至N集。直接拼「更新至261022集」会显示错乱（原文件已修，勿回退）。"""
        try:
            c = int(vod_continu or 0)
        except Exception:
            c = 0
        if c <= 0:
            return "电影"
        if c > 100000:
            s = str(c)
            return "更新至%s/%s" % (s[-4:-2], s[-2:])
        return "更新至%s集" % c

    @staticmethod
    def _pick(d, keys):
        for k in keys:
            v = d.get(k)
            if isinstance(v, (str, int, float)) and str(v).strip():
                return str(v).strip()
        return ""

    def _img(self, pic, host=None):
        p = str(pic or "").strip().replace("\\/", "/").replace("\\", "")
        if not p:
            return ""
        if p.startswith("//"):
            p = "https:" + p
        elif p.startswith("/"):
            p = (host or self.hosts[0]).rstrip("/") + p
        elif not p.lower().startswith("http"):
            p = (host or self.hosts[0]).rstrip("/") + "/" + p.lstrip("/")
        # 原版就是站点原图，不额外拼 @User-Agent（拼了会改变原封面地址）；
        # 再套一层本站图床归一化（WebP->jpg 经 wsrv.nl，仅域名地址置空）
        return _norm_pic(p)

    def _iter_items(self, obj):
        found = []

        def walk(o):
            if isinstance(o, dict):
                for v in o.values():
                    walk(v)
            elif isinstance(o, list):
                if o and all(isinstance(x, dict) for x in o[:3]):
                    first = o[0]
                    has_id = any(first.get(k) for k in
                                 ("vod_id", "c_id", "id", "vid"))
                    has_name = any(first.get(k) for k in
                                   ("vod_name", "c_name", "name", "title"))
                    if has_id and has_name:
                        found.append(o)
                        return
                for v in o:
                    walk(v)

        walk(obj)
        return found

    def _vod_item(self, it):
        """与原版一致：vod_id 带集数（id/continu），备注“品牌更新至N集”。"""
        vid = self._pick(it, ("vod_id", "c_id", "id", "vid"))
        name = _sanitize(self._pick(it, ("vod_name", "c_name", "name",
                                                "title", "vod_title")))
        if not vid or not name:
            return None
        tags = str(it.get("tags") or "")
        if ADULT_RE.search(tags):
            return None
        try:
            continu = int(it.get("vod_continu") or 0)
        except Exception:
            continu = 0
        d_type = _clean_str(it.get("d_type"))
        if d_type not in _EPISODE_TYPES and continu == 0:
            continu = 1
        pic = self._pick(it, ("vod_pic", "c_pic", "pic", "vod_pic_thumb",
                              "img", "cover", "vod_pic_slide"))
        return {"vod_id": "%s/%d" % (vid, continu), "vod_name": name,
                "vod_pic": self._img(pic),
                # 角标用站点原始 vod_continu 判定（日期型/电影各自走格式），
                # 不带营销前缀 —— 指南 #94：列表字段只反映真实取源信息
                "vod_remarks": self._fmt_remarks(it.get("vod_continu"))}

    def _vod_list(self, obj):
        out = []
        seen = set()
        for arr in self._iter_items(obj):
            for it in arr:
                if not isinstance(it, dict):
                    continue
                item = self._vod_item(it)
                if not item:
                    continue
                key = item["vod_id"] or item["vod_name"]
                if key in seen:
                    continue
                seen.add(key)
                out.append(item)
        return out

    # -------------------- 导航/筛选 --------------------
    def _local_home(self):
        classes = [{"type_id": t, "type_name": n} for t, n in CATEGORIES]
        years = [(str(y), str(y)) for y in range(time.localtime().tm_year,
                                                 time.localtime().tm_year - 11,
                                                 -1)]
        filters = {}
        for tid, _name in CATEGORIES:
            fl = []
            if tid in SUBS:
                fl.append({"key": "sub", "name": "类型",
                           "value": [{"n": n, "v": v} for v, n in SUBS[tid]]})
            fl.append({"key": "area", "name": "地区",
                       "value": [{"n": n, "v": v} for v, n in AREAS]})
            fl.append({"key": "year", "name": "年份",
                       "value": [{"n": "全部", "v": "0"}] +
                                [{"n": y, "v": y} for y, _ in years]})
            fl.append({"key": "sort", "name": "排序",
                       "value": [{"n": n, "v": v} for v, n in SORTS]})
            filters[tid] = fl
        return {"class": classes, "filters": filters}

    def _load_nav(self):
        if self._nav_cache is not None:
            return self._nav_cache
        for path in ("/App/Resource/Config/getVodNav",
                     "/App/Resource/Config/getNav"):
            obj = self._api(path, {}, 600)
            if not obj:
                continue
            classes, filters = self._parse_nav(obj)
            if len(classes) >= 2:
                self._nav_cache = (classes, filters)
                return self._nav_cache
        self._nav_cache = False
        return self._nav_cache

    def _parse_nav(self, obj):
        classes = []
        filters = {}

        def flatten(o):
            if isinstance(o, dict):
                for v in o.values():
                    for x in flatten(v):
                        yield x
            elif isinstance(o, list):
                for v in o:
                    if isinstance(v, dict):
                        yield v
                    else:
                        for x in flatten(v):
                            yield x

        for it in flatten(obj):
            tid = it.get("type_id") or it.get("tid") or it.get("nav_id")
            tname = it.get("type_name") or it.get("nav_name") or it.get("name")
            if tid is None or not tname or not str(tid).isdigit():
                continue
            cid = str(tid)
            groups = it.get("filter") or it.get("filters") or it.get("extend") or []
            items = []
            if isinstance(groups, list):
                for g in groups:
                    if not isinstance(g, dict):
                        continue
                    key = g.get("key") or g.get("k")
                    vals = g.get("value") or g.get("values") or g.get("list")
                    if not key or not isinstance(vals, list):
                        continue
                    arr = []
                    for v in vals:
                        if not isinstance(v, dict):
                            continue
                        n = v.get("n") or v.get("name") or v.get("show_name")
                        val = v.get("v")
                        if val is None:
                            val = v.get("value")
                        if n is None or val is None:
                            continue
                        arr.append({"n": str(n), "v": str(val)})
                    if arr:
                        items.append({"key": str(key),
                                      "name": str(g.get("name") or key),
                                      "value": arr})
            if items:
                filters[cid] = items
            classes.append({"type_id": cid, "type_name": str(tname)})
        seen = set()
        uniq = []
        for c in classes:
            if c["type_id"] in seen:
                continue
            seen.add(c["type_id"])
            uniq.append(c)
        return uniq, filters

    # -------------------- 线路/剧集 --------------------
    def _lines(self, vid):
        if vid in self._uri_lines:
            return self._uri_lines[vid]
        groups = []
        # 1) 一次给出全部线路
        try:
            obj = self._api("/App/Resource/Vod/vurlDetail", {
                "vod_id": vid, "token_id": self.token_id,
                "token": self.token, "mobile_time": str(int(time.time())),
            }, 60)
            groups = self._parse_groups(obj)
        except Exception:
            groups = []
        # 2) Vurl/show 逐条枚举（与 App 的 vurl_cloud_id 维度一致）
        if not groups:
            for cid in ("2", "1", "3", "4"):
                obj = self._api("/App/Resource/Vurl/show",
                                {"vurl_cloud_id": cid, "vod_d_id": vid}, 60)
                g = self._parse_groups(obj)
                if not g:
                    continue
                for it in g:
                    it["cid"] = cid
                    if not it.get("name"):
                        it["name"] = "线路" + cid
                groups.extend(g)
                if cid == "2":
                    break
        seen = set()
        out = []
        for g in groups:
            eps = g.get("eps") or []
            if not eps:
                continue
            sig = hashlib.md5("#".join(
                "%s:%s" % (q, p) for e in eps for q, p in e["cands"]
            ).encode("utf-8")).hexdigest()
            if sig in seen:
                continue
            seen.add(sig)
            out.append(g)
        for i, g in enumerate(out):
            if not g.get("name"):
                g["name"] = "%s%d" % (self.jiduo.get("grm") or "瓜子影视", i + 1)
        self._uri_lines[vid] = out
        return out

    def _parse_groups(self, obj):
        groups = []

        def cands_of(play):
            """每个 play 键就是一条线路/一个清晰度（保持 App 原样，不合并）。"""
            items = []
            if isinstance(play, dict):
                for k, v in play.items():
                    p = ""
                    if isinstance(v, dict):
                        p = str(v.get("param") or v.get("url") or "")
                    elif isinstance(v, str):
                        p = v
                    p = _sanitize(p)
                    if p:
                        items.append((str(k), _qnum(k), p))
            elif isinstance(play, str):
                p = _sanitize(play)
                if p:
                    items.append(("", 0, p))
            return items

        def walk(o, ctx):
            if isinstance(o, dict):
                play = o.get("play")
                if play:
                    title = (o.get("title") or o.get("name") or o.get("episode")
                             or o.get("vod_name") or "")
                    for line_name, q, p in cands_of(play):
                        groups.append({
                            "name": line_name or ctx.get("name") or "",
                            "cid": ctx.get("cid"),
                            "eps": [{"name": str(title), "cands": [(q, p)]}],
                        })
                    return
                nctx = dict(ctx)
                for k in ("name", "cloud_name", "vurl_cloud_name", "vurl_name",
                          "source_name", "title"):
                    if isinstance(o.get(k), str) and o.get(k):
                        nctx["name"] = o.get(k)
                        break
                if o.get("vurl_cloud_id") is not None:
                    nctx["cid"] = o.get("vurl_cloud_id")
                for v in o.values():
                    walk(v, nctx)
            elif isinstance(o, list):
                for v in o:
                    walk(v, ctx)

        walk(obj, {})
        merged = {}
        order = []
        for g in groups:
            key = "%s|%s" % (g.get("cid"), g.get("name") or "")
            if key not in merged:
                merged[key] = {"name": g.get("name") or "",
                               "cid": g.get("cid"), "eps": []}
                order.append(key)
            merged[key]["eps"].extend(g["eps"])
        return [merged[k] for k in order]

    # -------------------- 壳接口 --------------------
    def _home_recommend(self):
        """原版首页推荐：indexList tid=1、按 d_hits 取前 12 条。"""
        self._ensure_meta()
        data = self._api("/App/IndexList/indexList", {
            "area": "0", "year": "0", "pageSize": "30", "sort": "d_hits",
            "page": "1", "tid": "1"}, 300)
        items = self._vod_list(data)[:12]
        if not items:
            # 推荐位改版时才回退到 choiceList
            items = self._vod_list(
                self._api("/App/IndexList/choiceList", {"pid": "1"}, 300))
        return items

    def homeContent(self, *args, **kwargs):
        base = self._local_home()
        nav = self._load_nav()
        if nav:
            _classes, filters = nav
            # 分类保留原版 11 项；筛选优先用 App 下发的真实选项
            for tid, fl in filters.items():
                if fl:
                    base["filters"][tid] = fl
        try:
            base["list"] = self._home_recommend()
        except Exception as e:
            base["list"] = []
        return base

    home = homeContent

    def homeVideoContent(self, *args, **kwargs):
        try:
            return {"list": self._home_recommend()}
        except Exception:
            return {"list": []}

    homeVod = homeVideoContent

    def _cat_params(self, tid, page, extend):
        return {
            "area": _clean_str(extend.get("area")) or "0",
            "year": _clean_str(extend.get("year")) or "0",
            "pageSize": "30",
            "sort": _clean_str(extend.get("sort")) or "d_id",
            "sub": _clean_str(extend.get("sub")) or "0",
            "page": str(page),
            "tid": str(tid),
        }

    def categoryContent(self, *args, **kwargs):
        tid, pg, extend = "1", 1, {}
        if args:
            if len(args) > 0 and args[0] is not None:
                tid = args[0]
            if len(args) > 1 and args[1] is not None:
                pg = args[1]
            if len(args) > 3 and isinstance(args[3], dict):
                extend = args[3]
            elif len(args) > 2 and isinstance(args[2], dict):
                extend = args[2]
        for k in ("tid", "type_id"):
            if k in kwargs and kwargs[k] is not None:
                tid = kwargs[k]
        for k in ("pg", "page"):
            if k in kwargs and kwargs[k] is not None:
                pg = kwargs[k]
        if isinstance(kwargs.get("extend"), dict):
            extend = kwargs["extend"]
        extend = extend if isinstance(extend, dict) else {}
        try:
            page = max(1, int(pg))
        except Exception:
            page = 1
        tid = _clean_str(tid) or "1"
        paths = ["/App/IndexList/indexList"]
        if tid == "64":
            paths = ["/App/Resource/ShortDramaChannel/showList",
                     "/App/Resource/Vod/microVodList"] + paths
        for path in paths:
            data = self._api(path, self._cat_params(tid, page, extend), 300)
            items = self._vod_list(data) if data else []
            if items:
                total = 0
                if isinstance(data, dict):
                    try:
                        total = int(data.get("total") or 0)
                    except Exception:
                        total = 0
                pagecount = max(page, (total + 29) // 30) if total else 9999
                return {"list": items, "page": page, "pagecount": pagecount,
                        "limit": 30, "total": total or 999999}
        return {"list": [], "page": page, "pagecount": page, "limit": 30,
                "total": 0}

    category = categoryContent

    def detailContent(self, *args, **kwargs):
        ids = None
        if args:
            ids = args[0]
        if "ids" in kwargs:
            ids = kwargs["ids"]
        if isinstance(ids, (list, tuple)):
            vid = _clean_str(ids[0]) if ids else ""
        else:
            vid = _clean_str(ids)
        vid = vid.split("/")[0]
        if not vid:
            return {"list": []}
        info = self._api("/App/IndexPlay/playInfo", {
            "token_id": self.token_id, "vod_id": vid,
            "mobile_time": str(int(time.time())), "token": self.token,
        }, 120) or {}
        vi = info.get("vodInfo") if isinstance(info, dict) else None
        if not isinstance(vi, dict) or not vi:
            # 原版行为：拿不到 vodInfo 视为无详情
            return {"list": []}
        lines = self._lines(vid)
        play_from, play_url = [], []
        grm = self.jiduo.get("grm") or "瓜子影视"
        for ln in lines:
            eps = []
            for idx, ep in enumerate(ln.get("eps") or []):
                name = _sanitize(ep.get("name")) or ("第%d集" % (idx + 1))
                cands = []
                for q, p in (ep.get("cands") or []):
                    # showOne 的 resolution 沿用原版 "param||分辨率" 语法
                    if q >= 240 and "||" not in p:
                        p = p + "||" + str(q)
                    cands.append([q, p])
                best = cands[0][0] if cands else 0
                payload = {"v": 2, "vid": vid, "q": best, "n": name,
                           "i": idx, "c": cands}
                b64 = base64.b64encode(json.dumps(
                    payload, separators=(",", ":")).encode("utf-8")).decode()
                eps.append(name + "$" + b64)
            if eps:
                line_name = _sanitize(ln.get("name"))
                play_from.append("%s-%s" % (grm, line_name) if line_name else grm)
                play_url.append("#".join(eps))
        item = {
            "vod_id": vid,
            "vod_name": _sanitize(vi.get("vod_name")),
            "vod_pic": self._img(vi.get("vod_pic")),
            "vod_year": _clean_str(vi.get("vod_year") or vi.get("vod_addtime")),
            "vod_area": _clean_str(vi.get("vod_area")),
            "vod_actor": _clean_str(vi.get("vod_actor")),
            "vod_director": _clean_str(vi.get("vod_director")),
            "vod_remarks": _clean_str(vi.get("new_continue")),
            # 不再拼接「XX为您介绍剧情👉」引导语，只保留站点原简介
            "vod_content": _clean_str(vi.get("vod_use_content")
                                       or vi.get("vod_content")),
            "vod_play_from": "$$$".join(play_from),
            "vod_play_url": "$$$".join(play_url),
        }
        if not play_url:
            item["vod_remarks"] = item["vod_remarks"] or "暂无片源"
        return {"list": [item]}

    detail = detailContent

    def searchContent(self, *args, **kwargs):
        key, pg = "", 1
        if args:
            key = args[0] if len(args) > 0 and args[0] is not None else ""
            if len(args) > 2 and args[2] is not None:
                pg = args[2]
        for k in ("key", "keyword", "wd"):
            if k in kwargs and kwargs[k] is not None:
                key = kwargs[k]
        for k in ("pg", "page"):
            if k in kwargs and kwargs[k] is not None:
                pg = kwargs[k]
        key = _clean_str(key)
        try:
            page = max(1, int(pg))
        except Exception:
            page = 1
        if not key:
            return {"list": [], "page": page, "pagecount": 1}
        data = self._api("/App/Index/findMoreVod", {
            "keywords": key, "order_val": "1", "page": str(page)})
        return {"list": self._vod_list(data), "page": page, "pagecount": 9999,
                "limit": 30}

    search = searchContent

    # -------------------- 播放 --------------------
    def _resolve(self, param, flag=""):
        raw = _clean_str(param)
        if not raw:
            return ""
        if raw.startswith("http"):
            return raw
        resolution = ""
        if "||" in raw:
            raw, tail = raw.split("||", 1)
            resolution = tail.split("@")[0]
        params = {}
        for seg in raw.split("&"):
            if "=" in seg:
                k, v = seg.split("=", 1)
                k = "vod_id" if k == "vod_d_id" else k
                params[k] = urllib.parse.unquote(v)
        if not params:
            return ""
        params.setdefault("domain_type", "8")
        params.setdefault("type", "play")
        if resolution:
            params["resolution"] = resolution
        elif flag:
            fl = _clean_str(flag)
            m = re.search(r"-(\d{3,4})$", fl)
            params["resolution"] = m.group(1) if m else fl
        data = self._api("/App/Resource/VurlDetail/showOne", params, 0)
        if not isinstance(data, dict):
            return ""
        url = _clean_str(data.get("url") or data.get("play_url"))
        # 设备凭证失效时，站点不报错、而是静默返回兜底片源(wanglaoshi*)：
        # 那是十几秒的样片，不是正片。只认 URL 会被当成"可播"整条线路废掉，
        # 所以此处重登设备再取一次（60s 内只允许一次，防热路径抖动）。
        if url and self._is_decoy_url(url) and self._renew_device():
            data = self._api("/App/Resource/VurlDetail/showOne", params, 0)
            if isinstance(data, dict):
                u2 = _clean_str(data.get("url") or data.get("play_url"))
                if u2 and not self._is_decoy_url(u2):
                    url = u2
        return url

    def _is_decoy_url(self, url):
        """兜底片源判定：站点给失效凭证下发的样片地址。"""
        try:
            host = urllib.parse.urlsplit(str(url)).netloc.lower()
        except Exception:
            return False
        return bool(host) and any(h in host for h in self._DECOY_HOSTS)

    def _renew_device(self):
        """清空失效凭证并重新注册设备（覆盖已保存的 device 文件）。"""
        if time.time() - getattr(self, "_renew_at", 0) < 60:
            return False
        self._renew_at = time.time()
        self._skip_saved_device = True
        try:
            self.token = ""
            self.token_id = ""
            self.token_time = 0
            self.device_new_key = ""
            self.device_old_key = ""
            self._device_scheme = ""
            self._auth_block_until = 0
            self._cache = {}
            self._ua_probe_cache = {}
            ok = bool(self._ensure_auth(force=True))
            if ok:
                try:
                    self._save_device()
                except Exception:
                    pass
            return ok
        except Exception:
            return False
        finally:
            self._skip_saved_device = False

    def _parse_pid(self, pid):
        """兼容两种 pid：新版 base64(JSON{c:[(q,param)]}) 与旧版原生 "a=b&c=d"。"""
        payload = {}
        cands = []
        raw = _clean_str(pid)
        texts = [raw]
        if not raw.startswith("{"):
            # 只有解出来确实是 JSON 对象时才当作新版 payload，
            # 否则 "e=1&q=1080" 这种原生串会被 base64 误解成 "{Z"
            try:
                decoded = base64.b64decode(raw).decode("utf-8", "ignore")
                if decoded.lstrip().startswith("{"):
                    texts.insert(0, decoded)
            except Exception:
                pass
        for text in texts:
            if not text.lstrip().startswith("{"):
                continue
            try:
                obj = json.loads(text)
            except Exception:
                continue
            if not isinstance(obj, dict) or not obj.get("c"):
                continue
            payload = obj
            for q, p in obj.get("c") or []:
                try:
                    cands.append((int(q), str(p)))
                except Exception:
                    cands.append((0, str(p)))
            break
        if not cands:
            cands = [(0, raw)]
        cands.sort(key=lambda x: -x[0])
        return payload, [(q, p) for q, p in cands if p]

    def _fetch_head(self, url, timeout=6, limit=65536):
        headers = {"User-Agent": PLAY_USER_AGENT,
                   "Referer": self.play_ref or PLAY_REFERER,
                   "Accept": "*/*"}
        r = self._raw_get(url, headers, timeout=timeout, limit=limit)
        if r is None:
            return None
        status, hdrs, body = r
        if status in (301, 302, 303, 307, 308):
            loc = (hdrs or {}).get("Location") or ""
            if loc:
                return self._fetch_head(urllib.parse.urljoin(url, loc),
                                        timeout=timeout, limit=limit)
            return None
        if status != 200:
            return None
        return body

    def _probe(self, url):
        body = self._fetch_head(url)
        if body is None:
            return None
        text = body.decode("utf-8", "ignore").lstrip("\ufeff \r\n\t")
        if text.startswith("#EXTM3U"):
            heights = [int(m.group(2)) for m in
                       re.finditer(r"RESOLUTION=(\d+)x(\d+)", text)]
            if heights:
                return {"kind": "master", "height": max(heights)}
            return {"kind": "media", "height": None}
        return {"kind": "file", "height": None}

    @staticmethod
    def _rank(q, probe):
        h = probe.get("height")
        if h is not None:
            if q >= 2160 and h < 2160:
                return 0
            if h >= 2160:
                return 3
        if q >= 2160:
            return 2
        return 1

    def _best_from(self, cands, limit=4, flag=""):
        best = None
        fallback = None
        tried = 0
        for q, param in cands:
            if tried >= limit:
                break
            tried += 1
            try:
                url = self._resolve(param, flag)
            except Exception as e:
                continue
            if not url:
                continue
            probe = self._probe(url)
            if probe is None:      # 探测不到（403/404/超时）交给换线
                continue
            rank = self._rank(q, probe)
            if rank <= 0:
                # 标注与实测不符（如标 4K 实为 1080）：降级可用但不优先
                if fallback is None:
                    fallback = (1, url)
                continue
            if best is None or rank > best[0]:
                best = (rank, url)
            if rank == 3:
                break
        return best or fallback

    def _switch_line(self, payload, flag):
        vid = payload.get("vid")
        if not vid:
            return None
        try:
            lines = self._lines(str(vid))
        except Exception:
            return None
        name = _sanitize(payload.get("n"))
        idx = payload.get("i")
        fl = _sanitize(flag)
        pref = (self.jiduo.get("grm") or "") + "-"
        if pref and fl.startswith(pref):
            fl = fl[len(pref):]
        for ln in lines:
            if _sanitize(ln.get("name")) == fl:
                continue
            ep = None
            if name:
                for e in ln.get("eps") or []:
                    if _sanitize(e.get("name")) == name:
                        ep = e
                        break
            if ep is None and isinstance(idx, int) and 0 <= idx < len(ln.get("eps") or []):
                ep = ln["eps"][idx]
            if not ep:
                continue
            best = self._best_from((ep.get("cands") or [])[:4], limit=4,
                                   flag=flag)
            if best:
                return best[1]
        return None

    def playerContent(self, *args, **kwargs):
        flag, pid = "", ""
        if args:
            flag = args[0] if len(args) > 0 and args[0] is not None else ""
            pid = args[1] if len(args) > 1 and args[1] is not None else ""
        if "flag" in kwargs and kwargs["flag"] is not None:
            flag = kwargs["flag"]
        if "id" in kwargs and kwargs["id"] is not None:
            pid = kwargs["id"]
        flag = _clean_str(flag)
        pid = _clean_str(pid)
        header = {"User-Agent": PLAY_USER_AGENT,
                  "Referer": self.play_ref or PLAY_REFERER}
        fail = {"parse": 0, "url": "", "header": header}
        if not pid:
            return fail
        payload, cands = self._parse_pid(pid)
        url = ""
        if cands:
            best = self._best_from(cands)
            if best:
                url = best[1]
        if not url and payload:
            url = self._switch_line(payload, flag) or ""
        if not url and cands:
            # 校验全部失败时仍交首选直链，让播放器自己尝试
            try:
                url = self._resolve(cands[0][1], flag)
            except Exception as e:
                url = ""
        if not url:
            return fail
        # 只回标准三件套：parse / url / header。
        # 修狗TV 会把非空 playUrl 当成「网页解析前缀」，直接判失败并抛
        # FormatException('暂不支持 网页解析前缀') —— 落到通用文案「播放解析失败，
        # 请检查站源或解析配置」，地址显示 (无)。TVBox 用 url，不认 playUrl，故一并去掉。
        result = {"parse": 0, "url": url, "header": header}
        # 修狗TV 没有 9978 的 diydanmu 端口，输出该字段只会让弹幕按钮点了报错。
        if not self._is_xiugou():
            result["danmaku"] = DANMAKU_URL
        try:
            prot = self._is_ua_protected(url)
        except Exception as e:
            prot = "err:" + repr(e)[:80]
        if self.USE_HLS_PROXY and prot is True:
            proxied = self._wrap_proxy(url, "m3u8")
            if proxied and proxied != url:
                result["url"] = proxied
        return result

    player = playerContent

    # -------------------- HLS 本地代理 --------------------
    def _injected_proxy_base(self):
        g = getattr(self, "getProxyUrl", None)
        if callable(g):
            try:
                v = (g() or "").strip()
                if v:
                    return v
            except Exception:
                pass
        for attr in ("proxyUrl", "proxy_url", "proxy"):
            v = getattr(self, attr, "")
            if isinstance(v, str) and v.strip():
                return v.strip()
        return ""

    def _probe_proxy_http(self, base):
        try:
            u = urllib.parse.urlsplit(base)
            conn = http.client.HTTPConnection(u.hostname or "127.0.0.1",
                                              u.port or 80, timeout=3)
            path = u.path or "/proxy"
            query = urllib.parse.urlencode([
                ("do", "py"), ("name", self.getName()),
                ("siteKey", self._site_key()), ("url", ""),
                ("action", "m3u8")])
            conn.request("GET", path + "?" + query,
                         headers={"User-Agent": HDR_UA})
            resp = conn.getresponse()
            resp.read(128)
            conn.close()
            return 100 <= int(resp.status) < 600
        except Exception:
            return False

    def _discover_proxy_base(self):
        for port in self._PROXY_CANDIDATE_PORTS:
            base = "http://127.0.0.1:%d/proxy" % port
            if self._probe_proxy_http(base):
                return base
        return ""

    def _proxy_base(self):
        cache = self._proxy_cache
        now = time.time()
        hit = cache.get("base")
        if hit and hit[1] > now:
            return hit[0] or ""
        resolved = ""
        injected = self._injected_proxy_base()
        if injected:
            if injected.startswith("http"):
                resolved = injected if self._probe_proxy_http(injected) else ""
            else:
                resolved = injected
        elif self.USE_HLS_PROXY:
            resolved = self._discover_proxy_base()
            if not resolved:
                resolved = self._ensure_embedded_proxy()
        ttl = self._PROXY_OK_TTL if resolved else self._PROXY_BAD_TTL
        cache["base"] = (resolved, now + ttl)
        return resolved

    def _site_key(self):
        for attr in ("siteKey", "site_key", "spiderKey", "key"):
            v = getattr(self, attr, "")
            if isinstance(v, str) and v.strip():
                return v.strip()
        return self.getName()

    def _wrap_proxy(self, url, action="ts", trust=False):
        if not url or not url.startswith("http"):
            return url or ""
        if trust:
            try:
                self._protected_hosts.add(
                    urllib.parse.urlsplit(url).netloc.lower())
            except Exception:
                pass
        # 修狗TV：宿主只认 proxyUrl(dict) 生成的带 token 地址，没有 getProxyUrl 注入，
        # 也没有 9978 端口可探。优先级最高，失败自动回落 TVBox 老路。
        xiugou = self._xiugou_wrap(url, action)
        if xiugou:
            return xiugou
        base = self._proxy_base()
        if not base:
            return ""
        pair = [("url", url), ("action", action)]
        if "?" in base:
            return base + "&" + urllib.parse.urlencode(pair)
        if base.startswith("proxy://"):
            return base + "&" + urllib.parse.urlencode(pair)
        return base + "?" + urllib.parse.urlencode(
            [("do", "py"), ("name", self.getName()),
             ("siteKey", self._site_key())] + pair)

    # ---------- 修狗TV 宿主兼容 ----------
    @staticmethod
    def _is_xiugou():
        """修狗TV 的 companion 会注入 XIUGOU_SCRIPT_PROXY_BASE / _SITE_KEY。
        两者都在才说明宿主提供了可用的流代理注册地址。"""
        return bool(os.environ.get("XIUGOU_SCRIPT_PROXY_BASE")
                    and os.environ.get("XIUGOU_SCRIPT_SITE_KEY"))

    def _xiugou_wrap(self, url, action="ts"):
        """用修狗宿主基类的 proxyUrl(dict) 逐次生成带 token 的代理地址。

        TVBox/FongMi 的基类没有该方法，或环境变量缺失时返回 "" 走原有分支。
        """
        if not url or not str(url).startswith("http"):
            return ""
        if not self._is_xiugou():
            return ""
        fn = getattr(self, "proxyUrl", None)
        if not callable(fn):
            return ""
        try:
            out = fn({"url": str(url), "action": str(action)})
        except Exception as e:
            return ""
        out = str(out or "")
        if out.startswith("http") and len(out) > 16:
            return out
        return ""

    @staticmethod
    def _proxy_params(param):
        if isinstance(param, dict):
            return {str(k): (v[0] if isinstance(v, list) and v else str(v))
                    for k, v in param.items()}
        if isinstance(param, (list, tuple)):
            param = param[0] if param else ""
        s = str(param or "").strip()
        if s.startswith("{"):
            try:
                return Spider._proxy_params(json.loads(s))
            except Exception:
                pass
        out = {}
        for p in s.split("&"):
            if "=" in p:
                k, v = p.split("=", 1)
                out.setdefault(k, urllib.parse.unquote(v))
        return out

    def _proxy_param_url(self, params):
        u = params.get("url") or ""
        if not u:
            for k in ("pic", "img", "src", "target", "href", "link",
                      "path", "uri", "u", "raw"):
                if params.get(k):
                    u = params[k]
                    break
        u = (u or "").strip().strip("\"'").strip()
        for _ in range(2):
            if "%" not in u:
                break
            try:
                u2 = urllib.parse.unquote(u)
            except Exception:
                break
            if u2 == u:
                break
            u = u2
        return u

    def _is_ua_protected(self, url):
        try:
            host = urllib.parse.urlsplit(url).netloc.lower()
        except Exception:
            return False
        if not host:
            return False
        now = time.time()
        hit = self._ua_probe_cache.get(host)
        if hit and hit[1] > now:
            return bool(hit[0])
        protected = any(host == h or host.endswith("." + h)
                        for h in self._UA_BLOCKED_HOSTS)
        if not protected:
            r = self._raw_get(url, {"User-Agent": ""}, timeout=8, limit=1024)
            if r is not None:
                protected = r[0] in (301, 302, 307, 308)
        self._ua_probe_cache[host] = (protected, now + self._UA_PROBE_TTL)
        if protected:
            self._protected_hosts.add(host)
        return protected

    def _is_proxy_allowed_host(self, host):
        if not host:
            return False
        host = host.split(":")[0]
        for h in self._protected_hosts:
            h = str(h).split(":")[0]
            if host == h or host.endswith("." + h):
                return True
        return False

    def _ensure_embedded_proxy(self):
        if self._embedded_proxy_base:
            return self._embedded_proxy_base
        with self._embedded_proxy_lock:
            if self._embedded_proxy_base:
                return self._embedded_proxy_base
            try:
                server = _HTTPServerClass(
                    (self._EMBEDDED_PROXY_HOST, 0), _EmbeddedProxyHandler)
                server.spider = self
                t = threading.Thread(target=server.serve_forever, daemon=True)
                t.start()
                port = server.server_address[1]
                self._embedded_proxy_base = "http://%s:%d/proxy" % (
                    self._EMBEDDED_PROXY_HOST, port)
                return self._embedded_proxy_base
            except Exception:
                return ""

    def _fetch_media(self, url):
        """以 Apple UA 回源；手动跟 3xx，遇到已知诱饵主机立即停。"""
        for _ in range(4):
            r = self._raw_get(url, {"User-Agent": PROXY_FETCH_UA},
                              timeout=20)
            if r is None:
                return None
            status, hdrs, body = r
            if status not in (301, 302, 307, 308):
                return r
            loc = (hdrs or {}).get("Location") or ""
            if not loc:
                return r
            host = urllib.parse.urlsplit(loc).netloc.lower()
            if any(h in host for h in self._DECOY_HOSTS):
                return r
            url = urllib.parse.urljoin(url, loc)
        return r

    _RE_TAG_URI = re.compile(r'(URI=")([^"]+)(")')

    def _rewrite_tag_uri(self, tag, base_url):
        m = self._RE_TAG_URI.search(tag)
        if not m:
            return tag
        abs_url = urllib.parse.urljoin(base_url, m.group(2))
        proxied = self._wrap_proxy(abs_url, "ts", trust=True) or abs_url
        return tag[:m.start(2)] + proxied + tag[m.end(2):]

    def _rewrite_m3u8(self, text, base_url):
        is_master = "#EXT-X-STREAM-INF" in text
        out = []
        for raw in text.replace("\r", "").split("\n"):
            line = raw.strip()
            if not line:
                continue
            if line.startswith("#"):
                out.append(self._rewrite_tag_uri(line, base_url))
                continue
            abs_url = urllib.parse.urljoin(base_url, line)
            low = line.lower()
            action = "m3u8" if (is_master or low.endswith(".m3u8")
                                or ".m3u8?" in low) else "ts"
            out.append(self._wrap_proxy(abs_url, action, trust=True) or abs_url)
        return "\n".join(out) + "\n"

    @staticmethod
    def _sniff_media(body, url, upstream_ctype=""):
        b = body or b""
        if b[:1] == b"\x47":
            return "video/mp2t"
        if b[4:8] == b"ftyp":
            return "video/mp4"
        if b[:7] == b"#EXTM3U":
            return "application/vnd.apple.mpegurl"
        up = (upstream_ctype or "").split(";")[0].strip().lower()
        if up and up not in ("text/html", "application/octet-stream"):
            return up
        low = url.lower()
        if ".ts" in low or ".m2ts" in low:
            return "video/mp2t"
        if ".mp4" in low or ".m4s" in low:
            return "video/mp4"
        return "application/octet-stream"

    # ------------- 流代理：TVBox(localProxy) / 修狗TV(proxy) 共用一份 -------------
    def _do_proxy(self, param):
        """统一取流：url + action -> (status, mime, body)。

        两个壳的入口和返回值封装不同，但回源、m3u8 改写、类型嗅探完全一致，
        只留这一份实现，避免两套逻辑漂移。
        """
        try:
            q = self._proxy_params(param)
            url = self._proxy_param_url(q)
            action = (q.get("action") or "").lower()
            if not url or not url.startswith("http"):
                return 400, "text/plain", b"missing url"
            if not self._is_proxy_allowed_host(
                    urllib.parse.urlsplit(url).netloc):
                return 403, "text/plain", b"forbidden host"
            r = self._fetch_media(url)
            if r is None:
                return 502, "text/plain", b"upstream unreachable"
            status, headers, body = r
            if status != 200:
                return int(status), "text/plain", b"upstream %d" % status
            low = url.lower()
            if action == "m3u8" or low.endswith(".m3u8") or ".m3u8?" in low:
                text = body.decode("utf-8", "replace")
                body = self._rewrite_m3u8(text, url).encode("utf-8")
                return 200, "application/vnd.apple.mpegurl", body
            ctype = self._sniff_media(body, url,
                                      (headers or {}).get("Content-Type", ""))
            return 200, ctype, body
        except Exception:
            return 502, "text/plain", b"proxy error"

    def localProxy(self, *args, **kwargs):
        """TVBox / FongMi 本地代理：param 可以是 dict、query 串或 b64 JSON。"""
        param = args[0] if args else kwargs.get("param", "")
        status, mime, body = self._do_proxy(param)
        return [status, mime, body]

    def proxy(self, params):
        """部分壳（修狗TV / 新版 TVBox）调用 proxy 而不是 localProxy。

        修狗 runner 只派发 `proxy`，返回值必须是 3 项 [status, mime, body]
        或 4 项 [status, mime, body, headers]；第 4 项若给字符串会被判
        "script proxy failed" 丢弃（FongMi 的 [status, ctype, headers, body]
        顺序相反，不能混用，所以统一只回 3 项）。
        """
        status, mime, body = self._do_proxy(params)
        return [status, mime, body]

# ==================== 以下为原有高清/HEVC 补丁段，未改动 ====================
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
