# -*- coding: utf-8 -*-
'''
农民影视 (站点自称「旺旺影视」, 域名 wwgz)
==============================================================================
站址: https://vip.wwgz.cn:5200   (只有这个域名/端口可达, www./m./裸域均不可达)
模板: 手机站 wap3; 列表/详情/播放均为服务端渲染, 解析全部改用正则(不依赖 lxml)。

2026-12-31 解析重写要点:
  1. 列表页: /vod-list-id-{cate}-pg-{page}-order--by-{by}-class-0-year-{year}-letter--area-{area}-lang-.html
     - 卡片: <a href="/vod-detail-id-{id}.html" title="..."> (div.pic / span.sTit / sBottom 备注 / sDes 主演)
     - 分页: "共N条数据 当前:x/y页" -> 真实总页数
  2. 详情页: /vod-detail-id-{id}.html
     - 线路: #leftTabBox .hd ul li (线路名) + .bd div.numList (每线路一个, 集数倒序需反转)
     - 集数链接: /vod-play-id-{id}-src-{src}-num-{num}.html
     - 元信息: div.desc_item (状态/主演/导演/年代/地区...), 简介: article.detail-con p
  3. 播放页: /vod-play-id-{id}-src-{src}-num-{num}.html 内联
       mac_url='第01集$https://....m3u8#第02集$...$$$另一线路...'
     一次拿到全线路全集直链, parse=0 直出。mac_url 只按 vid 缓存, 与 src/num 无关。
  4. 搜索: 站点已关闭搜索(旧模板入口 alert「搜索功能升级中」, 新模板缺 vod_search.html,
     index.php?m=vod-search 返回「缺少文件」), 无 ajax 接口。
     -> searchContent 先试原搜索 URL; 失败则回退「最近更新扫描」:
        并发抓 5 个主分类最新 8 页(约 1200 条)按片名子串过滤。
  5. MarcoMovie 宿主适配: 去除 lxml/urllib3 等重依赖; 公共方法包 _safe 兜底;
     任一异常不抛出(宿主里方法抛异常会永久作废整源)。
'''
import re
import sys
import time
import datetime
import concurrent.futures as _cf
try:
    import requests  # noqa: F401  (可选依赖；网络统一走 _net)
except Exception:
    requests = None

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
            except Exception:
                _r = None
            class _Resp(object):
                pass
            o = _Resp()
            o.status_code = getattr(_r, 'code', 0) if _r is not None else 0
            o.headers = dict(getattr(_r, 'headers', {}) or {})
            o.url = getattr(_r, 'url', url) if _r is not None else url
            try:
                o.content = _r.read() if (_r is not None and hasattr(_r, 'read')) else b''
            except Exception:
                o.content = b''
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
            pass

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

# 共享 keep-alive 连接池(减少同域重复握手); 缺 _net.py 时退化为原 requests 行为
try:
    import _net
except Exception:
    class _net(object):   # 兜底：懒导入 requests，单文件搬走也能跑
        get = staticmethod(lambda *a, **k: __import__('requests').get(*a, **k))
        post = staticmethod(lambda *a, **k: __import__('requests').post(*a, **k))
        head = staticmethod(lambda *a, **k: __import__('requests').head(*a, **k))
        request = staticmethod(lambda *a, **k: __import__('requests').request(*a, **k))

_UA = ('Mozilla/5.0 (Linux; Android 10; LYA-AL00; HMSCore 6.4.0.312; GMSCore 20.15.16) '
       'AppleWebKit/537.36 (KHTML, like Gecko) Chrome/83.0.4103.106 HuaweiBrowser/11.0.4.300 '
       'Mobile Safari/537.36')
HOST = 'https://vip.wwgz.cn:5200'

# ---------------------------------------------------------------- 分类与筛选
_NM_CATE_SUB = {
    '1': [('动作片', '5'), ('喜剧片', '6'), ('爱情片', '7'), ('科幻片', '8'), ('恐怖片', '9'),
          ('剧情片', '10'), ('战争片', '11'), ('惊悚片', '16'), ('奇幻片', '17')],
    '2': [('国产剧', '12'), ('港台剧', '13'), ('日韩剧', '14'), ('欧美剧', '15')],
}
_NM_AREAS = ['大陆', '香港', '台湾', '美国', '韩国', '日本', '泰国',
             '新加坡', '马来西亚', '印度', '英国', '法国', '加拿大']
_NM_SORTS = [('人气', 'hits'), ('评分', 'score')]
# 顶级分类: 12(国产剧) 与 2(电视剧) 重叠, 面板不展示(子类型筛选仍保留 tid=12)
_NM_CLASSES = [
    {'type_name': '电影', 'type_id': '1'},
    {'type_name': '电视剧', 'type_id': '2'},
    {'type_name': '综艺', 'type_id': '3'},
    {'type_name': '动漫', 'type_id': '4'},
    {'type_name': '短剧', 'type_id': '26'},
]

PIC_HOST_MAIN = 'https://img.lzipic.com'
_NM_PIC_DEAD_RE = re.compile(r'https?://(?:iimg|mg|pic)\.lzipic\.com')
_TAG_RE = re.compile(r'<[^>]+>')
_SEARCH_SCAN_PAGES = 12


def _txt(s, unescape=True):
    if not s:
        return ''
    if unescape:
        try:
            import html as _h
            s = _h.unescape(s)
        except Exception:
            pass
    s = _TAG_RE.sub(' ', s)
    s = s.replace('\xa0', ' ').replace('\u3000', ' ')
    return re.sub(r'\s+', ' ', s).strip()


def _safe(default):
    def deco(fn):
        def wrapper(*args, **kwargs):
            try:
                return fn(*args, **kwargs)
            except Exception:
                try:
                    return default() if callable(default) else default
                except Exception:
                    return None
        return wrapper
    return deco


class Spider(Spider):

    def init(self, extend=''):
        self.host = HOST
        self.headers = {
            'User-Agent': _UA,
            'Referer': self.host + '/',
            'Accept': 'text/html,application/xhtml+xml',
            'Accept-Language': 'zh-CN,zh;q=0.9',
        }
        self.filters = self._build_filters()
        self._playCache = {}

    # ------------------------------------------------------------ 基础
    def getName(self):
        return '农民影视'

    def isVideoFormat(self, url):
        return bool(re.search(r'\.(m3u8|mp4|flv)', str(url or ''), re.I))

    def manualVideoCheck(self):
        return False

    def destroy(self):
        try:
            self._playCache.clear()
        except Exception:
            pass

    def _get(self, url, retry=1, timeout=12):
        last = None
        for i in range(retry + 1):
            try:
                r = _net.get(url, headers=self.headers, timeout=timeout)
                if getattr(r, 'status_code', 200) == 200 and getattr(r, 'text', ''):
                    return r.text
                last = Exception('http %s' % getattr(r, 'status_code', '?'))
            except Exception as e:
                last = e
            time.sleep(0.2)
        if last:
            raise last
        return ''

    # ------------------------------------------------------------ 筛选表
    @staticmethod
    def _grp(key, name, pairs):
        return {
            'key': key,
            'name': name,
            'value': [{'n': '全部', 'v': ''}] + [{'n': n, 'v': v} for n, v in pairs],
        }

    def _build_filters(self):
        try:
            y0 = datetime.datetime.now().year
        except Exception:
            y0 = 2026
        years = [(str(y), str(y)) for y in range(y0, 2009, -1)]
        areas = [(a, a) for a in _NM_AREAS]
        sorts = list(_NM_SORTS)

        def base():
            return [self._grp('year', '年份', years),
                    self._grp('area', '地区', areas),
                    self._grp('by', '排序', sorts)]

        f = {}
        for tid in ('1', '2', '3', '4', '26'):
            f[tid] = list(base())
        for tid, subs in _NM_CATE_SUB.items():
            if tid in f:
                f[tid] = [self._grp('cateId', '类型', subs)] + f[tid]
        return f

    @staticmethod
    def _norm_extend(extend):
        if isinstance(extend, str) and extend:
            try:
                import json
                extend = json.loads(extend)
            except Exception:
                extend = {}
        if not isinstance(extend, dict):
            return {}
        out = {}
        for k, v in extend.items():
            s = '' if v is None else str(v).strip()
            if s and s.lower() not in ('all', '0', 'null', 'undefined'):
                out[str(k)] = s
        return out

    # ------------------------------------------------------------ 基础解析
    def _norm_pic(self, pic):
        if not pic:
            return ''
        pic = pic.strip()
        if pic.startswith('//'):
            pic = 'https:' + pic
        elif pic.startswith('/'):
            pic = self.host.rstrip('/') + pic
        if _NM_PIC_DEAD_RE.search(pic):
            pic = _NM_PIC_DEAD_RE.sub(PIC_HOST_MAIN, pic)
        return pic

    def _parse_items(self, html):
        """从列表/首页/搜索 HTML 中抽卡片(正则, 不依赖 DOM)。"""
        videos = []
        seen = set()
        for m in re.finditer(r'<a\s+href="/vod-detail-id-(\d+)\.html"([^>]*)>(.*?)</a>',
                             html or '', re.S):
            vid, attrs, inner = m.group(1), m.group(2), m.group(3)
            if vid in seen:
                continue
            # 只接受带封面/标题的卡片节点, 过滤正文里偶然出现的链接
            if 'vod-pic' in inner or 'sBottom' in inner or 'sTit' in inner or 'title=' in attrs:
                pass
            else:
                continue
            tm = re.search(r'title="([^"]*)"', attrs)
            name = _txt(tm.group(1)) if tm else ''
            if not name:
                nm = re.search(r'<span[^>]*class="[^"]*sTit[^"]*"[^>]*>(.*?)</span>', inner, re.S)
                if nm:
                    name = _txt(nm.group(1))
            if not name:
                nm = re.search(r'<img[^>]+alt="([^"]*)"', inner)
                if nm:
                    name = _txt(nm.group(1))
            pic = ''
            for pat in (r'data-echo="([^"]+)"', r'data-src="([^"]+)"', r'<img[^>]+src="([^"]+)"'):
                pm = re.search(pat, inner)
                if pm and pm.group(1).strip() and not pm.group(1).strip().startswith('data:'):
                    pic = pm.group(1).strip()
                    break
            pic = self._norm_pic(pic)
            remark = ''
            sb = re.search(r'<span[^>]*class="[^"]*sBottom[^"]*"[^>]*>(.*?)</span>', inner, re.S)
            if sb:
                remark = _txt(re.sub(r'<em>.*?</em>', '', sb.group(1), flags=re.S))
            if not remark:
                ci = re.search(r'<span[^>]*class="[^"]*(?:covericon|sStyle)[^"]*"[^>]*>(.*?)</span>',
                               inner, re.S)
                if ci:
                    remark = _txt(ci.group(1))
            remark = re.sub(r'^(状态[:：]\s*)', '', remark).strip()
            seen.add(vid)
            videos.append({'vod_id': vid,
                           'vod_name': name,
                           'vod_pic': pic,
                           'vod_remarks': remark})
        return videos

    def _page_info(self, html, page):
        m = re.search(r'当前\s*:\s*\d+\s*/\s*(\d+)\s*页', html or '')
        if m:
            try:
                return max(1, int(m.group(1)))
            except Exception:
                pass
        tm = re.search(r'共\s*(\d+)\s*条数据', html or '')
        if tm:
            try:
                return max(1, (int(tm.group(1)) + 29) // 30)
            except Exception:
                pass
        return page

    # ------------------------------------------------------------ 首页
    @_safe(lambda: {'class': [], 'filters': {}, 'list': []})
    def homeContent(self, filter):
        result = {'class': [dict(c) for c in _NM_CLASSES],
                  'filters': self.filters if filter else {},
                  'list': []}
        html = self._get(self.host)
        result['list'] = self._parse_items(html)
        return result

    @_safe(lambda: {'list': []})
    def homeVideoContent(self):
        return {'list': self._parse_items(self._get(self.host))}

    # ------------------------------------------------------------ 分类
    @_safe(lambda: {'list': [], 'page': 1, 'pagecount': 1, 'limit': 30, 'total': 0})
    def categoryContent(self, tid, pg, filter, extend):
        try:
            page = max(1, int(pg))
        except Exception:
            page = 1
        result = {'list': [], 'page': page, 'pagecount': 1, 'limit': 30, 'total': 0}
        try:
            from urllib.parse import quote
        except Exception:
            from urllib import quote
        ext = self._norm_extend(extend)
        cate = ext.get('cateId') or str(tid)
        by = ext.get('by') or ''
        year = ext.get('year') or ''
        area = ext.get('area') or ''
        url = ('%s/vod-list-id-%s-pg-%d-order--by-%s-class-0-year-%s-letter--area-%s-lang-.html'
               % (self.host, cate, page, by, year, quote(area.encode('utf-8'))))
        html = self._get(url)
        videos = self._parse_items(html)
        pc = self._page_info(html, page)
        if not videos and page > 1:
            pc = max(1, page - 1)
        result['list'] = videos
        result['pagecount'] = pc
        result['limit'] = len(videos) or 30
        result['total'] = pc * 30
        return result

    # ------------------------------------------------------------ 详情
    @_safe(lambda: {'list': []})
    def detailContent(self, ids):
        sid = str((ids or [''])[0])
        m = re.search(r'/vod-detail-id-(\d+)', sid)
        if not m:
            m = re.search(r'(\d+)', sid)
        vid = m.group(1) if m else sid.strip()
        url = '%s/vod-detail-id-%s.html' % (self.host, vid)
        html = self._get(url)

        name = ''
        nm = re.search(r'<h1[^>]*class="title"[^>]*>\s*<a[^>]*>(.*?)</a>', html, re.S)
        if nm:
            name = _txt(nm.group(1))
        if not name:
            nm = re.search(r'<h1[^>]*class="title"[^>]*>(.*?)</h1>', html, re.S)
            if nm:
                name = _txt(nm.group(1))
        if not name:
            tm = re.search(r'<title>(.*?)</title>', html, re.S)
            if tm:
                t = _txt(tm.group(1))
                mm = re.search(r'《(.+?)》', t)
                name = mm.group(1) if mm else t.split('-')[0].strip()

        pic = ''
        pm = re.search(r'<section[^>]*class="page-hd"[^>]*>.*?<img[^>]+src="([^"]+)"', html, re.S)
        if not pm:
            pm = re.search(r'<img[^>]+src="([^"]+)"', html)
        if pm:
            pic = self._norm_pic(pm.group(1))

        meta = {}
        for dm in re.finditer(r'<div[^>]*class="desc_item"[^>]*>(.*?)</div>', html, re.S):
            blk = dm.group(1)
            lm = re.search(r'<span[^>]*>(.*?)</span>', blk, re.S)
            if not lm:
                continue
            key = _txt(lm.group(1)).replace(':', '').replace('：', '').strip()
            val = _txt(blk[lm.end():])
            val = re.sub(r'^[:：]\s*', '', val).strip()
            if key:
                meta[key] = val

        content = ''
        cm = re.search(r'<article[^>]*class="detail-con"[^>]*>(.*?)</article>', html, re.S)
        if cm:
            body = cm.group(1)
            pm2 = re.search(r'<p[^>]*>(.*?)</p>', body, re.S)
            content = _txt(pm2.group(1) if pm2 else body)
            content = re.sub(r'^简\s*介\s*[:：]\s*', '', content).strip()

        year = meta.get('年代') or meta.get('年份') or ''
        if not year:
            ym = re.search(r'年代\s*[:：]\s*<em[^>]*>(\d{4})</em>', html)
            if ym:
                year = ym.group(1)

        type_name = ''
        tm2 = re.search(r'<h1[^>]*class="type-title"[^>]*>(.*?)</h1>', html, re.S)
        if tm2:
            type_name = _txt(tm2.group(1))

        # ---- 线路与集数 (#leftTabBox)
        froms, urls = [], []
        idx = html.find('id="leftTabBox"')
        seg = html[idx:idx + 12000] if idx >= 0 else ''
        names = []
        hd = re.search(r'<div[^>]*class="hd"[^>]*>(.*?)</div>', seg, re.S)
        if hd:
            names = [_txt(x) for x in re.findall(r'<li[^>]*>(.*?)</li>', hd.group(1), re.S)]
            names = [n for n in names if n]
        blocks = re.findall(r'<div[^>]*class="[^"]*numList[^"]*"[^>]*>(.*?)</div>', seg, re.S)
        if not blocks and seg:
            bd = re.search(r'<div[^>]*class="bd"[^>]*>(.*)', seg, re.S)
            if bd:
                blocks = [bd.group(1)]
        for i, blk in enumerate(blocks):
            eps = []
            for am in re.finditer(
                    r'<a[^>]+href="/vod-play-id-(\d+)-src-(\d+)-num-(\d+)\.html"[^>]*>(.*?)</a>',
                    blk, re.S):
                pvid, src, num, label = am.group(1), am.group(2), am.group(3), _txt(am.group(4))
                if not label:
                    label = '第%s集' % num
                label = re.sub(r'[$#]', ' ', label)
                eps.append('%s$%s-%s-%s' % (label, pvid, src, num))
            if not eps:
                continue
            eps.reverse()   # 页面集数是倒序(最新在前), 反转为正序
            froms.append(names[i] if i < len(names) else ('线路%d' % (i + 1)))
            urls.append('#'.join(eps))

        vod = {
            'vod_id': vid,
            'vod_name': name,
            'vod_pic': pic,
            'type_name': type_name,
            'vod_year': year,
            'vod_area': meta.get('地区', ''),
            'vod_remarks': meta.get('状态', ''),
            'vod_actor': meta.get('主演', ''),
            'vod_director': meta.get('导演', ''),
            'vod_content': content,
            'vod_play_from': '$$$'.join(froms),
            'vod_play_url': '$$$'.join(urls),
        }
        return {'list': [vod]}

    # ------------------------------------------------------------ 搜索
    def _scan_search(self, key):
        """站点搜索模板已删除时的回退: 并发扫描各主分类最近更新页, 按片名过滤。"""
        kw = str(key or '').strip().lower()
        if not kw:
            return []
        try:
            from urllib.parse import quote
        except Exception:
            from urllib import quote
        del quote
        cats = [c['type_id'] for c in _NM_CLASSES]
        urls = []
        for c in cats:
            for p in range(1, _SEARCH_SCAN_PAGES + 1):
                urls.append('%s/vod-list-id-%s-pg-%d-order--by-time-class-0-year-0-letter--area--lang-.html'
                            % (self.host, c, p))

        def _one(u):
            try:
                r = _net.get(u, headers=self.headers, timeout=10)
                if getattr(r, 'status_code', 0) == 200:
                    return self._parse_items(r.text)
            except Exception:
                pass
            return []

        found, seen = [], set()
        try:
            with _cf.ThreadPoolExecutor(max_workers=8) as ex:
                for items in ex.map(_one, urls):
                    for it in items or []:
                        vid = it['vod_id']
                        if vid in seen:
                            continue
                        if kw in (it.get('vod_name') or '').lower():
                            seen.add(vid)
                            found.append(it)
        except Exception:
            pass
        # 按关键词精确度粗排: 完全相等的排最前
        found.sort(key=lambda x: (0 if (x.get('vod_name') or '').lower() == kw else 1))
        return found[:30]

    @_safe(lambda: {'list': [], 'page': '1', 'pagecount': 1, 'limit': 20, 'total': 0})
    def searchContent(self, key, quick, pg='1'):
        result = {'list': [], 'page': 1, 'pagecount': 1, 'limit': 20, 'total': 0}
        try:
            page = max(1, int(pg))
        except Exception:
            page = 1
        result['page'] = page
        try:
            from urllib.parse import quote
        except Exception:
            from urllib import quote
        url = '%s/index.php?m=vod-search&wd=%s' % (self.host, quote(str(key).encode('utf-8')))
        videos = []
        try:
            html = self._get(url, retry=0, timeout=10)
            videos = self._parse_items(html)
        except Exception:
            videos = []
        if not videos:
            # 站点搜索模板缺失(返回「缺少文件…vod_search.html」) → 回退本地扫描
            videos = self._scan_search(key)
        result['list'] = videos
        result['limit'] = len(videos) or 20
        result['total'] = len(videos)
        return result

    # ------------------------------------------------------------ 播放
    @_safe(lambda: {'parse': 1, 'url': ''})
    def playerContent(self, flag, id, vipFlags):
        # 部分壳会把整个选集条目 "名称$token" 直接传给 playerContent, 仅当 "$" 前是纯集名时才剥
        _ep_raw = str(id or '')
        if '$' in _ep_raw:
            _ep_h, _ep_t = _ep_raw.rsplit('$', 1)
            if _ep_h and len(_ep_h) <= 40 and not any(_c in _ep_h for _c in '/:?&='):
                id = _ep_t
        result = {'parse': 0, 'url': '', 'header': self.headers}
        s = str(id).strip()
        vid = src = num = ''
        try:
            m = re.search(r'(\d+)[-_@]+(\d+)[-_@]+(\d+)', s)
            if not m:
                raise Exception('bad id ' + s)
            vid, src, num = m.group(1), int(m.group(2)), int(m.group(3))
            cache = getattr(self, '_playCache', None)
            if cache is None:
                cache = self._playCache = {}
            mac = cache.get(vid)
            if mac is None:
                html = self._get('%s/vod-play-id-%s-src-1-num-1.html' % (self.host, vid))
                mm = re.search(r"mac_url\s*=\s*'([^']*)'", html)
                if not mm:
                    raise Exception('mac_url not found')
                mac = mm.group(1)
                cache[vid] = mac
                if len(cache) > 60:
                    cache.clear()
            lines = [x for x in mac.split('$$$') if x.strip()]
            if not lines:
                raise Exception('empty mac_url')
            line = lines[src - 1] if 0 < src <= len(lines) else lines[0]
            eps = [x for x in line.split('#') if x.strip()]
            ep = eps[num - 1] if 0 < num <= len(eps) else (eps[0] if eps else '')
            if not ep:
                raise Exception('episode not found')
            i = ep.find('http')
            if i < 0:
                raise Exception('no url in ' + ep[:40])
            result['url'] = ep[i:].strip()
            result['parse'] = 0
            return result
        except Exception:
            if vid:
                result['url'] = '%s/vod-play-id-%s-src-%s-num-%s.html' % (
                    self.host, vid, src or 1, num or 1)
            else:
                result['url'] = s
            result['parse'] = 1
            return result

    def localProxy(self, param):
        return None

    def liveContent(self, url):
        return None



# ============================================================================
# [自动补丁] 播放线路按实测分辨率/码率排序：3840 > 1920 > 1280 > 1080 > ...
#   （保留自农民影视版。该站实测存在「线路①/线路②」双线路, 补丁有意义;
#     只有 1 条线路时 _lq_sort 直接返回(n<2), 不产生额外探测开销。）
#   1. master m3u8 -> 读 RESOLUTION / BANDWIDTH（最准）
#   2. 媒体列表 m3u8 -> 首片体积 / 时长 估算码率（加密分片同样有效）
#   3. 以上都拿不到 -> 按线路名关键词兜底（4K/蓝光/1080P/720P...）
#   探测并发执行、单条 4s 超时、整体 3.5s 封顶、结果内存缓存；任何异常自动回退原顺序。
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
_LQ_DISK_CACHE = _lq_os.path.join(_lq_tempfile.gettempdir(), 'lq_cache_7d74ebd3.json')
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
