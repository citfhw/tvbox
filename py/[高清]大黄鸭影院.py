# -*- coding: utf-8 -*-
# 大黄鸭影院 Py 源 | 逆向自 大黄鸭影院.apk v0.41.11 (com.meoo.app.a86458c3d834)
# APP 由 meoo 低代码平台(Expo/RN, Hermes bundle)生成；数据后端是 Supabase(PostgREST)
# 接口: https://zwysjt286ehdp3vc.database.meoo.xyz/rest/v1  + anon key(静态逆向 bundle)
# 数据表: video_categories(分类) / videos(影片) / video_sources(播放源)
# 参考: GitHub zc1230/tvbox-py、xiyunCREEKCLOUD/xiyun 同名脚本(2026-12-19 实测后端可用)
# 说明: 继承 base.spider.Spider(带离线兜底) + 模块级入口；依赖 requests(壳内常见，缺失自动降 urllib)。
import sys
import re
import json
import time

# ---- requests 导入兜底：壳里通常自带；离线测试可缺 ----
try:
    import requests
    from requests.adapters import HTTPAdapter
    try:
        from requests.packages.urllib3.util.retry import Retry
    except Exception:
        from urllib3.util.retry import Retry
    _HAS_REQUESTS = True
except Exception:
    _HAS_REQUESTS = False

try:
    sys.path.append('..')
    from base.spider import Spider as BaseSpider
except Exception:
    class BaseSpider(object):
        def init(self, extend=""):
            pass

        def isVideoFormat(self, url):
            return bool(re.search(r'\.(m3u8|mp4|flv|ts)(?:[?#]|$)', str(url), re.I))

        def manualVideoCheck(self):
            return False


class Spider(BaseSpider):
    API = "https://zwysjt286ehdp3vc.database.meoo.xyz/rest/v1"
    APIKEY = ("eyJ0eXAiOiJKV1QiLCJhbGciOiJIUzI1NiJ9."
              "eyJpc3MiOiJzdXBhYmFzZSIsInJvbGUiOiJhbm9uIiwiaWF0IjoxNzk1NDI5MTM0LCJleHAiOjEzMzA2MDY5MTM0fQ."
              "WWD42VQj9Y9t-Ruh53XCwlhjKPEqXtINJZyFlhNu2bo")
    UA = ("Mozilla/5.0 (Linux; Android 10; Mobile) AppleWebKit/537.36 "
          "(KHTML, like Gecko) Chrome/118.0.0.0 Mobile Safari/537.36")
    PAGE_SIZE = 60

    def getName(self):
        return "大黄鸭影院"

    def init(self, extend=""):
        try:
            super().init(extend)
        except Exception:
            pass
        self.headers = {
            "apikey": self.APIKEY,
            "Authorization": "Bearer " + self.APIKEY,
            "Accept": "application/json",
            "User-Agent": self.UA,
        }
        self._cats = None
        self._total_cache = {}
        if _HAS_REQUESTS:
            self.sess = requests.Session()
            try:
                retry = Retry(total=2, backoff_factor=0.6,
                              status_forcelist=[500, 502, 503, 504])
                self.sess.mount("https://", HTTPAdapter(max_retries=retry))
            except Exception:
                pass

    # ---------- 通用请求 ----------
    def fetch(self, url, params=None, headers=None, timeout=15):
        h = dict(self.headers)
        if headers:
            h.update(headers)
        if _HAS_REQUESTS:
            try:
                return self.sess.get(url, params=params, headers=h,
                                     timeout=timeout, verify=False)
            except Exception:
                return None
        # urllib 兜底
        import urllib.request
        import ssl
        try:
            full = url + ("?" + self._urlencode(params) if params else "")
            req = urllib.request.Request(full, headers=h)
            ctx = ssl._create_unverified_context()
            resp = urllib.request.urlopen(req, timeout=timeout, context=ctx)
            data = resp.read()
            # 保留响应头（尤其 content-range，供 count=exact 分页用），键名小写化对齐 requests
            hdrs = {k.lower(): v for k, v in (resp.headers.items() if hasattr(resp, "headers") else [])}
            return _FakeResp(data, hdrs)
        except Exception:
            return None

    @staticmethod
    def _urlencode(params):
        import urllib.parse
        return urllib.parse.urlencode(params)

    def _api(self, table, params=None):
        """查询 PostgREST 表，返回 JSON 列表。"""
        res = self.fetch("%s/%s" % (self.API, table), params=params)
        if res is not None and getattr(res, "ok", False):
            try:
                body = res.text if hasattr(res, "text") else res.content
                j = json.loads(body)
                return j if isinstance(j, list) else []
            except Exception:
                return []
        return []

    def _total(self, table, params=None):
        """Prefer: count=exact 从 content-range 取精确总数（带缓存）。"""
        key = table + "|" + json.dumps(params or {}, sort_keys=True, ensure_ascii=False)
        if key in self._total_cache:
            return self._total_cache[key]
        res = self.fetch("%s/%s" % (self.API, table), params=params,
                         headers={"Prefer": "count=exact"})
        total = 0
        if res is not None and getattr(res, "headers", None):
            cr = res.headers.get("content-range", "")
            if "/" in cr:
                try:
                    total = int(cr.split("/")[-1])
                except Exception:
                    total = 0
        self._total_cache[key] = total
        return total

    # ---------- 分类 ----------
    def _load_cats(self):
        if self._cats is not None:
            return self._cats
        rows = self._api("video_categories", {
            "select": "kind,name,parent_name,sort_order",
            "order": "sort_order.asc", "limit": 500})
        tops, subs = [], {}
        for r in rows or []:
            if r.get("kind") == "top" and r.get("name") and r["name"] not in tops:
                tops.append(r["name"])
            elif r.get("kind") == "sub" and r.get("name") and r.get("parent_name"):
                subs.setdefault(r["parent_name"], []).append(r["name"])
        # 数据库为空时的兜底分类
        if not tops:
            tops = ["电影", "电视剧", "综艺", "动漫", "短剧", "体育"]
        self._cats = {"tops": tops, "subs": subs}
        return self._cats

    def homeContent(self, filter=False):
        cats = self._load_cats()
        cate_list = [{"type_name": name, "type_id": name} for name in cats["tops"]]
        filters = {}
        for top, subs in cats["subs"].items():
            if subs:
                filters[top] = [{"key": "sub", "name": "类型",
                                 "value": [{"v": s, "n": s} for s in subs]}]
        return {"class": cate_list, "filters": filters}

    def homeVideoContent(self):
        rows = self._api("videos", {
            "select": "id,title,pic,remarks,top_type,sub_type,year",
            "order": "updated_at.desc", "limit": 24})
        return {"list": self._to_videos(rows or [])}

    # ---------- 字段映射 ----------
    def _to_videos(self, rows):
        out = []
        for r in rows:
            vid = r.get("id")
            if not vid:
                continue
            out.append({
                "vod_id": vid,
                "vod_name": r.get("title") or "",
                "vod_pic": r.get("pic") or "",
                "vod_remarks": r.get("remarks") or r.get("sub_type") or str(r.get("year") or ""),
                "style": {"type": "rect", "ratio": 0.75},
            })
        return out

    # ---------- 分类列表 ----------
    def categoryContent(self, tid, pg, filter=False, extend=None):
        try:
            pg = max(1, int(pg))
        except Exception:
            pg = 1
        size = self.PAGE_SIZE
        params = {
            "select": "id,title,pic,remarks,top_type,sub_type,year",
            "order": "updated_at.desc", "limit": size, "offset": (pg - 1) * size,
        }
        if tid:
            params["top_type"] = "eq." + str(tid)
        if isinstance(extend, dict):
            sub = (extend.get("sub") or "").strip()
            if sub:
                params["sub_type"] = "eq." + sub
        rows = self._api("videos", params)
        total_params = {k: params[k] for k in ("top_type", "sub_type") if k in params}
        total = self._total("videos", total_params)
        pagecount = max(1, (total + size - 1) // size)
        return {"list": self._to_videos(rows or []), "page": pg,
                "pagecount": pagecount, "limit": size, "total": total}

    # ---------- 搜索 ----------
    def searchContent(self, key, quick=False, pg="1"):
        try:
            pg = max(1, int(pg))
        except Exception:
            pg = 1
        size = self.PAGE_SIZE
        kw = re.sub(r"[,*()\\]", " ", str(key or "")).strip()
        if not kw:
            return {"list": [], "page": pg, "pagecount": 0, "limit": size, "total": 0}
        cond = "(title.ilike.*%s*,normalized_title.ilike.*%s*)" % (kw, kw)
        params = {
            "select": "id,title,pic,remarks,top_type,sub_type,year",
            "or": cond, "order": "updated_at.desc",
            "limit": size, "offset": (pg - 1) * size,
        }
        rows = self._api("videos", params)
        total = self._total("videos", {"or": cond})
        lst = self._to_videos(rows or [])
        for v in lst:
            if not v.get("vod_remarks"):
                v["vod_remarks"] = "搜索"
        return {"list": lst, "page": pg,
                "pagecount": max(1, (total + size - 1) // size),
                "limit": size, "total": total}

    # ---------- 详情 ----------
    def detailContent(self, ids):
        vid = ids[0] if ids else ""
        if not vid:
            return {"list": [{"vod_name": "视频ID为空"}]}
        vids = self._api("videos", {"select": "*", "id": "eq." + str(vid), "limit": 1})
        if not vids:
            return {"list": [{"vod_id": vid, "vod_name": "未找到该视频"}]}
        v = vids[0]
        srcs = self._api("video_sources", {
            "select": "site_name,play_from", "video_id": "eq." + str(vid)}) or []
        play_from_list, play_url_list = [], []
        for src in srcs:
            site = src.get("site_name") or "资源"
            for line in (src.get("play_from") or []):
                frm = line.get("from") or "default"
                eps = line.get("episodes") or []
                segs = []
                for e in eps:
                    u, n = e.get("url") or "", e.get("name") or "播放"
                    if u:
                        segs.append("%s$%s" % (n.replace("$", "＄").replace("#", "＃"), u))
                if segs:
                    play_from_list.append("%s-%s" % (site, frm))
                    play_url_list.append("#".join(segs))
        return {"list": [{
            "vod_id": vid,
            "vod_name": v.get("title") or "",
            "vod_pic": v.get("pic") or "",
            "type_name": v.get("top_type") or v.get("type_name") or "",
            "year": str(v.get("year") or ""),
            "vod_remarks": v.get("remarks") or v.get("sub_type") or "",
            "vod_content": v.get("vod_content") or v.get("blurb") or "",
            "vod_director": v.get("director") or "",
            "vod_actor": v.get("actor") or "",
            "vod_play_from": "$$$".join(play_from_list),
            "vod_play_url": "$$$".join(play_url_list),
        }]}

    # ---------- 播放 ----------
    def playerContent(self, flag, id, vipFlags=None):
        url = id.split("$")[-1] if "$" in id else str(id or "")
        if not url.startswith("http"):
            return {"parse": 0, "url": "", "header": self.headers}
        # 直链 m3u8/mp4/flv
        if re.search(r"\.(m3u8|mp4|flv)(?:[?#]|$)", url, re.I):
            return {"parse": 0, "url": url, "header": self.headers}
        # 播放页：尝试从 HTML 抽 m3u8
        res = self.fetch(url, headers={"Referer": url})
        if res is not None and getattr(res, "ok", False):
            try:
                html = res.text if hasattr(res, "text") else res.content.decode("utf-8", "ignore")
            except Exception:
                html = ""
            m = re.search(r"(https?://[^\s\"']+\.m3u8[^\s\"']*)", html)
            if m:
                return {"parse": 0, "url": m.group(1).replace("\\/", "/"),
                        "header": self.headers}
            m = re.search(r"(?:var\s+)?(?:playUrl|videoUrl|m3u8)\s*[:=]\s*[\"']([^\"']+)[\"']", html)
            if m:
                return {"parse": 0, "url": m.group(1), "header": self.headers}
        # 抽不到交壳嗅探
        return {"parse": 1, "url": url, "header": self.headers}

    def localProxy(self, param):
        return [404, "text/plain", "Not Found"]

    def liveContent(self, url=""):
        return {"list": []}

    def isVideoFormat(self, url):
        try:
            return super().isVideoFormat(url)
        except Exception:
            return bool(re.search(r"\.(m3u8|mp4|flv|ts)(?:[?#]|$)", str(url), re.I))

    def manualVideoCheck(self):
        try:
            return super().manualVideoCheck()
        except Exception:
            return False

    def destroy(self):
        try:
            self.sess.close()
        except Exception:
            pass


class _FakeResp(object):
    """urllib 兜底用的极简 Response 兼容层。"""
    def __init__(self, data, headers=None):
        self.content = data
        self.ok = True
        self.status = 200
        self.headers = headers or {}

    @property
    def text(self):
        return self.content.decode("utf-8", "ignore")


# ---------------- 模块级入口（Chaquopy 以模块函数导出）----------------
_SP = None


def _spider():
    global _SP
    if _SP is None:
        _SP = Spider()
    return _SP


def init(s):
    global _SP
    _SP = s
    try:
        s.init()
    except Exception:
        pass


def getName(s):
    return "大黄鸭影院"


def getDependence(s):
    return ""


def homeContent(s, filter=False):
    return s.homeContent(filter)


def homeVideoContent(s):
    return s.homeVideoContent()


def categoryContent(s, tid, pg, filter=False, extend=None):
    return s.categoryContent(tid, pg, filter, extend)


def detailContent(s, ids):
    return s.detailContent(ids)


def searchContent(s, key, quick=False, pg="1"):
    return s.searchContent(key, quick, pg)


def playerContent(s, flag, id, vipFlags=None):
    return s.playerContent(flag, id, vipFlags)


def localProxy(s, param):
    return s.localProxy(param)


def destroy(s):
    try:
        s.destroy()
    except Exception:
        pass
