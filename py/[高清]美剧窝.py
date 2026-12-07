# -*- coding: utf-8 -*-
# ============================================================================
# [高清]美剧窝 —— mjwo.net Python 源
#
# 官方永久防失联发布页：https://www.1mj.cc/
#   （2026-11-30 实测：发布页只列三条，主域名 www.mjwo.net、备用一 www.imjw.cc、
#     备用二 www.meijuwo.org（.org 实测 403，脚本仍留作最后兜底）；另有镜像 www.meijuwo.cc）
#
# 站点形态（2026-11-30 实测，MacCMS 10 + myui 模板，非定制皮）：
#   /                                  首页，多个 myui-panel 板块（最新美剧 / 美剧排行榜 / 最新电影 …）
#   /show/{type}/                      分类（type = dianying / meiju / gangju / 各类型片拼音），24 条/页
#   /show/{type}/page/{n}/             分类翻页（**不是** /type/{slug}-{n}/，那是 /type/ 老路由的写法）
#   /show/{type}/class/{剧情}/         筛选：class 剧情 / year 年份 / isend 完结|连载 / by time|hits|score
#   /vod/{vid}/                        详情，单个「云播」线路 + 选集 /play/{vid}-1-{nid}/
#   /play/{vid}-{sid}-{nid}/           播放页，var player_aaaa={...,"url":"CMjYzNzNfMG1hYw=="}
#   /index.php/ajax/suggest?mid=1&wd=  搜索（站内 /search/--/ 是「系统安全验证」门禁，只有 suggest 可用）
#
# 筛选（关键）：
#   页面里每个筛选项都是**保留当前条件的完整相对路径**，例如在 /show/meiju/class/剧情/ 上，
#   年份 2025 的链接是 /show/meiju/class/剧情/year/2025/，排序的链接是 /show/meiju/by/score/class/剧情/。
#   所以不能直接把整条路径当值（会把别的维度一起带回去），脚本按「组 → 只取本组变化的那个键」拆解，
#   再用固定顺序 area/class/year/isend/by 重新拼，多选互不覆盖。
#
# 取流（与「美剧2046」同源同后端，链路完全一致）：
#   播放页 player_aaaa 是 `from:juhe`，/static/js/playerconfig.js 里
#       juhe.parse = "//edge.apiimg.com/super.php?id="
#   真链 = GET https://edge.apiimg.com/super.php?id=<player_aaaa.url 原样 unquote>
#   返回 HTML 里 window.PLAYER_CONFIG.lineList 是线路表（实测 5~7 条，带 name/url）。
#   注意：
#     · player_aaaa.url 不是标准 MacCMS 加密串，**不能**先 base64 解码（解出垃圾），unquote 后原样传；
#     · lineList 是 JS 对象（键不带引号），要按方括号配对切出来再 loads；
#     · jisuzyv / xluuss 两条线是 AES-128 且 #EXT-X-KEY URI="enc.key" 为相对路径，
#       playerContent 必须带 "adblock": 0，否则壳的 m3u8 过滤代理会改写 base → 取不到 key → 黑屏。
#     · 每条线 token 有时效（expires ≈ 1 小时），必须现取现用。
# ============================================================================
import json
import re
import sys
import time
import urllib.parse

import requests
from concurrent.futures import ThreadPoolExecutor

try:
    from base.spider import Spider as BaseSpider
except ImportError:
    sys.path.append('..')
    try:
        from base.spider import Spider as BaseSpider
    except ImportError:
        BaseSpider = object

# ---------------------------------------------------------------- 常量
KEY = 'mjwo'

HOSTS = [
    'https://www.mjwo.net',
    'https://www.imjw.cc',          # 备用一（发布页）
    'https://www.meijuwo.cc',       # 镜像（同模板同数据）
]

PUBLISH_PAGE = 'https://www.1mj.cc/'   # 官方永久防失联发布页
PUBLISH_MAIL = ''                      # 发布页无邮箱，仅三条域名

SUPER_API = 'https://edge.apiimg.com/super.php?id='   # playerconfig.js 里 juhe.parse

UA = ('Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 '
      '(KHTML, like Gecko) Chrome/126.0.0.0 Safari/537.36')

TIMEOUT = 12
PAGE_SIZE = 24                 # 站点固定 24 条/页（实测）
SLOT_ORDER = ('area', 'class', 'year', 'isend', 'by')   # 拼筛选 URL 的固定顺序

CLASSES = [
    ('meiju', '美剧'),
    ('dianying', '电影'),
    ('gangju', '港剧'),
    ('dongzuopian', '动作片'),
    ('xijupian', '喜剧片'),
    ('aiqingpian', '爱情片'),
    ('kehuanpian', '科幻片'),
    ('kongbupian', '恐怖片'),
    ('juqingpian', '剧情片'),
    ('zhanzhengpian', '战争片'),
    ('donghuapian', '动画片'),
]

_HEAD = {
    'User-Agent': UA,
    'Accept': 'text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8',
    'Accept-Language': 'zh-CN,zh;q=0.9,en;q=0.8',
}

_HOST = HOSTS[0]
_SESS = None
_CACHE = {}
_FILTERS = {}         # type -> (ts, [{key,gk,name,value:[{n,v}]}])
_LAST_LINE = {}       # 'vid|nid' -> 上次出流的线路下标
_TRIES = {}           # 'vid|nid' -> (时间戳, 连续重试次数)
_LINES_CACHE = {}     # 'vid|sid|nid' -> (ts, [(name, url)])


# ---------------------------------------------------------------- 基础
def _session():
    global _SESS
    if _SESS is None:
        _SESS = requests.Session()
        _SESS.headers.update(_HEAD)
    return _SESS


def abs_url(u):
    u = (u or '').strip()
    if not u:
        return ''
    if u.startswith('//'):
        return 'https:' + u
    if u.startswith('http'):
        return u
    if not u.startswith('/'):
        u = '/' + u
    return (_HOST or HOSTS[0]) + u


def fetch(path, referer=None, timeout=TIMEOUT, cache=0, minlen=300):
    """GET 页面，带主备域名轮换与简单内存缓存。失败返回空串。"""
    global _HOST
    ck = (path, referer)
    if cache:
        ent = _CACHE.get(ck)
        if ent and (time.time() - ent[0]) < cache:
            return ent[1]
    hosts = ([_HOST] if _HOST else []) + [h for h in HOSTS if h != _HOST]
    for host in hosts:
        url = path if path.startswith('http') else host + path
        try:
            hdr = {}
            if referer:
                hdr['Referer'] = referer
            r = _session().get(url, headers=hdr, timeout=timeout,
                               verify=False, allow_redirects=True)
            if r.status_code == 200 and r.text and len(r.text) >= minlen:
                r.encoding = 'utf-8'
                _HOST = host
                if cache:
                    _CACHE[ck] = (time.time(), r.text)
                return r.text
        except Exception:
            continue
    return ''


def clean(s):
    s = re.sub(r'<[^>]+>', '', s or '')
    s = (s.replace('&nbsp;', ' ').replace('&amp;', '&').replace('&lt;', '<')
          .replace('&gt;', '>').replace('&quot;', '"').replace('&#39;', "'")
          .replace('&hellip;', '…').replace('&#160;', ' ').replace('&middot;', '·'))
    return re.sub(r'\s+', ' ', s).strip()


def _pic(u):
    u = (u or '').strip()
    if not u or 'nopic' in u or 'placeholder' in u or 'loading.gif' in u:
        return ''
    if u.startswith('//'):
        u = 'https:' + u
    return u if u.startswith('http') else abs_url(u)


# ---------------------------------------------------------------- 卡片
_RE_ITEM = re.compile(r'<li[^>]*>\s*<div class="myui-vodlist__box">(.*?)</li>', re.S)
_RE_HREF = re.compile(r'href="/vod/(\d+)/"')
_RE_TITLE = re.compile(r'title="([^"]+)"')
_RE_ORIG = re.compile(r'data-original="([^"]+)"')
_RE_REMARK = re.compile(r'<span class="pic-text[^"]*">\s*([^<]*)</span>', re.S)
_RE_META = re.compile(r'<p class="text[^"]*">\s*([^<]*)</p>', re.S)
_RE_H3 = re.compile(r'<h3 class="title">\s*(.*?)\s*</h3>', re.S)


def _cards(html, labeled=False):
    """myui 卡片：<li><div class="myui-vodlist__box"> … </li>。labeled=True 时带板块名。"""
    out, seen = [], set()
    for m in _RE_ITEM.finditer(html or ''):
        body = m.group(1)
        hid = _RE_HREF.search(body)
        if not hid:
            continue
        vid = hid.group(1)
        if vid in seen:
            continue
        t = _RE_TITLE.search(body)
        name = clean(t.group(1)) if t else ''
        if not name:
            h4 = re.search(r'<h4[^>]*>\s*<a[^>]*>(.*?)</a>', body, re.S)
            name = clean(h4.group(1)) if h4 else ''
        if not name:
            continue
        img = _RE_ORIG.search(body)
        rk = _RE_REMARK.search(body)
        mt = _RE_META.search(body)
        meta = clean(mt.group(1)) if mt else ''
        ym = re.search(r'(?:19|20)\d{2}', meta)
        seen.add(vid)
        it = {
            'vod_id': vid,
            'vod_name': name,
            'vod_pic': _pic(img.group(1) if img else ''),
            'vod_remarks': clean(rk.group(1)) if rk else '',
            'vod_year': ym.group(0) if ym else '',
        }
        if labeled:
            head = html.rfind('<h3 class="title">', 0, m.start())
            if head > 0:
                hm = _RE_H3.match(html, head)
                it['type_name'] = clean(hm.group(1)) if hm else ''
        out.append(it)
    return out


# ---------------------------------------------------------------- 筛选
def _kv(path):
    """把 /show/{type}/{k}/{v}/{k}/{v}/ 拆成 {k: v}（v 保持 percent-encoded 原样）。"""
    segs = [x for x in (path or '').split('?')[0].strip('/').split('/') if x]
    if len(segs) < 2 or segs[0] not in ('show', 'type'):
        return {}
    kv, i = {}, 2
    while i + 1 < len(segs):
        k = segs[i]
        if k == 'page':
            break
        kv[k] = segs[i + 1]
        i += 2
    return kv


def _filter_groups(typ, refresh=False):
    """从 /show/{type}/ 反解筛选维度。

    站点每个选项都是「保留当前条件的整条路径」，且排序组会把 by 插到最前面，
    所以逐组挑出「值变化最多的那个键」作为本组维度，取值时只保留这一个键。
    """
    hit = _FILTERS.get(typ)
    if hit and not refresh and (time.time() - hit[0]) < 1800:
        return hit[1]
    html = fetch('/show/%s/' % typ, cache=1800)
    groups = []
    for m in re.finditer(r'<a class="btn text-muted">([^<]+)</a>(.*?)</ul>', html or '', re.S):
        name = clean(m.group(1))
        pairs = []
        for u, t in re.findall(r'<a[^>]+href="([^"]+)"[^>]*>([^<]+)</a>', m.group(2)):
            if '/show/' not in u:
                continue
            pairs.append((u, clean(t)))
        if not pairs:
            continue
        kvs = [_kv(u) for u, _ in pairs]
        keys = set()
        for k in kvs:
            keys |= set(k.keys())
        gk, best = '', -1
        for k in keys:
            n = len({kv.get(k) for kv in kvs})
            if n > best:
                gk, best = k, n
        if not gk:
            continue
        # 排序组站点没有「全部」链接，第一项就叫「默认」（= 按时间）
        has_all = any(clean(t) == '全部' for _, t in pairs)
        opts, seen = [{'n': '全部' if has_all else '默认', 'v': ''}], set()
        for (u, t), kv in zip(pairs, kvs):
            v = kv.get(gk, '')
            if not v or v in seen:
                continue
            seen.add(v)
            opts.append({'n': t, 'v': gk + '|' + v})
        if len(opts) > 1:
            groups.append({'key': 'f%d' % len(groups), 'gk': gk,
                           'name': name, 'value': opts})
    _FILTERS[typ] = (time.time(), groups)
    return groups


def _mk_filters():
    return dict((t, _filter_groups(t)) for t, _ in CLASSES)


def _paged(page, html, vlist):
    """组装分类结果：页数取页面右下角「当前/总页」的 btn-warm。"""
    pagecount = 0
    m = re.search(r'<a class="btn btn-warm">\d+/(\d+)</a>', html or '')
    if m:
        pagecount = int(m.group(1))
    if not pagecount:
        pagecount = page if len(vlist) >= PAGE_SIZE else max(1, page)
    return {'page': page, 'pagecount': pagecount, 'limit': PAGE_SIZE,
            'total': pagecount * PAGE_SIZE, 'list': vlist}


# ---------------------------------------------------------------- 取流
def _js_array(text, key):
    """从 JS 对象里切出 key: [ ... ] 这段（数组本身是合法 JSON，但外层键不带引号）。"""
    i = text.find(key)
    if i < 0:
        return None
    i = text.find('[', i)
    if i < 0:
        return None
    depth, j, instr, esc = 0, i, False, False
    while j < len(text):
        c = text[j]
        if instr:
            if esc:
                esc = False
            elif c == '\\':
                esc = True
            elif c == '"':
                instr = False
        else:
            if c == '"':
                instr = True
            elif c == '[':
                depth += 1
            elif c == ']':
                depth -= 1
                if depth == 0:
                    return text[i:j + 1]
        j += 1
    return None


def _play_cfg(vid, sid, nid, referer=None):
    """播放页 → player_aaaa（严格 JSON）。"""
    html = fetch('/play/%s-%s-%s/' % (vid, sid, nid), referer=referer)
    if not html:
        return None
    m = re.search(r'var player_aaaa=(\{.*?\})\s*</script>', html, re.S)
    if not m:
        return None
    try:
        return json.loads(m.group(1))
    except Exception:
        return None


def _lines(vid, sid, nid, referer=None):
    """→ [(name, url)]，按站点给的顺序。45s 内同集重复调用复用（token 有效期）。"""
    ck = '%s|%s|%s' % (vid, sid, nid)
    hit = _LINES_CACHE.get(ck)
    if hit and (time.time() - hit[0]) < 45:
        return hit[1]
    cfg = _play_cfg(vid, sid, nid, referer)
    if not cfg:
        return []
    raw = str(cfg.get('url') or '')
    q = urllib.parse.unquote(raw)                  # 注意：不是 base64 解码
    if not q:
        return []
    api = SUPER_API + urllib.parse.quote(q, safe='')
    try:
        r = _session().get(api, timeout=TIMEOUT, verify=False,
                           headers={'Referer': abs_url('/')})
        txt = r.text or ''
    except Exception:
        return []
    i0 = txt.find('window.PLAYER_CONFIG')
    arr = _js_array(txt[i0:] if i0 > 0 else txt, 'lineList')
    if not arr:
        return []
    try:
        data = json.loads(arr)
    except Exception:
        return []
    out = []
    for it in data or []:
        u = str(it.get('url') or '').strip()
        if not u.startswith('http'):
            continue
        out.append((clean(it.get('name')) or ('线路%d' % (len(out) + 1)), u))
    if out:
        _LINES_CACHE[ck] = (time.time(), out)
        if len(_LINES_CACHE) > 60:
            for k in list(_LINES_CACHE.keys())[:20]:
                _LINES_CACHE.pop(k, None)
    return out


def _real(b):
    """判真：≥512B 且不是纯文本桩；0x47/ts、ftyp/mp4、AES 密文都算真。"""
    if not b or len(b) < 512:
        return False
    head = b[:256]
    if b'\x00' in head:
        return True
    try:
        txt = head.decode('utf-8')
        if re.fullmatch(r'[\x09\x0a\x0d\x20-\x7e]*', txt):
            return False
    except Exception:
        return True
    return True


def _probe(u):
    """真取流确认：m3u8 可读且（能跟到分片时）首片是真数据。"""
    try:
        r = requests.get(u, headers={'User-Agent': UA, 'Referer': abs_url('/'),
                                     'Range': 'bytes=0-4095'},
                         timeout=10, verify=False, allow_redirects=True)
        if r.status_code not in (200, 206):
            return False
        b = r.content or b''
        if b'#EXTM3U' in b[:2048]:
            segs = [x.strip() for x in r.text.splitlines()
                    if x.strip() and not x.startswith('#')]
            if not segs:
                return False
            su = urllib.parse.urljoin(r.url, segs[0])
            sr = requests.get(su, headers={'User-Agent': UA, 'Referer': abs_url('/'),
                                           'Range': 'bytes=0-4095'},
                              timeout=10, verify=False, allow_redirects=True)
            if sr.status_code not in (200, 206):
                return False
            return _real(sr.content)
        return _real(b)
    except Exception:
        return False


_PROBE_BUDGET = 8     # 单条线路判定上限（秒）。真线常见 2~4s，偶有 12s 的慢线；
                      # 取 8s 既不让慢线把首播拖到 20s，也不至于把只是慢的线误杀。


def _pick_line(order, limit=6):
    """并发探活候选线路，按站点顺序取第一个可用的。

    串行探活最坏 4×12s，实测《复联3》首播拖到 33s。这里 6 条同时探，**判定仍按
    站点顺序**：从 0 号依次落定，可用就立刻返回（其余还在跑的撒手不管），不可用才
    看下一条。总耗时上限 = _PROBE_BUDGET，与线路数无关；0 号 2s 成功就 2s 出结果，
    不会被慢线拖住。
    """
    cand = order[:limit]
    if not cand:
        return None
    if len(cand) == 1:
        return cand[0] if _probe(cand[0][1]) else None
    ex = ThreadPoolExecutor(max_workers=len(cand))
    try:
        futs = [ex.submit(_probe, u) for _, u in cand]
        end = time.time() + _PROBE_BUDGET
        for i in range(len(cand)):
            f = futs[i]
            ok = False
            if f.done():                 # 已经探完的不吃预算（前面的坏线把预算耗光也要能取到）
                try:
                    ok = bool(f.result(timeout=0))
                except Exception:
                    ok = False
            else:
                left = end - time.time()
                if left > 0:
                    try:
                        ok = bool(f.result(timeout=left))
                    except Exception:    # 超时 / 取消 / 内部异常，一律当不可用
                        ok = False
            if ok:
                return cand[i]
        return None
    finally:
        ex.shutdown(wait=False)          # 别等慢线，探完就撒手（py3.8 无 cancel_futures）


# ---------------------------------------------------------------- 详情
def _episodes(html):
    """→ [(线路名, [(集名, '/play/vid-sid-nid/')])]，本站基本只有 1 条「云播」。"""
    tabs = {}
    for m in re.finditer(r'href="#playlist(\d+)"[^>]*>([^<]+)</a>', html or ''):
        tabs[m.group(1)] = clean(m.group(2))
    out = []
    for m in re.finditer(r'id="playlist(\d+)"(.*?)(?=<div id="playlist|\Z)', html or '', re.S):
        sid, body = m.group(1), m.group(2)
        eps, seen = [], set()
        for a, b, cc, t in re.findall(
                r'<a[^>]+href="/play/(\d+)-(\d+)-(\d+)/"[^>]*>([^<]*)</a>', body):
            key = '%s|%s|%s' % (a, b, cc)
            if key in seen:
                continue
            seen.add(key)
            eps.append((clean(t) or ('第%s集' % cc), key))
        if eps:
            out.append((tabs.get(sid) or '云播', eps))
    return out


def _parse_detail(html, vid):
    vod = {'vod_id': str(vid)}

    # 片名 / 年份：<h1 class="title">名 <span class="year">(2026)</span></h1>
    m = re.search(r'<h1 class="title">(.*?)</h1>', html, re.S)
    name, year = '', ''
    if m:
        raw = m.group(1)
        y = re.search(r'class="year"[^>]*>\s*\(?(\d{4})\)?', raw)
        if y:
            year = y.group(1)
            raw = re.sub(r'<span class="year".*?</span>', '', raw, flags=re.S)
        name = clean(raw)
    if not name:
        t = re.search(r'<title>(.*?)</title>', html, re.S)
        name = re.sub(r'^《([^》]+)》.*$', r'\1', clean(t.group(1))) if t else ''
    vod['vod_name'] = name
    vod['vod_year'] = year

    # 海报
    pic = ''
    p = re.search(r'class="myui-content__thumb".*?data-original="([^"]+)"', html, re.S)
    if p:
        pic = _pic(p.group(1))
    if not pic:
        p = re.search(r'<meta property="og:image" content="([^"]+)"', html)
        pic = _pic(p.group(1)) if p else ''
    vod['vod_pic'] = pic

    # 备注：<p class="otherbox">更新至8集，最后更新于 21分钟前</p>
    rk = re.search(r'<p class="otherbox">(.*?)</p>', html, re.S)
    rem = clean(rk.group(1)) if rk else ''
    vod['vod_remarks'] = rem.split('，')[0].strip()

    # 分类 / 地区：<a href="/show/6/">美剧</a>、<a href="/show/6/area/美国/">美国</a>
    cls = [clean(x) for x in re.findall(r'href="/show/\d+/class/[^"]*"[^>]*>([^<]+)</a>', html)]
    area = re.search(r'href="/show/\d+/area/[^"]*"[^>]*>([^<]+)</a>', html)
    vod['type_name'] = '/'.join([c for c in cls if c][:3])
    vod['vod_area'] = clean(area.group(1)) if area else ''

    # 主演 / 导演 / 又名
    def _field(label):
        mm = re.search(r'<span class="text-muted[^"]*">%s：</span>(.*?)</p>' % label, html, re.S)
        if not mm:
            return ''
        return clean(re.sub(r'&nbsp;', ' ', mm.group(1)))

    actor = _field('主演')
    director = _field('导演')
    vod['vod_actor'] = '' if actor == '未知' else actor
    vod['vod_director'] = '' if director == '未知' else director
    alias = _field('又名')

    # 简介
    c = re.search(r'class="col-pd text-collapse content"[^>]*>(.*?)</div>', html, re.S)
    desc = clean(c.group(1)) if c else ''
    if not desc:
        c = re.search(r'<meta name="description" content="([^"]+)"', html)
        desc = clean(c.group(1)) if c else ''
    intro = desc
    if alias:
        intro = '又名：%s\n\n%s' % (alias, intro)
    intro = (intro + '\n\n【永久防失联】%s' % PUBLISH_PAGE).strip()
    vod['vod_content'] = intro

    # 播放列表
    groups = _episodes(html)
    if groups:
        vod['vod_play_from'] = '$$$'.join([g[0] for g in groups])
        vod['vod_play_url'] = '$$$'.join(
            ['#'.join(['%s$%s' % (n, u) for n, u in g[1]]) for g in groups])
    else:
        vod['vod_play_from'] = ''
    return vod


# ---------------------------------------------------------------- Spider
class Spider(BaseSpider):

    def init(self, extend=''):
        self.extend = extend or ''

    def getName(self):
        return '美剧窝'

    def isVideoFormat(self, url):
        return bool(url) and '.m3u8' in str(url)

    def manualVideoCheck(self):
        return False

    def destroy(self):
        pass

    # -------------------------------------------------- 首页
    def homeContent(self, filter):
        html = fetch('/', cache=180)
        videos = _cards(html, labeled=True) if html else []
        if len(videos) > 120:
            videos = videos[:120]
        classes = [{'type_id': t, 'type_name': n} for t, n in CLASSES]
        filters = {}
        if filter:
            try:
                filters = _mk_filters()
            except Exception:
                filters = {}
        return {'class': classes, 'filters': filters, 'list': videos}

    def homeVideoContent(self):
        return {'list': []}

    # -------------------------------------------------- 分类
    def categoryContent(self, tid, pg, filter, extend):
        typ = str(tid or 'meiju')
        if typ not in [t for t, _ in CLASSES]:
            typ = 'meiju'
        try:
            page = max(1, int(pg or 1))
        except Exception:
            page = 1

        groups = []
        try:
            groups = _filter_groups(typ)
        except Exception:
            groups = []

        # 取值：FongMi 传 dict；个别壳传 "v1$$$v2..." 字符串
        picked = {}
        raws = []
        if isinstance(extend, dict):
            for g in groups:
                v = extend.get(g['key']) or extend.get(g['name']) or ''
                if v and str(v).strip() not in ('全部', 'None'):
                    raws.append(str(v))
        else:
            for v in str(extend or '').split('$$$'):
                v = v.strip()
                if v and v not in ('全部', 'None'):
                    raws.append(v)
        for raw in raws:
            if '|' in raw and '/' not in raw:       # 本脚本的 "键|值"
                k, v = raw.split('|', 1)
                picked[k] = v
            else:                                    # 兼容直接传整条 /show/ 路径
                for k, v in _kv(raw).items():
                    picked[k] = v

        def build(pg):
            parts = []
            for k in SLOT_ORDER:
                if picked.get(k):
                    parts += [k, picked[k]]
            if pg > 1:
                parts += ['page', str(pg)]
            return '/show/%s/%s' % (typ, ('/' + '/'.join(parts) + '/') if parts else '/')

        html = fetch(build(page), cache=120)
        vlist = _cards(html) if html else []
        if not vlist and picked:
            # 多维度叠加时站点偶尔会漏（例：剧情 + 完结 + 评分），逐级去掉排序 / 状态重取
            for drop in ('by', 'isend'):
                if not picked.get(drop):
                    continue
                bak = picked.pop(drop)
                html = fetch(build(page), cache=120)
                vlist = _cards(html) if html else []
                if vlist:
                    break
                picked[drop] = bak
        return _paged(page, html, vlist)

    # -------------------------------------------------- 搜索
    def searchContent(self, key, quick, pg='1'):
        out = []
        key = str(key or '').strip()
        if not key:
            return {'list': out}
        # 站内 /search/--/ 是「系统安全验证」门禁，只有 suggest 接口可用
        txt = fetch('/index.php/ajax/suggest?mid=1&wd=' + urllib.parse.quote(key),
                    referer=abs_url('/'), timeout=15, minlen=20)
        if not txt:
            return {'list': out}
        try:
            j = json.loads(txt)
        except Exception:
            return {'list': out}
        for it in (j.get('list') or []):
            vid = str(it.get('id') or '')
            if not vid:
                continue
            out.append({
                'vod_id': vid,
                'vod_name': str(it.get('name') or ''),
                'vod_pic': _pic(str(it.get('pic') or '')),
                'vod_remarks': '美剧窝',
            })
        return {'list': out}

    # -------------------------------------------------- 详情
    def detailContent(self, ids):
        vid = str(ids[0] if isinstance(ids, list) and ids else ids)
        vid = re.sub(r'\D', '', vid) or vid
        html = fetch('/vod/%s/' % vid, cache=300)
        if not html:
            return {'list': []}
        return {'list': [_parse_detail(html, vid)]}

    # -------------------------------------------------- 播放
    def playerContent(self, flag, id, vipFlags):
        raw = str(id or '').strip()
        if raw.startswith('/play/'):
            m = re.match(r'/play/(\d+)-(\d+)-(\d+)/?', raw)
            if not m:
                return {'parse': 0, 'url': abs_url(raw)}
            vid, sid, nid = m.group(1), m.group(2), m.group(3)
        elif raw.count('|') == 2:
            vid, sid, nid = raw.split('|')
        else:
            return {'parse': 0, 'url': raw if raw.startswith('http') else abs_url(raw)}

        header = {'User-Agent': UA, 'Referer': abs_url('/')}
        # token 有时效，不能缓存播放页/线路表
        lines = _lines(vid, sid, nid, referer=abs_url('/vod/%s/' % vid))
        if not lines:
            return {'parse': 1,
                    'url': abs_url('/play/%s-%s-%s/' % (vid, sid, nid)),
                    'header': header}

        tk = '%s|%s' % (vid, nid)
        now = time.time()
        ent = _TRIES.get(tk)
        if ent and (now - ent[0]) < 5:
            tries = ent[1]                 # 5s 内重复（预览→全屏）不换线
        else:
            tries = (ent[1] + 1) if ent else 0
        _TRIES[tk] = (now, tries)
        start = (_LAST_LINE.get(tk, 0) + tries) % max(1, len(lines))
        order = [lines[(start + i) % len(lines)] for i in range(len(lines))]

        pick = _pick_line(order)
        if pick:
            name, u = pick
            _LAST_LINE[tk] = lines.index((name, u))
            # adblock=0：本地不改写，别让壳再套一层 m3u8 过滤代理
            # （jisuzyv / xluuss 的 #EXT-X-KEY URI="enc.key" 是相对路径，被改写就取不到 key）
            return {'parse': 0, 'url': u, 'header': header, 'adblock': 0}

        # 全部探活失败：交壳 WebView 试站点自带播放器
        return {'parse': 1,
                'url': abs_url('/play/%s-%s-%s/' % (vid, sid, nid)),
                'header': header}

    # -------------------------------------------------- 其它
    def localProxy(self, param):
        return [404, 'text/plain', 'Not Found']

    def liveContent(self, url=''):
        return {'list': []}
