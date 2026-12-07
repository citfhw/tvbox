#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
剧踪影院（juzong01.me / juzong02.me / juzong.me）TVBox 本地 PY 源

===========================================================================
站点
===========================================================================
苹果CMS 变体 + stui 模板，自定义路由。发布页 https://juzong.vip 给出域名池：
  主用 juzong01.me / 备用 juzong02.me / 失效 juzong.me
→ 首页弹窗原文「以往的域名都已失效…务必收藏发布页」→ 域名会换，所以这里多域探活。

URL 结构（实测）
  分类   /vodshow/{tid}-{地区}-{排序}---------{年份}/        42 条/页
  分页   /vodshow/1-----------/page/2/
  详情   /voddetail/{id}/
  播放   /vodplay/{id}-{线路}-{集}/
  搜索   /vodsearch/{关键词}-------------/page/{N}/
  ※ 导航里的 /vodtype/{id}/ 也能开，但它不带筛选；统一用 /vodshow/。

★ 必须带 Referer：不带时任何页面只返回 120 字节空壳（nginx 层拦的），
  带了才返回完整页面。这是这个站最容易踩的坑——症状是"全站都是空的"。

===========================================================================
播放：能拿到真实直链（本源最大的价值点）
===========================================================================
播放器不在本站，在 https://jzpic.ok1333.cn ，三步：

  ① /vodplay/{id}-{sid}-{nid}/  → 页面里 var player_data={"url":"juzong1-91da-gupR…","from":"dujiarbx"}
     注意 encrypt=0，那个串不是标准 URL，是给播放器域换真实地址的凭证
  ② https://jzpic.ok1333.cn/?url=<①的url>&name=…&ep=…
     → 页面里 window.WGART_PARSE_TOKEN="1792695643.4c440d0c…."（每次不同）
  ③ https://jzpic.ok1333.cn/wgart/api.php?action=try_json_api
       &video_url=<①的url>&parse_token=<②的token>
     → {"success":true,"data":{"url":"https://lf26-csp-sign.bytetos.com/…mp4?x-expires=…"}}

★ ③ 不带 parse_token 直接 403「无权访问受保护接口」——token 必须现取。
★ 直链带 x-expires，有时效，**不能长缓存**。
★ 不是每条线路都能解：实测 sid=1(dujiarbx/juzong1) 成功，sid=5(dujiarb3/juzong3) 返回
  「所有JSON接口均解析失败」。所以解析失败要**降级 parse=1 丢播放页**给 WebView 兜底。

===========================================================================
筛选（全部实测对比基线 id 序列，均真生效）
===========================================================================
  /vodshow 共 12 段，1=tid 2=地区(URL编码) 3=排序(time/hits) … 12=年份
  地区/年份/排序单独和组合都验证了与基线不同 → 三项都下发。
  类型不进 filters：站点把类型当作 tid（换类型就是换分类），不是附加参数。
"""

import sys
import re
import json
import time
import threading
try:
    from _playcache import PlayCache, SeqPrefetch
except Exception:
    PlayCache = SeqPrefetch = None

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
import requests
import urllib3
try:
    urllib3.disable_warnings()
except Exception:
    pass
from urllib.parse import quote

UA = ('Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 '
      '(KHTML, like Gecko) Chrome/126.0.0.0 Safari/537.36')

HOSTS = [
    'https://www.juzong01.me',
    'https://www.juzong02.me',
    'https://www.juzong.me',
]
PLAYER = 'https://jzpic.ok1333.cn'

# 兜底分类（type_id 就是 /vodshow/ 的第一段 tid）
STATIC_CATS = [
    ('电影', '1'), ('剧集', '2'), ('综艺', '3'), ('动漫', '4'),
    ('动作片', '6'), ('喜剧片', '7'), ('爱情片', '8'), ('科幻片', '9'),
    ('恐怖片', '10'), ('剧情片', '11'), ('战争片', '12'), ('犯罪片', '22'),
    ('动画片', '23'), ('国产剧', '13'), ('港台剧', '14'), ('日韩剧', '15'),
    ('欧美剧', '16'), ('海外剧', '20'),
]

# 线路 from → 显示名（抄自 /static/js/playerconfig.js 的 player_list）

AREA_VALS = [('全部', ''), ('大陆', '大陆'), ('香港', '香港'), ('台湾', '台湾'),
             ('美国', '美国'), ('法国', '法国'), ('英国', '英国'), ('日本', '日本'),
             ('韩国', '韩国'), ('德国', '德国'), ('泰国', '泰国'), ('印度', '印度'),
             ('意大利', '意大利'), ('西班牙', '西班牙'), ('加拿大', '加拿大'), ('其他', '其他')]
BY_VALS = [('默认', ''), ('最新更新', 'time'), ('最近热播', 'hits')]
YEAR_VALS = [('全部', '')] + [(str(y), str(y)) for y in range(2026, 1989, -1)]

PAGE_SIZE = 42          # 分类页每页去重后条数（stui-vodlist 网格布局）
SEARCH_SIZE = 12        # ★ 搜索页是另一种布局（stui-vodlist__media 列表），每页只有 12 条。
                        #   用 PAGE_SIZE 去判断"是否到底"会让搜索永远停在 1 页。
TOKEN_TTL = 300        # parse_token 缓存时长（含时间戳，别缓存太久）

def _txt(s):
    if not s:
        return ''
    s = re.sub(r'<[^>]+>', ' ', s)
    s = (s.replace('&nbsp;', ' ').replace('&amp;', '&')
          .replace('&quot;', '"').replace('&#8211;', '-'))
    return re.sub(r'\s+', ' ', s).strip()

def _grp(key, name, vals):
    return {'key': key, 'name': name,
            'value': [{'n': n, 'v': v} for n, v in vals]}


class Spider(Spider):

    def __init__(self):
        self.host = HOSTS[0]
        self.s = requests.Session()
        self.s.headers.update({
            'User-Agent': UA,
            'Accept': 'text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8',
            'Accept-Language': 'zh-CN,zh;q=0.9',
        })
        self._cache = {}
        self._tok_cache = ('', 0)
        self._cls = None
        self._lock = threading.Lock()
        # 播放缓存(短TTL) + 集序链预取(秒切下一集)
        self._pc = PlayCache(ttl=120, maxsize=80) if PlayCache else None
        self._seq = SeqPrefetch(self._pc, per_vod=150, maxsize=800, ttl=3600, max_inflight=2) if (SeqPrefetch and self._pc) else None

    # ---------- 基础 ----------

    def getName(self):
        return '剧踪影院'

    def init(self, extend=''):
        m = re.search(r'host\s*[=:]\s*["\']?(https?://[^\s"\',;]+)', extend or '')
        if m:
            self.host = m.group(1).rstrip('/')
            self._host_ready = True
            return
        # ★ 懒加载：_pick_host() 要探活主域 + 并发探镜像（实测 2.5s），TVBox 启动会对
        #   每个源跑 init。改为首次请求时才解析（_ensure_host）。
        self._host_ready = False

    def _ensure_host(self):
        """首次请求前才解析真域名（幂等）。★ 必须在拼 URL 之前调用。"""
        if getattr(self, '_host_ready', False):
            return self.host
        self._host_ready = True           # 先置位，防重入
        try:
            alive = self._pick_host()
            if alive:
                self.host = alive
        except Exception:
            pass
        return self.host

    def destroy(self):
        try:
            self.s.close()
        except Exception:
            pass

    def isVideoFormat(self, url):
        return False

    def manualVideoCheck(self):
        return False

    # ---------- 网络 ----------

    def _ok(self, u, timeout=6):
        """探活。
        ★ 三重坑，必须全防：
          1. 不带 Referer → 返回 120 字节空壳（但状态码是 200）
          2. WAF 挑战 → 首次 403 并下发 cookie，重请求才通（session 会自动带）
          3. 备用域 juzong02.me 是**跳转页**（页面里写着 targetUrl=juzong01.me），
             只有 3897 字节且不含任何条目 → 不能只看"含 juzong 字样"就判通过"""
        try:
            txt = self._get(u + '/', timeout=timeout, referer=u + '/', tries=2)
            return '/voddetail/' in txt or 'stui-vodlist__thumb' in txt
        except Exception:
            return False

    def _pick_host(self):
        """主域优先，挂了才并发探镜像（避免随机落到已失效的域上）"""
        if self._ok(HOSTS[0], 6):
            return HOSTS[0]
        box = {}

        def work(u):
            if box.get('ok'):
                return
            if self._ok(u, 6):
                box.setdefault('ok', u)

        ths = [threading.Thread(target=work, args=(u,), daemon=True) for u in HOSTS[1:]]
        for t in ths:
            t.start()
        dl = time.time() + 8
        while time.time() < dl:
            if box.get('ok'):
                break
            if not any(t.is_alive() for t in ths):
                break
            for t in [x for x in ths if x.is_alive()]:
                t.join(0.15)
        return box.get('ok') or ''

    def _get(self, path, timeout=15, referer=None, tries=3, min_len=1500):
        """★ 三个拦截都得绕：
          1. 不带 Referer → 整站返回 120 字节空壳（状态码仍是 200）
          2. WAF cookie 挑战 → 首次请求 403 + Set-Cookie，浏览器靠
             `<script>window.location.href="/"</script>` 重新加载过关。
             requests 的 session 会自动收下 cookie，所以**照原 URL 再请求一次**即可通过。
          3. 抽风短页 → 偶发返回 1000 字节出头的中间页（正常页都 15KB+），
             不能因为它是 200 就当成功，否则列表会是空的。
             → 403 / 空壳 / 过短一律重试。"""
        url = path if path.startswith('http') else (self.host + path)
        hdr = {'Referer': referer or self.host + '/'}
        best = ''
        for i in range(tries):
            try:
                r = self.s.get(url, timeout=timeout, verify=False, headers=hdr)
                if r.status_code == 200:
                    r.encoding = r.apparent_encoding or 'utf-8'
                    if len(r.text) >= min_len:
                        return r.text
                    if len(r.text) > len(best):
                        best = r.text
                # cookie 已进 session，下一次就带上了
                time.sleep(0.35 if i == 0 else 0.6)
            except Exception:
                time.sleep(0.4 + 0.4 * i)
        return best if len(best) >= 500 else ''

    def _cache_get(self, k):
        v = self._cache.get(k)
        if v and time.time() < v[0]:
            return v[1]
        return None

    def _cache_set(self, k, v, ttl=300):
        if len(self._cache) > 120:
            self._cache.clear()
        self._cache[k] = (time.time() + ttl, v)

    # ---------- 列表解析 ----------

    def _cards(self, html):
        """a.stui-vodlist__thumb：href=/voddetail/{id}/ title=片名
        data-original=封面，.pic-text=备注（完结/更新至N集）
        ★ 同一条目在页面里出现 2 次，必须按 id 去重"""
        out, seen = [], set()
        if not html:
            return out
        # ★ class 可能带前后缀: 列表页是 "stui-vodlist__thumb lazyload"，
        #   搜索页是 "v-thumb stui-vodlist__thumb lazyload" —— 只认子串，别写死开头
        for m in re.finditer(r'<a\s[^>]*class="[^"]*stui-vodlist__thumb[^"]*"[^>]*>', html):
            tagv = m.group(0)
            hm = re.search(r'\bhref="([^"]*?/voddetail/(\d+)/?)"', tagv)
            if not hm:
                continue
            vid = hm.group(2)
            if vid in seen:
                continue
            seen.add(vid)
            tm = re.search(r'\btitle="([^"]*)"', tagv)
            im = re.search(r'\bdata-original="([^"]+)"', tagv)
            if not im:
                im = re.search(r'\bsrc="([^"]+)"', tagv)
            # 备注在紧随其后的 <span class="pic-text">
            seg = html[m.end():m.end() + 260]
            pm = re.search(r'<span class="pic-text[^"]*"[^>]*>(.*?)</span>', seg, re.S)
            out.append({
                'vod_id': vid,
                'vod_name': _txt(tm.group(1)) if tm else '',
                'vod_pic': (im.group(1) if im else '').strip(),
                'vod_remarks': _txt(pm.group(1)) if pm else '',
            })
        return out

    @staticmethod
    def _pagecount(html, page, got):
        """本页不足一页 → 到底，收敛到当前页；
        否则给 page+1 让壳能继续翻（站点分页控件没有总页数，只能这样）"""
        if not html or got < PAGE_SIZE:
            return page
        nums = [int(x) for x in re.findall(r'/page/(\d+)/', html)]
        return max(page + 1, max(nums) if nums else 0)

    # ---------- 分类 ----------

    def _classes(self):
        if self._cls:
            return self._cls
        cats = []
        html = self._get('/')
        if html:
            for m in re.finditer(r'href="(/vodtype/(\d+)/)"[^>]*>\s*([^<]{1,12})\s*<', html):
                tid, name = m.group(2), _txt(m.group(3))
                if name and tid not in [c[1] for c in cats]:
                    cats.append((name, tid))
        # 动态取到太少就用静态表（发布页换域名时导航可能在，取不到说明页面结构变了）
        self._cls = cats if len(cats) >= 4 else list(STATIC_CATS)
        return self._cls

    def _filters(self, cls):
        groups = [_grp('area', '地区', AREA_VALS),
                  _grp('year', '年份', YEAR_VALS),
                  _grp('by', '排序', BY_VALS)]
        # ★ filters 的 key 必须是字符串 tid
        return {str(tid): groups for _, tid in cls}

    def homeContent(self, filter=False):
        self._ensure_host()   # 懒加载: 首次请求前才解析真域名
        try:
            cls = self._classes()
        except Exception:
            cls = list(STATIC_CATS)
        result = {
            'class': [{'type_id': tid, 'type_name': n} for n, tid in cls],
            'filters': self._filters(cls) if filter else {},
        }
        try:
            result['list'] = self.homeVideoContent() or []
        except Exception:
            result['list'] = []
        return result

    def homeVideoContent(self):
        self._ensure_host()   # 懒加载: 首次请求前才解析真域名
        c = self._cache_get('home')
        if c is not None:
            return c
        vlist = self._cards(self._get('/'))
        self._cache_set('home', vlist, 600)
        return vlist

    def categoryContent(self, tid, pg, filter=False, extend=None):
        self._ensure_host()   # 懒加载: 首次请求前才解析真域名
        try:
            page = max(1, int(pg or 1))
        except Exception:
            page = 1
        ext = extend or {}
        area = str(ext.get('area') or '')
        year = str(ext.get('year') or '')
        by = str(ext.get('by') or '')

        # /vodshow 共 12 段: 1=tid 2=地区 3=排序 ... 12=年份
        seg = '%s-%s-%s---------%s' % (tid, quote(area, safe=''), by, year)
        path = '/vodshow/%s/' % seg
        if page > 1:
            path += 'page/%d/' % page

        ck = 'c:' + path
        c = self._cache_get(ck)
        if c is not None:
            return c

        html = self._get(path)
        vlist = self._cards(html)
        result = {'list': vlist, 'page': page,
                  'pagecount': self._pagecount(html, page, len(vlist)),
                  'limit': PAGE_SIZE, 'total': 0}
        if vlist:
            self._cache_set(ck, result)
        return result

    # ---------- 详情 ----------

    def detailContent(self, ids):
        self._ensure_host()   # 懒加载: 首次请求前才解析真域名
        vid = ''
        try:
            vid = ids[0] if isinstance(ids, (list, tuple)) else ids
        except Exception:
            pass
        vid = str(vid or '').strip()
        if not vid:
            return {'list': []}
        vm = re.search(r'(\d+)', vid)
        vid = vm.group(1) if vm else vid

        ck = 'd:' + vid
        c = self._cache_get(ck)
        if c is not None:
            return {'list': [c]}

        html = self._get('/voddetail/%s/' % vid)
        if not html:
            return {'list': []}

        def meta(label, stop=r'<span class="split-line"|</p>'):
            m = re.search(label + r'：\s*</span>(.*?)(' + stop + r')', html, re.S)
            return _txt(m.group(1)) if m else ''

        name = ''
        hm = re.search(r'<h1[^>]*>(.*?)</h1>', html, re.S)
        if hm:
            name = _txt(hm.group(1))

        pic = ''
        pm = re.search(r'class="stui-content__thumb".*?data-original="([^"]+)"', html, re.S)
        if not pm:
            pm = re.search(r'class="stui-vodlist__thumb picture[^"]*"[^>]*>\s*<img[^>]*src="([^"]+)"',
                           html, re.S)
        if pm:
            pic = pm.group(1)

        actors = []
        am = re.search(r'主演：\s*</span>(.*?)</p>', html, re.S)
        if am:
            actors = [_txt(x) for x in re.findall(r'>([^<>]{1,20})</a>', am.group(1))]
        actors = [a for a in actors if a]

        content = ''
        cm = re.search(r'class="detail-sketch">(.*?)</span>', html, re.S)
        if cm:
            content = _txt(cm.group(1))

        # 线路: 每个 <ul class="stui-content__playlist"> 一条，
        # 线路名在它**前面**的 <h3 class="title"> 里（如「剧踪独家[热播X]」），
        # 不在 ul 自身上 —— ul 里只有集数链接，没有 from 标识。
        froms, urls = [], []
        for m in re.finditer(r'<ul class="stui-content__playlist[^"]*"[^>]*>(.*?)</ul>',
                             html, re.S):
            blk = m.group(1)
            eps = re.findall(r'href="(/vodplay/(\d+)-(\d+)-(\d+)/)"[^>]*>(.*?)</a>',
                             blk, re.S)
            if not eps:
                continue
            sid = eps[0][2]
            head = html[max(0, m.start() - 1500):m.start()]
            h3s = re.findall(r'<h3 class="title">(?:<img[^>]*>)?(.*?)</h3>', head, re.S)
            nm = _txt(h3s[-1]) if h3s else ''
            fnm = nm or ('线路%s' % sid)
            froms.append(fnm)
            idseq = ['%s$%s-%s-%s' % (_txt(e[4]), e[1], e[2], e[3]) for e in eps]
            urls.append('#'.join(idseq))
            # 建集序链 + 预取第 1 集(秒切下一集)
            # ★ 链用剥离「集名$」前缀的纯 id: TVBox 调 playerContent 时传入的 id 是按 $ 切出来的
            #   纯 id, 若链带前缀, 缓存 key 与查 key 不一致 → 预取变孤儿, 暖播永远 miss
            if self._seq is not None and idseq:
                _chain = [x.split('$', 1)[1] if '$' in x else x for x in idseq]
                self._seq.add_chain(fnm, _chain)
                self._seq.schedule_next(self._resolve_play, fnm, _chain[0])
        if not urls:
            return {'list': []}

        item = {
            'vod_id': vid,
            'vod_name': name,
            'vod_pic': pic,
            'type_name': meta('类型'),
            'vod_year': meta('年份'),
            'vod_area': meta('地区'),
            'vod_remarks': '',
            'vod_actor': ','.join(actors),
            'vod_director': '',
            'vod_content': content,
            'vod_play_from': '$$$'.join(froms),
            'vod_play_url': '$$$'.join(urls),
        }
        self._cache_set(ck, item, 600)
        return {'list': [item]}

    # ---------- 搜索 ----------

    def searchContent(self, key, quick=False, pg='1'):
        self._ensure_host()   # 懒加载: 首次请求前才解析真域名
        kw = (key or '').strip()
        if not kw:
            return {'list': []}
        try:
            page = max(1, int(pg or 1))
        except Exception:
            page = 1

        path = '/vodsearch/%s-------------/' % quote(kw, safe='')
        if page > 1:
            path += 'page/%d/' % page

        ck = 's:' + path
        c = self._cache_get(ck)
        if c is not None:
            return {'list': c, 'page': page, 'pagecount': 1}

        html = self._get(path)
        vlist = self._cards(html)
        if vlist:
            self._cache_set(ck, vlist, 600)
        # 支持翻页，但没有总页数可解析：不足一页就到底
        pc = page if len(vlist) < SEARCH_SIZE else page + 1
        return {'list': vlist, 'page': page, 'pagecount': pc}

    # ---------- 播放 ----------

    def _token(self, play_url, ref_path):
        """② 拿 WGART_PARSE_TOKEN。带时间戳，缓存 5 分钟即可。"""
        if self._tok_cache[0] and time.time() - self._tok_cache[1] < TOKEN_TTL:
            return self._tok_cache[0]
        q = ('url=%s&name=&id=&ep=1&source_index=1&episode_title=&year=&type='
             % quote(play_url, safe=''))
        html = self._get(PLAYER + '/?' + q, timeout=12, referer=self.host + ref_path)
        m = re.search(r'WGART_PARSE_TOKEN="([^"]+)"', html or '')
        if m:
            self._tok_cache = (m.group(1), time.time())
            return m.group(1)
        return ''

    def _resolve(self, play_url, ref_path):
        """③ api.php?action=try_json_api → 真实直链。失败返回 ''。"""
        tok = self._token(play_url, ref_path)
        if not tok:
            return ''
        u = ('%s/wgart/api.php?action=try_json_api&video_url=%s&parse_token=%s'
             % (PLAYER, quote(play_url, safe=''), quote(tok, safe='')))
        for i in range(2):
            try:
                r = self.s.get(u, timeout=15, verify=False,
                               headers={'Referer': PLAYER + '/',
                                        'X-Requested-With': 'XMLHttpRequest'})
                j = r.json() or {}
                if j.get('success') and (j.get('data') or {}).get('url'):
                    return j['data']['url']
            except Exception:
                pass
            self._tok_cache = ('', 0)      # token 可能过期，强制重取再试一次
            tok = self._token(play_url, ref_path)
            if not tok:
                break
            u = ('%s/wgart/api.php?action=try_json_api&video_url=%s&parse_token=%s'
                 % (PLAYER, quote(play_url, safe=''), quote(tok, safe='')))
        return ''

    def _resolve_play(self, flag, id):
        # 部分壳(OK影视/FongMi)会把整个选集条目 "名称$token" 直接传给 playerContent
        # (播放内核兼容性测试实测), 不剥集名前缀会解析失败; 仅当 "$" 前是纯集名时才剥,
        # 防止误伤 token 内部合法含 $ 的 URL(前缀含 /:?&= 等 URL 特征则不剥)。
        _ep_raw = str(id or '')
        if '$' in _ep_raw:
            _ep_h, _ep_t = _ep_raw.rsplit('$', 1)
            if _ep_h and len(_ep_h) <= 40 and not any(_c in _ep_h for _c in '/:?&='):
                id = _ep_t
        self._ensure_host()   # 懒加载: 首次请求前才解析真域名
        """id 形如 61877-1-1（vid-sid-nid）"""
        raw = str(id or '')
        m = re.match(r'^(\d+)-(\d+)-(\d+)$', raw)
        if not m:
            return {}
        play_path = '/vodplay/%s-%s-%s/' % (m.group(1), m.group(2), m.group(3))

        # ① 取 player_data.url
        html = self._get(play_path, timeout=15)
        pdm = re.search(r'var player_data=(\{.*?\})</script>', html or '', re.S)
        play_url = ''
        if pdm:
            try:
                play_url = (json.loads(pdm.group(1)) or {}).get('url') or ''
            except Exception:
                play_url = ''
        if not play_url:
            return {}

        real = self._resolve(play_url, play_path)
        if real:
            # 直链带 x-expires，有时效；mp4/m3u8 都直接给壳播
            return {
                'parse': 0,
                'playUrl': '',
                'url': real,
                'header': {'User-Agent': UA, 'Referer': PLAYER + '/'},
            }
        # 降级: 这条线路解不出来（实测 juzong3 之类会失败）→ 丢播放页给 WebView
        return {
            'parse': 1,
            'playUrl': '',
            'url': self.host + play_path,
            'header': {'User-Agent': UA, 'Referer': self.host + '/'},
        }

    def playerContent(self, flag, id, vipFlags=None):
        # 播放结果短 TTL 缓存 + 集序链预取(秒切下一集): 统一走 _playcache 模块
        _pk = (str(flag or ''), str(id or ''))
        if self._pc is not None:
            try:
                _hit = self._pc.get(_pk)
                if _hit is not None:
                    if self._seq is not None:
                        self._seq.touch(_pk[0], _pk[1])
                        self._seq.schedule_next(self._resolve_play, _pk[0], _pk[1])
                    return _hit
            except Exception:
                pass
        _res = self._resolve_play(flag, id)
        if self._pc is not None:
            try:
                if isinstance(_res, dict) and _res.get('url'):
                    self._pc.put(_pk, _res)
            except Exception:
                pass
        if self._seq is not None:
            self._seq.schedule_next(self._resolve_play, _pk[0], _pk[1])
        return _res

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
