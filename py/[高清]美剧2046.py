# -*- coding: utf-8 -*-
# ============================================================================
# [高清]美剧2046 —— mj2046.cc Python 源
#
# 官方永久防失联发布页：https://mj2046.com/
#   （2026-11-30 实测：发布页只列一条主线路 mj2046.cc，备用 A~D 全部「待启用」，
#     Telegram 入口是占位 #，另有邮箱 mj2046@proton.me 可自动回复最新地址）
#
# 站点形态（2026-11-30 实测，非 MacCMS 默认模板，Tailwind + Alpine 定制皮）：
#   /                                  首页，板块：热门美剧推荐（3 tab）/ 追剧日历 /
#                                      美剧热播榜（Top10）/ 电影（2 tab）
#   /list/{tv|movie}.html              普通列表页，24 条/页，分页 /list/tv-2.html
#   /show/{type}-...-.html             筛选路由（12 段短横线占位，见下）
#   /show/-----------.html             全站汇总列表（12 段全空），按更新时间倒序 = 「最新」页
#   /label/new.html                    站点自带「最新更新」，但卡片是 update-entry 结构且只有 1 页，
#                                      脚本不用它，改走上面 /show/ 全空段路由（24 条/页、可翻页、total 4228）
#   /vod/{vid}.html                    详情，云播单源 + 选集 /play/{vid}-1-{nid}.html
#   /play/{vid}-{sid}-{nid}.html       播放页，var player_aaaa={...,"url":"%43%4D..."}
#   /index.php/ajax/suggest?mid=1&wd=  搜索（JSON，唯一可用的搜索通道）
#
# 筛选路由（关键，12 段，实测逐槽验证）：
#   /show/{type}-{?}-{?}-{class}-{?}-{?}-{?}-{?}-{page}-{year}-{state}.html
#     槽 0  = type（tv / movie）
#     槽 3  = 剧情（tv 34 项 / movie 26 项）
#     槽 8  = 页码
#     槽 10 = 年份（2026…2000，或年代首年 2010）
#     槽 11 = 年代末年（2019）／状态（连载·完结）
#   movie 另有「频道」维度（喜剧片/动作片…）与「地区」维度，槽位由页面反解，不写死。
#   已知站点自身 BUG：年份 + 状态 同时给会返回 0 条（2025-连载 = 0），脚本会自动去掉状态重取。
#
# 取流（关键）：
#   播放页的 player_aaaa 是 `from:juhe`，parse 模板写在 /static/js/playerconfig.js：
#       juhe.parse = "//edge.apiimg.com/super.php?id="
#   所以真链 = GET https://edge.apiimg.com/super.php?id=<player_aaaa.url 原样>，
#   返回 HTML 里 window.PLAYER_CONFIG.lineList 就是线路表（5~7 条，带 name/url）。
#   注意：
#     · player_aaaa.url 是「%XX 转义后的、带 C 前缀的 base64」，**不能**按 MacCMS 常规
#       先 base64 解码再拼，直接 unquote 后整串丢给 super.php 才有效（解码后是垃圾字节）。
#     · lineList 是 JS 对象（lineList: 键不带引号），不是严格 JSON，得按括号配对切出来再 loads。
#     · 其中 jisuzyv / xluuss 两条线是 AES-128 且 #EXT-X-KEY URI="enc.key" 为**相对路径**，
#       一旦被壳的 m3u8 过滤代理改写播放列表就会去错 base 取 key（整条黑屏），
#       故 playerContent 必须返回 "adblock": 0 让壳不要二次代理。
#     · 每条线的 token 有时效（expires≈1 小时），必须现取现用，不能缓存。
# ============================================================================
import json
import re
import sys
import time
import urllib.parse
from concurrent.futures import ThreadPoolExecutor

import requests

try:
    from base.spider import Spider as BaseSpider
except ImportError:
    sys.path.append('..')
    try:
        from base.spider import Spider as BaseSpider
    except ImportError:
        BaseSpider = object

# ---------------------------------------------------------------- 常量
KEY = 'mj2046'

HOSTS = [
    'https://www.mj2046.cc',
    'https://mj2046.cc',            # 302 → www
]

PUBLISH_PAGE = 'https://mj2046.com/'   # 官方永久防失联发布页
PUBLISH_MAIL = 'mj2046@proton.me'      # 发任意邮件自动回复最新地址

SUPER_API = 'https://edge.apiimg.com/super.php?id='   # playerconfig.js 里 juhe.parse

UA = ('Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 '
      '(KHTML, like Gecko) Chrome/126.0.0.0 Safari/537.36')

TIMEOUT = 12
PAGE_SIZE = 24
SLOTS = 12                      # /show/ 路由固定 12 段
SLOT_PAGE = 8

NEW_TID = 'new'                 # 虚拟分类：全站按更新时间倒序（/show/ 全空段路由）

CLASSES = [
    (NEW_TID, '最新'),
    ('tv', '美剧'),
    ('movie', '电影'),
]

_HEAD = {
    'User-Agent': UA,
    'Accept': 'text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8',
    'Accept-Language': 'zh-CN,zh;q=0.9,en;q=0.8',
}

_HOST = HOSTS[0]
_SESS = None
_CACHE = {}
_FILTERS = {}         # type -> (ts, [{key,name,value:[{n,v}]}])
_LAST_LINE = {}       # 'vid|nid' -> 上次出流的线路下标
_TRIES = {}           # 'vid|nid' -> (时间戳, 连续重试次数)，用于重试换线
_LINES_CACHE = {}     # 'vid|sid|nid' -> (ts, [(name, url)])，短缓存，避免壳连调两次时重复取链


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
    """GET 页面，简单内存缓存。返回文本，失败返回空串。"""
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
                _HOST = host
                r.encoding = 'utf-8'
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
          .replace('&hellip;', '…').replace('&#160;', ' '))
    return re.sub(r'\s+', ' ', s).strip()


def _num(s, d=0):
    try:
        return int(re.sub(r'\D', '', str(s)) or d)
    except Exception:
        return d


# ---------------------------------------------------------------- 卡片
_RE_CARD = re.compile(r'<a href="/vod/(\d+)\.html"[^>]*>(.*?)</a>', re.S)
_RE_H3 = re.compile(r'<h3[^>]*>(.*?)</h3>', re.S)
_RE_IMG = re.compile(r'<img[^>]*\ssrc="([^"]+)"[^>]*>')
_RE_REMARK = re.compile(r'class="vod-remark"[^>]*>(.*?)<', re.S)
_RE_SCORE = re.compile(r'class="card-score"[^>]*>.*?([\d.]+)', re.S)
_RE_SUB = re.compile(r'<p[^>]*>(.*?)</p>', re.S)


def _pic(u):
    u = (u or '').strip()
    if not u or 'nopic' in u or 'placeholder' in u:
        return ''
    if u.startswith('//'):
        u = 'https:' + u
    return u if u.startswith('http') else abs_url(u)


def _cards(html):
    out, seen = [], set()
    for m in _RE_CARD.finditer(html or ''):
        vid, body = m.group(1), m.group(2)
        if vid in seen:
            continue
        h3 = _RE_H3.search(body)
        name = clean(h3.group(1)) if h3 else ''
        if not name:
            continue
        img = _RE_IMG.search(body)
        remark = _RE_REMARK.search(body)
        score = _RE_SCORE.search(body)
        sub = _RE_SUB.search(body)
        rem = clean(remark.group(1)) if remark else ''
        if not rem and score:
            rem = score.group(1).strip()
        seen.add(vid)
        year = ''
        if sub:
            ym = re.search(r'(?:19|20)\d{2}', clean(sub.group(1)))
            year = ym.group(0) if ym else ''
        out.append({
            'vod_id': vid,
            'vod_name': name,
            'vod_pic': _pic(img.group(1) if img else ''),
            'vod_remarks': rem,
            'vod_year': year,
        })
    return out


# ---------------------------------------------------------------- 首页板块
_RE_SEC = re.compile(r'<section\b(.*?)</section>', re.S)
_RE_TAB = re.compile(r'<button id="([a-z\-]+-tab-[a-z]+)"[^>]*>(.*?)</button>', re.S)
_RE_PANEL = re.compile(r'<div id="([a-z\-]+-panel-[a-z]+)"')


def _home_sections(html):
    """返回 [(板块名, [卡片])]，按页面顺序。"""
    out = []
    for sec in _RE_SEC.findall(html or ''):
        if 'content-section' not in sec[:400]:
            continue
        h2 = re.search(r'<h2[^>]*>(.*?)</h2>', sec, re.S)
        base = clean(h2.group(1)) if h2 else ''
        tabs = {}
        for mm in _RE_TAB.finditer(sec):
            tabs[mm.group(1)] = clean(mm.group(2))
        panels = list(_RE_PANEL.finditer(sec))
        if panels:
            for i, pm in enumerate(panels):
                pid = pm.group(1)
                end = panels[i + 1].start() if i + 1 < len(panels) else len(sec)
                body = sec[pm.end():end]
                label = base
                tname = tabs.get(pid.replace('-panel-', '-tab-'))
                if tname:
                    label = '%s·%s' % (base, tname) if base else tname
                cards = _cards(body)
                if cards:
                    out.append((label, cards))
        else:
            cards = _cards(sec)
            if cards:
                out.append((base, cards))
    return out


# ---------------------------------------------------------------- 筛选
def _slot_map(path):
    """把 /show/ 相对路径拆成 {槽位: 值}。

    槽 0 是 type，movie 的「频道」维度会把它换成别名（comedy / action / scifi…），
    所以这里连槽 0 一起保留，由调用方决定是否覆盖 type。
    """
    segs = path.split('-')
    return dict((i, urllib.parse.unquote(v)) for i, v in enumerate(segs)
                if v)


def _filter_groups(typ, refresh=False):
    """从 /show/{type}-----------.html 反解筛选维度（每维度存整条相对路径，天然支持多槽值）。"""
    hit = _FILTERS.get(typ)
    if hit and not refresh and (time.time() - hit[0]) < 1800:
        return hit[1]
    html = fetch('/show/%s-----------.html' % typ, cache=1800)
    groups = []
    for i, blk in enumerate(re.findall(r'<div class="filter-row">(.*?)</div>\s*</div>', html, re.S)):
        lab = re.search(r'filter-label">([^<]+)<', blk)
        opts = [{'n': '全部', 'v': ''}]
        for u, t in re.findall(r'<a href="([^"]+)" class="filter-option[^"]*">([^<]+)</a>', blk):
            v = u.split('/show/', 1)[-1].replace('.html', '')
            if not v or v == typ + '-' * (SLOTS - 1):
                continue
            opts.append({'n': clean(t), 'v': v})
        if len(opts) > 1:
            groups.append({'key': 'f%d' % i, 'name': clean(lab.group(1)) if lab else ('筛选%d' % i),
                           'value': opts})
    _FILTERS[typ] = (time.time(), groups)
    return groups


def _mk_filters():
    return dict((t, _filter_groups(t)) for t, _ in CLASSES if t != NEW_TID)


def _paged(page, html, vlist):
    """分类结果统一组装（total 优先取页面 collection-result-count）。"""
    total = 0
    m = re.search(r'collection-result-count">(\d+)', html or '')
    if m:
        total = int(m.group(1))
    pagecount = (total + PAGE_SIZE - 1) // PAGE_SIZE if total else 999
    if page > pagecount and pagecount:
        pagecount = page
    return {'page': page, 'pagecount': pagecount, 'limit': PAGE_SIZE,
            'total': total or len(vlist), 'list': vlist}


# ---------------------------------------------------------------- 取流
def _js_array(text, key):
    """从 JS 对象里切出 key: [ ... ] 这段（数组是合法 JSON，但外层键不带引号）。"""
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
    html = fetch('/play/%s-%s-%s.html' % (vid, sid, nid), referer=referer)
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
    """→ [(name, url)]，按站点给的顺序。45s 内同集重复调用直接复用（token 有效期内）。"""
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
        if len(_LINES_CACHE) > 60:                 # 别无限长
            for k in list(_LINES_CACHE.keys())[:20]:
                _LINES_CACHE.pop(k, None)
    return out


def _real(b):
    """判真：≥512B 且不是纯文本桩（"OK\\n" 之类）；0x47/ts、ftyp/mp4、AES 密文都算真。"""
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


_PROBE_BUDGET = 8     # 单条线路判定上限（秒）。真线常见 2~4s，偶有 12s 的慢线（实测线路 1），
                      # 取 8s 既不让慢线把首播拖到 20s，也不至于把只是慢的线误杀。
                      # 超时即当死线换下一条；7 条全超时才回退 parse=1。


def _pick_line(order, limit=4):
    """并发探活候选线路，按传入顺序取第一个可用的。

    串行探活最坏 4×20s（_probe 内 m3u8 + 首分片各 10s），实测《复联3》首播 33s。
    这里 4 条同时探，**判定仍按传入顺序**：从 0 号依次落定，可用就立刻返回（其余
    还在跑的撒手不管），不可用才看下一条。总耗时上限 = _PROBE_BUDGET，与线路数无关；
    0 号 2s 成功就 2s 出结果，不会被慢线拖住。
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
        ex.shutdown(wait=False)             # 别等慢线，探完就撒手（py3.8 无 cancel_futures）


# ---------------------------------------------------------------- 详情
def _parse_detail(html, vid):
    vod = {'vod_id': str(vid)}

    # 片名：<h1 id="detail-title">名<span class="detail-year">2026</span></h1>
    m = re.search(r'<h1 id="detail-title"[^>]*>(.*?)</h1>', html, re.S)
    name = clean(m.group(1)) if m else ''
    year = ''
    y = re.search(r'class="detail-year"[^>]*>([^<]*)<', m.group(1)) if m else None
    if y:
        year = clean(y.group(1))
        name = clean(re.sub(r'<span class="detail-year".*?</span>', '', m.group(1)))
    if not name:
        t = re.search(r'<title>(.*?)</title>', html, re.S)
        name = re.sub(r'^《([^》]+)》.*$', r'\1', clean(t.group(1))) if t else ''
    vod['vod_name'] = name
    vod['vod_year'] = year

    # 海报：hero 背景图 → og:image
    pic = ''
    p = re.search(r'class="detail-hero-backdrop-image"[^>]*>', html)
    if p:
        s = re.search(r'\ssrc="([^"]+)"', p.group(0))
        pic = _pic(s.group(1)) if s else ''
    if not pic:
        p = re.search(r'<meta property="og:image" content="([^"]+)"', html)
        pic = _pic(p.group(1)) if p else ''
    vod['vod_pic'] = pic

    # 分类 / 地区 / 备注：chip 行里 class 与 area 链接
    type_name, area, remarks = '', '', ''
    cls = [clean(x) for x in re.findall(r'href="/search/-/class/[^"]*"[^>]*>([^<]+)</a>', html)]
    ar = [clean(x) for x in re.findall(r'href="/search/-/area/[^"]*"[^>]*>([^<]+)</a>', html)]
    type_name = '/'.join([c for c in cls if c][:3])
    area = (ar[0] if ar else '')
    rk = re.search(r'class="detail-chip-accent"[^>]*>(.*?)</span>', html, re.S)
    remarks = clean(rk.group(1)) if rk else ''
    vod['type_name'] = type_name
    vod['vod_area'] = area
    vod['vod_remarks'] = remarks

    # 导演 / 主演
    director = actor = ''
    for d in re.finditer(r'<div><b>([^<]{1,6})</b><span>(.*?)</span></div>', html, re.S):
        k, v = clean(d.group(1)), clean(d.group(2))
        if '导演' in k:
            director = v
        elif '主演' in k or '演员' in k:
            actor = v
    vod['vod_director'] = '' if director in ('未知',) else director
    vod['vod_actor'] = '' if actor in ('未知',) else actor

    # 简介
    c = re.search(r'class="detail-description"[^>]*>(.*?)</div>', html, re.S)
    desc = clean(c.group(1)) if c else ''
    if not desc:
        c = re.search(r'<p class="detail-short-blurb-text"[^>]*>(.*?)</span>', html, re.S)
        desc = clean(c.group(1)) if c else ''
    if not desc:
        c = re.search(r'<meta name="description" content="([^"]+)"', html)
        desc = clean(c.group(1)) if c else ''
    # 防失联写进简介末尾（片源无官方 APP，只有发布页 + 邮箱）
    note = '【永久发布页】%s ｜ 邮箱 %s 可自动回复最新地址' % (PUBLISH_PAGE, PUBLISH_MAIL)
    vod['vod_content'] = (desc + '\n' + note) if desc else note

    # 选集：单一「云播」源，sid 恒 1
    eps = re.findall(r'<a href="(/play/(\d+)-(\d+)-(\d+)\.html)" class="detail-episode"[^>]*>'
                     r'\s*<span>([^<]*)</span>', html, re.S)
    items, sid = [], '1'
    for href, gvid, gsid, gnid, label in eps:
        sid = gsid or sid
        ep = clean(label) or ('第%s集' % gnid)
        items.append('%s$%s|%s|%s' % (ep, gvid, gsid, gnid))
    vod['vod_play_from'] = '云播'
    vod['vod_play_url'] = '#'.join(items)
    if items:
        vod['vod_remarks'] = vod['vod_remarks'] or ('更新至%d集' % len(items))
    else:
        vod['vod_play_from'] = ''
    return vod


# ---------------------------------------------------------------- Spider
class Spider(BaseSpider):

    def init(self, extend=''):
        self.extend = extend or ''

    def getName(self):
        return '美剧2046'

    def isVideoFormat(self, url):
        return bool(url) and '.m3u8' in str(url)

    def manualVideoCheck(self):
        return False

    def destroy(self):
        pass

    # -------------------------------------------------- 首页
    def homeContent(self, filter):
        html = fetch('/', cache=180)
        videos, classes = [], []
        if html:
            grouped = _home_sections(html)
            seen, count = set(), 0
            for sname, cards in grouped:
                for c in cards:
                    if c['vod_id'] in seen:
                        continue
                    seen.add(c['vod_id'])
                    c['type_name'] = sname
                    videos.append(c)
                    count += 1
                    if count >= 120:
                        break
                if count >= 120:
                    break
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
        typ = str(tid or 'tv')
        if typ not in [t for t, _ in CLASSES]:
            typ = 'tv'
        try:
            page = max(1, int(pg or 1))
        except Exception:
            page = 1

        # 「最新」= 全站汇总（type 段留空），按更新时间倒序，24 条/页
        if typ == NEW_TID:
            seg = [''] * SLOTS
            if page > 1:
                seg[SLOT_PAGE] = str(page)
            html = fetch('/show/' + '-'.join(seg) + '.html', cache=120)
            return _paged(page, html, _cards(html) if html else [])

        groups = []
        try:
            groups = _filter_groups(typ)
        except Exception:
            groups = []

        # 取值：FongMi 传 dict；个别壳传 "v1$$$v2..." 字符串
        picked = {}          # 槽位 -> 值
        type2 = ''
        paths = []
        if isinstance(extend, dict):
            for g in groups:
                v = str(extend.get(g['key']) or extend.get(g['name']) or '')
                if v and v not in ('全部', 'None'):
                    paths.append(v)
        else:
            parts = str(extend or '').split('$$$')
            for i, v in enumerate(parts):
                v = v.strip()
                if v and v not in ('全部', 'None'):
                    paths.append(v)
        for p in paths:
            sm = _slot_map(p)
            t0 = sm.pop(0, '')
            if t0 and t0 != typ:      # movie 的「频道」= type 别名（comedy/action/…）
                type2 = t0
            for k, v in sm.items():
                if k < SLOTS:
                    picked[k] = v

        def build(slots, page, drop_state=False):
            seg = [''] * SLOTS
            seg[0] = type2 or typ
            for k, v in slots.items():
                if drop_state and k == 11:
                    continue
                if 0 < k < SLOTS:
                    seg[k] = v
            if page > 1:
                seg[SLOT_PAGE] = str(page)
            return '/show/' + '-'.join(seg) + '.html'

        path = build(picked, page)
        html = fetch(path, cache=120)
        vlist = _cards(html) if html else []

        # 站点 BUG：年份 + 状态 同时给会 0 条 → 去掉状态重取
        if not vlist and len(picked) > 1 and 11 in picked:
            html2 = fetch(build(picked, page, drop_state=True), cache=120)
            if html2:
                html, vlist = html2, _cards(html2)

        return _paged(page, html, vlist)

    # -------------------------------------------------- 搜索
    def searchContent(self, key, quick, pg='1'):
        out = []
        key = str(key or '').strip()
        if not key:
            return {'list': out}
        # 站内 /search/-.html 有图形验证码（ACCESS CHECK），只有 suggest 接口可用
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
                'vod_remarks': '美剧2046',
            })
        return {'list': out}

    # -------------------------------------------------- 详情
    def detailContent(self, ids):
        vid = str(ids[0] if isinstance(ids, list) and ids else ids)
        vid = re.sub(r'\D', '', vid) or vid
        html = fetch('/vod/%s.html' % vid, cache=300)
        if not html:
            return {'list': []}
        return {'list': [_parse_detail(html, vid)]}

    # -------------------------------------------------- 播放
    def playerContent(self, flag, id, vipFlags):
        raw = str(id or '').strip()
        if raw.startswith('/play/'):
            m = re.match(r'/play/(\d+)-(\d+)-(\d+)\.html', raw)
            if not m:
                return {'parse': 0, 'url': abs_url(raw)}
            vid, sid, nid = m.group(1), m.group(2), m.group(3)
        elif raw.count('|') == 2:
            vid, sid, nid = raw.split('|')
        else:
            return {'parse': 0, 'url': raw if raw.startswith('http') else abs_url(raw)}

        header = {'User-Agent': UA, 'Referer': abs_url('/')}
        # token 有时效，不能缓存播放页/线路表
        lines = _lines(vid, sid, nid, referer=abs_url('/vod/%s.html' % vid))
        if not lines:
            return {'parse': 1,
                    'url': abs_url('/play/%s-%s-%s.html' % (vid, sid, nid)),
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

        pick = _pick_line(order, 4)                # 并发探活，仍按 order 顺序优先
        if pick:
            name, u = pick
            _LAST_LINE[tk] = lines.index((name, u))
            # adblock=0：本地不做改写，别让壳再套一层 m3u8 过滤代理
            # （jisuzyv / xluuss 的 #EXT-X-KEY URI="enc.key" 是相对路径，被改写就取不到 key）
            return {'parse': 0, 'url': u, 'header': header, 'adblock': 0}

        # 全部探活失败：交壳 WebView 试站点自带播放器
        return {'parse': 1,
                'url': abs_url('/play/%s-%s-%s.html' % (vid, sid, nid)),
                'header': header}

    # -------------------------------------------------- 其它
    def localProxy(self, param):
        return [404, 'text/plain', 'Not Found']

    def liveContent(self, url=''):
        return {'list': []}
