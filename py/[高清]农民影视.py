# -*- coding: utf-8 -*-
'''
农民影视 (站点自称「旺旺影视」, 域名 wwgz)
==============================================================================
本文件由原「糯米APP.py」与原「农民影视.py」**合成**而来 —— 两者指向的是同一站点
`https://vip.wwgz.cn:5200`, 只是实现路线不同。合并时逐项实测取长补短。

----------------------------------------------------------------------------
一、逐项对比(全部实测, 2026-10-23)
----------------------------------------------------------------------------
项            糯米APP.py                    农民影视.py                 合成取舍
站点/域名     vip.wwgz.cn:5200 实测可用      vip.wwgz.cn:5200            同源, 确认合并可行
              (规则里的 m./www. 全不可达)
解析库        lxml + xpath                   pyquery                     用 lxml(依赖更少, 选择器已实测)
分类          5 个: 1/2/3/4/26               6 个: 12/4/1/2/3/26          取农民 6 个, 2026-10-24 按用户
                                                                          要求删掉 12(国产剧) -> 现 5 个
筛选          year/area/by/cateId **全部      cateConfig 每项只有 1 个值    取糯米; 并给 12 分类补挂
              实测与基线不同**               (等于没有筛选, 4 项全同基线)   year/area/by(实测有效)
                                                                          (12 分类已删, 补挂随之取消)
pagecount     解析「当前:x/y页」真页数        恒 9999                      取糯米; 空页回退一页
              (691/447/116/239/798)
vod_id        纯数字 id                      完整详情页 URL               取数字 id(更短更稳)
首页备注      sBottom 过滤纯数字片段          sBottom 原样 -> 带 "0.0" 尾巴 取糯米
详情线路名    .hd ul li(只线路名)             ul li(把集数也算成线路)       取糯米; 农民会让「线路数」= 集数+1
                                              -> 1 条线路被拆成 20 条, 播放错位
集数          .bd .numList 每个 div 一条      .numList li, 同样反转         一致
详情元信息    年代/状态/主演/导演 都能取到    主演/导演取到空, remarks=None  取糯米
vod_content   detail-con                     .detail-con p                取糯米(更全, 283 vs 269 字)
播放          mac_url 一次拿全线路全         /player/{id}.js -> 实测 404   取糯米; 404 兜底改成
              集数, parse=0 直链 m3u8         + 实际 id 里没 @ -> parse=1   丢播放页 URL(不再是裸 id)
图床          img.lzipic.com 等直出          额外把 pic.lzzypic.com 替换   删掉替换(站内已无此域名,
                                             成 img.lzzyimg.com            两个域名实测都连不上, 是死代码)
搜索          GET + globalPicList             POST + #data_list            取 GET(与首页/分类同一套
                                                                           选择器, 实测结果一致 20 条)
线路排序      无                              末尾「按实测分辨率/码率排序」  保留(实测有 2 线路样本;
                                              自动补丁                     单线路时 n<2 直接返回, 零开销)

二、本文件相对规则的实测修正(与 FTY/nmys.json 规则文件不一致的地方)
----------------------------------------------------------------------------
  1. 规则给的 m.wwgz.cn / www.wwgz.cn 实测全部不可达, 真正可用的是 https://vip.wwgz.cn:5200
  2. 首页/分类列表节点是 //div[contains(@class,'globalPicList')]//li
     (规则里的 mod_a globalPadding / picTxt picTxtA 在该站模板下取不到)
  3. 地区值「米国」返回 0 条 -> 站点实际用词是「美国」; 已按实测值下发
  4. 排序 by=time 与不传完全同序(站点默认即按时间) -> 不下发, 只给 人气/评分
  5. 动漫子类 19(动漫片) 恒 0 条 -> 剔除; 18(动漫剧) 与 4(动漫) 结果完全相同 -> 动漫不挂类型筛选
  6. 详情页/播放页结构与规则完全不同:
     - 线路名: #leftTabBox .hd ul li a 文本 (线路①/线路② ...)
     - 集数:   #leftTabBox .bd .numList (每个 div 一条线路, 倒序排列, 需反转)
     - 真实地址: 播放页内联 JS 的 mac_url 变量, 一次给出「全部线路 x 全部集数」,
                形如 第01集$url#第02集$url$$$第01集$url#... ; 与 src/num 参数无关
  7. 分类页有「共N条数据 当前:x/y页」文本 -> 直接解析出真实总页数, 不用 9999
  8. 搜索不支持翻页 (page/p/pg/pageindex 全部无效, 各页返回完全相同) -> pagecount=1
  9. 国产剧(12) 与 电视剧(2) 内容有重叠但 pagecount 不同(116/447), 带 area 筛选后结果
     完全不同 -> 12 是真分类; 但 2026-10-24 用户要求分类栏不再显示国产剧, 已移除顶级
     分类 12(电视剧下的「国产剧」子类型筛选保留, 仍走 tid=12)
 10. 农民版的图床替换规则 pic.lzzypic.com -> img.lzzyimg.com 已失效(站内图床现为
     img.lzipic.com / mg.lzipic.com / img.liangzipic.com, 两个旧域名实测都连不上) -> 已删
 11. ★ 图床修复(2026-10-23): 站内大量封面指向 iimg.lzipic.com, 该域 DNS 解析失败
     (与 mg./pic. 同属死域) -> 首页+分类+搜索实测 38% 的图是黑的。三域同路径在
     img.lzipic.com 上 13/13 全出图 -> _norm_pic 统一镜像到 img.lzipic.com。
     注: 验证图床必须**串行**请求, 并发会被 CDN 防护拦成全失败, 得出反向错误结论。
'''
import re
import sys
import time
import datetime
try:
    import requests  # noqa: F401  (可选依赖；网络统一走 _net)
except Exception:
    requests = None
try:
    from lxml import etree
except Exception:  # 极端精简宿主无 lxml 时仍允许源加载
    etree = None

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

# 共享 keep-alive 连接池(减少同域重复握手); 缺 _net.py 时退化为原 requests 行为
try:
    import _net
except Exception:
    class _net(object):   # 兜底：懒导入 requests，单文件搬走也能跑
        get = staticmethod(lambda *a, **k: __import__('requests').get(*a, **k))
        post = staticmethod(lambda *a, **k: __import__('requests').post(*a, **k))
        head = staticmethod(lambda *a, **k: __import__('requests').head(*a, **k))
        request = staticmethod(lambda *a, **k: __import__('requests').request(*a, **k))
_UA = ('Mozilla/5.0 (Linux; Android 10; LYA-AL00; HMSCore 6.4.0.312; GMSCore 20.15.16) '
       'AppleWebKit/537.36 (KHTML, like Gecko) Chrome/83.0.4103.106 HuaweiBrowser/11.0.4.300 '
       'Mobile Safari/537.36')

# ---------------------------------------------------------------- 筛选常量(全部实测过)
# 电影(1) / 电视剧(2) 的子类型; 动漫(4) 的子类实测与父类相同 -> 不挂。
# 注: 这里的 12(国产剧) 是「电视剧」的子类型筛选值, 与已删除的顶级分类 12 是同一个 tid,
#     作为筛选维度仍然有效(实测结果与电视剧不同), 故保留。
_NM_CATE_SUB = {
    '1': [('动作片', '5'), ('喜剧片', '6'), ('爱情片', '7'), ('科幻片', '8'), ('恐怖片', '9'),
          ('剧情片', '10'), ('战争片', '11'), ('惊悚片', '16'), ('奇幻片', '17')],
    '2': [('国产剧', '12'), ('港台剧', '13'), ('日韩剧', '14'), ('欧美剧', '15')],
}
_NM_AREAS = ['大陆', '香港', '台湾', '美国', '韩国', '日本', '泰国',
             '新加坡', '马来西亚', '印度', '英国', '法国', '加拿大']
_NM_SORTS = [('人气', 'hits'), ('评分', 'score')]
# 2026-10-24 用户要求删掉顶级分类「国产剧」(12) —— 与电视剧(2) 内容重叠, 面板上重复。
# (12 这个 tid 本身仍有效: 电视剧分类下的「国产剧」子类型筛选还在用, 见 _NM_CATE_SUB)
_NM_CLASSES = [
    {'type_name': '电影', 'type_id': '1'},
    {'type_name': '电视剧', 'type_id': '2'},
    {'type_name': '综艺', 'type_id': '3'},
    {'type_name': '动漫', 'type_id': '4'},
    {'type_name': '短剧', 'type_id': '26'},
]
_NM_PAGE_RE = re.compile(r'当前\s*:\s*\d+\s*/\s*(\d+)\s*页')
_NM_DETAIL_RE = re.compile(r'/vod-detail-id-(\d+)')
_NM_PLAY_RE = re.compile(r'/vod-play-id-(\d+)-src-(\d+)-num-(\d+)')
_NM_MAC_RE = re.compile(r"mac_url\s*=\s*'([^']*)'")

# ---------------------------------------------------------------- 图床
# 站内图床是 lzipic 系，多个入口指向同一套存储。
# 2026-10-23 串行实测：img.lzipic.com / img.liangzipic.com 全部可用（同路径字节数一致）；
# iimg.lzipic.com / mg.lzipic.com / pic.lzipic.com DNS 直接解析失败 -> 图全黑。
PIC_HOST_MAIN = 'https://img.lzipic.com'
_NM_PIC_DEAD_RE = re.compile(r'https?://(?:iimg|mg|pic)\.lzipic\.com')

def _nm_txt(node):
    if node is None:
        return ''
    try:
        return re.sub(r'\s+', ' ', ''.join(node.itertext())).strip()
    except Exception:
        return ''

def _nm_first(doc, xpaths):
    for xp in xpaths:
        try:
            r = doc.xpath(xp)
        except Exception:
            r = []
        for x in r:
            if isinstance(x, str):
                s = x.strip()
            else:
                s = _nm_txt(x)
            if s:
                return s
    return ''


class Spider(Spider):

    def init(self, extend=""):
        self.host = 'https://vip.wwgz.cn:5200'
        self.headers = {
            'User-Agent': _UA,
            'Referer': self.host + '/',
            'Accept': 'text/html,application/xhtml+xml',
            'Accept-Language': 'zh-CN,zh;q=0.9',
        }
        self.filters = self._build_filters()
        self._playCache = {}

    # ------------------------------------------------------------ 基础
    def getName(self):
        return '农民影视'

    def isVideoFormat(self, url):
        return False

    def manualVideoCheck(self):
        return False

    def destroy(self):
        try:
            self._playCache.clear()
        except Exception:
            pass

    def _get(self, url, retry=1):
        last = None
        for i in range(retry + 1):
            try:
                r = _net.get(url, headers=self.headers, timeout=12)
                r.encoding = r.apparent_encoding or 'utf-8'
                return r.text
            except Exception as e:
                last = e
                time.sleep(0.4)
        raise last if last else Exception('fetch failed')

    # ------------------------------------------------------------ 筛选表
    @staticmethod
    def _grp(key, name, pairs):
        return {
            'key': key,
            'name': name,
            'value': [{'n': '全部', 'v': ''}] + [{'n': n, 'v': v} for n, v in pairs],
        }

    def _build_filters(self):
        try:
            y0 = datetime.datetime.now().year
        except Exception:
            y0 = 2026
        years = [(str(y), str(y)) for y in range(y0, 2009, -1)]
        areas = [(a, a) for a in _NM_AREAS]
        sorts = list(_NM_SORTS)

        def base():
            return [self._grp('year', '年份', years),
                    self._grp('area', '地区', areas),
                    self._grp('by', '排序', sorts)]

        f = {}
        for tid in ('1', '2', '3', '4', '26'):      # 12 已于 2026-10-24 从分类里移除
            f[tid] = list(base())
        # 电影 / 电视剧 追加子类型(插到最前, 与站内顺序一致)
        for tid, subs in _NM_CATE_SUB.items():
            if tid in f:
                f[tid] = [self._grp('cateId', '类型', subs)] + f[tid]
        return f

    @staticmethod
    def _norm_extend(extend):
        if isinstance(extend, str) and extend:
            try:
                import json
                extend = json.loads(extend)
            except Exception:
                extend = {}
        if not isinstance(extend, dict):
            return {}
        out = {}
        for k, v in extend.items():
            s = '' if v is None else str(v).strip()
            if s and s.lower() not in ('all', '0', 'null', 'undefined'):
                out[str(k)] = s
        return out

    # ------------------------------------------------------------ 列表解析
    def _norm_pic(self, pic):
        """封面归一：补成绝对地址；失效图床入口同路径镜像到 img.lzipic.com。

        ★ 2026-10-23 实测（串行逐个验证，不要用并发——并发会触发图床 CDN 防护，
          把可用域误判成全死，金牌APP 那次就栽在这）：
          lzipic 系是同一套存储的两个可用入口 img.lzipic.com / img.liangzipic.com
          （同路径返回字节数完全一致，各 13/13 成功），而 iimg.lzipic.com /
          mg.lzipic.com / pic.lzipic.com **DNS 直接解析不出来**（gaierror，与站点
          是否可达无关）→ 这三域下的图全黑。实测首页+分类+搜索里 iimg 占 38%，
          就是「部分图标显示不出来」的主因。同路径换到 img.lzipic.com 后 100% 可出图。
        """
        if not pic:
            return ''
        pic = pic.strip()
        if pic.startswith('//'):
            pic = 'https:' + pic
        elif pic.startswith('/'):
            pic = self.host.rstrip('/') + pic
        # 死掉的图床入口 -> 同路径镜像到实测可用的主入口
        if _NM_PIC_DEAD_RE.search(pic):
            pic = _NM_PIC_DEAD_RE.sub(PIC_HOST_MAIN, pic)
        return pic

    def _parse_items(self, doc, limit=0):
        videos = []
        seen = set()
        # 首页顶部有轮播(swiper)条目, 它们没有 sBottom/covericon 备注且会抢先占位,
        # 导致去重后留下的全是"无备注"版本 -> 优先取正文列表区 globalPicList 的节点
        nodes = doc.xpath("//div[contains(@class,'globalPicList')]"
                          "//li//a[contains(@href,'vod-detail-id-')]")
        if not nodes:
            nodes = doc.xpath("//a[contains(@href,'vod-detail-id-')]")
        for a in nodes:
            href = a.get('href') or ''
            m = _NM_DETAIL_RE.search(href)
            if not m:
                continue
            vid = m.group(1)
            if vid in seen:
                continue
            seen.add(vid)
            anc = a.xpath('ancestor::li[1]')
            root = anc[0] if anc else a

            name = (a.get('title') or '').strip()
            if not name:
                name = _nm_first(root, [".//*[contains(@class,'sTit')]"])
            if not name:
                name = (root.xpath('.//img/@alt') or [''])[0].strip()

            pic = ''
            for attr in ('data-src', 'data-echo', 'src'):
                try:
                    v = root.xpath('.//img/@' + attr)
                except Exception:
                    v = []
                if v and v[0].strip():
                    pic = v[0].strip()
                    break
            pic = self._norm_pic(pic)

            # 农民版这里是 sBottom 原样取, 会带上评分的 "0.0" 尾巴 -> 过滤纯数字片段
            rm = ''
            sb = root.xpath(".//*[contains(@class,'sBottom')]")
            if sb:
                parts = [t.strip() for t in sb[0].xpath('.//text()') if t.strip()]
                parts = [p for p in parts if not re.match(r'^[\d.]+$', p)]
                if parts:
                    rm = parts[0]
            if not rm:
                rm = _nm_first(root, [".//*[contains(@class,'covericon')]",
                                      ".//*[contains(@class,'sStyle')]"])
            rm = rm.replace('状态:', '').replace('状态：', '').strip()

            videos.append({'vod_id': vid,
                           'vod_name': name,
                           'vod_pic': pic,
                           'vod_remarks': rm})
            if limit and len(videos) >= limit:
                break
        return videos

    @staticmethod
    def _pagecount(doc, page):
        txt = ''
        try:
            txt = re.sub(r'\s+', '', ''.join(
                doc.xpath("//div[contains(@class,'page')]//text()")))
        except Exception:
            pass
        m = _NM_PAGE_RE.search(txt)
        if m:
            try:
                return max(1, int(m.group(1)))
            except Exception:
                pass
        return page

    # ------------------------------------------------------------ 首页
    def homeContent(self, filter):
        result = {}
        result['class'] = [dict(c) for c in _NM_CLASSES]
        result['filters'] = self.filters if filter else {}
        result['list'] = []
        try:
            doc = etree.HTML(self._get(self.host))
            result['list'] = self._parse_items(doc)
        except Exception:
            pass
        return result

    def homeVideoContent(self):
        # ★ 2026-12-31 MarcoMovie：homeVideoContent 必须返回 {"list": [...]} 对象，
        #   原实现直接返回裸 list（self.homeContent(True).get('list') or []）。
        try:
            return {'list': self.homeContent(True).get('list') or []}
        except Exception:
            return {'list': []}

    # ------------------------------------------------------------ 分类
    def categoryContent(self, tid, pg, filter, extend):
        result = {'list': [], 'page': 1, 'pagecount': 1, 'limit': 30, 'total': 0}
        try:
            page = int(pg)
        except Exception:
            page = 1
        if page < 1:
            page = 1
        result['page'] = page
        try:
            try:
                from urllib.parse import quote
            except Exception:
                from urllib import quote
            ext = self._norm_extend(extend)
            cate = ext.get('cateId') or str(tid)
            by = ext.get('by') or ''
            year = ext.get('year') or ''
            area = ext.get('area') or ''
            url = ('%s/vod-list-id-%s-pg-%d-order--by-%s-class-0-year-%s-letter--area-%s-lang-.html'
                   % (self.host, cate, page, by, year, quote(area.encode('utf-8'))))

            doc = etree.HTML(self._get(url))
            videos = self._parse_items(doc)
            pc = self._pagecount(doc, page)
            if not videos:
                # 空页: 回退一页, 避免 TV 上白屏
                pc = max(1, page - 1) if page > 1 else 1
            result['list'] = videos
            result['pagecount'] = pc
            result['limit'] = len(videos) or 30
            result['total'] = pc * 30
        except Exception:
            result['pagecount'] = max(1, page - 1) if page > 1 else 1
        return result

    # ------------------------------------------------------------ 详情
    def detailContent(self, ids):
        result = {'list': []}
        try:
            sid = str(ids[0])
            m = _NM_DETAIL_RE.search(sid)
            vid = m.group(1) if m else sid.strip('/').split('/')[-1].split('.')[0]
            url = '%s/vod-detail-id-%s.html' % (self.host, vid)
            doc = etree.HTML(self._get(url))

            name = _nm_first(doc, ["//*[@class='title']"])
            if not name:
                t = doc.xpath('//title/text()')
                if t:
                    mm = re.search(r'《(.+?)》', t[0])
                    name = mm.group(1) if mm else t[0].split('-')[0]

            # 元信息: 状态/主演/导演/更新日期/年代/地区
            meta = {}
            for it in doc.xpath("//*[contains(@class,'desc_item')]"):
                t = re.sub(r'\s+', '', _nm_txt(it))
                if ':' in t:
                    k, v = t.split(':', 1)
                elif '：' in t:
                    k, v = t.split('：', 1)
                else:
                    continue
                meta[k.strip()] = v.strip()

            pic = ''
            try:
                v = doc.xpath("//section[contains(@class,'page-hd')]//img/@src")
                if not v:
                    v = doc.xpath('//img/@src')
                if v:
                    pic = v[0].strip()
            except Exception:
                pass
            if pic.startswith('//'):
                pic = 'https:' + pic
            elif pic and pic.startswith('/'):
                pic = self.host + pic
            pic = self._norm_pic(pic)

            content = _nm_first(doc, ["//*[contains(@class,'detail-con')]"])
            content = re.sub(r'^.*?简\s*介[：:]\s*', '', content).strip()

            # ---- 播放线路: #leftTabBox
            # 注意(农民版的坑): 线路名必须只取 .hd 下的 li; 用 tab_box('ul li') 会把
            # numList 里的「第N集」也当成一条线路 -> 1 条线路被拆成 20 条, 播放错位
            froms, urls = [], []
            box = doc.xpath("//*[@id='leftTabBox']")
            if box:
                box = box[0]
                names = [re.sub(r'\s+', '', _nm_txt(x))
                         for x in box.xpath(".//div[contains(@class,'hd')]//li")]
                names = [n for n in names if n]
                blocks = box.xpath(".//div[contains(@class,'bd')]//div[contains(@class,'numList')]")
                if not blocks:
                    blocks = box.xpath(".//div[contains(@class,'bd')]/*")
                for i, blk in enumerate(blocks):
                    eps = []
                    for a in blk.xpath('.//a[@href]'):
                        pm = _NM_PLAY_RE.search(a.get('href') or '')
                        if not pm:
                            continue
                        eps.append('%s$%s-%s-%s' % (
                            re.sub(r'\s+', '', _nm_txt(a)) or ('第%d集' % (len(eps) + 1)),
                            pm.group(1), pm.group(2), pm.group(3)))
                    if not eps:
                        continue
                    eps.reverse()          # 页面是倒序(06..01), 反转为正序
                    froms.append(names[i] if i < len(names) else ('线路%d' % (i + 1)))
                    urls.append('#'.join(eps))

            vod = {
                'vod_id': vid,
                'vod_name': name,
                'vod_pic': pic,
                'type_name': _nm_first(doc, ["//*[@class='type-title']"]),
                'vod_year': meta.get('年代', ''),
                'vod_area': meta.get('地区', ''),
                'vod_remarks': meta.get('状态', ''),
                'vod_actor': meta.get('主演', ''),
                'vod_director': meta.get('导演', ''),
                'vod_content': content,
                'vod_play_from': '$$$'.join(froms),
                'vod_play_url': '$$$'.join(urls),
            }
            result['list'] = [vod]
        except Exception:
            result['list'] = []
        return result

    # ------------------------------------------------------------ 搜索
    def searchContent(self, key, quick, pg="1"):
        result = {'list': [], 'page': 1, 'pagecount': 1, 'limit': 20, 'total': 0}
        try:
            page = int(pg)
        except Exception:
            page = 1
        result['page'] = max(1, page)
        try:
            try:
                from urllib.parse import quote
            except Exception:
                from urllib import quote
            url = '%s/index.php?m=vod-search&wd=%s' % (self.host, quote(key.encode('utf-8')))
            html = self._get(url, retry=1)
            doc = etree.HTML(html)
            videos = self._parse_items(doc)
            if not videos and len(html) < 3000:
                # 站点偶发返回极简页(限流/风控), 重试一次
                time.sleep(0.6)
                doc = etree.HTML(self._get(url, retry=1))
                videos = self._parse_items(doc)
            result['list'] = videos
            result['limit'] = len(videos) or 20
            result['total'] = len(videos)
        except Exception:
            pass
        return result

    # ------------------------------------------------------------ 播放
    def playerContent(self, flag, id, vipFlags):
        # 部分壳(OK影视/FongMi)会把整个选集条目 "名称$token" 直接传给 playerContent
        # (播放内核兼容性测试实测), 不剥集名前缀会解析失败; 仅当 "$" 前是纯集名时才剥,
        # 防止误伤 token 内部合法含 $ 的 URL(前缀含 /:?&= 等 URL 特征则不剥)。
        _ep_raw = str(id or '')
        if '$' in _ep_raw:
            _ep_h, _ep_t = _ep_raw.rsplit('$', 1)
            if _ep_h and len(_ep_h) <= 40 and not any(_c in _ep_h for _c in '/:?&='):
                id = _ep_t
        result = {'parse': 0, 'url': '', 'header': self.headers}
        s = str(id).strip()
        vid = src = num = ''
        try:
            m = re.search(r'(\d+)[-_@]+(\d+)[-_@]+(\d+)', s)
            if not m:
                raise Exception('bad id ' + s)
            vid, src, num = m.group(1), int(m.group(2)), int(m.group(3))

            cache = getattr(self, '_playCache', None)
            if cache is None:
                cache = self._playCache = {}
            mac = cache.get(vid)
            if mac is None:
                # mac_url 与 src/num 无关, 同一 vid 只抓一次即可拿到全部线路全部集数
                html = self._get('%s/vod-play-id-%s-src-1-num-1.html' % (self.host, vid))
                mm = _NM_MAC_RE.search(html)
                if not mm:
                    raise Exception('mac_url not found')
                mac = mm.group(1)
                cache[vid] = mac
                if len(cache) > 60:
                    cache.clear()

            lines = [x for x in mac.split('$$$') if x.strip()]
            if not lines:
                raise Exception('empty mac_url')
            line = lines[src - 1] if 0 < src <= len(lines) else lines[0]
            eps = [x for x in line.split('#') if x.strip()]
            ep = eps[num - 1] if 0 < num <= len(eps) else (eps[0] if eps else '')
            if not ep:
                raise Exception('episode not found')
            i = ep.find('http')
            if i < 0:
                raise Exception('no url in ' + ep[:40])
            result['url'] = ep[i:].strip()
            result['parse'] = 0
            return result
        except Exception:
            # 兜底: 农民版是丢裸 id(壳拿到的是 "35651-1-1", 没有任何意义),
            # 这里还原成完整播放页让壳去嗅探
            if vid:
                result['url'] = '%s/vod-play-id-%s-src-%s-num-%s.html' % (
                    self.host, vid, src or 1, num or 1)
            else:
                result['url'] = s
            result['parse'] = 1
            return result

    def localProxy(self, param):
        return None

    def liveContent(self, url):
        return None

# ============================================================================
# [自动补丁] 播放线路按实测分辨率/码率排序：3840 > 1920 > 1280 > 1080 > ...
#   （保留自农民影视版。该站实测存在「线路①/线路②」双线路, 补丁有意义;
#     只有 1 条线路时 _lq_sort 直接返回(n<2), 不产生额外探测开销。）
#   1. master m3u8 -> 读 RESOLUTION / BANDWIDTH（最准）
#   2. 媒体列表 m3u8 -> 首片体积 / 时长 估算码率（加密分片同样有效）
#   3. 以上都拿不到 -> 按线路名关键词兜底（4K/蓝光/1080P/720P...）
#   探测并发执行、单条 4s 超时、整体 3.5s 封顶、结果内存缓存；任何异常自动回退原顺序。
# ============================================================================
_LQ_UA = ('Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 '
          '(KHTML, like Gecko) Chrome/126.0.0.0 Safari/537.36')
_LQ_CACHE = {}
_LQ_TIERS = (3840, 1920, 1280, 1080, 854, 720, 640, 480)

def _lq_urlopen(url, headers=None, timeout=4, n=131072):
    import ssl
    from urllib.request import Request, urlopen, HTTPSHandler, build_opener
    h = {'User-Agent': _LQ_UA}
    if headers:
        try:
            h.update({str(k): str(v) for k, v in headers.items()})
        except Exception:
            pass
    try:
        ctx = ssl._create_unverified_context()
        op = build_opener(HTTPSHandler(context=ctx))
    except Exception:
        op = None
    req = Request(url, headers=h)
    r = op.open(req, timeout=timeout) if op else urlopen(req, timeout=timeout)
    try:
        return r, r.read(n)
    finally:
        try:
            r.close()
        except Exception:
            pass

def _lq_size(url, headers=None, timeout=4):
    """只求分片总字节数：Range 优先，不行再退普通 GET（只读少量就断开）。"""
    import re as _re
    h = {'User-Agent': _LQ_UA, 'Range': 'bytes=0-1023'}
    if headers:
        try:
            h.update({str(k): str(v) for k, v in headers.items()})
        except Exception:
            pass
    for _ in range(2):
        try:
            r, b = _lq_urlopen(url, h, timeout, 1024)
            cr = r.headers.get('Content-Range') or ''
            m = _re.search(r'/(\d+)\s*$', cr)
            if m:
                return int(m.group(1))
            try:
                v = int(r.headers.get('Content-Length') or 0)
            except Exception:
                v = 0
            if v > 0:
                return v
        except Exception:
            pass
    try:
        h2 = {'User-Agent': _LQ_UA}
        if headers:
            try:
                h2.update({str(k): str(v) for k, v in headers.items()})
            except Exception:
                pass
        r, b = _lq_urlopen(url, h2, timeout, 1024)
        return int(r.headers.get('Content-Length') or 0)
    except Exception:
        return 0

class _lqBR(object):
    """位读取器（exp-golomb 解析 SPS 用）"""

    def __init__(self, b):
        self.b = b
        self.p = 0

    def bit(self):
        i = self.p >> 3
        if i >= len(self.b):
            raise EOFError
        v = (self.b[i] >> (7 - (self.p & 7))) & 1
        self.p += 1
        return v

    def u(self, n):
        v = 0
        for _ in range(n):
            v = (v << 1) | self.bit()
        return v

    def ue(self):
        z = 0
        while self.bit() == 0:
            z += 1
            if z > 32:
                raise EOFError
        return 0 if z == 0 else (1 << z) - 1 + self.u(z)

    def se(self):
        k = self.ue()
        return (k + 1) // 2 if k % 2 else -(k // 2)

def _lq_derbsp(b):
    out = bytearray()
    i, n = 0, len(b)
    while i < n:
        if i + 2 < n and b[i] == 0 and b[i + 1] == 0 and b[i + 2] == 3:
            out += b[i:i + 2]
            i += 3
        else:
            out.append(b[i])
            i += 1
    return bytes(out)

def _lq_avc_size(b):
    """H.264 SPS（去掉起始码与 nal header）-> (width, height)"""
    try:
        br = _lqBR(_lq_derbsp(b))
        prof = br.u(8)
        br.u(8)
        br.u(8)
        br.ue()
        chroma = 1
        if prof in (100, 110, 122, 244, 44, 83, 86, 118, 128, 138, 139, 134, 135):
            chroma = br.ue()
            if chroma == 3:
                br.u(1)
            br.ue()
            br.ue()
            br.u(1)
            if br.u(1):
                for i in range(8 if chroma != 3 else 12):
                    if br.u(1):
                        last = nxt = 8
                        for _ in range(16 if i < 6 else 64):
                            if nxt != 0:
                                nxt = (last + br.se() + 256) % 256
                            last = nxt if nxt != 0 else last
        br.ue()
        poc = br.ue()
        if poc == 0:
            br.ue()
        elif poc == 1:
            br.u(1)
            br.se()
            br.se()
            for _ in range(br.ue()):
                br.se()
        br.ue()
        br.u(1)
        wmb = br.ue() + 1
        hmb = br.ue() + 1
        fmo = br.u(1)
        if not fmo:
            br.u(1)
        br.u(1)
        cl = cr = ct = cb = 0
        if br.u(1):
            cl, cr, ct, cb = br.ue(), br.ue(), br.ue(), br.ue()
        cx = 1 if chroma == 0 or chroma == 3 else 2
        cy = (2 - fmo) * (2 if chroma < 3 else 1)
        return max(wmb * 16 - (cl + cr) * cx, 0), max((2 - fmo) * hmb * 16 - (ct + cb) * cy, 0)
    except Exception:
        return None

def _lq_sniff(buf):
    """TS 分片里找分辨率：返回 (w, h, codec)；H.265 只识别不解码 SPS"""
    for pat, off in ((b'\x00\x00\x00\x01', 4), (b'\x00\x00\x01', 3)):
        i = buf.find(pat + b'\x67')
        if i >= 0:
            r = _lq_avc_size(bytes(buf[i + off + 1:i + off + 65]))
            if r and 200 < r[0] < 9000:
                return (r[0], r[1], 'AVC')
    if b'\x00\x00\x00\x01\x40' in buf or b'\x00\x00\x01\x40' in buf:
        return (0, 0, 'HEVC')
    return None

def _lq_probe(url, headers=None):
    """探测播放地址：返回 (width, bandwidth, bps_est, codec)
    master m3u8 -> RESOLUTION；媒体列表 -> 抓首片解 SPS；都不行 -> 用分片体积估码率。"""
    import re as _re
    try:
        r, body = _lq_urlopen(url, headers, 3, 49152)
        txt = body.decode('utf-8', 'ignore')
    except Exception:
        return (0, 0, 0, '')
    w = bw = bps = 0
    res = _re.findall(r'RESOLUTION=(\d+)x(\d+)', txt)
    bws = _re.findall(r'BANDWIDTH=(\d+)', txt)
    if res:
        w = max(int(a) for a, b in res)
    if bws:
        bw = max(int(x) for x in bws)
    if w or bw:
        return (w, bw, bw, '')
    codec = ''
    if txt.lstrip().startswith('#EXTM3U'):
        base = url.rsplit('/', 1)[0] + '/'
        segs = [l.strip() for l in txt.splitlines() if l.strip() and not l.startswith('#')]
        segs = [s if s.startswith('http') else base + s for s in segs]
        durs = [float(x) for x in _re.findall(r'#EXTINF:([0-9.]+)', txt)]
        d = durs[0] if durs and durs[0] > 0 else 10.0
        if segs:
            if '#EXT-X-KEY' in txt:
                # 加密分片解不出 SPS，只取体积估码率
                sz = _lq_size(segs[0], headers)
                if sz > 0:
                    bps = int(sz * 8 / d)
            else:
                # 一次请求同时拿：分片总体积(响应头) + 前 32KB(解 SPS)
                try:
                    r2, tb = _lq_urlopen(segs[0], headers, 3, 32768)
                    cr = r2.headers.get('Content-Range') or ''
                    m = _re.search(r'/(\d+)\s*$', cr)
                    sz = int(m.group(1)) if m else int(r2.headers.get('Content-Length') or 0)
                    if sz > 0:
                        bps = int(sz * 8 / d)
                    sn = _lq_sniff(bytes(tb))
                    if sn:
                        w, codec = sn[0], sn[2]
                except Exception:
                    pass
    return (w, bw, bps, codec)

def _lq_snap(w):
    """实测宽度吸附到档位：3840 > 1920 > 1280 > 1080 > ..."""
    if w >= 3000:
        return 3840
    if w >= 1500:
        return 1920
    if w >= 1150:
        return 1280
    if w >= 900:
        return 1080
    for t in _LQ_TIERS:
        if w >= t:
            return t
    return 0

def _lq_tier_by_bps(bps):
    """实测校准：真 4K 线路 2.3~3.3 Mbps，1080P 约 1.2~1.4 Mbps，720P 约 0.6~1 Mbps"""
    if bps >= 2000000:
        return 3840
    if bps >= 1200000:
        return 1920
    if bps >= 600000:
        return 1280
    return 1080

def _lq_name_tier(name, raw=False):
    """线路名兜底档位。raw=True 时给原始（偏乐观）档位，用于同档内的次级比较。
    实测证明"名字带4K"大量名不副实（如「超级无敌4K」实测仅 1280x534），
    因此兜底时把 4K 名称降一档到 1920，避免假 4K 压住真 4K。"""
    import re as _re
    s = (name or '')
    if _re.search(r'(4K|2160|UHD|3840|原盘)', s, _re.I):
        return 3840 if raw else 1920
    if _re.search(r'(1080\s*[pPiI]|1920|超清|BD|蓝光)', s, _re.I):
        return 1920
    if _re.search(r'(720\s*[pPiI]|1280|高清)', s, _re.I):
        return 1280
    if _re.search(r'(1080|540|标清|流畅)', s, _re.I):
        return 1080
    return 0

def _lq_tier_by_name(name):
    return _lq_name_tier(name, False)

def _lq_metric(w, bw, bps):
    """统一量纲 0~1，供同档位内比较"""
    if w:
        return min(w, 3840) / 3840.0
    if bps:
        return min(bps, 20000000) / 20000000.0
    if bw:
        return min(bw, 20000000) / 20000000.0
    return 0.0

def _lq_key(name, w=0, bw=0, bps=0, codec='', np=0):
    """越小越靠前：(档位序号, 无实测=1, -质量分, -名称原始档位分)
    —— 有实测数据的线路优先于只靠名字猜的线路。
    H.265 线路解析不到 SPS（位解析成本高），改为信任线路名（HEVC+4K 基本就是真 4K）。"""
    has = 1 if (w or bps or bw or codec) else 0
    if w:
        tier = _lq_snap(w)
    elif codec == 'HEVC':
        tier = _lq_name_tier(name, True)
    elif bps:
        tier = _lq_tier_by_bps(bps)
    elif bw:
        tier = _lq_tier_by_bps(bw)
    else:
        tier = _lq_tier_by_name(name)
    try:
        ti = _LQ_TIERS.index(tier) if tier in _LQ_TIERS else 99
    except Exception:
        ti = 99
    # 第 1 键：需要解析(parse!=0)的线路一律排在免解析直链之后，
    # 避免默认播放第一条就去走解析站 -> 解析失败
    return (1 if np else 0, ti, 0 if has else 1, -_lq_metric(w, bw, bps),
            -_lq_name_tier(name, True) / 3840.0)

def _lq_sort(sp, frms, urls):
    """按实测档位重排线路（并发探测，失败保持原相对顺序）"""
    import threading
    n = min(len(frms), len(urls))
    if n < 2:
        return frms, urls
    info = [{'w': 0, 'bw': 0, 'bps': 0, 'codec': '', 'np': 0} for _ in range(n)]

    def work(i):
        try:
            play = (urls[i].split('#')[0].split('$')[-1]).strip()
            if not play:
                return
            ck = (frms[i], play)
            if ck in _LQ_CACHE:
                for _k in ('w', 'bw', 'bps', 'codec', 'np'):
                    info[i][_k] = _LQ_CACHE[ck].get(_k, info[i].get(_k, 0))
                return
            p = sp.playerContent(frms[i], play, [])
            if not isinstance(p, dict):
                return
            if p.get('parse') != 0:
                info[i]['np'] = 1        # 需要解析/嗅探的线路，排序时降到直链之后
                return
            u = p.get('url') or ''
            if not isinstance(u, str) or not u.startswith('http') or '127.0.0.1' in u:
                return
            w, bw, bps, cd = _lq_probe(u, p.get('header'))
            # 逐字段赋值，绝不能整体替换 info[i]（会把 'np' 键弄丢 -> KeyError）
            info[i]['w'], info[i]['bw'] = w, bw
            info[i]['bps'], info[i]['codec'] = bps, cd
            info[i]['np'] = 0
            _LQ_CACHE[ck] = dict(info[i])
        except Exception:
            pass

    import time as _lq_time
    # 只对"名称档位"最高的前 6 条做实测（真 4K 一般名字就带 4K，必在探测范围内），
    # 其余按名称档位排在后面，避免线路多时详情等太久
    cand = sorted(range(n), key=lambda i: (-_lq_name_tier(frms[i], True), i))[:6]
    ths = []
    for i in cand:
        t = threading.Thread(target=work, args=(i,))
        t.daemon = True
        try:
            t.start()
            ths.append(t)
        except Exception:
            work(i)
    # 总时限 3.5 秒（不是每线程各 3.5 秒），超时未返回的线路自动回退到名称档位
    _lq_dl = _lq_time.time() + 3.5
    for t in ths:
        t.join(max(0.05, _lq_dl - _lq_time.time()))
    keys = [_lq_key(frms[i], info[i].get('w', 0), info[i].get('bw', 0),
                    info[i].get('bps', 0), info[i].get('codec', ''),
                    info[i].get('np', 0)) for i in range(n)]
    order = sorted(range(n), key=lambda i: (keys[i], i))
    return [frms[i] for i in order], [urls[i] for i in order]

import json as _lq_json
import os as _lq_os
import tempfile as _lq_tempfile
import threading as _lq_threading

# ----------------------------------------------------------------------------
# 2026-12-26 详情提速重构：详情同步路径零网络探测
# 旧版 _lq_apply → _lq_sort 在详情返回前同步并发探测 6 条线路，实测「爱奇艺」
# 线路 playerContent 单独 2.72s，把详情从原始接口 0.43s 拖到 3.22s（总时限 3.5s）。
# 现改为：① 按「磁盘持久化的实测画质缓存 + 静态线路信誉档位」立即排序，详情零等待；
# ② 只把未缓存的前 3 条高价值候选交给 daemon 线程后台探测，结果写磁盘缓存
#    （tempdir/xpg_lq_cache.json，按线路名，TTL 7 天），后续任何剧集直接命中。
# ----------------------------------------------------------------------------
_LQ_DISK_CACHE = _lq_os.path.join(_lq_tempfile.gettempdir(), 'lq_cache_7d74ebd3.json')
_LQ_DISK_TTL = 7 * 86400
_LQ_DISK_LOCK = _lq_threading.Lock()
_LQ_BG_MIN = 3
_LQ_BG_DL = 2.0
# 静态信誉档位（2026-12-26 多条详情实测：zijian/fym 真高码率，Ksvideo/bytedance 常假 4K）
_LQ_SRC_RANK = (
    ('zijianm3u8', 3840), ('fym3u8', 3840), ('bfzym3u8', 1920),
    ('ksvideo', 1280), ('bytedance', 1280),
)


def _lq_disk_load():
    try:
        with _LQ_DISK_LOCK:
            now = __import__("time").time()
            if _lq_os.path.exists(_LQ_DISK_CACHE):
                d = _lq_json.load(open(_LQ_DISK_CACHE, encoding='utf-8'))
                items = d.get('items') or {}
                if isinstance(items, dict):
                    return {k: v for k, v in items.items()
                            if isinstance(v, dict) and now - float(v.get('ts') or 0) < _LQ_DISK_TTL}
    except Exception:
        pass
    return {}


_LQ_DISK = _lq_disk_load()


def _lq_disk_get(name):
    return _LQ_DISK.get(str(name or ''))


def _lq_disk_put(name, info):
    try:
        with _LQ_DISK_LOCK:
            _LQ_DISK[str(name or '')] = dict(info)
            tmp = _LQ_DISK_CACHE + '.tmp'
            with open(tmp, 'w', encoding='utf-8') as f:
                _lq_json.dump({'items': _LQ_DISK}, f)
            _lq_os.replace(tmp, _LQ_DISK_CACHE)
    except Exception:
        pass


def _lq_static_tier(name):
    low = str(name or '').lower()
    for src, tier in _LQ_SRC_RANK:
        if src in low:
            return tier
    # 未知来源按名称档位兜底，无关键词取中性 1920，避免被压到末位
    return _lq_name_tier(name, True) or 1920


def _lq_static_key(name):
    """越小越靠前：实测缓存 > 静态信誉档位 > 名称原始档位（与 _lq_key 同 5 元组口径）"""
    info = _lq_disk_get(name)
    if info:
        return _lq_key(name, info.get('w', 0), info.get('bw', 0),
                       info.get('bps', 0), info.get('codec', ''), info.get('np', 0))
    tier = _lq_static_tier(name)
    try:
        ti = _LQ_TIERS.index(tier) if tier in _LQ_TIERS else 99
    except Exception:
        ti = 99
    return (0, ti, 1, 0.0, -_lq_name_tier(name, True) / 3840.0)


def _lq_bg_probe(sp, frms, urls):
    """后台探测未缓存的高价值线路，不阻塞详情返回"""
    try:
        todo = []
        for i, name in enumerate(frms):
            if _lq_disk_get(name) is not None:
                continue
            play = (urls[i].split('#')[0].split('$')[-1]).strip()
            if play:
                todo.append((i, name, play))
        todo.sort(key=lambda x: (-_lq_static_tier(x[1]), x[0]))
        todo = todo[:_LQ_BG_MIN]
        if not todo:
            return

        def work():
            dl = __import__("time").time() + _LQ_BG_DL
            for _i, name, play in todo:
                if __import__("time").time() > dl:
                    break
                try:
                    p = sp.playerContent(name, play, [])
                    if not isinstance(p, dict) or p.get('parse') != 0:
                        continue
                    u = p.get('url') or ''
                    if not isinstance(u, str) or not u.startswith('http') or '127.0.0.1' in u:
                        continue
                    w, bw, bps, cd = _lq_probe(u, p.get('header'))
                    info = {'w': w, 'bw': bw, 'bps': bps, 'codec': cd, 'np': 0, 'ts': __import__("time").time()}
                    _lq_disk_put(name, info)
                    _LQ_CACHE[(name, play)] = info
                except Exception:
                    continue

        _lq_threading.Thread(target=work, daemon=True).start()
    except Exception:
        pass


def _lq_apply(sp, result):
    if not isinstance(result, dict):
        return result
    lst = result.get('list') or []
    for v in lst:
        try:
            f = v.get('vod_play_from') or ''
            u = v.get('vod_play_url') or ''
            if '$$$' not in f or '$$$' not in u:
                continue
            # 不能用 if x 过滤空段：某条线路没集数时会让「线路名」与「播放值」整体错位，
            # 播放时拿到别的线路的值 -> 解析失败。必须原样切分且要求两段数量相等。
            frms = f.split('$$$')
            urls = u.split('$$$')
            if len(frms) != len(urls):
                continue
            order = sorted(range(len(frms)), key=lambda i: (_lq_static_key(frms[i]), i))
            nf = [frms[i] for i in order]
            nu = [urls[i] for i in order]
            v['vod_play_from'] = '$$$'.join(nf)
            v['vod_play_url'] = '$$$'.join(nu)
            _lq_bg_probe(sp, nf, nu)
        except Exception:
            continue
    return result
try:
    _lq_orig = Spider.detailContent

    def _lq_detailContent(self, ids, _o=_lq_orig):
        r = _o(self, ids)
        try:
            return _lq_apply(self, r)
        except Exception:
            return r

    Spider.detailContent = _lq_detailContent
except Exception:
    pass
# ======================= [自动补丁结束] 线路按码率排序 =======================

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
