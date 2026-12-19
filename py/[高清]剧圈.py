# -*- coding: utf-8 -*-
# jqqzx.one（极速影视 / 剧圈圈）py 源 v1

# 站点: https://www.jqqzx.one  多镜像站群，桌面 UA 全 404，必须使用手机 UA

# CMS: AppleCMS + module 模板 / 路由 rewrite

# 结构:

#   分类   /vodshow/id/{tid}/page/{pg}.html  (每页40条)

#          ⚠ 旧格式 /type/{tid}-{pg}.html 为假分页（仅 title 变页号，列表内容恒为第1页）

#   详情   /vod/{vid}.html

#   播放   /play/{vid}-{sid}-{nid}.html  (播放页 player_aaaa JSON 内含 448 位加密串)

#   搜索   /vodsearch.html?wd=xx 触发 maccms 验证码 -> 兜底 /index.php/ajax/suggest?wd=&mid=1

# 播放解密:

#   1) POST https://www.jqqzx.one/jx/api.php  {vid: 加密串} -> {code:200, data:{url: 二级加密}}

#   2) sign(): Base64解码 -> md5('test')逐字节异或 -> Base64解码

#      -> split('/') 跳前2段拼接 -> Base64解码 -> 两字母表字符映射 -> 真实 m3u8/mp4 签名直链

import re, json

# ---- 兼容 Py2/Py3 ----

try:

    from urllib import quote

    from urllib2 import Request, urlopen, HTTPError

except ImportError:

    from urllib.parse import quote

    from urllib.request import Request, urlopen

    from urllib.error import HTTPError

try:

    import hashlib as _hashlib

except Exception:

    _hashlib = None

try:

    import base64 as _b64

except Exception:

    _b64 = None

# ---- 兼容 OK影视 引擎基类；粘贴/独立加载无 base 包时回退空基类 ----

try:

    from base.spider import Spider as _EngineSpider

except Exception:

    class _EngineSpider(object):

        _instance = None

        def __new__(cls, *args, **kwargs):

            if cls._instance:

                return cls._instance

            cls._instance = super(_EngineSpider, cls).__new__(cls)

            return cls._instance

        def __init__(self):

            self.extend = ''

        def init(self, extend=""):

            pass

        def fetch(self, url, *a, **k):

            return _http(url)

        def log(self, msg):

            print(msg)


SITE = {

    'name': 'jqqzx.one',

    'hosts': ["jqqzx.one", "www.jqqzx.one", "jqqzx.com", "www.jqqzx.com"],

    'base': 'https://www.jqqzx.one',

    'cms': 'applemac',

    'template': 'module',

    'route': 'rewrite',

    'home_path': '/',

    'list_path': '/vodshow/id/{tid}/page/{pg}.html',

    'detail_path': '/vod/{vid}.html',

    'play_path': '/play/{vid}-{sid}-{nid}.html',

    'search_path': '/vodsearch.html',

    'search_key': 'wd',

    'api_path': '/jx/api.php',

    'class': [

        ["dianying", "电影"],

        ["juji", "电视剧"],

        ["dongman", "动漫"],

        ["zongyi", "综艺"],

        ["duanju", "短剧"],

    ],

    # 列表项：<a href=/vod/{id}.html title=片名 class="module-poster-item module-item">，块内 data-original 封面、module-item-note 备注

    'vod_re': [

        r"<a[^>]*href=\"(/vod/(\d+)\.html)\"[^>]*title=\"([^\"]*)\"[^>]*class=\"[^\"]*module-poster-item[^\"]*\"[^>]*>(.*?)</a>",

        r"<a[^>]*class=\"[^\"]*module-poster-item[^\"]*\"[^>]*href=\"(/vod/(\d+)\.html)\"[^>]*title=\"([^\"]*)\"[^>]*>(.*?)</a>",

    ],

}

UA = 'Mozilla/5.0 (iPhone; CPU iPhone OS 16_6 like Mac OS X) AppleWebKit/605.1.15 (KHTML, like Gecko) Version/16.6 Mobile/15E148 Safari/604.1'


# ---------- 基础工具 ----------

def _decode(data, content_type=''):

    enc = content_type or ''

    cs = 'utf-8'

    if 'charset=' in enc:

        cs = enc.split('charset=')[-1].split(';')[0].strip()

    try:

        return data.decode(cs, 'ignore')

    except Exception:

        return data.decode('utf-8', 'ignore')


def _http(url, referer=None, timeout=10, retries=3, method='GET', data=None):

    """带手机 UA 的抓取；jqqzx 桌面 UA 全 404，必须手机 UA"""

    for _ in range(retries):

        h = {'User-Agent': UA, 'Accept-Language': 'zh-CN,zh;q=0.9',

             'Accept': 'text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8'}

        if referer:

            h['Referer'] = referer

        try:

            req = Request(url, headers=h, data=data)

            if method.upper() == 'POST':

                req.get_method = lambda: 'POST'

            r = urlopen(req, timeout=timeout)

            return _decode(r.read(), r.headers.get('content-type', '')), r.getcode()

        except HTTPError as e:

            try:

                return _decode(e.read()), e.code

            except Exception:

                return '', e.code

        except Exception:

            continue

    return '', 0


def _post_json(url, fields, referer=None, timeout=12):

    body = '&'.join('%s=%s' % (quote(str(k)), quote(str(v))) for k, v in fields.items())

    html, code = _http(url, referer=referer, timeout=timeout, method='POST', data=body.encode('utf-8'))

    # 2026-12-05 修复：站端 jx/api.php 在 PHP8 下会往响应前面吐 <br><b>Deprecated</b>
    # 警告（str_split(null)/md5(null) 等），json.loads 从串头解析必失败 → jr=None →
    # 整条线路判定「解密失败」交壳，实际 JSON 本体是好的。剥掉第一个 { 之前的 HTML 警告。
    txt = html or ''
    i = txt.find('{')
    if i > 0:
        txt = txt[i:]

    try:

        return json.loads(txt), code

    except Exception:

        return None, code


def _url(base, path):

    if not path:

        return ''

    if path.startswith('http'):

        return path

    if path.startswith('//'):

        return 'http:' + path

    return base.rstrip('/') + ('' if path.startswith('/') else '/') + path


def _hdec(s):

    if not s:

        return s

    try:

        from html import unescape as _u

        return _u(s)

    except Exception:

        try:

            import HTMLParser

            return HTMLParser.HTMLParser().unescape(s)

        except Exception:

            return s


def _clean(s):

    if not s:

        return ''

    s = re.sub(r'<[^>]+>', '', s)

    s = s.replace('\xa0', ' ').strip()

    return _hdec(s).strip()


def _is_direct(u):

    return bool(re.search(r'\.(m3u8|mp4|flv|ts|m4s)(?=\?|#|$|%|\s|[">\'])', u, re.I))


def _expand_master(u, referer=None):

    """2026-12-05：master m3u8（只有 #EXT-X-STREAM-INF、0 分片）展开为子流直链。

    YZ备用/RY备用 下发的 index.m3u8 仅 96B，是带宽自适应母清单：
        #EXTM3U
        #EXT-X-STREAM-INF:...,RESOLUTION=1920x804
        2200k/hls/mixed.m3u8
    TVBox 部分内核不递归母清单 → 显示「加载失败」。这里取最高带宽子流直接返回。
    非 master（本身有 #EXTINF 分片）或拉取失败时原样返回，绝不误伤。
    """
    try:
        if not str(u).lower().split('?')[0].endswith('.m3u8'):
            return u
        h, _ = _http(u, referer=referer, timeout=8, retries=2)
        if not h or '#EXT-X-STREAM-INF' not in h:
            return u                      # 普通媒体清单/非 m3u8 → 原样
        if re.search(r'#EXTINF\s*:', h):
            return u                      # 母清单不该有 EXTINF；有则是混合清单，别动
        lines = [x.strip() for x in h.splitlines()
                 if x.strip() and not x.startswith('#')]
        if not lines:
            return u
        # 母清单通常只有一条子流；多条时取 #EXT-X-STREAM-INF 里 BANDWIDTH 最大的对应项
        infos = re.findall(r'#EXT-X-STREAM-INF[^\n]*BANDWIDTH\s*=\s*(\d+)', h)
        idx = 0
        if len(lines) > 1 and infos:
            try:
                idx = max(range(min(len(infos), len(lines))), key=lambda k: int(infos[k]))
            except Exception:
                idx = 0
        best = lines[idx]
        # 相对路径补全
        if best.startswith('//'):
            best = 'https:' + best
        elif not best.startswith('http'):
            base = u.split('?')[0].rsplit('/', 1)[0] + '/'
            best = base + best
        return best
    except Exception:
        return u


# ---------- 播放地址二次解密（复刻 /jx/player.php 内 sign()） ----------

def _b64d(s):

    """标准 Base64 解码为 utf-8 字符串"""

    if not s:

        return ''

    try:

        return _b64.b64decode(s).decode('utf-8', 'ignore')

    except Exception:

        return ''


def _sign(url):

    """对 api.php 返回的二级加密串解密，得到真实 m3u8/mp4 直链"""

    if not url or not _hashlib or not _b64:

        return url

    try:

        # 1) Base64 解码 -> 与 md5('test') 逐字节异或 -> Base64 解码

        d = _b64d(url)

        key = _hashlib.md5(b'test').hexdigest()

        code = ''.join(chr(ord(d[i]) ^ ord(key[i % len(key)])) for i in range(len(d)))

        s = _b64d(code)

        parts = s.split('/')

        if len(parts) < 3:

            return url

        # 2) 跳前两段，其余拼接后 Base64 解码

        joined = ''.join(parts[i] + ('/' if i + 1 != len(parts) else '') for i in range(2, len(parts)))

        str3 = _b64d(joined)

        # 3) 两字母表字符映射

        arr_a = json.loads(_b64d(parts[1]))

        arr_b = json.loads(_b64d(parts[0]))

        out = []

        for ch in str3:

            if ch.isalpha() and ch in arr_b:

                out.append(arr_b[arr_a.index(ch)])

            else:

                out.append(ch)

        real = ''.join(out)

        if real.startswith('http'):

            return real

        return url

    except Exception:

        return url


# ---------- 列表解析 ----------

def _vod_list(html):

    out, seen = [], set()

    for pat in SITE['vod_re']:

        if not pat:

            continue

        try:

            ms = re.finditer(pat, html, re.S)

        except re.error:

            continue

        any_hit = False

        for m in ms:

            try:

                href, vid, title, inner = m.groups()

            except Exception:

                continue

            if not href or not title:

                continue

            any_hit = True

            if vid in seen:

                continue

            seen.add(vid)

            pm = re.search(r'(?:data-original|src)="([^"]+)"', inner)

            pic = pm.group(1) if pm else ''

            rm = re.search(r'module-item-note[^>]*>\s*([^<]*?)\s*<', inner)

            remarks = _clean(rm.group(1)) if rm else ''

            out.append({

                'vod_id': vid,

                'vod_name': _hdec(title.strip()),

                'vod_pic': _url(SITE['base'], pic) if pic else '',

                'type_name': '',

                'vod_remarks': remarks,

            })

        if any_hit:

            break

    return out


def home():

    html, _ = _http(SITE['base'] + SITE['home_path'])

    return _vod_list(html)


def _last_page(html, tid):
    """从分类页底部分页链接取真实末页(筛选后页数差异大: 76 vs 1254)"""
    try:
        nums = [int(x) for x in re.findall(r'/vodshow/[^"\']*?/page/(\d+)\.html', html)
                if str(x).isdigit()]
    except Exception:
        nums = []
    return max(nums) if nums else 1


def list_page_full(tid, page=1, extend=None):
    """返回 (列表, 总页数); 总页数优先取页面末页链接, 取不到回退当前页"""
    url = _list_url(tid, page, extend)

    html, _ = _http(url)

    vlist = _vod_list(html)

    pc = _last_page(html, tid) if html else page

    if pc < page:
        pc = page

    return vlist, pc


def list_page(tid, page=1, extend=None):

    return list_page_full(tid, page, extend)[0]


# ---------- 详情解析 ----------

def _field(html, name):

    m = re.search(r'module-info-item-title">\s*%s：\s*</span>\s*<div class="module-info-item-content">\s*(.*?)\s*</div>' % name, html, re.S)

    if m:

        return _clean(m.group(1)).rstrip('/')

    return ''


# ---------- 线路改名 + 固定排序 (2026-12-05 实测, 详见指南 #137) ----------
# 用户需求: 线路按「真实域名官方线路 > 分辨率高 > 缓冲比值低」优先排序,
# 线路名改成真实域名(采集站主域)。数据来自 2026-12-05 对 vid=40《我的山与海》
# 七条线路的实测(分辨率=SPS 实测宽度, 缓冲比=前3片下载耗时/EXTINF 时长, <1 流畅)。
# 排序键: (官方域名, 分辨率档, -缓冲比, 原序)。静态权重，详情页零延迟。
# 键 = 页面 tab 名(线路原始名); 值 = (展示域名, 官方域名?, 分辨率宽度, 缓冲比越低越好)
# 展示名 2026-12-14 由真实域名改为中文采集站名（#94：域名会轮换、站名不会）。
# 域名映射见 #137 实测：cmecloud=移动云(官方)、lfthirtytwo/lzcdn=量子、
# ryplay=如意、feifei=非凡、yzzy=优质、baofeng=暴风、jqqzx=本站交壳。
# playerContent 靠播放页 URL(id) 寻址、flag 仅作缓存键，改名不影响取流。
_JQ_LINE_WEIGHT = {
    'YD蓝光': ('移动云', 1, 1920, 0.90),            # 移动云官方 CDN, mp4 直链 206 可播
    'AC蓝光': ('剧圈本站', 0, 0, 9.0),              # 站端 PHP 故障, 只能交壳(#136) -> 沉底
    'BF备用': ('暴风资源', 0, 1920, 0.984),
    'FF备用': ('非凡资源', 0, 1920, 0.258),
    'YZ备用': ('优质资源', 0, 1920, 0.492),
    'RY备用': ('如意资源', 0, 2576, 0.431),
    'LZ备用': ('量子资源', 0, 2576, 0.067),
}


def _reorder_lines(vod):
    """把线路名改成真实域名并按静态实测权重排序; 任何异常保持原样"""
    try:
        from_s = str(vod.get('vod_play_from') or '').split('$$$')
        from_u = str(vod.get('vod_play_url') or '').split('$$$')
        if len(from_s) != len(from_u) or len(from_s) < 2:
            return vod
        pairs = []
        for i, name in enumerate(from_s):
            w = _JQ_LINE_WEIGHT.get(name)
            if w:
                disp, official, width, ratio = w
                pairs.append((-int(official), -int(width), float(ratio), i, disp, from_u[i]))
            else:
                # 未知线路(站点新增 tab): 真实域名拿不到就保留原名, 排在有权重线路之后
                pairs.append((0, 0, 9.0, i, name, from_u[i]))
        pairs.sort(key=lambda x: (x[0], x[1], x[2], x[3]))
        vod['vod_play_from'] = '$$$'.join(p[4] for p in pairs)
        vod['vod_play_url'] = '$$$'.join(p[5] for p in pairs)
    except Exception:
        pass
    return vod


def detail(vid):

    url = _url(SITE['base'], SITE['detail_path'].format(vid=vid))

    html, _ = _http(url)

    if not html:

        return None

    m = re.search(r'<h1[^>]*>\s*([^<]*?)\s*</h1>', html)

    title = _clean(m.group(1)) if m else vid

    pm = re.search(r'module-info-poster[^>]*>\s*<div[^>]*>\s*<div[^>]*>\s*<img[^>]*(?:data-original|src)="([^"]+)"', html)

    if not pm:

        pm = re.search(r'<img[^>]*class="[^"]*module-item-pic[^"]*"[^>]*(?:data-original|src)="([^"]+)"', html)

    pic = pm.group(1) if pm else ''

    dm = re.search(r'module-info-introduction[^>]*>\s*<p[^>]*>(.*?)</p>', html, re.S)

    desc = _clean(dm.group(1)) if dm else ''

    vod = {

        'vod_id': vid,

        'vod_name': title or vid,

        'vod_pic': _url(SITE['base'], pic) if pic else '',

        'type_name': _field(html, '类型'),

        'vod_actor': _field(html, '主演'),

        'vod_director': _field(html, '导演'),

        'vod_area': _field(html, '地区'),

        'vod_lang': _field(html, '语言'),

        'vod_year': _field(html, '年份'),

        'vod_remarks': _field(html, '更新') or _field(html, '集数'),

        'vod_content': desc,

    }

    # 线路名（tab 顺序）与播放列表块一一对应

    tabs = re.findall(r'data-dropdown-value="([^"]+)"', html)

    blocks = re.split(r'<div class="module-play-list">', html)[1:]

    play_from, play_url = [], []

    for i, b in enumerate(blocks):

        eps = re.findall(r'href="/play/(\d+-\d+-\d+\.html)"[^>]*>\s*<span>([^<]*?)</span>', b)

        if not eps:

            continue

        eps_urls = []

        for e in eps:

            name = _clean(e[1]) or ('第%d集' % (len(eps_urls) + 1))

            eps_urls.append((name, _url(SITE['base'], '/play/' + e[0])))

        fname = tabs[i] if i < len(tabs) and tabs[i] else '线路%d' % (len(play_from) + 1)

        play_from.append(fname)

        play_url.append('#'.join('%s$%s' % (e[0], e[1]) for e in eps_urls))

    vod['vod_play_from'] = '$$$'.join(play_from)

    vod['vod_play_url'] = '$$$'.join(play_url)

    # 2026-12-05: 线路改名真实域名 + 按实测(官方>分辨率>缓冲比)固定排序
    return _reorder_lines(vod)


# ---------- 播放解析 ----------

def _extract_player_json(html):

    """平衡括号提取 player_aaaa JSON 文本"""

    start = html.find('player_aaaa')

    if start < 0:

        return None

    jstart = html.find('{', start)

    if jstart < 0:

        return None

    depth = 0

    i = jstart

    while i < len(html):

        c = html[i]

        if c == '{':

            depth += 1

        elif c == '}':

            depth -= 1

            if depth == 0:

                break

        i += 1

    raw = html[jstart:i + 1]

    try:

        return json.loads(raw)

    except Exception:

        return None


def play(url):

    html, _ = _http(url, referer=SITE['base'])

    if not html:

        return {'parse': 1, 'url': url}

    j = _extract_player_json(html)

    if j:

        enc = j.get('url', '') or ''

        enc = enc.replace('\\/', '/')

        if enc:

            # 调解析接口拿二级加密串
            # 2026-12-05 修复：站端 api.php 随机返回「残缺」响应（enc2 长度 240 左右、
            # 解密后密文段空），约 40% 概率；完整响应长度 648+，可正常解出 http。
            # 实测 YZ/RY 单次成功率仅 ~60%，重试 3 次 ~94%、5 次 ~99%（单次 0.28s，
            # 最坏多 0.56s 可接受）。AC 线路则永远残缺（站端 PHP8 str_split(null) bug），
            # 重试无意义，靠 from 判断只试 1 次。
            api = _url(SITE['base'], SITE['api_path'])
            real = ''
            from_key = str(j.get('from', '') or '')
            _tries = 1 if from_key.lower() == 'ace' else 5
            for _t in range(_tries):
                jr, _ = _post_json(api, {'vid': enc}, referer=url)
                if jr and isinstance(jr, dict) and jr.get('code') == 200:
                    enc2 = (jr.get('data') or {}).get('url', '')
                    if enc2:
                        real = _sign(enc2)
                        if str(real or '').startswith('http'):
                            break

            if not str(real or '').startswith('http'):
                # 所有重试都拿不到 http → 回退到播放页 URL 交壳 WebView 解析（parse=1）
                return {'parse': 1, 'url': url}

            # real 已是 http（上面的重试循环保证）
            if _is_direct(real):

                # 2026-12-05：master m3u8 展开（YZ/RY 下发 96B 母清单，壳不递归→加载失败）
                return {'parse': 0, 'url': _expand_master(real, referer=url)}

            # 非直链则嗅探 m3u8/mp4，失败兜底 WebView

            h2, _ = _http(real, referer=url, timeout=8, retries=2)

            for pat in [r'(https?://[^"\'\s]+\.m3u8[^"\'\s]*)', r'(https?://[^"\'\s]+\.(?:mp4|flv|ts)[^"\'\s]*)']:

                mm = re.search(pat, h2)

                if mm:

                    return {'parse': 0, 'url': _expand_master(mm.group(1), referer=url)}

            # real 是有效 http 播放页时交壳解析；否则也回退到本页
            return {'parse': 1, 'url': real if str(real).startswith('http') else url}

    # 兜底：播放页内任意直链

    m3 = re.search(r'(https?://[^"\'\s]+\.m3u8[^"\'\s]*)', html)

    if m3:

        return {'parse': 0, 'url': _expand_master(m3.group(1), referer=url)}

    m4 = re.search(r'(https?://[^"\'\s]+\.(?:mp4|flv)[^"\'\s]*)', html)

    if m4:

        return {'parse': 0, 'url': m4.group(1)}

    return {'parse': 1, 'url': url}


# ---------- 搜索 ----------

def _search_suggest(wd):

    """maccms 联想接口兜底（搜索页被验证码保护）"""

    url = _url(SITE['base'], '/index.php/ajax/suggest') + '?wd=' + quote(wd) + '&mid=1'

    html, _ = _http(url)

    if not html:

        return []

    try:

        j = json.loads(html)

    except Exception:

        return []

    if not isinstance(j, dict) or j.get('code') != 1:

        return []

    out = []

    for it in j.get('list') or []:

        out.append({

            'vod_id': str(it.get('id', '')),

            'vod_name': it.get('name', ''),

            'vod_pic': it.get('pic', ''),

            'type_name': '',

            'vod_remarks': '',

        })

    return out


def search(key):

    wd = quote(key)

    url = _url(SITE['base'], SITE['search_path']) + '?' + SITE['search_key'] + '=' + wd

    html, _ = _http(url)

    if html and '系统安全验证' not in html:

        lst = _vod_list(html)

        if lst:

            return lst

    # 验证码或空结果 -> 联想接口兜底

    return _search_suggest(key)


# ============ OK影视 / TVBox 顶层标准接口 ============

def _class_list():

    return [{'type_id': tid, 'type_name': name} for tid, name in SITE['class']]


# ---------- 分类筛选 (2026-12-05 实测) ----------
# 站点分类页自带 module-class-item 筛选面板, 三～五组:
#   class(剧情/类型) / area(地区) / lang(语言, 仅综艺) / year(年份) / by(排序)
# URL 形态实测: /vodshow/{组}/{值}/.../id/{tid}/page/{pg}.html
#   多组可任意顺序叠加(美国+喜剧+score 实测生效); by 值是短码 time/hits/score;
#   年份段 year/{y} 放 id 前或后等价; 全部 = 省略该段。
# 各分类组的候选值不同(动漫地区仅3项/短剧无地区年份/综艺多语言), 故按 tid 列静态表。
_JQ_FILTERS = {
    'dianying': [
        ('class', '剧情', [('全部', ''), ('Netflix', 'Netflix'), ('喜剧', '喜剧'), ('爱情', '爱情'), ('恐怖', '恐怖'), ('动作', '动作'), ('科幻', '科幻'), ('剧情', '剧情'), ('战争', '战争'), ('犯罪', '犯罪'), ('动画', '动画'), ('奇幻', '奇幻'), ('武侠', '武侠'), ('冒险', '冒险'), ('枪战', '枪战'), ('悬疑', '悬疑'), ('惊悚', '惊悚'), ('古装', '古装'), ('历史', '历史'), ('家庭', '家庭'), ('同性', '同性'), ('运动', '运动'), ('儿童', '儿童'), ('经典', '经典'), ('青春', '青春'), ('文艺', '文艺'), ('微电影', '微电影'), ('纪录片', '纪录片'), ('网络电影', '网络电影')]),
        ('area', '地区', [('全部', ''), ('大陆', '大陆'), ('美国', '美国'), ('韩国', '韩国'), ('日本', '日本'), ('泰国', '泰国'), ('香港', '香港'), ('台湾', '台湾'), ('新加坡', '新加坡'), ('马来西亚', '马来西亚'), ('印度', '印度'), ('英国', '英国'), ('法国', '法国'), ('德国', '德国'), ('加拿大', '加拿大'), ('西班牙', '西班牙'), ('俄罗斯', '俄罗斯'), ('其它', '其它')]),
        ('year', '年份', [('全部', '')] + [(str(y), str(y)) for y in range(2026, 1979, -1)]),
        ('by', '排序', [('默认', ''), ('时间排序', 'time'), ('人气排序', 'hits'), ('评分排序', 'score')]),
    ],
    'juji': [
        ('class', '剧情', [('全部', ''), ('Netflix', 'Netflix'), ('爱情', '爱情'), ('言情', '言情'), ('都市', '都市'), ('家庭', '家庭'), ('战争', '战争'), ('喜剧', '喜剧'), ('古装', '古装'), ('武侠', '武侠'), ('偶像', '偶像'), ('历史', '历史'), ('悬疑', '悬疑'), ('科幻', '科幻'), ('冒险', '冒险'), ('惊悚', '惊悚'), ('犯罪', '犯罪'), ('运动', '运动'), ('恐怖', '恐怖'), ('剧情', '剧情'), ('奇幻', '奇幻'), ('纪录片', '纪录片'), ('灾难', '灾难'), ('动作', '动作')]),
        ('area', '地区', [('全部', ''), ('大陆', '大陆'), ('美国', '美国'), ('韩国', '韩国'), ('日本', '日本'), ('泰国', '泰国'), ('香港', '香港'), ('台湾', '台湾'), ('新加坡', '新加坡'), ('马来西亚', '马来西亚'), ('印度', '印度'), ('英国', '英国'), ('法国', '法国'), ('德国', '德国'), ('加拿大', '加拿大'), ('西班牙', '西班牙'), ('俄罗斯', '俄罗斯'), ('其它', '其它')]),
        ('year', '年份', [('全部', '')] + [(str(y), str(y)) for y in range(2026, 1979, -1)]),
        ('by', '排序', [('默认', ''), ('时间排序', 'time'), ('人气排序', 'hits'), ('评分排序', 'score')]),
    ],
    'dongman': [
        ('class', '剧情', [('全部', ''), ('Netflix', 'Netflix'), ('奇幻', '奇幻'), ('动作', '动作'), ('科幻', '科幻'), ('喜剧', '喜剧'), ('冒险', '冒险'), ('后宫', '后宫'), ('爱情', '爱情'), ('悬疑', '悬疑'), ('机战', '机战'), ('战争', '战争'), ('其他', '其他')]),
        ('area', '地区', [('全部', ''), ('大陆', '大陆'), ('日本', '日本'), ('美国', '美国')]),
        ('year', '年份', [('全部', '')] + [(str(y), str(y)) for y in range(2026, 1979, -1)]),
        ('by', '排序', [('默认', ''), ('时间排序', 'time'), ('人气排序', 'hits'), ('评分排序', 'score')]),
    ],
    'zongyi': [
        ('class', '剧情', [('全部', ''), ('Netflix', 'Netflix'), ('纪录片', '纪录片'), ('真人秀', '真人秀'), ('音乐', '音乐'), ('喜剧', '喜剧'), ('脱口秀', '脱口秀'), ('文化', '文化'), ('美食', '美食')]),
        ('area', '地区', [('全部', ''), ('大陆', '大陆'), ('美国', '美国'), ('韩国', '韩国'), ('日本', '日本'), ('香港', '香港'), ('台湾', '台湾'), ('印度', '印度'), ('英国', '英国'), ('法国', '法国'), ('德国', '德国'), ('加拿大', '加拿大'), ('西班牙', '西班牙'), ('俄罗斯', '俄罗斯'), ('其它', '其它')]),
        ('lang', '语言', [('全部', ''), ('国语', '国语'), ('英语', '英语'), ('粤语', '粤语'), ('闽南语', '闽南语'), ('韩语', '韩语'), ('日语', '日语'), ('其它', '其它')]),
        ('year', '年份', [('全部', ''), ('2026', '2026'), ('2025', '2025'), ('2024', '2024'), ('2023', '2023'), ('2022', '2022'), ('2021', '2021'), ('2020', '2020'), ('2019', '2019'), ('2018', '2018'), ('2017', '2017'), ('2016', '2016'), ('2015', '2015'), ('2014', '2014'), ('2013', '2013'), ('2012', '2012'), ('2011', '2011'), ('2010', '2010'), ('2009', '2009'), ('2008', '2008'), ('2007', '2007'), ('2006', '2006'), ('2005', '2005'), ('2004', '2004'), ('2003', '2003'), ('2002', '2002'), ('2001', '2001'), ('2000', '2000'), ('1990', '1990'), ('1980', '1980'), ('1970', '1970'), ('1960', '1960'), ('1950', '1950')]),
        ('by', '排序', [('默认', ''), ('时间排序', 'time'), ('人气排序', 'hits'), ('评分排序', 'score')]),
    ],
    'duanju': [
        ('class', '剧情', [('全部', ''), ('都市', '都市'), ('古装', '古装'), ('穿越', '穿越'), ('重生', '重生'), ('逆袭', '逆袭'), ('赘婿', '赘婿'), ('战神', '战神'), ('神医', '神医'), ('甜宠', '甜宠'), ('虐恋', '虐恋'), ('言情', '言情')]),
        ('by', '排序', [('默认', ''), ('时间排序', 'time'), ('人气排序', 'hits'), ('评分排序', 'score')]),
    ],
}


def _filters_for(tid):
    """把静态表转成壳要的 filters 结构: [{key, name, value:[{n, v}]}]"""
    return [{'key': k, 'name': name,
             'value': [{'n': n, 'v': v} for n, v in pairs]}
            for k, name, pairs in _JQ_FILTERS.get(str(tid), [])]


def _list_url(tid, page=1, extend=None):
    """按筛选项拼 /vodshow/{组}/{值}/.../id/{tid}/page/{pg}.html, 空值=全部省略"""
    segs = []
    ext = extend if isinstance(extend, dict) else {}
    for key in ('class', 'area', 'lang', 'year', 'by'):
        v = str(ext.get(key, '') or '').strip()
        if v:
            segs.append('%s/%s' % (key, quote(v)))
    if segs:
        path = '/vodshow/%s/id/%s/page/%s.html' % ('/'.join(segs), tid, page)
    else:
        path = SITE['list_path'].format(tid=tid, pg=page)
    return _url(SITE['base'], path)


def _pick_vid(raw):

    m = re.search(r'(\d+)', str(raw))

    return m.group(1) if m else str(raw)


try:
    from _playcache import PlayCache, SeqPrefetch
except Exception:
    PlayCache = SeqPrefetch = None



class Spider(_EngineSpider):

    def init(self, extend=""):
        # 播放结果缓存 + 集序链预取(秒切); _playcache 缺失时自动降级为原行为
        self._pc = PlayCache(ttl=300, maxsize=120) if PlayCache else None
        self._seq = SeqPrefetch(self._pc, max_inflight=2) if (SeqPrefetch and self._pc) else None

        pass

    def homeContent(self, filter=False):

        # filter=True 时给每个分类挂上筛选面板(静态表, 零请求)
        flt = {tid: _filters_for(tid) for tid, _n in SITE['class']} if filter else {}
        return {'class': _class_list(), 'filters': flt, 'list': home()}

    def homeVideoContent(self):

        return {'list': home()}

    def categoryContent(self, tid, pg, filter=False, extend=""):

        pg = int(pg) if str(pg).isdigit() else 1

        # 壳可能传 dict / JSON 字符串 / 空串, 统一成 dict(空=全部)
        ext = extend
        if isinstance(ext, str):
            try:
                ext = json.loads(ext) if ext.strip().startswith('{') else {}
            except Exception:
                ext = {}
        if not isinstance(ext, dict):
            ext = {}

        vlist, pc = list_page_full(tid, pg, ext)

        # 真实总页数(筛选后差异大), 便于壳显示正确页码; total 仍给估算值
        return {'page': pg, 'pagecount': pc, 'limit': 40, 'total': pc * 40, 'list': vlist}

    def detailContent(self, ids):

        raw = ids[0] if isinstance(ids, list) and ids else ids

        vid = _pick_vid(raw)

        vod = detail(vid)

        if self._seq is not None:
            for _ln, _uu in zip(str(vod.get("vod_play_from") or "").split("$$$"),
                              str(vod.get("vod_play_url") or "").split("$$$")):
                _chain = [x.split('$', 1)[1] if '$' in x else x for x in _uu.split('#') if x]
                if _chain:
                    self._seq.add_chain(_ln, _chain)
                    self._seq.schedule_next(self._resolve_play, _ln, _chain[0])
        return {'list': [vod]} if vod else {'list': []}

    def searchContent(self, key, quick=False, pg="1"):

        return {'list': search(key)}

    def playerContent(self, flag, id, vipFlags=None):
        _flag = str(flag or '')
        _rid = str(id or '')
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
                    self._seq.schedule_next(self._resolve_play, _flag, _rid)
                return _hit
        _res = self._resolve_play(flag, id, vipFlags)
        if self._pc is not None and isinstance(_res, dict) and _res.get('url') \
                and int(_res.get('parse', 0) or 0) == 0:
            self._pc.put(_pk, _res)
            if self._seq is not None:
                self._seq.schedule_next(self._resolve_play, _flag, _rid)
        return _res

    def _resolve_play(self, flag, id, vipFlags=None):

        s = str(id).strip()

        if s.startswith('http'):

            return play(s)

        nums = re.findall(r'\d+', s)

        if len(nums) >= 3:

            u = _url(SITE['base'], SITE['play_path'].format(vid=nums[0], sid=nums[1], nid=nums[2]))

            return play(u)

        if nums:

            u = _url(SITE['base'], SITE['detail_path'].format(vid=nums[0]))

            return {'parse': 1, 'url': u}

        return {'parse': 1, 'url': s}


# 老式 catvod 兼容入口

def homeContent(filter=False):

    return Spider().homeContent(filter)


def homeVideoContent():

    return Spider().homeVideoContent()


def categoryContent(tid, pg, filter=False, extend=""):

    return Spider().categoryContent(tid, pg, filter, extend)


def detailContent(ids):

    return Spider().detailContent(ids)


def searchContent(key, quick=False, pg="1"):

    return Spider().searchContent(key, quick, pg)


def playerContent(flag, id, vipFlags):

    return Spider().playerContent(flag, id, vipFlags)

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

# ============ 播放线路后处理 ============
# 2026-10-31 起接入 _playlines(动态探测+>5条裁剪); 2026-12-05 改为剧圈专用
# 固定排序(见 _reorder_lines / _JQ_LINE_WEIGHT): 线路名已改真实域名, _playlines
# 按名字判档位全 0 且会裁掉 1 条(bf), 与用户「按实测排序」冲突, 故停用其排序,
# 只保留 _safe_api 的返回值兜底(鉴权失效页/异常不让壳崩溃)。排序在 detail() 内完成。
def _playlines_hook():
    try:
        import _safe_api
        _safe_api.install(Spider)
    except Exception:
        pass


_playlines_hook()
