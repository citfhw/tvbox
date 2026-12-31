# -*- coding: utf-8 -*-
# by @嗷呜  |  2026-12-01 修复版
# 站点: https://4k-av.com （4KAV，ASP.NET + Cloudflare）
#
# 本次修复（v2，2026-12-01，逐项实测）:
#   ① 搜索参数 k → u：站点搜索表单是 name="u"，/s?k=xxx 会被直接 403（不是"没结果"，是封锁）
#       实测 /s?u=流浪地球 → 200 命中 2 条；/s?k=流浪地球 → 403
#   ② 详情补 vod_id / vod_name / vod_pic：原实现三者全空（片名取不到 → 壳里详情页标题空白）
#       片名 = h1 或 #MainContent_titleh12 .MainTitle；海报 = #MainContent_poster img
#   ③ 选集按"同系列"过滤：车站 #rtlist 对剧集是全集列表（爱死机实测 44 条 S01E01~S04E10），
#       对电影却是"相关推荐"（《奥德赛》里挂着《特洛伊》），原实现会把别的片当成集 → 点进去是另一部电影
#       判据：去数字前缀、去 -sXXeXX / -vN 后缀后 slug 相同才算同系列
#   ④ 分类分页方向修正：站点 /tv/page-1.html 是最旧一页，无后缀的 /tv/ 才是最新一页；
#       壳第 1 页应给最新 → 第 pg 页映射到站点第 (总页数+1-pg) 页
#       pagecount/total 由页脚导航实算（原来写死 9999 / 999999，壳里能一直翻空页）
#   ⑤ 列表 vod_year 取 label[title="年份"]（原来取的是 label[title="分辨率"]，年份列全是 "4K HDR/1080P"）
#   ⑥ 统一 15s 超时；详情页 HTML 缓存 120s（详情与播放共用一次抓取）；播放返回带 adblock:0
import re
import sys
import time
from urllib.parse import quote

try:
    from pyquery import PyQuery as pq
except Exception:  # MarcoMovie / 精简环境可能没有 pyquery：用 lxml 实现本脚本用到的选择器子集
    pq = None
    try:
        from lxml import etree as _lxml_etree
    except Exception:
        _lxml_etree = None

    def _css_xpath(sel):
        steps = []
        for tok in str(sel or '').split():
            m = re.match(r'^([A-Za-z][\w-]*|\*)?', tok)
            tag = (m.group(1) or '*')
            step = tag if tag != '*' else '*'
            rest = tok[m.end():]
            while rest:
                if rest.startswith('#'):
                    m2 = re.match(r'#([\w-]+)', rest)
                    step += "[@id='%s']" % m2.group(1)
                elif rest.startswith('.'):
                    m2 = re.match(r'\.([\w-]+)', rest)
                    step += "[contains(concat(' ',normalize-space(@class),' '),' %s ')]" % m2.group(1)
                elif rest.startswith('['):
                    m2 = re.match(r'\[([\w-]+)\s*=\s*["\']?([^"\'\]]+)["\']?\]', rest)
                    if not m2:
                        break
                    step += "[@%s='%s']" % (m2.group(1), m2.group(2))
                else:
                    break
                rest = rest[m2.end():]
            steps.append(step)
        return '//' + '/descendant::'.join(steps) if steps else '//*'

    class _MiniPQ(object):
        def __init__(self, nodes):
            self._nodes = nodes

        def __call__(self, sel):
            out = []
            for n in self._nodes:
                try:
                    out.extend(n.xpath(_css_xpath(sel)))
                except Exception:
                    pass
            seen, uniq = set(), []
            for n in out:
                if id(n) not in seen:
                    seen.add(id(n))
                    uniq.append(n)
            return _MiniPQ(uniq)

        def items(self):
            return [_MiniPQ([n]) for n in self._nodes]

        def text(self):
            parts = []
            for n in self._nodes:
                if isinstance(n, str):
                    parts.append(n)
                else:
                    parts.append(' '.join(n.itertext()))
            return re.sub(r'\s+', ' ', ' '.join(parts)).strip()

        def attr(self, name):
            for n in self._nodes:
                if not isinstance(n, str):
                    v = n.attrib.get(name)
                    if v is not None:
                        return v
            return None

    def pq(html):
        if isinstance(html, _MiniPQ):
            return html
        if _lxml_etree is None or not str(html or '').strip():
            return _MiniPQ([])
        try:
            root = _lxml_etree.HTML(str(html))
        except Exception:
            root = None
        return _MiniPQ([root] if root is not None else [])

sys.path.append('..')
try:
    from base.spider import Spider as _BaseSpider
except Exception:
    class _BaseSpider(object):
        """独立运行兜底基类：脱离 TVBox/修狗TV 宿主时提供标准库实现，绝不依赖 base.spider。"""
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
            class _Resp(object):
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

        def getProxyUrl(self, *a, **k):
            return ''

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


class Spider(_BaseSpider):
    host = 'https://4k-av.com'
    PAGE_SIZE = 24
    _HTML_TTL = 120

    headers = {
        'accept': 'text/html,application/xhtml+xml,application/xml;q=0.9,image/avif,image/webp,image/apng,*/*;q=0.8,application/signed-exchange;v=b3;q=0.7',
        'accept-language': 'zh-CN,zh;q=0.9,en;q=0.8',
        'sec-ch-ua': '"Not/A)Brand";v="8", "Chromium";v="134", "Google Chrome";v="134"',
        'sec-ch-ua-platform': '"macOS"',
        'sec-fetch-dest': 'document',
        'user-agent': 'Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/134.0.0.0 Safari/537.36',
    }

    play_headers = {
        'origin': 'https://4k-av.com',
        'referer': 'https://4k-av.com/',
        'sec-ch-ua-platform': '"macOS"',
        'user-agent': 'Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/134.0.0.0 Safari/537.36',
    }

    def init(self, extend=""):
        self._html = {}   # {url: [ts, text]}
        self._cnt = {}    # {tid: [ts, 总页数]}

    def getName(self):
        return "4k-av"

    def isVideoFormat(self, url):
        return bool(url and re.search(r'\.(m3u8|mp4)(\?|$)', str(url), re.I))

    def manualVideoCheck(self):
        return False

    def destroy(self):
        self._html = {}
        self._cnt = {}

    # ==================== 首页 / 分类 ====================
    def homeContent(self, filter):
        data = self.getpq('/')
        classes = []
        for k in list(data('#category ul li').items())[:-1]:
            href = (k('a').attr('href') or '').strip()
            name = (k('a').text() or k.text() or '').strip()
            if href and name:
                classes.append({'type_name': name, 'type_id': href})
        return {'class': classes,
                'list': self.getlist(data('#MainContent_scrollul ul li'))}

    def homeVideoContent(self):
        """首页推荐（★ 2026-12-31 兼容 MarcoMovie：宿主基类缺此方法会直接
        NotImplementedError，且一次失败整源作废；此处复用首页列表，失败也不抛异常）。"""
        try:
            data = self.getpq('/')
            return {'list': self.getlist(data('#MainContent_scrollul ul li'))}
        except Exception:
            return {'list': []}

    def categoryContent(self, tid, pg, filter, extend):
        tid = self._tid(tid)
        try:
            pn = max(int(pg), 1)
        except Exception:
            pn = 1
        total = self._pagecount(tid)
        # 站点页码从最旧开始，无后缀页才是最新；壳第 1 页给最新
        site = total - pn + 1
        if site < 1:
            site = 1
        path = tid if site >= total else '%spage-%d.html' % (tid, site)
        data = self.getpq(path)
        return {
            'list': self.getlist(data('#MainContent_newestlist .virow .NTMitem')),
            'page': pn,
            'pagecount': total,
            'limit': self.PAGE_SIZE,
            'total': total * self.PAGE_SIZE,
        }

    def _pagecount(self, tid):
        c = self._cnt.get(tid)
        if c and time.time() - c[0] < 900:
            return c[1]
        h = self.gethtml(self.host + tid)
        nums = [int(x) for x in re.findall(r'page-(\d+)\.html', h or '')]
        total = (max(nums) + 1) if nums else 1   # 编号页 1..N，无后缀页 = 第 N+1 页（最新）
        self._cnt[tid] = (time.time(), total)
        return total

    # ==================== 详情 ====================
    def detailContent(self, ids):
        path = ids[0] if isinstance(ids, (list, tuple)) and ids else str(ids or '')
        if not path.startswith('/'):
            path = '/' + path.lstrip('/')
        h = self.gethtml(self.host + path)
        data = pq(h)
        v = data('#videoinfo')

        name = (data('h1').text() or v('.MainTitle').text() or
                data('#MainContent_titleh12 .MainTitle').text() or '').strip()
        vd = re.sub(r'\s+', ' ', v('.videodetail').text() or '')
        m = re.search(r'分辨率[:：]\s*([^\s].{0,28}?)(?=\s*(?:片长|年份|$))', vd)
        res = m.group(1).strip() if m else ''
        tags = [x.text().strip() for x in v('#MainContent_tags a').items() if x.text().strip()]

        vod = {
            'vod_id': path,
            'vod_name': name,
            'vod_pic': (data('#MainContent_poster img').attr('src') or '').strip(),
            'type_name': ' / '.join(tags),
            'vod_year': (v('.videodetail a').text() or '').strip(),
            'vod_area': '',
            'vod_remarks': res or (v('#MainContent_titleh12 h2').text() or '').strip()[:40],
            'vod_content': (v('p.cnline').text() or '').strip(),
            'vod_play_from': '4k-av',
            'vod_play_url': '',
        }

        eps = self._episodes(path, name, data)
        if eps:
            vod['vod_play_url'] = '#'.join('%s$%s' % (n, u) for n, u in eps)
        return {'list': [vod]}

    def _episodes(self, path, name, data):
        """当前页 + 同系列条目；跨系列（相关推荐）一律丢弃"""
        key = self._skey(path)
        rows, seen = [], set()
        for href, title in [(path, name or '正片')]:
            seen.add(href)
            rows.append((href, title))
        for li in data('#rtlist li').items():
            a = li('a')
            href = (a.attr('href') or '').strip()
            title = (a.attr('title') or li('span').text() or '').strip()
            if not href.startswith('/') or href in seen:
                continue
            if self._skey(href) != key:
                continue
            seen.add(href)
            rows.append((href, title))

        nums = [self._epnum(u) for u, _ in rows]
        if any(nums):
            seasons = {n[0] for n in nums if n}
            rows.sort(key=lambda x: self._epnum(x[0]) or (999, 999))
            multi = len(seasons) > 1
            out = []
            for href, title in rows:
                n = self._epnum(href)
                if n:
                    label = ('S%02dE%02d' % n) if multi else ('第%d集' % n[1])
                else:
                    label = re.sub(r'[$#|]', '-', title or '正片')[:40]
                out.append((label, href))
            return out

        return [(re.sub(r'[$#|]', '-', t or '正片')[:40], u) for u, t in rows]

    @staticmethod
    def _epnum(href):
        h = href or ''
        m = re.search(r'-s(\d+)e(\d+)/?$', h)
        if m:
            return (int(m.group(1)), int(m.group(2)))
        m = re.search(r'-ep?(\d+)/?$', h)      # 单季剧用 -ep01 / -e01
        if m:
            return (1, int(m.group(1)))
        return None

    @staticmethod
    def _skey(href):
        b = (href or '').rstrip('/').rsplit('/', 1)[-1]
        b = re.sub(r'^\d+-', '', b)
        b = re.sub(r'-(?:s\d+e\d+|ep?\d+|v\d+)$', '', b)
        return b.lower()

    def _tid(self, tid):
        tid = str(tid or '/movie/').strip()
        if not tid.startswith('/'):
            tid = '/' + tid
        if not tid.endswith('/'):
            tid += '/'
        return tid

    # ==================== 搜索 ====================
    def searchContent(self, key, quick, pg="1"):
        try:
            pn = max(int(pg), 1)
        except Exception:
            pn = 1
        path = '/s?u=' + quote(str(key))
        if pn > 1:
            path += '&page=%d' % pn
        h = self.gethtml(self.host + path)
        data = pq(h)
        items = self.getlist(data('#MainContent_newestlist .virow.search .NTMitem'))
        m = re.search(r'(\d+)\s*条搜索结果', h or '')
        total = int(m.group(1)) if m else len(items)
        pages = max((total + self.PAGE_SIZE - 1) // self.PAGE_SIZE, 1)
        return {'list': items, 'page': pn, 'pagecount': pages,
                'limit': self.PAGE_SIZE, 'total': total}

    # ==================== 播放 ====================
    def playerContent(self, flag, id, vipFlags):
        url = str(id or '').strip()
        if not url.startswith('http'):
            url = self.host + ('' if url.startswith('/') else '/') + url
        try:
            data = pq(self.gethtml(url, ttl=300))
            src = (data('#MainContent_videowindow source').attr('src') or '').strip()
        except Exception:
            src = ''
        if src:
            return {'parse': 0, 'url': src, 'header': dict(self.play_headers), 'adblock': 0}
        return {'parse': 1, 'url': url, 'header': dict(self.play_headers)}

    def localProxy(self, param):
        return None

    def liveContent(self, url):
        return None

    # ==================== 工具 ====================
    def getlist(self, data):
        videos = []
        for i in data.items():
            a = i('.title a')
            href = (a.attr('href') or '').strip()
            if not href:
                continue
            title = (i('.title h2').text() or a.attr('title') or '').strip()
            ns = [x for x in re.split(r'\s+', title) if x]
            res = (i('.resyear label[title="分辨率"]').text() or '').strip()
            year = (i('.resyear label[title="年份"]').text() or '').strip()
            videos.append({
                'vod_id': href,
                'vod_name': ns[0] if ns else title,
                'vod_pic': (i('.poster img').attr('src') or '').strip(),
                'vod_remarks': (' '.join(ns[1:]) if len(ns) > 1 else res)[:30],
                'vod_year': year,
            })
        return videos

    def gethtml(self, url, ttl=None):
        ttl = self._HTML_TTL if ttl is None else ttl
        c = self._html.get(url)
        if c and time.time() - c[0] < ttl:
            return c[1]
        try:
            r = self.fetch(url, headers=self.headers, timeout=15)
            h = r.text if hasattr(r, 'text') else str(r or '')
        except Exception as e:
            print('4kav fetch fail: %s %s' % (url[:80], str(e)[:60]))
            h = ''
        if h:
            if len(self._html) > 60:
                self._html.clear()
            self._html[url] = (time.time(), h)
        return h

    def getpq(self, path=''):
        url = path if str(path).startswith('http') else self.host + path
        return pq(self.gethtml(url))
