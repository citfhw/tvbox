# -*- coding: utf-8 -*-
# ============================================================================
# [磁力]BT影视 —— www.btbtla.com（BT影视 · 磁力/种子下载站）Python Spider
#
# 站点形态（2026-12-17 实测）：
#   纯磁力/种子下载站，详情页没有任何在线播放源（无 m3u8/mp4/iframe）。
#   首页 /：热门影片 / 最近更新 / 电影月榜 / 电视剧月榜（module-item 卡片，共 76 张）。
#   分类 /type/movies/（电影）、/type/tv/（电视）；
#        分页 /type/{tid}/{page}/?a=&o=&t=&y=
#        筛选 a=地区编号(1..23) t=类型编号(1..23) y=年份编号(1..21=2025..2005)
#             o=排序(0 更新时间 / 1 豆瓣评分 / 2 添加时间)，实测全部生效。
#   搜索 /search/{关键词}（仅第一页，无分页；无结果 mac_total=0；含空格会 0 结果需重试去空格）。
#   详情 /detail/{id}.html：
#        资源下载区按画质分 tab（2160p / 1080p / 4K / Other / 夸克网盘），
#        每个 module-downlist 对应一个 tab；行 <a class="module-row-text copy"
#        href="/tdown/{sid}.html"> + <h4>种子名 [体积]</h4>。
#        夸克网盘 tab 是 /pdown/ 网盘链接（非磁力）→ 本脚本跳过。
#   磁力链接不在详情页，只在 /tdown/{sid}.html（Hash 字段 + 裸 magnet:?xt=urn:btih:<40hex>）。
#        → 详情页零额外请求：选集地址存 /tdown/{sid}.html，播放时 playerContent 懒解析，
#          避免剧集 400+ 条把详情页拖死（实测预取 402 条 tdown 要 59s）。
#
# 播放方案（2026-12-18 真机实测）：
#   ① 首选：种子自带 web-seed（bencode 顶层 url-list，BT影视 的 tdown 种子必有 8 个
#      http://213.193.255.2:11121..11129/ 端口）→ 直接组 BEP19 直链：
#        <url-list 基址>/<info.name>/<正片相对路径>（quote(safe='') 编码）
#      实测 Range 206（HEAD 200 / bytes=0- 均可，大小=种子内正片字节数），完全绕开壳端
#      迅雷引擎（该引擎在模拟器上对大多数非云端热门 infohash 会 addTorrentTask
#      返回 0x1bd54 QUERY_BT_HUB_FAILED → 壳抛「版权限制」→ 播放地址加载失败）。
#      探测 8 个端口并发 Range，取最快可用（TTL 600s）。
#      再经脚本内 127.0.0.1 裁剪代理输出：BT影视 的 MKV 内嵌 50~60MB 字体
#      （Attachments 在首个 Cluster 前，如功夫 57,561,512B），直连时 ExoPlayer 顺序
#      跳过要 20s+，超过壳端 15s 启动看门狗 → 报「连接超时」并换线。代理把
#      Attachments 裁掉并修正 Segment/SeekHead/Cues 偏移，播放器 1~2s 就能读到首簇。
#   ② 兜底：无 url-list 或全部探测失败时，才走壳端本地种子：
#        magnet:///<cache>/thunder/<md5>/<btih>.torrent?name=<种子内文件名>&index=<文件序号>
#      （tdown 页 -> /dlt/<token> 落地页 -> /file/<token> 即真 .torrent 字节，脚本自己
#        下到应用私有 cache/thunder/<md5(btih)>/<btih>.torrent，bencode 解析取正片文件名与
#        index）。壳端 B2.c.e→G3.f.c 按 scheme=magnet 取 Uri.getPath() 当本地种子 ->
#        addTorrentTask。绝不能返回裸 magnet:?xt=...（path=null -> new File(null) NPE）。
#
# 线路规则：
#   一条线路 = 站点一个磁力画质 tab（2160p / 1080p / 4K / Other，跳过夸克网盘）；
#   · 剧集类 tab（≥2 个不同集号）：选集 = 第171集 / 第157-158集 / 全76集，按集号升序；
#     同集多版本追加体积（第87集 0.96GB / 第87集 1.10GB），仍重则加序号。
#   · 电影类 tab：选集 = 规格标签 + 压制组 + 体积（如 IMAX HDR H265 DreamHD 27.06GB）。
# ============================================================================

import os
import re
import json
import time
import html
import hashlib
import threading
import urllib.request
import urllib.parse

try:
    import gzip as _gzip
except Exception:  # 极端精简运行时缺 zlib 时退回不压缩读取（慢但不崩）
    _gzip = None

HOST = 'https://www.btbtla.com'
UA = 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36'

# 分类 tab（站点顶部导航：电影 / 电视）
CLASSES = [
    {'type_id': 'movies', 'type_name': '电影'},
    {'type_id': 'tv', 'type_name': '电视'},
]

# 筛选维度（取自站点 /type/movies/ 与 /type/tv/ 页 library-item 实测值，两页完全一致）
_TYPES = [('1', '剧情'), ('2', '喜剧'), ('3', '动作'), ('4', '爱情'), ('5', '科幻'),
          ('6', '动画'), ('7', '悬疑'), ('8', '惊悚'), ('9', '恐怖'), ('10', '犯罪'),
          ('11', '同性'), ('12', '情色'), ('13', '音乐'), ('14', '歌舞'), ('15', '传记'),
          ('16', '历史'), ('17', '战争'), ('18', '西部'), ('19', '奇幻'), ('20', '冒险'),
          ('21', '灾难'), ('22', '武侠'), ('23', '真人秀')]
_AREAS = [('1', '中国'), ('2', '美国'), ('3', '香港'), ('4', '台湾'), ('5', '日本'),
          ('6', '韩国'), ('7', '英国'), ('8', '法国'), ('9', '德国'), ('10', '意大利'),
          ('11', '西班牙'), ('12', '印度'), ('13', '新西兰'), ('14', '泰国'), ('15', '马来西亚'),
          ('16', '俄罗斯'), ('17', '加拿大'), ('18', '澳大利亚'), ('19', '爱尔兰'), ('20', '瑞典'),
          ('21', '巴西'), ('22', '丹麦'), ('23', '越南')]
_YEARS = [('1', '2025'), ('2', '2024'), ('3', '2023'), ('4', '2022'), ('5', '2021'),
          ('6', '2020'), ('7', '2019'), ('8', '2018'), ('9', '2017'), ('10', '2016'),
          ('11', '2015'), ('12', '2014'), ('13', '2013'), ('14', '2012'), ('15', '2011'),
          ('16', '2010'), ('17', '2009'), ('18', '2008'), ('19', '2007'), ('20', '2006'),
          ('21', '2005')]
_ORDERS = [('1', '豆瓣评分'), ('2', '添加时间')]


def _mk_filter(key, name, opts):
    val = [{'n': '全部', 'v': ''}] + [{'n': n, 'v': v} for v, n in opts]
    return {'key': key, 'name': name, 'value': val}


_MK_FILTERS = [
    _mk_filter('t', '类型', _TYPES),
    _mk_filter('a', '地区', _AREAS),
    _mk_filter('y', '年份', _YEARS),
    _mk_filter('o', '排序', _ORDERS),
]

FILTERS = {c['type_id']: _MK_FILTERS for c in CLASSES}

# tdown 页解析缓存：url -> (expire_ts, {'btih':.., 'dlt':..})
_TD_CACHE = {}
_TD_LOCK = threading.Lock()
_TD_TTL = 1800
# 本地种子缓存：btih -> (torrent_path, name, index)
_TOR_CACHE = {}
_TOR_LOCK = threading.Lock()

_EP_RANGE = re.compile(r'第\s*(\d+)\s*[-~—–]\s*(\d+)\s*[集话]')
_EP_ONE = re.compile(r'第\s*(\d+)\s*[集话]')
_EP_SE = re.compile(r'S\d+\s*E(\d+)', re.I)
_EP_ALL = re.compile(r'全\s*(\d+)\s*集')


def _hdr(referer=None):
    h = {
        'User-Agent': UA,
        'Accept': 'text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8',
        'Accept-Language': 'zh-CN,zh;q=0.9,en;q=0.8',
    }
    if _gzip is not None:
        # 站点详情页未压缩 390KB（拉 38s+），gzip 后 21KB / 4.5s
        h['Accept-Encoding'] = 'gzip'
    if referer:
        h['Referer'] = referer
    return h


def _get(url, referer=None, timeout=15, retries=2):
    """标准库 urllib 取文本（支持 gzip + 1 次重试）；失败返回 ''。"""
    for k in range(max(1, retries)):
        try:
            req = urllib.request.Request(url, headers=_hdr(referer))
            with urllib.request.urlopen(req, timeout=timeout) as resp:
                data = resp.read()
                if _gzip is not None and (resp.headers.get('Content-Encoding') or '').lower() == 'gzip':
                    try:
                        data = _gzip.decompress(data)
                    except Exception:
                        pass
            return data.decode('utf-8', 'ignore')
        except Exception:
            if k + 1 < max(1, retries):
                time.sleep(0.4)
    return ''



def _get_bytes(url, referer=None, timeout=15, retries=2):
    """二进制 GET（.torrent 种子文件；gzip 不常见但兼容）；失败返回 b''。"""
    for k in range(max(1, retries)):
        try:
            req = urllib.request.Request(url, headers=_hdr(referer))
            with urllib.request.urlopen(req, timeout=timeout) as resp:
                data = resp.read()
                if _gzip is not None and (resp.headers.get('Content-Encoding') or '').lower() == 'gzip':
                    try:
                        data = _gzip.decompress(data)
                    except Exception:
                        pass
            return data
        except Exception:
            if k + 1 < max(1, retries):
                time.sleep(0.4)
    return b''


def _u(s):
    return urllib.parse.quote(str(s or ''))


def _un(s):
    return urllib.parse.unquote(str(s or ''))


def _clean(s):
    s = re.sub(r'<[^>]+>', '', s or '')
    s = html.unescape(s)
    return re.sub(r'\s+', ' ', s).strip()


def _abs_url(href):
    if not href:
        return ''
    href = html.unescape(href).strip()
    if href.startswith('//'):
        return 'https:' + href
    if href.startswith('http'):
        return href
    return HOST + (href if href.startswith('/') else '/' + href)


# ---------------------------------------------------------------- 列表解析

def _cards(h):
    """解析 module-item 卡片（首页 / 分类 / 搜索共用）。"""
    out = []
    seen = set()
    for blk in re.split(r'<div class="module-item">', h or '')[1:]:
        m = re.search(r'<a[^>]+class="module-item-title"[^>]*href="([^"]+)"[^>]*title="([^"]*)"', blk)
        if not m:
            m = re.search(r'<a[^>]+href="([^"]+)"[^>]*class="module-item-title"[^>]*title="([^"]*)"', blk)
        if not m:
            m = re.search(r'<a[^>]+href="(/detail/\d+\.html)"[^>]*title="([^"]*)"', blk)
        if not m:
            continue
        href = _abs_url(m.group(1))
        name = html.unescape(m.group(2) or '').strip()
        if not re.search(r'/detail/\d+\.html', href) or not name:
            continue
        if href in seen:
            continue
        seen.add(href)
        # 海报：data-src 优先（懒加载真图），排除站内资源图
        pic = ''
        for pm in re.finditer(r'<img[^>]+?(?:data-src|src)="([^"]+)"', blk):
            cand = _abs_url(pm.group(1))
            if cand.startswith('http') and '/assets/' not in cand:
                pic = cand
                break
        # 备注：年份 + 地区（次选类型）
        year = area = genre = ''
        cap = re.search(r'<div class="module-item-caption">(.*?)</div>', blk, re.S)
        if cap:
            for sm in re.finditer(r'<span([^>]*)>(.*?)</span>', cap.group(1), re.S):
                txt = _clean(sm.group(2))
                if not txt:
                    continue
                if 'video-class' in sm.group(1):
                    genre = txt
                elif re.fullmatch(r'(19|20)\d{2}', txt):
                    year = txt
                elif not area:
                    area = txt
        remarks = ' '.join(x for x in (year, area) if x) or genre or year
        out.append({
            'vod_id': href,
            'vod_name': name,
            'vod_pic': pic,
            'vod_remarks': remarks,
        })
    return out


def _pagecount(h, tid):
    pages = [int(x) for x in re.findall(r'/type/%s/(\d+)/' % re.escape(str(tid or '')), h or '')]
    return max(pages) if pages else 1


def _extend_params(extend):
    ex = {}
    if isinstance(extend, dict):
        ex = dict(extend)
    elif extend:
        s = str(extend).strip()
        if s.startswith('{'):
            try:
                ex = json.loads(s)
            except Exception:
                ex = {}
        if not ex:
            for kv in s.replace('?', '&').split('&'):
                if '=' in kv:
                    k, v = kv.split('=', 1)
                    ex[k.strip()] = _un(v.strip())
    return ex if isinstance(ex, dict) else {}


def _num(v, default='0'):
    v = str(v or '').strip()
    if v.lower() in ('', 'all', '全部'):
        return default
    m = re.search(r'\d+', v)
    return m.group(0) if m else default


def _cat_url(tid, pg, extend):
    ex = _extend_params(extend)
    a = _num(ex.get('a', ex.get('area', '0')))
    o = _num(ex.get('o', ex.get('order', '0')))
    t = _num(ex.get('t', ex.get('type', '0')))
    y = _num(ex.get('y', ex.get('year', '0')))
    try:
        page = int(pg or 1)
    except Exception:
        page = 1
    if page < 1:
        page = 1
    base = HOST + '/type/%s/' % _u(tid)
    if page > 1:
        base += '%d/' % page
    return base + '?a=%s&o=%s&t=%s&y=%s' % (a, o, t, y)


# ---------------------------------------------------------------- 详情解析

def _info_map(seg):
    """详情 video-info-items -> {标签: 值}。"""
    out = {}
    for chunk in seg.split('<div class="video-info-items">')[1:]:
        tm = re.search(r'video-info-itemtitle">([^<]*)</span>', chunk)
        if not tm:
            continue
        label = _clean(tm.group(1)).rstrip('：:').strip()
        body = chunk[tm.end():]
        body = re.sub(r'<a[^>]*class="shrink"[^>]*>.*?</a>', '', body, flags=re.S)
        val = _clean(body)
        val = re.sub(r'\s*收起\s*$', '', val).strip()
        if label and label not in out:
            out[label] = val
    return out


def _magnet_lines(h):
    """详情页资源下载区 -> [(线路名, [ {url,text,size,title} ])]；跳过网盘 tab（/pdown/）。"""
    i = h.find('id="download-list"')
    if i < 0:
        return []
    seg = h[i:]
    j = seg.find('</main>')
    if j > 0:
        seg = seg[:j]
    tabs = [html.unescape(x).strip() for x in re.findall(r'data-dropdown-value="([^"]+)"', seg)]
    parts = re.split(r'<div class="module-list[^"]*module-downlist[^"]*">', seg)[1:]
    lines = []
    for idx, part in enumerate(parts):
        rows = []
        for am in re.finditer(r'<a class="module-row-text copy" href="([^"]+)" title="([^"]*)"[^>]*>(.*?)</a>', part, re.S):
            href = html.unescape(am.group(1)).strip()
            if not href.startswith('/tdown/'):
                continue
            inner = am.group(3)
            h4 = re.search(r'<h4>(.*?)</h4>', inner, re.S)
            raw = h4.group(1) if h4 else inner
            sm = re.search(r'\[\s*([\d.]+\s*(?:GB|MB|TB))\s*\]', _clean(raw), re.I)
            size = sm.group(1).upper().replace(' ', '') if sm else ''
            rows.append({
                'url': href,
                'title': html.unescape(am.group(2) or ''),
                'text': _clean(raw),
                'size': size,
            })
        if not rows:
            continue
        name = tabs[idx] if idx < len(tabs) and tabs[idx] else ('磁力%d' % (idx + 1))
        lines.append((name, rows))
    return lines


def _ep_of(text):
    t = text or ''
    m = _EP_RANGE.search(t)
    if m:
        return (int(m.group(1)), '第%d-%d集' % (int(m.group(1)), int(m.group(2))))
    m = _EP_ONE.search(t)
    if m:
        return (int(m.group(1)), '第%d集' % int(m.group(1)))
    m = _EP_SE.search(t)
    if m:
        return (int(m.group(1)), '第%d集' % int(m.group(1)))
    m = _EP_ALL.search(t)
    if m:
        return (None, '全%d集' % int(m.group(1)))
    return None


def _short(t, n=28):
    t = re.sub(r'\[\s*[\d.]+\s*(?:GB|MB|TB)\s*\]', '', t or '', flags=re.I).strip()
    t = t.strip(' .-_/')
    return t if len(t) <= n else t[:n - 1] + '…'


_MOVIE_TAGS = [
    (r'IMAX', 'IMAX'),
    (r'60\s*帧|50\s*帧|60FPS|50FPS|HFR', '60FPS'),
    (r'REMUX', 'REMUX'),
    (r'蓝光原盘|原盘', '原盘'),
    (r'HDR', 'HDR'),
    (r'杜比视界|DoVi|\bDV\b', 'DV'),
    (r'10bit', '10bit'),
    (r'x265|H\.?265|HEVC', 'H265'),
    (r'x264|H\.?264|AVC', 'H264'),
    (r'BluRay|Blu-ray|蓝光', 'BluRay'),
    (r'WEB-DL|WEBRip', 'WEB-DL'),
    (r'纯净版', '纯净版'),
    (r'水印', '水印'),
    (r'无字', '无字'),
]


def _movie_label(text, size, name):
    t = re.sub(r'\[\s*[\d.]+\s*(?:GB|MB|TB)\s*\]', '', text or '', flags=re.I).strip()
    nm = _clean(name or '')
    if nm and t.startswith(nm):
        t = t[len(nm):].lstrip(' .-_[')
    tags = []
    for pat, lab in _MOVIE_TAGS:
        if re.search(pat, t, re.I) and lab not in tags:
            tags.append(lab)
    gm = re.search(r'-([A-Za-z][A-Za-z0-9]{2,})\s*$', t.strip())
    group = gm.group(1) if gm else ''
    parts = tags + ([group] if group else []) + ([size] if size else [])
    if not parts:
        return _short(t, 28) or ('磁力 ' + size).strip()
    return ' '.join(parts)[:46].strip()


def _clean_lab(s):
    """选集名不能含 '#'/'$'（play_url 分隔符），统一清洗。"""
    return re.sub(r'\s+', ' ', str(s or '').replace('#', ' ').replace('$', ' ')).strip() or '磁力'


def _label_rows(rows, name):
    """把一行线路的 rows 切成 (选集名, url) 列表。"""
    eps = [_ep_of(r['text']) for r in rows]
    num_eps = [e for e in eps if e and e[0] is not None]
    ep_mode = len(set(e[0] for e in num_eps)) >= 2

    items = []  # (sortkey, idx, base_label, size, row)
    if ep_mode:
        for i, (r, e) in enumerate(zip(rows, eps)):
            if e:
                key = e[0] if e[0] is not None else 900000 + i
                lab = e[1]
            else:
                key = 950000 + i
                lab = _movie_label(r['text'], '', name)
                if not lab:
                    lab = _short(r['text'], 26) or '磁力'
            items.append([key, i, lab, r['size'], r])
    else:
        for i, r in enumerate(rows):
            e = eps[i]
            if e and e[0] is not None:
                lab = e[1]
            elif e and e[0] is None:
                lab = e[1]
            else:
                lab = _movie_label(r['text'], r['size'], name)
            items.append([i, i, lab, r['size'], r])
    items.sort(key=lambda x: (x[0], x[1]))
    for it in items:
        it[2] = _clean_lab(it[2])

    # 重名消歧：先补体积（标签已含体积则不补），仍重则加 (2)(3) 序号
    def _dups(arr):
        cnt = {}
        for it in arr:
            cnt[it[2]] = cnt.get(it[2], 0) + 1
        return cnt
    cnt = _dups(items)
    for it in items:
        if cnt.get(it[2], 0) > 1 and it[3] and it[3] not in it[2]:
            it[2] = _clean_lab('%s %s' % (it[2], it[3]))
    cnt = _dups(items)
    seen_i = {}
    for it in items:
        lab = it[2]
        idx = seen_i.get(lab, 0) + 1
        seen_i[lab] = idx
        if cnt.get(lab, 0) > 1 and idx > 1:
            it[2] = '%s (%d)' % (lab, idx)
    return [(it[2], it[4]['url']) for it in items]


def _tdown_url(pid):
    m = re.search(r'/tdown/(\d+)\.html', str(pid or ''))
    if not m:
        return ''
    return HOST + '/tdown/%s.html' % m.group(1)


def _extract_hash(page):
    """tdown 页 -> 40 位 btih（Hash 字段 / meta keywords / 磁力 href 任一处）。"""
    if not page:
        return ''
    m = re.search(r'urn:btih:([0-9a-fA-F]{40})', page)
    if m:
        return m.group(1).lower()
    m = re.search(r'Hash:\s*</span>\s*<div class="video-info-item">.*?([0-9a-fA-F]{40})', page, re.S)
    if not m:
        m = re.search(r'<meta name="keywords" content="[^"]*?([0-9a-fA-F]{40})', page)
    return m.group(1).lower() if m else ''


# 公共 tracker（tdown 页只给裸 hash，补 tr 提升壳端/迅雷引擎找节点成功率）
_TRACKERS = [
    'udp://tracker.opentrackr.org:1337/announce',
    'udp://open.stealth.si:80/announce',
    'udp://tracker.torrent.eu.org:451/announce',
    'udp://exodus.desync.com:6969/announce',
    'udp://tracker.dler.org:6969/announce',
    'udp://open.demonii.com:1337/announce',
    'http://tracker.opentrackr.org:1337/announce',
    'https://tracker.torrent.eu.org:443/announce',
]


def _mag_build(btih, seed_name=''):
    """裸 hash -> 可播 magnet（xt 原样 + 干净 dn + 公共 tr）。"""
    h = re.sub(r'[^0-9a-fA-F]', '', btih or '')
    if len(h) != 40:
        return ''
    nm = _clean(seed_name or '')
    nm = re.sub(r'\.(mp4|mkv|avi|mov|rmvb|wmv|ts|torrent)$', '', nm, flags=re.I).strip()
    parts = ['xt=urn:btih:' + h.lower()]
    if nm:
        parts.append('dn=' + urllib.parse.quote(nm[:120], safe=''))
    for tr in _TRACKERS:
        parts.append('tr=' + urllib.parse.quote(tr, safe=''))
    return 'magnet:?' + '&'.join(parts)


def _seed_name_of(page):
    """tdown 页里的种子名（种子片名 / h3 副标题）—— 作 dn 与展示名。"""
    m = re.search(r'种子片名:\s*</span>\s*<div class="video-info-item"><span class="slash">/</span>([^<]*)</div>', page or '')
    if m:
        nm = _clean(m.group(1))
        if nm:
            return nm
    m = re.search(r'<h3[^>]*class="video-subtitle"[^>]*>(.*?)</h3>', page or '', re.S)
    if m:
        nm = _clean(m.group(1))
        if nm:
            return nm
    return ''


def _tdown_parse(url):
    """tdown 页 -> {'btih': 40hex, 'dlt': '/dlt/...'}（缓存 TTL 1800s）。"""
    now = time.time()
    with _TD_LOCK:
        ent = _TD_CACHE.get(url)
        if ent and ent[0] > now:
            return ent[1]
    page = _get(url, referer=HOST + '/')
    info = {'btih': '', 'dlt': ''}
    if page:
        info['btih'] = _extract_hash(page)
        m = re.search(r'href="(/dlt/[^"]+)"', page)
        if m:
            info['dlt'] = html.unescape(m.group(1))
    if info['btih'] or info['dlt']:
        with _TD_LOCK:
            if len(_TD_CACHE) > 512:
                _TD_CACHE.clear()
            _TD_CACHE[url] = (now + _TD_TTL, info)
    return info


def _bdec(data, i=0):
    """极简 bencode 解码（仅取结构）：返回 (obj, next_i)。字典键保持 bytes。"""
    c = data[i:i + 1]
    if c == b'i':
        j = data.index(b'e', i + 1)
        return int(data[i + 1:j]), j + 1
    if c == b'l':
        out = []
        i += 1
        while data[i:i + 1] != b'e':
            v, i = _bdec(data, i)
            out.append(v)
        return out, i + 1
    if c == b'd':
        out = {}
        i += 1
        while data[i:i + 1] != b'e':
            k, i = _bdec(data, i)
            v, i = _bdec(data, i)
            out[k] = v
        return out, i + 1
    j = data.index(b':', i)
    n = int(data[i:j])
    return data[j + 1:j + 1 + n], j + 1 + n


_VID_EXT = ('mkv', 'mp4', 'avi', 'ts', 'm2ts', 'mov', 'wmv', 'rmvb', 'rm',
            'flv', 'webm', 'mpg', 'mpeg', 'm4v', '3gp', 'vob')


def _tor_files(info):
    """info 字典 -> [{'idx': bencode files 序号, 'parts': 相对路径段, 'name': 文件名, 'size': 字节}]"""
    files = info.get(b'files')
    if not files:
        nm = info.get(b'name')
        nm = nm.decode('utf-8', 'ignore') if isinstance(nm, bytes) else (str(nm) if nm else '')
        if not nm:
            return []
        return [{'idx': 0, 'parts': [], 'name': nm, 'size': int(info.get(b'length') or 0)}]
    out = []
    for idx, f in enumerate(files):
        if not isinstance(f, dict):
            continue
        parts = [p.decode('utf-8', 'ignore') if isinstance(p, bytes) else str(p)
                 for p in (f.get(b'path') or [])]
        if not parts:
            continue
        out.append({'idx': idx, 'parts': parts, 'name': parts[-1],
                    'size': int(f.get(b'length') or 0)})
    return out


def _pick_file(fs):
    """正片挑选规则：优先视频扩展名且非 sample，否则体积最大。"""
    if not fs:
        return None
    vids = []
    for f in fs:
        nm = f['name']
        ext = nm.rsplit('.', 1)[-1].lower() if '.' in nm else ''
        if ext in _VID_EXT:
            vids.append(f)
    pool = vids or fs
    if len(pool) > 1:
        for f in pool:
            if 'sample' not in f['name'].lower():
                return f
    return max(pool, key=lambda x: x['size'])


def _torrent_pick(data):
    """解析 .torrent -> (正片文件名, index, 体积)；index 为 bencode files 序号。"""
    try:
        tor, _ = _bdec(data, 0)
        info = tor.get(b'info') if isinstance(tor, dict) else None
        if not isinstance(info, dict):
            return ('', -1, 0)
        f = _pick_file(_tor_files(info))
        if not f:
            return ('', -1, 0)
        return (f['name'], f['idx'], f['size'])
    except Exception:
        return ('', -1, 0)


def _tor_seed_urls(data):
    """从 .torrent 取正片 web-seed 直链候选（BEP19 url-list）。
    路径 = <url-list 基址>/<info.name>/<正片相对路径>（quote(safe='') 编码）。
    单文件种子 = <基址>/<info.name>。无 url-list/解析失败返回 []。"""
    try:
        tor, _ = _bdec(data, 0)
        if not isinstance(tor, dict):
            return []
        info = tor.get(b'info')
        if not isinstance(info, dict):
            return []
        ul = tor.get(b'url-list')
        if isinstance(ul, bytes):
            ul = [ul]
        if not isinstance(ul, list) or not ul:
            return []
        f = _pick_file(_tor_files(info))
        if not f:
            return []
        iname = info.get(b'name') or b''
        iname = iname.decode('utf-8', 'ignore') if isinstance(iname, bytes) else ''
        q = lambda s: urllib.parse.quote(s, safe='')
        rel = '/'.join(q(p) for p in f['parts'])
        tail = (q(iname) + '/' + rel) if rel else q(iname)
        out = []
        for b in ul:
            if isinstance(b, bytes):
                try:
                    b = b.decode('utf-8', 'ignore')
                except Exception:
                    continue
            if not isinstance(b, str):
                continue
            b = b.strip()
            if not b.startswith('http'):
                continue
            if not b.endswith('/'):
                b += '/'
            out.append(b + tail)
        return out
    except Exception:
        return []


_WS_POOL = {}
_WS_LOCK = threading.Lock()


def _ws_probe_one(url, out, timeout=3.0):
    """Range 探测单个 web-seed（取前 64KB 计吞吐）；成功把 (耗时, url) 写进 out。"""
    try:
        req = urllib.request.Request(url)
        req.add_header('User-Agent', UA)
        req.add_header('Range', 'bytes=0-65535')
        t0 = time.time()
        r = urllib.request.urlopen(req, timeout=timeout)
        if r.status in (200, 206):
            r.read(65536)
            dt = time.time() - t0
            if out is not None:
                out.append((dt, url))
        try:
            r.close()
        except Exception:
            pass
    except Exception:
        pass


def _ws_pick(btih, urls):
    """并发探测 web-seed（3s 超时）取最快可用直链；按 btih 缓存 TTL 600s。全失败返回 ''。"""
    if not urls:
        return ''
    now = time.time()
    h = re.sub(r'[^0-9a-fA-F]', '', btih or '').lower()
    with _WS_LOCK:
        ent = _WS_POOL.get(h)
        if ent and ent[0] > now and ent[1] in urls:
            return ent[1]
    res = []
    ths = []
    for u in urls[:12]:
        t = threading.Thread(target=_ws_probe_one, args=(u, res))
        t.daemon = True
        t.start()
        ths.append(t)
    t1 = time.time() + 3.3
    for t in ths:
        t.join(max(0.0, t1 - time.time()))
    if res:
        res.sort()
        best = res[0][1]
        with _WS_LOCK:
            if len(_WS_POOL) > 256:
                _WS_POOL.clear()
            _WS_POOL[h] = (now + 600, best)
        return best
    return ''


# ---- 本地裁剪流代理（web-seed -> 壳端 ExoPlayer）----------------------------
# 2026-12-18 真机定位（功夫 2160p DV H265 17.03GB）：
#   种子内嵌 8 个字体（顶层 Attachments 元素 = 57,561,512B，位于 Tracks 之后、
#   第一个 Cluster 之前）；ExoPlayer 的 MatroskaExtractor 必须顺序跳过这 57MB 才
#   读到第一个 Cluster，而 web-seed 单连接只有 2~3MB/s → 约 20s+，超过壳端
#   15s 启动看门狗 → 播放器报「连接超时」并自动换线（壳日志只有 15s 后 STOPPED）。
# 方案：脚本内起 127.0.0.1 代理，对播放器输出「去掉 Attachments 的虚拟 MKV」：
#   virtual = 原头部 [0, cut_start)（Segment 大小、SeekHead 内偏移、Cues 簇偏移全部
#             按 cut_len 修正）
#           + 原文件 [cut_start + cut_len, EOF)
# 播放器只拉 9KB 头部后直接落到 57MB 处的第一个 Cluster（1~2s 出流）；Range/seek
# 照常可用（Cues 元素整块拉取后在内存打补丁 -cut_len 再按需切片回给客户端）。
# 无 Attachments/解析失败时退化为纯透传代理（同样不直接暴露给播放器）。
try:
    import socketserver as _ss
    from http.server import BaseHTTPRequestHandler as _BHR
    _HAS_WP = True
except Exception:
    _HAS_WP = False

_WP_LOCK = threading.Lock()
_WP_PORT = 0
_WP_MAP = {}
_WP_PLAN = {}
_WP_SEQ = [0]


def _eid(b, i):
    if i >= len(b):
        return 0, 0
    first = b[i]
    if first == 0:
        return 0, 0
    l = 1
    mask = 0x80
    while l <= 4 and not (first & mask):
        mask >>= 1
        l += 1
    if l > 4 or i + l > len(b):
        return 0, 0
    return int.from_bytes(bytes(b[i:i + l]), 'big'), l


def _esz(b, i):
    if i >= len(b):
        return -1, 0
    first = b[i]
    if first == 0:
        return -1, 0
    l = 1
    mask = 0x80
    while l <= 8 and not (first & mask):
        mask >>= 1
        l += 1
    if l > 8 or i + l > len(b):
        return -1, 0
    v = first & (mask - 1)
    for k in range(1, l):
        v = (v << 8) | b[i + k]
    return v, l


def _esz_put(val, l):
    out = bytearray(l)
    for k in range(l - 1, -1, -1):
        out[k] = val & 0xFF
        val >>= 8
    out[0] |= (0x100 >> l)
    return bytes(out)


def _wm_plain_plan(url, size):
    return {'url': url, 'head': b'', 'cut_start': 0, 'cut_len': 0, 'vsize': size,
            'real_size': size, 'seg_data': 0, 'cues_abs': 0, 'lk': threading.Lock(),
            'cue_done': False, 'cue_data': None, 'cue_lo': 0, 'cue_hi': 0}


def _mkv_trim_plan(head, real_size, url):
    """解析 MKV 顶层结构：若首个 Cluster 前有 Attachments 就裁掉它并修正偏移。
    返回 plan（失败返回 None，由调用方退化为纯透传）。"""
    try:
        if not head or len(head) < 64 or head[:4] != b'\x1aE\xdf\xa3' or real_size <= 64:
            return None
        il = 4
        sz, sl = _esz(head, il)
        if sz is None or sz < 0:
            return None
        p = il + sl + sz
        sid, il = _eid(head, p)
        if sid != 0x18538067:
            return None
        seg_sz, sl = _esz(head, p + il)
        seg_pos = p + il
        seg_data = seg_pos + sl
        if seg_sz is None or seg_sz <= 0:
            return None
        if seg_sz > real_size + 64 or seg_sz < real_size - 65536:
            # Segment 大小应与文件大小基本一致，否则不是我们要处理的常规文件
            if seg_sz > real_size + 65536:
                return None
        q = seg_data
        att = None
        seeks = []
        while q + 8 < len(head):
            e, l2 = _eid(head, q)
            if not e:
                break
            s2, sl2 = _esz(head, q + l2)
            if s2 is None or s2 < 0:
                break
            hs = q + l2 + sl2
            if e == 0x1F43B675:
                break
            if e == 0x114D9B74:
                seeks.append((hs, s2))
            if e == 0x1941A469 and s2 > 0:
                att = (q, hs + s2 - q)
                break
            if hs + s2 > len(head):
                break
            q = hs + s2
        if not att:
            return None
        cut_start, cut_len = att
        if cut_start <= 0 or cut_len <= 0 or cut_start + cut_len >= real_size:
            return None
        headb = bytearray(head[:cut_start])
        # 1) Segment 大小 -cut_len
        try:
            enc = _esz_put(seg_sz - cut_len, sl)
        except Exception:
            return None
        if len(enc) != sl or seg_pos + sl > len(headb):
            return None
        headb[seg_pos:seg_pos + sl] = enc
        # 2) SeekHead 各 Seek 的 SeekPosition：>= cut_start 的 -cut_len；
        #    Attachments 那条改成未知 SeekID（防止被当成有效 Seek 目标）
        cues_rel = None
        for hs, esz in seeks:
            j = hs
            end = min(hs + esz, len(headb))
            while j + 2 <= end:
                e2, l2 = _eid(headb, j)
                if not e2:
                    break
                s2, sl2 = _esz(headb, j + l2)
                if s2 is None or s2 < 0:
                    break
                h2 = j + l2 + sl2
                if e2 == 0x4DBB:
                    k = h2
                    ke = min(h2 + s2, len(headb))
                    id_pos = id_len = None
                    id_val = None
                    pos_pos = pos_len = None
                    pos_val = None
                    while k + 2 <= ke:
                        e3, l3 = _eid(headb, k)
                        if not e3:
                            break
                        s3, sl3 = _esz(headb, k + l3)
                        if s3 is None or s3 < 0:
                            break
                        h3 = k + l3 + sl3
                        if e3 == 0x53AB:
                            id_val = int.from_bytes(bytes(headb[h3:h3 + s3]), 'big')
                            id_pos, id_len = h3, s3
                        elif e3 == 0x53AC:
                            pos_val = int.from_bytes(bytes(headb[h3:h3 + s3]), 'big')
                            pos_pos, pos_len = h3, s3
                        k = h3 + s3
                    if pos_pos is not None and pos_val is not None:
                        if id_val == 0x1C53BB6B:
                            cues_rel = pos_val
                        if id_val == 0x1941A469:
                            if id_pos is not None and id_len == 4:
                                headb[id_pos:id_pos + 4] = b'\x19\x41\xa4\x68'
                            newv = 0x1003 if pos_val >= cut_len else pos_val
                        elif pos_val >= cut_start:
                            newv = pos_val - cut_len
                        else:
                            newv = pos_val
                        if pos_len and newv >= 0 and newv < (1 << (8 * pos_len)):
                            # SeekPosition 的载荷是 EBML uint 原始大端字节（不是 size vint，无 marker 位）
                            headb[pos_pos:pos_pos + pos_len] = newv.to_bytes(pos_len, 'big')
                j = h2 + s2
        cues_abs = (seg_data + cues_rel) if cues_rel else 0
        return {'url': url, 'head': bytes(headb), 'cut_start': cut_start, 'cut_len': cut_len,
                'vsize': real_size - cut_len, 'real_size': real_size, 'seg_data': seg_data,
                'cues_abs': cues_abs, 'lk': threading.Lock(), 'cue_done': False,
                'cue_data': None, 'cue_lo': 0, 'cue_hi': 0}
    except Exception:
        return None


def _mkv_cues_patch(data, seg_data, cut_len, cut_start):
    """Cues 元素（含头）内所有 CueClusterPosition(F1) 的值 >= cut_start 的减 cut_len。"""
    try:
        out = bytearray(data)
        e, il = _eid(out, 0)
        if e != 0x1C53BB6B:
            return bytes(out)
        sz, sl = _esz(out, il)
        p = il + sl
        end = min(len(out), p + sz) if sz and sz > 0 else len(out)

        def walk(a, b):
            i = a
            while i + 2 <= b:
                e2, l2 = _eid(out, i)
                if not e2:
                    break
                s2, sl2 = _esz(out, i + l2)
                if s2 is None or s2 < 0:
                    break
                h = i + l2 + sl2
                if e2 == 0xF1 and s2 > 0 and h + s2 <= len(out):
                    v = int.from_bytes(bytes(out[h:h + s2]), 'big')
                    if v >= cut_start:
                        nv = v - cut_len
                        if nv >= 0 and nv < (1 << (8 * s2)):
                            out[h:h + s2] = nv.to_bytes(s2, 'big')
                    i = h + s2
                elif e2 in (0xBB, 0xB7):
                    walk(h, min(h + s2, b))
                    i = h + s2
                else:
                    i = h + s2

        walk(p, end)
        return bytes(out)
    except Exception:
        return data


def _wm_probe(url):
    """Range 0-65535 -> (头部字节, 总大小)；失败返回 (b'', 0)。"""
    try:
        req = urllib.request.Request(url)
        req.add_header('User-Agent', UA)
        req.add_header('Range', 'bytes=0-65535')
        t0 = time.time()
        r = urllib.request.urlopen(req, timeout=8)
        data = r.read()
        tot = 0
        cr = r.headers.get('Content-Range') or ''
        m = re.search(r'/(\d+)\s*$', cr)
        if m:
            tot = int(m.group(1))
        elif r.status == 200:
            cl = r.headers.get('Content-Length') or ''
            if cl.isdigit():
                tot = int(cl)
        r.close()
        _ = t0
        return (data or b''), tot
    except Exception:
        return b'', 0


def _wm_fetch(url, a, b, timeout=20, retries=2):
    """带 Range 的整段 GET（小段：Cues/头部）；失败返回 b''。"""
    for k in range(max(1, retries)):
        try:
            req = urllib.request.Request(url)
            req.add_header('User-Agent', UA)
            req.add_header('Range', 'bytes=%d-%d' % (a, b))
            r = urllib.request.urlopen(req, timeout=timeout)
            data = r.read()
            r.close()
            if data:
                return data
        except Exception:
            pass
        if k + 1 < max(1, retries):
            time.sleep(0.2)
    return b''


def _wm_pump(plan, ra, rb, wf):
    """真实区间 [ra, rb] 流式写回客户端（不整段缓存）。"""
    req = urllib.request.Request(plan['url'])
    req.add_header('User-Agent', UA)
    req.add_header('Range', 'bytes=%d-%d' % (ra, rb))
    r = urllib.request.urlopen(req, timeout=25)
    try:
        while True:
            chunk = r.read(262144)
            if not chunk:
                break
            wf.write(chunk)
    finally:
        try:
            r.close()
        except Exception:
            pass


def _wm_cues_ready(plan):
    """确保 Cues 元素已整块拉取并打补丁（线程安全，只做一次）。"""
    lk = plan.get('lk')
    if lk is None:
        return b''
    with lk:
        if plan.get('cue_done'):
            return plan.get('cue_data') or b''
        plan['cue_done'] = True
        abs_ = plan.get('cues_abs') or 0
        rs = plan.get('real_size') or 0
        if not abs_ or abs_ <= 0 or abs_ >= rs:
            plan['cue_data'] = b''
            return b''
        hd = _wm_fetch(plan['url'], abs_, min(rs - 1, abs_ + 31), timeout=8, retries=1)
        e, il = _eid(hd, 0)
        if e != 0x1C53BB6B:
            plan['cue_data'] = b''
            return b''
        sz, sl = _esz(hd, il)
        if sz is None or sz < 0 or sz > 16 * 1024 * 1024:
            plan['cue_data'] = b''
            return b''
        lo = abs_
        hi = min(rs, abs_ + il + sl + sz)
        data = _wm_fetch(plan['url'], lo, hi - 1, timeout=20, retries=2)
        if not data:
            plan['cue_data'] = b''
            return b''
        dz = _mkv_cues_patch(data, plan.get('seg_data') or 0, plan['cut_len'], plan['cut_start'])
        plan['cue_lo'] = lo
        plan['cue_hi'] = lo + len(dz)
        plan['cue_data'] = dz
        return dz


def _wp_log(msg):
    try:
        with open('/sdcard/tmp/wp_req.log', 'a') as f:
            f.write('%.2f %s\n' % (time.time(), msg))
    except Exception:
        pass


def _wp_handler():
    class _H(_BHR):
        protocol_version = 'HTTP/1.1'

        def log_message(self, *a):
            pass

        def do_GET(self):
            self._do(False)

        def do_HEAD(self):
            self._do(True)

        def _do(self, head_only):
            try:
                _wp_log('REQ ' + self.path + ' ' + repr(self.headers.get('Range')))
                key = self.path.split('?', 1)[0].strip('/').split('/')[-1]
                if key.endswith('.mkv'):
                    key = key[:-4]
                plan = _WP_MAP.get(key)
                if not plan:
                    _wp_log('404 key=' + key)
                    self.send_response(404)
                    self.send_header('Content-Length', '0')
                    self.end_headers()
                    return
                vsize = plan['vsize']
                rng = self.headers.get('Range') or ''
                v0, v1 = 0, vsize - 1
                m = re.match(r'bytes=(\d*)-(\d*)', rng)
                if m:
                    s0, s1 = m.group(1), m.group(2)
                    if not s0:
                        if s1:
                            v0 = max(0, vsize - int(s1))
                    else:
                        v0 = int(s0)
                        if s1:
                            v1 = int(s1)
                if v0 < 0:
                    v0 = 0
                if v1 >= vsize:
                    v1 = vsize - 1
                if v0 > v1:
                    _wp_log('416 v0=%s v1=%s vsize=%s rng=%r' % (v0, v1, vsize, rng))
                    self.send_response(416)
                    self.send_header('Content-Range', 'bytes */%d' % vsize)
                    self.send_header('Content-Length', '0')
                    self.end_headers()
                    return
                self.send_response(206)
                self.send_header('Content-Type', 'video/x-matroska')
                self.send_header('Content-Range', 'bytes %d-%d/%d' % (v0, v1, vsize))
                self.send_header('Content-Length', str(v1 - v0 + 1))
                self.send_header('Accept-Ranges', 'bytes')
                self.send_header('Connection', 'close')
                self.end_headers()
                self.close_connection = True
                if head_only:
                    return
                wf = self.wfile
                cs = plan['cut_start']
                cl = plan['cut_len']
                pos = v0
                if cs and pos < cs:
                    pe = min(v1 + 1, cs)
                    wf.write(plan['head'][pos:pe])
                    pos = pe
                if pos > v1:
                    return
                cur = pos + cl
                end = v1 + cl
                cables = plan.get('cues_abs') or 0
                cues_ready = bool(plan.get('cue_data'))
                while cur <= end:
                    if cables and not cues_ready and end >= cables:
                        _wm_cues_ready(plan)
                        cues_ready = True
                    cdat = plan.get('cue_data') if cues_ready else b''
                    clo = plan.get('cue_lo') or 0
                    chi = clo + len(cdat) if cdat else 0
                    if cdat and cur < chi and end >= clo:
                        if cur < clo:
                            _wm_pump(plan, cur, clo - 1, wf)
                            cur = clo
                        if cur <= end and cur < chi:
                            pe = min(end + 1, chi)
                            wf.write(cdat[cur - clo:pe - clo])
                            cur = pe
                        continue
                    _wm_pump(plan, cur, end, wf)
                    cur = end + 1
            except Exception as e:
                _wp_log('ERR ' + repr(e))
                try:
                    self.close_connection = True
                except Exception:
                    pass

    return _H


def _wm_start():
    global _WP_PORT
    if not _HAS_WP:
        return 0
    with _WP_LOCK:
        if _WP_PORT:
            return _WP_PORT
        try:
            srv = _ss.ThreadingTCPServer(('127.0.0.1', 0), _wp_handler())
            srv.daemon_threads = True
            srv.allow_reuse_address = True
            _WP_PORT = srv.server_address[1]
            threading.Thread(target=srv.serve_forever, daemon=True).start()
        except Exception:
            _WP_PORT = 0
        return _WP_PORT


def _wm_wrap(btih, url, fsize):
    """web-seed 直链 -> 本地裁剪代理地址；失败返回 ''（调用方回落直链）。"""
    if not url or not _HAS_WP:
        return ''
    try:
        port = _wm_start()
        if not port:
            return ''
        h = re.sub(r'[^0-9a-fA-F]', '', btih or '').lower()
        now = time.time()
        plan = None
        if fsize and fsize > 0:
            with _WP_LOCK:
                ent = _WP_PLAN.get(h)
                if ent and ent[0] > now and ent[1].get('url') == url and ent[1].get('real_size') == fsize:
                    plan = ent[1]
        if plan is None:
            head, tot = _wm_probe(url)
            if tot <= 0 and fsize and fsize > 0:
                tot = fsize
            if tot <= 0:
                return ''
            plan = _mkv_trim_plan(head, tot, url) if head else None
            if plan is None:
                plan = _wm_plain_plan(url, tot)
            if fsize and fsize > 0:
                with _WP_LOCK:
                    if len(_WP_PLAN) > 64:
                        _WP_PLAN.clear()
                        _WP_MAP.clear()
                    _WP_PLAN[h] = (now + 1800, plan)
        with _WP_LOCK:
            _WP_SEQ[0] += 1
            key = '%07x%04x' % (int(now) & 0xfffffff, _WP_SEQ[0] & 0xffff)
            if len(_WP_MAP) > 64:
                _WP_MAP.clear()
            _WP_MAP[key] = plan
        return 'http://127.0.0.1:%d/%s.mkv' % (port, key)
    except Exception:
        return ''


def _thunder_dir():
    """应用私有 cache/thunder 目录（脚本与壳同 uid，可读写）。"""
    bases = []
    try:
        with open('/proc/self/cmdline', 'rb') as _pf:
            raw = _pf.read()
        pkg = raw.split(b'\x00')[0].decode('utf-8', 'ignore').strip()
        if pkg and '.' in pkg and '/' not in pkg:
            bases.append('/data/user/0/%s/cache' % pkg)
            bases.append('/data/data/%s/cache' % pkg)
    except Exception:
        pass
    bases += ['/data/user/0/com.fongmi.android.TV516/cache',
              '/data/data/com.fongmi.android.TV516/cache']
    for b in bases:
        if not os.path.isdir(b):
            continue
        t = b + '/thunder'
        try:
            if not os.path.isdir(t):
                os.makedirs(t)
            if os.path.isdir(t):
                return t
        except Exception:
            pass
    return ''


def _local_torrent(btih, dlt, page_url):
    """下载 .torrent 到 cache/thunder/<md5>/<btih>.torrent 并解析 -> (path, name, index)。"""
    h = re.sub(r'[^0-9a-fA-F]', '', btih or '').lower()
    if len(h) != 40 or not dlt:
        return ('', '', -1)
    with _TOR_LOCK:
        hit = _TOR_CACHE.get(h)
        if hit and os.path.isfile(hit[0]):
            return hit
    root = _thunder_dir()
    if not root:
        return ('', '', -1)
    d = root + '/' + hashlib.md5(h.encode('ascii')).hexdigest()
    path = d + '/' + h + '.torrent'
    data = b''
    if os.path.isfile(path):
        try:
            with open(path, 'rb') as _tf:
                data = _tf.read()
        except Exception:
            data = b''
    if not (len(data) > 100 and data[:1] == b'd'):
        # tdown -> /dlt/<token> 落地页 -> /file/<token> 真 .torrent
        durl = HOST + dlt if dlt.startswith('/') else dlt
        land = _get(durl, referer=page_url, timeout=15, retries=2)
        m = re.search(r'href="(/file/[^"]+)"', land or '')
        if not m:
            return ('', '', -1)
        furl = HOST + html.unescape(m.group(1))
        data = _get_bytes(furl, referer=durl, timeout=20, retries=2)
        if not (len(data) > 100 and data[:1] == b'd'):
            return ('', '', -1)
        try:
            if not os.path.isdir(d):
                os.makedirs(d)
            tmp = '%s.tmp%d' % (path, threading.get_ident())
            with open(tmp, 'wb') as f:
                f.write(data)
            os.replace(tmp, path)
        except Exception:
            return ('', '', -1)
    name, idx, _sz = _torrent_pick(data)
    if not name or idx < 0:
        return ('', '', -1)
    out = (path, name, idx)
    with _TOR_LOCK:
        if len(_TOR_CACHE) > 256:
            _TOR_CACHE.clear()
        _TOR_CACHE[h] = out
    return out

class Spider(object):

    def init(self, extend=''):
        global HOST
        ex = _extend_params(extend)
        h = ex.get('host')
        if isinstance(h, str) and h.startswith('http'):
            HOST = h.rstrip('/')
        return None

    def getName(self):
        return 'BT影视'

    def destroy(self):
        pass

    def getDependence(self):
        return []

    def isVideoFormat(self, url):
        return False

    def manualVideoCheck(self):
        return False

    def homeContent(self, filter=False):
        classes = [{'type_id': c['type_id'], 'type_name': c['type_name']} for c in CLASSES]
        return {'class': classes, 'filters': FILTERS}

    def homeVideoContent(self):
        try:
            return {'list': _cards(_get(HOST + '/', referer=HOST + '/'))}
        except Exception:
            return {'list': []}

    def categoryContent(self, tid, pg=1, filter=False, extend=''):
        try:
            tid = str(tid or 'movies').strip() or 'movies'
            if tid not in ('movies', 'tv'):
                tid = 'movies'
            url = _cat_url(tid, pg, extend)
            h = _get(url, referer=HOST + '/')
            lst = _cards(h)
            return {
                'page': int(pg or 1),
                'pagecount': _pagecount(h, tid),
                'limit': len(lst),
                'total': len(lst) * max(1, _pagecount(h, tid)),
                'list': lst,
            }
        except Exception:
            return {'page': 1, 'pagecount': 1, 'limit': 0, 'total': 0, 'list': []}

    def searchContent(self, key, quick=False, pg='1'):
        try:
            k = str(key or '').strip()
            if not k:
                return {'list': []}
            h = _get(HOST + '/search/' + _u(k), referer=HOST + '/')
            lst = _cards(h)
            if not lst and ' ' in k:
                k2 = re.sub(r'\s+', '', k)
                h = _get(HOST + '/search/' + _u(k2), referer=HOST + '/')
                lst = _cards(h)
            return {'list': lst, 'page': 1, 'pagecount': 1, 'limit': len(lst), 'total': len(lst)}
        except Exception:
            return {'list': []}

    def detailContent(self, ids):
        try:
            vid = str(ids[0] if isinstance(ids, list) else ids).strip()
            url = vid if vid.startswith('http') else _abs_url(vid)
            h = _get(url, referer=HOST + '/')
            if not h:
                return {'list': []}
            tm = re.search(r'<h1[^>]*class="page-title"[^>]*>(.*?)</h1>', h, re.S)
            name = _clean(tm.group(1)) if tm else ''
            if not name:
                tm = re.search(r'<title>([^<]*)</title>', h)
                name = _clean(tm.group(1)).split('-')[0].strip() if tm else ''
            # 海报（video-cover 里的 data-src 真图）
            pic = ''
            vc = h.find('class="video-cover"')
            if vc >= 0:
                pm = re.search(r'<img[^>]+?(?:data-src|src)="([^"]+)"', h[vc:vc + 2500])
                if pm:
                    pic = _abs_url(pm.group(1))
            head = h[:h.find('id="download-list"')] if 'id="download-list"' in h else h[:20000]
            aux = re.search(r'<div class="video-info-aux[^>]*">(.*?)</div>', head, re.S)
            aux_txt = _clean(aux.group(1)) if aux else ''
            aux_parts = [x.strip() for x in aux_txt.split('/') if x.strip()]
            type_name = '影视'
            if aux_parts:
                p0 = aux_parts[0]
                if 'Movie' in p0 or re.search(r'电影', p0):
                    type_name = '电影'
                elif 'TV' in p0 or re.search(r'电视|剧', p0):
                    type_name = '电视'
            genres = [x for x in aux_parts[1:] if x] if len(aux_parts) > 1 else []
            info = _info_map(head)
            release = info.get('上映', '')
            ym = re.search(r'((?:19|20)\d{2})', release)
            year = ym.group(1) if ym else ''
            am = re.search(r'\(([^()]+)\)', release)
            area = am.group(1).strip() if am else ''
            if not area and len(genres) > 0:
                area = ''
            actor = re.sub(r'\s*/\s*', ' / ', info.get('主演', '')).strip(' /')
            director = re.sub(r'\s*/\s*', ' / ', info.get('导演', '')).strip(' /')
            content = info.get('剧情', '')
            if not content:
                dm = re.search(r'<meta name="description" content="([^"]*)"', h)
                content = html.unescape(dm.group(1)) if dm else ''

            lines = _magnet_lines(h)
            play_from, play_url = [], []
            total_rows = 0
            used = {}
            for lname, rows in lines:
                eps = _label_rows(rows, name)
                if not eps:
                    continue
                base = lname or '磁力'
                used[base] = used.get(base, 0) + 1
                if used[base] > 1:
                    base = '%s%d' % (base, used[base])
                play_from.append(base)
                play_url.append('#'.join('%s$%s' % (lab, u) for lab, u in eps))
                total_rows += len(eps)
            if not play_from:
                return {'list': []}
            v = {
                'vod_id': vid,
                'vod_name': name,
                'vod_pic': pic,
                'type_name': type_name if type_name != '影视' else ((genres[0] if genres else '影视')),
                'vod_year': year,
                'vod_area': area,
                'vod_actor': actor,
                'vod_director': director,
                'vod_remarks': '磁力%d' % total_rows,
                'vod_content': content,
                'vod_play_from': '$$$'.join(play_from),
                'vod_play_url': '$$$'.join(play_url),
            }
            return {'list': [v]}
        except Exception:
            return {'list': []}

    def playerContent(self, flag, id, vipFlags=None):
        try:
            pid = str(id or '').strip()
            # 壳端 Thunder 预处理后的本地种子地址：magnet:///.../cache/thunder/<hash>/<btih>.torrent?name=...&index=N
            # 原样透传（parse=0）；不能当普通 magnet 去补 tr，更不能返回裸 magnet:?xt=
            # （壳端 B2.c.e→G3.f.c 对 magnet: 取 Uri.getPath() 为 null → NPE）
            if pid.startswith('magnet:///'):
                return {'parse': 0, 'url': pid, 'header': json.dumps({'User-Agent': UA})}
            if '$' in pid:
                tail = pid.rsplit('$', 1)[-1].strip()
                if tail.startswith('magnet:///'):
                    return {'parse': 0, 'url': tail, 'header': json.dumps({'User-Agent': UA})}
            url = _tdown_url(pid)
            if not url:
                return {}
            info = _tdown_parse(url)
            path, name, idx = _local_torrent(info.get('btih', ''), info.get('dlt', ''), url)
            if not path:
                return {}
            # ① 首选：种子自带 web-seed（url-list）HTTP 直链，播放器直接 Range 拉流出画
            try:
                with open(path, 'rb') as _df:
                    _tdata = _df.read()
                _surls = _tor_seed_urls(_tdata)
            except Exception:
                _surls = []
            if _surls:
                _pick = _ws_pick(info.get('btih', ''), _surls)
                if _pick:
                    _tnm, _tix, _tsz = _torrent_pick(_tdata)
                    _pu = _wm_wrap(info.get('btih', ''), _pick, _tsz)
                    return {'parse': 0, 'url': _pu or _pick, 'header': json.dumps({'User-Agent': UA})}
            # ② 兜底：壳端本地种子（迅雷引擎 addTorrentTask）
            p = path.replace('\\', '/')
            if not p.startswith('/'):
                p = '/' + p
            q = 'magnet://' + p + '?name=' + urllib.parse.quote(name, safe='') + '&index=' + str(idx)
            return {'parse': 0, 'url': q, 'header': json.dumps({'User-Agent': UA})}
        except Exception:
            return {}
