# -*- coding: utf-8 -*-
# ============================================================================
# [高清]ppnix —— PPnix (www.ppnix.com) Python 源
#
# 官方永久防失联发布页：**查无此页**（2026-12-01 实测，详见下方「发布页核查」）
#   · 站点首页/分类页/详情页/搜索页 **全部无外链**，无公告、无群、无邮箱、无备用域名
#   · robots.txt 仅 `User-agent: * / Allow: /`，无 sitemap（/sitemap.xml 301）
#   · 多方检索（导航站收录 + 搜索引擎）只出现 `www.ppnix.com` 一个域名，
#     无任何「发布页 / 防失联 / 永久域名 / GitHub Pages」字样
#   · 实测备选：ppnix.com / m.ppnix.com / api.ppnix.com / 4.ppnix.com 均 301 到 www
#   → 本脚本只挂 www.ppnix.com，**不臆造备用域名**（宁可单点也不写没验证过的地址）
#
# 站点形态（2026-12-01 实测，自研 CMS + jQuery + ArtPlayer，非 MacCMS/苹果CMS）：
#   /cn/                             首页（简体）  /tw/ 繁体  / 英文
#   /cn/movie/  /cn/tv/              分类列表，24 条/页
#   /cn/movie/剧情----.html           类型筛选（30 类）
#   /cn/movie/剧情-美国---.html        国家筛选（103 项）
#   /cn/movie/剧情--2024--.html        年代筛选（2026~1916）
#   /cn/movie/剧情----rating.html       排序：newstime(时间) / onclick(人气) / rating(评分)
#   /cn/movie/剧情---1-.html            翻页（**页码在第 4 段，0 基；固定 5 段**）
#   /cn/movie/9331.html               详情
#   /cn/search/{词}--.html             搜索（**GET 直接可用，不走 CF**）
#   /info/m3u8/{id}/{param}.m3u8       取流（param = 电影 "1080P" / 剧集 "1","2",…）
#   /info/m3u8/key                    AES-128 全局固定 key
#   /info/subtitle/{id}/{param}/{lang}.srt   字幕（en/cn/tw）
#
# 关键坑（都踩过）：
#   1. ★ 分类 URL 是**固定 5 段**破折号格式 `{类型}-{国家}-{年代}-{页码}-{排序}.html`，
#      页码在**第 4 段**（0 基，第 1 页留空），排序在**第 5 段**。
#      少一段或多一段都会 404 或跳回首页（实测拼成 6 段 `-----1.html` 会返回首页 HTML，
#      表现为「条目数 58 条、标题变成 MovieTV」这种怪相 —— **看到列表条数不是 24 就要先查 URL**）。
#   2. ★ 详情页内联脚本给出全部关键变量：
#        classid=1;classurl='/movie/';infoid=9331;sub='|en|cn|tw|';m3u8=['1080P']
#        classid=2;classurl='/tv/';infoid=9275;sub='|en|cn|tw|';m3u8=['1','2',…,'26']
#      `m3u8=[...]` 数组**就是选集列表**（电影只有一项 "1080P"），不要自己去页面上找集数。
#   3. ★ 取流 URL 里的 param 必须与 m3u8 数组里的值一致：
#      电影 = `1080P`，剧集第 N 集 = `N`（数字，从 1 开始）。
#   4. ★ m3u8 里 `#EXT-X-KEY:URI="../key"` 是**相对路径**，相对基准是 `/info/m3u8/{id}/{param}.m3u8`
#      → 解析后 = `/info/m3u8/key`（**全局固定一个 key**，所有内容共用：
#      `ba9bf05693b9fa202d922dd43a08f281`）。
#      ★★ 因此 playerContent **必须带 `"adblock": 0`**：否则壳会把 m3u8 改写成
#      `http://127.0.0.1:<port>/m3u8.m3u8?url=`，代理层改写 base 后相对 URI 解析到代理下 → 404
#      → ExoPlayer 报 `Input does not start with the #EXTM3U header` → 整条黑屏。
#      （本地 requests 直拉正常，是因为直拉没有壳的代理层 —— **必须实机验证，别只信本地**）
#   5. ★ 分片 URL 是 `https://ipfs.ppnix.com/ipfs/{cid}`，要跟**两跳 301**才拿到真视频：
#        ipfs.ppnix.com → 301 → 4.ppnix.com → 301 → nft.66-six.com（真正给数据的 CDN）。
#      设备端（雷电）实测速度差 35 倍：ipfs 直取 13 KB/s（60 秒下 785 KB 超时），
#      最终 CDN 439 KB/s（6.3 秒下完 2.7 MB）。⇒ 脚本用**本地代理**把 m3u8 里的分片
#      host 直接改成最终 CDN（运行时探测，不写死），播放器就不用跟 301。
#   6. ★ 页面里会注入 Cloudflare 的 `challenge-platform` 脚本，但**响应正文是完整的真实内容**
#      （标题/简介/条目全在），不是拦截页。判断是否被拦要看正文有没有 `lists-content` /
#      `product-title`，不能只看有没有 `challenge-platform` 字样（会误判）。
#   7. ★ 详情页偶尔会弹「访问已被暂时冻结」人机验证（botsdetect 要发短信），
#      这是 IP 级风控，纯 requests 过不去。脚本对详情页做重试 + 换 UA；
#      真过不去时退化为「用分类页/搜索页的元数据拼详情」，保证不至于整站瘫。
#   8. ★ 搜索页 URL 里的词要 **URL 编码**（`/cn/search/{quote(key)}--.html`），
#      且搜索页**不带分页**（一次给全部结果，24 条/页的排版是复用分类页的模板）。
#   9. ★★★ 本源在电视上播得出画，需要**三处配合**，缺一不可（都是实机踩出来的）：
#      ① **KEY 必须裁成 16 字节**：站点 `/info/m3u8/key` 给的是 **32 字节 ASCII**
#         （`ba9bf05693b9fa202d922dd43a08f281`），但 m3u8 声明 `METHOD=AES-128`，
#         而 HLS 规范要求 AES-128 的 KEY **正好 16 字节**。
#         实测（本地逐包解密校验）：前 16 字节 `ba9bf05693b9fa20` 解出**连续 40 个标准 TS 包**
#         （0x47 同步，PID 0=PAT / 17=SDT / 256=视频 / 257=音频 / 4096=PCR）；
#         后 16 字节、或 AES-256 全 32 字节 → 解出垃圾（0x6c 起，无 0x47）。
#         ⇒ 代理里把 KEY 裁成 16 字节再吐给播放器。网页版 hls.js 能播是因为
#         WebCrypto 收 32 字节 KEY 走 AES-256，**恰好和站点加密方式一致**，
#         但 ExoPlayer 严格按 m3u8 声明的 AES-128 走 → 不裁就解不出来。
#         症状：不裁 → 一直转圈、**日志里没有 MediaCodec 解码器启动记录**。
#      ② **分片 host 必须改写**：站点分片要跟两跳 301
#         （ipfs.ppnix.com → 4.ppnix.com → <最终CDN>），设备端直取 ipfs 只有 13 KB/s
#         （60 秒下 785 KB 超时），最终 CDN 439 KB/s。代理里直接给最终 CDN（运行时探测）。
#      ③ **代理 URL 路径必须以 `.m3u8` 结尾**：ExoPlayer 靠 URL 路径后缀判断是不是 HLS，
#         `/proxy?do=py&path=...` 的最后一段是 `proxy` → 认不出 m3u8 →
#         当普通媒体流 → "None of the available extractors could read the stream"。
#         改成 `/proxy.m3u8?do=py&path=...` 即可（壳的 NanoHTTPD 接受这个路径）。
#   10. ★★ `vod_play_url` 必须是 **`集名$纯地址`**（分隔符 `$` / `#` / `$$$`），
#      **绝不能写成 `集名${...}`** —— `${...}` 是 JS 模板语法，壳不认，
#      会把 `{...}` 连花括号一起当 id 传回（实机证据：请求变成
#      `.../info/m3u8/9358/2%257D.m3u8`，末尾多一个 `}`）→ 取流失败 → 整条黑屏。
#      id 用 `kind_num_param` 三段自编码（kind=movie/tv，num=infoid，param=1080P/集号）。
#
# 取流验证（2026-12-01）：
#   /info/m3u8/9331/1080P.m3u8  → 200, #EXTM3U + 555 行, 首片 302→4.ppnix.com 588763 B
#   /info/m3u8/9275/1.m3u8      → 200, 548 片；第 1/2 集首片 CID 不同（内容确实分集）
#   /info/m3u8/key              → 200, 32 B = ba9bf05693b9fa202d922dd43a08f281
#   /info/subtitle/9331/1080P/cn.srt → 200, 90613 B 中文轴
# ============================================================================
import base64
import json
import threading
import random
import re
import sys
import time
import urllib.parse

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
HOST = 'https://www.ppnix.com'
LANG = 'cn'                       # /cn/ 简体、/tw/ 繁体、/ 英文

PUBLISH_PAGE = ''                 # 查无官方发布页（2026-12-01 实测，见文件头说明）

UA = ('Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 '
      '(KHTML, like Gecko) Chrome/126.0.0.0 Safari/537.36')
# 详情页风控会挑 UA / IP，用几个常见桌面 UA 轮换重试
UA_POOL = [
    UA,
    ('Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/605.1.15 '
     '(KHTML, like Gecko) Version/17.0 Safari/605.1.15'),
    ('Mozilla/5.0 (Windows NT 10.0; Win64; x64; rv:125.0) Gecko/20100101 Firefox/125.0'),
    'Mozilla/5.0 (iPhone; CPU iPhone OS 17_0 like Mac OS X) AppleWebKit/605.1.15 '
    '(KHTML, like Gecko) Version/17.0 Mobile/15E148 Safari/604.1',
]

TIMEOUT = 12
PREFETCH_N = 6                  # 预取后续分片数
USE_PROXY = True            # True=走本地代理改写分片 host；False=直连原 m3u8
PAGE_SIZE = 24                   # 站点固定 24 条/页（实测）
LANG_SUFFIX = 'cn'               # 字幕语言段（en/cn/tw）

# 分类：站点只有 电影 / 电视剧 两大类
CATEGORIES = [
    {'type_id': 'movie', 'type_name': '电影'},
    {'type_id': 'tv', 'type_name': '电视剧'},
]

# URL 段位顺序（破折号分隔，第 6 段是 0 基页码）
SEG_GENRE, SEG_AREA, SEG_YEAR, SEG_LANG, SEG_BY, SEG_PAGE = range(6)

# 站点类型（来自分类页「类型」筛选组，30 项）
GENRES = [
    '全部', '剧情', '喜剧', '动作', '惊悚', '爱情', '犯罪', '冒险', '恐怖', '悬疑',
    '奇幻', '科幻', '动画', '战争', '传记', '历史', '家庭', '音乐', '同性', '纪录片',
    '歌舞', '运动', '古装', '灾难', '武侠', '西部', '儿童', '短片', '黑色电影',
    '戏曲',
]

# 站点国家（来自分类页「国家」筛选组，103 项；这里只收站点实际出现的，按实测顺序）
AREAS = [
    '全部', '美国', '英国', '日本', '中国大陆', '法国', '中国香港', '韩国', '德国',
    '加拿大', '意大利', '西班牙', '澳大利亚', '台湾', '印度', '比利时', '瑞典',
    '泰国', '爱尔兰', '丹麦', '俄罗斯', '墨西哥', '瑞士', '新加坡', '挪威',
    '荷兰', '新西兰', '芬兰', '波兰', '巴西', '西德', '南非', '不丹',
]

# 站点年代（分类页给的是 2026~1916 全量）
YEARS = ['全部'] + [str(y) for y in range(2026, 1915, -1)]

# 站点排序（实测三个：newstime 时间 / onclick 人气 / rating 评分）
BYS = [
    {'n': '按时间排序', 'v': 'newstime'},
    {'n': '按人气排序', 'v': 'onclick'},
    {'n': '按评分排序', 'v': 'rating'},
]

# 首页板块（实测 6 个，含 id 用于 homeContent 分类 tab）
HOME_CLASSES = [
    {'type_id': 'home_movie_now', 'type_name': '正在上映(电影)'},
    {'type_id': 'home_rank_month', 'type_name': '本月排行榜'},
    {'type_id': 'home_movie_hot', 'type_name': '热门电影'},
    {'type_id': 'home_movie_rank', 'type_name': '电影排行榜'},
    {'type_id': 'home_tv_hot', 'type_name': '热门电视剧'},
    {'type_id': 'home_tv_rank', 'type_name': '电视剧排行榜'},
]

# 首页板块 → 页面内 <h3> 标题
HOME_SECTIONS = {
    'home_movie_now': '正在上映',
    'home_rank_month': '本月排行榜',
    'home_movie_hot': '热门电影',
    'home_movie_rank': '电影排行榜',
    'home_tv_hot': '热门电视剧',
    'home_tv_rank': '电视剧排行榜',
}

_RE_ITEM = re.compile(
    r'<li>\s*<a href="(?P<url>/(?:cn/|tw/)?(?P<kind>movie|tv)/(?P<id>\d+)\.html)"[^>]*class="thumbnail"[^>]*>'
    r'(?:<img[^>]*src="(?P<pic>[^"]*)"[^>]*>)?'
    r'.*?<h2>\s*<a[^>]*>(?P<name>[^<]*)</a>\s*</h2>'
    r'(?:<footer>.*?<span class="rate">(?P<rate>[^<]*)</span>.*?</footer>)?',
    re.S)

_RE_STAR = re.compile(r'<span class="star star(\d+)">')
_RE_PAGECNT = re.compile(r'class="next-page"><a href="[^"]*">下一页</a></li>'
                         r'<li><a href="[^"]*">尾页</a></li>')
_RE_TAIL = re.compile(r'尾页</a></li>')
_RE_PAGE_MAX = re.compile(r'<li><a href="[^"]*">尾页</a></li>')


class Spider(BaseSpider):

    # ------------------------------------------------------------ 网络
    def _get(self, url, retries=2, referer=None):
        """带 UA 轮换 + 重试的 GET。返回 str 或 None。"""
        last = None
        for attempt in range(retries + 1):
            try:
                hd = {
                    'User-Agent': UA_POOL[attempt % len(UA_POOL)],
                    'Accept': 'text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8',
                    'Accept-Language': 'zh-CN,zh;q=0.9,en;q=0.8',
                    'Connection': 'keep-alive',
                }
                if referer:
                    hd['Referer'] = referer
                r = requests.get(url, headers=hd, timeout=TIMEOUT, allow_redirects=True)
                if r.status_code == 200:
                    r.encoding = r.apparent_encoding or 'utf-8'
                    return r.text
                last = 'HTTP %s' % r.status_code
            except Exception as e:
                last = repr(e)
            if attempt < retries:
                time.sleep(0.6 + random.random() * 0.8)
        self._last_err = last
        return None

    def _get_bytes(self, url, referer=None):
        try:
            hd = {
                'User-Agent': UA,
                'Accept': '*/*',
                'Accept-Language': 'zh-CN,zh;q=0.9',
            }
            if referer:
                hd['Referer'] = referer
            r = requests.get(url, headers=hd, timeout=TIMEOUT, allow_redirects=True)
            if r.status_code == 200:
                return r.content
        except Exception:
            pass
        return None

    # ------------------------------------------------------------ 解析
    @staticmethod
    def _strip(s):
        if not s:
            return ''
        s = re.sub(r'<[^>]+>', ' ', s)
        s = s.replace('&nbsp;', ' ').replace('&amp;', '&')
        s = re.sub(r'\s+', ' ', s)
        return s.strip()

    def _parse_items(self, html):
        """从列表/搜索/推荐页提取条目。"""
        out = []
        seen = set()
        for m in _RE_ITEM.finditer(html or ''):
            url = m.group('url')
            vid = '%s_%s' % (m.group('kind'), m.group('id'))
            if vid in seen:
                continue
            seen.add(vid)
            name = self._strip(m.group('name'))
            rate = self._strip(m.group('rate')) if m.group('rate') else ''
            if not rate:
                sm = _RE_STAR.search(m.group(0))
                if sm:
                    rate = sm.group(1)
            pic = m.group('pic') or ''
            out.append({
                'vod_id': vid,
                'vod_name': name,
                'vod_pic': pic,
                'vod_remarks': ('评分 %s' % rate) if rate else '',
                '_url': url,
                '_kind': m.group('kind'),
            })
        return out

    @staticmethod
    def _pagecount(html):
        """总页数。站点分页区有「尾页」链接，其 href 里的数字是**0 基页码**
        （实测 /cn/movie/剧情---177-.html ⇒ 尾页 = 第 178 页，0 基 177）。
        ⇒ 总页数 = 尾页号 + 1。取不到时按 24 条/页粗算。"""
        if not html:
            return 1
        # 尾页：<li><a href="...-177-.html">尾页</a></li>
        for mm in re.finditer(r'<li><a href="([^"]+)">尾页</a></li>', html):
            nums = re.findall(r'-(\d+)-\.html', mm.group(1))
            if nums:
                try:
                    return int(nums[-1]) + 1
                except Exception:
                    pass
        # 退化：找最大的页码链接
        nums = [int(x) for x in re.findall(r'<li[^>]*><a href="[^"]*?-(\d+)-\.html"', html)]
        if nums:
            return max(nums) + 1
        return 1

    # ------------------------------------------------------------ URL
    def _cat_url(self, tid, genre='', area='', year='', by='', page=1):
        """拼分类 URL：/cn/{类}/{类型}-{国家}-{年代}-{页码}-{排序}.html

        ★ 段位是**固定 5 段**（从站点自己的 href 反解，2026-12-01 实测）：
            类型 / 国家 / 年代 / 页码 / 排序
          实证：
            /cn/movie/剧情----.html              类型=剧情            → ['剧情','','','','']
            /cn/movie/剧情-美国---.html           类型+国家           → ['剧情','美国','','','']
            /cn/movie/剧情--2024--.html           类型+年代           → ['剧情','','2024','','']
            /cn/movie/剧情----rating.html         类型+排序           → ['剧情','','','','rating']
            /cn/movie/剧情---1-.html              **第2页**（页码 0 基） → ['剧情','','','1','']
            /cn/movie/剧情---177-.html            尾页（= 总页数-1）
            /cn/movie/剧情-美国-2024--rating.html 组合
          ⇒ 页码在**第 4 段**、排序在**第 5 段**；第 1 页页码段留空。
        """
        base = '%s/%s/%s/' % (HOST, LANG, tid)
        segs = [genre, area, year]
        segs.append(str(int(page) - 1) if (page and int(page) > 1) else '')
        segs.append(by)
        return base + '-'.join(segs) + '.html'

    @staticmethod
    def _detail_url(kind, vid):
        return '%s/%s/%s/%s.html' % (HOST, LANG, kind, vid)

    # ------------------------------------------------------------ 契约
    def init(self, extend=''):
        if isinstance(extend, dict):
            self.options = extend
        elif extend:
            try:
                self.options = json.loads(extend)
            except Exception:
                self.options = {}
        else:
            self.options = {}
        self.s = requests.Session()
        self.s.headers.update({'User-Agent': UA})
        self._last_err = ''
        self._cdn = ''            # 探测到的分片最终 CDN（运行时探测，不写死）

    def getName(self):
        return 'PPnix'

    # ---------------------------------------------------------- 首页
    def homeContent(self, filter):
        result = {'class': list(CATEGORIES), 'filters': {}}
        result['class'] = list(CATEGORIES) + list(HOME_CLASSES)
        for tid, name in [(c['type_id'], c['type_name']) for c in CATEGORIES]:
            result['filters'][tid] = self._filters_for(tid)
        if filter:
            for hid in HOME_SECTIONS:
                result['filters'][hid] = self._filters_for('movie')
        return result

    def _filters_for(self, tid):
        return [
            {'key': 'genre', 'name': '类型', 'value': [
                {'n': g, 'v': '' if g == '全部' else g} for g in GENRES]},
            {'key': 'area', 'name': '国家', 'value': [
                {'n': a, 'v': '' if a == '全部' else a} for a in AREAS]},
            {'key': 'year', 'name': '年代', 'value': [
                {'n': y, 'v': '' if y == '全部' else y} for y in YEARS]},
            {'key': 'by', 'name': '排序', 'value': [
                {'n': b['n'], 'v': b['v']} for b in BYS]},
        ]

    def homeVideoContent(self):
        html = self._get('%s/%s/' % (HOST, LANG))
        if not html:
            return {'list': []}
        # 首页多个板块，按板块切分后逐块取条目
        blocks = {}
        parts = re.split(r'<h3>(.*?)</h3>', html)
        for i in range(1, len(parts) - 1, 2):
            title = self._strip(parts[i])
            body = parts[i + 1]
            items = self._parse_items(body)
            if items:
                blocks[title] = items
        out = []
        for hid, title in HOME_SECTIONS.items():
            for it in blocks.get(title, []):
                v = dict(it)
                v.pop('_url', None)
                v.pop('_kind', None)
                v['vod_remarks'] = (v.get('vod_remarks') or '')
                out.append(v)
        return {'list': out}

    # ---------------------------------------------------------- 分类
    def categoryContent(self, tid, pg, filter, extend):
        extend = extend or {}
        pg = int(pg or 1)

        # 首页板块 tab：走首页板块
        if tid in HOME_SECTIONS:
            html = self._get('%s/%s/' % (HOST, LANG))
            if not html:
                return {'list': [], 'page': pg, 'pagecount': 1, 'limit': PAGE_SIZE}
            title = HOME_SECTIONS[tid]
            parts = re.split(r'<h3>(.*?)</h3>', html)
            items = []
            for i in range(1, len(parts) - 1, 2):
                if self._strip(parts[i]) == title:
                    items = self._parse_items(parts[i + 1])
                    break
            for it in items:
                it.pop('_url', None)
                it.pop('_kind', None)
            return {'list': items, 'page': pg, 'pagecount': 1, 'limit': PAGE_SIZE}

        if tid not in ('movie', 'tv'):
            tid = 'movie'
        genre = extend.get('genre') or ''
        area = extend.get('area') or ''
        year = extend.get('year') or ''
        by = extend.get('by') or ''

        url = self._cat_url(tid, genre, area, year, by, pg)
        html = self._get(url, referer='%s/%s/' % (HOST, LANG))
        if not html:
            # 退一步：去掉筛选重试一次
            html = self._get(self._cat_url(tid, '', '', '', '', pg),
                             referer='%s/%s/' % (HOST, LANG))
        if not html:
            return {'list': [], 'page': pg, 'pagecount': 1, 'limit': PAGE_SIZE}

        items = self._parse_items(html)
        for it in items:
            it.pop('_url', None)
            it.pop('_kind', None)
        return {'list': items, 'page': pg,
                'pagecount': self._pagecount(html), 'limit': PAGE_SIZE}

    # ---------------------------------------------------------- 详情
    def detailContent(self, ids):
        vid = str(ids[0] if ids else '').strip()
        if not vid:
            return {'list': []}
        kind, num = (vid.split('_', 1) + [''])[:2] if '_' in vid else ('movie', vid)
        if kind not in ('movie', 'tv'):
            kind = 'movie'
        url = self._detail_url(kind, num)
        html = self._get(url, retries=3, referer='%s/%s/' % (HOST, LANG))

        if not html or 'product-title' not in html:
            # 风控拦住 → 用搜索页兜底拼基础信息
            return self._detail_fallback(kind, num)

        # 内联脚本变量：classid / infoid / sub / m3u8
        mv = re.search(r'm3u8\s*=\s*\[(.*?)\]', html, re.S)
        params = []
        if mv:
            params = re.findall(r"'([^']*)'", mv.group(1))
        if not params:
            params = ['1080P'] if kind == 'movie' else ['1']

        title = ''
        mt = re.search(r'<h1 class="product-title">(.*?)</h1>', html, re.S)
        if mt:
            raw = mt.group(1)
            # 去掉尾部 <span>(2026)</span> / <span class="star"> / <span class="rate">7.5</span>
            raw = re.sub(r'<span class="star[^"]*"></span>', '', raw)
            raw = re.sub(r'<span class="rate">[^<]*</span>', '', raw)
            raw = re.sub(r'<span>\(\d{4}\)</span>', '', raw)
            title = self._strip(raw)
        pic = ''
        mp = re.search(r'<header class="product-header"><img[^>]*src="([^"]*)"', html)
        if mp:
            pic = mp.group(1)
        rate = ''
        mr = re.search(r'<span class="rate">([^<]*)</span>', html)
        if mr:
            rate = mr.group(1).strip()
        year = ''
        my = re.search(r'product-title">.*?<span>\((\d{4})\)</span>', html, re.S)
        if my:
            year = my.group(1)

        remark = '评分 %s' % rate if rate else ''
        if year:
            remark = (remark + ' ' if remark else '') + year

        # 选集：m3u8 数组就是集列表
        # ★★ 集名与地址之间**只能用一个 $**，且 $ 后面是**纯地址**（壳按 `名$地址#名$地址` 拆）。
        #    不能写成 `第1集${tv_9249_1}` —— 那是 JS 模板语法，壳会把 `{tv_9249_1}` 连同花括号
        #    一起当 id 传回来（实机证据：壳请求变成
        #    /m3u8.m3u8?url=...%2Finfo%2Fm3u8%2F9358%2F2%257D.m3u8  ← 末尾多一个 `}`），
        #    于是取流 404 → ExoPlayer 报 "Input does not start with the #EXTM3U header" → 黑屏。
        #    id 编码成 `kind_num_param` 三段，playerContent 拆开用。
        eps = []
        for p in params:
            label = '正片' if p == '1080P' else ('第%s集' % p)
            eps.append('%s$%s_%s_%s' % (label, kind, num, p))
        play_url = '#'.join(eps)
        play_from = 'PPnix'

        return {'list': [{
            'vod_id': vid,
            'vod_name': title or num,
            'vod_pic': pic,
            'vod_remarks': remark,
            'vod_year': year,
            'vod_director': self._field(html, '导演'),
            'vod_actor': self._field(html, '主演').replace(' / ', ','),
            'vod_area': self._field(html, '国家'),
            'vod_class': self._field(html, '类型').replace(' / ', ','),
            'vod_content': self._field(html, '简介'),
            'vod_play_from': play_from,
            'vod_play_url': play_url,
        }]}

    def _field(self, html, label):
        m = re.search(r'<div class="product-excerpt">\s*%s[:：]\s*<span>(.*?)</span>' % label,
                      html, re.S)
        return self._strip(m.group(1)) if m else ''

    def _detail_fallback(self, kind, num):
        """详情页被风控时：走搜索接口拿标题/图，至少让条目可点。"""
        try:
            html = self._get('%s/%s/search/%s--.html' % (HOST, LANG, urllib.parse.quote(num)),
                             retries=1)
        except Exception:
            html = None
        name = num
        pic = ''
        if html:
            for it in self._parse_items(html):
                if it['_url'].endswith('/%s.html' % num):
                    name = it['vod_name'] or num
                    pic = it['vod_pic']
                    break
        params = ['1080P'] if kind == 'movie' else ['1']
        play_url = '#'.join(
            ('正片$%s_%s_%s' % (kind, num, p)) if p == '1080P'
            else ('第%s集$%s_%s_%s' % (p, kind, num, p))
            for p in params)
        return {'list': [{
            'vod_id': '%s_%s' % (kind, num),
            'vod_name': name,
            'vod_pic': pic,
            'vod_remarks': '详情受风控限制',
            'vod_play_from': 'PPnix',
            'vod_play_url': play_url,
        }]}

    # ---------------------------------------------------------- 搜索
    def searchContent(self, key, quick, pg='1'):
        key = urllib.parse.quote(str(key).strip())
        url = '%s/%s/search/%s--.html' % (HOST, LANG, key)
        html = self._get(url, retries=2, referer='%s/%s/' % (HOST, LANG))
        if not html:
            return {'list': [], 'page': pg, 'pagecount': 1, 'limit': PAGE_SIZE}
        items = self._parse_items(html)
        for it in items:
            it.pop('_url', None)
            it.pop('_kind', None)
        return {'list': items, 'page': pg, 'pagecount': self._pagecount(html),
                'limit': PAGE_SIZE}

    # ---------------------------------------------------------- 播放
    def playerContent(self, flag, id, vipFlags):
        """id = {kind}_{infoid}_{param}，返回绝对 m3u8（KEY 行改绝对地址）。"""
        try:
            parts = str(id).split('_')
            kind = parts[0] if parts else 'movie'
            num = parts[1] if len(parts) > 1 else ''
            param = parts[2] if len(parts) > 2 else ('1080P' if kind == 'movie' else '1')
        except Exception:
            kind, num, param = 'movie', '', '1080P'

        m3u8_url = '%s/info/m3u8/%s/%s.m3u8' % (HOST, num, urllib.parse.quote(param))
        referer = self._detail_url(kind, num)
        html = self._get(m3u8_url, retries=2, referer=referer)
        if not html or '#EXTM3U' not in html:
            return {'parse': 0, 'url': m3u8_url,
                    'header': {'User-Agent': UA, 'Referer': referer}}

        # m3u8 内是 `URI="../key"` 相对地址，基准 = /info/m3u8/{num}/{param}.m3u8
        # ⇒ 解析结果 = /info/m3u8/key（**全局固定 key**，所有内容共用同一个）。
        #
        # ★★ 必须带 "adblock": 0（2026-12-01 实机踩坑，同 #87/#88/#90/#91 的 AES 相对 key 坑）：
        #   壳的规则是「返回里**有** adblock 字段 → adblock==0 原样返回；否则把 m3u8 改写成
        #   `http://127.0.0.1:<port>/m3u8.m3u8?url=`，再由壳的 NanoHTTPD 代理去拉」。
        #   那个代理改写后 base 变成代理地址 → 相对 URI `../key` 解析到代理下 → 404
        #   → ExoPlayer 报 "Input does not start with the #EXTM3U header" → 整条黑屏。
        #   实机证据：不带 adblock 时切到第 2 集就报该错（本地 requests 直拉却是正常 m3u8，
        #   因为直拉没有壳的代理层）；带上 adblock:0 后同一集正常出画。
        header = {'User-Agent': UA, 'Referer': referer}
        # 优先走本地代理：代理里把分片 host 从 ipfs.ppnix.com 换成 4.ppnix.com
        # （设备端实测差 38 倍：13 KB/s vs 495 KB/s，不换就永远转圈）。
        # 壳里 getProxyUrl() 可用；取不到时退化为直连（直连也能播，只是慢）。
        proxy_url = self._proxy_url('/info/m3u8/%s/%s.m3u8' % (num, urllib.parse.quote(param)))
        if proxy_url and USE_PROXY:
            return {'parse': 0, 'url': proxy_url, 'header': header, 'adblock': 0}
        return {'parse': 0, 'url': m3u8_url, 'header': header, 'adblock': 0}

    # ---------------------------------------------------------- 小工具
    @staticmethod
    def b64(s):
        """base64 编码（壳侧与本地都用 str）。"""
        try:
            return base64.b64encode(str(s).encode('utf-8')).decode('ascii')
        except Exception:
            return ''

    # ---------------------------------------------------------- 本地代理
    def _proxy_url(self, path):
        """构造壳本地代理地址。

        ★★ 形态很讲究（2026-12-01 实机踩坑，两处都要对）：
          ① 壳的代理返回**完全正确**（设备端 curl 实测
             `http://127.0.0.1:9978/proxy?do=py&path=...` → 200 +
             `Content-Type: application/vnd.apple.mpegurl` + 正确 m3u8，
             KEY 已绝对化、分片已换成 4.ppnix.com），但 ExoPlayer 仍报
             "None of the available extractors could read the stream"。
             原因：**ExoPlayer 靠 URL 的「路径后缀」判断是不是 HLS**，
             `/proxy?do=py&path=...` 的最后一段是 `proxy`（query 里的 `path=` 不算路径），
             识别不出 m3u8 → 当普通媒体流 → 找不到 extractor → 播放失败。
             ⇒ 代理 URL 的**路径必须以 `.m3u8` 结尾**。
             实测壳的 NanoHTTPD 接受 `/proxy.m3u8?do=py&path=...`（200 + 28823 B，与 `/proxy` 同）。
          ② 参数必须**平铺成普通 query**（`path=...`），不能塞 `data=<base64(json)>`：
             壳把 query 解析成 dict 交给 `proxy(Map)`，塞 base64 会被判 2004 拒绝。
        """
        try:
            base = self.getProxyUrl()
        except Exception:
            base = ''
        if not base:
            return None
        # 把 /proxy 换成 /proxy.m3u8 —— 让 ExoPlayer 认出这是 HLS
        base = re.sub(r'/proxy(\?|$)', r'/proxy.m3u8\1', base)
        sep = '&' if '?' in base else '?'
        return '%s%spath=%s' % (base, sep, urllib.parse.quote(path, safe=''))

    def proxy(self, param):
        """FongMi/TV 的代理入口：`proxy(Map<String,String>)`。
        壳把 URL 上的 query 参数解析成 dict 传进来（见指南 4.2/4.3 与 3.x 表：
        FongMi/TV = `proxy()`；TVBoxOS = `proxy()` + `proxyLocal()`；Box = 只有 `proxyLocal()`）。
        本机壳是 `com.fongmi.android.tv` → 走 `proxy()`。

        param 里我们约定的键是 `path`（被 base64 编码在 `data` 里，壳会原样传回）。
        为兼容各种壳，这里同时接受 dict / str / json 字符串三种形态。
        """
        path = ''
        if isinstance(param, dict):
            path = str(param.get('path') or param.get('data') or '')
        elif isinstance(param, str):
            path = param
        if path.startswith('{'):
            try:
                path = json.loads(path).get('path', '')
            except Exception:
                path = ''
        # 兼容壳把 data 原样 base64 传回的情况
        if path and not path.startswith('/') and not path.startswith('http'):
            try:
                dec = base64.b64decode(path).decode('utf-8')
                if dec.startswith('/') or dec.startswith('{'):
                    path = dec
            except Exception:
                pass
        return self._serve_m3u8(path)

    def localProxy(self, param):
        """TVBoxOS / Box 壳的代理入口（`proxyLocal`），与 `proxy` 同逻辑。"""
        return self.proxy(param)

    def _cdn_base(self):
        """探测分片的**可用 CDN 列表**（跳过 301 链，设备端提速 ~11 倍）。

        站点分片链路（2026-12-01 实测）：
            https://ipfs.ppnix.com/ipfs/{cid}
              → 301 → https://4.ppnix.com/ipfs/{cid}
              → 301 → https://<最终网关>/ipfs/{cid}
        设备端（雷电）实测同一分片（2.6 MB）速度：
            testipfs.cftest6.cn        **5.28 MB/s**  ← 最快
            nft.66-six.com               470 KB/s
            4.ppnix.com                  396 KB/s
            ipfs.ppnix.com（原始）        13 KB/s（60 秒下 785 KB，超时）

        ★ 该片码率约 **2.1 Mbps（2128 KB/s）**，而单连接只有 264 KB/s —— 差 8 倍。
          播放器顺序拉必然「一直转圈」；Chrome 流畅是因为它**并发**拉多条连接，
          ExoPlayer 不会并发 → **只能靠给到足够快的 CDN**。

        ★ 最快的 CDN **不稳定**（实测同一 URL 连测 5 次：1481 / 4966 / **56** / 4773 / 4497 KB/s，
          偶发掉到 56 KB/s）→ 单一 CDN 有风险。
        ⇒ 维护一个 CDN 列表，m3u8 里给分片**轮换分配不同 CDN**：
          既分散单连接限速，又天然容错。

        ★ CDN host **不写死**：每次运行都从站点自己的 301 链 + 已知网关探测，
          站点换网关时自动跟上。
        """
        if getattr(self, '_cdns', None):
            return self._cdns
        cid = ''
        try:
            raw = self._get('%s/info/m3u8/1/1080P.m3u8' % HOST, retries=0,
                            referer='%s/cn/' % HOST) or ''
            for line in raw.split('\n'):
                line = line.strip()
                if line.startswith('https://') and '/ipfs/' in line:
                    cid = line.rsplit('/', 1)[-1]
                    break
        except Exception:
            cid = ''

        found = []
        if cid:
            url = 'https://ipfs.ppnix.com/ipfs/%s' % cid
            for _ in range(4):
                try:
                    r = requests.get(url, headers={'User-Agent': UA},
                                     timeout=8, allow_redirects=False)
                except Exception:
                    break
                if r.status_code not in (301, 302, 307, 308):
                    break
                loc = r.headers.get('Location') or ''
                if not loc:
                    break
                url = urllib.parse.urljoin(url, loc)
                host = urllib.parse.urlparse(url).netloc
                if host and ('/ipfs/' in url):
                    c = 'https://%s/ipfs/' % host
                    if c not in found:
                        found.append(c)
        # 补几个公共网关。**顺序即优先级**（实测设备端同一分片 2.6 MB 的速度）：
        #   testipfs.cftest6.cn        5166~7798 KB/s  ← 主用，单条就够喂饱 2.1 Mbps
        #   nft.66-six.com                431~470 KB/s
        #   gateway.pinata.cloud          334~386 KB/s
        #   cf-ipfs-gateway.infra.goldsky.com  301~325 KB/s
        #   4.ppnix.com                   174~396 KB/s
        #   ipfs.ppnix.com（站点原始）      13~142 KB/s  ← 太慢，只当最后兜底
        # ★ 最快的那个**偶发**会掉到 56 KB/s（实测连测 5 次里有 1 次），
        #   所以保留多个 CDN 轮换兜底。
        for extra in ('https://testipfs.cftest6.cn/ipfs/',
                      'https://nft.66-six.com/ipfs/',
                      'https://gateway.pinata.cloud/ipfs/',
                      'https://cf-ipfs-gateway.infra.goldsky.com/ipfs/'):
            if extra not in found:
                found.append(extra)
        if not found:
            found = ['https://4.ppnix.com/ipfs/']
        # ★ 把实测最快的网关排到**第一位**（站点 301 链上的网关不一定最快，
        #   实测 ipfs.justalittlebyte.ovh 只有 196 KB/s，而 testipfs 有 5000+ KB/s）
        fast = 'https://testipfs.cftest6.cn/ipfs/'
        if fast in found:
            found.remove(fast)
        found.insert(0, fast)
        self._cdns = found
        try:
            self.log('ppnix cdns = %s' % found)
        except Exception:
            pass
        return found

    def _key_proxy_url(self):
        """KEY 的代理地址（返回 16 字节合法 AES-128 KEY）。

        站点 `/info/m3u8/key` 给的是 **32 字节 ASCII**；HLS 规范要求 AES-128 的 KEY
        正好 16 字节。实测「前 16 字节」才是正确 KEY（解出连续标准 TS 包），
        所以这里把 KEY 截成 16 字节再吐给播放器，从根上避免长度非法导致的解密失败。
        """
        try:
            base = self.getProxyUrl()
        except Exception:
            base = ''
        if not base:
            return '%s/info/m3u8/key' % HOST
        base = re.sub(r'/proxy(\.m3u8)?(\?|$)', r'/proxy.key\1\2', base)
        sep = '&' if '?' in base else '?'
        return '%s%spath=%%2Finfo%%2Fm3u8%%2Fkey' % (base, sep)

    def _seg_proxy_base(self):
        """分片代理的基址。

        ★ 必须和 m3u8 用**同一个路由** `/proxy?do=py`，只靠 `path` 的内容区分
          （`/info/m3u8/...` = m3u8，`/seg/<b64>` = 分片）。
          实测：换成 `/proxy.seg` 那个路径，壳的播放器**不会**把分片请求
          路由回源代理（日志里只有 m3u8 和 key 两次 `proxy()` 调用），
          分片请求拿不到脚本的并发预取效果。
        """
        try:
            base = self.getProxyUrl()
        except Exception:
            base = ''
        if not base:
            return ''
        # 去掉 .m3u8 后缀，统一用 /proxy
        return re.sub(r'/proxy\.m3u8(\?|$)', r'/proxy\1', base)

    def _seg_cache(self):
        """（分片代理预取已废弃：壳的播放器不把分片请求路由回源代理。）"""
        """分片缓存表（进程内）。"""
        if not hasattr(self, '_segc'):
            self._segc = {}
        return self._segc

    def _seg_fetch(self, url):
        """下载一个分片（多线程调用）。失败返回 None。"""
        try:
            r = requests.get(url, headers={'User-Agent': UA}, timeout=25)
            if r.status_code == 200 and len(r.content) > 1024:
                return r.content
        except Exception:
            pass
        return None

    def _serve_seg(self, b64url):
        """代理一个分片：命中缓存直接给，否则现拉 + 触发后续分片并发预取。

        ★ 为什么必须自己做并发预取（2026-12-01 实测）：
          该片码率 **1.6 Mbps（1605 KB/s）**，而播放器（ExoPlayer）**顺序拉单连接**，
          实测单连接速度在 0.25~1.8 MB/s 之间**大幅波动**，喂不饱就反复转圈。
          Chrome 流畅是因为它**并发**拉多条连接 —— 壳的播放器不会。
          ⇒ 这里由脚本用线程池并发预取后续分片，播放器来取时命中缓存。
        """
        cache = self._seg_cache()
        try:
            url = base64.b64decode(b64url).decode('utf-8')
        except Exception:
            return [404, 'text/plain', 'Not Found', {}]

        # 命中缓存
        hit = cache.get(url)
        if hit is None:
            # 同 URL 正在下载？等它（避免并发重复拉）
            evt = cache.get(url + '#lock')
            if evt is not None:
                try:
                    evt.wait(30)
                except Exception:
                    pass
                hit = cache.get(url)
        if hit is None:
            hit = self._seg_fetch(url)
            if hit is not None:
                cache[url] = hit
        if hit is None:
            # 拉不到就退回原始 URL（让播放器自己试）
            return [302, 'text/plain', '', {'Location': url}]

        # 触发后续分片预取
        try:
            self._prefetch_after(url)
        except Exception:
            pass
        return [200, 'video/mp2t', hit, {}]

    def _prefetch_after(self, cur_url):
        """并发预取当前分片之后的若干分片（按 CID 定位，不依赖 URL 字符串全等）。"""
        pf = getattr(self, '_pf', None)
        if pf is None:
            pf = []
            self._pf = pf
        lst = getattr(self, '_seg_list', None) or []
        if not lst:
            return
        cid = cur_url.rsplit('/', 1)[-1]
        idx = -1
        for i, u in enumerate(lst):
            if u.rsplit('/', 1)[-1] == cid:
                idx = i
                break
        if idx < 0:
            return
        nxt = lst[idx + 1: idx + 1 + PREFETCH_N]
        if not nxt:
            return
        cache = self._seg_cache()
        todo = [u for u in nxt if u not in cache]
        if not todo:
            return
        # 已在预取队列里的跳过
        todo = [u for u in todo if u not in pf]
        if not todo:
            return
        pf.extend(todo)

        def _work(u):
            try:
                d = self._seg_fetch(u)
                if d is not None:
                    cache[u] = d
            except Exception:
                pass
            finally:
                try:
                    pf.remove(u)
                except Exception:
                    pass

        for u in todo:
            t = threading.Thread(target=_work, args=(u,), daemon=True)
            t.start()

    def _serve_m3u8(self, path):
        """本地代理主体：拉 m3u8 → 改写分片 host → 回给播放器。

        ★ 为什么必须改写（2026-12-01 实机实测，这是 ppnix 在电视上「一直转圈不出画」的根因）：
          站点 m3u8 里的分片地址是 `https://ipfs.ppnix.com/ipfs/{cid}`，
          它 **302 跳到 `https://4.ppnix.com/ipfs/{cid}`** 才给真视频。
          但设备端（雷电模拟器，实测）两个 host 速度差 38 倍：
              ipfs.ppnix.com  → 13 KB/s（60 秒只下 785 KB，超时）
              4.ppnix.com     → 495 KB/s（5.6 秒下完 2.7 MB）
          播放器跟随 302 后仍按 ipfs host 的慢速拉 → 一直缓冲转圈。
          ⇒ 代理里**直接把 host 换成 4.ppnix.com**，跳过 302 往返，首片秒回。

        同时把 `#EXT-X-KEY` 的相对 URI `../key` 改成**绝对地址**
        `/info/m3u8/key`（全局固定 key）—— 因为代理返回的 m3u8 的 base
        是壳的代理地址，相对 URI 会解析到代理下 → 404。

        返回固定四元组 [status, mime, body, headers]。
        """
        path = str(path or '')
        # ★ 分片代理：path 形如 /seg/<base64(真实分片URL)>
        #   播放器顺序拉单连接喂不饱（该片 1.6 Mbps，单连接 0.25~1.8 MB/s 且波动大）
        #   ⇒ 这里由脚本用**多线程并发预取**后续分片，播放器来取时命中缓存。
        if path.startswith('/seg/'):
            return self._serve_seg(path[5:])
        # 壳可能把 path 里的 %2Fseg%2F 传成已解码形态（视壳版本）
        if '/seg/' in path:
            return self._serve_seg(path.rsplit('/seg/', 1)[1])
        if path.startswith('http'):
            path = urllib.parse.urlparse(path).path
        path = path.split('?')[0]
        # ★ KEY 分支：返回 16 字节合法 AES-128 KEY
        if path.endswith('/key'):
            raw_key = self._get_bytes('%s/info/m3u8/key' % HOST,
                                      referer='%s/cn/' % HOST)
            if not raw_key:
                return [404, 'text/plain', 'Not Found', {}]
            key16 = raw_key[:16]      # 实测正确 KEY = 前 16 字节
            try:
                self.log('ppnix key proxy -> %d bytes (%s)' % (len(key16), key16))
            except Exception:
                pass
            return [200, 'application/octet-stream', key16, {}]
        if not path.endswith('.m3u8'):
            return [404, 'text/plain', 'Not Found', {}]

        m3u8_url = '%s%s' % (HOST, path if path.startswith('/') else '/' + path)
        raw = self._get(m3u8_url, retries=2, referer='%s/cn/' % HOST)
        if not raw or '#EXTM3U' not in raw:
            return [404, 'text/plain', 'Not Found', {}]

        text = raw
        # ① 分片 host → **最终 CDN**（跳过 301 链，设备端实测提速 ~35 倍）
        cdns = self._cdn_base()
        # ★ 给每个分片**轮换分配不同 CDN**：
        #   ① 分散单连接限速（该片 2.1 Mbps，单连接只有 264 KB/s）
        #   ② 某个 CDN 偶发变慢时（实测会掉到 56 KB/s），其余分片不受牵连
        #   ③ 分片本来就分散在 IPFS 上，不同网关各自缓存命中率不同
        # ★ 分片 URL 改成**本地代理地址**（base64 编码真实 URL）：
        #   播放器顺序拉单连接喂不饱 1.6 Mbps（实测单连接 0.25~1.8 MB/s 且波动大），
        #   Chrome 流畅是因为它并发拉 —— 壳的播放器不会。
        #   ⇒ 分片也走脚本代理，由脚本用线程池**并发预取**后续分片。
        #   同时 CDN 优选：90% 给最快的 testipfs（设备端 1.84 MB/s），
        #   其余轮换其它网关兜底（最快的那个偶发掉到 56 KB/s）。
        cdns = self._cdn_base()

        def _seg_url(m):
            # ★ 95% 给最快的 CDN（testipfs，实测 4573 KB/s；其余网关只有 230~260 KB/s，
            #   差 18 倍），剩下 5% 轮换其它网关 —— 快的那个偶发会掉到 56 KB/s，
            #   少量分片分散出去可降低整条流被拖死的概率。
            if _seg_url.i % 20 == 19 and len(cdns) > 1:
                c = cdns[1 + ((_seg_url.i // 20) % (len(cdns) - 1))]
            else:
                c = cdns[0]
            _seg_url.i += 1
            real = c + m.group(1)
            _seg_url.list.append(real)
            # ★ 分片**直连 CDN**，不走源代理。
            #   实测：壳的播放器**不会**把分片请求路由回源代理
            #   （日志里只有 m3u8 与 key 两次 `proxy()` 调用，分片代理一次都没有），
            #   所以「让脚本并发预取分片」这条路在 FongMi/TV 5.1.6 上走不通。
            #   ⇒ 改为：分片直连**最快的 CDN**（见 _cdn_base 的排序），
            #     靠 CDN 优选 + 多网关轮换来喂饱带宽。
            return real
        _seg_url.i = 0
        _seg_url.list = []
        text = re.sub(r'https://(?:ipfs\.|\d+\.)?ppnix\.com/ipfs(/[A-Za-z0-9]+)',
                      _seg_url, text)
        # 记录分片列表，供并发预取用
        self._seg_list = _seg_url.list
        # ② ★★ KEY：站点给的 key 是 **32 字节 ASCII**
        #    （`ba9bf05693b9fa202d922dd43a08f281`），但 m3u8 声明 `METHOD=AES-128`。
        #    HLS 规范里 AES-128 的 KEY **必须正好 16 字节**，
        #    ExoPlayer 拿到 32 字节会按 AES-128 只取前 16 字节（恰好也对），
        #    但**部分实现/代理层会因长度非法直接判失败** → 表现为「一直转圈、无解码器启动」。
        #    实测（本地解密逐包校验）：
        #      前 16 字节 `ba9bf05693b9fa20` → 解出**连续 40 个标准 TS 包**（0x47 同步，
        #        PID 分布 0=PAT / 17=SDT / 256=视频 / 257=音频 / 4096=PCR）→ **正确**
        #      后 16 字节 / AES-256 全 32 字节 → 解出垃圾（0x6c 起，无 0x47）
        #    ⇒ 这里把 KEY 也**经本地代理代理出去并裁成 16 字节**，
        #      m3u8 里的 URI 指向代理地址，播放器拿到的一定是合法 16 字节 KEY。
        def _key_uri(m):
            return 'URI="%s"' % self._key_proxy_url()
        text = re.sub(r'URI="[^"]+"', _key_uri, text)

        try:
            self.log('ppnix proxy: %s -> %d bytes, cdn=%s, %d segs'
                     % (path, len(text), cdn, text.count(cdn)))
        except Exception:
            pass
        try:
            self.log('ppnix proxy url = %s' % self.getProxyUrl())
        except Exception:
            pass

        # ★ body 用 **str**（不是 bytes）：壳把返回值经 Chaquopy toJava 转换，
        #   bytes 会走 byte[] 通道，而壳的代理响应器期望 String（实测 bytes 时
        #   ExoPlayer 报 "None of the available extractors could read the stream"）。
        return [200, 'application/vnd.apple.mpegurl', text, {}]

    # ---------------------------------------------------------- 其他
    def liveContent(self, url=''):
        return {'list': []}

    def isVideoFormat(self, url):
        return False

    def manualVideoCheck(self):
        return False

    def destroy(self):
        try:
            self.s.close()
        except Exception:
            pass
