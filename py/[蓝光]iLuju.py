# -*- coding: utf-8 -*-
"""
[4K]iLuju 爱撸剧 / iLuju（https://www.iluju.com/）TVBox / FongMi Python 爬虫。

2026-12-17 重要改版适配：站点从 Astro SSR 全面换成 React SPA（/assets/index-*.js +
<div id="root">），旧的 SSR 卡片解析与 /api/suggest /api/lines /api/play-token /api/play
全部失效（404 接口不存在）。新版是一套 JSON API：

    /api/home                              首页 rails / hero / 热榜
    /api/search?q=                         搜索
    /api/discover?category=&page=&...       分类 / 筛选（facets）
    /api/title/{type}/{id}?lang=zh-Hans     详情元数据 + seasons[].episodes[]
    /api/play/session        POST {titleId,type,hproof}          -> token(TTL 6h)
    /api/play/match          POST + X-Play-Token                  -> workId/workProof/lines[]
    /api/play/resolve?titleId&type&lineId&season&episode&workId  -> mp4/m3u8 真链

    其中 match/resolve 需要 X-Velvet-Device-Id（vel_ + 随机 hex，可本地生成）与
    X-Play-Token；hproof/workProof 服务端实测可空，脚本按空处理即可出链。

域名防失联：huijiatv.com 发布页 var CONFIG.sites[id=iluju].nodes[] 给出当前官方域名；
init 时 best-effort 解析 + 探测，失败回退内置 SITE。extend.hosts 显式指定则跳过发布页。
仅依赖标准库（urllib.request / json / re / base64），无第三方依赖。
"""
import base64
import html as _html
import json
import re
import sys
import time
from urllib.parse import quote, unquote, urlencode

try:
    from base.spider import Spider as _BaseSpider
except ImportError:
    class _BaseSpider(object):
        pass


SITE = "https://www.iluju.com"
RELEASE_PAGE = "https://huijiatv.com"
_RELEASE_TTL = 3600
_PROBE_TIMEOUT = 4
_RELEASE_CACHE = {"ts": 0.0, "url": ""}
UA = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
    "AppleWebKit/537.36 (KHTML, like Gecko) "
    "Chrome/124.0.0.0 Safari/537.36"
)
# CF Worker 按请求头分流：只带 UA 会拿到 2.7KB 空壳页；补全浏览器头才走 JSON API。
_API_HEADERS = {
    "User-Agent": UA,
    "Accept": "application/json, text/plain, */*",
    "Accept-Language": "zh-CN,zh;q=0.9",
    "Origin": SITE,
    "Referer": SITE + "/",
    "Sec-Fetch-Dest": "empty",
    "Sec-Fetch-Mode": "cors",
    "Sec-Fetch-Site": "same-origin",
}
_HTML_HEADERS = {
    "User-Agent": UA,
    "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
    "Accept-Language": "zh-CN,zh;q=0.9",
    "Sec-Fetch-Dest": "document",
    "Sec-Fetch-Mode": "navigate",
    "Sec-Fetch-Site": "none",
    "Referer": SITE + "/",
}
LANG = "zh-Hans"
# 新版 category 取值（站点 DiscoverPage 实测）：all/drama/movie/anime/variety
CATEGORIES = [
    ("drama", "剧集"),
    ("movie", "电影"),
    ("anime", "动漫"),
    ("variety", "综艺"),
    ("all", "全部"),
]
_SORTS = [("热门", "hot"), ("评分", "rating"), ("最新", "latest")]
_YEARS = ["2026", "2025", "2024", "2023", "2022", "2021", "2020"]
_REGIONS = [
    ("全部地区", "all"), ("中国大陆", "cn"), ("中国香港", "hk"),
    ("中国台湾", "tw"), ("美国", "us"), ("韩国", "kr"), ("日本", "jp"),
]
_GENRES_FALLBACK = {
    ("18", "剧情"), ("878", "科幻"), ("9648", "悬疑"), ("28", "动作"),
    ("14", "奇幻"), ("36", "古装历史"), ("80", "犯罪"), ("35", "喜剧"),
    ("10749", "爱情"), ("16", "动画"), ("10764", "综艺"),
}
_TOKEN_TTL = 18000       # playSession token 缓存 5h（服务端 6h）
_MATCH_TTL = 300         # playMatch 线路结果缓存 5min
_DETAIL_TTL = 300
_LIST_TTL = 120
_PLAY_CACHE = {}         # titleId -> {"ts":, "match":, "token":, "token_ts":}


def _clean(value):
    if value is None:
        return ""
    value = re.sub(r"[\u200b-\u200f\ufeff]", "", str(value))
    return re.sub(r"\s+", " ", value).strip()


def _safe_name(value):
    """分隔符铁律：名称里的 $ # 必须先清掉。"""
    return _clean(value).replace("$", "＄").replace("#", "＃")


def _lang(value):
    """站点字段是 {hans, hant} 双语 dict，取简中。"""
    if isinstance(value, dict):
        return _clean(value.get("hans") or value.get("hant"))
    return _clean(value)


def _abs_pic(value, base=None):
    value = _clean(value)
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


def _device_id():
    """vel_ + 16 hex，服务端只校验格式不校验真伪（实测可本地生成）。"""
    try:
        import uuid
        return "vel_" + uuid.uuid4().hex[:16]
    except Exception:
        return "vel_%012x" % int(time.time() * 1000)


class Spider(_BaseSpider):
    def __init__(self):
        self.site = SITE
        self.timeout = 15
        self.hosts = [SITE]
        self._detail_cache = {}
        self._list_cache = {}
        self._filter_cache = {}
        self._home_cache = None
        self._extend_hosts = []
        self._device = _device_id()

    # --------------------------------------------------------------- HTTP
    @staticmethod
    def _request(url, headers, timeout=None, body=None):
        """urllib 直连完整 URL；body 为 dict 时发 JSON POST。"""
        import urllib.request as _urllib
        merged = dict(headers or {})
        data = None
        if body is not None:
            data = json.dumps(body, ensure_ascii=False).encode("utf-8")
            merged["Content-Type"] = "application/json"
        req = None
        try:
            req = _urllib.Request(url, data=data, headers=merged,
                                  method="POST" if data is not None else "GET")
            with _urllib.urlopen(req, timeout=timeout or 15) as resp:
                return resp.read().decode("utf-8", "ignore")
        except Exception:
            if req is not None:
                try:
                    resp = _urllib.urlopen(req, timeout=timeout or 15)
                    return resp.read().decode("utf-8", "ignore")
                except Exception:
                    pass
            return ""

    def _fetch(self, path, params=None, api=True, body=None, extra=None, timeout=None):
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
        return self._request(url, headers, timeout=timeout or self.timeout, body=body)

    def _json(self, path, params=None, body=None, extra=None, timeout=None):
        text = self._fetch(path, params=params, body=body, extra=extra, timeout=timeout)
        if not text:
            return None
        try:
            return json.loads(text)
        except Exception:
            return None

    # --------------------------------------------------------- 域名/发布页
    def init(self, extend=""):
        hosts = []
        if isinstance(extend, dict):
            hosts = extend.get("hosts") or []
            if extend.get("timeout"):
                self.timeout = int(extend["timeout"])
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
            self._extend_hosts = list(custom)
            self.hosts = custom + [h for h in self.hosts if h not in custom]
            self.site = custom[0]
        else:
            self._resolve_release_site()

    def _resolve_release_site(self):
        try:
            if self._extend_hosts:
                return
            now = time.time()
            if _RELEASE_CACHE["url"] and now - _RELEASE_CACHE["ts"] < _RELEASE_TTL:
                self._apply_site(_RELEASE_CACHE["url"])
                return
            html_text = self._request(RELEASE_PAGE + "/", _HTML_HEADERS,
                                      timeout=_PROBE_TIMEOUT)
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
            for url, probe, primary in candidates:
                if url.rstrip("/") == self.site.rstrip("/"):
                    _RELEASE_CACHE["ts"] = now
                    _RELEASE_CACHE["url"] = url
                    return
            for url, probe, primary in candidates:
                if primary and self._probe_node(url, probe):
                    _RELEASE_CACHE["ts"] = now
                    _RELEASE_CACHE["url"] = url
                    self._apply_site(url)
                    return
            for url, probe, primary in candidates:
                if primary or not self._probe_node(url, probe):
                    continue
                _RELEASE_CACHE["ts"] = now
                _RELEASE_CACHE["url"] = url
                self._apply_site(url)
                return
        except Exception:
            return

    def _probe_node(self, url, probe):
        try:
            text = self._request(
                url + ("" if probe.startswith("/") else "/") + probe,
                _HTML_HEADERS, timeout=_PROBE_TIMEOUT)
            return bool(text and len(text) > 2)
        except Exception:
            return False

    def _apply_site(self, url):
        url = url.rstrip("/")
        if not url or url == self.site:
            return
        self.site = url
        self.hosts = [url] + [h for h in self.hosts if h != url]
        self._detail_cache.clear()
        self._list_cache.clear()
        self._filter_cache.clear()
        self._home_cache = None
        _PLAY_CACHE.clear()

    def getName(self):
        return "爱撸剧4K"

    def destroy(self):
        self._detail_cache.clear()
        self._list_cache.clear()
        self._filter_cache.clear()
        self._home_cache = None

    # ----------------------------------------------------------- Vod 构造
    def _vod(self, item):
        if not isinstance(item, dict):
            return None
        slug = _clean(item.get("id"))
        if not slug:
            return None
        title = _lang(item.get("title")) or _clean(item.get("originalTitle")) or slug
        # 集数/更新状态角标
        badge = _lang(item.get("badge")) or _lang(item.get("latestUpdateLabel"))
        if not badge:
            eps = item.get("episodeCount")
            badge = ("全%s集" % eps) if eps else ""
        return {
            "vod_id": slug,
            "vod_name": _safe_name(title),
            "vod_pic": _abs_pic(item.get("posterUrl") or item.get("backdropUrl"), self.site),
            "vod_remarks": _safe_name(badge),
            "vod_year": str(item.get("year") or ""),
        }

    def _page_result(self, items, pg, pagecount=1, total=""):
        return {
            "list": items,
            "page": int(pg or 1),
            "pagecount": int(pagecount or 1),
            "limit": 24,
            "total": total if total != "" else (len(items) if pagecount <= 1 else ""),
        }

    # -------------------------------------------------------------- 首页
    def homeContent(self, filter=False):
        now = time.time()
        if self._home_cache and now - self._home_cache[0] < 600:
            return self._home_cache[1]
        _flt_pre = None
        if filter:
            import concurrent.futures as _cf
            _flt_pre = _cf.ThreadPoolExecutor(max_workers=1).submit(self._fetch_filters)
        data = self._json("/api/home", params={"lang": LANG})
        result = {"class": [{"type_id": tid, "type_name": name} for tid, name in CATEGORIES]}
        items = []
        if data:
            # hero + 热榜 + 各 rail 的 items，去重
            pools = [data.get("hero"), data.get("trendingTop10")]
            for rail in data.get("rails") or []:
                pools.append(rail.get("items"))
            seen = set()
            for pool in pools:
                for entry in pool or []:
                    vod = self._vod(entry)
                    if vod and vod["vod_id"] not in seen:
                        seen.add(vod["vod_id"])
                        items.append(vod)
        if not items:
            data2 = self._json("/api/search", params={"lang": LANG})
            items = [v for v in (self._vod(i) for i in (data2 or {}).get("items", [])) if v]
        result["list"] = items
        if filter:
            # 并发预取的 facets 先落地缓存，_filters_for 直接命中，避免重复 /api/discover
            if _flt_pre is not None:
                try:
                    _flt_pre.result(timeout=4)
                except Exception:
                    pass
            result["filters"] = {tid: self._filters_for(tid) for tid, _ in CATEGORIES}
        self._home_cache = (now, result)
        return result

    def homeVideoContent(self):
        if self._home_cache and time.time() - self._home_cache[0] < 600:
            return {"list": self._home_cache[1].get("list") or []}
        data = self._json("/api/home", params={"lang": LANG})
        items = []
        if data:
            seen = set()
            for entry in (data.get("hero") or []) + (data.get("trendingTop10") or []):
                vod = self._vod(entry)
                if vod and vod["vod_id"] not in seen:
                    seen.add(vod["vod_id"])
                    items.append(vod)
        if not items:
            data2 = self._json("/api/search", params={"lang": LANG})
            items = [v for v in (self._vod(i) for i in (data2 or {}).get("items", [])) if v]
        return {"list": items}

    # -------------------------------------------------------------- 筛选
    def _fetch_filters(self):
        now = time.time()
        cached = self._filter_cache.get("_all")
        if cached and now - cached[0] < 86400:
            return cached[1]
        data = self._json("/api/discover", params={"category": "all", "page": 1,
                                                   "pageSize": 1, "lang": LANG}) or {}
        facets = data.get("facets") or {}
        genres = [(str(g.get("id")), _lang(g.get("name")))
                  for g in facets.get("genres") or [] if g.get("id")]
        regions = [(str(r.get("code")), _lang(r.get("name")))
                   for r in facets.get("regions") or [] if r.get("code")]
        years = [str(y) for y in facets.get("years") or []]
        result = {"genres": genres or sorted(_GENRES_FALLBACK),
                  "regions": regions or list(_REGIONS),
                  "years": years or _YEARS}
        self._filter_cache["_all"] = (now, result)
        return result

    def _filters_for(self, tid):
        f = self._fetch_filters()
        filters = [{
            "key": "sort", "name": "排序", "init": _SORTS[0][0],
            "value": [{"n": n, "v": v} for n, v in _SORTS],
        }]
        filters.append({
            "key": "genre", "name": "类型", "init": "全部",
            "value": [{"n": "全部", "v": ""}] + [
                {"n": name, "v": val} for val, name in f["genres"]
            ],
        })
        filters.append({
            "key": "region", "name": "地区", "init": "全部",
            "value": [{"n": "全部", "v": ""}] + [
                {"n": name, "v": val} for val, name in f["regions"]
            ],
        })
        filters.append({
            "key": "year", "name": "年份", "init": "全部",
            "value": [{"n": "全部", "v": ""}] + [
                {"n": y, "v": y} for y in f["years"]
            ],
        })
        return filters

    # -------------------------------------------------------------- 分类
    def categoryContent(self, tid, pg, filter=False, extend=None):
        pg = max(1, int(pg or 1))
        category = _clean(tid).strip("/") or "all"
        if category not in ("all", "drama", "movie", "anime", "variety", "short"):
            category = "all"
        params = {"category": category, "page": pg, "pageSize": 24, "lang": LANG}
        _NO = {"全部", "全", "全部地区", "全部类型", "全部年份", "热门", "默认", "all", "不限"}
        _SORT_NAMES = {n: v for n, v in _SORTS}
        if isinstance(extend, dict):
            for key in ("sort", "genre", "region", "year", "platform"):
                value = _clean(extend.get(key))
                if not value or value in _NO:
                    continue
                if key == "sort":
                    value = _SORT_NAMES.get(value, value)
                params[key] = value
        cache_key = urlencode(params)
        cached = self._list_cache.get(cache_key)
        if cached and time.time() - cached[0] < _LIST_TTL:
            return cached[1]
        data = self._json("/api/discover", params=params) or {}
        items = [v for v in (self._vod(i) for i in data.get("items") or []) if v]
        result = self._page_result(items, pg, data.get("totalPages") or 1,
                                   total=data.get("total") or "")
        self._list_cache[cache_key] = (time.time(), result)
        return result

    # -------------------------------------------------------------- 搜索
    def searchContent(self, key, quick=False, pg=1):
        pg = max(1, int(pg or 1))
        keyword = _clean(key)
        if not keyword:
            return self._page_result([], pg)
        data = self._json("/api/search", params={"q": keyword, "lang": LANG}) or {}
        items = [v for v in (self._vod(i) for i in data.get("items") or []) if v]
        return self._page_result(items, pg, max(1, int((data.get("total") or 0) // 24 + 1)),
                                 total=data.get("total") or "")

    # -------------------------------------------------------------- 详情
    def _title_detail(self, title_id, vtype):
        cached = self._detail_cache.get(title_id)
        if cached and time.time() - cached[0] < _DETAIL_TTL:
            return cached[1]
        data = self._json("/api/title/%s/%s" % (quote(vtype), quote(str(title_id))),
                          params={"lang": LANG})
        if data:
            self._detail_cache[title_id] = (time.time(), data)
        return data

    def _play_session(self, title_id, vtype, force=False):
        entry = _PLAY_CACHE.get(title_id) or {}
        if not force and entry.get("token") and time.time() - entry.get("token_ts", 0) < _TOKEN_TTL:
            return entry["token"]
        data = self._json("/api/play/session",
                          body={"titleId": title_id, "type": vtype, "hproof": ""},
                          extra={"X-Velvet-Device-Id": self._device})
        token = _clean((data or {}).get("token"))
        if token:
            entry["token"] = token
            entry["token_ts"] = time.time()
            _PLAY_CACHE[title_id] = entry
        return token

    def _play_match(self, title_id, vtype, detail, token, force=False):
        entry = _PLAY_CACHE.get(title_id) or {}
        if not force and entry.get("match") and time.time() - entry.get("match_ts", 0) < _MATCH_TTL:
            return entry["match"]
        seasons = []
        for s in (detail.get("seasons") or []):
            sn = s.get("seasonNumber")
            if isinstance(sn, int) and sn >= 1:
                seasons.append({"season": sn, "year": s.get("year") or detail.get("year"),
                                "listed": s.get("episodeCount")})
        if not seasons:
            seasons = [{"season": 1, "year": detail.get("year"),
                        "listed": detail.get("episodeCount")}]
        people = []
        for p in list(detail.get("director") or []) + list(detail.get("cast") or []):
            people.append(p if isinstance(p, str) else _lang(p))
        people = [p for p in people if p][:6]
        body = {
            "titleId": title_id, "type": vtype,
            "name": _lang(detail.get("title")), "aliases": detail.get("aliases") or [],
            "kind": detail.get("category") or "", "year": detail.get("year"),
            "people": people, "seasons": seasons, "lookup": [1],
            "token": token, "hproof": "",
        }
        data = self._json("/api/play/match", body=body,
                          extra={"X-Play-Token": token, "X-Velvet-Device-Id": self._device})
        if data and data.get("ok"):
            entry["match"] = data
            entry["match_ts"] = time.time()
            _PLAY_CACHE[title_id] = entry
            return data
        return None

    def detailContent(self, ids):
        slug = _clean(ids[0] if ids else "")
        if not slug:
            return {"list": []}
        vtype = "movie" if slug.lower().startswith("movie") else "tv"
        # 元数据与会话令牌互不依赖，并发拿省一轮网络往返；match 依赖两者结果。
        try:
            from concurrent.futures import ThreadPoolExecutor
            with ThreadPoolExecutor(max_workers=2) as pool:
                f_detail = pool.submit(self._title_detail, slug, vtype)
                f_token = pool.submit(self._play_session, slug, vtype)
                detail = f_detail.result()
                token = f_token.result()
        except Exception:
            detail = self._title_detail(slug, vtype)
            token = self._play_session(slug, vtype)
        if not detail:
            return {"list": []}

        title = _lang(detail.get("title")) or _clean(detail.get("originalTitle")) or slug
        genres = [_lang(g) for g in (detail.get("genres") or [])]
        cast = [p if isinstance(p, str) else _lang(p) for p in (detail.get("cast") or [])]
        director = detail.get("director") or []
        director = ", ".join(p if isinstance(p, str) else _lang(p) for p in director)
        overview = _lang(detail.get("overview"))
        year = str(detail.get("year") or (detail.get("releaseDate") or "")[:4])
        badge = _lang(detail.get("latestUpdateLabel")) or (
            "更新至%s集" % detail.get("currentEpisode") if detail.get("currentEpisode") else "")

        # 元数据里的集数（官方线用）：seasons[].episodes[]
        meta_eps = []
        for s in detail.get("seasons") or []:
            for ep in s.get("episodes") or []:
                idx = ep.get("episodeNumber")
                if not idx:
                    continue
                meta_eps.append({
                    "index": int(idx),
                    "name": _lang(ep.get("name")) or ("第%s集" % idx),
                    "epKey": _clean(ep.get("epKey")),
                })
        if not meta_eps:
            n = int(detail.get("episodeCount") or 0)
            meta_eps = [{"index": i, "name": "第%s集" % i, "epKey": ""}
                        for i in range(1, n + 1)]

        # 线路与每线集数：从 play/match 拿（token 已在上面并发取到）
        match = self._play_match(slug, vtype, detail, token) if token else None
        line_defs = []
        work_id, work_proof = "", ""
        if match:
            work_id = _clean(match.get("workId"))
            work_proof = _clean(match.get("workProof"))
            season_no = 1
            seasons_out = match.get("seasons") or []
            if seasons_out:
                season_no = int(seasons_out[0].get("season") or 1)
                for s in seasons_out:
                    for ln in s.get("lines") or []:
                        line_defs.append((ln, season_no, s.get("workId") or work_id))
        if not line_defs:
            # 兜底：官方 7 档默认线（站点 playResolve 对未知 lineId 仍返回官方链）
            for lid, lname in [("official:s", "4K极速"), ("official:b", "蓝光专线"),
                               ("official:c", "云端专线"), ("official:r", "臻彩专线"),
                               ("official:c4k", "4K HEVC"), ("official:z", "备用专线"),
                               ("official:v", "4K超清")]:
                line_defs.append(({"id": lid, "label": {"hans": lname}}, 1, work_id))

        play_from, play_url = [], []
        for ln, season_no, line_work_id in line_defs:
            lid = _clean(ln.get("id")) if isinstance(ln, dict) else ""
            if not lid:
                continue
            lname = _lang(ln.get("label")) if isinstance(ln, dict) else ""
            tier = _clean(ln.get("tier")) if isinstance(ln, dict) else ""
            # 线路展示名：官方线加前缀，其余按 label；过滤 rateLimited 但保留 normal
            prefix = "官方·" if tier == "official" or lid.startswith("official:") else ""
            label = _safe_name(prefix + (lname or lid))
            # 每线集数：优先 line.episodeList（自定义集数的采集线），否则元数据集数
            ep_list = (ln.get("episodeList") if isinstance(ln, dict) else None) or []
            if ep_list:
                eps = []
                for e in ep_list:
                    idx = e.get("index")
                    if idx is None:
                        continue
                    idx = int(idx) + 1 if int(idx) < 1000 else int(idx)  # 采集线多为 0 基
                    eps.append({"index": idx, "name": _lang(e.get("name")) or ("第%s集" % idx),
                                "epKey": _clean(e.get("epKey"))})
                if not eps:
                    eps = meta_eps
            else:
                eps = meta_eps
            urls = []
            for e in eps:
                tok = _encode_token([slug, vtype, lid, season_no, e["index"],
                                     e.get("epKey", ""), line_work_id, work_proof])
                urls.append(_safe_name(e["name"]) + "$" + tok)
            if urls:
                play_from.append(label)
                play_url.append("#".join(urls))

        vod = {
            "vod_id": slug,
            "vod_name": _safe_name(title),
            "vod_pic": _abs_pic(detail.get("posterUrl") or detail.get("backdropUrl"), self.site),
            "vod_remarks": _safe_name(badge),
            "vod_year": year,
            "vod_area": _safe_name(_lang(detail.get("region"))),
            "vod_lang": "国语",
            "vod_director": _safe_name(director),
            "vod_actor": _safe_name(", ".join([x for x in cast if x])),
            "vod_content": _safe_name(overview),
            "vod_class": _safe_name(" / ".join([g for g in genres if g])),
            "vod_play_from": "$$$".join(play_from),
            "vod_play_url": "$$$".join(play_url),
        }
        return {"list": [vod]}

    # -------------------------------------------------------------- 播放
    def playerContent(self, flag, id, vipFlags=None):
        try:
            parts = _decode_token(str(id))
            slug, vtype, line_id, season, episode, ep_key, work_id, work_proof = (
                _clean(parts[0]), _clean(parts[1]), _clean(parts[2]), int(parts[3]),
                int(parts[4]), _clean(parts[5]), _clean(parts[6]),
                _clean(parts[7]) if len(parts) > 7 else "",
            )
        except Exception:
            slug, vtype, line_id, season, episode, ep_key, work_id, work_proof = (
                _clean(id), "tv", "official:s", 1, 1, "", "", ""
            )
        if not slug:
            return {"parse": 0, "url": "", "msg": "播放参数无效", "code": 1}

        def _resolve(force_token=False):
            token = self._play_session(slug, vtype, force=force_token)
            if not token:
                return None
            params = {"titleId": slug, "type": vtype, "lineId": line_id,
                      "season": season, "episode": episode}
            if ep_key:
                params["epKey"] = ep_key
            if work_id:
                params["workId"] = work_id
            extra = {"X-Play-Token": token, "X-Velvet-Device-Id": self._device}
            if work_proof:
                extra["X-Work-Proof"] = work_proof
            data = self._json("/api/play/resolve", params=params, extra=extra)
            return data

        data = _resolve()
        url = _clean((data or {}).get("data", {}).get("url")) if isinstance(data, dict) else ""
        if not url and isinstance(data, dict):
            url = _clean(data.get("url"))
        if not url:
            # token 失效：强刷一次再试
            data = _resolve(force_token=True)
            if isinstance(data, dict):
                url = _clean((data.get("data") or {}).get("url") or data.get("url"))
        if url:
            return {
                "parse": 0,
                "url": url,
                "header": {"User-Agent": UA, "Referer": self.site + "/"},
                "code": 0,
            }
        reason = _clean((data or {}).get("error") or (data or {}).get("msg")) if isinstance(data, dict) else ""
        return {
            "parse": 0, "url": "",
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
