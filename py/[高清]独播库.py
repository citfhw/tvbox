"""
@header({
  searchable: 1,
  filterable: 1,
  quickSearch: 1,
  title: '独播库',
  lang: 'hipy'
})
"""

# -*- coding: utf-8 -*-
# 站点: 独播库  https://www.dbku.tv/
# 程序: 苹果CMS(maccms) myui 模板，播放页 player_data，encrypt=2
# 实测: 2026-10-22 首页/分类/详情/播放 全链路通，播放值为直链 m3u8(vid.dbokutv.com)
# 说明: 本文件位于 tvbox 根目录；py/独播库.py 为早期版本(走 api.dbokutv.com)，二者互不干扰
# 本资源仅可用于个人学习爬虫技术，请勿用于商业用途

import base64
import json
import re
import sys
import time
import threading
import urllib.parse

try:
    import urllib3
    urllib3.disable_warnings(urllib3.exceptions.InsecureRequestWarning)
except Exception:  # MarcoMovie 精简宿主无 urllib3，仅告警抑制，缺了不影响运行
    pass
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


# 共享 keep-alive 连接池(减少同域重复握手); 缺 _net.py 时退化为原 requests 行为
try:
    import _net
except Exception:
    class _net(object):   # 兜底：懒导入 requests，单文件搬走也能跑
        get = staticmethod(lambda *a, **k: __import__('requests').get(*a, **k))
        post = staticmethod(lambda *a, **k: __import__('requests').post(*a, **k))
        head = staticmethod(lambda *a, **k: __import__('requests').head(*a, **k))
        request = staticmethod(lambda *a, **k: __import__('requests').request(*a, **k))


class Spider(_BaseSpider):
    host = 'https://www.dbku.tv'
    headers = {
        'User-Agent': ('Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 '
                       '(KHTML, like Gecko) Chrome/126.0.0.0 Safari/537.36'),
        'Referer': 'https://www.dbku.tv/',
        'Accept-Language': 'zh-CN,zh;q=0.9',
    }

    # 取自首页导航（/vodtype/{id}.html）
    categories = [
        ('1', '电影'), ('2', '连续剧'), ('3', '综艺'), ('4', '动漫'),
        ('13', '陆剧'), ('14', '台泰剧'), ('15', '日韩剧'), ('21', '短剧'),
    ]

    # ---- 筛选: 苹果CMS myui 的 /vodshow/{12段}.html 路由 ----
    # 实测(2026-10-23)段位: 0=分类id 1=地区 2=排序 3=剧情 4=语言 5=字母 8=页码 11=年份
    # 页码在 [8] 是拿 /vodshow/1--------7---.html(尾页) 对照出来的, 不是猜的
    SEG = {'area': 1, 'by': 2, 'class': 3, 'lang': 4, 'letter': 5, 'year': 11}
    SEG_KEY = {v: k for k, v in SEG.items()}
    SEG_NAME = {'area': '地区', 'by': '排序', 'class': '剧情',
                'lang': '语言', 'letter': '字母', 'year': '年份'}
    PAGE_SEG = 8
    PER_PAGE = 48
    # 站点静默忽略的值: 传与不传返回列表完全相同(连顺序都一样) → 下发就是死选项
    # by=时间 = 站点默认排序; year=2021 实测与基线 id 序列一致(2020/2022/2023 都正常)
    DEAD = {('by', '时间'), ('year', '2021')}

    def init(self, extend=""):
        # 播放结果缓存 + 集序链预取(秒切); _playcache 缺失时自动降级为原行为
        self._pc = PlayCache(ttl=300, maxsize=120) if PlayCache else None
        self._seq = SeqPrefetch(self._pc, max_inflight=2) if (SeqPrefetch and self._pc) else None
        try:
            self.host = (json.loads(extend).get('host') or self.host) if extend else self.host
        except Exception:
            pass
        self._flt_cache = {}     # ★ 别叫 self._filters, 会遮蔽同名方法
        self._flt_ts = 0

    # ---------------- 基础请求 ----------------
    def _net_mode(self):
        """探测宿主网络接口能力并缓存（各宿主 net 形态不一，绝不假设有 get()）。
        - 'req'      : 修狗TV / FongMi 新接口 RuntimeNet.req(url, {headers, timeout(ms)}) -> {code, content}
        - 'get'      : 老 FongMi net.get(url, headers, timeout) -> Response(.text)
        - 'requests' : 无 net（电脑桩 / 离线自测）
        """
        m = getattr(self, '_net_mode_cache', None)
        if m is not None:
            return m
        net = getattr(self, 'net', None)
        if net is not None and hasattr(net, 'req'):
            m = 'req'
        elif net is not None and hasattr(net, 'get'):
            m = 'get'
        else:
            m = 'requests'
        self._net_mode_cache = m
        return m

    def _get(self, url, timeout=15):
        """取文本，跨宿主兼容：net.req -> net.get -> requests，逐层回退。
        修狗TV 的 RuntimeNet 只有 req/json，没有 get（直接调 get 会 AttributeError
        并被上层 try 吞成「无内容」）；老 FongMi 只有 get；电脑桩两者皆无。
        """
        mode = self._net_mode()
        if mode == 'req':
            try:
                resp = self.net.req(url, {'headers': self.headers,
                                          'timeout': int(timeout * 1000)})
                if isinstance(resp, dict):
                    code = resp.get('code')
                    content = resp.get('content')
                    if isinstance(code, int) and 200 <= code < 300 and isinstance(content, str):
                        return content
                elif isinstance(resp, str):
                    return resp
                elif resp is not None and hasattr(resp, 'text'):
                    return resp.text
            except Exception:
                pass
        elif mode == 'get':
            try:
                r = self.net.get(url, headers=self.headers, timeout=timeout)
                if r is not None:
                    if hasattr(r, 'text'):
                        return r.text
                    if isinstance(r, str):
                        return r
            except Exception:
                pass
        # 新/老接口都不可用或失败 -> requests 兜底（离线自测、或宿主网络异常时）
        import requests
        r = _net.get(url, headers=self.headers, timeout=timeout, verify=False)
        r.encoding = 'utf-8'
        return r.text

    # ---------------- 首页 ----------------
    def homeContent(self, filter):
        result = {'class': [{'type_id': t, 'type_name': n} for t, n in self.categories]}
        _flt = None
        if filter:
            import concurrent.futures as _cf
            _flt = _cf.ThreadPoolExecutor(max_workers=1).submit(self._filters)
        try:
            result['list'] = self._parse_list(self._get(self.host + '/'))
        except Exception:
            result['list'] = []
        if _flt is not None:
            try:
                result['filters'] = _flt.result(timeout=12)
            except Exception:
                pass
        return result

    # ---------------- 筛选器 ----------------
    @staticmethod
    def _seg(url):
        """从 /vodshow/xxx.html 里取出 12 段并 unquote"""
        m = re.search(r'/vodshow/([^/?"]*)\.html', url or '')
        if not m:
            return None
        s = m.group(1).split('-')
        if len(s) < 12:
            return None
        return [urllib.parse.unquote(x) for x in s[:12]]

    def _url(self, tid, pg=1, ext=None):
        """按段位拼分类/筛选/分页 URL"""
        s = [''] * 12
        s[0] = str(tid)
        s[self.PAGE_SEG] = str(pg)
        if isinstance(ext, dict):
            for k, idx in self.SEG.items():
                v = ext.get(k)
                if v:
                    s[idx] = urllib.parse.quote(str(v), safe='')
        return '%s/vodshow/%s.html' % (self.host, '-'.join(s))

    def _pagecount(self, html, pg, n):
        """尾页链接的页码段就是总页数; 没有分页控件时按是否满页收敛"""
        mx = 0
        for m in re.finditer(r'href="([^"]*/vodshow/[^"]+\.html)"', html or ''):
            seg = self._seg(m.group(1))
            if seg and seg[self.PAGE_SEG].isdigit():
                mx = max(mx, int(seg[self.PAGE_SEG]))
        if mx:
            return mx
        return pg if n < self.PER_PAGE else pg + 1

    def _filters(self):
        """分类页的 myui-screen__list 就是站点自己的筛选面板, 直接照搬。
        各分类选项不同(电影有"警匪", 综艺没有) → 逐分类并发抓一次, 缓存 10 分钟。"""
        if self._flt_cache and time.time() - self._flt_ts < 600:
            return self._flt_cache
        box = {}

        def work(tid):
            try:
                html = self._get('%s/vodtype/%s.html' % (self.host, tid))
            except Exception:
                return
            groups = []
            for m in re.finditer(r'<ul class="myui-screen__list[^"]*"[^>]*>(.*?)</ul>', html, re.S):
                blk = m.group(1)
                gm = re.search(r'<li>\s*<a[^>]*class="[^"]*text-muted[^"]*"[^>]*>([^<]*)</a>', blk)
                gname = gm.group(1).strip() if gm else ''
                vals, key = [], ''
                for u, n in re.findall(r'<li>\s*<a[^>]*href="([^"]*)"[^>]*>([^<]*)</a>', blk):
                    n = n.strip()
                    seg = self._seg(u)
                    if not seg or not n or n == '全部':
                        continue
                    hit = [i for i, x in enumerate(seg) if i != 0 and x]
                    if len(hit) != 1:
                        continue
                    idx = hit[0]
                    key = self.SEG_KEY.get(idx, key)
                    if key is None or idx != self.SEG.get(key):
                        continue
                    if (key, n) in self.DEAD:
                        continue
                    vals.append({'n': n, 'v': n})
                if key and vals:
                    groups.append({'key': key, 'name': gname or self.SEG_NAME.get(key, key),
                                   'value': [{'n': '全部', 'v': ''}] + vals})
            if groups:
                box[tid] = groups

        tids = [t for t, _ in self.categories]
        ths = [threading.Thread(target=work, args=(t,), daemon=True) for t in tids]
        for t in ths:
            t.start()
        for t in ths:
            t.join(20)
        if box:
            self._flt_cache = box
            self._flt_ts = time.time()
        return self._flt_cache

    def homeVideoContent(self):
        try:
            return {'list': self._parse_list(self._get(self.host + '/'))}
        except Exception:
            return {'list': []}

    # ---------------- 列表解析 ----------------
    def _parse_list(self, html):
        """myui 卡片：a[href=/voddetail/{id}.html]，封面用 data-original(懒加载)。"""
        vods, seen = [], set()
        for m in re.finditer(r'<a\s[^>]*href="(/voddetail/(\d+)\.html)"[^>]*>(.*?)</a>',
                             html, re.S | re.I):
            tag, vid, blk = m.group(0), m.group(2), m.group(3)
            if vid in seen:
                continue
            seen.add(vid)

            name = ''
            tm = re.search(r'\stitle="([^"]{1,60})"', tag)
            if tm and tm.group(1).strip():
                name = tm.group(1).strip()
            if not name:
                tm = re.search(r'class="[^"]*(?:^|\s)title[^"]*"[^>]*>\s*([^<]{1,60})', blk)
                if tm:
                    name = tm.group(1).strip()
            if not name:
                tm = re.search(r'alt="([^"]{1,60})"', blk)
                if tm:
                    name = tm.group(1).strip()
            if not name:
                continue

            # myui 的封面挂在 <a> 自己的 data-original 上（懒加载），
            # 只从内部 <img> 取会全部落空 -> 列表页整屏没图。先取 a 开标签，再退回 img。
            pic = ''
            head = re.match(r'<a\s[^>]*>', tag)
            if head:
                hm = re.search(r'(?:data-original|data-src|data-echo|data-lazy-src|src)="([^"]+)"',
                               head.group(0))
                if hm and not re.search(r'(loading\.png|load\.gif|placeholder|nopic|logo)',
                                        hm.group(1), re.I):
                    pic = hm.group(1)
            if not pic:
                for im in re.finditer(r'<img[^>]+(?:data-original|data-src|src)="([^"]+)"', blk):
                    if re.search(r'(loading\.png|load\.gif|placeholder|nopic)', im.group(1), re.I):
                        continue
                    pic = im.group(1)
                    break

            remark = ''
            rm = re.search(r'class="[^"]*(?:pic-tag|pic-text|remarks|subtitle|note)[^"]*"[^>]*>\s*([^<]{1,40})', blk)
            if rm:
                remark = re.sub(r'\s+', ' ', rm.group(1)).strip()
            if not remark:
                txt = re.sub(r'\s+', ' ', re.sub(r'<[^>]+>', ' ', blk)).strip()
                remark = txt.replace(name, '', 1).strip()[:26]

            vods.append({'vod_id': vid, 'vod_name': name,
                         'vod_pic': _pg_img_wrap(self._fix(pic)), 'vod_remarks': remark})
        return vods

    def _fix(self, u):
        if not u:
            return ''
        if u.startswith('//'):
            return 'https:' + u
        if u.startswith('http'):
            return u
        return self.host + '/' + u.lstrip('/')

    # ---------------- 分类 ----------------
    def categoryContent(self, tid, pg, filter, extend):
        pg = int(pg) if str(pg).isdigit() and int(pg) > 0 else 1
        # 统一走 /vodshow/{12段}.html: 这样筛选和翻页能叠加(旧的 /vodtype/ 带不了筛选参数)
        try:
            html = self._get(self._url(tid, pg, extend if isinstance(extend, dict) else None))
            vods = self._parse_list(html)
        except Exception:
            return {'list': [], 'page': pg}
        pc = self._pagecount(html, pg, len(vods))
        return {'list': vods, 'page': pg, 'pagecount': pc,
                'limit': self.PER_PAGE, 'total': self.PER_PAGE * pc}

    # ---------------- 详情 ----------------
    def detailContent(self, ids):
        vid = ids[0] if isinstance(ids, list) else ids
        try:
            html = self._get('%s/voddetail/%s.html' % (self.host, vid))
        except Exception:
            return {'list': []}

        def meta(*labels):
            for lb in labels:
                m = re.search(r'%s[:：]\s*(?:<[^>]+>)*\s*([^<]{1,80})' % lb, html)
                if m and m.group(1).strip():
                    # 站点字段常带尾随全角/半角逗号（如「陆剧，」），统一清掉
                    return m.group(1).strip().strip('，,、 ')
            return ''

        name = ''
        for pat in (r'<h1[^>]*class="[^"]*title[^"]*"[^>]*>(.*?)</h1>',
                    r'<h1[^>]*>(.*?)</h1>'):
            t = re.search(pat, html, re.S)
            if t:
                seg = re.sub(r'<span[^>]*>.*?</span>', '', t.group(1), flags=re.S)
                name = re.sub(r'<[^>]+>', '', seg).strip()
                if name:
                    break
        if not name:
            name = meta('片名', '名称')

        pic = ''
        for im in re.finditer(r'<img[^>]+data-original="([^"]+)"', html):
            if re.search(r'(loading\.png|load\.gif|placeholder)', im.group(1), re.I):
                continue
            pic = im.group(1)
            break

        # myui 播放区：id="playlist{n}" 内 <a href="/vodplay/{id}-{sid}-{n}.html">
        # 线路名：<a href="#playlist{n}" data-toggle="tab">名称</a>
        from_map = {}
        for m in re.finditer(r'<a[^>]+href="#playlist(\d+)"[^>]*>([^<]{1,20})</a>', html):
            from_map[m.group(1)] = m.group(2).strip()

        from_list, url_list = [], []
        for m in re.finditer(r'id="playlist(\d+)"(.*?)(?=id="playlist\d+"|\Z)', html, re.S):
            sid, blk = m.group(1), m.group(2)
            eps = re.findall(r'href="/vodplay/\d+-\d+-(\d+)\.html"[^>]*>\s*([^<]{1,30})\s*</a>', blk)
            if not eps:
                continue
            url_list.append('#'.join('%s$%s-%s-%s' % (t.strip(), vid, sid, n) for n, t in eps))
            # 该站详情页未渲染线路切换 tab（仅单一线路），故给一个固定可读名
            from_list.append(from_map.get(sid, '独播源'))

        if self._seq is not None:
            for _ln, _uu in zip(from_list, url_list):
                _chain = [x.split('$', 1)[1] if '$' in x else x for x in _uu.split('#')]
                if _chain:
                    self._seq.add_chain(_ln, _chain)
                    self._seq.schedule_next(self._playerContent_raw, _ln, _chain[0])
        return {'list': [{
            'vod_id': vid, 'vod_name': name, 'vod_pic': _pg_img_wrap(self._fix(pic)),
            'type_name': meta('类型', '分类', '影片类型'),
            'vod_year': meta('年份', '年代', '上映'),
            'vod_area': meta('地区', '国家', '产地'),
            'vod_remarks': meta('更新', '状态', '备注', '连载'),
            'vod_actor': meta('主演', '演员'),
            'vod_director': meta('导演'),
            'vod_content': self._desc(html),
            'vod_play_from': '$$$'.join(from_list),
            'vod_play_url': '$$$'.join(url_list),
        }]}

    def _desc(self, html):
        # 站点简介在 <span class="sketch content">…</span>。
        # 旧写法用 content 泛匹配，会先命中封面容器 myui-vodlist__thumb，抓到空串。
        m = re.search(r'<span[^>]*class="[^"]*\bsketch\b[^"]*"[^>]*>(.*?)</span>', html, re.S)
        if not m:
            m = re.search(r'class="[^"]*(?:sketch|desc|intro|blurb)[^"]*"[^>]*>(.*?)</(?:div|p|span)>',
                          html, re.S)
        if not m:
            return ''
        txt = re.sub(r'\s+', ' ', re.sub(r'<[^>]+>', '', m.group(1))).strip()
        # 去掉站点塞进简介的「《片名》线上看，共N集，《片名》简介:」模板前缀
        if len(txt) > 40:
            txt = re.sub(r'^.*?(?:简介|剧情)[:：]\s*', '', txt, count=1).strip()
        return txt[:300]

    # ---------------- 搜索 ----------------
    def searchContent(self, key, quick, pg='1'):
        kw = urllib.parse.quote(str(key))
        url = '%s/vodsearch/-------------.html?wd=%s' % (self.host, kw)
        if str(pg).isdigit() and int(pg) > 1:
            url += '&page=%s' % pg
        try:
            return {'list': self._parse_list(self._get(url)), 'page': int(pg)}
        except Exception:
            return {'list': [], 'page': int(pg)}

    # ---------------- 播放 ----------------
    def _playerContent_raw(self, flag, id, vipFlags=None):
        """id 形如 {vid}-{sid}-{n}"""
        # 部分壳(OK影视/FongMi)会把整个选集条目 "名称$token" 直接传给 playerContent
        # (播放内核兼容性测试实测), 不剥集名前缀会解析失败; 仅当 "$" 前是纯集名时才剥,
        # 防止误伤 token 内部合法含 $ 的 URL(前缀含 /:?&= 等 URL 特征则不剥)。
        _ep_raw = str(id or '')
        if '$' in _ep_raw:
            _ep_h, _ep_t = _ep_raw.rsplit('$', 1)
            if _ep_h and len(_ep_h) <= 40 and not any(_c in _ep_h for _c in '/:?&='):
                id = _ep_t
        url = '%s/vodplay/%s.html' % (self.host, id)
        result = {'parse': 0, 'playUrl': '', 'url': url, 'header': self.headers}
        try:
            html = self._get(url)
            m = re.search(r'var\s+(?:player_data|player_aaaa|mac_url)\s*=\s*(\{.*?\})\s*</script>',
                          html, re.S)
            if not m:
                m = re.search(r'var\s+(?:player_data|player_aaaa)\s*=\s*(\{.*?\});', html, re.S)
            if m:
                try:
                    data = json.loads(m.group(1))
                except Exception:
                    data = None
                if data:
                    enc = int(data.get('encrypt', 0) or 0)
                    play = self._decode(data.get('url', ''), enc)
                    if play:
                        if re.search(r'\.(m3u8|mp4|flv)(\?|$)', play, re.I):
                            result.update({'parse': 0, 'url': play})
                        else:
                            result.update({'parse': 1, 'url': play})
        except Exception:
            pass
        return result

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


    @staticmethod
    def _decode(u, enc):
        """苹果CMS 播放地址解码（同模板编码顺序不一，多路径尝试取 http 开头者）。"""
        if not u:
            return ''
        try:
            mode = int(enc or 0)
        except Exception:
            mode = 0
        if mode == 0:
            return u
        cands = []

        def add(s):
            if s and s not in cands:
                cands.append(s)

        def b64(s):
            # 非法 base64（明文 URL / 垃圾串）必须吞掉异常，否则整个解码抛错 -> 播放解析失败
            try:
                return base64.b64decode(s + '=' * (-len(s) % 4)).decode('utf-8', 'ignore')
            except Exception:
                return ''

        # 按 encrypt 精确分支优先（参考同类实现 mode 0/1/2/3）
        if mode == 1:
            add(urllib.parse.unquote(u))
        elif mode == 2:
            _d = b64(u)
            add(urllib.parse.unquote(_d))
            add(_d)
        elif mode == 3:
            _t = u[8:] if len(u) > 16 else u
            _d = b64(_t)
            add(_d[8:-8] if len(_d) > 16 else _d)

        # 多路径兜底：模板编码顺序不一，覆盖 enc=2 的 base64 套 urlencode 等真实形态
        for pre in (u, urllib.parse.unquote(u)):
            for raw in (pre, b64(pre)):
                if not raw:
                    continue
                add(urllib.parse.unquote(raw))
                add(raw)
        try:
            add(urllib.parse.unquote(b64(urllib.parse.unquote(u))))
        except Exception:
            pass
        add(u)
        for s in cands:
            if s.startswith('http'):
                return s
        return u

    def isVideoFormat(self, url):
        return bool(re.search(r'\.(m3u8|mp4|flv)', url, re.I))

    def manualVideoCheck(self):
        return False

    def localProxy(self, param):
        return None

    def destroy(self):
        pass

if __name__ == '__main__':
    pass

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
_LQ_DISK_CACHE = _lq_os.path.join(_lq_tempfile.gettempdir(), 'lq_cache_a5cfe068.json')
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

# ----------------------------------------------------------------------------
# 本地海报代理（大图缩略 + 300 条 LRU，代理异常自动回退原 URL）
# ----------------------------------------------------------------------------
import base64 as _pg_b64
import collections as _pg_collections
import re as _pg_re
import threading as _pg_threading
import urllib.parse as _pg_uparse
import urllib.request as _pg_ureq
try:
    from http.server import BaseHTTPRequestHandler as _PG_BHR
    from socketserver import ThreadingTCPServer as _PG_TTS
    _PG_HAS_PX = True
except Exception:
    _PG_BHR = object
    _PG_TTS = None
    _PG_HAS_PX = False

_PG_IMG_DIRECT_MAX = 262144
_PG_IMG_W = 400
_PG_IMG_CACHE = _pg_collections.OrderedDict()
_PG_IMG_LOCK = _pg_threading.Lock()
_PG_IMG_CACHE_MAX = 300
_PG_PX_LOCK = _pg_threading.Lock()
_PG_PX_PORT = 0
_PG_IMG_UA = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 Chrome/131.0.0.0 Safari/537.36"


def _pg_img_unwrap(u):
    if u.lower().startswith(("https://wsrv.nl/?url=", "http://wsrv.nl/?url=")):
        try:
            inner = (_pg_uparse.parse_qs(_pg_uparse.urlparse(u).query).get("url") or [""])[0]
            if inner:
                return inner if inner.startswith(("http://", "https://")) else "https://" + inner
        except Exception:
            pass
    return u


def _pg_img_wsrv(orig):
    return "https://wsrv.nl/?url=" + _pg_uparse.quote(_pg_re.sub(r"^https?://", "", orig), safe="") + "&w=%d&output=jpg&q=70" % _PG_IMG_W


def _pg_img_fetch(u):
    orig = _pg_img_unwrap(u)
    hd = {"User-Agent": _PG_IMG_UA, "Accept": "image/avif,image/webp,image/apng,image/*,*/*;q=0.8"}
    r = _pg_ureq.urlopen(_pg_ureq.Request(orig, headers=hd), timeout=8)
    data = r.read()
    ct = (r.headers.get("Content-Type") or "").split(";")[0].strip().lower()
    is_img = (ct.startswith("image/") or data[:3] == b"\xff\xd8\xff"
              or data[:4] == b"\x89PNG" or data[:4] == b"RIFF")
    if not is_img or not data:
        raise RuntimeError("not image")
    if ct == "image/jpeg" and len(data) <= _PG_IMG_DIRECT_MAX:
        return "image/jpeg", data
    try:
        r2 = _pg_ureq.urlopen(_pg_ureq.Request(_pg_img_wsrv(orig), headers=hd), timeout=10)
        d2 = r2.read()
        if d2 and d2[:2] == b"\xff\xd8":
            return "image/jpeg", d2
    except Exception:
        pass
    return (ct or "image/jpeg"), data


def _pg_img_cache_get(u):
    with _PG_IMG_LOCK:
        v = _PG_IMG_CACHE.get(u)
        if v is not None:
            _PG_IMG_CACHE.move_to_end(u)
        return v


def _pg_img_cache_put(u, v):
    with _PG_IMG_LOCK:
        _PG_IMG_CACHE[u] = v
        _PG_IMG_CACHE.move_to_end(u)
        while len(_PG_IMG_CACHE) > _PG_IMG_CACHE_MAX:
            _PG_IMG_CACHE.popitem(last=False)


def _pg_px_handler():
    class _H(_PG_BHR):
        protocol_version = "HTTP/1.1"

        def log_message(self, *a):
            pass

        def do_GET(self):
            try:
                pr = _pg_uparse.urlparse(self.path)
                q = _pg_uparse.parse_qs(pr.query)
                if pr.path != "/i" or not q.get("u"):
                    body = b"img proxy"
                    self.send_response(200)
                    self.send_header("Content-Type", "text/plain")
                    self.send_header("Content-Length", str(len(body)))
                    self.end_headers()
                    self.wfile.write(body)
                    return
                u = _pg_b64.urlsafe_b64decode(q["u"][0] + "=" * (-len(q["u"][0]) % 4)).decode("utf-8")
                hit = _pg_img_cache_get(u)
                if hit is None:
                    try:
                        hit = _pg_img_fetch(u)
                        _pg_img_cache_put(u, hit)
                    except Exception:
                        hit = None
                if not hit:
                    self.send_response(302)
                    self.send_header("Location", _pg_img_wsrv(_pg_img_unwrap(u)))
                    self.send_header("Content-Length", "0")
                    self.end_headers()
                    return
                ct, data = hit
                self.send_response(200)
                self.send_header("Content-Type", ct)
                self.send_header("Content-Length", str(len(data)))
                self.send_header("Cache-Control", "public, max-age=604800")
                self.send_header("Access-Control-Allow-Origin", "*")
                self.end_headers()
                self.wfile.write(data)
            except Exception:
                try:
                    self.send_response(500)
                    self.send_header("Content-Length", "0")
                    self.end_headers()
                except Exception:
                    pass
    return _H


def _pg_px_start():
    global _PG_PX_PORT
    with _PG_PX_LOCK:
        if _PG_PX_PORT:
            return _PG_PX_PORT
        if not _PG_HAS_PX:
            return 0
        try:
            srv = _PG_TTS(("127.0.0.1", 0), _pg_px_handler())
            srv.daemon_threads = True
            srv.allow_reuse_address = True
            _PG_PX_PORT = srv.server_address[1]
            _pg_threading.Thread(target=srv.serve_forever, daemon=True).start()
        except Exception:
            _PG_PX_PORT = 0
        return _PG_PX_PORT


def _pg_img_wrap(url):
    u = str(url or "").strip()
    if not u or "127.0.0.1" in u:
        return u
    try:
        p = _pg_px_start()
        if not p:
            return u
        key = _pg_b64.urlsafe_b64encode(u.encode("utf-8")).decode("ascii")
        return "http://127.0.0.1:%d/i?u=%s" % (p, key)
    except Exception:
        return u
