# -*- coding: utf-8 -*-
# ============================================================================
# [4K]网飞猫 —— 由「网飞猫」PC 网页版（服务端渲染）移植的 Python Spider
#
# 为什么走网页版：App（com.ncatC200000V260823.T090034）的 .capi 接口请求要签名、
# 响应要经 com.c.NativeUtil.m11 解密（原生库，无导出符号/无明文串，无法复刻）；
# 但官网 PC 版 www.ncat21/22/23.com 是纯服务端渲染，数据全在 HTML 里，
# 播放页更是直接内嵌 m3u8 直链，因此完全不需要逆接口。
#
# 站点结构（2026-11-27 实测）：
#   /                         首页，10 个板块，卡片 = div.module-item > a.v-item
#   /show/{tid}------{page}.html   分类列表，18 条/页，page 空 = 第 1 页
#   /detail/{vid}.html        详情，25 条线路(.source-item) + 25 组选集(.episode-list)
#   /play/{vid}-{sid}-{eid}.html   播放页，内嵌 src: "https://.../index.m3u8"
#   /search?k=xx&t={token}    搜索，token 是每次页面渲染随机生成的会话令牌
#   /label/new.html           今日更新   /ranking/index.html  排行榜
#
# 两道门禁：
#   1) cdndefend：首次请求回 HTTP 850，页面里给出 40 位十六进制串 C，
#      要求找最小 i 使 sha1(C+i) 的第 n1/n1+1 字节等于页面写死的两个常量，
#      然后把 cookie cdndefend_js_cookie=C+i 带上重放。纯 Python 约 0.06s。
#   2) 图片：相对路径 /vod1/... 挂在资源域名 https://vres.jzxjlj.com 上
#      （站点自身 /vod1/ 一律 403，不要拼主站域名）。
#
# 子筛选（2026-11-28 实测）：
#   分类 URL 是七段式 /show/{tid}-{类型}-{地区}-{语言}-{年份}-{排序}-{页码}.html，
#   空段要留占位，例：/show/1-剧情-中国大陆--2026-3-1.html。
#   段值不等于显示名——地区「大陆」URL 里是「中国大陆」、年份「10年代」是「2010_2019」、
#   排序是数字（1 综合 / 2 最新 / 3 最热 / 4 评分，默认 3），所以 FILTERS 存 (显示名, URL值)。
#   tid=6 短剧只有「类型 / 排序」两行；new / rank 没有筛选。
#
# 线路处理（2026-11-28）：
#   · 剔除 WJ / GS / JY / IK / XL / BD / SB / HN / DB 这批「牌子线」（含 -1/-2 分线）；
#   · 名称含 4K 的线路置顶（精确「4K」最前，其次 4Kxx，再次 超清x）；
#   · 「4K / 超清2」在 PC 网页端 src 恒为空（8 部剧实测 8/8），站点提示「请安装APP」，
#     App 走的是签名接口，网页端绕不过。脚本的做法：空 src 立刻换同集其它线路，并记进
#     _EMPTY_SID，同剧后续集数不再白抓它的播放页；只有全部线路都取不到直链才落 WebView 兜底。
# ============================================================================
import base64
import hashlib
import json
import re
import time
import urllib.parse

import requests

try:
    from base.spider import Spider as _BaseSpider
except Exception:
    class _BaseSpider(object):
        """独立运行兜底基类：脱离 TVBox/修狗TV 宿主时提供标准库实现，绝不依赖 base.spider。"""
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
            class _Resp(object):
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

        def getProxyUrl(self, *a, **k):
            return ''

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

# ---------------------------------------------------------------- 常量
KEY = 'wangfeimao'

HOSTS = [
    'https://www.ncat25.com',   # qist Ncat.py 现行主域
    'https://www.ncat23.com',
    'https://www.ncat22.com',
    'https://www.ncat21.com',
    'https://www.ncat1.app',
]
# 封面资源域：前两项为本地实测可用，后三项来自 qist Ncat.py / rdul.js，
# 由 pick_res_host() 心跳测速择优，站点切域时无需改代码。
RES_HOSTS = ['https://vres.jzxjlj.com', 'https://103.39.111.180:51050',
             'https://vres.cyscyy.com', 'https://vres.enbymae.com',
             'https://vres.zyxpedu.com']
_RDUL_URL = 'https://vf.esadj.com/vod_pc_static_ncat/js/rdul.js'
_RES_BEST = ''

UA = ('Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 '
      '(KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36')

# 分类（tid 即 /show/{tid} 前段）
CLASSES = [
    {'type_id': '1', 'type_name': '电影'},
    {'type_id': '2', 'type_name': '连续剧'},
    {'type_id': '3', 'type_name': '动漫'},
    {'type_id': '4', 'type_name': '综艺纪录'},
    {'type_id': '6', 'type_name': '短剧'},
    {'type_id': 'new', 'type_name': '今日更新'},
    {'type_id': 'rank', 'type_name': '排行榜'},
]

# 子筛选表：tid -> [(组名, [(显示名, URL段值), ...]), ...]
# 全部按 2026-11-28 分类页真实 <a href> 反解得出，不是猜的；站点改版后重抓一次即可。
FILTERS = {
    '1': [
        ('类型', [('全部', ''), ('剧情', '剧情'), ('喜剧', '喜剧'), ('动作', '动作'),
                  ('爱情', '爱情'), ('恐怖', '恐怖'), ('惊悚', '惊悚'), ('犯罪', '犯罪'),
                  ('科幻', '科幻'), ('悬疑', '悬疑'), ('奇幻', '奇幻'), ('冒险', '冒险'),
                  ('战争', '战争'), ('历史', '历史'), ('古装', '古装'), ('家庭', '家庭'),
                  ('传记', '传记'), ('武侠', '武侠'), ('歌舞', '歌舞'), ('短片', '短片'),
                  ('动画', '动画'), ('儿童', '儿童'), ('职场', '职场')]),
        ('地区', [('全部', ''), ('大陆', '中国大陆'), ('香港', '中国香港'), ('台湾', '中国台湾'),
                  ('美国', '美国'), ('日本', '日本'), ('韩国', '韩国'), ('英国', '英国'),
                  ('法国', '法国'), ('德国', '德国'), ('印度', '印度'), ('泰国', '泰国'),
                  ('丹麦', '丹麦'), ('瑞典', '瑞典'), ('巴西', '巴西'), ('加拿大', '加拿大'),
                  ('俄罗斯', '俄罗斯'), ('意大利', '意大利'), ('比利时', '比利时'),
                  ('爱尔兰', '爱尔兰'), ('西班牙', '西班牙'), ('澳大利亚', '澳大利亚'),
                  ('其他', '其他')]),
        ('语言', [('全部', ''), ('国语', '国语'), ('粤语', '粤语'), ('英语', '英语'),
                  ('日语', '日语'), ('韩语', '韩语'), ('法语', '法语'), ('其他', '其他')]),
        ('年份', [('全部', ''), ('2026', '2026'), ('2025', '2025'), ('2024', '2024'),
                  ('2023', '2023'), ('2022', '2022'), ('2021', '2021'), ('2020', '2020'),
                  ('10年代', '2010_2019'), ('00年代', '2000_2009'), ('90年代', '1990_1999'),
                  ('80年代', '1980_1989'), ('更早', '0_1979')]),
        ('排序', [('综合', '1'), ('最新', '2'), ('最热', '3'), ('评分', '4')]),
    ],
    '2': [
        ('类型', [('全部', ''), ('剧情', '剧情'), ('爱情', '爱情'), ('喜剧', '喜剧'),
                  ('犯罪', '犯罪'), ('悬疑', '悬疑'), ('古装', '古装'), ('动作', '动作'),
                  ('家庭', '家庭'), ('惊悚', '惊悚'), ('奇幻', '奇幻'), ('美剧', '美剧'),
                  ('科幻', '科幻'), ('历史', '历史'), ('战争', '战争'), ('韩剧', '韩剧'),
                  ('武侠', '武侠'), ('言情', '言情'), ('恐怖', '恐怖'), ('冒险', '冒险'),
                  ('都市', '都市'), ('职场', '职场')]),
        ('地区', [('全部', ''), ('大陆', '中国大陆'), ('香港', '中国香港'), ('韩国', '韩国'),
                  ('美国', '美国'), ('日本', '日本'), ('法国', '法国'), ('英国', '英国'),
                  ('德国', '德国'), ('台湾', '中国台湾'), ('泰国', '泰国'), ('印度', '印度'),
                  ('其他', '其他')]),
        ('语言', [('全部', ''), ('国语', '国语'), ('粤语', '粤语'), ('英语', '英语'),
                  ('日语', '日语'), ('韩语', '韩语'), ('法语', '法语'), ('其他', '其他')]),
        ('年份', [('全部', ''), ('2026', '2026'), ('2025', '2025'), ('2024', '2024'),
                  ('2023', '2023'), ('2022', '2022'), ('2021', '2021'), ('2020', '2020'),
                  ('10年代', '2010_2019'), ('00年代', '2000_2009'), ('90年代', '1990_1999'),
                  ('80年代', '1980_1989'), ('更早', '0_1979')]),
        ('排序', [('综合', '1'), ('最新', '2'), ('最热', '3'), ('评分', '4')]),
    ],
    '3': [
        ('类型', [('全部', ''), ('动态漫画', '动态漫画'), ('剧情', '剧情'), ('动画', '动画'),
                  ('喜剧', '喜剧'), ('冒险', '冒险'), ('动作', '动作'), ('奇幻', '奇幻'),
                  ('科幻', '科幻'), ('儿童', '儿童'), ('搞笑', '搞笑'), ('爱情', '爱情'),
                  ('家庭', '家庭'), ('短片', '短片'), ('热血', '热血'), ('益智', '益智'),
                  ('悬疑', '悬疑'), ('经典', '经典'), ('校园', '校园'), ('Anime', 'Anime'),
                  ('运动', '运动'), ('亲子', '亲子'), ('青春', '青春'), ('恋爱', '恋爱'),
                  ('武侠', '武侠'), ('惊悚', '惊悚')]),
        ('地区', [('全部', ''), ('日本', '日本'), ('大陆', '中国大陆'), ('台湾', '中国台湾'),
                  ('美国', '美国'), ('香港', '中国香港'), ('韩国', '韩国'), ('英国', '英国'),
                  ('法国', '法国'), ('德国', '德国'), ('印度', '印度'), ('泰国', '泰国'),
                  ('丹麦', '丹麦'), ('瑞典', '瑞典'), ('巴西', '巴西'), ('加拿大', '加拿大'),
                  ('俄罗斯', '俄罗斯'), ('意大利', '意大利'), ('比利时', '比利时'),
                  ('爱尔兰', '爱尔兰'), ('西班牙', '西班牙'), ('澳大利亚', '澳大利亚'),
                  ('其他', '其他')]),
        ('语言', [('全部', ''), ('国语', '国语'), ('粤语', '粤语'), ('英语', '英语'),
                  ('日语', '日语'), ('韩语', '韩语'), ('法语', '法语'), ('其他', '其他')]),
        ('年份', [('全部', ''), ('2026', '2026'), ('2025', '2025'), ('2024', '2024'),
                  ('2023', '2023'), ('2022', '2022'), ('2021', '2021'), ('2020', '2020'),
                  ('10年代', '2010_2019'), ('00年代', '2000_2009'), ('90年代', '1990_1999'),
                  ('80年代', '1980_1989'), ('更早', '0_1979')]),
        ('排序', [('综合', '1'), ('最新', '2'), ('最热', '3'), ('评分', '4')]),
    ],
    '4': [
        ('类型', [('全部', ''), ('纪录', '纪录'), ('真人秀', '真人秀'), ('记录', '记录'),
                  ('脱口秀', '脱口秀'), ('剧情', '剧情'), ('历史', '历史'), ('喜剧', '喜剧'),
                  ('传记', '传记'), ('相声', '相声'), ('节目', '节目'), ('歌舞', '歌舞'),
                  ('冒险', '冒险'), ('运动', '运动'), ('Season', 'Season'), ('犯罪', '犯罪'),
                  ('短片', '短片'), ('搞笑', '搞笑'), ('晚会', '晚会')]),
        ('地区', [('全部', ''), ('大陆', '中国大陆'), ('香港', '中国香港'), ('台湾', '中国台湾'),
                  ('美国', '美国'), ('日本', '日本'), ('韩国', '韩国'), ('其他', '其他')]),
        ('语言', [('全部', ''), ('国语', '国语'), ('粤语', '粤语'), ('英语', '英语'),
                  ('日语', '日语'), ('韩语', '韩语'), ('法语', '法语'), ('其他', '其他')]),
        ('年份', [('全部', ''), ('2026', '2026'), ('2025', '2025'), ('2024', '2024'),
                  ('2023', '2023'), ('2022', '2022'), ('2021', '2021'), ('2020', '2020'),
                  ('10年代', '2010_2019'), ('00年代', '2000_2009'), ('90年代', '1990_1999'),
                  ('80年代', '1980_1989'), ('更早', '0_1979')]),
        ('排序', [('综合', '1'), ('最新', '2'), ('最热', '3'), ('评分', '4')]),
    ],
    '6': [
        ('类型', [('全部', ''), ('王爷太子', '王爷太子'), ('霸道总裁', '霸道总裁'),
                  ('屌丝逆袭', '屌丝逆袭'), ('赘婿系列', '赘婿系列'), ('重生系列', '重生系列'),
                  ('穿越短剧', '穿越短剧'), ('美女总裁', '美女总裁'), ('娇妻系列', '娇妻系列'),
                  ('龙王系列', '龙王系列'), ('都市言情', '都市言情'), ('逆袭', '逆袭'),
                  ('甜宠', '甜宠'), ('虐恋', '虐恋'), ('穿越', '穿越'), ('重生', '重生'),
                  ('剧情', '剧情'), ('科幻', '科幻'), ('武侠', '武侠'), ('爱情', '爱情'),
                  ('动作', '动作'), ('战争', '战争'), ('冒险', '冒险'), ('其它', '其它')]),
        ('排序', [('综合', '1'), ('最新', '2'), ('最热', '3')]),
    ],
}

PAGE_SIZE = 18          # 站点每页实际条数
PAGECOUNT = 500         # 站点未给总页数，给一个足够大的上界
TIMEOUT = 12

_HOST = ''              # 当前可用主站
_CK = ''                # cdndefend cookie 原串（含 name=）
_TOKEN = ''             # 搜索令牌
_TOKEN_TS = 0.0         # 令牌时间戳（令牌按页面渲染随机，缓存 10 分钟即可）
_SESS = None

_HEAD = {
    'User-Agent': UA,
    'Accept': 'text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8',
    'Accept-Language': 'zh-CN,zh;q=0.9,en;q=0.8',
}


def _session():
    global _SESS
    if _SESS is None:
        _SESS = requests.Session()
        _SESS.headers.update(_HEAD)
    return _SESS


# ---------------------------------------------------------------- cdndefend
_RE_CHAL = re.compile(r"'([0-9A-Fa-f]{40})'")
_RE_THRESH = re.compile(r'===0x([0-9a-fA-F]+)&&s\[[^\]]*?\+0x1\]===0x([0-9a-fA-F]+)')


def solve_cdndefend(html):
    """从 850 挑战页解出 cdndefend_js_cookie。失败返回空串。"""
    m = _RE_CHAL.search(html or '')
    if not m:
        return ''
    chal = m.group(1)
    a, b = 0xB0, 0x0B
    mm = _RE_THRESH.search(html)
    if mm:
        try:
            a = int(mm.group(1), 16)
            b = int(mm.group(2), 16)
        except Exception:
            pass
    try:
        pos = int(chal[0], 16)
    except Exception:
        pos = 10
    for i in range(0, 3000000):
        d = hashlib.sha1((chal + str(i)).encode('utf-8')).digest()
        if len(d) > pos + 1 and d[pos] == a and d[pos + 1] == b:
            return 'cdndefend_js_cookie=%s%d' % (chal, i)
    return ''


# ---------------------------------------------------------------- HTTP
_LAST_TS = 0.0          # 上次请求时间（限流用：站点被刷快会降级成占位播放器）
_MIN_GAP = 1.0          # 两次请求最小间隔（秒）。站点被刷快会降级成占位播放器，必须放慢
_CACHE = {}             # path -> (ts, text)
_CACHE_MAX = 120        # 缓存条目上限


def _raw_get(url, referer=None, timeout=TIMEOUT):
    global _LAST_TS
    gap = time.time() - _LAST_TS
    if gap < _MIN_GAP:
        time.sleep(_MIN_GAP - gap)
    h = dict(_HEAD)
    if _CK:
        h['Cookie'] = _CK
    if referer:
        h['Referer'] = referer
    try:
        r = _session().get(url, headers=h, timeout=timeout, verify=False,
                           allow_redirects=True)
        _LAST_TS = time.time()
        return r
    except Exception:
        _LAST_TS = time.time()
        return None


def fetch(path, referer=None, timeout=TIMEOUT, cache=0):
    """带 cdndefend 过盾、镜像切换、限流与缓存的 GET，返回响应文本。"""
    global _HOST, _CK
    ck = (path, referer)
    if cache:
        ent = _CACHE.get(ck)
        if ent and (time.time() - ent[0]) < cache:
            return ent[1]
    hosts = ([_HOST] if _HOST else []) + [h for h in HOSTS if h != _HOST]
    for host in hosts:
        url = path if path.startswith('http') else host + path
        r = _raw_get(url, referer)
        if r is None:
            continue
        # 850 / 挑战页：解盾后重放一次
        if r.status_code == 850 or 'cdndefend' in (r.text[:600] if r.text else ''):
            c = solve_cdndefend(r.text)
            if c:
                _CK = c
                r = _raw_get(url, referer)
                if r is None or r.status_code != 200:
                    continue
            else:
                continue
        if r.status_code == 200 and r.text and len(r.text) > 500:
            _HOST = host
            if cache:
                if len(_CACHE) > _CACHE_MAX:
                    _CACHE.clear()
                _CACHE[ck] = (time.time(), r.text)
            return r.text
    return ''


def pick_res_host():
    """参考 qist Ncat.py：rdul.js 下发候选 + heartbeat 测速择优，失败回落本地可用域。"""
    global _RES_BEST
    if _RES_BEST:
        return _RES_BEST
    import concurrent.futures
    hosts = list(RES_HOSTS)
    # 本地保底域 0.4s 内直接命中，零首屏开销；仅当它失效时才走 rdul + 多域测速
    try:
        t0 = time.time()
        r = _session().get(hosts[0] + '/vod1/heartbeat.check', timeout=0.6)
        if r.status_code == 200 and time.time() - t0 < 0.4:
            _RES_BEST = hosts[0]
            return _RES_BEST
    except Exception:
        pass
    try:
        r = _session().get(_RDUL_URL, timeout=1.0)
        if r.status_code == 200:
            m = re.search(r'RDUL\s*=\s*\[(.*?)\]', r.text, re.S)
            if m:
                found = re.findall(r'"(https?://[^"]+)"', m.group(1))
                if found:
                    hosts = list(dict.fromkeys(found + hosts))
    except Exception:
        pass

    def _hb(h):
        t0 = time.time()
        try:
            r = _session().get(h + '/vod1/heartbeat.check', timeout=2.5)
            if r.status_code == 200:
                return (time.time() - t0, h)
        except Exception:
            pass
        return (1e9, '')

    with concurrent.futures.ThreadPoolExecutor(max_workers=6) as ex:
        ok = [x for x in ex.map(_hb, hosts[:8]) if x[1]]
    _RES_BEST = min(ok)[1] if ok else RES_HOSTS[0]
    return _RES_BEST


def pic_url(u):
    if not u:
        return ''
    if u.startswith('http'):
        return u
    if u.startswith('//'):
        return 'https:' + u
    if u.startswith('/'):
        return pick_res_host() + u
    return u


def abs_url(path):
    if path.startswith('http'):
        return path
    return (_HOST or HOSTS[0]) + path


# ---------------------------------------------------------------- 筛选工具
_GROUP_KEY = {'类型': 'class', '地区': 'area', '语言': 'lang', '年份': 'year', '排序': 'sort'}
# 壳可能把「全部」这类显示名原样回传（tvbox 壳的通病），这些值一律当「不筛」
_NO_FILTER = ('', '全部', '不限', '地区', '类型', '语言', '年份', '排序', 'all', 'ALL', 'null', 'None')
_DEFAULT_SORT = '3'     # 站点默认「最热」


def build_filters():
    """组装给壳的 filters：{tid: [{'key','name','value':[{'n','v'}]}]}。"""
    out = {}
    for tid, groups in FILTERS.items():
        arr = []
        for name, vals in groups:
            key = _GROUP_KEY.get(name)
            if not key:
                continue
            arr.append({
                'key': key,
                'name': name,
                'value': [{'n': n, 'v': v} for n, v in vals],
            })
        if arr:
            out[str(tid)] = arr
    return out


def norm_extend(tid, extend):
    """把壳回传的 extend（可能是显示名，也可能是 URL 值）翻成 4 个段值 + 排序。"""
    ext = extend if isinstance(extend, dict) else {}
    groups = dict(FILTERS.get(str(tid)) or [])
    out = {'class': '', 'area': '', 'lang': '', 'year': '', 'sort': ''}
    for name, key in _GROUP_KEY.items():
        v = ext.get(key)
        if not isinstance(v, str) or not v.strip():      # 有些壳用中文组名当 key
            v = ext.get(name)
        if not isinstance(v, str):
            continue
        v = v.strip()
        if v in _NO_FILTER:
            continue
        table = dict(groups.get(name) or [])
        out[key] = table.get(v, v)                       # 显示名 → URL 值；已是 URL 值就原样用
    if not out['sort']:
        out['sort'] = _DEFAULT_SORT
    return out


def cat_path(tid, page, flt):
    """七段式分类 URL；空段留占位。"""
    seg = [str(tid),
           urllib.parse.quote(flt.get('class', ''), safe=''),
           urllib.parse.quote(flt.get('area', ''), safe=''),
           urllib.parse.quote(flt.get('lang', ''), safe=''),
           urllib.parse.quote(flt.get('year', ''), safe=''),
           str(flt.get('sort') or _DEFAULT_SORT),
           str(page)]
    return '/show/%s.html' % '-'.join(seg)


# ---------------------------------------------------------------- 解析
_RE_ITEM = re.compile(r'<div class="module-item">')
_RE_VID = re.compile(r'href="/detail/(\d+)\.html"')
_WM_WORDS = ('可可影视', 'kekys', '𝕜', '.𝕔𝕠𝕞', 'ncat1.app', '网飞猫')


def _clean(s):
    s = re.sub(r'<[^>]+>', '', s or '')
    s = s.replace('&nbsp;', ' ').replace('&amp;', '&').replace('&quot;', '"')
    s = s.replace('&#39;', "'").replace('&lt;', '<').replace('&gt;', '>')
    return s.strip()


def _is_watermark(s):
    t = (s or '').strip()
    if not t:
        return True
    low = t.lower()
    for w in _WM_WORDS:
        if w in t or w in low:
            return True
    # 只有极少汉字且带大量非 ASCII 花体的，也当水印
    cjk = len(re.findall(r'[\u4e00-\u9fff]', t))
    return cjk == 0 and len(t) < 12 and '.' in t


def _title_of(seg):
    """卡片/详情里挑真标题：跳过 style 里 display:none 的，再挑含汉字最多的。"""
    cands = []
    for attrs, text in re.findall(r'<div class="v-item-title"([^>]*)>([^<]*)</div>', seg):
        if 'display: none' in attrs or 'display:none' in attrs:
            continue
        if _is_watermark(text):
            continue
        cands.append(_clean(text))
    if not cands:
        for text in re.findall(r'<div class="v-item-title"[^>]*>([^<]*)</div>', seg):
            if not _is_watermark(text):
                cands.append(_clean(text))
    if not cands:
        return ''
    cands.sort(key=lambda x: -len(re.findall(r'[\u4e00-\u9fff]', x)))
    return cands[0]


def _parse_search_items(html, limit=0):
    """搜索结果卡片：a.search-result-item（与首页/分类不是同一套 DOM）。"""
    out = []
    seen = set()
    pos = [m.start() for m in re.finditer(r'<a href="/detail/\d+\.html" class="search-result-item">', html)]
    for idx, start in enumerate(pos):
        end = pos[idx + 1] if idx + 1 < len(pos) else min(len(html), start + 6000)
        seg = html[start:end]
        m = _RE_VID.search(seg)
        if not m:
            continue
        vid = m.group(1)
        if vid in seen:
            continue
        tm = re.search(r'search-result-item-main"[^>]*>\s*<div class="title">([^<]*)</div>', seg)
        title = _clean(tm.group(1)) if tm else ''
        if not title:
            am = re.search(r'alt="([^"]+)"', seg)
            title = _clean(am.group(1)) if am else ''
        if not title:
            continue
        pics = [p for p in re.findall(r'data-original="([^"]+)"', seg) if '/vod' in p]
        remark = ''
        gm = re.search(r'class="tags">(.*?)</div>', seg, re.S)
        if gm:
            tags = [_clean(x) for x in re.findall(r'<span>([^<]*)</span>', gm.group(1))]
            remark = tags[0] if tags else ''
        seen.add(vid)
        out.append({
            'vod_id': vid,
            'vod_name': title,
            'vod_pic': pic_url(pics[0]) if pics else '',
            'vod_remarks': remark,
        })
        if limit and len(out) >= limit:
            break
    return out


def _parse_rank_items(html, limit=0):
    """排行榜：a.rank-row（第三套 DOM，无封面）。"""
    out = []
    seen = set()
    pos = [x.start() for x in re.finditer(r'<a href="/detail/\d+\.html" class="rank-row">', html)]
    for i, start in enumerate(pos):
        end = pos[i + 1] if i + 1 < len(pos) else min(len(html), start + 2000)
        seg = html[start:end]
        m = _RE_VID.search(seg)
        if not m:
            continue
        vid = m.group(1)
        if vid in seen:
            continue
        t = re.search(r'rank-row-title">([^<]*)</div>', seg)
        if not t:
            continue
        sub = re.search(r'rank-row-sub-title">([^<]*)</div>', seg)
        num = re.search(r'rank-row-num">([^<]*)</strong>', seg)
        seen.add(vid)
        remark = _clean(sub.group(1)) if sub else ''
        if num:
            remark = ('%s %s' % (_clean(num.group(1)), remark)).strip()
        out.append({
            'vod_id': vid,
            'vod_name': _clean(t.group(1)),
            'vod_pic': '',
            'vod_remarks': remark,
        })
        if limit and len(out) >= limit:
            break
    return out


def parse_items(html, limit=0):
    """首页/分类/搜索/排行榜通用卡片解析。"""
    if 'class="module-item"' not in html and 'search-result-item' in html:
        return _parse_search_items(html, limit)
    if 'class="module-item"' not in html and 'rank-row' in html:
        return _parse_rank_items(html, limit)
    out = []
    seen = set()
    pos = [m.start() for m in _RE_ITEM.finditer(html)]
    for idx, start in enumerate(pos):
        end = pos[idx + 1] if idx + 1 < len(pos) else min(len(html), start + 4000)
        seg = html[start:end]
        m = _RE_VID.search(seg)
        if not m:
            continue
        vid = m.group(1)
        if vid in seen:
            continue
        title = _title_of(seg)
        if not title:
            continue
        pics = [p for p in re.findall(r'data-original="([^"]+)"', seg) if '/vod' in p]
        if not pics:
            pics = re.findall(r'data-original="([^"]+)"', seg)
        remark = ''
        rm = re.search(r'v-item-bottom">\s*<span>\s*([^<]*)', seg)
        if rm:
            remark = _clean(rm.group(1))
        if not remark:
            rm = re.search(r'v-item-top-left">\s*<span>\s*([^<]*)', seg)
            if rm:
                remark = _clean(rm.group(1))
        seen.add(vid)
        out.append({
            'vod_id': vid,
            'vod_name': title,
            'vod_pic': pic_url(pics[-1]) if pics else '',
            'vod_remarks': remark,
        })
        if limit and len(out) >= limit:
            break
    return out


def _info_rows(html):
    rows = {}
    for side, main in re.findall(
            r'detail-info-row-side">([^<]*)</div>\s*<div class="detail-info-row-main">(.*?)</div>',
            html, re.S):
        key = _clean(side).rstrip(':：').strip()
        val = _clean(re.sub(r'\s+', ' ', main))
        if key:
            rows[key] = val
    return rows


def parse_detail(html, vid):
    # 标题只能在 detail-title 里取：整页扫描会被底部"相关推荐"卡片抢走
    t = ''
    m = re.search(r'<div class="detail-title">(.*?)</div>', html, re.S)
    if m:
        titles = [_clean(x) for x in re.findall(r'<strong>([^<]*)</strong>', m.group(1))]
        titles = [x for x in titles if x and not _is_watermark(x)]
        if titles:
            titles.sort(key=lambda x: -len(re.findall(r'[\u4e00-\u9fff]', x)))
            t = titles[0]
    if not t:
        m = re.search(r'<title>([^<|]*)', html)
        t = _clean(m.group(1)) if m else vid

    pic = ''
    m = re.search(r'detail-pic">(.*?)</div>', html, re.S)
    if m:
        ps = [p for p in re.findall(r'data-original="([^"]+)"', m.group(1)) if '/vod' in p]
        pic = pic_url(ps[0]) if ps else ''

    desc = ''
    m = re.search(r'detail-desc">(.*?)</div>', html, re.S)
    if m:
        pm = re.search(r'<p>(.*?)</p>', m.group(1), re.S)
        desc = _clean(pm.group(1) if pm else m.group(1))

    rows = _info_rows(html)
    area, year, kind = '', '', ''
    m = re.search(r'detail-tags[^>]*>(.*?)</div>', html, re.S)
    if m:
        tags = [_clean(x) for x in re.findall(r'>([^<]+)</a>', m.group(1))]
        tags = [x for x in tags if x]
        for i, tag in enumerate(tags[:4]):
            if re.fullmatch(r'\d{4}', tag):
                year = tag
            elif i <= 3 and not area and len(tag) <= 8:
                if tag in ('中国大陆', '中国香港', '中国台湾', '中国澳门', '美国', '日本',
                           '韩国', '英国', '法国', '泰国', '印度', '其他', '香港', '台湾'):
                    area = tag
        kind = '/'.join([x for x in tags if x not in (year, area)][:3])

    remark = rows.get('备注') or ''
    if not remark:
        remark = '更新至%s' % rows['片长'] if rows.get('片长') and rows['片长'] != 'BT' else ''

    # 线路名 + 选集块（_detail_lines 里已剔除牌子线、4K 置顶，且保持名与集一一对应）
    play_from = []
    play_url = []
    for name, eps in _detail_lines(html):
        parts = []
        seen_ep = set()
        for j, (u, nm) in enumerate(eps):
            nm = _clean(nm) or ('第%d集' % (j + 1))
            if u in seen_ep:
                continue
            seen_ep.add(u)
            parts.append('%s$%s' % (nm, u))
        if not parts:
            continue
        play_from.append(name)
        play_url.append('#'.join(parts))

    vod = {
        'vod_id': vid,
        'vod_name': t,
        'vod_pic': pic,
        'vod_year': year,
        'vod_area': area,
        'vod_type': kind,
        'vod_actor': rows.get('演员', ''),
        'vod_director': rows.get('导演', ''),
        'vod_remarks': remark,
        'vod_content': desc,
        'vod_play_from': '$$$'.join(play_from) if play_from else '默认',
        'vod_play_url': '$$$'.join(play_url) if play_url else '',
    }
    return vod


_RE_SRC = re.compile(r'src:\s*"([^"]+)"')

# 要剔除的「牌子线」：WJ/GS/JY/IK/XL/BD/SB/HN/DB（含 HN线路-1 这类分线）
_RE_DROP_LINE = re.compile(r'^(?:WJ|GS|JY|IK|XL|BD|SB|HN|DB)(?:线路|$|[-_\d])', re.I)


def _drop_line(name):
    return bool(_RE_DROP_LINE.match((name or '').strip()))


def _line_rank(name):
    """线路排序权重：4K 最前，其次带 4K 字样的，再其次 超清x，其余保持原序。"""
    n = (name or '').strip().upper()
    if n == '4K':
        return 0
    if '4K' in n:
        return 1
    if n.startswith('超清'):
        return 2
    return 3


def _detail_lines(html):
    """详情页线路：[(线路名, [(播放路径, 集名)])]，已剔除牌子线并做 4K 置顶。"""
    labels = [_clean(x) for x in re.findall(r'source-item-label">([^<]*)</span>', html)]
    box = html.find('episode-list-box-main')
    if box < 0:
        box = html.find('episode-list')
    if box < 0:
        return []
    chunks = html[box:].split('<div class="episode-list"')[1:]
    out = []
    for i, chunk in enumerate(chunks):
        name = labels[i] if i < len(labels) else ('线路%d' % (i + 1))
        eps = re.findall(
            r'<a href="(/play/\d+-\d+-\d+\.html)"[^>]*class="episode-item"[^>]*>\s*<span>([^<]*)</span>',
            chunk)
        if not eps:
            eps = [(u, '') for u in re.findall(r'href="(/play/\d+-\d+-\d+\.html)"', chunk)]
        if not eps:
            continue
        out.append((name, eps))
    if not out:
        return []
    kept = [x for x in out if not _drop_line(x[0])] or out    # 全被剔空就退回原样
    kept.sort(key=lambda x: _line_rank(x[0]))                 # 稳定排序，4K 置顶
    # 线路名按真实取源(2026-11-28 实测): FF线路→非凡资源, 蓝光→电影天堂资源
    _SITE_LINES = {'FF线路': '非凡资源', '蓝光': '电影天堂资源',
                  '蓝光9': '极速资源', '蓝光7': '豪华资源'}
    return [(_SITE_LINES.get(n, n), eps) for n, eps in kept]

# 关于「坏线路」的实测结论（2026-11-28，务必先读再改）：
#   1) 部分线路的 m3u8 完全正常（301 段清单、sign 齐全、X-Cache: HIT），
#      但任何 .ts 分片请求都回 `200 + "OK\n"`（3 字节，content-type 仍是 video/mp2t）。
#      去掉 sign/timestamp/ref/name 全部参数也一样，换 UA/Referer/Origin/Range/Host 也一样
#      ⇒ 是 CDN 侧对本网络的占位响应，不是签名问题，脚本层绕不过。
#   2) 不能靠「IP 段」或「固定路径」判定：同一家坏 CDN 会换 IP（142.248.97.x、208.69.102.x…），
#      而 hn.bfvvs.com/play/xxx 这种看着像占位的地址实测是真流（1.24MB）。
#      ⇒ 唯一可靠办法是**拿首片真下一下**，看是不是 3 字节。
#   3) 探测结果按主机名缓存（同 CDN 判定一致），避免每集都探测。
_PROBE_CACHE = {}
_PROBE_TIMEOUT = 4
_BAD_SID = set()        # (vid, sid) 已知不可播线路（坏 CDN），避免每集都重抓它的播放页
_EMPTY_SID = set()      # (vid, sid) 播放页 src 为空（站点「仅APP可用」线路），同样不再重抓
# 已知恒回 "OK\n" 的 CDN 特征：IP 直连 + 213xx 端口（142.248.96.x / 142.248.97.x / 208.69.102.x …同一家会换 IP）。
# 命中即直接判不可播，省掉一次 4 秒探测。实测该家所有 213xx 节点全坏；
# 若将来它修好了，删掉 playable() 里的 _RE_CDN_IP 判断即可退回「纯探测」。
_RE_CDN_IP = re.compile(r'^https?://\d{1,3}(?:\.\d{1,3}){3}:213\d\d/', re.I)
# 实测确认恒回 "OK\n" 的 CDN 网段（同一家会换 IP，探测仍是最终裁判，这里只做快速跳过，省 2~3 个请求）
FAST_BAD_HOSTS = ('142.248.97.', '208.69.102.', '142.248.96.')


def _probe_first_seg(src):
    """返回首片字节数（拿不到返回 -1）。最多下探两层清单。"""
    hdr = {'User-Agent': UA}
    r = _session().get(src, headers=hdr, timeout=_PROBE_TIMEOUT, verify=False)
    if r.status_code != 200:
        return -1
    body = r.text or ''
    if '#EXTM3U' not in body[:400]:
        # 本身就是分片/直链
        return len(r.content)
    lines = [x.strip() for x in body.splitlines() if x.strip() and not x.startswith('#')]
    if not lines:
        return -1
    u = lines[0] if lines[0].startswith('http') else src.rsplit('/', 1)[0] + '/' + lines[0]
    for _ in range(2):
        if not u.split('?')[0].lower().endswith('.m3u8'):
            break
        r2 = _session().get(u, headers=hdr, timeout=_PROBE_TIMEOUT, verify=False)
        if r2.status_code != 200:
            return -1
        l2 = [x.strip() for x in (r2.text or '').splitlines() if x.strip() and not x.startswith('#')]
        if not l2:
            return -1
        u = l2[0] if l2[0].startswith('http') else u.rsplit('/', 1)[0] + '/' + l2[0]
    rr = _session().get(u, headers=dict(hdr, Range='bytes=0-4095'),
                        timeout=_PROBE_TIMEOUT, verify=False)
    return len(rr.content) if rr.status_code in (200, 206) else -1


def playable(src):
    """src 能不能真出流。

    判定顺序：缓存 → 已知坏 CDN 特征（IP:213xx，直接判死）→ 真下首片。
    探测异常/超时按「可播」处理，避免把慢的好线路误杀。
    """
    if not src:
        return False
    host = src.split('/')[2] if src.count('/') >= 3 else src
    cached = _PROBE_CACHE.get(host)
    if cached is not None:
        return cached
    for p in FAST_BAD_HOSTS:
        if host.startswith(p):
            return False
    if _RE_CDN_IP.match(src):
        return False
    try:
        n = _probe_first_seg(src)
    except Exception:
        return True
    ok = True if n < 0 else (n > 200)
    if n >= 0:
        _PROBE_CACHE[host] = ok
    return ok


def parse_play(html):
    """返回 (url, type)。播放页里内嵌 xgplayer 的 playSource。"""
    m = _RE_SRC.search(html or '')
    if not m:
        m = re.search(r'url:\s*"(https?://[^"]+\.(?:m3u8|mp4)[^"]*)"', html or '')
    if not m:
        return '', ''
    url = m.group(1)
    typ = 'application/x-mpegURL' if '.m3u8' in url else 'video/mp4'
    tm = re.search(r'type:\s*"([^"]+)"', html)
    if tm:
        typ = tm.group(1)
    return url, typ


# ---------------------------------------------------------------- Spider
class Spider(_BaseSpider):

    def init(self, extend=''):
        global HOSTS
        try:
            ex = json.loads(extend) if extend else {}
        except Exception:
            ex = {}
        h = ex.get('host') if isinstance(ex, dict) else None
        if h and isinstance(h, str):
            h = h.strip().rstrip('/')
            if h.startswith('http') and h not in HOSTS:
                HOSTS.insert(0, h)
        try:
            import urllib3
            urllib3.disable_warnings()
        except Exception:
            pass
        return None

    def isVideoFormat(self, url):
        u = (url or '').lower()
        return any(u.split('?')[0].endswith('.' + e) for e in ('m3u8', 'mp4', 'flv', 'mkv'))

    def manualVideoCheck(self):
        return False

    def getName(self):
        return KEY

    # ---- 首页
    def homeContent(self, filter):
        html = fetch('/', cache=60)
        lst = parse_items(html, 200) if html else []
        return {'class': CLASSES, 'list': lst, 'filters': build_filters()}

    def homeVideoContent(self):
        html = fetch('/', cache=60)
        return {'list': parse_items(html, 200) if html else []}

    # ---- 分类
    def categoryContent(self, tid, pg, filter, extend):
        try:
            p = int(pg or 1)
        except Exception:
            p = 1
        tid = str(tid or '1')
        lst = []
        if tid == 'new':
            pagecount = 1
            html = fetch('/label/new.html', cache=60)
            lst = parse_items(html) if html else []
        elif tid == 'rank':
            pagecount = 1
            html = fetch('/ranking/index.html', cache=60)
            lst = parse_items(html) if html else []
        else:
            pagecount = PAGECOUNT
            flt = norm_extend(tid, extend)
            html = fetch(cat_path(tid, p, flt), cache=60)
            lst = parse_items(html) if html else []
            # 筛选组合太窄可能整页空，退回该分类默认列表，别给用户一片空白
            if not lst and (flt['class'] or flt['area'] or flt['lang'] or flt['year']):
                html = fetch(cat_path(tid, p, {'sort': flt['sort']}), cache=60)
                lst = parse_items(html) if html else []
        return {
            'list': lst,
            'page': p,
            'pagecount': pagecount,
            'limit': PAGE_SIZE,
            'total': pagecount * PAGE_SIZE,
        }

    # ---- 详情
    def detailContent(self, ids):
        vid = str(ids[0] if isinstance(ids, (list, tuple)) else ids)
        vid = re.sub(r'\D.*$', '', vid) or vid
        html = fetch('/detail/%s.html' % vid, cache=180)
        if not html:
            return {'list': []}
        return {'list': [parse_detail(html, vid)]}

    # ---- 搜索
    def _token(self):
        global _TOKEN, _TOKEN_TS
        if _TOKEN and (time.time() - _TOKEN_TS) < 600:
            return _TOKEN
        html = fetch('/', cache=60)
        m = re.search(r'/search\?k=[^"\'&]*&(?:amp;)?t=([A-Za-z0-9%+/=_-]{8,64})', html or '')
        if m:
            _TOKEN = m.group(1)
            _TOKEN_TS = time.time()
        return _TOKEN

    def searchContent(self, key, quick, pg='1'):
        tok = self._token()
        if not tok:
            return {'list': [], 'page': 1, 'pagecount': 1, 'limit': PAGE_SIZE, 'total': 0}
        path = '/search?k=%s&t=%s' % (urllib.parse.quote(str(key)), tok)
        try:
            p = int(pg or 1)
        except Exception:
            p = 1
        if p > 1:
            path += '&page=%d' % p
        html = fetch(path, cache=60)
        lst = parse_items(html) if html else []
        if not lst and p == 1:
            # 令牌可能已失效，强制刷新再试一次
            global _TOKEN
            _TOKEN = ''
            tok = self._token()
            if tok:
                html = fetch('/search?k=%s&t=%s' % (urllib.parse.quote(str(key)), tok))
                lst = parse_items(html) if html else []
        return {
            'list': lst,
            'page': p,
            'pagecount': PAGECOUNT if lst else 1,
            'limit': PAGE_SIZE,
            'total': len(lst),
        }

    # ---- 播放
    def _sibling_play(self, vid, sid, eid):
        """当前线路取不到直链时，按 4K → 超清 → 蓝光 的优先序遍历同集其它线路。

        已剔除牌子线；已知空 src / 坏 CDN 的线路直接跳过，不浪费请求。
        """
        html = fetch('/detail/%s.html' % vid, cache=180)
        if not html:
            return '', ''
        groups = _detail_lines(html)
        if not groups:
            return '', ''
        # 定位当前集在各组里的位次（按集号比，最稳）
        pos = -1
        for _, eps in groups:
            for j, (u, _nm) in enumerate(eps):
                em = re.search(r'-(\d+)\.html$', u)
                if em and em.group(1) == eid:
                    pos = j
                    break
            if pos >= 0:
                break
        if pos < 0:
            return '', ''
        tried = 0
        for _name, eps in groups:
            if tried >= 4:
                break
            if len(eps) <= pos:
                continue
            path = eps[pos][0]
            sm = re.search(r'/play/\d+-(\d+)-', path)
            s2 = sm.group(1) if sm else ''
            if s2 == sid or (vid, s2) in _BAD_SID or (vid, s2) in _EMPTY_SID:
                continue
            tried += 1
            h = fetch(path, referer=abs_url('/detail/%s.html' % vid))
            src, typ = parse_play(h) if h else ('', '')
            if not src:
                if vid and s2:
                    _EMPTY_SID.add((vid, s2))
                continue
            if playable(src):
                return src, typ
        return '', ''

    def playerContent(self, flag, id, vipFlags=None):
        path = str(id or '').strip()
        url = abs_url(path)
        mm = re.search(r'/play/(\d+)-(\d+)-(\d+)\.html', path)
        vid = mm.group(1) if mm else ''
        sid = mm.group(2) if mm else ''
        src, typ = '', ''
        # 已知不可用线路（空 src / 坏 CDN）判过一次就不再抓它的播放页，省 1~1.5 秒
        if not (vid and ((vid, sid) in _BAD_SID or (vid, sid) in _EMPTY_SID)):
            html = fetch(path, referer=abs_url('/'))
            src, typ = parse_play(html) if html else ('', '')
            if not src and vid:      # 站点对「仅APP」线路留空 src，记下来别反复抓
                _EMPTY_SID.add((vid, sid))
        # 空 src 或首片是 3 字节占位（"OK\n"）→ 直接换同集其它线路。
        # 这里不做「等一拍重取」：4K 线路本身经常就是空 src，重取只会白等 2 秒，
        # 而换线路本身就能出流（_sibling_play 内部会跳过已知坏 CDN）。
        if (not src) or (not playable(src)):
            # 这条线路的地址来自已知坏 CDN → 记下来，后面几集不再抓它的播放页
            if vid and src and _RE_CDN_IP.match(src):
                _BAD_SID.add((vid, sid))
            if mm:
                s3, t3 = self._sibling_play(vid, sid, mm.group(3))
                if s3:
                    src, typ = s3, t3
                elif vid:
                    _BAD_SID.add((vid, sid))
        if (not src) or (not playable(src)):
            # 拿不到可播直链就把播放页交给壳内 WebView
            return {
                'parse': 1,
                'playUrl': '',
                'url': url,
                'header': json.dumps({'User-Agent': UA, 'Referer': abs_url('/')}),
            }
        header = {'User-Agent': UA, 'Referer': abs_url('/')}
        return {
            'parse': 0,
            'playUrl': '',
            'url': src,
            'header': json.dumps(header),
        }

    def action(self):
        return {'url': '/', 'name': '网飞猫'}

    def destroy(self):
        global _SESS
        try:
            if _SESS is not None:
                _SESS.close()
        except Exception:
            pass
        _SESS = None
        return None
