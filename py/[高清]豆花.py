# -*- coding: utf-8 -*-
# ============================================================================
#  [高清]豆花.py  —— 豆花电影网（https://dhvideo.cc/）
# ----------------------------------------------------------------------------
#  站点形态（2026-11-30 实测）：
#     · 自研模板（window.template_name="douhua"，Tailwind + Alpine），不是 MacCMS；
#       卡片是 <a href="/movie/{hash}-{id}.html"> + <img alt data-src>，
#       海报真实地址 = https://pic2.tupian.click + data-src（站内 /img/id/x.jpg 同样可用）。
#     · 频道 5 个：/dianying.html /dianshiju.html /zongyi.html /dongman.html /duanju.html
#       都是 24 条/页，**翻页是 0 基**：第 N 页 = ?page=N-1（?page=0 才是第 1 页）。
#       筛选参数 class / area / year / sort_field，可任意组合；每组选项 href 是「保留当前
#       条件的整条 query」，必须只取本组键再重拼，别整条照抄。
#     · 总数在 meta description 里：「当前筛选条件共有 N 条视频」，比数卡片可靠。
#     · 搜索 /s?name=关键词（不是 wd/keyword）。**站内搜不到时会退回全站列表**（83 页），
#       所以必须按片名做一次本地包含过滤，否则会返回一堆无关片。
#     · 详情页：h1 + (年份)、右角 vk-badge=更新状态（26集/1080p）、左角 vk-badge=评分、
#       导演/主演/简介都在 reset-style 附近；海报是 alt==片名 的那张 img。
#     · 播放：选集锚点 /{movie|tv}/{hash}/{mid}.html?origin={源}&p={集}，每个源（origin）
#       一套选集。origin 是采集站拼音缩写（xiguam3u8 / lzm3u8 / 1080zyk …），
#       展示名由 _LINE_NAME 按真实采集站改（西瓜资源/量子资源/优质资源…），
#       PID 里仍保留原 origin，所以改名不影响取流（playerContent 只认 id 不认 flag）。
#       播放页里 window.xg_video_player_doc 的 aa.url 就是取流入口：
#         - 多数源直接给绝对 m3u8（xigua/modujx/jisu/yzzy/lzm...）；
#         - vip / wztv 给 /api/m3u8?...（dyrs 中转），返回 master，两条 variant 都可用；
#       中转出来的 playlist 里分片是 /api/ts?... 相对路径，**必须返回最终 URL（跟完 302）**，
#       否则相对分片会拼到错的主机上。
#     · 防失联：首页系统公告自认「豆花(douhua.me)」，但 douhua.me / douhua.cc 实测已被
#       劫持成垃圾页（标题仍残留 "Release page"）。**没有可用的官方永久发布页**，
#       因此 HOSTS 只放 dhvideo.cc，绝不把 douhua.me 放进去（它会 200 返回垃圾页、污染轮换）。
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
        class BaseSpider(object):
            pass

HOSTS = ['https://dhvideo.cc']
_HOST = HOSTS[0]

UA = ('Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 '
      '(KHTML, like Gecko) Chrome/126.0.0.0 Safari/537.36')
TIMEOUT = 12
IMG_BASE = 'https://pic2.tupian.click'

PAGE_SIZE = 24

# 频道：type -> (路径, 名称)
CLASSES = [
    ('dianying',  '电影'),
    ('dianshiju', '电视剧'),
    ('zongyi',    '综艺'),
    ('dongman',   '动漫'),
    ('duanju',    '短剧'),
]
_PATHS = dict((t, '/' + t + '.html') for t, _ in CLASSES)

_SESS = None
_HEAD = {
    'User-Agent': UA,
    'Accept': 'text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8',
    'Accept-Language': 'zh-CN,zh;q=0.9',
}

_CACHE = {}
_LINES_CACHE = {}
_PROBE_BUDGET = 8

# 线路名映射：站点的 origin 是「采集站/线路的拼音缩写」，直接当线路名用户看不懂，
# 按真实采集站改名。判据不是猜缩写，而是「该源实际下发的 CDN 域名」+ 公开配置里的
# tab_rename 约定（2026-12-01 实测，证据见指南 #92）：
#   xiguam3u8  svip.xgplay*.com        ← 西瓜资源（xgzy.tv 接口同域）
#   modum3u8   play.modujx*.com        ← 魔都资源
#   jsm3u8     vv.jisuzyv.com          ← 极速资源
#   1080zyk    cdn.yzzy*-play.com      ← 优质资源（yzzy；公开配置 '1080zyk':'优质'）
#   lzm3u8     v.lzcdn* / vip1.lz-cdn* ← 量子资源
#   bfzym3u8   v.fengbao* / p.bvvvvvvv*f ← 暴风资源
#   dyttm3u8   vip.dytt-*.com          ← 电影天堂（dyttzyapi）
#   ffm3u8     vip.ffzy-play*.com      ← 非凡资源（ffzyapi 同域）
#   rym3u8     svip.ryplay*.com        ← 如意资源（ruyi）
# vip / wztv 不是采集站直链：站点自己的 /api/m3u8 中转，最终都落在
# box.dyrs.com.de（g=douhua 的 super/m3u8），vip 的中转参数 origin=超级线路。
_LINE_NAME = {
    'xiguam3u8': '西瓜资源',
    'modum3u8':  '魔都资源',
    'jsm3u8':    '极速资源',
    '1080zyk':   '优质资源',
    'lzm3u8':    '量子资源',
    'bfzym3u8':  '暴风资源',
    'dyttm3u8':  '电影天堂',
    'ffm3u8':    '非凡资源',
    'rym3u8':    '如意资源',
    'vip':       '超级线路',
    'wztv':      'WZ中转',
}


def _line_name(origin):
    """origin → 展示用线路名；未收录的原样返回（新源出现时不至于显示空白）。"""
    return _LINE_NAME.get(origin, origin)


def _session():
    global _SESS
    if _SESS is None:
        _SESS = requests.Session()
        _SESS.headers.update(_HEAD)
    return _SESS


def abs_url(u):
    if not u:
        return _HOST
    if u.startswith('http'):
        return u
    if not u.startswith('/'):
        u = '/' + u
    return _HOST + u


def fetch(path, referer=None, timeout=TIMEOUT, cache=0, minlen=300):
    """GET 页面，带内存缓存。失败返回空串。"""
    ck = (path, referer)
    if cache:
        ent = _CACHE.get(ck)
        if ent and (time.time() - ent[0]) < cache:
            return ent[1]
    url = path if path.startswith('http') else _HOST + path
    try:
        hdr = {}
        if referer:
            hdr['Referer'] = referer
        r = _session().get(url, headers=hdr, timeout=timeout,
                           verify=False, allow_redirects=True)
        if r.status_code == 200 and r.text and len(r.text) >= minlen:
            r.encoding = 'utf-8'
            if cache:
                _CACHE[ck] = (time.time(), r.text)
            return r.text
    except Exception:
        pass
    return ''


def clean(s):
    s = re.sub(r'<[^>]+>', '', s or '')
    s = (s.replace('&nbsp;', ' ').replace('&amp;', '&').replace('&lt;', '<')
          .replace('&gt;', '>').replace('&quot;', '"').replace('&#39;', "'")
          .replace('&hellip;', '…').replace('&#160;', ' ').replace('&middot;', '·'))
    return re.sub(r'\s+', ' ', s).strip()


def _unq(s):
    try:
        return urllib.parse.unquote(s or '')
    except Exception:
        return s or ''


def _pic(u):
    u = (u or '').strip()
    if not u or 'nopic' in u or 'placeholder' in u:
        return ''
    if u.startswith('//'):
        return 'https:' + u
    if u.startswith('/'):
        return IMG_BASE + u
    return u


# ---------------------------------------------------------------- 卡片
_RE_CARD = re.compile(r'<a href="/(movie|tv)/([0-9a-f]{24})-(\d+)\.html"', re.S)


def _cards(html):
    """解析卡片：片名/海报/更新状态/评分/类型/年份。"""
    out, seen = [], set()
    for m in _RE_CARD.finditer(html or ''):
        kind, hid, vid = m.group(1), m.group(2), m.group(3)
        seg = html[m.start():m.start() + 1800]
        if 'alt=' not in seg:
            continue                                # 「立即播放」之类的纯链接，不是卡片
        name = re.search(r'alt="([^"]*)"', seg)
        pic = (re.search(r'data-src="([^"]+)"', seg) or re.search(r'src="([^"]+)"', seg))
        if not name or vid in seen:
            continue
        seen.add(vid)
        badges = re.findall(r'backdrop-blur-sm[^>]*>\s*([^<]{1,24}?)\s*</span>', seg)
        remark = ''
        for b in badges:
            b = b.strip()
            if b and not re.match(r'^\d+(\.\d+)?$', b):
                remark = b
                break
        score = ''
        sm = re.search(r'backdrop-blur-sm[^>]*>\s*(\d+(?:\.\d+)?)\s*</span>', seg)
        if sm:
            score = sm.group(1)
        tail = re.search(r'</a>\s*<div class="px-1[^"]*">(.*?)</div>\s*</div>', seg, re.S)
        ctype, year = '', ''
        if tail:
            t = re.search(r'<div class="truncate">([^<]*)</div>\s*<span>([^<]*)</span>', tail.group(1))
            if t:
                ctype, year = clean(t.group(1)), clean(t.group(2))
        out.append({
            'vod_id': '%s:%s-%s' % (kind, hid, vid),
            'vod_name': clean(name.group(1)),
            'vod_pic': _pic(pic.group(1) if pic else ''),
            'vod_remarks': remark,
            'vod_year': year,
            'type_name': ctype,
            '_score': score,
        })
    return out


def _page_total(html):
    m = re.search(r'共有(\d+)条视频', html or '')
    return int(m.group(1)) if m else 0


def _max_page(html):
    pages = [int(x) for x in re.findall(r'[?&](?:amp;)?page=(\d+)', html or '')]
    return max(pages) if pages else 0


def _paged(page, html, vlist, size=PAGE_SIZE):
    total = _page_total(html)
    if total:
        pagecount = (total + size - 1) // size
    else:
        pagecount = _max_page(html) + 1 or 1
    return {'page': page, 'pagecount': max(pagecount, 1), 'limit': size,
            'total': total or len(vlist), 'list': vlist}


# ---------------------------------------------------------------- 筛选
_GROUP_KEYS = {'分类': 'class', '地区': 'area', '年份': 'year', '排序': 'sort_field'}


def _filter_groups(t):
    """→ [{name, gk, value:[{n,v}]}]，v 用原始中文，拼 URL 时再 quote。"""
    html = fetch(_PATHS.get(t, '/dianying.html'), cache=600)
    if not html:
        return []
    groups, seen_gk = [], set()
    for m in re.finditer(r'font-bold w-10 flex-shrink-0">([^<]+)</span>', html):
        name = clean(m.group(1))
        key = _GROUP_KEYS.get(name)
        if not key or key in seen_gk:
            continue
        box = html.find('filter-scroll', m.start())
        if box < 0:
            continue
        end = html.find('</div>', box)
        seg = html[box:end if end > 0 else box + 4000]
        opts = [{'n': '全部', 'v': ''}]
        exist = set()
        for u, txt in re.findall(r'href="([^"]+)"[^>]*>\s*([^<]+?)\s*</a>', seg):
            q = urllib.parse.parse_qs(urllib.parse.urlparse(u.replace('&amp;', '&')).query)
            if key not in q:
                continue
            val = q[key][0]
            label = clean(txt)
            if not val or not label or val in exist:
                continue
            exist.add(val)
            opts.append({'n': label, 'v': val})
        if len(opts) > 1:
            seen_gk.add(key)
            groups.append({'name': name, 'gk': key, 'value': opts})
    return groups


def _mk_filters():
    from concurrent.futures import ThreadPoolExecutor
    tids = [t for t, _ in CLASSES]
    with ThreadPoolExecutor(max_workers=min(6, len(tids))) as ex:
        groups = list(ex.map(_filter_groups, tids))
    return dict(zip(tids, groups))


# ---------------------------------------------------------------- 首页
def _home():
    html = fetch('/', cache=120)
    if not html:
        return []
    out, seen = [], set()
    # 首页 5 个板块各 12 条，整页按出现次序去重即可（放映厅是空板块，卡片解析不出来）
    for v in _cards(html):
        if v['vod_id'] in seen:
            continue
        seen.add(v['vod_id'])
        out.append(v)
        if len(out) >= 60:
            break
    return out


# ---------------------------------------------------------------- 分类
def categoryContent(tid, page, filter, ext):
    t = tid if tid in _PATHS else 'dianying'
    q = {}
    if isinstance(ext, dict):
        for i, gk in enumerate(['class', 'area', 'year', 'sort_field']):
            val = ext.get('f%d' % i)
            if isinstance(val, list):
                val = val[0] if val else ''
            if val:
                q[gk] = str(val)
    elif isinstance(ext, str) and ext:
        q['class'] = ext
    if page > 1:
        q['page'] = str(page - 1)          # 站点 0 基翻页
    path = _PATHS[t]
    if q:
        path += '?' + '&'.join('%s=%s' % (k, urllib.parse.quote(str(v), safe=''))
                               for k, v in q.items())
    html = fetch(path, cache=120)
    vlist = _cards(html) if html else []
    return _paged(page, html, vlist)


# ---------------------------------------------------------------- 搜索
def searchContent(key, quick, pg='1'):
    key = str(key or '').strip()
    if not key:
        return {'page': 1, 'pagecount': 1, 'limit': PAGE_SIZE, 'total': 0, 'list': []}
    html = fetch('/s?name=' + urllib.parse.quote(key), cache=60)
    vlist = _cards(html) if html else []
    kw = key.lower()
    hit = [v for v in vlist if kw in (v['vod_name'] or '').lower()]
    # 站内搜不到会退回全站列表（24 条/page，83 页），本地过滤后为空就如实返回空
    return {'page': 1, 'pagecount': 1, 'limit': PAGE_SIZE,
            'total': len(hit), 'list': hit}


# ---------------------------------------------------------------- 详情
def _episodes(html, kind, hid, mid):
    """→ [(origin, [(集名, 'kind|hash|mid|origin|p')])]，按页面上源的先后。

    两种选集样式都要吃：
      · `class="block group episode-button"` + data-title（带封面的大卡，vip/wztv 用）
      · `class="episode-button block group"` + <button>集名</button>（其余源用）
    """
    order, data = [], {}
    pat = re.compile(
        r'<a href="/%s/%s/%s\.html\?origin=([^&"]+)(?:&amp;|&)p=(\d+)"(.*?)</a>'
        % (re.escape(kind), re.escape(hid), re.escape(mid)), re.S)
    for m in pat.finditer(html or ''):
        origin, p, inner = m.group(1), m.group(2), m.group(3)
        title = ''
        tm = re.search(r'data-title="([^"]*)"', inner)
        if tm:
            title = clean(tm.group(1))
        if not title:
            txt = clean(inner)
            title = txt if 0 < len(txt) <= 16 else ('正片' if kind == 'movie' else '第%s集' % p)
        if origin not in data:
            data[origin] = []
            order.append(origin)
        if any(x[1].endswith('|%s|%s' % (origin, p)) for x in data[origin]):
            continue
        data[origin].append((title, '%s|%s|%s|%s|%s' % (kind, hid, mid, origin, p)))
    return [(o, data[o]) for o in order if data[o]]


def detailContent(ids):
    out = []
    for vid in ids or []:
        vid = str(vid)
        if ':' not in vid:
            out.append({'vod_id': vid, 'vod_name': vid})
            continue
        kind, rest = vid.split(':', 1)
        hid, _, mid = rest.partition('-')
        path = '/%s/%s-%s.html' % (kind, hid, mid)
        html = fetch(path, referer=abs_url('/'))
        if not html:
            out.append({'vod_id': vid, 'vod_name': '', 'vod_content': '页面获取失败'})
            continue
        t = re.search(r'<h1 style="all: unset;">(.*?)</h1>\s*<span[^>]*>\((\d{4})\)</span>', html, re.S)
        name = clean(t.group(1)) if t else ''
        year = t.group(2) if t else ''
        if not name:
            # 片不存在时站点会回一张带推荐位的软 404，别把别人的简介当成本片
            out.append({'vod_id': vid, 'vod_name': '', 'vod_content': '影片不存在或已下架'})
            continue
        badges = re.findall(r'vk-badge[^>]*>\s*([^<]{1,24}?)\s*</div>', html)
        remark, score = '', ''
        for b in badges:
            b = clean(b)
            if re.match(r'^\d+(\.\d+)?$', b):
                if not score:
                    score = b
            elif b and not remark:
                remark = b
        pic = ''
        if name:
            pm = re.search(r'<img[^>]*alt="%s"[^>]*>' % re.escape(name), html)
            if pm:
                pm2 = re.search(r'(?:data-src|src)="([^"]+)"', pm.group(0))
                pic = _pic(pm2.group(1)) if pm2 else ''
        area = re.search(r'href="/[a-z]+\.html\?area=([^"]+)"', html)
        cls = [_unq(x) for x in re.findall(r'href="/[a-z]+\.html\?class=([^"]+)"', html)]
        cls = list(dict.fromkeys(cls))[:3]
        dr = re.search(r'font-bold">导演</span><span[^>]*>\s*(.*?)</span>', html, re.S)
        ac = re.search(r'font-bold">主演</span><span[^>]*>\s*(.*?)</span>', html, re.S)
        intro = re.search(r'leading-relaxed reset-style">\s*(.*?)\s*</div>', html, re.S)
        eps = _episodes(html, kind, hid, mid)
        if not eps:
            # 片不存在时站点会软 404 到另一部片的详情页（h1 也存在），只能靠「没有本片
            # hash 的选集锚点」来识别
            out.append({'vod_id': vid, 'vod_name': '',
                        'vod_content': '影片不存在或暂无播放源'})
            continue
        froms, urls = [], []
        for origin, items in eps:
            froms.append(_line_name(origin))
            urls.append('#'.join('%s$%s' % (n, pid) for n, pid in items))
        vod = {
            'vod_id': vid,
            'vod_name': name,
            'vod_pic': pic,
            'vod_year': year,
            'vod_area': _unq(area.group(1)) if area else '',
            'type_name': ('电影' if kind == 'movie' else '电视剧') if not cls else ' / '.join(cls),
            'vod_actor': clean(ac.group(1)).strip(' ,') if ac else '',
            'vod_director': clean(dr.group(1)).strip(' ,') if dr else '',
            'vod_remarks': remark,
            'vod_score': score,
            'vod_content': clean(intro.group(1)) if intro else '',
            'vod_play_from': '$$$'.join(froms),
            'vod_play_url': '$$$'.join(urls),
        }
        out.append(vod)
    return {'list': out}


# ---------------------------------------------------------------- 播放
def _play_cfg(hid, mid, origin, p, kind):
    """播放页 → aa.url（取流入口），45s 内同集复用。"""
    ck = '%s|%s|%s|%s' % (hid, mid, origin, p)
    hit = _LINES_CACHE.get(ck)
    if hit and (time.time() - hit[0]) < 45:
        return hit[1]
    url = '%s/%s/%s/%s.html?origin=%s&p=%s' % (_HOST, kind, hid, mid, origin, p)
    html = fetch(url, referer='%s/%s/%s-%s.html' % (_HOST, kind, hid, mid), cache=0)
    m = re.search(r"aa:\s*JSON\.parse\('(.*?)'\),", html or '', re.S)
    if not m:
        return ''
    raw = m.group(1).replace('\\u0022', '"').replace('\\/', '/')
    try:
        obj = json.loads(raw)
    except Exception:
        return ''
    u = str(obj.get('url') or '')
    # 站点把 URL 里的 & 双重转义成了字面 \u0026，json.loads 之后还要再解一次
    u = (u.replace('\\u0026', '&').replace('\\u0022', '"')
          .replace('\\u0027', "'").replace('\\/', '/'))
    if u and not u.startswith('http'):
        u = abs_url(u)
    if u:
        _LINES_CACHE[ck] = (time.time(), u)
        if len(_LINES_CACHE) > 60:
            for k in list(_LINES_CACHE.keys())[:20]:
                _LINES_CACHE.pop(k, None)
    return u


def _real(b):
    if not b or len(b) < 512:
        return False
    # 图片一律判假：dyrs 中转的「假变体」把 /api/ts 302 到百度图床的 PNG 占位图，
    # 4KB 二进制能骗过体积判据，进壳就是黑屏。
    if (b[:4] == b'\x89PNG' or b[:3] == b'\xff\xd8\xff' or b[:4] == b'GIF8'
            or b[:4] == b'RIFF' or b[:2] == b'BM'):
        return False
    head = b[:256]
    if b'\x00' in head:
        return True
    try:
        s = b.decode('utf-8', 'ignore')
    except Exception:
        return True
    return ('#EXTM3U' not in s) and ('<html' not in s.lower())


def _probe(u):
    """真取流确认：playlist 可读 → 跟到首分片 → >512B 且非纯文本。"""
    try:
        r = _session().get(u, headers={'User-Agent': UA, 'Referer': abs_url('/'),
                                       'Range': 'bytes=0-4095'},
                           timeout=10, verify=False, allow_redirects=True)
        if r.status_code not in (200, 206):
            return False
        body = r.content or b''
        txt = body.decode('utf-8', 'ignore') if b'#EXTM3U' in body[:2048] else ''
        if txt:
            if 'STREAM-INF' in txt:                  # 还是 master，再下一层
                uris = [x.strip() for x in txt.splitlines()
                        if x.strip() and not x.startswith('#')]
                if not uris:
                    return False
                return _probe(urllib.parse.urljoin(r.url, uris[0]))
            segs = [x.strip() for x in txt.splitlines()
                    if x.strip() and not x.startswith('#')]
            if not segs:
                return False
            su = urllib.parse.urljoin(r.url, segs[0])
            sr = _session().get(su, headers={'User-Agent': UA, 'Referer': abs_url('/'),
                                             'Range': 'bytes=0-4095'},
                                timeout=10, verify=False, allow_redirects=True)
            if sr.status_code not in (200, 206):
                return False
            return _real(sr.content)
        return _real(body)
    except Exception:
        return False


def _resolve(url):
    """取流入口 → 可直接播放的 playlist 候选（master 拆出各 variant）。

    只读前 4KB（Range）并给 8s 超时：这一步只是为了判断「master 还是媒体列表」，
    整条下载会把某些慢盘的首播拖到 15s；超时就当自己是候选，交给 _probe 兜底。
    """
    try:
        r = _session().get(url, headers={'User-Agent': UA, 'Referer': abs_url('/'),
                                         'Range': 'bytes=0-4095'},
                           timeout=8, verify=False, allow_redirects=True)
    except Exception:
        return [url] if url.startswith('http') else []
    if r.status_code not in (200, 206):
        return [url] if url.startswith('http') else []
    txt = r.text or ''
    if 'STREAM-INF' not in txt:
        return [r.url] if '#EXTM3U' in txt else ([url] if url.startswith('http') else [])
    uris = [x.strip() for x in txt.splitlines() if x.strip() and not x.startswith('#')]
    return [urllib.parse.urljoin(r.url, x) for x in uris[:3]]


def _pick_line(order, limit=6):
    """并发探活，按传入顺序取第一个可用的（总预算 _PROBE_BUDGET）。"""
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
            if f.done():
                try:
                    ok = bool(f.result(timeout=0))
                except Exception:
                    ok = False
            else:
                left = end - time.time()
                if left > 0:
                    try:
                        ok = bool(f.result(timeout=left))
                    except Exception:
                        ok = False
            if ok:
                return cand[i]
        return None
    finally:
        ex.shutdown(wait=False)


def playerContent(flag, id, vipFlags):
    parts = str(id or '').split('|')
    header = {'User-Agent': UA, 'Referer': abs_url('/')}
    if len(parts) < 5:
        return {'parse': 1, 'url': str(id or ''), 'header': header}
    kind, hid, mid, origin, p = parts[:5]
    if kind not in ('movie', 'tv'):
        kind = 'movie'
    entry = _play_cfg(hid, mid, origin, p, kind)
    page_url = '%s/%s/%s/%s.html?origin=%s&p=%s' % (_HOST, kind, hid, mid, origin, p)
    if not entry:
        return {'parse': 1, 'url': page_url, 'header': header}

    # 直链 .m3u8 不用先 resolve（_probe 自己会拆 master），省一次整条下载；
    # 只有 /api/... 这种中转入口才先跟一跳拿到真实 playlist
    if '.m3u8' in entry.lower():
        cand = [(origin, entry)]
    else:
        cand = [(origin, u) for u in _resolve(entry)] or [(origin, entry)]
    pick = _pick_line(cand)
    if pick:
        # adblock=0：地址是 CDN 直链/master 变体，别让壳再套一层 m3u8 过滤代理
        return {'parse': 0, 'url': pick[1], 'header': header, 'adblock': 0}
    return {'parse': 1, 'url': entry, 'header': header}


# ---------------------------------------------------------------- 入口
class Spider(BaseSpider):

    def init(self, extend=''):
        pass

    def getName(self):
        return '豆花'

    def homeContent(self, filter=False):
        return {'class': [{'type_id': t, 'type_name': n} for t, n in CLASSES],
                'filters': _mk_filters() if filter else {},
                'list': _home()}

    def homeVideoContent(self):
        return {'list': _home()}

    def categoryContent(self, tid, pg, filter, extend):
        return categoryContent(tid, int(pg or 1), filter, extend)

    def searchContent(self, key, quick, pg='1'):
        return searchContent(key, quick, pg)

    def detailContent(self, array):
        return detailContent(array)

    def playerContent(self, flag, id, vipFlags):
        return playerContent(flag, id, vipFlags)

    def localProxy(self, param):
        return [200, 'text/plain', '']
