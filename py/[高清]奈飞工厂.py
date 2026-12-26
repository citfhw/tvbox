# -*- coding: utf-8 -*-
# 奈飞工厂  TVBox 蜘蛛
# MacCMS v10 + 短视主题 dsn2：列表走 POST /index.php/ds_api/vod（type+page）
# 播放地址在播放页 player_aaaa（encrypt=2：unescape->base64->unescape 明文 m3u8）
# 域名：不写死，从发布页 https://nfgc.tv/ 动态取域名池，主域名优先。
# ★ 实测铁律：发布页给的是 www.netflixgc.*，但它 301 跳裸域且**丢掉路径**，
#   POST /index.php/ds_api/vod 会被重定向成 GET，返回 17 字节主题签名 → 接口全废。
#   所以真可用的是裸域 netflixgc.tv；探活必须打 POST 接口认 code==1，不能只看首页 200。
import re
import json
import base64
import time
import threading
import urllib.parse
import requests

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
# 发布页（extend 可用 nav= 覆盖）
NAV = 'https://nfgc.tv/'
# 静态兜底池：发布页抓不到时用（顺序即优先级）
HOSTS = [
    'https://netflixgc.tv', 'https://netflixgc.net', 'https://netflixgc.me',
    'https://netflixgc.org', 'https://netflixgc.cc',
    'https://www.netflixgc.com',
]
# 只认这两种牌子，别把发布页里的 lanzouw / telegram / 统计外链收进来
DOM_RE = re.compile(r'\b((?:www\.)?(?:netflixgc|nfgc)\.(?:tv|net|org|cc|me|com|co|xyz|info))\b', re.I)
_NAV_CACHE = {'ts': 0, 'hosts': []}

# 共享 keep-alive 连接池(减少同域重复握手); 缺 _net.py 时退化为原 requests 行为
try:
    import _net
except Exception:
    class _net(object):   # 兜底：懒导入 requests，单文件搬走也能跑
        get = staticmethod(lambda *a, **k: __import__('requests').get(*a, **k))
        post = staticmethod(lambda *a, **k: __import__('requests').post(*a, **k))
        head = staticmethod(lambda *a, **k: __import__('requests').head(*a, **k))
        request = staticmethod(lambda *a, **k: __import__('requests').request(*a, **k))


class Spider(Spider):
    def getName(self):
        return '奈飞工厂'

    def init(self, extend=''):
        self.host = HOSTS[0]
        self.nav = NAV
        self.headers = {
            'User-Agent': 'Mozilla/5.0 (iPhone; CPU iPhone OS 17_0 like Mac OS X) AppleWebKit/605.1.15 (KHTML, like Gecko) Version/17.0 Mobile/15E148 Safari/604.1',
            'Referer': self.host + '/',
        }
        self._cats = None
        self._fail = 0          # 连续空响应计数
        self._refreshed = 0     # 上次重解析发布页的时间戳
        # extend 支持: 裸 URL / dict / JSON 串 / "host=https://x" / "nav=https://x"
        e = extend
        if isinstance(e, (bytes, bytearray)):
            try:
                e = e.decode('utf-8', 'ignore')
            except Exception:
                e = ''
        if isinstance(e, str) and e.strip().startswith('{'):
            try:
                e = json.loads(e)
            except Exception:
                pass
        if isinstance(e, str) and e.strip().startswith('http'):
            self._set_host(e.strip())
        else:
            if isinstance(e, dict):
                h = str(e.get('host') or '')
                n = str(e.get('nav') or '')
                if n.startswith('http'):
                    self.nav = n.rstrip('/') + '/'
                if h.startswith('http'):
                    self._set_host(h)
                    return
            elif isinstance(e, str):
                mn = re.search(r'\bnav\s*[=:]\s*["\']?(https?://[^\s"\',;]+)', e)
                if mn:
                    self.nav = mn.group(1).rstrip('/') + '/'
                mh = re.search(r'\bhost\s*[=:]\s*["\']?(https?://[^\s"\',;]+)', e)
                if mh:
                    self._set_host(mh.group(1))
                    return
            # ★ 懒加载：_pick_host() 要抓发布页 + 逐域探活（实测 8.3s），而 TVBox 启动
            #   会对每个源跑 init。改为首次请求时才解析（_ensure_host）。
            self._host_ready = False

    # ---------- 域名池：发布页动态解析 + 主域优先 ----------

    def _nav_hosts(self):
        """抓发布页取域名池。
        页面分两块：『回家主地址』= 站点主域(优先)，『防走失地址』= 备用。
        只收 netflixgc/nfgc 两种牌子，外链(蓝奏云/telegram/统计)一律丢弃。
        """
        now = time.time()
        if _NAV_CACHE['hosts'] and now - _NAV_CACHE['ts'] < 600:
            return list(_NAV_CACHE['hosts'])
        hosts, seen = [], set()

        def add(u):
            u = u.strip().rstrip('/')
            if u and u not in seen:
                seen.add(u)
                hosts.append(u)

        try:
            # ★2026-12-19 核验提速: 发布页 12s -> 4s。该页是小 HTML, 健康时 1s 内返回;
            #   12s 只在发布页半死时白等, 直接撞穿核验 10s 预算判 fail。超时静默降级到下方静态 HOSTS。
            r = _net.get(self.nav, headers={
                'User-Agent': self.headers['User-Agent']}, timeout=4)
            r.encoding = r.apparent_encoding or 'utf-8'
            t = r.text
            # 主区块优先：按「回家主地址」标题之后的块先收
            pri, sec = t, ''
            m = re.search(r'回家[^<]{0,6}主地址', t)
            if m:
                pri, sec = t[m.end():], t[:m.start()]
            for seg in (pri, sec):
                for dm in DOM_RE.findall(seg):
                    add('https://' + dm.lower())
        except Exception:
            pass
        if hosts:
            _NAV_CACHE['ts'] = now
            _NAV_CACHE['hosts'] = list(hosts)
        return hosts

    def _candidates(self):
        """导航池 → 每域补裸域变体 → 静态兜底。
        ★ 必须补裸域：www.netflixgc.* 是 301 壳，真服务在裸域上。"""
        out, seen = [], set()

        def add(u):
            if u and u not in seen:
                seen.add(u)
                out.append(u)

        for h in self._nav_hosts():
            add(h)
            add(re.sub(r'^(https?://)www\.', r'\1', h))   # 裸域变体
        for h in HOSTS:
            add(h)
            add(re.sub(r'^(https?://)www\.', r'\1', h))
        return out

    def _ok(self, host, timeout=8):
        """探活：**必须打 POST 业务接口**，code==1 且有数据才算活。
        只看首页 200 会被『www 跳转壳』和『停用通知页』骗过去。"""
        try:
            r = _net.post(host + '/index.php/ds_api/vod',
                              data={'type': '1', 'page': '1'},
                              headers={'User-Agent': self.headers['User-Agent'],
                                       'Referer': host + '/'},
                              timeout=timeout, verify=False)
            if r.status_code != 200:
                return False
            j = r.json()
            return int(j.get('code', 0)) == 1 and len(j.get('list') or []) > 0
        except Exception:
            return False

    def _race(self, urls, per=6, deadline=2.8):
        # ★2026-12-02 提速: deadline 改成**整轮总预算**。原来每批各给 10s, 候选有 14 个、
        #   要排 4 批 → 首次搜索实测 23.8s。壳的自动换源会并发搜全站, 一个慢站就能把
        #   播放等待拉到 20s+。现在 per=6 + 全程 4.5s 封顶, 超时交给 cands[0] 兜底
        #   (发布页主域, 本来就是优先级最高的那个); 探活超时也从 7s 收到 4s(健康接口 1s 内)。
        _end = time.time() + deadline
        """分批并发，但**批内按候选顺序取第一个成功**——不能谁先返回谁赢，
        否则会跳过优先级更高的备用域，直接落到兜底域上。"""
        for i in range(0, len(urls), per):
            batch = urls[i:i + per]
            res = {}

            def work(u):
                res[u] = self._ok(u, 4)

            ths = [threading.Thread(target=work, args=(u,), daemon=True) for u in batch]
            for t in ths:
                t.start()
            dl = _end
            for t in ths:                       # 整批并发，限时等齐
                t.join(max(0.1, dl - time.time()))
            for u in batch:                     # 按序取，不看谁先回
                if res.get(u):
                    return u
        return ''

    def _pick_host(self):
        """主域优先：先并发探『主域 + 它的裸域』，主域活就用主域。
        不搞『全并发谁先到谁赢』：那会随机落到备用镜像上。"""
        cands = self._candidates()
        if not cands:
            return ''
        # 主域与其裸域并发探（www 常是 301 壳，裸域才是真服务）
        head = cands[:2]
        res = {}

        def work(u):
            # ★2026-12-02: 探活 4s → 2.5s。实测健康站点 POST /index.php/ds_api/vod
            #   都在 1s 内返回；4s 只会在域名半死时白等（换源场景每个站都要 init 一次）。
            res[u] = self._ok(u, 2.5)

        ths = [threading.Thread(target=work, args=(u,), daemon=True) for u in head]
        for t in ths:
            t.start()
        for t in ths:
            t.join()
        for u in head:                  # 按优先级取，不按返回先后
            if res.get(u):
                return u
        return self._race(cands[2:]) or cands[0]   # deadline 已收到 2.8s

    def _set_host(self, h):
        self.host = str(h).rstrip('/')
        self.headers['Referer'] = self.host + '/'
        self._host_ready = True

    def _ensure_host(self):
        """首次请求前才解析真域名（发布页取域 + 探活），幂等。

        ★ 必须在拼 URL 之前调用：self.host 参与 URL 拼接，
          若先拼后解析，就会把请求打到默认域上。
        """
        if getattr(self, '_host_ready', False):
            return self.host
        self._host_ready = True           # 先置位，防重入
        try:
            alive = self._pick_host()
            if alive:
                self._set_host(alive)
        except Exception:
            pass
        return self.host

    def _refresh(self):
        """运行中整站超时：重解析发布页换域（冷却 120s）。"""
        now = time.time()
        if now - self._refreshed < 120:
            return False
        self._refreshed = now
        _NAV_CACHE['ts'] = 0             # 强制重抓发布页
        try:
            alive = self._pick_host()
        except Exception:
            alive = ''
        if alive and alive != self.host:
            self._set_host(alive)
            return True
        return False

    def _swap(self, url):
        """把 URL 里的旧域换成当前域：换域后已缓存的 id(绝对播放页 URL)仍可用。"""
        try:
            return re.sub(r'^https?://[^/]+', self.host, url)
        except Exception:
            return url

    def _get(self, url, **kw):
        try:
            r = _net.get(url, headers=self.headers, timeout=20, **kw)
            r.raise_for_status()
            if r.text:
                self._fail = 0
            return r
        except Exception:
            self._fail += 1
            if self._fail >= 3 and self._refresh():
                r = _net.get(self._swap(url), headers=self.headers, timeout=20, **kw)
                r.raise_for_status()
                self._fail = 0
                return r
            raise

    def _post_api(self, data):
        url = self.host + '/index.php/ds_api/vod'
        try:
            r = _net.post(url, data=data, headers=self.headers, timeout=20)
            r.raise_for_status()
            j = r.json()
            self._fail = 0
            return j
        except Exception:
            self._fail += 1
            if self._fail >= 3 and self._refresh():
                r = _net.post(self.host + '/index.php/ds_api/vod', data=data,
                                  headers=self.headers, timeout=20)
                r.raise_for_status()
                self._fail = 0
                return r.json()
            raise

    @staticmethod
    def _norm_pic(pic, host=''):
        """封面归一：解开 image.baidu.com 图片代理（返回 0 字节，TV 端加载不出），
        直连被代理包裹的真图；相对地址补成绝对。"""
        if not pic:
            return ''
        pic = pic.strip()
        if 'image.baidu.com/search/down' in pic:
            m = re.search(r'url=([^&]+)', pic)
            if m:
                try:
                    inner = urllib.parse.unquote(m.group(1))
                    if inner.startswith('http'):
                        return inner
                except Exception:
                    pass
        if pic.startswith('//'):
            pic = 'https:' + pic
        elif pic.startswith('/') and host:
            pic = host.rstrip('/') + pic
        return pic

    @staticmethod
    def _strip(s):
        return re.sub(r'<[^>]+>', '', s or '').strip()

    def _api_vod(self, tid, pg, extend=None):
        data = {'type': tid, 'page': pg}
        for k in ('class', 'area', 'year', 'lang', 'letter', 'by'):
            v = (extend or {}).get(k)
            if v:
                data[k] = v
        data = self._post_api(data)
        if int(data.get('code', 0)) != 1:
            return [], 0, 1
        vods = []
        seen = set()
        for v in data.get('list') or []:
            vid = str(v.get('vod_id'))
            if not vid or vid in seen:
                continue
            seen.add(vid)
            tag = self._strip(v.get('vod_tag'))
            score = (v.get('vod_score') or '').strip()
            remark = tag
            if score:
                remark = (remark + ' ' if remark else '') + score + '分'
            vods.append({
                'vod_id': vid,
                'vod_name': (v.get('vod_name') or '').strip(),
                'vod_pic': self._norm_pic(v.get('vod_pic') or '', self.host),
                'vod_remarks': remark,
            })
        return vods, int(data.get('pagecount') or 1), int(data.get('page') or pg)

        # 实测(2026-10-23)站点静默/无内容的值, 下发就是死选项:
    #   area=中国 → 0 条(站点实际用"大陆"), by=按最新 → 与不传完全相同(默认就是按最新)
    DEAD_VAL = {('area', '中国'), ('by', '按最新')}

    def _filters(self, tid):
        try:
            html = _net.get(self.host + '/vodshow/%s-----------.html' % tid,
                            headers=self.headers, timeout=1.5).text
        except Exception:
            html = ''
        groups = re.findall(r'<div class="filter-text bj cor5"><span>([^<]+)</span></div><ul class="swiper-wrapper">(.*?)</ul>', html, re.S)
        fs = []
        for name, ul in groups:
            if name in ('频道',):
                continue
            opts = re.findall(r'data-type="(\w+)" data-val="([^"]*)"[^>]*><a[^>]*>([^<]+)</a>', ul)
            if not opts:
                continue
            key = opts[0][0]
            vals = [{'n': '全部', 'v': ''}]
            seen = {'全部'}
            for _, val, label in opts:
                label = label.strip()
                if label and label not in seen and (key, label) not in self.DEAD_VAL:
                    seen.add(label)
                    vals.append({'n': label, 'v': val})
            if len(vals) > 1:
                fs.append({'key': key, 'name': name, 'value': vals})
        fs.append({'key': 'by', 'name': '排序', 'value': [
            {'n': '按最热', 'v': 'hits'}, {'n': '按评分', 'v': 'score'}]})
        return fs

    def homeContent(self, filter=False):
        self._ensure_host()   # 懒加载: 首次请求前才解析真域名
        cats = [
            {'type_id': '1', 'type_name': '电影'},
            {'type_id': '2', 'type_name': '连续剧'},
            {'type_id': '23', 'type_name': '综艺'},
            {'type_id': '24', 'type_name': '纪录片'},
            {'type_id': '3', 'type_name': '漫剧'},
        ]
        import concurrent.futures as _cf
        ex = _cf.ThreadPoolExecutor(max_workers=len(cats) + 1)
        f_vod = ex.submit(self._api_vod, '1', 1)
        fmap = ({c['type_id']: ex.submit(self._filters, c['type_id']) for c in cats}
                if filter else {})
        vods, _, _ = f_vod.result(timeout=6)
        self._home_list = list(vods[:20])
        ret = {'class': cats, 'list': self._home_list}
        if filter:
            filters = {}
            for tid, fut in fmap.items():
                try:
                    filters[tid] = fut.result(timeout=4)
                except Exception:
                    pass
            if filters:
                ret['filters'] = filters
        ex.shutdown(wait=False)
        return ret

    def homeVideoContent(self):
        # TVBox 首屏二次回调：直接复用 homeContent 已拉到的列表，不发第二次网络。
        vods = getattr(self, '_home_list', None)
        if vods is None:
            self._ensure_host()
            vods, _, _ = self._api_vod('1', 1)
        return {'list': list(vods[:20])}

    def categoryContent(self, tid, pg, filter, extend):
        self._ensure_host()   # 懒加载: 首次请求前才解析真域名
        pg = int(pg) if str(pg).isdigit() and int(pg) > 0 else 1
        vods, pagecount, page = self._api_vod(tid, pg, extend or {})
        return {'list': vods, 'page': page, 'pagecount': pagecount, 'limit': 40, 'total': 999999}

    def detailContent(self, ids):
        self._ensure_host()   # 懒加载: 首次请求前才解析真域名
        vid = ids[0]
        html = self._get(self.host + '/voddetail/%s.html' % vid).text
        m = re.search(r'<h3 class="slide-info-title[^"]*"[^>]*>([^<]+)</h3>', html)
        title = (m.group(1).strip() if m else '') or '未知'
        m = re.search(r'<div class="detail-pic">.*?data-src="([^"]+)"', html, re.S)
        pic = self._norm_pic(m.group(1) if m else '', self.host)
        m = re.search(r'id="height_limit"[^>]*>(.*?)</div>', html, re.S)
        desc = self._strip(m.group(1)) if m else ''
        m = re.search(r'<span class="slide-info-remarks cor5">([^<]{1,40})<', html)
        remarks = (m.group(1).strip() if m else '')
        tabs = re.findall(r'<a class="swiper-slide"><i class="fa ds-dianying"></i>&nbsp;([^<]+)<span', html)
        boxes = re.findall(r'<div class="anthology-list-box[^"]*">(.*?)</ul>', html, re.S)
        play_from, play_url = [], []
        for i, box in enumerate(boxes):
            eps = re.findall(r'href="(/vodplay/\d+-\d+-\d+\.html)"[^>]*>([^<]+)<', box)
            if not eps:
                continue
            name = self._strip(tabs[i]) if i < len(tabs) else '线路%d' % (i + 1)
            # 真实取源(2026-11-28): 该站"线路1"实测 v.fengbao14.com = 暴风资源
            if name in ("线路1", "线路 1"):
                name = "暴风资源"
            play_from.append(name)
            play_url.append('#'.join('%s$%s' % (label.strip(), self.host + href) for href, label in eps))
        vod = {
            'vod_id': vid,
            'vod_name': title,
            'vod_pic': pic,
            'vod_content': desc,
            'vod_remarks': remarks,
            'vod_play_from': '$$$'.join(play_from),
            'vod_play_url': '$$$'.join(play_url),
        }
        return {'list': [vod]}

    def searchContent(self, key, quick, pg='1'):
        self._ensure_host()   # 懒加载: 首次请求前才解析真域名
        pg = int(pg) if str(pg).isdigit() and int(pg) > 0 else 1
        if pg > 1:
            return {'list': [], 'page': pg, 'pagecount': pg, 'limit': 0, 'total': 0}
        # ① 站点 suggest 接口 (2026-12-02 实测: 搜索页 /vodsearch/{key}--- 已改版失效,
        #    无论 UTF-8 还是 GBK 编码都回 0 条; 只有 ajax/suggest 还能出结果, 0.1~0.4s。
        #    注意 total 字段恒为 0 不可信, 一律以 list 长度为准。)
        try:
            su = self.host + '/index.php/ajax/suggest?mid=1&wd=' + urllib.parse.quote(key)
            sj = self._get(su).json()
            sl = sj.get('list') or []
            vods = [{
                'vod_id': str(x.get('id')),
                'vod_name': (x.get('name') or '').strip(),
                'vod_pic': self._norm_pic(x.get('pic') or '', self.host),
                'vod_remarks': '',
            } for x in sl if x.get('id') and x.get('name')]
            if vods:
                return {'list': vods, 'page': 1, 'pagecount': 1,
                        'limit': len(vods), 'total': len(vods)}
        except Exception:
            pass
        # ② 旧页面解析 (站点若恢复 /vodsearch/ 路径仍可用)
        url = self.host + '/vodsearch/%s----------%d---.html' % (urllib.parse.quote(key), pg)
        html = self._get(url).text
        vods, seen = [], set()
        for m in re.finditer(r'<a[^>]*href="(/voddetail/(\d+)\.html)"[^>]*>\s*<h3 class="slide-info-title[^"]*"[^>]*>([^<]+)</h3>', html):
            vid = m.group(2)
            if vid in seen:
                continue
            seen.add(vid)
            block = html[max(0, m.start() - 800):m.end() + 600]
            p = re.search(r'data-src="([^"]+)"', block)
            r = re.search(r'<span class="slide-info-remarks cor5">([^<]{1,40})<', block)
            vods.append({
                'vod_id': vid,
                'vod_name': m.group(3).strip(),
                'vod_pic': self._norm_pic(p.group(1) if p else '', self.host),
                'vod_remarks': r.group(1).strip() if r else '',
            })
        mt = re.search(r'共(\d+)条', html)
        total = int(mt.group(1)) if mt else len(vods)
        return {'list': vods, 'page': pg, 'pagecount': max(1, (total + 9) // 10), 'limit': 10, 'total': total}

    def _playerContent_raw(self, flag, id, vipFlags):
        # 部分壳(OK影视/FongMi)会把整个选集条目 "名称$token" 直接传给 playerContent
        # (播放内核兼容性测试实测), 不剥集名前缀会解析失败; 仅当 "$" 前是纯集名时才剥,
        # 防止误伤 token 内部合法含 $ 的 URL(前缀含 /:?&= 等 URL 特征则不剥)。
        _ep_raw = str(id or '')
        if '$' in _ep_raw:
            _ep_h, _ep_t = _ep_raw.rsplit('$', 1)
            if _ep_h and len(_ep_h) <= 40 and not any(_c in _ep_h for _c in '/:?&='):
                id = _ep_t
        self._ensure_host()   # 懒加载: 首次请求前才解析真域名
        m = re.match(r'^(https?://\S+?/vodplay/\d+-\d+-\d+\.html)', id)
        url = m.group(1) if m else id
        url = self._swap(url)      # 换过域名的话，缓存里的旧域 URL 要跟着换
        html = self._get(url).text
        m = re.search(r'player_aaaa=.*?"url":"([^"]+)"', html, re.S)
        if not m:
            return {'parse': 0, 'playUrl': '', 'url': url}
        u = urllib.parse.unquote(m.group(1))
        try:
            u = base64.b64decode(u).decode('utf-8')
        except Exception:
            pass
        play = urllib.parse.unquote(u)
        return {'parse': 0, 'playUrl': '', 'url': play, 'header': self.headers}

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
_LQ_DISK_CACHE = _lq_os.path.join(_lq_tempfile.gettempdir(), 'lq_cache_86dd0826.json')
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
