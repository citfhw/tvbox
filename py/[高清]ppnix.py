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
#
# 2026-12-14 性能优化（对标 Chrome 直开 /cn/ 的流畅度；每项都有本地/实机依据）：
#   ① 所有串行请求统一走 self.s（Session 复用，省掉每请求一次 TCP+TLS 握手）；
#      分片是多线程并发拉的，改用 6 个 Session 的借还池（Session 非线程安全，
#      不能共用 self.s；也不能每次 requests.get 新建连接池，那样 keep-alive 全废）。
#   ② Referer 默认必带（调用方没给就补 {HOST}/cn/），不再有无 Referer 的裸请求。
#   ③ adblock=0 三处齐活：playerContent 两个分支 + 代理 m3u8 的响应头。
#   ④ KEY 恒 16 字节（/key 代理分支 + _key_proxy_url），满足 AES-128 规范。
#   ⑤ 分片 host 换 CDN：**默认 100% 给 testipfs**（实测 2.7MB/s，唯一跑满的），
#      替代网关只有 300KB/s 量级，轮换会周期性欠缓冲 ⇒ CDN_ROTATE_PCT 默认 0。
#   ⑥ 重试统一指数退避：_get / _get_bytes 都是 0.6·2ⁿ + jitter，最多 3 次。
#   ⑦ 新开关 USE_SEG_PROXY（默认 False）：分片也走 /proxy?path=/seg/<b64>，
#      由脚本并发预取。当前壳（FongMi/TV 5.1.6）不把分片请求路由回源代理，
#      开了就整条 404，所以默认关，只留给换壳/升版时 A/B；顺带修了预取占位事件
#      （避免预取和播放器重复拉同一片）与分片缓存上限（防整剧吃满内存）。
#
# 2026-12-14 二修：OK影视实机「连接超时」（movie_8339，雷电 5.1.6 实测日志）
#   proxy() 进入 → m3u8 0.92s/142521B 正常 → **卡在 _cdn_base() 的 301 探测 >20s**
#   （ipfs.ppnix.com 每跳 8s 超时）→ ExoPlayer 等不到 m3u8 → 「连接超时」。
#   ⇒ ⑧ CDN 列表改「静态优选立即返回 + 后台线程探测补充」，代理永不为探测让路；
#     ⑨ playerContent 已抓到的 m3u8 存进程内缓存（120s/4 条），代理直接复用，
#        不再为同一条 m3u8 拉两遍（少一次 142KB 慢请求，也少一次被风控的机会）。
# ============================================================================
import base64
import json
import queue
import threading
import random
import re
import sys
import time
import urllib.parse
try:
    import http.server as _http_server
    _HTTPD_CLASS = getattr(_http_server, 'ThreadingHTTPServer', None) or _http_server.HTTPServer
except Exception:  # pragma: no cover
    _HTTPD_CLASS = None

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

TIMEOUT = 8
PREFETCH_N = 6                  # 预取后续分片数
USE_PROXY = True            # True=走本地代理改写分片 host；False=直连原 m3u8
# ★ 实验开关（默认关）：分片也走脚本代理 + 线程池并发预取。
#   2026-12-01 实机结论是「壳不把分片请求路由回源代理」，所以默认给**直连 CDN**；
#   本开关用于以后换壳/换版本时 A/B 验证（开了才用 /proxy?path=/seg/<b64> 那套）。
#   开之前务必确认：分片请求回来了才有效，否则整条流 404。
USE_SEG_PROXY = False
SEG_CACHE_MAX = 96              # 分片缓存上限（片数），防止整剧缓存吃满电视内存
# ★ 分片 CDN 静态优选表（**顺序即优先级**；2026-12-14 雷电模拟器实测同一分片 1.77MB）：
#   testipfs.cftest6.cn   0.64s → 2767 KB/s ← 唯一稳定跑满的（播放码率约 300 KB/s）
#   nft.66-six.com        4.86s →  363 KB/s ← 只够"刚好实时"，不能当主力
#   gateway.pinata.cloud  5.85s →  302 KB/s ← 同上
#   cf-ipfs-gateway.infra.goldsky.com       ~300 KB/s
#   ⚠ 4.ppnix.com / ipfs.ppnix.com 实测对部分 CID 只回 **239B 假响应**（HTML 错误页）
#     或 13 KB/s → **已从列表移除**，否则分片会被写死成坏链（黑屏/卡死）。
CDN_STATIC = (
    'https://testipfs.cftest6.cn/ipfs/',
    'https://nft.66-six.com/ipfs/',
    'https://gateway.pinata.cloud/ipfs/',
    'https://cf-ipfs-gateway.infra.goldsky.com/ipfs/',
)
CDN_PROBE_BG = True             # 后台探测站点 301 链（只追加网关，永不阻塞播放）
# ★ 分片轮换比例（百分比）。**默认 0＝全部走 cdns[0]（testipfs）**：
#   实测替代网关只有 300~363 KB/s，而该片码率约 300 KB/s —— 轮换过去只会
#   制造周期性卡顿（每 10 片有 1 片用实时速度下载，缓冲必掉）。
#   想 A/B 时再调 5/10；站点换网关且实测替代网速 ≥ 2× 码率时才可以放大。
CDN_ROTATE_PCT = 0
M3U8_CACHE_TTL = 120            # m3u8 进程内缓存秒数（同一片重播/重进不用再拉）
PAGE_SIZE = 24                   # 站点固定 24 条/页（实测）
# ★ 分类/首页 HTML 进程缓存：壳切 tab 会**重新调 categoryContent**，
#   而 6 个首页板块共用**同一张首页**（34KB）—— 原先每切一个板块就重拉一次，
#   设备端实测单次 0.7~1.5s，切 6 个板块白等 4~8s。
#   TTL 内复用同一份正文（解析只几毫秒，瓶颈全在网络）。
PAGE_CACHE_TTL = 120
PAGE_CACHE_MAX = 12              # 最多缓存页面数（分类页 + 首页 + 详情，超出丢最旧）
# ★ 榜单块（本月/电影/电视剧排行榜）在站点侧**只有文字、没有封面**，靠同页海报补能补到
#   11/16、11/16、6/16；剩下几张用**详情页首图**补，但放后台线程 + 每进程总预算，
#   绝不拖慢列表返回（用户要的是切 tab 快，不是同步等 10 张图）。
# ★ 启动后后台预热「电影 / 电视剧」第 1 页：用户切这两个 tab 时（通常 >3s 之后）
#   直接命中页面缓存。仅 2 个请求（各 20~27KB），失败静默，绝不阻塞首页返回。
WARM_CATS_BG = True
COVER_FILL_BG = True
# 3 个榜单缺图合计约 25 张（本月 5 / 电影榜 5 / 电视剧榜 10）→ 30 够全覆盖；
# 串行 + 0.15s 间隔（≈0.6 req/s、单张 ~10KB），只为不在榜单 tab 里长期留占位。
COVER_FILL_MAX = 30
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
# ★ 榜单块（首页「本月排行榜 / 电影排行榜 / 电视剧排行榜」）是**纯文字排行**，没有封面：
#   <li><span>1</span><h2><a href="/cn/movie/9331.html" title="泥面人">泥面人</a></h2><time>2026-11-29</time></li>
#   与海报网格不同结构 → _RE_ITEM（要求 a.thumbnail + img）一条都匹配不到，
#   实机表现就是这 3 个 tab **全空**（2026-12-14 实测 0 条）。这里按「序号+日期」单独解析。
_RE_RANK = re.compile(
    r'<li>\s*<span>(?P<rank>\d+)</span>\s*<h2>\s*'
    r'<a href="(?P<url>/(?:cn/|tw/)?(?P<kind>movie|tv)/(?P<id>\d+)\.html)"[^>]*>(?P<name>[^<]*)</a>'
    r'\s*</h2>(?:\s*<time>(?P<date>[^<]*)</time>)?',
    re.S)
_RE_PAGECNT = re.compile(r'class="next-page"><a href="[^"]*">下一页</a></li>'
                         r'<li><a href="[^"]*">尾页</a></li>')
_RE_TAIL = re.compile(r'尾页</a></li>')
_RE_PAGE_MAX = re.compile(r'<li><a href="[^"]*">尾页</a></li>')


class _PpnixEmbeddedProxy(object):
    """脚本自带的最小 HTTP 代理（MisaTV 等不把 do=py 路由到脚本 proxy() 的宿主）。

    只做一件事：把 `/proxy*` 请求的 `path=` 交给 `spider._serve_m3u8(path)`，
    把返回的 [status, mime, body, headers] 原样写成 HTTP 响应。
    在 playerContent 返回 127.0.0.1 地址后，MisaTV 会保留 --hold 常驻进程，
    这个线程（daemon）就能继续为播放器提供改写好分片 host / 裁好 KEY 的 m3u8。
    """

    def __init__(self, spider):
        self.spider = spider
        self.base = ""
        self._server = None

    def start(self):
        if self.base:
            return self.base
        if _HTTPD_CLASS is None:
            return ""
        owner = self

        class _Handler(_http_server.BaseHTTPRequestHandler):
            def log_message(self, *args):
                pass

            def _send(self, status, mime, body, extra=None):
                if isinstance(body, str):
                    data = body.encode("utf-8")
                else:
                    data = bytes(body or b"")
                try:
                    self.send_response(int(status))
                    self.send_header("Content-Type", mime or "application/octet-stream")
                    self.send_header("Content-Length", str(len(data)))
                    self.send_header("Access-Control-Allow-Origin", "*")
                    for k, v in (extra or {}).items():
                        if k and v is not None and str(k).lower() != "content-length":
                            self.send_header(str(k), str(v))
                    self.end_headers()
                    if self.command != "HEAD" and data:
                        self.wfile.write(data)
                except Exception:
                    pass

            def _handle(self):
                sp = owner.spider
                try:
                    u = urllib.parse.urlsplit(self.path)
                    q = urllib.parse.parse_qs(u.query)
                    path = (q.get("path") or q.get("data") or [""])[0]
                    if u.path.startswith("/proxy.key") or (not path and "key" in u.path):
                        path = "/info/m3u8/key"
                    if not path:
                        return self._send(400, "text/plain", "missing path", {})
                    res = sp._serve_m3u8(path)
                    status, mime, body, extra = (list(res) + [None, None, None, None])[:4]
                    return self._send(status, mime, body, extra if isinstance(extra, dict) else {})
                except Exception:
                    return self._send(502, "text/plain", "proxy error", {})

            def do_GET(self):
                return self._handle()

            def do_HEAD(self):
                return self._handle()

        try:
            srv = _HTTPD_CLASS(("127.0.0.1", 0), _Handler)
            srv.daemon_threads = True
            t = threading.Thread(target=srv.serve_forever, name="ppnix-embed-proxy",
                                 daemon=True)
            t.start()
            self._server = srv
            self.base = "http://127.0.0.1:%d/proxy" % srv.server_address[1]
            return self.base
        except Exception:
            return ""


class Spider(BaseSpider):

    # ------------------------------------------------------------ 网络
    def _get(self, url, retries=2, referer=None, timeout=TIMEOUT):
        """带 UA 轮换 + 指数退避重试的 GET（统一走 self.s，复用 TCP/TLS）。返回 str 或 None。

        ★ 2026-12-14：全部请求都走 `self.s`（requests.Session）而不是模块级
          `requests.get` —— 后者每次都新建连接池，等于每请求一次 TCP+TLS 握手，
          m3u8/详情/分类是同一 origin，握手开销纯浪费。本机 A/B 实测（同 origin
          3 个串行请求，5 轮取中位数）：裸请求 4.89s → Session 3.10s（-37%，
          单请求省约 0.6s）。
        ★ Referer **默认必带**（站点 / info 接口对无 Referer 的嵌入式请求会限流/挑战）：
          调用方没给时用站点首页 `{HOST}/cn/`，不再出现"裸请求"。
        """
        last = None
        for attempt in range(retries + 1):
            t_a = time.time()
            try:
                hd = {
                    'User-Agent': UA_POOL[attempt % len(UA_POOL)],
                    'Accept': 'text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8',
                    'Accept-Language': 'zh-CN,zh;q=0.9,en;q=0.8',
                    'Accept-Encoding': 'gzip, deflate',
                }
                # ★ Referer 不再"可选"：缺省补站点首页，避免被当爬虫挑战
                hd['Referer'] = referer or ('%s/%s/' % (HOST, LANG))
                r = self.s.get(url, headers=hd, timeout=timeout, allow_redirects=True)
                if r.status_code == 200:
                    r.encoding = r.apparent_encoding or 'utf-8'
                    return r.text
                last = 'HTTP %s' % r.status_code
            except Exception as e:
                last = repr(e)
            try:
                # 每次失败都留痕：换集慢时能看出是"单次慢"还是"重试了"
                self.log('ppnix _get fail #%d %.2fs %s -> %s'
                         % (attempt, time.time() - t_a, url[-46:], last))
            except Exception:
                pass
            if attempt < retries:
                # 指数退避：0.6·2ⁿ + jitter，n 从 0 开始（0.6s / 1.2s / 2.4s）
                backoff = 0.6 * (2 ** attempt) + random.random() * 0.8
                time.sleep(backoff)
        self._last_err = last
        return None

    # ------------------------------------------------ 页面缓存（切 tab 提速）
    def _page(self, url, referer=None, retries=2):
        """取页面 HTML，带 TTL 进程缓存。

        ★ 为什么：壳切 tab 会重新调 `categoryContent`，而 6 个首页板块 tab
          共用**同一张首页**（`home_movie_now` … `home_tv_rank`）。原先每个都
          `_get` 一次 ⇒ 切 6 个板块 = 6 次 34KB 请求（设备端单次 0.7~1.5s）。
          命中缓存后同一批 tab 只 1 次网络，其余 <10ms。
        ★ 只缓存 200 且非空：失败不写，避免把风控页钉住 2 分钟。
        """
        if not hasattr(self, '_pcache'):
            self._pcache = {}
        now = time.time()
        hit = self._pcache.get(url)
        if hit and (now - hit[0]) < PAGE_CACHE_TTL:
            try:
                self.log('ppnix page cache hit %.1fs %s' % (now - hit[0], url[-46:]))
            except Exception:
                pass
            return hit[1]
        html = self._get(url, retries=retries, referer=referer)
        if html:
            if len(self._pcache) >= PAGE_CACHE_MAX:
                try:
                    self._pcache.pop(min(self._pcache.items(), key=lambda kv: kv[1][0])[0], None)
                except Exception:
                    self._pcache.clear()
            self._pcache[url] = (now, html)
        return html

    def _get_bytes(self, url, referer=None, retries=2):
        """取二进制（KEY/分片）：同样走 Session + 指数退避重试。

        ★ 2026-12-14：原实现只试 1 次、失败直接 None —— KEY 这种 32 字节的小请求
          偶发一次抖动就整条流黑屏，代价极不对称，所以补上和 `_get` 一致的退避重试。
        """
        last = None
        for attempt in range(retries + 1):
            try:
                hd = {
                    'User-Agent': UA_POOL[attempt % len(UA_POOL)],
                    'Accept': '*/*',
                    'Accept-Language': 'zh-CN,zh;q=0.9',
                    'Accept-Encoding': 'identity',   # 二进制不要压缩
                }
                hd['Referer'] = referer or ('%s/%s/' % (HOST, LANG))
                r = self.s.get(url, headers=hd, timeout=TIMEOUT, allow_redirects=True)
                if r.status_code == 200:
                    return r.content
                last = 'HTTP %s' % r.status_code
            except Exception as e:
                last = repr(e)
            if attempt < retries:
                time.sleep(0.6 * (2 ** attempt) + random.random() * 0.8)
        self._last_err = last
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
        # 榜单块：无封面，备注放「NO.x · 日期」，封面由调用方用同页缩略图补（_pic_map）
        for m in _RE_RANK.finditer(html or ''):
            url = m.group('url')
            vid = '%s_%s' % (m.group('kind'), m.group('id'))
            if vid in seen:
                continue
            seen.add(vid)
            date = (m.group('date') or '').strip()
            out.append({
                'vod_id': vid,
                'vod_name': self._strip(m.group('name')),
                'vod_pic': '',
                'vod_remarks': ('NO.%s' % m.group('rank')) + (' · %s' % date if date else ''),
                '_url': url,
                '_kind': m.group('kind'),
            })
        return out

    def _pic_map(self, html):
        """首页同页「id→封面」映射：榜单块只有文字，用它把封面补齐（零额外请求）。"""
        try:
            return {it['vod_id']: it['vod_pic']
                    for it in self._parse_items(html or '') if it.get('vod_pic')}
        except Exception:
            return {}

    @staticmethod
    def _cover_of(html):
        """详情页封面：`<header class="product-header"><img src=… class="thumb">`（实测）。"""
        m = re.search(r'<header class="product-header">\s*<img[^>]*src="([^"]+)"', html or '')
        if m:
            return m.group(1)
        m = re.search(r'<img[^>]+src="(https://img\.meituan\.net/[^"]+)"', html or '')
        return m.group(1) if m else ''

    def _warm_cats_bg(self):
        """后台预热两个大类的第 1 页（页面缓存），让「电影/电视剧」首次点击也秒开。

        ★ 只预热**默认筛选**（用户最常点的那种形态：点 tab 不动筛选）。
        ★ 与补封面共用「一次一个线程」的思路：各自独立线程、串行、0.2s 间隔。
        """
        if not WARM_CATS_BG or getattr(self, '_warm_running', False):
            return
        self._warm_running = True

        def _work():
            try:
                for tid in ('movie', 'tv'):
                    try:
                        self._page(self._cat_url(tid, '', '', '', '', 1),
                                   referer='%s/%s/' % (HOST, LANG))
                    except Exception:
                        pass
                    time.sleep(0.2)
                try:
                    self.log('ppnix warm cats done')
                except Exception:
                    pass
            finally:
                self._warm_running = False

        try:
            threading.Thread(target=_work, name='ppnix-warm').start()
        except Exception:
            self._warm_running = False

    def _cover_fill_bg(self, items):
        """后台补齐「榜单块缺封面」的条目：队列 + 单线程排空、串行、有预算、失败静默。

        ★ 为什么不 join：用户要的是「切 tab 立刻出数据」。缺图的只有 3 个榜单 tab
          （站点侧本身就是纯文字排行，合计约 25 张），补图放后台，结果写 `_piccache`，
          下次进同一 tab 直接补齐；列表首次返回时间不受影响。
        ★ 为什么要队列：连点几个榜单 tab 时，若每批都直接 `return`（旧写法用
          `_cover_running` 挡），后到的批次会被**丢掉**（实测 3 个 tab 只补了 1 个）。
        """
        if not COVER_FILL_BG:
            return
        if not hasattr(self, '_cover_pending'):
            self._cover_pending = {}
        if not hasattr(self, '_piccache'):
            self._piccache = {}
        # 快照 (vid → 绝对 URL)：categoryContent 紧接着会 `it.pop('_url')`，
        # 后台线程再取就是 KeyError（实测只补成 1/10）。
        for it in items:
            if it.get('vod_pic'):
                continue
            u = it.get('_url') or ''
            if not u:
                continue
            vid = it.get('vod_id')
            if not vid or self._piccache.get(vid):
                continue
            if not u.startswith('http'):
                u = HOST + ('' if u.startswith('/') else '/') + u
            self._cover_pending[vid] = u
        if not self._cover_pending or getattr(self, '_cover_running', False):
            return
        if getattr(self, '_cover_left', COVER_FILL_MAX) <= 0:
            self._cover_pending.clear()
            return
        self._cover_running = True
        try:
            self.log('ppnix cover fill bg: %d 张' % len(self._cover_pending))
        except Exception:
            pass

        def _work():
            try:
                left = getattr(self, '_cover_left', COVER_FILL_MAX)
                while self._cover_pending and left > 0:
                    vid, u = self._cover_pending.popitem()
                    if self._piccache.get(vid):
                        continue
                    left -= 1
                    try:
                        # ★ 用 `_get` 而不是 `_page`：补封面是一次性请求，
                        #   走页面缓存会挤掉 tab 的 12 个坑（PAGE_CACHE_MAX），
                        #   等于拿「切 tab 秒开」去换一张图，不划算。
                        pic = self._cover_of(self._get(u, retries=1,
                                                      referer='%s/%s/' % (HOST, LANG)))
                        if pic:
                            self._piccache[vid] = pic
                    except Exception:
                        pass
                    time.sleep(0.15)      # 串行 + 间隔，别把站端当靶子
                self._cover_left = left
            finally:
                self._cover_running = False

        try:
            threading.Thread(target=_work, name='ppnix-cover').start()
        except Exception:
            self._cover_running = False
        except Exception:
            self._cover_running = False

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
        html = self._page('%s/%s/' % (HOST, LANG), referer='%s/%s/' % (HOST, LANG))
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
        # 榜单块无封面：用同页海报网格补齐（一次解析，零额外请求）
        pic_map = None
        out = []
        for hid, title in HOME_SECTIONS.items():
            for it in blocks.get(title, []):
                v = dict(it)                      # 先保留 _url，供后台补封面
                v['vod_remarks'] = (v.get('vod_remarks') or '')
                if not v.get('vod_pic'):
                    if pic_map is None:
                        pic_map = self._pic_map(html)
                    v['vod_pic'] = (pic_map.get(v.get('vod_id'))
                                    or getattr(self, '_piccache', {}).get(v.get('vod_id'), ''))
                out.append(v)
        # ★★ 榜单缺图**必须在首页阶段**就开始后台补（2026-12-14 实机定论）：
        #   壳会缓存各 tab 的内容，回访榜单 tab **不会**再调 categoryContent
        #   （21:13 日志：回切后 0 条新请求）→ 在榜单 tab 里补等于白补。
        #   首页比榜单先加载，此刻排队补好，用户点进榜单时 _piccache 已就绪。
        self._warm_cats_bg()      # 预热 电影/电视剧 第 1 页（首点 tab 也秒开）
        self._cover_fill_bg(out)
        for v in out:
            v.pop('_url', None)
            v.pop('_kind', None)
        return {'list': out}

    # ---------------------------------------------------------- 分类
    def categoryContent(self, tid, pg, filter, extend):
        extend = extend or {}
        pg = int(pg or 1)

        # 首页板块 tab：站点编辑的固定列表（本身**不可**按类型/国家/年代筛）
        if tid in HOME_SECTIONS:
            picked = any((extend.get(k) or '') for k in ('genre', 'area', 'year', 'by'))
            if not picked:
                html = self._page('%s/%s/' % (HOST, LANG), referer='%s/%s/' % (HOST, LANG))
                if not html:
                    return {'list': [], 'page': pg, 'pagecount': 1, 'limit': PAGE_SIZE}
                title = HOME_SECTIONS[tid]
                parts = re.split(r'<h3>(.*?)</h3>', html)
                items = []
                for i in range(1, len(parts) - 1, 2):
                    if self._strip(parts[i]) == title:
                        items = self._parse_items(parts[i + 1])
                        break
                # ★ 3 个排行榜块是纯文字（无 img）→ 用同一页海报网格的 id→封面补齐，
                #   零额外请求；补不到就留空（壳显示占位图），至少条目能点开。
                if any(not it.get('vod_pic') for it in items):
                    pic_map = self._pic_map(html)
                    cached = getattr(self, '_piccache', {})
                    for it in items:
                        if not it.get('vod_pic'):
                            it['vod_pic'] = pic_map.get(it['vod_id']) or cached.get(it['vod_id'], '')
                    # 仍缺的（站点榜单只有文字、同页也没海报）→ 后台补，列表照常立刻返回
                    self._cover_fill_bg(items)
                for it in items:
                    it.pop('_url', None)
                    it.pop('_kind', None)
                return {'list': items, 'page': pg, 'pagecount': 1, 'limit': PAGE_SIZE}
            # 用户确实选了筛选条件 → 退化为对应大类分类页（板块原始列表恒为固定 20 条）
            #   电影类板块（正在上映/本月榜/热门电影/电影榜）→ movie；电视剧两板块 → tv
            tid = 'tv' if 'tv' in tid else 'movie'

        if tid not in ('movie', 'tv'):
            tid = 'movie'
        genre = extend.get('genre') or ''
        area = extend.get('area') or ''
        year = extend.get('year') or ''
        by = extend.get('by') or ''

        url = self._cat_url(tid, genre, area, year, by, pg)
        html = self._page(url, referer='%s/%s/' % (HOST, LANG))
        if not html:
            # 退一步：去掉筛选重试一次
            html = self._page(self._cat_url(tid, '', '', '', '', pg),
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
        html = self._page(url, retries=3, referer='%s/%s/' % (HOST, LANG))

        if not html or 'product-title' not in html:
            # 风控拦住 → 用搜索页兜底拼基础信息
            return self._detail_fallback(kind, num)

        # 内联脚本变量：classid / infoid / sub / m3u8
        # ★ 站点实测用单引号（m3u8=['1080P']），2026-12-14 起双引号也兼容
        #   （模板换写法时不会静默退化成只有 1 集）。
        mv = re.search(r'm3u8\s*=\s*\[(.*?)\]', html, re.S)
        params = []
        if mv:
            params = re.findall(r"""['"]([^'"]*)['"]""", mv.group(1))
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
        t_pc = time.time()
        html = self._get(m3u8_url, retries=2, referer=referer)
        try:
            # ★ 换集耗时全在这一行：pc 拿到 m3u8 之前播放器是黑屏（代理只在 pc 返回后才被调）
            self.log('ppnix playerContent %s %.2fs %dB ok=%s err=%s'
                     % (param, time.time() - t_pc, len(html or ''),
                        bool(html and '#EXTM3U' in html), getattr(self, '_last_err', None)))
        except Exception:
            pass
        if not html or '#EXTM3U' not in html:
            # ★ 回落分支也必须带 adblock:0（2026-12-14 单测补）：只要返回里有 adblock 字段
            #   壳就不套自己的 /m3u8.m3u8 过滤代理，否则这条"兜底直链"反而被改写坏。
            return {'parse': 0, 'url': m3u8_url, 'adblock': 0,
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
        # ★ 缓存 m3u8 正文：代理里直接复用，不再为同一条 URL 拉第二遍
        self._m3u8_put('/info/m3u8/%s/%s.m3u8' % (num, urllib.parse.quote(param)), html)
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
    def _host_do_py_available(self, raw):
        """探测宿主 `getProxyUrl()` 的 `/proxy?do=py` 是否真会路由到脚本 proxy()。

        MisaTV 的中继 relay 占 9978，但 `do=py` 未实现（立即回 400 +「未实现」文案），
        带 `path=`/`data=` 的请求不会回调本脚本 → 不能把播放地址指向它。
        ★ 判定：404/405/501 或 400+「未实现」→ 不可用；连接被拒（宿主代理未起）→
          不可用（走内嵌代理）；**仅连接/读取超时**保守当作可用（既有壳可能在单线程
          排队回调脚本，此时不能破坏原路径）。
        """
        import http.client as _hc
        import socket as _sk
        try:
            u = urllib.parse.urlsplit(raw)
            host = u.hostname or '127.0.0.1'
            port = u.port or (443 if u.scheme == 'https' else 80)
            q = (u.query + '&') if u.query else ''
            q += urllib.parse.urlencode([("path", "/__ping__")])
            path = (u.path or '/proxy') + '?' + q
            conn = (_hc.HTTPSConnection(host, port, timeout=0.5)
                    if u.scheme == 'https' else _hc.HTTPConnection(host, port, timeout=0.5))
        except Exception:
            return False
        try:
            # ★ 连接阶段超时/被拒 = 端口没监听（Windows 对未监听端口常挂满 connect 超时）→ 不可用；
            #   已连上但响应阶段超时 = 宿主可能在单线程排队回调脚本 → 保守当作可用。
            try:
                conn.connect()
            except Exception:
                return False
            try:
                conn.request('GET', path, headers={'User-Agent': UA})
                resp = conn.getresponse()
                st = int(resp.status)
                body = resp.read(256) or b''
            except (_sk.timeout, TimeoutError):
                return True
            except Exception:
                return True
        finally:
            try:
                conn.close()
            except Exception:
                pass
        if st in (404, 405, 501):
            return False
        if st == 400 and (b"\xe6\x9c\xaa\xe5\xae\x9e\xe7\x8e\xb0" in body
                          or b"not implemented" in body.lower()):
            return False
        return True

    def _host_proxy_base(self):
        """宿主可用 do=py 代理基址（带 ?do=py）；不可用返回 ''。"""
        now = time.time()
        hit = getattr(self, '_hpb', None)
        if hit and hit[1] > now:
            return hit[0]
        raw = ''
        try:
            raw = (self.getProxyUrl() or '').strip()
        except Exception:
            raw = ''
        ok = bool(raw) and raw.startswith('http') and len(raw) <= 300 \
            and self._host_do_py_available(raw)
        base = raw if ok else ''
        self._hpb = (base, now + (180 if base else 30))
        return base

    def _ensure_embedded_proxy(self):
        try:
            emb = getattr(self, '_emb_proxy', None)
            if emb is None:
                emb = _PpnixEmbeddedProxy(self)
                self._emb_proxy = emb
            return emb.start()
        except Exception:
            return ''

    def _proxy_base_url(self):
        """本地代理根地址（以 /proxy 结尾）：宿主 do=py 优先，其次脚本内嵌代理。"""
        host = self._host_proxy_base()
        if host:
            return host
        return self._ensure_embedded_proxy()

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
            base = self._proxy_base_url()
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
        try:
            self.log('ppnix proxy IN t=%.2f %s' % (time.time(), path))
        except Exception:
            pass
        return self._serve_m3u8(path)

    def localProxy(self, param):
        """TVBoxOS / Box 壳的代理入口（`proxyLocal`），与 `proxy` 同逻辑。"""
        return self.proxy(param)

    def _cdn_base(self):
        """分片 CDN 列表：**立即返回静态优选**，站点探测放后台（2026-12-14 二修）。

        ★ 实机根因（雷电 OK影视 5.1.6，movie_8339，20:31 日志）：
          `proxy()` 进入 → m3u8 **0.92s / 142521B 已拿到** → **卡在本函数**，
          20s+ 后播放器报「连接超时」。原实现**同步**跑 4 跳 301 探测，
          每跳 `timeout=8`，`ipfs.ppnix.com` 一跳超时就 8s，累计可达 20~32s，
          而播放器等 m3u8 的耐心只有几秒。
        ★ IPFS 分片只认 CID，**任何网关都能取** —— 不需要站点 301 链也能播。
          ⇒ 顺序即优先级直接用 `CDN_STATIC`；探测结果只"追加"到尾部，供以后用。
        """
        if not getattr(self, '_cdns', None):
            self._cdns = list(CDN_STATIC)
            try:
                self.log('ppnix cdns(static) = %s' % list(self._cdns))
            except Exception:
                pass
            if CDN_PROBE_BG:
                try:
                    threading.Thread(target=self._cdn_probe, name='ppnix-cdn',
                                     daemon=True).start()
                except Exception:
                    pass
        return self._cdns

    def _cdn_probe(self):
        """后台探测站点 301 链，把新网关**追加**到列表尾部（永不阻塞播放）。

        ★ 用**独立 Session**：`requests.Session` 非线程安全，借 `self.s` 会和
          播放线程的 m3u8 / KEY 请求抢同一个连接池（串包或抛异常）。
        ★ 全程 `timeout=4`、最多 3 跳，失败安静退出 —— 探测只做"锦上添花"。
        """
        s = None
        try:
            s = requests.Session()
            s.headers.update({'User-Agent': UA,
                              'Referer': '%s/%s/' % (HOST, LANG)})
            r = s.get('%s/info/m3u8/1/1080P.m3u8' % HOST, timeout=4,
                      allow_redirects=True)
            cid = ''
            if r.status_code == 200:
                for line in r.text.split('\n'):
                    line = line.strip()
                    if line.startswith('https://') and '/ipfs/' in line:
                        cid = line.rsplit('/', 1)[-1]
                        break
            if not cid:
                return
            url = 'https://ipfs.ppnix.com/ipfs/%s' % cid
            for _ in range(3):
                r = s.get(url, timeout=4, allow_redirects=False)
                if r.status_code not in (301, 302, 307, 308):
                    break
                loc = r.headers.get('Location') or ''
                if not loc:
                    break
                url = urllib.parse.urljoin(url, loc)
                host = urllib.parse.urlparse(url).netloc
                if host and '/ipfs/' in url:
                    c = 'https://%s/ipfs/' % host
                    if c not in self._cdns:
                        self._cdns.append(c)
            try:
                self.log('ppnix cdn probe ok, total=%d' % len(self._cdns))
            except Exception:
                pass
        except Exception:
            pass
        finally:
            if s is not None:
                try:
                    s.close()
                except Exception:
                    pass

    def _key_proxy_url(self):
        """KEY 的代理地址（返回 16 字节合法 AES-128 KEY）。

        站点 `/info/m3u8/key` 给的是 **32 字节 ASCII**；HLS 规范要求 AES-128 的 KEY
        正好 16 字节。实测「前 16 字节」才是正确 KEY（解出连续标准 TS 包），
        所以这里把 KEY 截成 16 字节再吐给播放器，从根上避免长度非法导致的解密失败。
        """
        try:
            base = self._proxy_base_url()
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
            base = self._proxy_base_url()
        except Exception:
            base = ''
        if not base:
            return ''
        # 去掉 .m3u8 后缀，统一用 /proxy
        return re.sub(r'/proxy\.m3u8(\?|$)', r'/proxy\1', base)

    def _seg_cache(self):
        """分片缓存表（进程内）。仅 USE_SEG_PROXY=True 时才会被真正读写。"""
        if not hasattr(self, '_segc'):
            self._segc = {}
        return self._segc

    def _seg_put(self, url, data):
        """写分片缓存并做上限裁剪（只裁数据项，不碰 '#lock' 事件）。"""
        cache = self._seg_cache()
        cache[url] = data
        if len(cache) > SEG_CACHE_MAX + 32:
            for k in list(cache.keys()):
                if len(cache) <= SEG_CACHE_MAX:
                    break
                if not k.endswith('#lock'):
                    cache.pop(k, None)

    def _seg_pool(self):
        """分片下载用的 Session 池（6 个）。

        ★ 2026-12-14：分片是**多线程并发**拉的，`requests.Session` 本身不是线程安全的，
          所以不能直接用 self.s；但每次 `requests.get` 又等于每次新建连接池、丢掉
          keep-alive。折中：固定 6 个 Session 放队列里借还，线程各用各的、跨请求复用连接。
        """
        pool = getattr(self, '_segp', None)
        if pool is None:
            pool = queue.Queue()
            for _ in range(6):
                s = requests.Session()
                s.headers.update({'User-Agent': UA, 'Accept': '*/*',
                                  'Accept-Encoding': 'identity',
                                  })
                pool.put(s)
            self._segp = pool
        return pool

    def _seg_fetch(self, url):
        """下载一个分片（多线程调用）。失败返回 None。"""
        pool = self._seg_pool()
        try:
            s = pool.get(timeout=5)
        except Exception:
            s = None
        if s is None:
            return None
        ok = False
        try:
            r = s.get(url, timeout=25, allow_redirects=True)
            if r.status_code == 200 and len(r.content) > 1024:
                ok = True
                return r.content
        except Exception:
            pass
        finally:
            if ok:
                try:
                    pool.put(s)
                except Exception:
                    pass
            else:
                # 出错就丢掉这条连接，换新的，避免坏连接一直借出去
                try:
                    s.close()
                except Exception:
                    pass
                try:
                    ns = requests.Session()
                    ns.headers.update({'User-Agent': UA, 'Accept': '*/*',
                                       'Accept-Encoding': 'identity',
                                       })
                    pool.put(ns)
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
                self._seg_put(url, hit)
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
            # ★ 占位事件：播放器同时来取同一片时，_serve_seg 会等这次下载，
            #   避免「预取在拉 + 播放器自己又拉一遍」的重复流量。
            evt = threading.Event()
            cache[u + '#lock'] = evt
            try:
                d = self._seg_fetch(u)
                if d is not None:
                    self._seg_put(u, d)
            except Exception:
                pass
            finally:
                cache.pop(u + '#lock', None)
                try:
                    evt.set()
                except Exception:
                    pass
                try:
                    pf.remove(u)
                except Exception:
                    pass

        for u in todo:
            t = threading.Thread(target=_work, args=(u,), daemon=True)
            t.start()

    def _m3u8_cache(self):
        """m3u8 正文进程内缓存 {path: (ts, text)}（2026-12-14 二修⑨）。

        ★ 为什么缓存：`playerContent` 为了判断"能不能播"已经拉过一次 m3u8，
          代理里再拉一遍等于同一条 142KB 请求做两次 —— 慢一倍、也多一次被
          站点限流/挑战的机会。实机日志：playerContent 1.4s + 代理 0.9s，
          两次都是同一 URL。
        """
        if not hasattr(self, '_m3u8c'):
            self._m3u8c = {}
        return self._m3u8c

    def _m3u8_put(self, path, text):
        c = self._m3u8_cache()
        c[path] = (time.time(), text)
        if len(c) > 4:
            for k in sorted(c, key=lambda x: c[x][0])[:-4]:
                c.pop(k, None)

    def _m3u8_get(self, path, ttl=M3U8_CACHE_TTL):
        v = self._m3u8_cache().get(path)
        if v and (time.time() - v[0]) <= ttl:
            return v[1]
        return None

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
        t0 = time.time()
        raw = self._m3u8_get(path)
        if raw is None:
            raw = self._get(m3u8_url, retries=2, referer='%s/cn/' % HOST)
            if raw and '#EXTM3U' in raw:
                self._m3u8_put(path, raw)
        else:
            try:
                self.log('ppnix m3u8 cache hit %s' % path)
            except Exception:
                pass
        try:
            self.log('ppnix m3u8 %.2fs %dB ok=%s'
                     % (time.time() - t0, len(raw or ''), bool(raw and '#EXTM3U' in raw)))
        except Exception:
            pass
        if not raw or '#EXTM3U' not in raw:
            return [404, 'text/plain', 'Not Found', {}]

        text = raw
        # ① 分片 host → **最终 CDN**（静态优选，立即返回；探测在后台）
        cdns = self._cdn_base()
        try:
            self.log('ppnix cdn %.2fs total=%.2fs' % (time.time() - t0, time.time() - t0))
        except Exception:
            pass
        # ★ 每个分片**轮换分配 CDN**：分散单连接限速（该片 2.1 Mbps，单连接只有
        #   264 KB/s），某个网关偶发掉速（实测 56 KB/s）时其余分片不受牵连。
        #   默认**直连 CDN**（USE_SEG_PROXY=False）：壳不把分片请求路由回源代理，
        #   包成 /seg/ 反而 404；CDN 优选 + 90/10 轮换已够喂饱带宽。

        def _seg_url(m):
            # ★ 默认 **全部给 cdns[0]（testipfs）**：实测它是唯一稳定跑满的网关
            #   （2.7 MB/s，片码率约 300 KB/s，留 9 倍余量）；替代网关只有
            #   300~363 KB/s，轮换过去等于每隔几片就欠一次缓冲。
            #   需要 A/B 时把 CDN_ROTATE_PCT 调到 5/10（每 step 片里最后 1 片分给其它网关）。
            #   注意**第 0 片永远给 cdns[0]**：首片落慢网关＝起播多等几秒（黑屏）。
            step = (100 // CDN_ROTATE_PCT) if CDN_ROTATE_PCT > 0 else 0
            if step and len(cdns) > 1 and (_seg_url.i % step) == step - 1:
                c = cdns[1 + ((_seg_url.i // step) % (len(cdns) - 1))]
            else:
                c = cdns[0]
            _seg_url.i += 1
            real = c + m.group(1)
            _seg_url.list.append(real)
            # ★ 默认：分片**直连 CDN**，不走源代理。
            #   实测（2026-12-01，FongMi/TV 5.1.6）：壳的播放器**不会**把分片请求
            #   路由回源代理（日志里只有 m3u8 与 key 两次 `proxy()` 调用），
            #   所以「让脚本并发预取分片」这条路在当前壳上走不通。
            #   ⇒ 分片直连**最快的 CDN**（见 _cdn_base 的排序），靠 CDN 优选 + 轮换喂饱带宽。
            #
            # ★ 可选（USE_SEG_PROXY=True，实验）：把分片也包成 `/proxy?path=/seg/<b64>`，
            #   由脚本 `_serve_seg` 命中缓存/并发预取。换壳或壳升级后可用它 A/B 验证。
            if USE_SEG_PROXY:
                base = self._seg_proxy_base()
                if base:
                    sep = '&' if '?' in base else '?'
                    return '%s%spath=%s' % (
                        base, sep,
                        urllib.parse.quote('/seg/' + self.b64(real), safe=''))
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

        # ★ 分片代理模式下，m3u8 到手就先把后续几片预取起来（播放器要几秒后才会来取）
        if USE_SEG_PROXY and _seg_url.list:
            try:
                self._prefetch_after(_seg_url.list[0])
            except Exception:
                pass

        try:
            self.log('ppnix proxy: %s -> %d bytes, cdn=%s, %d segs'
                     % (path, len(text), cdns[0], len(_seg_url.list)))
        except Exception:
            pass
        try:
            self.log('ppnix proxy url = %s' % self.getProxyUrl())
        except Exception:
            pass

        # ★ body 用 **str**（不是 bytes）：壳把返回值经 Chaquopy toJava 转换，
        #   bytes 会走 byte[] 通道，而壳的代理响应器期望 String（实测 bytes 时
        #   ExoPlayer 报 "None of the available extractors could read the stream"）。
        # ★ 响应头带 adblock=0：代理这条路本来不经过壳的 m3u8 过滤器，但部分壳版本
        #   会把 proxy 响应也交给同一套过滤器，带上它可确保 m3u8 原样输出（KEY 为相对 URI）。
        return [200, 'application/vnd.apple.mpegurl', text, {'adblock': '0'}]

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
