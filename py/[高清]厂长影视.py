#!/usr/bin/python
# -*- coding: utf-8 -*-
"""
厂长影视 (www.hebeigoogle.com) —— TVBox 本地 PY 源

===========================================================================
★ 头号坑：整站有 WAF cookie 挑战（2026-10-23 实测修复）
===========================================================================
首次请求（含首页/分类/搜索/详情）返回 **403 + 110 字节空壳**：
    <html><meta charset="utf-8" /><title></title><div></div></html>
    <script> window.location.href ="/"; </script>
并下发 Set-Cookie。浏览器靠 script 里的重新加载过关；**照原 URL 带 cookie 再请求一次**
即可通过（第二次实测 162KB 正常首页）。

→ 因此 **必须用 requests.Session() 自己发请求**（cookie 自动留存），
  改前用的 `self.fetch()` 不带会话 → cookie 每次被丢 → 恒 403
  → 首页/分类/搜索**全部返回空列表**（这就是本次修的 bug）。详见 `_text` 注释。
→ 会话在 init() 里**只建一次**：init() 每次调用都重跑，重建会把已过挑战的 cookie 丢掉。

===========================================================================
其他要点
===========================================================================
· 列表容器 `//li[contains(@class,"dx-vod")]`，条目属性在 **data-json**（JSON）里
  ★ 站点截断简介时**没做 JSON 转义**，blurb 里残留未转义的英文双引号
    （如 `Thitinan ("Jayna" ... 饰)`）→ json.loads 整串失败 → 该条目被整条丢掉
    （实测电视剧分类 42 条只剩 40 条）→ 已由 `_loose_json` 宽容解析修掉。
· URL 方案：分类 `/igosw/<tid>-<area>-<by>-<class>----<pg>---<year>.html`（12 段）
  搜索 `/igoso/-------------.html?wd=<kw>&page=<n>`
  详情 `/igojs/<id>.html`　播放 `/igokj/<id>-<src>-<ep>.html`
· 分页：分类 42 条/页、搜索 24 条/页；站点分页区 `<a class="page_total">1/856页</a>`
  + "共35942条数据"。**必须取 page_total 这个精确节点**，class 含 "page" 的还有侧栏
  大容器，用 string(...) 拼起来容易误命中别处的 "/N页"。
· 播放：播放页里 `var player_aaaa={...}` 的 url 就是直链 m3u8 → parse=0。
· 筛选经实测**全部真生效**（类型/地区/年代/排序，短剧的 class 也是），无死项。
"""
import json
import re
import html
import time
from urllib.parse import quote, unquote, urljoin

try:
    from base.spider import Spider as BaseSpider
except Exception:
    class BaseSpider(object):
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
# ★ 必须自带 Session：站点有 WAF cookie 挑战，self.fetch() 不带会话 → 恒 403（见 _text 注释）
try:
    import requests
except Exception:
    requests = None

from lxml import etree

PAGE_SIZE = 42          # 分类页实测每页条数（用于翻页收敛判断）
SEARCH_PAGE_SIZE = 24   # 搜索页实测每页条数


class Spider(BaseSpider):
    def getName(self):
        return "厂长影视"

    def init(self, extend=""):
        self.host = "https://www.hebeigoogle.com"
        self.name = "厂长影视"
        self.header = {
            "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0 Safari/537.36",
            "Referer": self.host + "/",
            "Accept-Language": "zh-CN,zh;q=0.9",
        }
        # 会话只建一次：init() 每次调用都会重跑，重建会把已过挑战的 cookie 丢掉
        if not getattr(self, "s", None):
            try:
                self.s = requests.Session() if requests else None
            except Exception:
                self.s = None

    def homeContent(self, filter):
        self.init()
        classes = [
            {"type_name": "电影", "type_id": "1"},
            {"type_name": "电视剧", "type_id": "2"},
            {"type_name": "综艺", "type_id": "3"},
            {"type_name": "动漫", "type_id": "4"},
            {"type_name": "短剧", "type_id": "5"},
        ]
        years = [{"n": "全部", "v": ""}] + [{"n": str(y), "v": str(y)} for y in range(2026, 2009, -1)]
        area = [{"n": i, "v": "" if i == "全部" else i} for i in ["全部", "大陆", "香港", "台湾", "美国", "法国", "英国", "日本", "韩国", "德国", "泰国", "印度", "其他"]]
        by = [{"n": "最新", "v": "time"}, {"n": "最热", "v": "hits"}, {"n": "评分", "v": "score"}]
        filters = {
            "1": [{"key": "cate", "name": "类型", "value": self._opts([("全部", ""), ("动作片", "6"), ("喜剧片", "7"), ("爱情片", "8"), ("科幻片", "9"), ("恐怖片", "10"), ("剧情片", "11"), ("战争片", "12"), ("纪录片", "13"), ("悬疑片", "14"), ("犯罪片", "15"), ("动画片", "16")])}, {"key": "area", "name": "地区", "value": area}, {"key": "year", "name": "年代", "value": years}, {"key": "by", "name": "排序", "value": by}],
            "2": [{"key": "cate", "name": "类型", "value": self._opts([("全部", ""), ("国产剧", "17"), ("港台剧", "18"), ("日韩剧", "20"), ("欧美剧", "21"), ("海外剧", "22")])}, {"key": "area", "name": "地区", "value": area}, {"key": "year", "name": "年代", "value": years}, {"key": "by", "name": "排序", "value": by}],
            "3": [{"key": "cate", "name": "类型", "value": self._opts([("全部", ""), ("大陆综艺", "23"), ("港台综艺", "24"), ("日韩综艺", "25"), ("欧美综艺", "26")])}, {"key": "area", "name": "地区", "value": area}, {"key": "year", "name": "年代", "value": years}, {"key": "by", "name": "排序", "value": by}],
            "4": [{"key": "cate", "name": "类型", "value": self._opts([("全部", ""), ("国产动漫", "27"), ("日韩动漫", "28"), ("欧美动漫", "29"), ("其他动漫", "30")])}, {"key": "area", "name": "地区", "value": area}, {"key": "year", "name": "年代", "value": years}, {"key": "by", "name": "排序", "value": by}],
            "5": [{"key": "class", "name": "类型", "value": self._opts([("全部", ""), ("女频恋爱", "女频恋爱"), ("反转爽", "反转爽"), ("脑洞悬疑", "脑洞悬疑"), ("年代穿越", "年代穿越"), ("古装仙侠", "古装仙侠"), ("现代都市", "现代都市")])}, {"key": "year", "name": "年代", "value": years}, {"key": "by", "name": "排序", "value": by}],
        }
        return {"class": classes, "filters": filters}

    def homeVideoContent(self):
        self.init()
        try:
            root = self._html(self.host + "/")
            return {"list": self._parse_vods(root)[:24]}
        except Exception as e:
            print(f"[{self.name}] 错误: 首页爬取失败 - {e}")
            return {"list": []}

    def categoryContent(self, tid, pg, filter, extend):
        self.init()
        try:
            pg = str(pg or "1")
            url = self._category_url(str(tid), pg, extend or {})
            root = self._html(url)
            vods = self._parse_vods(root)
            pagecount, total = self._page_info(root, len(vods), pg)
            print(f"[{self.name}] 分类列表匹配到 {len(vods)} 个视频")
            return {"list": vods, "page": int(pg), "pagecount": pagecount, "limit": PAGE_SIZE, "total": total}
        except Exception as e:
            print(f"[{self.name}] 错误: 分类爬取失败 - {e}")
            return {"list": [], "page": int(pg or 1), "pagecount": 1, "limit": PAGE_SIZE, "total": 0}

    def detailContent(self, ids):
        self.init()
        try:
            vid = ids[0] if isinstance(ids, list) else ids
            vid = re.search(r"(\d+)", str(vid)).group(1)
            url = f"{self.host}/igojs/{vid}.html"
            root = self._html(url)
            name = self._first(root.xpath('//meta[@property="og:title"]/@content'))
            name = re.search(r"《(.+?)》", name).group(1) if re.search(r"《(.+?)》", name) else self._clean(root.xpath('string(//div[contains(@class,"detail")]//h1)'))
            pic = self._fix(self._first(root.xpath('//meta[@property="og:image"]/@content')))
            desc = self._clean(root.xpath('string((//div[contains(@class,"vod_content")])[1])')) or self._meta_desc(root)
            actor = self._info_by_label(root, "主演")
            director = self._info_by_label(root, "导演")
            area = self._info_by_label(root, "制片国家")
            remarks = self._info_by_label(root, "状态")
            vtype = self._clean(root.xpath('string(//span[contains(@class,"video-tag-icon")])'))
            play_from, play_url = self._parse_play_lists(root)
            vod = {
                "vod_id": vid,
                "vod_name": name,
                "vod_pic": pic,
                "type_name": vtype,
                "vod_year": self._first(re.findall(r"/igosw/\d+-{11}(\d{4})\.html", etree.tostring(root, encoding="unicode"))),
                "vod_area": area,
                "vod_remarks": remarks,
                "vod_actor": actor,
                "vod_director": director,
                "vod_content": desc,
                "vod_play_from": play_from,
                "vod_play_url": play_url,
            }
            print(f"[{self.name}] 详情页提取到 {len(play_from.split('$$$')) if play_from else 0} 个播放源")
            return {"list": [vod]}
        except Exception as e:
            print(f"[{self.name}] 错误: 详情解析失败 - {e}")
            return {"list": []}

    def searchContent(self, key, quick, pg="1"):
        self.init()
        try:
            url = f"{self.host}/igoso/-------------.html?wd={quote(str(key))}"
            if str(pg) != "1":
                url += f"&page={pg}"
            root = self._html(url)
            vods = self._parse_vods(root)
            # 实测搜索**支持翻页**（?page=N 有效，24 条/页，各页内容不同）→ pagecount 不能写死 1
            pagecount, total = self._page_info(root, len(vods), pg, SEARCH_PAGE_SIZE)
            print(f"[{self.name}] 搜索结果匹配到 {len(vods)} 个视频")
            return {"list": vods, "page": int(pg or 1), "pagecount": pagecount,
                    "limit": SEARCH_PAGE_SIZE, "total": total}
        except Exception as e:
            print(f"[{self.name}] 错误: 搜索失败 - {e}")
            return {"list": []}

    def _playerContent_raw(self, flag, id, vipFlags):
        # 部分壳(OK影视/FongMi)会把整个选集条目 "名称$token" 直接传给 playerContent
        # (播放内核兼容性测试实测), 不剥集名前缀会解析失败; 仅当 "$" 前是纯集名时才剥,
        # 防止误伤 token 内部合法含 $ 的 URL(前缀含 /:?&= 等 URL 特征则不剥)。
        _ep_raw = str(id or '')
        if '$' in _ep_raw:
            _ep_h, _ep_t = _ep_raw.rsplit('$', 1)
            if _ep_h and len(_ep_h) <= 40 and not any(_c in _ep_h for _c in '/:?&='):
                id = _ep_t
        self.init()
        try:
            url = self._fix(str(id))
            if self.isVideoFormat(url):
                return {"parse": 0, "playUrl": "", "url": url, "header": self.header}
            text = self._text(url)
            p = re.search(r"var\s+player_aaaa\s*=\s*(\{[\s\S]*?\})\s*</script>", text)
            if p:
                data = json.loads(p.group(1))
                play = unquote(data.get("url", "")).replace("\\/", "/")
                print(f"[{self.name}] 播放解析: {flag} -> {play[:60]}...")
                return {"parse": 0, "playUrl": "", "url": play, "header": self.header}
            m = re.search(r'["\']url["\']\s*:\s*["\']([^"\']+)["\']', text) or re.search(r'(https?://[^"\']+\.(?:m3u8|mp4)[^"\']*)', text)
            play = unquote(m.group(1)).replace("\\/", "/") if m else url
            return {"parse": 0, "playUrl": "", "url": play, "header": self.header}
        except Exception as e:
            print(f"[{self.name}] 错误: 播放解析失败 - {e}")
            return {"parse": 1, "playUrl": "", "url": id, "header": self.header}

    def playerContent(self, *args, **kwargs):
        # 播放结果短 TTL 缓存: 重进同一集/来回切换免重复解析(2026-10-24 存优)
        _pk = str((args[1] if len(args) > 1 else kwargs.get('id')) or '')
        try:
            _hit = self._play_cache_get(_pk)
            if _hit is not None:
                return _hit
        except Exception:
            pass
        _res = self._playerContent_raw(*args, **kwargs)
        try:
            if isinstance(_res, dict) and _res.get('parse') == 0 and _res.get('url'):
                self._play_cache_put(_pk, _res)
        except Exception:
            pass
        return _res
    # ==================== 播放结果短 TTL 缓存(2026-10-24 存优, 对齐影探 _play_cache) ====================
    _PLAY_CACHE_TTL = 300
    _PLAY_CACHE_MAX = 60
    _play_cache = {}

    def _play_cache_get(self, key):
        ent = self._play_cache.get(key)
        if not ent:
            return None
        ts, val = ent
        if time.time() - ts > self._PLAY_CACHE_TTL:
            self._play_cache.pop(key, None)
            return None
        return val

    def _play_cache_put(self, key, val):
        if len(self._play_cache) >= self._PLAY_CACHE_MAX:
            for old in list(self._play_cache.keys())[:self._PLAY_CACHE_MAX // 4]:
                self._play_cache.pop(old, None)
        self._play_cache[key] = (time.time(), val)


    def isVideoFormat(self, url):
        return bool(re.search(r"\.(m3u8|mp4|flv|avi|mkv|mov)(\?|$)", str(url), re.I))

    def manualVideoCheck(self):
        return True

    def localProxy(self, param):
        return [200, "video/MP2T", "", ""]

    def destroy(self):
        pass

    def _opts(self, pairs):
        return [{"n": n, "v": v} for n, v in pairs]

    def _category_url(self, tid, pg, ext):
        tid = str(ext.get("cate") or tid)
        area = ext.get("area", "")
        by = ext.get("by", "time") or "time"
        cls = ext.get("class", "")
        year = ext.get("year", "")
        fields = [tid, area, by, cls, "", "", "", "", "" if pg == "1" else pg, "", "", year]
        fields = [quote(str(i), safe="") if i else "" for i in fields]
        return self.host + "/igosw/" + "-".join(fields) + ".html"

    def _text(self, url, referer=None, tries=3, min_len=200):
        """★ WAF cookie 挑战（实测 2026-10-23）：整站首次请求返回 **403 + 110 字节空壳**
        `<html><meta charset="utf-8" /><title></title><div></div></html>
        <script> window.location.href ="/"; </script>`，并下发 Set-Cookie。
        浏览器靠 script 里的重新加载过关；requests 的 Session 会自动收下 cookie，
        所以**照原 URL 再请求一次**即可通过（第二次实测 162KB 正常首页）。

        改前这里用的是 `self.fetch()`——**不带会话**，cookie 每次都被丢掉，
        于是永远卡在 403 → 首页/分类/搜索**全部返回空列表**（这就是本次的 bug）。

        另：偶发抽风短页（状态码 200 但只有几百字节）同样要重试。"""
        hdr = dict(self.header)
        if referer:
            hdr["Referer"] = referer
        best = ""
        for i in range(tries):
            try:
                if getattr(self, "s", None) is not None:
                    rsp = self.s.get(url, headers=hdr, timeout=15)
                else:
                    rsp = self.fetch(url, headers=hdr, timeout=15)
                if hasattr(rsp, "status_code"):
                    if rsp.status_code != 200:
                        # 挑战页：cookie 已进 session，下一次就带上了
                        time.sleep(0.35 if i == 0 else 0.6)
                        continue
                    txt = rsp.text
                elif isinstance(rsp, dict):
                    txt = rsp.get("content") or rsp.get("text") or ""
                else:
                    txt = str(rsp)
                if len(txt) >= min_len:
                    return txt
                if len(txt) > len(best):
                    best = txt
            except Exception:
                pass
            time.sleep(0.35 if i == 0 else 0.6)
        return best if len(best) >= 500 else ""

    def _html(self, url, min_len=1500):
        """列表/详情页：正常页都在 30KB+，短于此必是挑战页或抽风页。"""
        txt = self._text(url, min_len=min_len)
        return etree.HTML(txt) if txt else None

    def _parse_vods(self, root):
        vods, seen = [], set()
        if root is None:
            return vods
        items = root.xpath('//li[contains(@class,"dx-vod")]')
        if not items:
            items = root.xpath('//a[contains(@href,"/igojs/") and (contains(@class,"cover-area") or .//img)]/..')
        for it in items:
            try:
                data = {}
                raw = self._first(it.xpath("./@data-json"))
                if raw:
                    data = self._loose_json(raw)
                href = data.get("link") or self._first(it.xpath('.//a[contains(@href,"/igojs/")]/@href'))
                mid = str(data.get("id") or self._first(it.xpath("./@data-id")) or self._id_from_url(href))
                if not mid or mid in seen:
                    continue
                seen.add(mid)
                name = data.get("name") or self._clean(self._first(it.xpath('.//*[contains(@class,"title")]/text()'))) or self._first(it.xpath('.//a[contains(@class,"cover-area")]/@title'))
                pic = data.get("pic") or self._first(it.xpath('.//a[contains(@class,"cover-area")]/@data-original | .//img/@data-original | .//img/@src'))
                remarks = self._clean(self._first(it.xpath('.//*[contains(@class,"vod_remarks")]/text()')))
                if name:
                    vods.append({"vod_id": mid, "vod_name": self._clean(name), "vod_pic": self._fix(pic), "vod_remarks": remarks})
            except Exception as e:
                print(f"[{self.name}] 单条列表解析跳过: {e}")
        return vods

    def _loose_json(self, raw):
        """宽容解析条目的 data-json。

        ★ 站点在截断简介时**没做 JSON 转义**，blurb 里会残留未转义的英文双引号，例如
          "blurb":"Thitinan ("Jayna" Angelina Stevens 饰) 什么工作都接……"
        → 整串 json.loads 抛 "Expecting ',' delimiter" → 该条目被**整条丢掉**
          （实测电视剧分类 42 条只剩 40 条）。

        我们只用到 id/name/pic/link 四个字段，所以严格解析失败时改为按 key 逐个正则提取
        （这 4 个字段本身不含裸引号），拿不到就留空，让后面的 DOM 兜底去补。
        """
        try:
            return json.loads(html.unescape(raw))
        except Exception:
            pass
        s = html.unescape(raw or "")
        out = {}
        m = re.search(r'"id"\s*:\s*(\d+)', s)
        out["id"] = int(m.group(1)) if m else ""
        for key in ("name", "pic", "link"):
            m = re.search(r'"%s"\s*:\s*"((?:[^"\\]|\\.)*)"' % key, s)
            out[key] = m.group(1) if m else ""
        return out

    @staticmethod
    def _append_play_segments(sources, urls, name, eps):
        """播放串分段（参考 12.2 厂长.js SEG=1900）：单条串超 1900B 壳端会截断，
        长剧后面的集数直接消失。按 UTF-8 字节切，超长时追加 (2)/(3) 段名，集序不变。"""
        seg, size, chunks = [], 0, []
        for ep in eps:
            need = len(ep.encode('utf-8')) + 1   # '#' 分隔
            if seg and size + need > 1900:
                chunks.append('#'.join(seg))
                seg, size = [], 0
            seg.append(ep)
            size += need
        if seg:
            chunks.append('#'.join(seg))
        for i, chunk in enumerate(chunks):
            sources.append(name if i == 0 else '%s(%d)' % (name, i + 1))
            urls.append(chunk)

    def _parse_play_lists(self, root):
        tabs = []
        for a in root.xpath('//div[@id="detailPlayNumTab"]//a[contains(@class,"Tab")]'):
            did = self._first(a.xpath("./@data-id"))
            name = self._clean(a.xpath("string(.)"))
            if did and name:
                tabs.append((did, name))
        sources, urls = [], []
        for did, name in tabs:
            divs = root.xpath('//*[@id=$id]', id=did)
            links = divs[0].xpath('.//a[contains(@href,"/igokj/")]') if divs else []
            eps = []
            for a in links:
                ep = self._clean(a.xpath("string(.)")) or "播放"
                href = self._fix(self._first(a.xpath("./@href")))
                if href:
                    eps.append(ep + "$" + href)
            if eps:
                # 真实取源(2026-11-28): VIP9=v.fengbao14.com=暴风资源; VIP23=bfikuncdn.com=爱坤采集
                if "VIP9" in name:
                    name = "暴风资源"
                if "VIP23" in name:
                    name = "爱坤采集"
                self._append_play_segments(sources, urls, name, eps)
        if not sources:
            links = root.xpath('//a[contains(@href,"/igokj/")]')
            eps = []
            for a in links:
                ep, href = self._clean(a.xpath("string(.)")), self._fix(self._first(a.xpath("./@href")))
                if ep and href:
                    eps.append(ep + "$" + href)
            if eps:
                self._append_play_segments(sources, urls, "在线播放", eps)
        return "$$$".join(sources), "$$$".join(urls)

    def _info_by_label(self, root, label):
        nodes = root.xpath(f'//div[contains(@class,"info-items")][contains(string(label),"{label}")]')
        if not nodes:
            return ""
        return self._clean(" ".join(nodes[0].xpath('.//*[not(self::label)]/text()')))

    def _page_info(self, root, count, pg, page_size=PAGE_SIZE):
        """站点分页区实测：
             <a class="page_link page_total">1/856页</a>   以及  "共35942条数据"（每页 42 条）
           ★ 必须优先取 page_total 这个精确节点：class 里含 "page" 的还有侧栏等大容器，
             xpath('string(...)') 会把它们拼起来，长串里一旦有别的 "/N页" 就会误命中。"""
        pg = int(pg or 1)
        if root is None:
            return pg, 0
        node = "".join(root.xpath('//a[contains(@class,"page_total")]/text()'))
        text = self._clean(node) or self._clean(
            root.xpath('string(//*[contains(@class,"page") or contains(@class,"pagination")])'))
        m = re.search(r"/(\d+)页", text)
        pagecount = int(m.group(1)) if m else pg
        # 翻页收敛：本页不足一页 = 已是最后一页（防站方页数虚高，翻到底全是空页）
        if count and count < page_size:
            pagecount = pg
        total_m = re.search(r"共\s*(\d+)\s*条", etree.tostring(root, encoding="unicode"))
        total = int(total_m.group(1)) if total_m else pagecount * max(count, 1)
        return max(pagecount, pg), total

    def _meta_desc(self, root):
        return self._clean(self._first(root.xpath('//meta[@name="description"]/@content')))

    def _id_from_url(self, url):
        m = re.search(r"/igojs/(\d+)\.html", str(url))
        return m.group(1) if m else ""

    def _fix(self, url):
        url = (url or "").strip()
        if not url:
            return ""
        if url.startswith("//"):
            return "https:" + url
        return urljoin(self.host, url)

    def _clean(self, text):
        return re.sub(r"\s+", " ", str(text or "")).strip(" /　\t\r\n")

    def _first(self, arr):
        return arr[0] if arr else ""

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
_LQ_DISK_CACHE = _lq_os.path.join(_lq_tempfile.gettempdir(), 'lq_cache_f4d5a4ba.json')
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
