#!/usr/bin/env python3
import time
# -*- coding: utf-8 -*-
"""
bttwo.life（两个BT影视）TVBox 蜘蛛
站点：https://www.bttwo.life
结构：服务端渲染；列表走 /filter?classify=N&areas=&types=&years=&tags=&sort_by=&order=&page=；
     详情播放合一 /play/{code}，每集独立 URL；真实 m3u8 藏于 JS 取流接口，静态 HTML 拿不到，
     playerContent 做多路尝试，拿不到则返回播放页由上层嗅探/解析。
作者：海豚🐬
"""

import sys
import re
import json
import base64

# 2026-12-05 实测: /api/play|video|episode|url 四个取流模板全 404, 串行试探白耗 ~3.4s。
_BT_DEAD_APIS = True

# 2026-12-14: wasm 播放签名已在 GitHub 两份独立实现中被破解(chess99/tvbox-agent、
# AoAoAoLion/yingxia-selfhost Bttwoo.js), 纯 Python 可复现 → parse=0 直出 m3u8,
# 不再交壳跑 WebView wasm(那正是"视频加载慢"的真正来源)。实测 0.23s 拿到 quality_urls。
_BT_SIGN_KEY = b"nbmovie2024secretkey"
_BT_SIGN_ON = True        # 站点改签名算法后置 False 回退 parse=1 交壳

# 2026-12-05 优化: 详情与首集播放是同一个 /play/{code} 页面, 原本 detailContent GET 一次、
# playerContent 又 GET 一次(实测 ~2.5s)。详情 GET 后按 URL 缓存, 首集取流命中即省一次请求。
_BT_PAGE_CACHE = {}          # url -> (ts, html)
_BT_PAGE_TTL = 60.0
import html as _html

try:
    import requests as _requests
except Exception:
    _requests = None

# 壳按 `base.spider.Spider` 注入 self.net / self.local / self.getProxyUrl
# 缺了这层继承，上面三样全部拿不到，本地代理与持久化会静默失效。
sys.path.append('..')
try:
    from base.spider import Spider as _BaseSpider
except Exception:
    class _BaseSpider(object):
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
    from _playcache import PlayCache, SeqPrefetch
except Exception:
    PlayCache = SeqPrefetch = None



class Spider(_BaseSpider):
    def __init__(self):
        self.site = "https://www.bttwo.life"
        self.name = "两个BT影视"
        self.header = {
            "User-Agent": "Mozilla/5.0 (Linux; Android 13; SM-S9080) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Mobile Safari/537.36",
            "Referer": self.site + "/",
            "Accept-Language": "zh-CN,zh;q=0.9",
            "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
        }
        self.s = self.session = self.sess = _requests.Session() if _requests else None
        self._bt_sign_ok = bool(_BT_SIGN_ON)
        self._extend = {}

    # ---------------- 框架契约 ----------------
    def getDependence(self):
        return []

    def manualVideoCheck(self):
        return False

    def isVideoFormat(self, url):
        if not url:
            return False
        u = str(url).lower()
        return u.endswith((".m3u8", ".mp4", ".flv", ".mkv", ".ts", ".avi")) or "m3u8" in u

    def destroy(self):
        pass

    def action(self, action):
        return {}

    def init(self, extend=""):
        # 播放结果缓存 + 集序链预取(秒切); _playcache 缺失时自动降级为原行为
        self._pc = PlayCache(ttl=300, maxsize=120) if PlayCache else None
        self._seq = SeqPrefetch(self._pc, max_inflight=2) if (SeqPrefetch and self._pc) else None
        self._extend = {}
        if isinstance(extend, dict):
            self._extend = extend
        elif isinstance(extend, str) and extend.strip():
            try:
                e = json.loads(extend)
                if isinstance(e, dict):
                    self._extend = e
            except Exception:
                pass

    # ---------------- 基础工具 ----------------
    def _get(self, url, referer=None):
        h = dict(self.header)
        if referer:
            h["Referer"] = referer
        if self.s is not None:
            try:
                r = self.s.get(url, headers=h, timeout=12, allow_redirects=True)
                if r.status_code < 400:
                    return r.text
            except Exception:
                pass
        try:
            import urllib.request
            req = urllib.request.Request(url, headers=h)
            with urllib.request.urlopen(req, timeout=12) as resp:
                return resp.read().decode("utf-8", "ignore")
        except Exception:
            return ""

    def _u(self, u):
        if not u:
            return u
        u = u.strip().replace("&amp;", "&")
        if u.startswith("//"):
            return "https:" + u
        if u.startswith("http"):
            return u
        if u.startswith("/"):
            m = re.match(r"(https?://[^/]+)", self.site)
            return (m.group(1) if m else self.site) + u
        return self.site.rstrip("/") + "/" + u.lstrip("/")

    def _un(self, s):
        return _html.unescape(s) if s else ""

    # ---------------- 分类与筛选 ----------------
    # classify: 1=电影 2=电视剧 3=动漫 4=综艺
    _CLASSIFY = [
        ("1", "电影"),
        ("2", "电视剧"),
        ("3", "动漫"),
        ("4", "综艺"),
    ]

    def _filters(self):
        # 二级分类：地区 / 类型 / 年份 / 标签 / 排序
        areas = [
            ("", "全部地区"), ("7", "中国"), ("5", "美国"), ("12", "韩国"),
            ("11", "日本"), ("6", "法国"),
        ]
        types = [
            ("", "全部类型"), ("1", "剧情"), ("5", "喜剧"), ("10", "动作"),
            ("14", "科幻"), ("2", "悬疑"), ("3", "恐怖"),
        ]
        years = [
            ("", "全部年份"), ("1", "2026"), ("3", "2025"), ("4", "2024"),
        ]
        tags = [
            ("", "全部标签"), ("1", "4K"), ("37", "HD"), ("36", "院线"), ("38", "TC"),
        ]
        sorts = [
            ("update_time", "最新上映"), ("hits", "最受欢迎"), ("score", "评分最高"),
        ]
        flt = []
        for key, name, opts in (
            ("areas", "地区", areas),
            ("types", "类型", types),
            ("years", "年份", years),
            ("tags", "标签", tags),
            ("sort_by", "排序", sorts),
        ):
            flt.append({
                "key": key,
                "name": name,
                "value": [{"n": n, "v": v} for v, n in opts],
            })
        return flt

    def homeContent(self, filter=None):
        cats = [{"type_id": cid, "type_name": cname} for cid, cname in self._CLASSIFY]
        filters = {}
        flt = self._filters()
        for cid, _ in self._CLASSIFY:
            filters[cid] = flt
        # 首页推荐：取电影分类第一页一部分
        vod_list = []
        try:
            html = self._get(self.site + "/filter?classify=1")
            vod_list = self._items(html)[:24]
        except Exception:
            pass
        return {"class": cats, "filters": filters, "list": vod_list}

    def homeVideoContent(self):
        try:
            html = self._get(self.site + "/filter?classify=1")
            return {"list": self._items(html)[:24]}
        except Exception:
            return {"list": []}

    # ---------------- 列表解析 ----------------
    def _items(self, html, base=None):
        """解析 /filter 列表卡片：a[href=/play/xxx] + img + 标题。"""
        out = []
        seen = set()
        if not html:
            return out
        # 卡片：<a href="/play/xxxx">...<img src=...>...标题...</a>
        for m in re.finditer(
            r'<a[^>]+href="(/play/[A-Za-z0-9]+)"[^>]*>([\s\S]{20,2000}?)</a>',
            html,
        ):
            href, block = m.group(1), m.group(2)
            if href in seen:
                continue
            seen.add(href)
            # 海报：优先 data-src（懒加载真实地址），src 可能是占位图
            im = re.search(r'<img[^>]+?data-src="([^"]+)"', block)
            if not im:
                im = re.search(r'<img[^>]+?data-original="([^"]+)"', block)
            if not im:
                im = re.search(r'<img[^>]+?src="((?!/static/images/placeholder)[^"]+)"', block)
            pic = self._u(im.group(1)) if im else ""
            if "placeholder" in pic.lower():
                pic = ""
            # 标题：优先 h3 标签（卡片无 title 属性，h3 才是真实片名）
            hm = re.search(r"<h3[^>]*>([^<]{2,60})</h3>", block)
            if hm:
                name = self._un(hm.group(1)).strip()
            else:
                tm = re.search(r'title="([^"]{2,60})"', block)
                if tm:
                    name = tm.group(1)
                else:
                    txt = re.sub(r"<[^>]+>", "|", block)
                    parts = [p.strip() for p in txt.split("|") if p.strip()]
                    name = ""
                    for p in parts:
                        p = self._un(p)
                        # 排除纯标签词（4k/HD/VIP/TC/院线等）和集数信息
                        if p.lower() in ("4k", "hd", "tc", "vip", "院线"):
                            continue
                        if 2 <= len(p) <= 40 and not re.match(r"^[\d.\s分集全更新至]+$", p):
                            name = p
                            break
            # 备注：先去掉 img 标签（防 app=2001 这类 URL 误匹配），再从文本找集数/年份
            block_noimg = re.sub(r"<img[^>]*>", "", block)
            rm = re.search(r"(更新至\d+集|全\d+集)", block_noimg)
            remark = rm.group(1) if rm else ""
            if not remark:
                ym = re.search(r"<[^>]*>(20\d{2}|19\d{2})<", block_noimg)
                remark = ym.group(1) if ym else ""
            out.append({
                "vod_id": href,  # 详情即 /play/{code}
                "vod_name": self._un(name).strip(),
                "vod_pic": pic,
                "vod_remarks": remark,
            })
        return out

    def _cat_url(self, tid, pg, extend=None):
        """拼 /filter 列表 URL。tid 为 classify id；extend 含 areas/types/years/tags/sort_by。"""
        try:
            pg = int(pg)
        except Exception:
            pg = 1
        if pg < 1:
            pg = 1
        q = {"classify": str(tid), "page": str(pg), "order": "desc"}
        ext = extend or {}
        for k in ("areas", "types", "years", "tags"):
            v = str(ext.get(k, "") or "").strip()
            if v:
                q[k] = v
        sb = str(ext.get("sort_by", "") or "").strip()
        q["sort_by"] = sb if sb else "update_time"
        from urllib.parse import urlencode
        return self.site + "/filter?" + urlencode(q)

    def categoryContent(self, tid, pg=1, filter=None, extend=None):
        try:
            pg = int(pg)
        except Exception:
            pg = 1
        ext = {}
        if isinstance(extend, dict):
            ext = extend
        elif isinstance(filter, dict):
            ext = filter
        url = self._cat_url(tid, pg, ext)
        html = self._get(url)
        if not html:
            return {"list": [], "page": pg, "pagecount": 1, "limit": 24, "total": 0}
        vod_list = self._items(html)
        pagecount = pg
        # 从“共 X 页”或末页链接推断
        m = re.search(r"共\s*(\d+)\s*页", html)
        if m:
            pagecount = int(m.group(1))
        else:
            pages = re.findall(r"[?&]page=(\d+)", html)
            if pages:
                pagecount = max(pagecount, max(int(p) for p in pages))
        # 有下一页链接则至少 pg+1
        if re.search(r"[?&]page=%d\b" % (pg + 1), html):
            pagecount = max(pagecount, pg + 1)
        return {
            "list": vod_list,
            "page": pg,
            "pagecount": pagecount,
            "limit": 24,
            "total": pagecount * 24,
        }

    # ---------------- 详情 ----------------
    def detailContent(self, ids):
        vid = ids[0] if isinstance(ids, (list, tuple)) and ids else ids
        vid = str(vid or "").strip()
        url = self._u(vid)
        html = self._get(url)
        if not html:
            return {"list": []}
        # 缓存详情页 HTML 供首集 playerContent 复用(同一 /play/{code}, 省一次 2.5s GET)
        try:
            import time as _t
            _BT_PAGE_CACHE[url] = (_t.time(), html)
            if len(_BT_PAGE_CACHE) > 40:
                for _k in sorted(_BT_PAGE_CACHE, key=lambda x: _BT_PAGE_CACHE[x][0])[:20]:
                    _BT_PAGE_CACHE.pop(_k, None)
        except Exception:
            pass
        # 标题：<title>xxx - 第N集 -两个BT影视</title> 或 h1
        title = ""
        tm = re.search(r"<title[^>]*>([^<]+)</title>", html)
        if tm:
            title = self._un(tm.group(1)).strip()
            title = re.sub(r"\s*-\s*第\d+集.*$", "", title)
            title = re.sub(r"\s*-\s*两个BT影视\s*$", "", title)
        if not title:
            h1 = re.search(r"<h1[^>]*>(.*?)</h1>", html, re.S)
            if h1:
                title = self._un(re.sub(r"<[^>]+>", "", h1.group(1))).strip()
        # 海报：多路尝试（og:image / data-poster / 详情区 img）
        pic = ""
        for pat in (
            r'property="og:image"\s+content="([^"]+)"',
            r'data-poster="([^"]+)"',
            r'<img[^>]+src="([^"]+)"[^>]*class="[^"]*(?:poster|thumb|cover)[^"]*"',
            r'class="[^"]*(?:poster|thumb|cover)[^"]*"[^>]*>[\s\S]{0,500}?<img[^>]+src="([^"]+)"',
        ):
            im = re.search(pat, html, re.I)
            if im:
                pic = self._u(im.group(1))
                if pic and "placeholder" not in pic.lower() and "loading" not in pic.lower():
                    break
        else:
            pic = ""
        # 简介：meta description / og:description
        desc = ""
        dm = re.search(r'property="og:description"\s+content="([^"]+)"', html)
        if not dm:
            dm = re.search(r'name="description"\s+content="([^"]+)"', html)
        if dm:
            desc = self._un(dm.group(1)).strip()
        # 选集：Alpine.js 组件写法，a 标签内嵌复杂属性，直接从 data-episode 属性提取
        # （旧写法按 </a> 配对，在此站匹配数为 0）
        # 2026-12-14: 提取全站 userlink 与每集 play_id(dataid), 编进选集 token,
        # 供 playerContent 直接 HMAC 签名出直链(免 WebView wasm)。取不到则退回纯 URL。
        userlink = ""
        um = re.search(r"userlink:'([^']*)'", html)
        if um:
            userlink = um.group(1)
        def _ep_token(code, play_id):
            # code = ch4x2tn2v, play_id = 43503; 用 | 拼, playerContent 侧按段解析
            base = self._u("/play/" + code)
            if self._bt_sign_ok and code and play_id and userlink:
                return base + "|" + str(play_id) + "|" + userlink
            return base
        eps = []
        seen = set()
        cur_code = re.search(r"/play/([A-Za-z0-9]+)", url)
        cur_code = cur_code.group(1) if cur_code else ""
        cur_pid = ""
        cm0 = re.search(r"dataid=\"(\d+)\"", html)
        if cm0:
            cur_pid = cm0.group(1)
        for m in re.finditer(r'<a[^>]*?href="(/play/[A-Za-z0-9]+)"[^>]*?data-episode="(\d+)"[^>]*?dataid="(\d+)"', html):
            href, num, pid = m.group(1), int(m.group(2)), m.group(3)
            code = href.split("/")[-1]
            if code in seen or code == cur_code:
                continue
            seen.add(code)
            eps.append((num, "第%d集$%s" % (num, _ep_token(code, pid))))
        # 当前页本身作为第1个（从标题取集数）
        cm = re.search(r"第(\d+)集", self._un(tm.group(1)) if tm else "")
        cur_num = int(cm.group(1)) if cm else 1
        eps.append((cur_num, "第%d集$%s" % (cur_num, _ep_token(cur_code, cur_pid))))
        eps.sort(key=lambda x: x[0])
        play_url = "#".join(e for _, e in eps)
        _chain = [x.split('$', 1)[1] if '$' in x else x for x in [e for _, e in eps]]
        if self._seq is not None and _chain:
            self._seq.add_chain('两个BT', _chain)
            self._seq.schedule_next(self._playerContent_raw, '两个BT', _chain[0])
        return {"list": [{
            "vod_id": vid,
            "vod_name": title,
            "vod_pic": pic,
            "vod_content": desc,
            "vod_play_from": "两个BT",
            "vod_play_url": play_url,
        }]}

    # ---------------- 搜索 ----------------
    def searchContent(self, key, quick=False, pg="1"):
        from urllib.parse import quote
        url = self.site + "/search?q=" + quote(str(key))
        html = self._get(url)
        if not html:
            return {"list": []}
        return {"list": self._items(html)}

    # ---------------- 播放 ----------------
    def _extract_m3u8(self, html, page_url):
        """多路尝试从播放页提取直链。"""
        if not html:
            return ""
        # 1) 裸 m3u8
        m = re.search(r'(https?://[^\s"\'<>\\]+\.m3u8[^\s"\'<>\\]*)', html)
        if m:
            return m.group(1)
        # 2) 常见 JS 变量
        for var in ("videoUrl", "playUrl", "source", "src", "url", "m3u8", "now"):
            m = re.search(
                r'var\s+%s\s*=\s*["\']([^"\']+\.m3u8[^"\']*)["\']' % re.escape(var), html
            )
            if m:
                return self._u(m.group(1))
        # 3) JSON 里的 m3u8
        m = re.search(r'"(https?://[^"]+\.m3u8[^"]*)"', html)
        if m:
            return m.group(1).replace("\\/", "/")
        # 4) dataid → 尝试站内取流接口（模式探测）
        # 2026-12-05 优化: 这4个模板实测全 404(wasm 签名站已废弃, 只能交壳),
        #   串行试探白耗 ~3.4s(实测 playerContent 5.95s→目标 ~2.5s)。
        #   站点级熔断: 首次探测确认全 404 后本进程内不再试; 若站点恢复可把
        #   _BT_DEAD_APIS 置 False 重新启用。
        if _BT_DEAD_APIS:
            return ""
        dataid = re.search(r'dataid="(\d+)"', html)
        code = re.search(r"/play/([A-Za-z0-9]+)", page_url or "")
        for tpl in (
            "/api/play/{code}",
            "/api/video/{dataid}",
            "/api/episode/{dataid}",
            "/api/url/{code}",
        ):
            api = self.site + tpl.format(
                code=code.group(1) if code else "",
                dataid=dataid.group(1) if dataid else "",
            )
            try:
                txt = self._get(api, referer=page_url)
                if not txt:
                    continue
                m2 = re.search(r'(https?://[^\s"\'<>\\]+\.m3u8[^\s"\'<>\\]*)', txt)
                if m2:
                    return m2.group(1)
                try:
                    j = json.loads(txt)
                    s = json.dumps(j)
                    m2 = re.search(r'(https?://[^\s"\'<>\\]+\.m3u8[^\s"\'<>\\]*)', s)
                    if m2:
                        return m2.group(1)
                except Exception:
                    pass
            except Exception:
                pass
        return ""

    # ---- 2026-12-14 HMAC 直链签名（免 WebView / parse=0） ----
    def _bt_play_key(self, userlink):
        """k = base64url( userlink XOR "nbmovie2024secretkey" )"""
        if not userlink or userlink == "0":
            return "0"
        raw = userlink.encode("utf-8")
        key = _BT_SIGN_KEY
        xored = bytes(key[i % len(key)] ^ b for i, b in enumerate(raw))
        return base64.urlsafe_b64encode(xored).decode("ascii")

    def _bt_sign_url(self, video, play_id, userlink):
        """s = HMAC-SHA256(key=video, msg=play_id:ms:video)[:32]"""
        import time as _t
        import hmac as _hmac
        import hashlib as _hl
        ms = str(int(_t.time() * 1000))
        msg = ("%s:%s:%s" % (play_id, ms, video)).encode("utf-8")
        sig = _hmac.new(video.encode("utf-8"), msg, _hl.sha256).hexdigest()[:32]
        k = self._bt_play_key(userlink)
        return ("%svideo/play?p=%s&v=%s&q=1080&s=%s&t=%s&k=%s" %
                (self.site.rstrip("/") + "/", play_id, video, sig, ms, k))

    def _bt_signed_url(self, video, play_id, userlink):
        """调 /video/play, 从 quality_urls 选最高可用(非 vip/locked)直链。失败返回 ''。"""
        import json as _json
        if not (video and play_id and userlink):
            return ""
        api = self._bt_sign_url(video, play_id, userlink)
        try:
            txt = self._get(api, referer=self.site.rstrip("/") + "/play/" + video)
            j = _json.loads(txt)
        except Exception:
            return ""
        if not isinstance(j, dict) or j.get("code") not in (200, 0):
            return ""
        qs = ((j.get("data") or {}).get("quality_urls") or [])
        usable = [q for q in qs if q.get("url") and not q.get("locked") and not q.get("isvip")]
        if not usable:
            return ""
        # 按 bitrate/height 选最高
        def _h(q):
            try:
                return int(q.get("bitrate") or q.get("height") or 0)
            except Exception:
                return 0
        usable.sort(key=_h, reverse=True)
        url = str(usable[0].get("url") or "").strip()
        if url.startswith("//"):
            url = "https:" + url
        return url if url.startswith("http") else ""

    def _playerContent_raw(self, flag, vid, vipFlags=None):
        # 契约：flag=线路名, vid=单集播放值（不是列表）。旧签名误写为 ids，易与
        # detailContent(ids) 的「ID 列表」混淆；这里保留对列表的兼容以防调用方传错。
        # 部分壳(OK影视/FongMi)会把整个选集条目 "名称$token" 直接传给 playerContent
        # (播放内核兼容性测试实测), 不剥集名前缀会解析失败; 仅当 "$" 前是纯集名时才剥,
        # 防止误伤 token 内部合法含 $ 的 URL(前缀含 /:?&= 等 URL 特征则不剥)。
        _ep_raw = str(vid or '')
        if '$' in _ep_raw:
            _ep_h, _ep_t = _ep_raw.rsplit('$', 1)
            if _ep_h and len(_ep_h) <= 40 and not any(_c in _ep_h for _c in '/:?&='):
                vid = _ep_t
        url = vid[0] if isinstance(vid, (list, tuple)) and vid else vid
        url = str(url or "").strip()
        if not url:
            return {"parse": 0, "url": "", "header": dict(self.header)}
        # 2026-12-14: 选集 token = "base|play_id|userlink", 直接 HMAC 签名出直链,
        # 免 WebView wasm(加载慢的根源)。失败裁回 base 继续走旧嗅探路径兜底。
        if self._bt_sign_ok and url.count("|") == 2:
            _parts = url.split("|")
            _base, _pid, _ul = _parts[0].strip(), _parts[1].strip(), _parts[2].strip()
            _video = _base.rstrip("/").split("/play/")[-1] if "/play/" in _base else ""
            _direct = ""
            try:
                _direct = self._bt_signed_url(_video, _pid, _ul)
            except Exception:
                _direct = ""
            if _direct:
                return {"parse": 0, "url": _direct, "header": dict(self.header)}
            url = _base   # 签名失败, 回退
        if not url.startswith("http"):
            url = self._u(url)
        u = url.lower()
        if u.endswith((".m3u8", ".mp4", ".flv", ".mkv", ".ts", ".avi")) or "m3u8" in u:
            return {"parse": 0, "url": url, "header": dict(self.header)}
        # 命中详情页缓存(同一 /play/{code}): 省掉第二次 GET(~2.5s)
        html = None
        try:
            import time as _t
            _e = _BT_PAGE_CACHE.get(url)
            if _e and _t.time() - _e[0] < _BT_PAGE_TTL:
                html = _e[1]
        except Exception:
            pass
        if html is None:
            html = self._get(url, referer=self.site + "/")
        found = self._extract_m3u8(html, url)
        if found:
            if found.startswith("//"):
                found = "https:" + found
            elif not found.startswith("http"):
                found = self._u(found)
            return {"parse": 0, "url": found, "header": dict(self.header)}
        # 拿不到直链：交由上层嗅探/解析（TVBox 解析或外部播放器处理）。
        # 2026-12-03 修复：站点播放器用 wasm 签名（nbmovie2024secretkey），
        # 纯 Python 无法复现，只能交壳解析。此处原先带 Accept: text/html，
        # 壳解析接口沿用该头去取流会被 CDN 判成网页请求 → 偶发「连接超时」；
        # parse=1 时只保留 UA/Referer，让壳用自己的解析头。
        parse_header = {k: v for k, v in self.header.items() if k != 'Accept'}
        return {"parse": 1, "url": url, "header": parse_header}

    def playerContent(self, *args, **kwargs):
        # 播放结果短 TTL 缓存: 重进同一集/来回切换免重复解析(2026-10-24 存优)
        _flag = str((args[0] if args else kwargs.get('flag')) or '')
        _rid = str((args[1] if len(args) > 1 else kwargs.get('id')) or '')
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
                    self._seq.schedule_next(self._playerContent_raw, _flag, _rid)
                return _hit
        _res = self._playerContent_raw(*args, **kwargs)
        if self._pc is not None and isinstance(_res, dict) and _res.get('parse') == 0 and _res.get('url'):
            self._pc.put(_pk, _res)
            if self._seq is not None:
                self._seq.schedule_next(self._playerContent_raw, _flag, _rid)
        return _res


    def localProxy(self, param):
        u = param.get("url", "") if isinstance(param, dict) else ""
        if not u:
            return [403, "text/plain", b"", None]
        h = dict(self.header)
        if self.s is not None:
            try:
                r = self.s.get(u, headers=h, timeout=15)
                return [200, r.headers.get("Content-Type", "application/octet-stream"), r.content, None]
            except Exception:
                pass
        try:
            import urllib.request
            req = urllib.request.Request(u, headers=h)
            with urllib.request.urlopen(req, timeout=15) as resp:
                return [200, resp.headers.get("Content-Type", "application/octet-stream"), resp.read(), None]
        except Exception:
            return [403, "text/plain", b"", None]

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

import json as _lq_json
import os as _lq_os
import tempfile as _lq_tempfile
import threading as _lq_threading

# ----------------------------------------------------------------------------
# 2026-12-26 详情提速重构：详情同步路径零网络探测
# 旧版 _lq_apply → _lq_sort 在详情返回前同步并发探测 6 条线路，实测「爱奇艺」
# 线路 playerContent 单独 2.72s，把详情从原始接口 0.43s 拖到 3.22s（总时限 3.5s）。
# 现改为：① 按「磁盘持久化的实测画质缓存 + 静态线路信誉档位」立即排序，详情零等待；
# ② 只把未缓存的前 3 条高价值候选交给 daemon 线程后台探测，结果写磁盘缓存
#    （tempdir/xpg_lq_cache.json，按线路名，TTL 7 天），后续任何剧集直接命中。
# ----------------------------------------------------------------------------
_LQ_DISK_CACHE = _lq_os.path.join(_lq_tempfile.gettempdir(), 'lq_cache_821f40d5.json')
_LQ_DISK_TTL = 7 * 86400
_LQ_DISK_LOCK = _lq_threading.Lock()
_LQ_BG_MIN = 3
_LQ_BG_DL = 2.0
# 静态信誉档位（2026-12-26 多条详情实测：zijian/fym 真高码率，Ksvideo/bytedance 常假 4K）
_LQ_SRC_RANK = (
    ('zijianm3u8', 3840), ('fym3u8', 3840), ('bfzym3u8', 1920),
    ('ksvideo', 1280), ('bytedance', 1280),
)


def _lq_disk_load():
    try:
        with _LQ_DISK_LOCK:
            now = __import__("time").time()
            if _lq_os.path.exists(_LQ_DISK_CACHE):
                d = _lq_json.load(open(_LQ_DISK_CACHE, encoding='utf-8'))
                items = d.get('items') or {}
                if isinstance(items, dict):
                    return {k: v for k, v in items.items()
                            if isinstance(v, dict) and now - float(v.get('ts') or 0) < _LQ_DISK_TTL}
    except Exception:
        pass
    return {}


_LQ_DISK = _lq_disk_load()


def _lq_disk_get(name):
    return _LQ_DISK.get(str(name or ''))


def _lq_disk_put(name, info):
    try:
        with _LQ_DISK_LOCK:
            _LQ_DISK[str(name or '')] = dict(info)
            tmp = _LQ_DISK_CACHE + '.tmp'
            with open(tmp, 'w', encoding='utf-8') as f:
                _lq_json.dump({'items': _LQ_DISK}, f)
            _lq_os.replace(tmp, _LQ_DISK_CACHE)
    except Exception:
        pass


def _lq_static_tier(name):
    low = str(name or '').lower()
    for src, tier in _LQ_SRC_RANK:
        if src in low:
            return tier
    # 未知来源按名称档位兜底，无关键词取中性 1920，避免被压到末位
    return _lq_name_tier(name, True) or 1920


def _lq_static_key(name):
    """越小越靠前：实测缓存 > 静态信誉档位 > 名称原始档位（与 _lq_key 同 5 元组口径）"""
    info = _lq_disk_get(name)
    if info:
        return _lq_key(name, info.get('w', 0), info.get('bw', 0),
                       info.get('bps', 0), info.get('codec', ''), info.get('np', 0))
    tier = _lq_static_tier(name)
    try:
        ti = _LQ_TIERS.index(tier) if tier in _LQ_TIERS else 99
    except Exception:
        ti = 99
    return (0, ti, 1, 0.0, -_lq_name_tier(name, True) / 3840.0)


def _lq_bg_probe(sp, frms, urls):
    """后台探测未缓存的高价值线路，不阻塞详情返回"""
    try:
        todo = []
        for i, name in enumerate(frms):
            if _lq_disk_get(name) is not None:
                continue
            play = (urls[i].split('#')[0].split('$')[-1]).strip()
            if play:
                todo.append((i, name, play))
        todo.sort(key=lambda x: (-_lq_static_tier(x[1]), x[0]))
        todo = todo[:_LQ_BG_MIN]
        if not todo:
            return

        def work():
            dl = __import__("time").time() + _LQ_BG_DL
            for _i, name, play in todo:
                if __import__("time").time() > dl:
                    break
                try:
                    p = sp.playerContent(name, play, [])
                    if not isinstance(p, dict) or p.get('parse') != 0:
                        continue
                    u = p.get('url') or ''
                    if not isinstance(u, str) or not u.startswith('http') or '127.0.0.1' in u:
                        continue
                    w, bw, bps, cd = _lq_probe(u, p.get('header'))
                    info = {'w': w, 'bw': bw, 'bps': bps, 'codec': cd, 'np': 0, 'ts': __import__("time").time()}
                    _lq_disk_put(name, info)
                    _LQ_CACHE[(name, play)] = info
                except Exception:
                    continue

        _lq_threading.Thread(target=work, daemon=True).start()
    except Exception:
        pass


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
            order = sorted(range(len(frms)), key=lambda i: (_lq_static_key(frms[i]), i))
            nf = [frms[i] for i in order]
            nu = [urls[i] for i in order]
            v['vod_play_from'] = '$$$'.join(nf)
            v['vod_play_url'] = '$$$'.join(nu)
            _lq_bg_probe(sp, nf, nu)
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
