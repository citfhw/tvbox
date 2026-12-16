# -*- coding: utf-8 -*-
# ==================== 内联依赖 BEGIN (vendor_inline) ====================
# 本段由 D:/tmp/vendor_inline.py 自动生成，请勿手改。
# 作用：把 py/<模块>.py 原文注册进 sys.modules，等价于本地 import，
#      脚本可单文件搬走（缺同目录 .py 也能跑，功能不降级）。
# 涉及的模块：_playlines, _safe_api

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
橘汁（4K追剧接口，juziappcc.hzhcbkj.cn）默影视 / TVBox Python 源

来源：从同名 Flutter APP 的 assets/plugins/zhuiju.js 与 index.json 还原。
这是协议最重的一个源，三件特殊之处：
  1. 请求体是 protobuf 帧，里面裹 AES-256-ECB 加密的 "k=v&..." 串；
  2. 请求头 publicParams 里带 RSA(PKCS#1 v1.5) 签名 + AES 分段签名；
  3. 响应体是 protobuf 二进制，要自己解。

手机端容器没有 Crypto / cryptography，所以这里全部用纯 Python 内联实现：
  AES-256-ECB、RSA 加密、varint/protobuf 读写，都只用标准库。

坑（已在源码注释里标出）：
  - 时间戳只能取一次：header.timestamp 必须等于 body 里的 ts，
    分别取会差几十毫秒，服务端判重放，表现为“所有分类全空且不报错”。
  - 列表与详情的 protobuf 字段号是两套编号，不能混用。
  - 封面在嵌套消息的字段 2（字段 1 是空的）。

extend 支持：
  空字符串                     -> https://juziappcc.hzhcbkj.cn
  "http://xxx.cn"              -> 自定义域名
  {"host": "http://xxx.cn"}    -> 同上

挂载示例（gyys 本地包 sites）：
  {"name": "橘汁", "type": 3, "api": "./py/橘汁.py",
   "searchable": 1, "quickSearch": 0, "filterable": 0, "ext": ""}
"""

import base64
import json
import os
import random
import ssl
import string
import time
import urllib.error
import urllib.parse
import urllib.request

try:
    import requests
except Exception:
    requests = None

try:
    from base.spider import Spider as BaseSpider
except Exception:
    class BaseSpider(object):
        pass

DEFAULT_HOST = "https://juziappcc.hzhcbkj.cn"

HOST_FALLBACKS = [
    "https://juziappcc.hzhcbkj.cn",
    "http://juziappcc.hzhcbkj.cn",
    "http://juziapp.hzhcbkj.cn",
    "https://juzhi777.app",
]

# 站点前置 TencentEdgeOne（猫云页）频率防护（#190，2026-12-13 实测）：
#   正常请求 → 短时间十几~几十次连续 detail → 988B JS 混淆挑战页（`_0x649a`）
#   → 继续打 → HTTP 567 + 「抱歉,您没有权限访问此页面」，冷却 60~90s 自动恢复。
# 脚本表现：挑战页被当成 protobuf 解 → code=-1 → 详情空 / 播放空，用户侧就是「加载失败」。
BLOCK_COOLDOWN = 20.0          # 命中拦截后这段时间只打主域 + 短超时，别再换 host 放大触发
BLOCK_RETRY_DELAY = 1.2        # 命中当次退避一次再试（同 host）
# 只回「播放令牌」不吐直链的密文线路前缀（站点 APP 私有播放器才解得开）
TOKEN_PREFIX = ("JD-", "PAN0-", "PAN1-", "PAN2-", "PAN3-")


def _is_block_page(code, payload):
    """识别 EdgeOne/猫云 拦截页 与 JS 挑战页（既不是业务错误，也不是 protobuf）"""
    try:
        if code in (403, 429, 567):
            return True
        if code != 200 or not payload:
            return False
        head = payload[:2048]
        if head[:1] != b"<":
            return False
        return (b"maoyun" in head or b"TencentEdgeOne" in head or b"_0x" in head
                or "没有权限".encode("utf-8") in head
                or b"<title>403" in head)
    except Exception:
        return False


def _is_token_path(path):
    """path 是否「播放令牌」而非直链"""
    text = str(path or "")
    if not text or text.startswith("http"):
        return False
    return text.startswith(TOKEN_PREFIX)

# APP 内置常量
SAFE_CODE = "ZU1DSFFWNENKMDYXVUQRN0ZJDUC4PQ=="
SAFE_SECRET = "OC1A06E197EF10CF3F6058CA7A803B5E"
RSA_N = ("a9f44938c0895002dc059ee05196c162a30dadafee1439c88678d29b63b9cbef"
         "87ad52a51be9fbe939238784511f69695fc14a4e075ef1dc910bdcda35f677e3"
         "09e558ad83e3949720a2a5161ffb5f21f140416bedc4120194a6b3921c3c7770"
         "a1cac5a679646290aaa406c551638a2a34fba3e2c8e6e99ba5b74538238a6b45")
RSA_E = 65537
VAPP = "3070"

ALNUM = string.ascii_letters + string.digits

CATEGORIES = [
    ("home", "推荐"),
    ("21", "电视剧"),
    ("20", "电影"),
    ("22", "综艺"),
    ("23", "动漫"),
    ("24", "短剧"),
    ("25", "直播"),
    ("26", "漫剧"),
]

SBOX = bytes.fromhex(
    "637c777bf26b6fc53001672bfed7ab76ca82c97dfa5947f0add4a2af9ca472c0"
    "b7fd9326363ff7cc34a5e5f171d8311504c723c31896059a071280e2eb27b275"
    "09832c1a1b6e5aa0523bd6b329e32f8453d100ed20fcb15b6acbbe394a4c58cf"
    "d0efaafb434d338545f9027f503c9fa851a3408f929d38f5bcb6da2110fff3d2"
    "cd0c13ec5f974417c4a77e3d645d197360814fdc222a908846eeb814de5e0bdb"
    "e0323a0a4906245cc2d3ac629195e479e7c8376d8dd54ea96c56f4ea657aae08"
    "ba78252e1ca6b4c6e8dd741f4bbd8b8a703eb5664803f60e613557b986c11d9e"
    "e1f8981169d98e949b1e87e9ce5528df8ca1890dbfe6426841992d0fb054bb16")
RCON = [0x01, 0x02, 0x04, 0x08, 0x10, 0x20, 0x40, 0x80, 0x1b, 0x36, 0x6c, 0xd8, 0xab, 0x4d]


def _t(value, default=""):
    if value is None:
        return default
    text = str(value).strip()
    return text or default


def _token(length):
    return "".join(random.choice(ALNUM) for _ in range(length - 1)) + "="


# ====================================================================== 纯 Python AES

def _xtime(value):
    value <<= 1
    if value & 0x100:
        value = (value ^ 0x11b) & 0xff
    return value & 0xff


def _gmul(a, b):
    result = 0
    while b:
        if b & 1:
            result ^= a
        a = _xtime(a)
        b >>= 1
    return result


def _expand_key(key):
    nk = len(key) // 4
    nr = nk + 6
    words = [list(key[4 * i:4 * i + 4]) for i in range(nk)]
    for i in range(nk, 4 * (nr + 1)):
        temp = list(words[i - 1])
        if i % nk == 0:
            temp = temp[1:] + temp[:1]
            temp = [SBOX[one] for one in temp]
            temp[0] ^= RCON[i // nk - 1]
        elif nk > 6 and i % nk == 4:
            temp = [SBOX[one] for one in temp]
        words.append([words[i - nk][j] ^ temp[j] for j in range(4)])
    return [sum(words[4 * r:4 * r + 4], []) for r in range(nr + 1)], nr


def _encrypt_block(block, round_keys, nr):
    state = [block[i] ^ round_keys[0][i] for i in range(16)]
    for rnd in range(1, nr + 1):
        state = [SBOX[one] for one in state]
        state = [state[(i + 4 * (i % 4)) % 16] for i in range(16)]
        if rnd != nr:
            mixed = [0] * 16
            for col in range(4):
                a = state[4 * col:4 * col + 4]
                mixed[4 * col + 0] = _gmul(a[0], 2) ^ _gmul(a[1], 3) ^ a[2] ^ a[3]
                mixed[4 * col + 1] = a[0] ^ _gmul(a[1], 2) ^ _gmul(a[2], 3) ^ a[3]
                mixed[4 * col + 2] = a[0] ^ a[1] ^ _gmul(a[2], 2) ^ _gmul(a[3], 3)
                mixed[4 * col + 3] = _gmul(a[0], 3) ^ a[1] ^ a[2] ^ _gmul(a[3], 2)
            state = mixed
        state = [state[i] ^ round_keys[rnd][i] for i in range(16)]
    return bytes(state)


def aes_ecb(key, data):
    """AES-256-ECB + PKCS7，对应 host.aesEcbEncrypt(keyFmt=utf8, outFmt=base64)。"""
    raw = key.encode("utf-8")
    pad = 16 - len(data) % 16
    data = data + bytes([pad]) * pad
    round_keys, nr = _expand_key(raw)
    out = bytearray()
    for start in range(0, len(data), 16):
        out += _encrypt_block(data[start:start + 16], round_keys, nr)
    return bytes(out)


def aes_b64(key, plain):
    return base64.b64encode(aes_ecb(key, plain.encode("utf-8"))).decode("ascii")


def rsa_b64(data):
    """RSA PKCS#1 v1.5 加密，返回 base64，对应 host.rsaEncrypt(nHex, e, data)。"""
    n = int(RSA_N, 16)
    k = (n.bit_length() + 7) // 8
    msg = data.encode("utf-8")
    padding = bytearray()
    while len(padding) < k - 3 - len(msg):
        byte = os.urandom(1)[0]
        if byte:
            padding.append(byte)
    block = b"\x00\x02" + bytes(padding) + b"\x00" + msg
    cipher = pow(int.from_bytes(block, "big"), RSA_E, n)
    return base64.b64encode(cipher.to_bytes(k, "big")).decode("ascii")


# ====================================================================== protobuf

def _varint(value):
    out = bytearray()
    value = int(value)
    while True:
        byte = value & 0x7f
        value >>= 7
        if value:
            out.append(byte | 0x80)
        else:
            out.append(byte)
            return bytes(out)


def _f_str(no, value):
    raw = value.encode("utf-8") if isinstance(value, str) else value
    return _varint(no * 8 + 2) + _varint(len(raw)) + raw


def _f_int(no, value):
    return _varint(no * 8) + _varint(value)


def pb_fields(data):
    """极简 protobuf 读取：只处理 varint / bytes / fixed32 / fixed64。"""
    out = {}
    pos = 0
    total = len(data)

    def read_var():
        nonlocal pos
        result = 0
        shift = 0
        while pos < total and shift < 70:
            byte = data[pos]
            pos += 1
            result += (byte & 127) << shift
            if not byte & 128:
                return result
            shift += 7
        return result

    while pos < total:
        tag = read_var()
        no = tag >> 3
        wire = tag & 7
        if no == 0:
            break
        if wire == 0:
            out.setdefault(no, []).append(read_var())
        elif wire == 2:
            length = read_var()
            if length < 0 or pos + length > total:
                break
            out.setdefault(no, []).append(data[pos:pos + length])
            pos += length
        elif wire == 5:
            pos += 4
        elif wire == 1:
            pos += 8
        else:
            break
    return out


def _first(fields, no):
    values = fields.get(no)
    return values[0] if values else None


def _text(value):
    if value is None:
        return ""
    if isinstance(value, int):
        return str(value)
    return value.decode("utf-8", "replace")


def _str(fields, no):
    return _text(_first(fields, no))


def _int(fields, no, default=0):
    value = _first(fields, no)
    return default if value is None else int(value)


def _cover(seg):
    """CoverImage：地址在字段 2，字段 1 可能为空；两个都试。"""
    if not seg:
        return ""
    fields = pb_fields(seg)
    url = _str(fields, 2)
    return url or _str(fields, 1)


def _strip(text):
    import re
    out = str(text or "").replace("<br/>", "\n").replace("<br>", "\n")
    out = re.sub(r"<[^>]*>", "", out)
    out = (out.replace("&lt;", "<").replace("&gt;", ">").replace("&quot;", '"')
              .replace("&nbsp;", " ").replace("&amp;", "&"))
    return out.strip()


# ====================================================================== 签名

def _build_body(params, ts):
    kv = "&".join("%s=%s" % (key, params[key]) for key in params)
    r8 = _token(8)
    fake = _token(20)
    encrypted = aes_b64(SAFE_CODE, kv + str(ts))
    merged = r8 + encrypted
    return (_f_str(1, merged[:20]) + _f_str(2, merged[20:]) + _f_str(3, fake)
            + _f_int(4, ts) + _f_str(5, r8))


def _public_params(ts, r16):
    params = {
        "country": "CN", "vName": "3.0.7.0",
        "cpuId": "Qualcomm%20Technologies%2C%20Inc%20MSM8998",
        "young": 0, "facturer": "samsung", "pkg": "com.asjdhjhd.mgd.p3",
        "uuid": "3342CF6E5B34747029419DBA6B159A35", "resolution": "720x1280",
        "mac": "00%3Adb%3A1e%3A1b%3Aa8%3Ae8", "abid": "4365", "model": "SM-N9700",
        "plat": "android", "udid": "3342CF6E5B34747029419DBA6B159A35", "dpi": "320",
        "net": "1", "lang": "zh", "brand": "samsung", "density": "2.0",
        "appName": "%E6%A9%98%E6%B1%81", "cpu": "x86_64", "chid": "10000",
        "carrier": "%E7%A7%BB%E5%8A%A8", "v": "1", "tenantId": "",
        "_vOsCode": "28", "vOs": "9", "vApp": VAPP, "device": "0",
        "androidID": "f00b0e69983f85a9", "timestamp": ts, "random_str": r16,
    }
    params["sig"] = rsa_b64(str(ts) + r16 + VAPP)
    sig_aes = aes_b64(SAFE_SECRET, str(ts) + r16)
    params["sig2"] = sig_aes[:8]
    params["sig3"] = sig_aes[8:]
    return json.dumps(params, ensure_ascii=False, separators=(",", ":"))


class Spider(BaseSpider):
    def __init__(self):
        self.host = DEFAULT_HOST
        self._ssl_ctx = None
        self._session = None
        self._blocked_until = 0.0     # EdgeOne 拦截冷却截止时间
        self._line_cache = {}         # vid -> {"order": [source...], "map": {source: [path...]}}
        if requests is not None:
            try:
                s = requests.Session()
                s.trust_env = False
                self._session = s
            except Exception:
                self._session = None

    # ------------------------------------------------------------------ 基础

    def getName(self):
        return "橘汁"

    def init(self, extend=""):
        ext = _t(extend)
        if ext.startswith("http"):
            self.host = ext.rstrip("/")
        elif ext.startswith("{"):
            try:
                cfg = json.loads(ext)
                if isinstance(cfg, dict) and _t(cfg.get("host")):
                    self.host = _t(cfg.get("host")).rstrip("/")
            except Exception:
                pass
        return None

    def isVideoFormat(self, url):
        return False

    def manualVideoCheck(self):
        return False

    def localProxy(self, param):
        return [200, "text/plain", ""]

    def destroy(self):
        sess = getattr(self, "_session", None)
        if sess is not None:
            try:
                sess.close()
            except Exception:
                pass
            self._session = None

    def _ctx(self):
        if self._ssl_ctx is None:
            try:
                self._ssl_ctx = ssl.create_default_context()
            except Exception:
                self._ssl_ctx = ssl._create_unverified_context()
        return self._ssl_ctx

    def _post(self, base, path, params, body, timeout=12):
        ts = int(time.time() * 1000)
        r16 = _token(16)
        query = urllib.parse.urlencode(params)
        url = base + path + "?" + query
        headers = {
            "publicParams": _public_params(ts, r16),
            "Content-Type": "application/x-protobuf",
            "Accept": "application/x-protobuf",
            "User-Agent": "okhttp/3.12.1",
        }
        if self._session is not None:
            try:
                resp = self._session.post(url, data=body, headers=headers, timeout=timeout)
                return resp.status_code, resp.content
            except Exception:
                try:
                    resp = self._session.post(url, data=body, headers=headers, timeout=timeout, verify=False)
                    return resp.status_code, resp.content
                except Exception:
                    return 0, b""
        req = urllib.request.Request(url, data=body, headers=headers, method="POST")
        try:
            with urllib.request.urlopen(req, timeout=timeout, context=self._ctx()) as resp:
                return resp.getcode(), resp.read()
        except urllib.error.HTTPError as exc:
            try:
                return exc.code, exc.read()
            except Exception:
                return exc.code, b""
        except Exception:
            try:
                ctx = ssl._create_unverified_context()
                with urllib.request.urlopen(req, timeout=timeout, context=ctx) as resp:
                    return resp.getcode(), resp.read()
            except urllib.error.HTTPError as exc:
                return exc.code, b""
            except Exception:
                return 0, b""

    def _call(self, path, params, raw_params=None, deadline=None):
        """params 同时进 body 与 query；raw_params 只用于 query（如 playUrl 编码差异）。"""
        ts = int(time.time() * 1000)
        body = _build_body(params, ts)
        query_params = raw_params if raw_params is not None else params
        hosts = [self.host] + [one for one in HOST_FALLBACKS if one != self.host]
        # 冷却期内：只打主域、超时压短。被 EdgeOne 拦的时候换 host 只会放大触发，
        # 而且详情页不能被 4 个坏域名拖十几秒。
        cooling = self._blocked_until > time.time()
        if cooling:
            hosts = hosts[:1]
        for base in hosts:
            timeout = 3.0 if cooling else 12
            if deadline is not None:
                rem = deadline - time.monotonic()
                if rem <= 0.2:
                    break
                timeout = min(timeout, max(1.5, rem))
            code, payload = self._post(base, path, query_params, body, timeout=timeout)
            if code == 200 and payload:
                self.host = base
                self._blocked_until = 0.0
                return payload
            if _is_block_page(code, payload):
                # 命中拦截：同一 host 退避一次，成了就继续，别换 host 连打
                self._blocked_until = time.time() + BLOCK_COOLDOWN
                time.sleep(BLOCK_RETRY_DELAY)
                tl = min(timeout, 6.0)
                code, payload = self._post(base, path, query_params, body, timeout=tl)
                if code == 200 and payload and not _is_block_page(code, payload):
                    self._blocked_until = 0.0
                    self.host = base
                    return payload
                break
        return b""

    @staticmethod
    def _unwrap(body):
        if not body:
            return {"error": "接口没有返回内容"}
        if body.lstrip()[:1] == b"{":
            try:
                data = json.loads(body.decode("utf-8", "replace"))
            except Exception:
                return {"error": "接口返回的数据无法解析"}
            return {"error": _t(data.get("message") or data.get("msg") or "接口报错")}
        fields = pb_fields(body)
        code = _int(fields, 1, -1)
        if code != 200:
            return {"error": _str(fields, 2) or ("请求失败(%s)" % code)}
        return {"data": _first(fields, 3) or b""}

    def _api(self, path, params, kind, deadline=None):
        """kind: list / detail / url。返回统一结构。"""
        payload = self._call(path, params, deadline=deadline)
        result = self._unwrap(payload)
        if "error" in result:
            return result
        data = result.get("data") or b""
        if not data:
            return {"error": "接口没有返回数据"}
        if kind == "list":
            fields = pb_fields(data)
            return {"items": [pb_fields(seg) for seg in fields.get(1, [])]}
        return {"fields": pb_fields(data)}

    # ------------------------------------------------------------------ 列表

    @staticmethod
    def _video(fields):
        vid = _int(fields, 3)
        name = _str(fields, 5)
        if not vid or not name:
            return None
        return {
            "vod_id": str(vid),
            "vod_name": name,
            "vod_pic": _cover(_first(fields, 2)),
            "vod_remarks": _str(fields, 13),
            "vod_year": _str(fields, 14),
            "vod_area": _str(fields, 1),
            "vod_actor": _str(fields, 12),
            "vod_director": _str(fields, 7),
            "vod_content": _strip(_str(fields, 4)),
        }

    def _video_list(self, raw):
        out = []
        for fields in raw:
            item = self._video(fields)
            if item:
                out.append(item)
        return out

    # ---------------- 无播放源条目过滤（2026-12-16，#202）----------------
    # 症状：搜索/分类里部分「小说推文封面」海报点不进、弹回搜索页。根因不是触摸/布局，
    # 而是这些条目的 getDetail 只回一条占位段（f2=暂无播放源 / f9=未知源 / f4 空），
    # detailContent 按「无 path」过滤后返回空列表 → 壳拿不到详情就退回。
    # 抽样 37 条：封面含 /novel-pic/ 的 5 条里 4 条无源，其余 32 条全正常；
    # 但「婚礼审判进行时」也是 novel-pic 却可播 → 不能按封面域名一刀切，必须探一次详情。
    _NOVEL_MARK = "/novel-pic/"
    _PROBE_CACHE = {}       # vid -> (ts, ok)，会话内缓存，避免翻页/重复搜索反复打详情接口
    _PROBE_TTL = 600
    _PROBE_TIMEOUT = 3.0

    def _novel_has_source(self, vid):
        """轻量探 getDetail：field29 里 f4 非空才算有播放源。探测失败一律保留，不误杀。"""
        vid = _t(vid)
        if not vid:
            return True
        hit = self._PROBE_CACHE.get(vid)
        if hit and time.time() - hit[0] < self._PROBE_TTL:
            return hit[1]
        ok = True
        try:
            deadline = time.monotonic() + self._PROBE_TIMEOUT
            result = self._api("/api/proto/v5/drama/getDetail", {"id": vid}, "detail",
                               deadline=deadline)
            segs = (result.get("fields") or {}).get(29) or []
            # 只有「明确拿到占位段且 f4 全空」才判无源；接口报错/空返回一律保留，
            # 否则一次 429/超时就会把正常海报全删掉。
            ok = any(bool(_str(pb_fields(seg), 4)) for seg in segs) if segs else True
        except Exception:
            ok = True
        try:
            self._PROBE_CACHE[vid] = (time.time(), ok)
            if len(self._PROBE_CACHE) > 256:
                now = time.time()
                for key in [k for k, v in self._PROBE_CACHE.items()
                            if now - v[0] > self._PROBE_TTL]:
                    self._PROBE_CACHE.pop(key, None)
                if len(self._PROBE_CACHE) > 256:
                    self._PROBE_CACHE.clear()
        except Exception:
            pass
        return ok

    def _drop_no_source(self, items):
        """列表层过滤：只剔除 novel-pic 封面且详情无播放源的条目；其余原样返回。"""
        if not items:
            return items
        suspects = [(i, it) for i, it in enumerate(items)
                    if self._NOVEL_MARK in _t(it.get("vod_pic"))]
        if not suspects:
            return items
        flags = [True] * len(suspects)
        try:
            from concurrent.futures import ThreadPoolExecutor
            with ThreadPoolExecutor(max_workers=4) as pool:
                futs = [pool.submit(self._novel_has_source, it.get("vod_id"))
                        for _, it in suspects]
                for i, fut in enumerate(futs):
                    try:
                        flags[i] = bool(fut.result(timeout=5))
                    except Exception:
                        flags[i] = True
        except Exception:
            for i, (_, it) in enumerate(suspects):
                flags[i] = self._novel_has_source(it.get("vod_id"))
        drop = set(suspects[i][0] for i, ok in enumerate(flags) if not ok)
        return [it for i, it in enumerate(items) if i not in drop] if drop else items

    # ================= 九项 tab 筛选（2026-12-03 从 gdsaj 旧版迁回） =================
    # 筛选项：GET /api/ex/v3/drama/typeExtend?cate=<typeId1>，明文 JSON，只要 UA。
    # 请求参数名是 APK 管理端 Java 字段名 vodXxx，不是 JSON 字段名（movieClass 等）。
    # 实测（2026-12-03，juziappcc 新域名）：typeExtend 九项齐全；protobuf 分类接口
    # 的 URL query 仍认 vodClass/vodYear/vodOrderBy，筛选与翻页都生效。
    # 2026-12-03 实测：vodState/vodVersion 虽在 typeExtend 出现，但服务端忽略
    # （正片/预告片/花絮、高清版/剧场版… 结果完全一致），保留仅为与站点九项对齐。
    # 其余七项（分类/地区/年份/语言/排序/演员/导演）均实测生效。
    _FILTER_MAP = (('movieClass', 'vodClass', '分类'),
                   ('area', 'vodArea', '地区'),
                   ('year', 'vodYear', '年份'),
                   ('lang', 'vodLang', '语言'),
                   ('extendSort', 'vodOrderBy', '排序'),
                   ('star', 'vodActor', '演员'),
                   ('director', 'vodDirector', '导演'),
                   ('state', 'vodState', '状态'),
                   ('version', 'vodVersion', '版本'))
    _ft_cache = {}   # typeId -> (ts, filters)，成功缓存 6h，失败不写缓存

    def _get_json(self, url, timeout=6):
        headers = {'User-Agent': 'Mozilla/5.0', 'Accept': 'application/json'}
        if self._session is not None:
            try:
                resp = self._session.get(url, headers=headers, timeout=timeout, verify=False)
                return resp.text
            except Exception:
                pass
        req = urllib.request.Request(url, headers=headers)
        try:
            with urllib.request.urlopen(req, timeout=timeout, context=self._ctx()) as resp:
                return resp.read().decode('utf-8', 'replace')
        except Exception:
            return ''

    def _filters(self, tid):
        """取某个顶层分类的九项筛选（成功缓存 6 小时）"""
        hit = self._ft_cache.get(tid)
        if hit and time.time() - hit[0] < 21600:
            return hit[1]
        out = []
        try:
            text = self._get_json(self.host + '/api/ex/v3/drama/typeExtend?cate=%s' % tid)
            data = (json.loads(text).get('data') or {}) if text else {}
            for src, dst, label in self._FILTER_MAP:
                vals = []
                for value in str(data.get(src) or '').split(','):
                    value = value.strip()
                    if value and value not in vals:
                        vals.append(value)
                if not vals:
                    continue
                if dst == 'vodOrderBy':
                    opts = [{'n': v, 'v': v} for v in vals]
                else:
                    opts = [{'n': '全部', 'v': ''}] + [{'n': v, 'v': v} for v in vals]
                out.append({'key': dst, 'name': label, 'value': opts})
        except Exception:
            out = []
        if out:
            self._ft_cache[tid] = (time.time(), out)
        return out

    def homeContent(self, filter=True):
        cats = [{"type_id": tid, "type_name": name} for tid, name in CATEGORIES]
        if not filter:
            return {"class": cats}
        filters = {}
        tids = [c['type_id'] for c in cats if c['type_id'] != 'home']
        bag = {}
        try:
            from concurrent.futures import ThreadPoolExecutor
            with ThreadPoolExecutor(max_workers=7) as pool:
                futs = {pool.submit(self._filters, tid): tid for tid in tids}
                for fut, tid in futs.items():
                    try:
                        bag[tid] = fut.result(timeout=8)
                    except Exception:
                        bag[tid] = []
        except Exception:
            for tid in tids:
                bag[tid] = self._filters(tid)
        for tid in tids:
            if bag.get(tid):
                filters[tid] = bag[tid]
        return {"class": cats, "filters": filters}

    def homeVideoContent(self):
        result = self._api("/api/proto/v5/drama/search",
                           {"page": "1", "pagesize": "20"}, "list")
        raw = self._video_list(result.get("items") or [])
        return {"list": self._drop_no_source(raw)}

    def categoryContent(self, tid, pg, filter=False, extend=None):
        page = int(pg) if str(pg).isdigit() else 1
        if not tid or tid == "home":
            items = self.homeVideoContent().get("list") or []
            return {"list": items, "page": page, "pagecount": 1,
                    "limit": len(items), "total": len(items)}
        params = {"typeId1": tid, "page": str(page), "pagesize": "20"}
        # extend 是 dict；兼容调用方传 JSON 字符串。只收九项 vodXxx，避免把无关键塞进签名。
        try:
            ext = extend or {}
            if isinstance(ext, str) and ext.strip().startswith('{'):
                ext = json.loads(ext)
            if isinstance(ext, dict):
                valid = set(dst for _src, dst, _label in self._FILTER_MAP)
                for key in valid:
                    value = ext.get(key)
                    if value is None:
                        continue
                    value = str(value).strip()
                    if value and value not in ('全部', '*'):
                        params[key] = value
        except Exception:
            pass
        result = self._api("/api/proto/v5/drama/category", params, "list")
        raw_items = self._video_list(result.get("items") or [])
        items = self._drop_no_source(raw_items)
        more = len(raw_items) >= 20      # 翻页按站点原始条数，别被过滤后的数量提前截断
        return {
            "list": items,
            "page": page,
            "pagecount": page + 1 if more else page,
            "limit": len(items),
            "total": page * 20 if more else (page - 1) * 20 + len(raw_items),
        }

    def searchContent(self, key, quick=False, pg="1"):
        page = int(pg) if str(pg).isdigit() else 1
        result = self._api("/api/proto/v5/drama/search",
                           {"page": str(page), "pagesize": "20", "searchKeys": _t(key)}, "list")
        raw_items = self._video_list(result.get("items") or [])
        items = self._drop_no_source(raw_items)
        more = len(raw_items) >= 20      # 翻页按站点原始条数，别被过滤后的数量提前截断
        return {"list": items, "page": page,
                "pagecount": page + 1 if more else page,
                "limit": len(items),
                "total": page * 20 if more else (page - 1) * 20 + len(raw_items)}

    def searchContentPage(self, key, quick, pg="1"):
        return self.searchContent(key, quick, pg)

    # ------------------------------------------------------------------ 详情

    def detailContent(self, ids):
        vid = ids[0] if isinstance(ids, (list, tuple)) else ids
        vid = _t(vid)
        if not vid:
            return {"list": []}
        result = self._api("/api/proto/v5/drama/getDetail", {"id": vid}, "detail")
        fields = result.get("fields") or {}
        videos = fields.get(29) or []
        if not videos:
            return {"list": []}

        groups = {}
        order = []
        for seg in videos:
            vf = pb_fields(seg)
            source = _str(vf, 9) or _str(vf, 11) or "default"
            path = _str(vf, 4)
            if not path:
                continue
            if source not in groups:
                groups[source] = {"name": _str(vf, 10) or source, "eps": []}
                order.append(source)
            ep = _int(vf, 13)
            name = _str(vf, 2)
            if not name or name.isdigit():
                name = ("第%d集" % ep) if ep > 0 else "正片"
            groups[source]["eps"].append({
                "name": name,
                "s": source,
                "p": path,
            })

        play_from = []
        play_url = []
        line_map = {}
        for source in order:
            group = groups[source]
            if not group["eps"]:
                continue
            label = group["name"] or source
            if label in play_from:
                label = "%s-%d" % (label, len(play_from))
            entries = []
            for ep in group["eps"]:
                # v=vid：令牌线（JD- 等）取不到直链时，靠它在同集的其他线路里找可播地址
                entries.append("%s$%s" % (ep["name"],
                                          _b64e({"s": source, "p": ep["p"], "v": vid})))
            play_from.append(label)
            play_url.append("#".join(entries))
            line_map[source] = [ep["p"] for ep in group["eps"]]

        if not play_from:
            return {"list": []}

        # 线路表缓存（播放时兄弟线回退用）：只留最近 8 部，避免长会话涨内存
        try:
            self._line_cache[vid] = {"order": list(line_map.keys()), "map": line_map}
            while len(self._line_cache) > 8:
                self._line_cache.pop(next(iter(self._line_cache)))
        except Exception:
            pass

        item = {
            "vod_id": vid,
            "vod_name": _str(fields, 9),
            "vod_pic": _cover(_first(fields, 2)),
            "vod_remarks": _str(fields, 26),
            "vod_year": _str(fields, 18),
            "vod_area": _str(fields, 1),
            "vod_actor": _str(fields, 25),
            "vod_director": _str(fields, 12),
            "vod_content": _strip(_str(fields, 6)),
            "vod_play_from": "$$$".join(play_from),
            "vod_play_url": "$$$".join(play_url),
        }
        return {"list": [item]}

    # ------------------------------------------------------------------ 播放

    def playerContent(self, flag, id, vipFlags=None):
        deadline = time.monotonic() + 12.0
        header = {"User-Agent": "okhttp/3.12.1"}
        fail = {"parse": 0, "url": "", "header": header}
        raw_id = _t(id)
        if "$" in raw_id:
            raw_id = raw_id.split("$", 1)[-1].strip()
        try:
            payload = _b64d(raw_id)
        except Exception:
            return fail
        source = _t(payload.get("s"))
        path = _t(payload.get("p"))
        if not source or not path:
            return fail

        url = self._usable_url(source, path, deadline)
        if url:
            return {"parse": 0, "url": url, "header": header}

        # 令牌线（JD4K-可下载 等）：站点只回 `JD-xxxx` 播放令牌，直链在 APP 私有播放器里，
        # videoUsableUrl 原样回令牌 → TVBox 拿不到流。这里退到「同一集的兄弟线路」，
        # 用户在列表里点这条线仍能看（换源，不是黑屏）。（#190）
        alt = self._sibling_url(_t(payload.get("v")), source, path, deadline)
        if alt:
            return {"parse": 0, "url": alt, "header": header}
        return fail

    def _usable_url(self, source, path, deadline=None):
        """调 videoUsableUrl 换直链；令牌/空/非 http 一律返回 ""。"""
        params = {"vodPlayFrom": source, "playUrl": urllib.parse.quote(path, safe="")}
        result = self._api("/api/proto/v5/videoUsableUrl", params, "url", deadline=deadline)
        if "error" in result:
            return ""
        url = _str(result.get("fields") or {}, 1)
        if not url.startswith("http"):
            return ""
        return url

    def _sibling_url(self, vid, source, path, deadline=None):
        """同剧同集的兄弟线路回退：最多试 2 条，跳过令牌线与自身。"""
        if not vid:
            return ""
        ent = self._line_cache.get(vid)
        if not ent:
            return ""
        paths = ent["map"].get(source) or []
        idx = 0
        if path in paths:
            idx = paths.index(path)
        tried = 0
        for other in ent["order"]:
            if other == source or tried >= 2:
                continue
            cand = ent["map"].get(other) or []
            if not cand:
                continue
            cand_path = cand[idx] if idx < len(cand) else cand[0]
            if cand_path == path or _is_token_path(cand_path):
                continue
            tried += 1
            if deadline is not None and deadline - time.monotonic() < 1.0:
                break
            url = self._usable_url(other, cand_path, deadline)
            if url:
                return url
        return ""


def _b64e(obj):
    raw = json.dumps(obj, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
    return "zj:" + base64.urlsafe_b64encode(raw).decode("utf-8").rstrip("=")


def _b64d(text):
    raw = text[3:] if text.startswith("zj:") else text
    raw += "=" * (-len(raw) % 4)
    return json.loads(base64.urlsafe_b64decode(raw.encode("utf-8")).decode("utf-8"))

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

