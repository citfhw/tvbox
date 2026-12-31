"""
@header({
  searchable: 1,
  filterable: 1,
  quickSearch: 1,
  title: '片库',
  lang: 'hipy'
})
"""

# -*- coding: utf-8 -*-
# 站点: 片库  https://4k01.pianku.online/   (2026-12-31 改版后的新结构重写)
# 结构:
#   首页       /                       区块 <section class="vod-list-section"> + 卡片 .vod-item
#   分类       /show?kind=电影&sub=..&genre=..&area=..&year=..&player=..&sort=..&page=N
#   详情       /work/{id}              HTML 元信息 + <script id="workData"> 线路/集数
#   播放       /play/{w}/{line}/{ep}   <script id="playBootData"> playback.raw_url(m3u8)
#   搜索       /search?q=..            首次访问触发 PoW 人机验证(/turnstile_gate.php)
# 说明:
#   - 详情/播放/搜索页偶发返回「安全验证」页，用同一 Session 解 PoW 后重试；
#   - 自营/自营4K/资源站线路可拿直链 m3u8（parse=0），官方线路返回网页（parse=1）。
# 本资源仅可用于个人学习爬虫技术，请勿用于商业用途

import hashlib
import json
import os
import re
import tempfile
import time
import urllib.parse

try:
    from base.spider import Spider as _BaseSpider
except Exception:
    class _BaseSpider(object):
        def __init__(self, *a, **k):
            pass

HOST = 'https://4k01.pianku.online'
UA = ('Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 '
      '(KHTML, like Gecko) Chrome/126.0.0.0 Safari/537.36')

# 站方导航里固定存在的 11 个一级分类（/show?kind=xxx）
KINDS = ['电影', '电视剧', '动漫', '综艺', '普通短剧', 'AI漫剧', '漫剧',
         '纪录片', '体育赛事', '影视解说', '预告片']

# 各分类子类（2026-12-31 实测 /show?kind=xxx 的 browse-subs 链接）
SUBS = {
    '电影': ['全部', '剧情片', '喜剧片', '动作片', '恐怖片', '动画电影', '爱情片',
             '科幻片', '惊悚片', '其他电影', '战争片', '犯罪片', '悬疑片', '奇幻片',
             '冒险片', '家庭片', '音乐片', '传记片', '武侠片', '历史片', '西部片',
             '运动片', '歌舞片', '古装片', '灾难片'],
    '电视剧': ['全部', '内地剧', '欧美剧', '日剧', '韩剧', '香港剧', '东南亚剧', '台湾剧',
               '其他剧集', '拉美剧', '印度剧', '土耳其剧', '国产剧'],
    '动漫': ['全部', '中国动漫', '日本动漫', '其他动漫', '欧美动漫', '少儿动漫', '韩国动漫', '东南亚动漫'],
    '综艺': ['全部', '大陆综艺', '欧美综艺', '中国综艺', '韩国综艺', '香港综艺', '其他综艺',
             '台湾综艺', '演唱会', '日本综艺', '东南亚综艺'],
    '普通短剧': ['全部', '其他短剧', '现代都市短剧', '古装仙侠短剧', '女频恋爱短剧', '反转爽剧',
                 '年代穿越短剧', '脑洞悬疑短剧'],
    'AI漫剧': ['全部', 'AI漫剧', 'AI短剧', 'AI动态漫画'],
    '漫剧': ['全部', '普通漫剧', '动态漫画'],
    '纪录片': ['全部', '纪录电影', '纪录剧集'],
    '体育赛事': ['全部', '足球', '篮球', '台球', '网球', '其他赛事'],
    '影视解说': ['全部', '电影解说', '其他解说', '剧集解说', '动漫解说'],
    '预告片': ['全部', '电影预告', '动漫预告', '综艺预告', '剧集预告'],
}

_SEL_FILE = os.path.join(tempfile.gettempdir(), 'pk_filter_sel.json')
_SEL_TTL = 7 * 86400
_HOME_CACHE = {'t': 0.0, 'html': ''}
_DETAIL_CACHE = {}
_DETAIL_TTL = 60.0
_LINE_RANK = {'jlm3u8': 0, 'mjzy': 1, 'jlplayer': 2, 'rrmj': 3}


def _safe(default):
    """MarcoMovie 宿主：任一方法抛异常整源永久作废，这里兜住成安全默认值。"""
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


def _strip_tags(s):
    return re.sub(r'\s+', ' ', re.sub(r'<[^>]+>', '', s or '')).strip()


def _fix_pic(u):
    u = (u or '').strip()
    if not u:
        return ''
    if u.startswith('//'):
        return 'https:' + u
    if u.startswith('/'):
        return HOST + u
    return u


def _is_gate(html):
    return ('sg-card' in html and '安全验证' in html) or 'id="sgStatus"' in html


def _pow_solve(salt, bits):
    shift = 32 - int(bits)
    pre = (str(salt) + ':').encode('utf-8')
    t0 = time.time()
    n = 0
    while True:
        d = hashlib.sha256(pre + str(n).encode('ascii')).digest()
        if (int.from_bytes(d[:4], 'big') >> shift) == 0:
            return n, int((time.time() - t0) * 1000)
        n += 1


class Spider(_BaseSpider):

    def __init__(self, *args, **kwargs):
        try:
            super(Spider, self).__init__(*args, **kwargs)
        except Exception:
            pass
        self._sess = None

    def getName(self):
        return '片库'

    def init(self, extend=''):
        self._sess = None

    # ---------------- 网络层 ----------------
    def _session(self):
        if self._sess is not None:
            return self._sess
        try:
            import requests
            s = requests.Session()
            s.headers.update({'User-Agent': UA,
                              'Accept-Language': 'zh-CN,zh;q=0.9'})
            try:
                s.verify = False
            except Exception:
                pass
            self._sess = ('req', s)
        except Exception:
            import urllib.request
            import http.cookiejar
            cj = http.cookiejar.CookieJar()
            op = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(cj))
            op.addheaders = [('User-Agent', UA), ('Accept-Language', 'zh-CN,zh;q=0.9')]
            self._sess = ('url', op)
        return self._sess

    def _raw_req(self, url, method='GET', headers=None, data=None, timeout=15):
        kind, obj = self._session()
        h = dict(headers or {})
        if kind == 'req':
            r = obj.request(method, url, headers=h, data=data, timeout=timeout)
            return r.status_code, r.text or ''
        import urllib.request
        req = urllib.request.Request(url, data=data, headers=h, method=method)
        try:
            r = obj.open(req, timeout=timeout)
            body = r.read()
            code = getattr(r, 'status', 0) or getattr(r, 'code', 0)
        except urllib.error.HTTPError as e:
            body = e.read() if hasattr(e, 'read') else b''
            code = e.code
        return code, body.decode('utf-8', 'replace')

    def _gate_solve(self, referer):
        st, txt = self._raw_req(HOST + '/turnstile_gate.php', headers={'Referer': referer})
        try:
            d = json.loads(txt)
        except Exception:
            return False
        if d.get('verified'):
            return True
        ch = d.get('challenge') or {}
        if d.get('mode') != 'pow' or not ch:
            return False
        nonce, ms = _pow_solve(ch.get('salt'), ch.get('bits'))
        body = json.dumps({'mode': 'pow', 'id': ch.get('id'), 'sig': ch.get('sig'),
                           'nonce': nonce, 'elapsed_ms': ms}).encode('utf-8')
        st, txt = self._raw_req(HOST + '/turnstile_gate.php', method='POST',
                                headers={'Content-Type': 'application/json',
                                         'Referer': referer, 'Origin': HOST},
                                data=body)
        try:
            return bool(json.loads(txt).get('verified'))
        except Exception:
            return False

    def _get_html(self, url, referer=None, tries=3):
        if not url.startswith('http'):
            url = HOST + url
        ref = referer or (HOST + '/')
        last = ''
        for i in range(tries):
            try:
                st, txt = self._raw_req(url, headers={'Referer': ref})
            except Exception:
                last = ''
                time.sleep(0.3)
                continue
            if st == 200 and txt and not _is_gate(txt):
                return txt
            last = txt
            if txt and _is_gate(txt):
                # 安全验证页：同一 Session 解 PoW 后重试
                if not self._gate_solve(url):
                    break
            else:
                break
        return last if (last and not _is_gate(last)) else ''

    # ---------------- HTML 解析 ----------------
    @staticmethod
    def _cards(html):
        out = []
        seen = set()
        for m in re.finditer(
                r'<div class="vod-item">\s*<a href="/work/(\d+)"[^>]*?title="([^"]*)"[^>]*>(.*?)</a>\s*</div>',
                html or '', re.S):
            vid, title, inner = m.group(1), m.group(2), m.group(3)
            if vid in seen:
                continue
            seen.add(vid)
            pic = ''
            pm = re.search(r'data-src="([^"]+)"', inner)
            if not pm:
                pm = re.search(r'data-poster-origin="([^"]+)"', inner)
            if not pm:
                pm = re.search(r'<img[^>]+src="([^"]+)"', inner)
            if pm:
                pic = _fix_pic(pm.group(1))
            rm = re.search(r'<span class="remarks">([^<]*)</span>', inner)
            remarks = rm.group(1).strip() if rm else ''
            sm = re.search(r'<p class="subtitle">([^<]*)</p>', inner)
            sub = sm.group(1).strip() if sm else ''
            year, area = '', ''
            if sub:
                parts = [x.strip() for x in sub.split('/')]
                if parts:
                    year = parts[0]
                if len(parts) > 1:
                    area = parts[-1]
            if not title:
                tm = re.search(r'<h4 class="title">([^<]*)</h4>', inner)
                title = tm.group(1).strip() if tm else ''
            out.append({
                'vod_id': vid,
                'vod_name': title,
                'vod_pic': pic,
                'vod_remarks': remarks,
                'vod_year': year,
                'vod_area': area,
                'type_name': '',
            })
        return out

    @staticmethod
    def _select_opts(html, name):
        m = re.search(r'<select[^>]*name="%s"[^>]*>(.*?)</select>' % name, html or '', re.S)
        if not m:
            return []
        return [(v, _strip_tags(t)) for v, t in
                re.findall(r'<option[^>]*value="([^"]*)"[^>]*>([^<]*)</option>', m.group(1))]

    def _sel_groups(self):
        now = time.time()
        try:
            if os.path.exists(_SEL_FILE):
                d = json.load(open(_SEL_FILE, encoding='utf-8'))
                if now - float(d.get('t', 0)) < _SEL_TTL and d.get('groups'):
                    return d['groups']
        except Exception:
            pass
        html = self._get_html('/show?kind=' + urllib.parse.quote('电影'))
        groups = []
        for key, title in (('genre', '类型'), ('area', '地区'), ('year', '年份'),
                           ('player', '线路'), ('sort', '排序')):
            opts = self._select_opts(html, key)
            if opts:
                groups.append({'key': key, 'name': title,
                               'value': [{'n': t or v, 'v': v} for v, t in opts]})
        try:
            json.dump({'t': now, 'groups': groups}, open(_SEL_FILE, 'w', encoding='utf-8'),
                      ensure_ascii=False)
        except Exception:
            pass
        return groups

    def _filters(self, kind):
        groups = []
        subs = SUBS.get(kind) or []
        if subs:
            groups.append({'key': 'sub', 'name': '分类',
                           'value': [{'n': s, 'v': ('' if s == '全部' else s)} for s in subs]})
        try:
            for g in self._sel_groups():
                if g.get('key') == 'sort':
                    continue  # 排序不放进筛选，省一组下拉
                groups.append(g)
        except Exception:
            pass
        return groups

    # ---------------- 对外方法 ----------------
    @_safe(lambda: {'class': [], 'filters': {}, 'list': []})
    def homeContent(self, filter):
        html = ''
        now = time.time()
        if now - _HOME_CACHE['t'] < 120 and _HOME_CACHE['html']:
            html = _HOME_CACHE['html']
        else:
            html = self._get_html('/')
            if html:
                _HOME_CACHE['t'] = now
                _HOME_CACHE['html'] = html
        classes = []
        filters = {}
        lst = self._cards(html)
        # 从首页区块里提取一级分类（按站点顺序，且必须是已知 kind）
        sec = re.findall(r'<section class="vod-list-section"[^>]*>.*?<div class="section-title">\s*<h2>([^<]+)</h2>\s*<a href="/show\?kind=([^"&]+)"',
                         html or '', re.S)
        seen = set()
        for title, kind in sec:
            kind = urllib.parse.unquote(kind)
            if kind in seen:
                continue
            seen.add(kind)
            classes.append({'type_id': kind, 'type_name': title.strip() or kind})
        for k in KINDS:
            if k not in seen:
                classes.append({'type_id': k, 'type_name': k})
        if filter:
            for c in classes:
                filters[c['type_id']] = self._filters(c['type_id'])
        return {'class': classes, 'filters': filters, 'list': lst[:30]}

    @_safe(lambda: {'list': []})
    def homeVideoContent(self):
        html = ''
        now = time.time()
        if now - _HOME_CACHE['t'] < 120 and _HOME_CACHE['html']:
            html = _HOME_CACHE['html']
        else:
            html = self._get_html('/')
            if html:
                _HOME_CACHE['t'] = now
                _HOME_CACHE['html'] = html
        return {'list': self._cards(html)}

    @_safe(lambda: {'list': [], 'page': 1, 'pagecount': 1, 'limit': 30, 'total': 0})
    def categoryContent(self, tid, pg, filter, extend):
        try:
            pg = int(pg or 1)
        except Exception:
            pg = 1
        params = {'kind': str(tid or ''), 'page': str(pg)}
        if isinstance(extend, dict):
            for k in ('sub', 'genre', 'area', 'year', 'player', 'sort'):
                v = extend.get(k)
                if isinstance(v, str) and v.strip():
                    params[k] = v.strip()
        url = '/show?' + urllib.parse.urlencode(params)
        html = self._get_html(url)
        lst = self._cards(html)
        total = 0
        tm = re.search(r'共\s*([\d,]+)\s*部', html or '')
        if tm:
            try:
                total = int(tm.group(1).replace(',', ''))
            except Exception:
                total = 0
        limit = 30
        pagecount = 1
        if total:
            pagecount = max(1, min(100, (total + limit - 1) // limit))
        elif len(lst) >= limit:
            pagecount = pg + 1
        return {'list': lst, 'page': pg, 'pagecount': pagecount,
                'limit': limit, 'total': total or len(lst)}

    def _work(self, vid):
        now = time.time()
        hit = _DETAIL_CACHE.get(str(vid))
        if hit and now - hit[0] < _DETAIL_TTL:
            return hit[1]
        html = self._get_html('/work/%s' % vid)
        if html:
            _DETAIL_CACHE[str(vid)] = (now, html)
        return html

    def _line_names(self, line):
        out = []
        for run in line.get('ep_runs') or []:
            if isinstance(run, str):
                out.append(run)
            elif isinstance(run, (list, tuple)) and len(run) >= 3:
                pre = str(run[0])
                try:
                    a, b = int(run[1]), int(run[2])
                except Exception:
                    continue
                suf = str(run[3]) if len(run) > 3 else ''
                for i in range(a, b + 1):
                    out.append('%s%d%s' % (pre, i, suf))
        if not out:
            cnt = line.get('episode_count') or 0
            try:
                out = ['第 %d 集' % (i + 1) for i in range(int(cnt))]
            except Exception:
                out = []
        return [re.sub(r'[$#\r\n]', ' ', str(x)).strip() for x in out]

    @_safe(lambda: {'list': []})
    def detailContent(self, ids):
        vid = str((ids or [''])[0]).strip()
        if vid.startswith('http'):
            m = re.search(r'/work/(\d+)', vid)
            vid = m.group(1) if m else vid
        html = self._work(vid)
        if not html:
            return {'list': []}
        title = ''
        tm = re.search(r'<h1 class="detail-title">\s*([^<]*?)\s*(?:<span|</h1>)', html)
        if tm:
            title = _strip_tags(tm.group(1))
        if not title:
            tm = re.search(r'<title>([^<]*)</title>', html)
            title = re.sub(r'\s*\(.*$', '', _strip_tags(tm.group(1))) if tm else ''
        pic = ''
        pm = re.search(r'<div class="detail-poster">\s*<img[^>]*?(?:data-src|src)="([^"]+)"', html)
        if pm:
            pic = _fix_pic(pm.group(1))
        if not pic:
            pm = re.search(r'<div class="detail-poster">.*?data-poster-origin="([^"]+)"', html, re.S)
            if pm:
                pic = _fix_pic(pm.group(1))
        area = year = kind = sub = director = desc = remarks = ''
        am = re.search(r'>地区：([^<]*)<', html)
        if am:
            area = am.group(1).strip()
        ym = re.search(r'>年份：([^<]*)<', html)
        if ym:
            year = ym.group(1).strip()
        dm = re.search(r'导演：([^<]*)<', html)
        if dm:
            director = dm.group(1).strip()
        rm = re.search(r'<span class="detail-remarks">([^<]*)</span>', html)
        if rm:
            remarks = rm.group(1).strip()
        cm = re.search(r'分类：<a[^>]*>([^<]*)</a>', html)
        if cm:
            sub = cm.group(1).strip()
        km = re.search(r'<a href="/show\?kind=([^"&]+)[^"]*"', html)
        if km:
            kind = urllib.parse.unquote(km.group(1))
        dm2 = re.search(r'<div class="detail-desc">.*?<p>(.*?)</p>', html, re.S)
        if dm2:
            desc = _strip_tags(dm2.group(1))
        # 线路与集数
        lines = []
        wm = re.search(r'<script id="workData"[^>]*>(.*?)</script>', html, re.S)
        if wm:
            try:
                wd = json.loads(wm.group(1))
                lines = wd.get('lines') or []
            except Exception:
                lines = []
        indexed = list(enumerate(lines))
        indexed.sort(key=lambda x: (_LINE_RANK.get((x[1] or {}).get('player'), 4), x[0]))
        play_from = []
        play_urls = []
        used = {}
        for _, ln in indexed:
            if not isinstance(ln, dict):
                continue
            lid = ln.get('line_id')
            if lid is None:
                continue
            label = (ln.get('label') or ln.get('base_name') or ln.get('player') or '线路').strip()
            used[label] = used.get(label, 0) + 1
            if used[label] > 1:
                label = '%s·%d' % (label, used[label])
            names = self._line_names(ln)
            if not names:
                continue
            eps = ['%s$%s|%s|%d' % (nm, vid, lid, i) for i, nm in enumerate(names)]
            play_from.append(label)
            play_urls.append('#'.join(eps))
        if not play_from:
            # workData 缺失时退化：从页内线路链接拼一条
            links = re.findall(r'href="/play/%s/(\d+)/1"[^>]*>([^<]+)</a>' % re.escape(vid), html)
            for lid, label in links:
                play_from.append(label.strip() or ('线路' + lid))
                play_urls.append('正片$%s|%s|0' % (vid, lid))
        vod = {
            'vod_id': vid,
            'vod_name': title,
            'vod_pic': pic,
            'type_name': sub or kind,
            'vod_year': year,
            'vod_area': area,
            'vod_remarks': remarks,
            'vod_director': director,
            'vod_actor': '',
            'vod_content': desc,
            'vod_play_from': '$$$'.join(play_from),
            'vod_play_url': '$$$'.join(play_urls),
        }
        return {'list': [vod]}

    @_safe(lambda: {'list': [], 'page': '1', 'pagecount': 1, 'limit': 15, 'total': 0})
    def searchContent(self, key, quick, pg='1'):
        q = urllib.parse.quote(str(key or '').strip())
        url = '/search?q=' + q
        try:
            if int(pg or 1) > 1:
                url += '&page=' + str(int(pg))
        except Exception:
            pass
        html = self._get_html(url)
        lst = self._cards(html)
        return {'list': lst, 'page': str(pg), 'pagecount': 1,
                'limit': len(lst) or 15, 'total': len(lst)}

    @_safe(lambda: {'parse': 1, 'playUrl': '', 'url': ''})
    def playerContent(self, flag, id, vipFlags):
        raw_id = str(id or '')
        m = re.match(r'^(\d+)\|(\d+)\|(\d+)$', raw_id)
        if not m:
            return {'parse': 1, 'playUrl': '', 'url': raw_id}
        wk, lid, ep = m.group(1), m.group(2), int(m.group(3))
        play_page = '%s/play/%s/%s/%d' % (HOST, wk, lid, ep + 1)
        html = self._get_html('/play/%s/%s/%d' % (wk, lid, ep + 1))
        raw = ''
        player = ''
        mode = ''
        if html:
            bm = re.search(r'<script id="playBootData"[^>]*>(.*?)</script>', html, re.S)
            if bm:
                try:
                    bd = json.loads(bm.group(1))
                    pb = bd.get('playback') or {}
                    raw = pb.get('raw_url') or ''
                    player = pb.get('player') or ''
                    mode = pb.get('mode') or ''
                except Exception:
                    raw = ''
        if raw:
            low = raw.lower()
            if '.m3u8' in low or '.mp4' in low:
                return {'parse': 0, 'playUrl': '', 'url': raw,
                        'header': {'User-Agent': UA, 'Referer': HOST + '/'}}
            # 资源站线路(jlplayer)：raw_url 是外站播放页，页内直接带 m3u8
            if player == 'jlplayer' or '/s/' in raw:
                try:
                    ext = self._get_html(raw, referer=HOST + '/')
                    mm = re.search(r'https?://[^"\'\s<>\\]+\.m3u8[^"\'\s<>\\]*', ext or '')
                    if mm:
                        u = mm.group(0)
                        purl = urllib.parse.urlsplit(u)
                        return {'parse': 0, 'playUrl': '', 'url': u,
                                'header': {'User-Agent': UA,
                                           'Referer': '%s://%s/' % (purl.scheme, purl.netloc)}}
                except Exception:
                    pass
            # 官方网页(腾讯/优酷/芒果/B站/爱奇艺/人人)交给宿主解析
            return {'parse': 1, 'playUrl': '', 'url': raw}
        return {'parse': 1, 'playUrl': '', 'url': play_page}

    def isVideoFormat(self, url):
        return bool(re.search(r'\.(m3u8|mp4|flv)', str(url or ''), re.I))

    def manualVideoCheck(self):
        return False

    def localProxy(self, param):
        return None

    def destroy(self):
        try:
            if self._sess and self._sess[0] == 'req':
                self._sess[1].close()
        except Exception:
            pass
        self._sess = None


if __name__ == '__main__':
    pass
