# -*- coding: utf-8 -*-
"""
[4K]iLuju 爱撸剧 / iLuju（https://www.iluju.com/）TVBox / FongMi Python 爬虫。

站点是 Astro SSR 站，详情页默认给 SEO 精简版；必须带完整 Chromium 指纹头
才会渲染 WatchStage 播放器组件。播放链路：

    /api/lines/<slug>?play=1&ep=1     -> 9 条站点线路 + firstStream.officialLines(7 条官方画质)
    /api/play-token/<slug>            -> {"token": ...}  （TTL 6h，本源缓存）
    /api/play/<slug>?ep&src&line&k&_tok -> 实时签名直链（mp4 / m3u8）

官方 7 档：official:s 4K极速 / z 4K备用 / b 蓝光专线 / r 蓝光备用 /
c 海外专线 / c4k 4K原画 / v 4K超清。签名有时效，必须在 playerContent 现换。

域名防失联（2026-11-18）：
    https://huijiatv.com/ 是官方「防失联与实时测速总台」，其内联
    var CONFIG = {...} 中 sites[id="iluju"].nodes[] 给出当前官方域名与 probePath。
    本源 init() 时解析该发布页并逐一探测，选出可达域名作为 self.site；
    发布页不可达 / 解析失败 / 节点全挂 → 回退内置默认域名，不影响离线可用。
    extend.hosts 显式指定时完全跳过发布页（用户手动指定优先）。

配置示例：
{"key":"py_iluju_4k","name":"爱撸剧(4K)","type":3,"api":"./py/[4K]iLuju.py",
 "searchable":1,"quickSearch":1,"filterable":1}

extend 可指定域名：{"hosts":["https://www.iluju.com"]}
仅依赖标准库（urllib.request / json / re），无第三方依赖。
"""

import base64
import html as _html
import json
import re
import sys
import time
from urllib.parse import parse_qs, quote, unquote, urlencode

try:
    from base.spider import Spider as _BaseSpider
except ImportError:
    class _BaseSpider(object):
        pass


SITE = "https://www.iluju.com"
# 官方域名发布页（防失联总台）。CONFIG.sites[id=iluju].nodes 给出当前可用域名。
RELEASE_PAGE = "https://huijiatv.com"
_RELEASE_TTL = 3600        # 发布页结果缓存 1 小时，避免每次 init 都联网
_PROBE_TIMEOUT = 4         # 单节点 /robots.txt 探测超时
_RELEASE_CACHE = {"ts": 0.0, "url": ""}
UA = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
    "AppleWebKit/537.36 (KHTML, like Gecko) "
    "Chrome/124.0.0.0 Safari/537.36"
)
# 只带 UA + Accept 会被 CF 回 {"error":"bot_blocked","reason":"missing_browser_headers"}。
# 实测 Accept-Language / Sec-Fetch-Dest / Sec-Fetch-Mode 任一可解锁，这里全带最稳。
_API_HEADERS = {
    "User-Agent": UA,
    "Accept": "application/json, text/plain, */*",
    "Accept-Language": "zh-CN,zh;q=0.9",
    "Origin": SITE,
    "Referer": SITE + "/",
    "Sec-Fetch-Dest": "empty",
    "Sec-Fetch-Mode": "cors",
    "Sec-Fetch-Site": "same-origin",
    "Upgrade-Insecure-Requests": "1",
}
_HTML_HEADERS = {
    "User-Agent": UA,
    "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
    "Accept-Language": "zh-CN,zh;q=0.9",
    "Sec-Fetch-Dest": "document",
    "Sec-Fetch-Mode": "navigate",
    "Sec-Fetch-Site": "none",
    "Upgrade-Insecure-Requests": "1",
    "Referer": SITE + "/",
}
CATEGORIES = [
    ("tv", "剧集"),
    ("movie", "电影"),
    ("short", "短剧"),
    ("anime", "动漫"),
    ("variety", "综艺"),
]
DEFAULT_OFFICIAL = [
    ("official:s", "4K极速"),
    ("official:z", "4K备用"),
    ("official:b", "蓝光专线"),
    ("official:r", "蓝光备用"),
    ("official:c", "海外专线"),
    ("official:c4k", "4K原画"),
    ("official:v", "4K超清"),
]
# 各分类的筛选值不同（实测 2026-11-18），不能用一套通用值：
# 剧集=古装/现代/武侠/商战…，电影=动作/科幻/恐怖/战争…，短剧=逆袭/甜宠/战神…，
# 动漫=热血/战斗/玄幻/治愈…，综艺=真人秀/脱口秀/竞技…。
# 这里放从各分类页提取的真实值做兜底；运行时由 _fetch_filters() 动态刷新。
_FILTER_FALLBACK = {
    "tv": {
        "genre": ["古装", "现代", "悬疑", "爱情", "权谋", "奇幻", "历史", "武侠", "刑侦", "都市", "商战", "剧情", "喜剧"],
        "region": ["内地", "中国台湾", "中国香港", "韩国", "日本", "欧美", "泰国"],
    },
    "movie": {
        "genre": ["动作", "科幻", "喜剧", "悬疑", "剧情", "恐怖", "动画", "犯罪", "战争", "冒险", "奇幻"],
        "region": ["华语", "中国香港", "中国台湾", "欧美", "日本", "韩国"],
    },
    "short": {
        "genre": ["逆袭", "甜宠", "重生", "豪门", "战神", "穿越", "神豪", "打脸", "现代", "古装"],
        "region": ["内地"],
    },
    "anime": {
        "genre": ["热血", "奇幻", "战斗", "冒险", "搞笑", "科幻", "恋爱", "玄幻", "治愈", "动画"],
        "region": ["日本", "中国", "欧美"],
    },
    "variety": {
        "genre": ["真人秀", "音乐", "搞笑", "脱口秀", "竞技", "旅行", "观察", "游戏"],
        "region": ["内地", "韩国", "中国台湾", "欧美"],
    },
}
_YEARS = ["2026", "2025", "2024", "2023", "2022", "更早"]
_SORTS = [("近期热播", ""), ("最新更新", "latest"), ("高分口碑", "rating")]
_FILTER_TTL = 86400    # 筛选项一天刷一次即可
_LINE_TTL = 300       # 线路/集数缓存 5 分钟
_DROP_LINES = {"优选", "優選", "youxuan"}  # 不在详情线路列表展示的默认聚合线
_TOKEN_TTL = 18000    # 播放令牌缓存 5 小时（服务端 TTL 6 小时）
_DETAIL_TTL = 300     # 详情标题缓存 5 分钟
_PF_N = 8              # 列表页预热前 N 部（从列表点海报必走这些）
_PF_CONC = 3           # 预热并发：后台错峰跑，不占用户点击通道；再高会互抢变慢
_PF_QUIET = 2.0        # 用户活跃静默窗口：detailContent 被调用后 N 秒内预热完全停手，不抢带宽


def _clean(value):
    if value is None:
        return ""
    # 站点部分片名带零宽字符（\u200b/\ufeff），不清掉会污染剧名与匹配
    value = re.sub(r"[\u200b-\u200f\ufeff]", "", str(value))
    return re.sub(r"\s+", " ", value).strip()


def _safe_name(value):
    """分隔符铁律：名称里的 $ # $$$ 必须先清掉。"""
    return _clean(value).replace("$", "＄").replace("#", "＃")


def _unescape(value):
    return _html.unescape(_clean(value))


def _abs_pic(value, base=None):
    value = _unescape(value)
    if not value:
        return ""
    if value.startswith("//"):
        return "https:" + value
    if value.startswith("http://") or value.startswith("https://"):
        return value
    return (base or SITE) + ("" if value.startswith("/") else "/") + value


def _encode_token(data):
    raw = json.dumps(data, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
    return base64.urlsafe_b64encode(raw).decode("ascii").rstrip("=")


def _decode_token(token):
    pad = "=" * (-len(token) % 4)
    return json.loads(base64.urlsafe_b64decode(token + pad).decode("utf-8"))


class _NullLock(object):
    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False


class Spider(_BaseSpider):
    def __init__(self):
        self.site = SITE
        self.timeout = 15
        self.hosts = [SITE]
        self._lines_cache = {}
        self._detail_cache = {}
        self._list_cache = {}
        self._filter_cache = {}
        self._home_cache = None
        self._token = ""
        self._token_ts = 0
        self._detail_id = ""
        self._extend_hosts = []
        self._release_ts = 0
        # 列表页预热：从列表点海报必经路径，提前把详情算好写缓存 → 命中即零请求秒开
        self._pf_q = []
        self._pf_seen = set()
        self._pf_user_ts = 0.0
        self._pf_running = False
        self._card_meta = {}       # slug -> 列表卡片简要信息（详情命中预热时兜底补全）
        try:
            import threading
            self._pf_lock = threading.Lock()
        except Exception:
            self._pf_lock = None

    def _pf_locked(self):
        return self._pf_lock if self._pf_lock is not None else _NullLock()

    def _mark_user(self):
        """用户发起真实请求：预热让路，避免抢带宽/CPU（真机实证并发互抢会翻倍变慢）。"""
        self._pf_user_ts = time.time()

    def _queue_prefetch(self, items):
        if not items:
            return
        for it in items[:_PF_N]:
            slug = _clean(it.get("vod_id"))
            if not slug or slug in self._pf_seen:
                continue
            self._pf_seen.add(slug)
            self._card_meta[slug] = {
                "name": it.get("vod_name") or "",
                "poster": it.get("vod_pic") or "",
                "releaseDate": it.get("vod_year") or "",
                "latestLabel": it.get("vod_remarks") or "",
            }
            self._pf_q.append(slug)
        self._pf_kick()

    def _pf_kick(self):
        if self._pf_running:
            return
        self._pf_running = True
        try:
            import threading
            threading.Thread(target=self._pf_worker, daemon=True).start()
        except Exception:
            self._pf_running = False

    def _pf_worker(self):
        from concurrent.futures import ThreadPoolExecutor
        try:
            while True:
                if time.time() - self._pf_user_ts < _PF_QUIET:
                    time.sleep(0.3)
                    continue
                with self._pf_locked():
                    if not self._pf_q:
                        break
                    batch = []
                    while self._pf_q and len(batch) < _PF_CONC:
                        batch.append(self._pf_q.pop(0))
                if not batch:
                    break

                def _one(slug):
                    try:
                        c = self._detail_cache.get(slug)
                        if not (c and time.time() - c[0] < _DETAIL_TTL):
                            self._meta_from_html(slug)
                        c = self._lines_cache.get(slug)
                        if not (c and time.time() - c[0] < _LINE_TTL):
                            self._lines(slug)
                    except Exception:
                        pass

                with ThreadPoolExecutor(max_workers=_PF_CONC) as pool:
                    list(pool.map(_one, batch))
        except Exception:
            pass
        finally:
            self._pf_running = False

    def init(self, extend=""):
        hosts = []
        if isinstance(extend, dict):
            hosts = extend.get("hosts") or []
            timeout = extend.get("timeout")
            if timeout:
                self.timeout = int(timeout)
        elif extend:
            try:
                opts = json.loads(extend)
                hosts = opts.get("hosts") or []
                if opts.get("timeout"):
                    self.timeout = int(opts["timeout"])
            except Exception:
                hosts = []
        custom = []
        for host in hosts:
            host = str(host).strip().rstrip("/")
            if host.startswith("http") and host not in custom:
                custom.append(host)
        if custom:
            # extend 显式给了域名：用户手动指定优先，完全跳过发布页
            self._extend_hosts = list(custom)
            self.hosts = custom + [h for h in self.hosts if h not in custom]
            self.site = custom[0]
        else:
            self._resolve_release_site()

    def _resolve_release_site(self):
        """从官方域名发布页读取 iluju 当前节点；失败一律回退内置 SITE。

        发布页本身是 Cloudflare 后面的静态页，真机出口 IP 可能被拦，
        所以这里是「best effort」：任何异常都保留 self.site 原值。
        """
        try:
            if self._extend_hosts:
                return
            now = time.time()
            if (_RELEASE_CACHE["url"]
                    and now - _RELEASE_CACHE["ts"] < _RELEASE_TTL):
                self._apply_site(_RELEASE_CACHE["url"])
                return
            html_text = self._request(RELEASE_PAGE + "/", _HTML_HEADERS,
                                      timeout=_PROBE_TIMEOUT,
                                      referer=RELEASE_PAGE + "/")
            if not html_text:
                return
            match = re.search(r"\bvar\s+CONFIG\s*=\s*", html_text)
            if not match:
                return
            config, _ = json.JSONDecoder().raw_decode(html_text[match.end():])
            nodes = []
            for entry in config.get("sites") or []:
                if str(entry.get("id", "")).lower() == "iluju":
                    nodes = entry.get("nodes") or []
                    break
            candidates = []
            for node in nodes:
                url = _clean(node.get("url")).rstrip("/")
                if not url.startswith("http"):
                    continue
                probe = _clean(node.get("probePath")) or "/robots.txt"
                candidates.append((url, probe, bool(node.get("isPrimary"))))
            # 发布页给的仍是当前域名：不必探测，直接省下 4s 超时
            for url, probe, primary in candidates:
                if url.rstrip("/") == self.site.rstrip("/"):
                    _RELEASE_CACHE["ts"] = time.time()
                    _RELEASE_CACHE["url"] = url
                    return
            for url, probe, primary in candidates:
                if not primary:
                    continue
                if self._probe_node(url, probe):
                    _RELEASE_CACHE["ts"] = time.time()
                    _RELEASE_CACHE["url"] = url
                    self._apply_site(url)
                    return
            for url, probe, primary in candidates:
                if primary or not self._probe_node(url, probe):
                    continue
                _RELEASE_CACHE["ts"] = time.time()
                _RELEASE_CACHE["url"] = url
                self._apply_site(url)
                return
        except Exception:
            return

    def _probe_node(self, url, probe):
        """GET <node>/robots.txt，200 且有正文即视为可达。"""
        try:
            text = self._request(
                url + ("" if probe.startswith("/") else "/") + probe,
                _HTML_HEADERS, timeout=_PROBE_TIMEOUT, referer=url + "/"
            )
            return bool(text and len(text) > 2)
        except Exception:
            return False

    def _apply_site(self, url):
        url = url.rstrip("/")
        if not url or url == self.site:
            return
        self.site = url
        self.hosts = [url] + [h for h in self.hosts if h != url]
        # 域名换了，令牌和缓存全部作废，防止跨域名复用
        self._lines_cache.clear()
        self._detail_cache.clear()
        self._list_cache.clear()
        self._filter_cache.clear()
        self._home_cache = None
        self._token = ""
        self._token_ts = 0
        self._release_ts = time.time()

    def getName(self):
        return "爱撸剧4K"

    def destroy(self):
        self._lines_cache.clear()
        self._detail_cache.clear()
        self._list_cache.clear()
        self._filter_cache.clear()
        self._home_cache = None

    @staticmethod
    def _astro_unwrap(value):
        """Astro island props 的序列化格式：[0, 值] / [1, 数组]。"""
        if not isinstance(value, list) or len(value) != 2:
            return value
        kind, payload = value
        if kind == 0:
            return payload
        if kind == 1 and isinstance(payload, list):
            return [Spider._astro_unwrap(x) for x in payload]
        return payload

    # ------------------------------------------------------------------ HTTP
    def _fetch(self, path, params=None, api=False, timeout=None, extra=None):
        url = self.site.rstrip("/") + (path if path.startswith("/") else "/" + path)
        if params:
            clean = {k: v for k, v in params.items() if v not in (None, "", [])}
            if clean:
                url += "?" + urlencode(clean)
        headers = dict(_API_HEADERS if api else _HTML_HEADERS)
        headers["Origin"] = self.site
        headers["Referer"] = self.site + "/"
        if extra:
            headers.update(extra)
        return self._request(url, headers, timeout=timeout or self.timeout,
                             referer=self.site + "/")

    @staticmethod
    def _request(url, headers, timeout=None, referer=None):
        """直接请求完整 URL（发布页 / 探测节点不走 self.site）。"""
        import urllib.request as _urllib
        merged = dict(headers or {})
        if referer:
            merged["Referer"] = referer
        req = None
        try:
            req = _urllib.Request(url, headers=merged)
            with _urllib.urlopen(req, timeout=timeout or 15) as resp:
                return resp.read().decode("utf-8", "ignore")
        except Exception:
            # 兼容部分老壳：urlopen 没有上下文管理器
            if req is not None:
                try:
                    resp = _urllib.urlopen(req, timeout=timeout or 15)
                    return resp.read().decode("utf-8", "ignore")
                except Exception:
                    pass
            return ""

    def _json(self, path, params=None, extra=None):
        text = self._fetch(path, params=params, api=True, extra=extra)
        if not text:
            return None
        try:
            return json.loads(text)
        except Exception:
            return None

    # ------------------------------------------------------------- 解析卡片
    def _parse_cards(self, text, limit=None):
        """解析 SSR 卡片：<a href="/watch/slug" ... class="group block ..."> ... </a>"""
        out = []
        if not text:
            return out
        seen = set()
        pattern = re.compile(
            r'(<a\b[^>]*\bhref="/watch/([^"?#]+)"[^>]*>)(.*?)</a>', re.I | re.S
        )
        for match in pattern.finditer(text):
            tag, slug, body = match.group(1), match.group(2), match.group(3)
            # 2026-11-30 站点改版：卡片 class 由 "group block ..." 改为 "pc-a"。
            # 只认 href=/watch/ + 内含 <img，不再依赖具体 class（避免下次改版又全空）。
            if "<img" not in body:
                continue
            try:
                slug = unquote(slug)
            except Exception:
                pass
            if slug in seen:
                continue
            seen.add(slug)
            pic = re.search(r"<img\b[^>]*\bsrc=\"([^\"]+)\"", body, re.I)
            # 名字四级回退：data-cn（简中） > img alt > pc-name 文本 > slug
            name = re.search(r"\bdata-cn=\"([^\"]*)\"", body, re.I)
            if not name or not _unescape(name.group(1)).strip():
                name = re.search(r"<img\b[^>]*\balt=\"([^\"]+)\"", body, re.I)
            if not name:
                name = re.search(r'class="pc-name"[^>]*>.*?<span[^>]*>([^<]+)</span>', body, re.I | re.S)
            title = _unescape(name.group(1)) if name else slug
            title = re.split(r"\s*[（(]\s*(?:繁|偽|偄| altern)", title)[0].strip()
            # 集数：新版在 pc-tag / pc-overlay；旧版 bg-black/60 仍保留兼容
            remarks = re.search(r'class="pc-tag"[^>]*>\s*<span>([^<]+)</span>', body, re.I)
            if not remarks:
                remarks = re.search(r'class="pc-overlay"[^>]*>.*?<span[^>]*>([^<]+)</span>', body, re.I | re.S)
            if not remarks:
                remarks = re.search(r"bg-black/60[^\"']*\"[^>]*>([^<]+)</span>", body, re.I)
            if not remarks:
                remarks = re.search(r"rounded bg-black/60[^>]*>\s*([^<]+)", body, re.I)
            year = re.search(r">\s*(19\d{2}|20\d{2})\s*(?:<span|</p>|</div>)", body)
            if not year:
                year = re.search(r"(?:^|>)(19\d{2}|20\d{2})(?:<|\s)", body)
            rating = re.search(r"★\s*([0-9.]+)", body)
            item = {
                "vod_id": slug,
                "vod_name": _safe_name(title) or slug,
                "vod_pic": _abs_pic(pic.group(1), self.site) if pic else "",
                "vod_remarks": _safe_name(remarks.group(1)) if remarks else "",
            }
            if year:
                item["vod_year"] = year.group(1)
            if rating:
                item["vod_rating"] = rating.group(1)
            out.append(item)
            if limit and len(out) >= limit:
                break
        return out

    def _vod(self, item):
        """搜索建议接口条目 -> Vod。"""
        slug = _clean(item.get("slug"))
        if not slug:
            return None
        return {
            "vod_id": slug,
            "vod_name": _safe_name(item.get("name") or item.get("nameTw") or slug),
            "vod_pic": _abs_pic(item.get("poster"), self.site),
            "vod_remarks": _safe_name(item.get("latestLabel") or item.get("kind") or ""),
            "vod_year": str(item.get("year") or ""),
        }

    def _page_result(self, items, pg, pagecount=1):
        return {
            "list": items,
            "page": int(pg or 1),
            "pagecount": int(pagecount or 1),
            "limit": 60,
            "total": len(items) if pagecount <= 1 else "",
        }

    # -------------------------------------------------------------- 首页/分类
    def homeContent(self, filter=False):
        now = time.time()
        if self._home_cache and now - self._home_cache[0] < 600:
            self._queue_prefetch(self._home_cache[1].get("list"))
            return self._home_cache[1]
        categories = [{"type_id": tid, "type_name": name} for tid, name in CATEGORIES]
        result = {"class": categories}
        # 先拿卡片并入队预热（后台线程），再抓筛选——筛选要串行请求 5 个分类页
        # （实测约 24s），预热与之并行能把首屏 6 部的详情提前算好，点海报即命中。
        text = self._fetch("/")
        if text:
            cards = self._parse_cards(text, limit=24)
            if cards:
                result["list"] = cards
        if not result.get("list"):
            data = self._json("/api/suggest", params={"mode": "hot"})
            result["list"] = [
                v for v in (self._vod(i) for i in (data or {}).get("items", [])) if v
            ]
        self._queue_prefetch(result.get("list"))
        if filter:
            result["filters"] = {
                tid: self._filters_for(tid) for tid, _ in CATEGORIES
            }
        self._home_cache = (now, result)
        return result

    def _fetch_filters(self, tid):
        """从分类页 <a href="/tid?genre=xxx">标签</a> 动态提取真实筛选项。

        站点各分类的 genre/region 不同，且会随片库更新，硬编码迟早对不上。
        动态提取失败则用 _FILTER_FALLBACK（实测值），保证筛选面板永远可用。
        """
        now = time.time()
        cached = self._filter_cache.get(tid)
        if cached and now - cached[0] < _FILTER_TTL:
            return cached[1]
        result = {}
        text = self._fetch("/" + quote(tid))
        if text:
            pattern = re.compile(
                r'<a\b[^>]*href="/' + re.escape(tid) + r'\?([^"]+)"[^>]*>(.*?)</a>',
                re.I | re.S,
            )
            for match in pattern.finditer(text):
                query, body = match.group(1), match.group(2)
                try:
                    params = parse_qs(query)
                except Exception:
                    continue
                label = re.search(r'\bdata-cn="([^"]*)"', body)
                label = _unescape(label.group(1)) if label else _clean(
                    re.sub(r"<[^>]+>", "", body)
                )
                if not label or label == "全部":
                    continue
                for key in ("genre", "region", "year"):
                    values = params.get(key)
                    if not values or not values[0]:
                        continue
                    value = _unescape(values[0])
                    bucket = result.setdefault(key, [])
                    if value not in bucket:
                        bucket.append(value)
        # 兜底：任一维度没抓到就用实测值补齐
        fallback = _FILTER_FALLBACK.get(tid, {})
        for key in ("genre", "region"):
            if not result.get(key):
                result[key] = list(fallback.get(key, []))
        if not result.get("year"):
            result["year"] = list(_YEARS)
        self._filter_cache[tid] = (now, result)
        return result

    def _filters_for(self, tid):
        values = self._fetch_filters(tid)
        filters = [{
            "key": "sort", "name": "排序", "init": _SORTS[0][0],
            "value": [{"n": n, "v": v} for n, v in _SORTS],
        }]
        for key, name in (("genre", "类型"), ("region", "地区"), ("year", "年份")):
            filters.append({
                "key": key, "name": name, "init": "全部",
                "value": [{"n": "全部", "v": ""}] + [
                    {"n": v, "v": v} for v in values.get(key, [])
                ],
            })
        return filters

    def homeVideoContent(self):
        # 推荐 tab：优先用首页 SSR 卡片（24 条，含封面/更新状态），
        # /api/suggest?mode=hot 只有 8 条且字段少，仅作兜底。
        text = self._fetch("/")
        items = self._parse_cards(text)
        if not items:
            data = self._json("/api/suggest", params={"mode": "hot"})
            items = [v for v in (self._vod(i) for i in (data or {}).get("items", [])) if v]
        self._queue_prefetch(items)
        return {"list": items}

    def categoryContent(self, tid, pg, filter=False, extend=None):
        pg = max(1, int(pg or 1))
        tid = _clean(tid).strip("/") or "tv"
        params = {"page": pg}
        # 壳会把筛选面板的「全部 / 近期热播」等显示名原样回传（真机实证），
        # 这些不是合法筛选值，拼进 URL 会命中 0 条 → 必须剔除。
        _NO_FILTER = {"全部", "全", "全部地区", "全部类型", "全部年份",
                      "近期热播", "默认", "default", "all", "不限"}
        _SORT_NAMES = {n: v for n, v in _SORTS}
        if isinstance(extend, dict):
            for key in ("sort", "genre", "region", "year"):
                value = _clean(extend.get(key))
                if not value or value in _NO_FILTER:
                    continue
                if key == "sort":
                    # sort 传回的是显示名（近期热播/高分口碑），转成接口值
                    value = _SORT_NAMES.get(value, value)
                    if not value:
                        continue
                params[key] = value
        path = "/" + quote(tid)
        cache_key = path + "?" + urlencode(params)
        cached = self._list_cache.get(cache_key)
        if cached and time.time() - cached[0] < 300:
            self._queue_prefetch(cached[1].get("list"))
            return cached[1]
        text = self._fetch(path, params=params)
        items = self._parse_cards(text)
        pages = 1
        if text:
            nums = [int(x) for x in re.findall(r"[?&]page=(\d+)", text)]
            if nums:
                pages = max(nums)
        if not items and pg == 1:
            data = self._json("/api/suggest", params={"mode": "hot"})
            items = [
                v for v in (self._vod(i) for i in (data or {}).get("items", [])) if v
            ]
        result = self._page_result(items, pg, max(pages, pg))
        self._list_cache[cache_key] = (time.time(), result)
        self._queue_prefetch(result.get("list"))
        return result

    # ------------------------------------------------------------------ 搜索
    def searchContent(self, key, quick=False, pg=1):
        pg = max(1, int(pg or 1))
        keyword = _clean(key)
        if not keyword:
            return self._page_result([], pg)
        items = []
        if pg == 1:
            data = self._json("/api/suggest", params={"q": keyword})
            for entry in (data or {}).get("items", []):
                vod = self._vod(entry)
                if vod:
                    items.append(vod)
        if not items:
            text = self._fetch("/search", params={"q": keyword, "page": pg})
            items = self._parse_cards(text)
        self._queue_prefetch(items)
        return self._page_result(items, pg, 1 if len(items) < 24 else pg + 1)

    # ------------------------------------------------------------------ 详情
    def _meta_from_html(self, slug):
        cached = self._detail_cache.get(slug)
        if cached and time.time() - cached[0] < _DETAIL_TTL:
            return cached[1]
        meta = {}
        text = self._fetch("/watch/" + quote(slug))
        if text:
            # 带完整浏览器头时 SSR 会输出 WatchStage island，props 里元数据最全
            match = re.search(
                r'<astro-island[^>]*component-url="/_astro/WatchStage[^"]*"'
                r'[^>]*\bprops="([^"]+)"', text, re.I | re.S
            )
            if match:
                try:
                    props = json.loads(_html.unescape(match.group(1)))
                    title = self._astro_unwrap(props.get("title"))
                    if isinstance(title, dict):
                        meta = {
                            key: self._astro_unwrap(value)
                            for key, value in title.items()
                        }
                    if props.get("initialEp"):
                        meta["initialEp"] = self._astro_unwrap(props["initialEp"])
                except Exception:
                    pass
            if not meta:
                for block in re.findall(
                    r'<script[^>]*type="application/ld\+json"[^>]*>(.*?)</script>',
                    text, re.I | re.S
                ):
                    try:
                        data = json.loads(block)
                    except Exception:
                        continue
                    nodes = data if isinstance(data, list) else [data]
                    for node in nodes:
                        if not isinstance(node, dict):
                            continue
                        if node.get("@type") in ("TVSeries", "Movie"):
                            meta = node
                            break
                    if meta:
                        break
        self._detail_cache[slug] = (time.time(), meta)
        return meta

    def _lines(self, slug):
        cached = self._lines_cache.get(slug)
        if cached and time.time() - cached[0] < _LINE_TTL:
            return cached[1]
        data = self._json(
            "/api/lines/" + quote(slug), params={"play": 1, "ep": 1}
        )
        if not data or not data.get("lines"):
            return None
        self._lines_cache[slug] = (time.time(), data)
        return data

    def detailContent(self, ids):
        slug = _clean(ids[0] if ids else "")
        if not slug:
            return {"list": []}
        self._mark_user()   # 用户点进详情：预热让路 2 秒，不抢带宽
        from concurrent.futures import ThreadPoolExecutor
        with ThreadPoolExecutor(max_workers=2) as pool:
            future_meta = pool.submit(self._meta_from_html, slug)
            future_lines = pool.submit(self._lines, slug)
            meta = future_meta.result()
            data = future_lines.result()

        name = _clean(meta.get("name") or meta.get("nameTw")) if meta else ""
        if not name:
            name = slug
        pic = ""
        if meta:
            pic = _abs_pic(meta.get("poster") or meta.get("image") or meta.get("backdrop"), self.site)
        content = _clean(meta.get("overview") or meta.get("description")) if meta else ""
        year = _clean(
            meta.get("releaseDate") or meta.get("datePublished") if meta else ""
        )[:4]
        area = ""
        if meta:
            countries = meta.get("countries") or meta.get("countryOfOrigin") or []
            if countries and isinstance(countries[0], dict):
                area = _clean(countries[0].get("name"))
            elif countries:
                area = _clean(countries[0])
        genre = (meta.get("genres") or meta.get("genre")) if meta else None
        if isinstance(genre, list):
            genre = " / ".join(
                _clean(g.get("name") if isinstance(g, dict) else g) for g in genre
            )
        actor = (meta.get("cast") or meta.get("actor")) if meta else None
        if isinstance(actor, list):
            actor = ", ".join(
                _clean(a.get("name") if isinstance(a, dict) else a) for a in actor
            )
        director = meta.get("director") if meta else None
        if isinstance(director, dict):
            director = _clean(director.get("name"))

        lines = (data or {}).get("lines") or []
        first = (data or {}).get("firstStream") or {}
        official = []
        for item in first.get("officialLines") or []:
            line_id = _clean(item.get("id"))
            line_name = _clean(item.get("name") or item.get("nameTw"))
            if line_id:
                official.append((line_id, line_name))
        if not official:
            official = DEFAULT_OFFICIAL
        official_src = _clean(first.get("sourceId")) or "youxuan"

        # 集数基准：优先取首选线路的 episodes，其次取任意一条线路
        base_eps = []
        for line in lines:
            eps = line.get("episodes") or []
            if line.get("preferred") and eps:
                base_eps = eps
                break
        if not base_eps:
            for line in lines:
                if line.get("episodes"):
                    base_eps = line["episodes"]
                    break

        play_from = []
        play_url = []
        for line_id, line_name in official:
            urls = []
            for ep in base_eps:
                index = ep.get("index")
                if not index:
                    continue
                token = _encode_token(
                    [slug, int(index), official_src, line_id, _clean(ep.get("epKey"))]
                )
                urls.append(
                    _safe_name(ep.get("name") or ("第%s集" % index)) + "$" + token
                )
            if urls:
                play_from.append(_safe_name("官方·" + line_name))
                play_url.append("#".join(urls))

        for line in lines:
            source_id = _clean(line.get("sourceId"))
            source_name = _clean(line.get("sourceName") or line.get("sourceNameTw"))
            if source_id in _DROP_LINES or source_name in _DROP_LINES:
                continue
            eps = line.get("episodes") or []
            if not source_id or not eps:
                continue
            urls = []
            for ep in eps:
                index = ep.get("index")
                if not index:
                    continue
                token = _encode_token(
                    [slug, int(index), source_id, "", _clean(ep.get("epKey"))]
                )
                urls.append(
                    _safe_name(ep.get("name") or ("第%s集" % index)) + "$" + token
                )
            if urls:
                play_from.append(_safe_name(line.get("sourceName") or source_id))
                play_url.append("#".join(urls))

        remarks = _clean(meta.get("latestLabel")) if meta else ""
        if not remarks and base_eps:
            remarks = "更新至%s集" % len(base_eps)
        vod = {
            "vod_id": slug,
            "vod_name": _safe_name(name),
            "vod_pic": pic,
            "vod_remarks": _safe_name(remarks),
            "vod_year": year,
            "vod_area": _safe_name(area),
            "vod_lang": "国语",
            "vod_director": _safe_name(director),
            "vod_actor": _safe_name(actor),
            "vod_content": _safe_name(content),
            "vod_class": _safe_name(genre),
            "vod_play_from": "$$$".join(play_from),
            "vod_play_url": "$$$".join(play_url),
        }
        return {"list": [vod]}

    # ------------------------------------------------------------------ 播放
    def _get_token(self, force=False):
        now = time.time()
        if not force and self._token and now - self._token_ts < _TOKEN_TTL:
            return self._token
        data = self._json("/api/play-token/" + quote(self._detail_id or ""))
        token = _clean((data or {}).get("token"))
        if token:
            self._token = token
            self._token_ts = now
        return token

    def playerContent(self, flag, id, vipFlags=None):
        self._detail_id = ""
        try:
            parts = _decode_token(str(id))
            slug, ep, source, line, ep_key = (
                _clean(parts[0]), int(parts[1]), _clean(parts[2]),
                _clean(parts[3]), _clean(parts[4]),
            )
        except Exception:
            # 兼容直接传进来的是完整 URL / slug
            slug = _clean(id)
            ep, source, line, ep_key = 1, "youxuan", "official:s", ""
        if not slug:
            return {"parse": 0, "url": "", "msg": "播放参数无效", "code": 1}

        self._detail_id = slug
        token = self._get_token()
        params = {"ep": ep, "src": source, "_tok": token}
        if line:
            params["line"] = line
        if ep_key:
            params["k"] = ep_key
        path = "/api/play/" + quote(slug)
        data = self._json(path, params=params)
        if data and data.get("url"):
            return {
                "parse": 0,
                "url": data["url"],
                "header": {"User-Agent": UA, "Referer": self.site + "/"},
                "code": 0,
            }

        # token 过期 / 线路失效：强刷一次 token 再试
        token = self._get_token(force=True)
        if token:
            params["_tok"] = token
            data = self._json(path, params=params)
            if data and data.get("url"):
                return {
                    "parse": 0,
                    "url": data["url"],
                    "header": {"User-Agent": UA, "Referer": self.site + "/"},
                    "code": 0,
                }

        # 兜底：详情接口 firstStream 里自带一条 30 分钟直链
        lines = self._lines(slug)
        first = (lines or {}).get("firstStream") or {}
        if first.get("url") and (not line or line == first.get("line")):
            return {
                "parse": 0,
                "url": first["url"],
                "header": {"User-Agent": UA, "Referer": self.site + "/"},
                "code": 0,
            }
        reason = _clean((data or {}).get("error") or (data or {}).get("reason"))
        return {
            "parse": 0,
            "url": "",
            "msg": ("播放地址获取失败" + ("：" + reason if reason else "")),
            "code": 1,
        }

    def playContent(self, flag, id, vipFlags=None):
        return self.playerContent(flag, id, vipFlags)

    # ------------------------------------------------------------------ 杂项
    def isVideoFormat(self, url):
        return bool(re.search(r"\.(m3u8|mp4|flv|ts)(?:[?#]|$)", str(url), re.I))

    def manualVideoCheck(self):
        return False

    def localProxy(self, param):
        return [404, "text/plain", "Not Found"]
