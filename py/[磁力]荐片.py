# -*- coding: utf-8 -*-
'''
荐片磁力 (api.ztcgi.com) —— 由「荐片APP.py」与「荐片P2P.py」合成的单一本地源
==============================================================================
两个源指向同一套接口, 差别在于: 荐片APP.py 是从本地 js 源移植的,
荐片P2P.py 是按饭太硬 csp_JPJGuard 的 jar 解码结果实现的(更贴近官方行为)。

----------------------------------------------------------------------------
一、来源链路(荐片P2P 侧的解码过程, 保留备查)
----------------------------------------------------------------------------
  1. http://www.饭太硬.cc/tv (xn--sss604efuw.cc) **按 UA 分流**:
     - UA=okhttp   -> 返回 100x100 JPEG(20083B, md5 8cb9432e7093),
                      EOI(FF D9) 之后拼了一段 base64 -> 真配置 JSON
     - 浏览器 UA    -> 返回导航页 HTML(12486B)
     与 .net/tv 拿到的字节完全相同 -> 是同一份配置。
  2. 配置里 "荐片" = {"key":"荐片","api":"csp_JPJGuard","type":3,"timeout":10,
     "playerType":2,"changeable":0}, 无 ext。spider jar 是伪装成 .jpg 的 zip,
     解开只有壳 dex + ftyguard_v7/v8.so + ftyshinidie.guard(native 加固, 数据段加密
     且中央目录被砍) -> 静态解不开。
  3. 改从未加固的完整 catvod spider(本地 tvboxTW/本地【九月线路】/lmw.jar)里
     用自写 dex 解析器 dump 出 com/github/catvod/spider/JianPian 的常量,
     拿到原版行为: DNS TXT 动态域名 / Android webview UA / 短剧走 shortList /
     详情 vip_source_list_source 置前 / ftp_list+m3u8_list 是 P2P 通道 /
     搜索带 category_id=88&pageSize=20 / 播放按协议分流。

----------------------------------------------------------------------------
二、逐项对比与合成取舍(全部实测, 2026-10-23)
----------------------------------------------------------------------------
项              荐片APP.py                     荐片P2P.py                   合成取舍
域名            写死 api.ztcgi.com              DNS TXT 动态解析+兜底         取 P2P(TXT+兜底+探活)
UA              Windows Chrome UA              Android webview UA(原版)     取 P2P
分类            7 个(同)                       7 个(同), 有静态兜底表        取 P2P(多一层兜底)
筛选分类        挂 6 个 tid(排除 88/99)         挂 5 个(还排除了 50)          ★都错: 实测 50(纪录片)
                                                                              area/year/type/sort 全有效
                                                                              -> 只排除 99(走 dyTag)
年份            末尾有「2015以前」= v"2015"      纯 id 映射                    ★删掉 "2015": 实测返回 0 条
                                                                              (id 映射: 2026=162 2025=107
                                                                               2024=119 2023=153 2022=101
                                                                               2021=118 2020=16 2019=7
                                                                               2018=2 2017=3 2016=22)
排序            全部/最新/最热/评分              全部/热门/更新/评分           取 P2P(带「全部」)
短剧 67         crumb/list(筛选全可用)          shortList(只吃 sort)          ★改回 crumb/list:
                                                rating==update, 只 2 档           实测 area/year/type/
                                                                                   sort/rating 全部有效,
                                                                                   翻页正常
详情线路        只用 source_list_source         vip 置前 + 合并 + 去重         取 P2P
线路名          带域名后缀 极速蓝光(mv.gzlcl)    纯名 极速蓝光                 取 P2P(纯名, 便于去重)
P2P/磁力通道    未处理                          ftp_list / m3u8_list           ★取 P2P 并修 bug:
                                                                              实测 ftp_list 字段是 **title**
                                                                              (不是 source_name/name),
                                                                              原写法会把集名显示成「第N集」
搜索            ?key=&page=N -> 10 条           +category_id=88&pageSize=20   取 P2P(20 条, 翻页有效)
播放            一律 parse=0                    ftp://->1, tvbox-xg:->0       取 P2P
图床兜底        domains[-1]                     domains[0]                   取 APP(实测前两个域连不上,
                                                                              最后一个 img.cqkgy.com 可出图)
type_name       ''                             top_category                 取 P2P

三、实测要点
----------------------------------------------------------------------------
  * 搜索必须带 category_id=88&pageSize=20: 不带只回 10 条。
  * 图床多域名(img.ypfbj.com,img.bptpw.com,img.cqkgy.com)不能随机挑, 必须用真实
    封面路径探测后选(实测前两个连不上, 只有 img.cqkgy.com 出图)。并发探测, 否则 init 慢。
  * 年份是 **id 映射**, 直接传 "2025"/"2015" 都返回 0 条。
  * sort=hot 与不传时相同(站点默认即热门), update/rating 有效。
  * 每页固定 15 条且不按空页收敛(page=60 仍有数据) -> 有数据就继续给下一页。
  * ftp_list 是**真实可用的磁力/P2P 通道**: 实测《现在就出发 第三季》有 22 条
    ftp://a.gbl.114s.com:20320/... 的 mp4。字段是 id/title/url/need_share/time_data/weight。
  * m3u8_list 当前实测全为空, 代码里保留处理(有数据时才挂线路)。
  * 磁力线路按 LINE_ORDER 排不到关键词 -> _pri=999, 排在最后兜底(FTP 不是所有设备都能播)。
'''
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
try:
    import requests
except Exception:
    requests = None
try:
    import urllib3
    urllib3.disable_warnings()
except Exception:
    pass

# 共享 keep-alive 连接池(减少同域重复握手); 缺 _net.py 时退化为原 requests 行为
try:
    import _net
except Exception:
    class _net(object):   # 兜底：懒导入 requests，单文件搬走也能跑
        get = staticmethod(lambda *a, **k: __import__('requests').get(*a, **k))
        post = staticmethod(lambda *a, **k: __import__('requests').post(*a, **k))
        head = staticmethod(lambda *a, **k: __import__('requests').head(*a, **k))
        request = staticmethod(lambda *a, **k: __import__('requests').request(*a, **k))

# 原版用的是 Android webview UA
UA = ('Mozilla/5.0 (Linux; Android 7.1.2; V2049A Build/UP1A.231005.007; wv) '
      'AppleWebKit/537.36 (KHTML, like Gecko) Version/4.0 Chrome/81.0.4044.117 '
      'Mobile Safari/537.36')

DNS_TXT_NAME = 'swrdsfeiujo25sw.cc'      # 原版硬编码的「引导域名」: 真域名池在它的 TXT 里
DEFAULT_HOST = 'https://api.whhyn.com'  # 兜底: TXT 查不到 / 池里全挂时用它

# ---------------------------------------------------------------------------
# DNS TXT 动态域名解析(2026-10-23 实测)
#   TXT = "cqxkn.com,hzlfm.com,whhyn.com,cqlzn.com,zxfmj.com"
#   ★ 池里的域名 **裸域没有 A 记录**(DoH 查 A 返回 Status=3 NXDOMAIN),
#     必须带前缀才解析得出 IP —— 直接用裸域会 100% 连不上。
#     实测: www.whhyn.com / www.zxfmj.com 正常出数据; www.cqxkn.com 的 A 是
#     169.254.254.254(APIPA 保留地址, CNAME 指向 offline.specialcdnstatus.com) = 已下线。
#     所以「拿到域名」不等于「能用」, 必须逐个实测。
# ---------------------------------------------------------------------------
DOH_TEMPLATES = [
    'https://dns.alidns.com/resolve?name=%s&type=TXT',
    'https://dns.google/resolve?name=%s&type=TXT',
]
FALLBACK_IMG = 'https://img.cqkgy.com'

TITLE_REMOVE = ['广告', '破解', '群']
LINE_REMOVE = ['广告', '666', 'mymv']
LINE_ORDER = ['蓝光', 'ft', '官', 'ace', '1080p', 'dytt']

# ---------------------------------------------------------------------------
# 线路质量表（2026-11-28 实测《庆余年》46 集；分辨率用 ffmpeg 复核首片，
#   速度用「下载 3 片耗时 / 该 3 片标称时长」的缓冲比，广告看片头 t=2/6/10 秒帧）
#   排序维度：1080P 档 > 无片头广告 > 全面度(集数) > 速度(缓冲比小) > 清晰度
#   序号 线路        集数  分辨率      片头广告  缓冲比
#    1   如意资源     46   1920x1080   无        2.17
#    2   虎牙资源     46   1920x1080   有        0.72
#    3   豪华资源     46   1920x1080   有        0.74
#    4   金鹰资源     46   1920x1080   有        1.40
#    5   量子云资源   46   1080x606    有        2.68
#    6   魔都资源     46   1920x1080   有        2.99
#    7   暴风资源     46   1920x1080   有        5.08
#    8   红牛资源     25   1920x1080   有        0.67
#    9   速播资源     25   1920x1080   有        0.68
#   10   光速资源     25   1920x1080   有        0.97
#   11   速播资源2    25   1920x1080   有        1.11
#   未达标(不进两表)：非凡=1440x810(伪高清且只有 25 集, 长剧缺结局, 宁可降 720P)，
#     极速/爱奇艺/魔爪=分辨率未知或假分片(爱奇艺分片是伪装成 .jpeg 的真图片)，
#     豆瓣/茅台/天空/电影天堂/蓝光池=域名无 A 记录，磁力线路=非 http。
#   HI_ONLY=True：优先只显示 1080P 表(LINE_HI)；整部片一条 1080P 都没有时，
#     L720_FALLBACK=True 自动降到 720P 表(LINE_720)；两级都空才放开全部(防呆)。
# ---------------------------------------------------------------------------
# 1080P 表(主)—— 按上面实测名次排
LINE_HI = ('如意资源', '虎牙资源', '豪华资源', '金鹰资源', '量子云资源',
           '魔都资源', '暴风资源', '红牛资源', '速播资源', '光速资源', '速播资源2')
# 720P 表(二级兜底，2026-11-28 21:00 复核；闪电/最大的 101B m3u8 是多码率 master 不是截断)
#   序号 线路        集数  分辨率      缓冲比  备注
#    1   360资源      46   1280x720    0.47    全场最快, 弱网/老盒子首选
#    2   闪电资源     46   1280x720    1.17    https 走不通(SSLError), 只能 http；分片在 snv1.tscjzy.com
#    3   最大资源     46   1280x720    1.63    与闪电同 CDN 同一批文件
#    4   无尽资源     46   1280x720    3.90
#    5   爱坤采集     46   1280x720    4.11
#    6   索尼资源     46   1280x720    4.25
LINE_720 = ('360资源', '闪电资源', '最大资源', '无尽资源', '爱坤采集', '索尼资源')
HI_ONLY = True
# 720 二级降级开关(False = 1080P 全灭时直接放开全部线路, 不再单独挑 720P 表)
L720_FALLBACK = True
# 720 追加模式(默认开, 置 False 即回到「有 1080P 就只用 1080P」)：True = 720P 作为「1080P 之后的追加候选」一起列出，不做降级而是补充——1080P 都播不动时手上还有备选；
#   代价是详情页线路变多(11→17 条)。若所在环境装了 _playlines.py(MAX_LINES=5)，线路数 >5 会被裁剪，720P 大概率先被砍掉。
L720_WITH_HI = True
CATE_REMOVE = ['推荐', '首页']
PAGE_SIZE = 20

# 原版静态兜底分类(dex 里就是这两串)
STATIC_CATE = [('1', '电影'), ('2', '电视剧'), ('3', '动漫'), ('4', '综艺'), ('67', '短剧')]

# ---------------------------------------------------------------------------
# 筛选器取值。年份是 **id 映射**, 不是年份字符串 —— 用 "2025"/"2015" 去筛返回 0 条(实测)。
# 2026=162 2025=107 2024=119 2023=153 2022=101 2021=118 2020=16 2019=7 2018=2 2017=3 2016=22
# 「2015以前」这类非 id 值已删除(实测 0 条)。
# ---------------------------------------------------------------------------
AREA_VALS = [('全部', ''), ('国产', '1'), ('中国香港', '3'), ('中国台湾', '6'),
             ('美国', '5'), ('韩国', '18'), ('日本', '2')]
YEAR_VALS = [('全部', ''), ('2026', '162'), ('2025', '107'), ('2024', '119'),
             ('2023', '153'), ('2022', '101'), ('2021', '118'), ('2020', '16'),
             ('2019', '7'), ('2018', '2'), ('2017', '3'), ('2016', '22')]
SORT_VALS = [('全部', ''), ('热门', 'hot'), ('更新', 'update'), ('评分', 'rating')]
# 类型(type)原版没下发, 但实测生效, 作为增强保留
TYPE_VALS = [('全部', ''), ('剧情', '1'), ('爱情', '2'), ('动画', '3'), ('喜剧', '4'),
             ('战争', '5'), ('歌舞', '6'), ('古装', '7'), ('奇幻', '8'), ('冒险', '9'),
             ('动作', '10'), ('科幻', '11'), ('悬疑', '12'), ('犯罪', '13'),
             ('家庭', '14'), ('传记', '15'), ('运动', '16'), ('惊悚', '18'),
             ('短片', '20'), ('历史', '21'), ('音乐', '22'), ('西部', '23'),
             ('武侠', '24'), ('恐怖', '25')]

# DoH 结果在进程内缓存 10 分钟: 同一次运行里 home/category/detail 都会用同一个 host,
# 没必要每次都去查 DNS(且 DNS 查询失败会拖慢首屏)
_TXT_CACHE = {'ts': 0, 'doms': []}

def _dns_txt_hosts(name=DNS_TXT_NAME, ttl=600):
    """查引导域名的 TXT 记录拿域名池。多个 DoH 源冗余, 任一成功即可。

    返回示例: ['cqxkn.com', 'hzlfm.com', 'whhyn.com', 'cqlzn.com', 'zxfmj.com']
    注意: 只返回域名, **不含前缀也不保证可用**, 调用方必须再探活。
    """
    now = time.time()
    if _TXT_CACHE['doms'] and now - _TXT_CACHE['ts'] < ttl:
        return _TXT_CACHE['doms']
    out = []
    for tpl in DOH_TEMPLATES:
        try:
            r = _net.get(tpl % name, headers={'User-Agent': UA}, timeout=6)
            j = r.json() or {}
            # Status=0 才有 Answer; Status=3 是该域名的 NXDOMAIN
            if j.get('Status') not in (0, None):
                continue
            for a in (j.get('Answer') or []):
                v = str(a.get('data') or '').strip()
                v = re.sub(r'^"|"$', '', v).replace('\\"', '"')
                # TXT 可能是逗号/分号/空格分隔的多个域名
                for part in re.split(r'[,，;；\s]+', v):
                    p = part.strip().strip('"').rstrip('.').lower()
                    if re.match(r'^[a-z0-9][a-z0-9.\-]*\.[a-z]{2,}$', p) and p not in out:
                        out.append(p)
            if out:
                break
        except Exception:
            continue
    if out:
        _TXT_CACHE['ts'] = now
        _TXT_CACHE['doms'] = out
    return out


class Spider(Spider):

    @staticmethod
    def _is_short_item(it):
        """短剧识别（参考 12.2 荐片.js isShortItem）：接口没有 category_id，
        真实标识散在 categories=[67] / top_category.id / res_categories 里。
        只认入口标记，不按片名猜——普通库与短剧库存在同 id 不同影片。"""
        if not isinstance(it, dict):
            return False
        if str(it.get('category_id') or '') == '67' or str(it.get('cate_id') or '') == '67':
            return True
        if str(it.get('type') or '') == '2' and '短剧' in str(it.get('top_category') or ''):
            return True
        tc = it.get('top_category')
        if isinstance(tc, dict) and str(tc.get('id') or '') == '67':
            return True
        for key in ('res_categories', 'types', 'categories'):
            arr = it.get(key) or []
            if not isinstance(arr, list):
                continue
            for c in arr:
                if isinstance(c, dict):
                    if str(c.get('id') or '') == '67' or '短剧' in str(c.get('name') or c.get('title') or ''):
                        return True
                elif str(c) == '67' or '短剧' in str(c):
                    return True
        return False

    @staticmethod
    def _esc_token(v):
        """$ 分标题/地址，# 分集：标题里的这两个字符会把播放列表结构打乱。"""
        return str(v or '').replace('$', ' ').replace('#', ' ').strip() or '播放'

    def _play_header(self):
        """播放防盗链（参考 12.2 荐片.js）：Referer 取 appAuthConfig.er，
        原实现返回空 header，部分 CDN 直链会 403。只查一次，失败兜底官网。"""
        if getattr(self, '_play_hdr', None):
            return dict(self._play_hdr)
        er = 'www.jianpian.com'
        try:
            cfg = self._get('/api/appAuthConfig')
            data = cfg.get('data') if isinstance(cfg, dict) else None
            if isinstance(data, dict) and data.get('er'):
                er = str(data['er']).strip()
        except Exception:
            pass
        self._play_hdr = {'User-Agent': UA,
                          'Referer': er if er.startswith('http') else 'https://' + er.rstrip('/') + '/'}
        return dict(self._play_hdr)

    def __init__(self):
        self.name = '荐片磁力'
        self.host = DEFAULT_HOST
        self.imghost = ''
        self.timeout = 12
        self._cat = None
        self._cat_ts = 0
        self._img_lock = threading.Lock()
        self._host_ready = False   # 域名是否已解析(懒加载标记)
        # 播放缓存 + 集序链预取(秒切下一集)
        self._pc = PlayCache(ttl=300, maxsize=200) if PlayCache else None
        self._seq = SeqPrefetch(self._pc, per_vod=150, maxsize=800, ttl=3600, max_inflight=2) if (SeqPrefetch and self._pc) else None

    # ------------------------------------------------------------ 壳协议
    def getName(self):
        return self.name

    def init(self, cfg=''):
        # ★ 懒加载：解析真域名要 DNS TXT + 多域并发探活（实测 9.3s），而 TVBox 启动时会
        #   对**每个源**跑一遍 init，29 个源合计被拖到 42.9s。改为：init 只设静态值，
        #   真正的解析放到首次发请求时（_get/_pic -> _ensure_host）。
        #   代价：首次点进本源会多等 1~2 秒，但不再拖慢整个启动。
        self._host_ready = False
        try:
            ext = cfg
            if isinstance(ext, str) and ext:
                try:
                    ext = json.loads(ext)
                except Exception:
                    ext = None
            if isinstance(ext, dict):
                h = (ext.get('host') or ext.get('hosturl') or ext.get('url')
                     or ext.get('site'))
                if h:
                    self.host = str(h).rstrip('/')
                    self._host_ready = True   # 外部指定的域名，无需再解析
        except Exception:
            pass
        return None

    def _ensure_host(self):
        """首次发请求前才解析真域名（幂等，解析过就直接返回）。"""
        if self._host_ready:
            return
        self._host_ready = True          # 先置位，避免并发/重试时重复解析
        try:
            self.host = self._pick_host()
        except Exception:
            self.host = DEFAULT_HOST
        return self.host

    def destroy(self):
        pass

    def isVideoFormat(self, url):
        u = str(url or '').lower()
        return ('.m3u8' in u) or ('.mp4' in u) or ('mime_type=video' in u)

    def manualVideoCheck(self):
        return False

    # ------------------------------------------------------------ 工具
    def _get(self, path, retry=1):
        self._ensure_host()
        url = path if path.startswith('http') else (self.host + path)
        for _ in range(retry + 1):
            try:
                r = _net.get(url, headers={'User-Agent': UA},
                                 timeout=self.timeout, verify=False)
                if r.status_code != 200:
                    continue
                try:
                    return r.json() or {}
                except Exception:
                    return {}
            except Exception:
                continue
        return {}

    PROBE_PATH = '/api/v2/settings/resourceDomainConfig'

    def _alive(self, base, timeout=5):
        """域名可用性快检: 只打一个轻量接口, 超时就算挂"""
        try:
            r = _net.get(base + self.PROBE_PATH,
                             headers={'User-Agent': UA}, timeout=timeout, verify=False)
            return r.status_code == 200
        except Exception:
            return False

    def _race(self, cands, timeout=5, maxwait=6):
        """并发探活一批候选域名, 返回第一个通的(按传入顺序优先)。

        串行探测 5 个域名最坏要 25 秒, 并发后整体只花一个 timeout。
        用 dict 收集结果 + 限时 join, 不依赖线程返回值。
        """
        if not cands:
            return ''
        box = {}

        def work(base):
            if box.get('ok'):
                return
            try:
                r = _net.get(base + self.PROBE_PATH, headers={'User-Agent': UA},
                                 timeout=timeout, verify=False)
                if r.status_code == 200:
                    box.setdefault('ok', base)
            except Exception:
                pass

        ths = []
        for b in cands:
            try:
                t = threading.Thread(target=work, args=(b,))
                t.daemon = True
                t.start()
                ths.append(t)
            except Exception:
                work(b)
        # 早停: 一旦有人成功就立刻返回, 不要陪着剩下的超时线程等满 maxwait
        # (池里常有 169.254.254.254 这种必超时的域名, 不早停会白等好几秒)
        dl = time.time() + maxwait
        while time.time() < dl:
            if box.get('ok'):
                break
            pending = [t for t in ths if t.is_alive()]
            if not pending:
                break
            for t in pending:
                try:
                    t.join(0.12)
                except Exception:
                    pass
        return box.get('ok') or ''

    # 只探活这几个组合: 池里 5 个域名 × 前缀 × 协议 全排开有 60 个,
    # 一次全发会把通道打爆。实测前几轮就能命中, 后面几轮是给异常情况的退路。
    # ★ 2026-12-31 兼容 MarcoMovie（桌面宿主每操作 8s 预算/32 跳上限）：
    #   实测此刻唯一存活的是 http://www.zxfmj.com（200，~0.5s），而原顺序把
    #   ('http','www.') 放最后一轮，前 3 轮各空等 4s → 首屏 9.4~10.3s 超预算。
    #   把实测可用的 http+www 提到第一轮，超时 4s→3s；其余组合保留为退路。
    HOST_ROUNDS = [('http', 'www.'), ('https', 'www.'), ('https', 'api.'), ('https', '')]

    def _pick_host(self):
        """DNS TXT 动态解析: 域名池优先, 兜底域垫底。

        池优先 —— 它才是站点当前真正在用的入口; 兜底域只在池全挂时顶上。
        实测池里常有已下线的(A=169.254.254.254), 所以拿到域名后必须探活, 不能盲信。
        整体 15 秒封顶, 超了就用兜底域, 绝不让 init 卡死。
        """
        doms = _dns_txt_hosts()
        if not doms:
            return DEFAULT_HOST
        deadline = time.time() + 15
        for sch, pre in self.HOST_ROUNDS:
            if time.time() > deadline:
                break
            cands = ['%s://%s%s' % (sch, pre, d) for d in doms]
            hit = self._race(cands, timeout=3, maxwait=min(4, max(1, deadline - time.time())))
            if hit:
                return hit
        return DEFAULT_HOST if self._alive(DEFAULT_HOST, 4) else (
            self._race([('%s://%s%s' % ('http', '', d)) for d in doms], timeout=4, maxwait=5)
            or DEFAULT_HOST)

    def _img_domains(self):
        d = self._get('/api/v2/settings/resourceDomainConfig')
        data = d.get('data') or {}
        dom = data.get('imgDomain') if isinstance(data, dict) else None
        return [x.strip() for x in str(dom or '').split(',') if x.strip()]

    def _init_imghost(self):
        """图床: 用真实封面路径探测, 第一个能出图的为准(不能随机挑)"""
        with self._img_lock:
            if self.imghost:
                return
            doms = self._img_domains()
            if not doms:
                self.imghost = FALLBACK_IMG
                return
            sample = ''
            try:
                cats = self._categories()
                tid = cats[0]['type_id'] if cats else '1'
                d = self._get('/api/crumb/list?fcate_pid=%s&category_id=&area=&year='
                              '&type=&sort=&page=1' % tid)
                for it in (d.get('data') or []):
                    p = it.get('path') or it.get('tvimg') or it.get('cover_image')
                    if p:
                        sample = str(p)
                        break
            except Exception:
                pass
            if sample and len(doms) > 1:
                # 并发探测: 域名池里常有连不上的(实测 3 个里前 2 个超时),
                # 串行会白等 8 秒以上, 并发后最坏只花一个 timeout。
                # ★ 2026-12-31 MarcoMovie：① 去掉 stream=True（宿主直接抛
                #   UnsupportedFeature: Streaming HTTP responses are unsupported）；
                #   ② 成功一个立即返回，不再 join 全部线程等满 5s；
                #   ③ 实测最后一个域名(cqkgy)最容易通，优先探它。
                pool = doms[:4]
                if len(doms) > 4:
                    pool = [doms[-1]] + [x for x in doms[:3] if x != doms[-1]]
                res = {}

                def _probe(dm):
                    u = 'https://%s%s' % (dm, sample if sample.startswith('/') else '/' + sample)
                    try:
                        r = _net.get(u, headers={'User-Agent': UA}, timeout=3,
                                     verify=False)
                        ok = r.status_code == 200
                        try:
                            r.close()
                        except Exception:
                            pass
                        res[dm] = ok
                    except Exception:
                        res[dm] = False

                ths = []
                for d in pool:
                    try:
                        t = threading.Thread(target=_probe, args=(d,))
                        t.daemon = True
                        t.start()
                        ths.append(t)
                    except Exception:
                        _probe(d)
                dl = time.time() + 3.5
                while time.time() < dl:
                    for d in pool:
                        if res.get(d):
                            self.imghost = 'https://' + d
                            return
                    if not any(t.is_alive() for t in ths):
                        break
                    time.sleep(0.08)
                for d in pool:
                    if res.get(d):
                        self.imghost = 'https://' + d
                        return
            # 兜底用最后一個域名: 实测域名池里最后那个往往才是能出图的
            # (img.ypfbj.com,img.bptpw.com,img.cqkgy.com -> 只有 cqkgy 通)
            self.imghost = 'https://' + doms[-1]

    def _pic(self, it):
        p = ''
        if isinstance(it, dict):
            p = it.get('path') or it.get('tvimg') or it.get('thumbnail') or it.get('cover_image') or ''
        p = str(p or '')
        if not p:
            return ''
        if p.startswith('http'):
            return p
        if not p.startswith('/'):
            p = '/' + p
        if not self.imghost:
            self._ensure_host()
            try:
                self._init_imghost()
            except Exception:
                self.imghost = FALLBACK_IMG
        return (self.imghost or FALLBACK_IMG) + p

    @staticmethod
    def _bad_title(name):
        return any(w in str(name or '') for w in TITLE_REMOVE)

    @staticmethod
    def _norm_extend(extend):
        if isinstance(extend, dict):
            return {str(k): str(v or '') for k, v in extend.items()}
        return {}

    def _categories(self):
        now = time.time()
        if self._cat and now - self._cat_ts < 600:
            return self._cat
        d = self._get('/api/v2/settings/homeCategory')
        out = []
        for it in (d.get('data') or []):
            if not isinstance(it, dict):
                continue
            tid = str(it.get('id') or '')
            nm = str(it.get('name') or '')
            if not tid or not nm:
                continue
            if any(re.search(w, nm, re.I) for w in CATE_REMOVE):
                continue
            out.append({'type_id': tid, 'type_name': nm})
        if not out:
            out = [{'type_id': a, 'type_name': b} for a, b in STATIC_CATE]
        self._cat = out
        self._cat_ts = now
        return out

    # ------------------------------------------------------------ 首页
    def homeContent(self, filter=True):
        cls = self._categories()
        result = {'class': cls, 'filters': (self._filters(cls) if filter else {}), 'list': []}
        try:
            result['list'] = (self.homeVideoContent() or {}).get('list') or []
        except Exception:
            result['list'] = []
        return result

    def homeVideoContent(self):
        d = self._get('/api/slide/list?pos_id=88')
        out = []
        for it in (d.get('data') or []):
            if not isinstance(it, dict):
                continue
            jid = it.get('jump_id')
            nm = str(it.get('title') or '')
            if not jid or self._bad_title(nm):
                continue
            out.append({'vod_id': str(jid), 'vod_name': nm or '未知标题',
                        'vod_pic': self._pic(it), 'vod_remarks': ''})
        return {'list': out}

    # ------------------------------------------------------------ 筛选
    @staticmethod
    def _grp(key, name, pairs):
        return {'key': key, 'name': name,
                'value': [{'n': n, 'v': v} for n, v in pairs]}

    def _filters(self, cls):
        """分类/地区/年份/排序 四组。
        只排除 tid=99(Netflix 走 dyTag, 不吃这些参数)。
        ★ 纪录片(50) 与 短剧(67) 实测筛选全部有效, 必须挂上 ——
          荐片P2P 版漏了 50, 荐片APP 版漏了 50 之外的处理, 这里统一补全。
        ★ 电视剧(2) 的默认结果本来就是国产剧, 选「国产」与不选完全相同(实测),
          所以该分类下把这一项去掉, 免得出现「点了没变化」的死选项。"""
        base = [
            self._grp('cateId', '分类', TYPE_VALS),
            self._grp('area', '地区', AREA_VALS),
            self._grp('year', '年份', YEAR_VALS),
            self._grp('sort', '排序', SORT_VALS),
        ]
        out = {}
        for c in cls:
            tid = str(c['type_id'])
            if tid == '99':
                continue
            g = [dict(x) for x in base]
            if tid == '2':
                g[1] = self._grp('area', '地区',
                                 [(n, v) for n, v in AREA_VALS if v != '1'])
            out[tid] = g
        return out

    # ------------------------------------------------------------ 列表
    def categoryContent(self, tid, pg=1, filter=True, extend=None):
        try:
            page = int(pg) if pg else 1
        except (TypeError, ValueError):
            page = 1
        if page < 1:
            page = 1
        tid = str(tid or '')
        ext = self._norm_extend(extend)
        if tid == '99':  # Netflix 专区走 dyTag
            videos = self._dy_tag(70, page)
        else:
            # 短剧(67)也走 crumb/list: 实测 area/year/type/sort/rating 全部有效,
            # 而 shortList 只吃 sort(rating 与 update 同结果, 实际只有 2 档) 且筛选全无效
            d = self._get('/api/crumb/list?fcate_pid=%s&category_id=&area=%s&year=%s'
                          '&type=%s&sort=%s&page=%d'
                          % (tid, ext.get('area', ''), ext.get('year', ''),
                             ext.get('cateId', ''), ext.get('sort', ''), page))
            videos = self._rows(d)
        # 站点每页条数固定且不按空页收敛(page=60 仍有数据), 有数据就继续给下一页
        pagecount = (page + 1) if videos else max(1, page - 1)
        return {'list': videos, 'page': page, 'pagecount': pagecount,
                'limit': len(videos) or PAGE_SIZE, 'total': len(videos)}

    def _rows(self, d):
        out = []
        for it in (d.get('data') or []):
            if not isinstance(it, dict):
                continue
            nm = str(it.get('title') or '')
            if not nm or self._bad_title(nm):
                continue
            vid = str(it.get('id') or '')
            # 分类/首页列表也要打 @67（搜索已打）：短剧 tab 的条目点开必须走
            # /api/detail，否则普通库同 id 是另一部片，出采集站线路或错片。
            if self._is_short_item(it):
                vid += '@67'
            out.append({'vod_id': vid, 'vod_name': nm,
                        'vod_pic': self._pic(it), 'vod_remarks': str(it.get('mask') or '')})
        return out

    def _dy_tag(self, tag_id, pg):
        d = self._get('/api/dyTag/tpl2_data?id=%d&page=%d' % (tag_id, pg))
        return self._rows(d)

    # ------------------------------------------------------------ 详情
    def detailContent(self, ids):
        result = {'list': []}
        try:
            vid = ids if isinstance(ids, str) else (ids[0] if isinstance(ids, list) and ids else '')
            vid = str(vid or '')
            if not vid:
                return result
            is_short = vid.endswith('@67')
            if is_short:
                d = self._get('/api/detail?vid=%s' % vid[:-3])
            else:
                d = self._get('/api/video/detailv2?id=%s' % vid)
            res = d.get('data') or {}
            if not res:
                return result
            groups = []
            if is_short:
                # 短剧走 /api/detail：线路在 playlist / video_list / episodes，
                # 单集缺 url 时用顶层 url 兜底（12.2 荐片.js buildLines 同款）。
                pl = (res.get('playlist') or res.get('video_list') or res.get('episodes') or [])
                if not isinstance(pl, list) and isinstance(pl, dict):
                    pl = pl.get('list') or []
                eps = []
                for i, ep in enumerate(pl if isinstance(pl, list) else []):
                    if not isinstance(ep, dict):
                        continue
                    nm = (ep.get('title') or ep.get('episode_title') or ep.get('episode')
                          or ('第%s集' % ep.get('weight') if ep.get('weight') else '第%d集' % (i + 1)))
                    u = (ep.get('url') or ep.get('video_url') or ep.get('play_url')
                         or ep.get('playUrl') or res.get('url') or '')
                    if u and not str(u).startswith('ftp://'):
                        eps.append('%s$%s' % (self._esc_token(nm), u))
                if eps:
                    groups.append(('短剧', eps))
            else:
                # 原版: vip_source_list_source 置前, 再 source_list_source
                for bucket in (res.get('vip_source_list_source') or [],
                               res.get('source_list_source') or []):
                    if not isinstance(bucket, list):
                        continue
                    for item in bucket:
                        if not isinstance(item, dict):
                            continue
                        form = str(item.get('name') or '未知线路')
                        if any(w.lower() in form.lower() for w in LINE_REMOVE):
                            continue
                        urls = []
                        for s in (item.get('source_list') or []):
                            if not isinstance(s, dict):
                                continue
                            nm, u = s.get('source_name'), s.get('url')
                            if nm and u:
                                urls.append('%s$%s' % (self._esc_token(nm), u))
                        if urls:
                            groups.append((form, urls))

            # ---- 磁力 / P2P 通道 ------------------------------------------
            # 实测: ftp_list 是真实可用的(如《现在就出发 第三季》有 22 条
            #   ftp://a.gbl.114s.com:20320/xxx.mp4), 字段是 id/title/url/...
            #   ★ 注意集数名在 **title** 字段(P2P 版原写法只取 source_name/name,
            #     会把「先导片上」显示成「第1集」), 这里已修。
            #   m3u8_list 当前实测为空, 有数据时同样挂上。
            for key, label in (('ftp_list', '磁力线路'), ('m3u8_list', 'M3U8线路')):
                lst = res.get(key) or []
                if not isinstance(lst, list) or not lst:
                    continue
                urls = []
                for i, s in enumerate(lst):
                    if isinstance(s, dict):
                        u = s.get('url') or ''
                        nm = (s.get('title') or s.get('source_name') or s.get('name')
                              or ('第%d集' % (i + 1)))
                    else:
                        u, nm = str(s), ('第%d集' % (i + 1))
                    if u:
                        urls.append('%s$%s' % (self._esc_token(nm), u))
                if urls:
                    groups.append((label, urls))

            def _pri(name):
                for i, k in enumerate(LINE_ORDER):
                    if k.lower() in name.lower():
                        return i
                return 999   # 磁力/M3U8 线路排最后兜底(FTP 不是所有设备都能播)

            groups.sort(key=lambda x: _pri(x[0]))
            # 同名线路去重(后出现的丢掉): VIP 桶已置前, 免费的会被丢掉
            seen, g2 = set(), []
            for nm, urls in groups:
                if nm in seen:
                    continue
                seen.add(nm)
                # 线路名按真实取源(2026-11-28 实测播放域名 -> 采集站名)
                _blob = ' '.join(u.split('$', 1)[-1] for u in urls[:3]).lower()
                for _k, _v in (('cdnlz', '量子云资源'), ('ryplay', '如意资源'),
                               ('feifei-play', '非凡资源'), ('ffzy-', '非凡资源'),
                               ('dytt-', '电影天堂资源'), ('dyttzy', '电影天堂资源'),
                               ('gsuus', '光速资源'), ('hhuus', '豪华资源'),
                               ('jisuzy', '极速资源'), ('modujx', '魔都资源'),
                               ('wlcdn', '卧龙资源'),
                               ('maowushi', '360资源'), ('bdzybf', '百度资源'),
                               ('rstu6', '索尼资源'), ('kuktxu', '金鹰资源'),
                               ('bfvvs', '红牛资源'),
                               ('huyall', '虎牙资源'), ('mzm3u8', '魔爪资源'),
                               ('xluuss', '速播资源'), ('ppqrrs', '无尽资源'),
                               ('f0cwe', '豆瓣资源'), ('oag7h', '豆瓣资源'),
                               ('yuglf', '飘零资源'), ('dious', '天空资源'),
                               ('ddbbffcdn', '暴风资源'), ('bfllvip', '暴风资源'),
                               ('bfikun', '爱坤采集'), ('subokk', '速播资源'),
                               ('qqqrst', '闪电资源'), ('zuidazy', '最大资源'),
                               # iqzy(爱奇艺资源)：CDN play.ly166.com；命名含「爱奇艺」会被 _playlines
                               # 的 OFFICIAL_KEYS 判为官方线路，实测那只影响裁剪配额、不改 parse，安全
                               ('ly166', '爱奇艺资源'),
                               # mtzy(茅台资源)：主域 title「茅台资源站」，详情页播放域
                               # vodcnd0x/17.tix8opu.cn 与 kunyu.com.cn 同族，聚合站 MT 线路
                               # 用 ygp.tix8opu.cn，路径规则一致
                               ('tix8opu', '茅台资源'), ('kunyu.com.cn', '茅台资源')):
                    if _k in _blob:
                        nm = _v
                        break
                # 同 CDN 双线(SB/XN 均为 xluuss)或同源改名后同名会撞预取 key，统一加序号
                if any(g[0] == nm for g in g2):
                    _i = 2
                    while any(g[0] == '%s%d' % (nm, _i) for g in g2):
                        _i += 1
                    nm = '%s%d' % (nm, _i)
                g2.append((nm, urls))
                # 建集序链 + 预取第 1 集(秒切下一集): urls 是 '集名$url' 序列
                # ★ 链用剥离「集名$」前缀的纯 url: 与 TVBox 调 playerContent 的 id 一致,
                #   否则缓存 key 带前缀、暖播查不带前缀 → 预取变孤儿, 秒切失效
                if self._seq is not None and urls:
                    fnm = nm.replace('常规线路', '边下边播')
                    _chain = [x.split('$', 1)[1] if '$' in x else x for x in urls]
                    self._seq.add_chain(fnm, list(_chain))
                    self._seq.schedule_next(self._resolve_play, fnm, _chain[0])

            # ---- 线路质量排序 + 低清过滤（2026-11-28 实测，见 LINE_HI / LINE_720 注释）----
            # 两级白名单：1080P(LINE_HI) 为主，整部片一条 1080P 都没有时才降到 720P(LINE_720)
            # g2 里名字可能带自动序号(同名双线), 所以按名字查表, 查不到的一律垫底
            # 名次合并成一张 dict：1080P=0..n / 720P=100.. / 其余 999，放开全部时也保持档位顺序
            _rank = dict((n, i) for i, n in enumerate(LINE_HI))
            _rank.update(dict((n, 100 + i) for i, n in enumerate(LINE_720)))
            if HI_ONLY:
                _hi = [g for g in g2 if g[0] in LINE_HI]
                _l720 = [g for g in g2 if g[0] in LINE_720]
                if _hi:
                    if L720_WITH_HI and _l720:
                        # 追加模式: 720P 不抢 1080P 的位置, 只挂在后面当备选
                        _hi = _hi + _l720
                    g2 = _hi
                elif _l720 and L720_FALLBACK:
                    g2 = _l720          # 1080P 全灭: 整组降到 720P
                # 两级都没有(或关掉降级)时不动 g2 = 放开全部, 避免详情页没线路
            g2.sort(key=lambda g: _rank.get(g[0], 999))

            def _join(v):
                # types / actors / directors / top_category 都是 [{'title':..}] 或 {'title':..},
                # 直接 str() 会把整个 dict 塞进字段 -> 屏幕上显示 "{'_id': {'$oid':..."
                def one(x):
                    if isinstance(x, dict):
                        return str(x.get('title') or x.get('name') or x.get('value') or '')
                    return str(x or '')
                if isinstance(v, list):
                    return ', '.join(y for y in (one(x) for x in v) if y)
                return one(v)

            result['list'] = [{
                'vod_id': vid,
                'vod_name': str(res.get('title') or '未知标题'),
                'vod_year': str(res.get('year') or ''),
                'vod_area': str(res.get('area') or ''),
                'vod_remarks': str(res.get('mask') or ''),
                'vod_actor': _join(res.get('actors')),
                'vod_director': _join(res.get('directors')),
                'vod_content': str(res.get('description') or ''),
                'vod_pic': self._pic(res),
                'vod_tag': _join(res.get('types')),
                'type_name': _join(res.get('top_category')) or '',
                'vod_play_from': '$$$'.join(g[0].replace('常规线路', '边下边播') for g in g2),
                'vod_play_url': '$$$'.join('#'.join(g[1]) for g in g2),
            }]
        except Exception:
            pass
        return result

    # ------------------------------------------------------------ 搜索
    def searchContent(self, key, quick=False, pg=1):
        try:
            page = int(pg) if pg else 1
        except (TypeError, ValueError):
            page = 1
        result = {'list': [], 'page': page, 'pagecount': 1, 'limit': PAGE_SIZE, 'total': 0}
        try:
            # 实测: 必须带 category_id=88&pageSize=20, 否则只回 10 条且翻页无效
            d = self._get('/api/v2/search/videoV2?key=%s&category_id=88&page=%d&pageSize=%d'
                          % (str(key).replace(' ', '%20'), page, PAGE_SIZE))
            rows = d.get('data') or []
            if isinstance(rows, dict):
                rows = rows.get('list') or []
            for it in rows:
                if not isinstance(it, dict):
                    continue
                nm = str(it.get('title') or '')
                if not nm or self._bad_title(nm):
                    continue
                result['list'].append({
                    'vod_id': str(it.get('id') or '') + ('@67' if self._is_short_item(it) else ''),
                    'vod_name': nm,
                    'vod_pic': self._pic(it),
                    'vod_remarks': str(it.get('mask') or ''),
                    'vod_content': str(it.get('description') or ''),
                })
            result['pagecount'] = page if len(result['list']) < PAGE_SIZE else page + 1
            result['total'] = len(result['list'])
        except Exception:
            pass
        return result

    # ------------------------------------------------------------ 播放
    def _resolve_play(self, flag, id):
        # 部分壳(OK影视/FongMi)会把整个选集条目 "名称$token" 直接传给 playerContent
        # (播放内核兼容性测试实测), 不剥集名前缀会解析失败; 仅当 "$" 前是纯集名时才剥,
        # 防止误伤 token 内部合法含 $ 的 URL(前缀含 /:?&= 等 URL 特征则不剥)。
        _ep_raw = str(id or '')
        if '$' in _ep_raw:
            _ep_h, _ep_t = _ep_raw.rsplit('$', 1)
            if _ep_h and len(_ep_h) <= 40 and not any(_c in _ep_h for _c in '/:?&='):
                id = _ep_t
        u = str(id or '')
        # 按协议分流: ftp:// 交给壳解析, tvbox-xg: 是壳内建 P2P, 其余 http(s) 直链
        if u.startswith('ftp://'):
            return {'parse': 1, 'playUrl': '', 'url': u, 'header': ''}
        return {'parse': 0, 'playUrl': '', 'url': u, 'header': self._play_header()}

    def playerContent(self, flag, id, vipFlags=None):
        # 播放结果缓存 + 集序链预取(秒切下一集): 统一走 _playcache 模块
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

    def localProxy(self, param):
        return None

    def liveContent(self, url):
        return None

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
