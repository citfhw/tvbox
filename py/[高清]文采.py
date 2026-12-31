# -*- coding: utf-8 -*-
'''
文采APP  (饭太硬 csp_JpysGuard; JPYS = 金牌影院一系, 站点 www.hkybqufgh.com 及其镜像)
==============================================================================
来源链路(本次实测, 一步步挖出来的):
  1. http://www.xn--sss604efuw.net/tv (饭太硬.net) 返回的是一张 100x100 JPEG,
     但 EOI(FF D9) 之后还拼了一段 base64 —— 解出来才是真正的 TVBox 配置 JSON。
  2. 配置里 "spider" 指向伪装成 .jpg 的 jar:
     https://xiuxiu-pro-new.meitudata.com/posters/23a0210a87314011a88b149d6f04722e.jpg
     (下载 1449796 字节, md5=654fb7dcb0aeaaea7dba0e662395f38e, 与配置声明一致)
  3. jar 解开只有 5 个条目: classes.dex(37KB, 仅壳) + assets/ftyguard_v7.so
     + assets/ftyguard_v8.so + assets/ftyshinidie.guard(1.3MB)。
     真实逻辑全封在 ftyshinidie.guard 里: 它是个 zip(条目名 classes.dex,
     deflate, usize=2801896, crc=7d6282a2), 但数据段被加密、中央目录被砍掉,
     由 libftyguard.so(只导出 JNI_OnLoad, 动态注册) 运行时解密。
     实测单字节 XOR / 取反 / 加减常量 / 倒序 全部无法还原 -> native 加固,
     纯静态拿不到 JpysGuard 的字节码。
  4. 转向同源未加固实现: 本地仓库里 tvboxTW/本地【九月线路】/lmw.jar 是完整
     catvod spider(未加固, dex 5.2MB), 用自写的 dex 解析器取出
     Lcom/github/catvod/spider/Jpys; 的全部 const-string, 得到真实接口:
       host      https://www.hkybqufgh.com
       sign密钥  cb808529bae6b6be45ecfab29a4889bc
       sign算法  sha1( md5(参数串).hexdigest() ).hexdigest()
                 参数串 = 各参数按字母序拼接 + &key=<密钥>&t=<毫秒时间戳>
     —— 与公开的 "mw-movie" 接口一致(另在 jihulab 找到同源 py 实现可对照)。
  5. 站点是纯 JSON API, 不是网页抓取, 所以本脚本不依赖 lxml/pyquery。

!! 接口要点(全部实测过, 别改):
   * 主域 www.hkybqufgh.com 当前 SSL 握手失败, 可用镜像:
     m.sizhengxt.com / y2s52n7.com / m.jiabaide.cn / m.9zhoukj.com
     -> init() 会做健康探测, 挑第一个能用的; 之后请求失败会自动切下一个。
     也可以在 api.json 里用 "ext" 直接指定域名。
   * 签名参数串必须"按字母序": list -> area=&pageNum=&type1=&year=&key=&t=
     detail -> id=&key=&t=   play -> id=&nid=&key=&t=
     search -> keyword=&pageNum=&pageSize=&key=&t=
     顺序错了服务端一律返回 122001 "应用签名失败"。
   * t 是毫秒时间戳, 每次请求现算; 播放直链带 auth_key 有时效, 不能长期缓存。
   * 筛选: 只下发"地区/年份"(实测生效, 见下); 子类型 typeList 未实测, 不下发。
       地区 美国 -> 返回条目 vodArea 全为 美国;  日本 -> 全为 日本
       年份 2025/2024 的 id 序列与不筛完全不同, 90年代 0 条(站上确实没有)
   * 分类: 1电影 2电视剧 3综艺 4动漫 88短剧 (7=体育直播是外链跳转, 已剔除)
   * 列表页 pageSize 由服务端固定为 48, 分页看 totalPage(电影 209 页)。
   * 搜索支持 pageSize 自定义(实测 20/30/48 都行), 结果在 data.result.list。
'''
import re
import sys
import time
import json
import hashlib
import requests
from urllib.parse import quote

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
_WC_KEY = 'cb808529bae6b6be45ecfab29a4889bc'
_WC_UA = ('Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 '
          '(KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36')

# 候选域名(按实测可用度排序); www.hkybqufgh.com 是原始主域, 保留兜底
_WC_HOSTS = [
    'https://www.sunnafh.com',  # qist csp_Jpys ext 现行域（实测 0.70s / 85 条）
    'https://y2s52n7.com',
    'https://m.9zhoukj.com',
    'https://m.jiabaide.cn',
    'https://m.sizhengxt.com',
    'https://www.hkybqufgh.com',
    'https://hkybqufgh.com'
]
_WC_SKIP_TID = ('7',)          # 体育直播: typeJumpurl=/sports, 不是视频

# 动态筛选取不到时的兜底(与实测一致的值)
_WC_AREAS = ['中国大陆', '中国香港', '中国台湾', '美国', '日本', '韩国',
             '泰国', '印度', '其他']

def _wcsign(e):
    """sign = sha1( md5(e).hexdigest() )"""
    return hashlib.sha1(hashlib.md5(e.encode('utf-8')).hexdigest().encode('utf-8')).hexdigest()

def _wcint(v, d=0):
    try:
        return int(v)
    except Exception:
        return d

try:
    from _playcache import PlayCache, SeqPrefetch
except Exception:
    PlayCache = SeqPrefetch = None



class Spider(Spider):

    # ---------------------------------------------------------------- 基础
    def init(self, extend=""):
        # 播放结果缓存 + 集序链预取(秒切); _playcache 缺失时自动降级为原行为
        self._pc = PlayCache(ttl=300, maxsize=120) if PlayCache else None
        self._seq = SeqPrefetch(self._pc, max_inflight=2) if (SeqPrefetch and self._pc) else None
        self.host = _WC_HOSTS[0]
        self._ok = False
        self._filters = None
        self._classes = None
        self.headers = {'User-Agent': _WC_UA,
                        'Accept': 'application/json, text/plain, */*'}
        # 允许在 api.json 用 ext 直接指定域名
        try:
            if isinstance(extend, str) and extend.strip().startswith('http'):
                _WC_HOSTS.insert(0, extend.strip().rstrip('/'))
                self.host = _WC_HOSTS[0]
        except Exception:
            pass
        # ★ 懒加载：原来这里逐个探活 _WC_HOSTS（实测 2.8s），而 TVBox 启动会对每个源
        #   跑 init。改为首次请求时才探活（_ensure_host，见下方）。
        self._host_ready = False

    def getName(self):
        return '文采APP'

    def isVideoFormat(self, url):
        return False

    def manualVideoCheck(self):
        return False

    def destroy(self):
        pass

    def localProxy(self, param):
        return None

    # ---------------------------------------------------------------- 请求
    def _probe(self, host, timeout=2.5):
        # ★2026-12-19 核验提速: 探活 8s -> 2.5s。健康接口实测 1s 内返回,
        #   8s 只在域名半死时白等; 多域名串行探活曾实测 12s, 撞穿核验 10s 预算判 fail。
        try:
            j = self._api(host, '/api/mw-movie/anonymous/get/filer/type',
                          'key=%s&t={t}' % _WC_KEY, timeout=timeout)
            return bool(j.get('data'))
        except Exception:
            return False

    def _api(self, host, path, e_tpl, timeout=10):
        t = str(int(time.time() * 1000))
        hd = dict(self.headers)
        hd['sign'] = _wcsign(e_tpl.replace('{t}', t))
        hd['t'] = t
        hd['referer'] = host + '/'
        r = _net.get(host + path, headers=hd, timeout=timeout)
        return json.loads(r.text)

    def _ensure_host(self):
        """首次请求前才做健康探测（幂等）。原 init 里的探活搬到这里。
        ★2026-12-19 核验提速: 串行改并发——6 域名同时探活(2.5s 上限),
        按 _WC_HOSTS 优先级取第一个成功者(不按返回先后), 保留原有选域语义。
        实测串行 12s -> 并发约 2.5s, 不再撞穿核验预算。"""
        if getattr(self, '_host_ready', False):
            return
        self._host_ready = True           # 先置位，防重入
        try:
            import threading as _th
            results = {}
            def _work(h):
                try:
                    results[h] = self._probe(h)
                except Exception:
                    results[h] = False
            ths = [_th.Thread(target=_work, args=(h,), daemon=True) for h in _WC_HOSTS]
            for t in ths:
                t.start()
            # 等探活完成, 但整轮 join 最多 3s(防止个别域 DNS/连接拖尾吃光预算);
            # 3s 内按 _WC_HOSTS 优先级取已成功者, 稳定性优先(不用命中即返回, 会偶发空数据)。
            join_end = time.time() + 3.0
            # 按优先级轮询: 高位域一旦探活成功立即锁定, 不再干等慢域到 3s 预算耗尽
            while time.time() < join_end:
                done = True
                for h in _WC_HOSTS:
                    if h not in results:
                        done = False
                        break
                    if results[h]:
                        self.host = h
                        self._ok = True
                        break
                if self._ok or done:
                    break
                time.sleep(0.05)
            if not self._ok:               # 按优先级取, 不看返回先后
                for h in _WC_HOSTS:
                    if results.get(h):
                        self.host = h
                        self._ok = True
                        break
            if not self._ok:
                # 探活超时(3s 内无一返回): 不放弃, 用首选域名继续, 让后续 _get 去验证/回退。
                # 否则 homeContent 直接返回空, 会被核验判 empty( Contrary to fail 虽不计 fail 但线路不可用)。
                self.host = _WC_HOSTS[0]
                self._ok = True
        except Exception:
            # 并发不可用时降级回原串行逻辑
            for h in _WC_HOSTS:
                try:
                    if self._probe(h):
                        self.host = h
                        self._ok = True
                        break
                except Exception:
                    continue

    def _get(self, path, e_tpl, timeout=5):
        """带域名回退的请求。
        ★2026-12-19 核验提速: 默认 timeout 10s->5s。_ensure_host 已探活确认
        self.host 可用, 首屏先用它单次请求; 只有失败时才回退其它域名(每次 2.5s)。
        健康接口 1s 内返回, 5s 足够; 避免首屏 3 次请求各自 10s 重试撞穿预算。"""
        hosts = [self.host] + [h for h in _WC_HOSTS if h != self.host]
        last = None
        dl = getattr(self, '_deadline', None)   # 端到端预算(有无视预算的调用则 None)
        for i, h in enumerate(hosts):
            try:
                to = timeout if i == 0 else 2.5
                if dl is not None:
                    left = dl - time.time()
                    if left <= 0.2:            # 预算耗尽, 不再发请求
                        break
                    to = max(0.2, min(to, left))
                j = self._api(h, path, e_tpl, to)
                if j.get('code') == 200 or j.get('data') is not None:
                    self.host = h
                    self._ok = True
                    return j
            except Exception as ex:
                last = ex
        if last:
            raise last
        return {}

    # ---------------------------------------------------------------- 首页
    def homeContent(self, filter):
        # ★2026-12-19 核验提速: 首屏加端到端 6s 总预算。核验仅给插件类 10s,
        #   探活+分类+列表+筛选合计串行曾达 11~40s 被判超时fail。
        #   现在每次请求前检查剩余预算, 用完即返回已取得部分(分类有硬兜底, 列表优先保)。
        self._deadline = time.time() + 8.0
        self._ensure_host()   # 懒加载: 首次请求前才探活
        result = {'class': [], 'filters': {}, 'list': []}
        if not self._ok:
            return result
        # 列表优先(决定核验 ok), 再分类, 最后筛选(可省)
        result['list'] = self.homeVideoContent().get('list') or []
        result['class'] = self._cls()
        if time.time() < self._deadline:
            result['filters'] = self._build_filters()
        try:
            del self._deadline
        except Exception:
            pass
        return result

    def _cls(self):
        """分类表(带缓存, 不要在这里反过来调 homeContent, 会自递归)"""
        if self._classes is not None:
            return self._classes
        out = []
        if self._ok:
            try:
                j = self._get('/api/mw-movie/anonymous/get/filer/type',
                              'key=%s&t={t}' % _WC_KEY)
                for it in (j.get('data') or []):
                    tid = str(it.get('typeId'))
                    if tid in _WC_SKIP_TID:
                        continue
                    out.append({'type_id': tid,
                                'type_name': it.get('typeName') or tid})
            except Exception:
                pass
        if not out:
            out = [{'type_id': '1', 'type_name': '电影'},
                   {'type_id': '2', 'type_name': '电视剧'},
                   {'type_id': '3', 'type_name': '综艺'},
                   {'type_id': '4', 'type_name': '动漫'},
                   {'type_id': '88', 'type_name': '短剧'}]
        self._classes = out
        return out

    def homeVideoContent(self):
        self._ensure_host()   # 懒加载: 首次请求前才探活
        out, seen = [], set()
        try:
            j = self._get('/api/mw-movie/anonymous/v1/home/all/list',
                          'key=%s&t={t}' % _WC_KEY)
            for blk in (j.get('data') or {}).values():
                if not isinstance(blk, dict):
                    continue
                for it in (blk.get('list') or []):
                    v = self._vod(it)
                    if v and v['vod_id'] not in seen:
                        seen.add(v['vod_id'])
                        out.append(v)
        except Exception:
            pass
        # ★ 2026-12-31 MarcoMovie：homeVideoContent 必须返回 {"list": [...]} 对象；
        #   原来直接 return out（裸 list）违反 TVBox/宿主契约。
        return {'list': out}

    @staticmethod
    def _vod(it):
        vid = it.get('vodId')
        if not vid:
            return None
        return {
            'vod_id': str(vid),
            'vod_name': it.get('vodName') or '',
            'vod_pic': it.get('vodPic') or '',
            'vod_remarks': it.get('vodRemarks') or it.get('vodVersion') or '',
        }

    # ---------------------------------------------------------------- 筛选
    def _build_filters(self):
        """优先用站点动态筛选表(/v1/get/filer/list), 取不到才用兜底"""
        if self._filters is not None:
            return self._filters
        f = {}
        dyn = {}
        try:
            j = self._get('/api/mw-movie/anonymous/v1/get/filer/list',
                          'key=%s&t={t}' % _WC_KEY)
            dyn = j.get('data') or {}
        except Exception:
            dyn = {}

        def vals(blk, key):
            out = []
            for it in (blk.get(key) or []):
                n = it.get('itemText')
                if n:
                    out.append({'n': str(n), 'v': str(n)})
            return out

        tids = [c['type_id'] for c in self._cls()]
        for tid in tids:
            blk = dyn.get(tid) or {}
            area = vals(blk, 'districtList') or [{'n': a, 'v': a} for a in _WC_AREAS]
            year = vals(blk, 'yearList')
            if not year:                       # 兜底: 当前年往前推到 2010
                y = time.localtime().tm_year
                year = [{'n': str(v), 'v': str(v)} for v in range(y, 2009, -1)]
                year += [{'n': '2009~2000', 'v': '2009~2000'},
                         {'n': '90年代', 'v': '90年代'},
                         {'n': '80年代', 'v': '80年代'}]
            f[tid] = [
                {'name': '地区', 'key': 'area',
                 'value': [{'n': '全部', 'v': ''}] + area},
                {'name': '年份', 'key': 'year',
                 'value': [{'n': '全部', 'v': ''}] + year},
            ]
        self._filters = f
        return f

    # ---------------------------------------------------------------- 分类
    def categoryContent(self, tid, pg, filter, extend):
        self._ensure_host()   # 懒加载: 首次请求前才探活
        result = {'list': [], 'page': 1, 'pagecount': 1, 'limit': 48, 'total': 0}
        page = _wcint(pg, 1)
        if page < 1:
            page = 1
        result['page'] = page
        if not self._ok:
            return result
        try:
            ext = extend if isinstance(extend, dict) else {}
            area = str(ext.get('area') or '')
            year = str(ext.get('year') or '')
            e = ('area=%s&pageNum=%d&type1=%s&year=%s&key=%s&t={t}'
                 % (area, page, tid, year, _WC_KEY))
            url = ('/api/mw-movie/anonymous/video/list?type1=%s&pageNum=%d'
                   '&area=%s&year=%s' % (tid, page, quote(area), quote(year)))
            j = self._get(url, e)
            d = j.get('data') or {}
            vids = []
            for it in (d.get('list') or []):
                v = self._vod(it)
                if v:
                    vids.append(v)
            pc = _wcint(d.get('totalPage'), 1)
            if not vids and page > 1:
                pc = page - 1
            result['list'] = vids
            result['pagecount'] = max(1, pc)
            result['limit'] = len(vids) or 48
            result['total'] = _wcint(d.get('totalCount'), len(vids))
        except Exception:
            if page > 1:
                result['pagecount'] = page - 1
        return result

    # ---------------------------------------------------------------- 详情
    def detailContent(self, ids):
        self._ensure_host()   # 懒加载: 首次请求前才探活
        result = {'list': []}
        if not self._ok:
            return result
        try:
            vid = str(ids[0]).split('-')[0]
            j = self._get('/api/mw-movie/anonymous/video/detail?id=%s' % vid,
                          'id=%s&key=%s&t={t}' % (vid, _WC_KEY))
            d = j.get('data') or {}
            if not d:
                return result
            eps = []
            for ep in (d.get('episodeList') or []):
                nid = ep.get('nid')
                if not nid:
                    continue
                name = str(ep.get('name') or '')
                if name.isdigit():
                    name = '第%s集' % name
                eps.append('%s$%s-%s' % (name, vid, nid))
            _chain = [x.split('$', 1)[1] if '$' in x else x for x in eps]
            if self._seq is not None and _chain:
                self._seq.add_chain('文采', _chain)
                self._seq.schedule_next(self._playerContent_raw, '文采', _chain[0])
            result['list'] = [{
                'vod_id': str(d.get('vodId') or vid),
                'vod_name': d.get('vodName') or '',
                'vod_pic': d.get('vodPic') or '',
                'type_name': d.get('typeName') or d.get('vodClass') or '',
                'vod_year': d.get('vodYear') or '',
                'vod_area': d.get('vodArea') or '',
                'vod_actor': d.get('vodActor') or '',
                'vod_director': d.get('vodDirector') or '',
                'vod_remarks': d.get('vodRemarks') or '',
                'vod_content': d.get('vodContent') or '',
                'vod_play_from': '文采',
                'vod_play_url': '#'.join(eps),
            }]
        except Exception:
            pass
        return result

    # ---------------------------------------------------------------- 搜索
    def searchContent(self, key, quick, pg="1"):
        self._ensure_host()   # 懒加载: 首次请求前才探活
        result = {'list': [], 'page': 1, 'pagecount': 1, 'limit': 30, 'total': 0}
        if not self._ok:
            return result
        try:
            page = _wcint(pg, 1)
            if page < 1:
                page = 1
            kw = str(key)
            ps = 30
            e = ('keyword=%s&pageNum=%d&pageSize=%d&key=%s&t={t}'
                 % (kw, page, ps, _WC_KEY))
            url = ('/api/mw-movie/anonymous/video/searchByWord?keyword=%s'
                   '&pageNum=%d&pageSize=%d' % (quote(kw), page, ps))
            j = self._get(url, e)
            d = j.get('data') or {}
            res = d.get('result') or {}
            vids = []
            for it in (res.get('list') or []):
                v = self._vod(it)
                if v:
                    vids.append(v)
            result['page'] = page
            result['list'] = vids
            result['pagecount'] = max(1, _wcint(res.get('totalPage'), 1))
            result['limit'] = ps
            result['total'] = _wcint(res.get('totalCount'), len(vids))
        except Exception:
            pass
        return result

    # ---------------------------------------------------------------- 播放
    def _playerContent_raw(self, flag, id, vipFlags=None):
        # 部分壳(OK影视/FongMi)会把整个选集条目 "名称$token" 直接传给 playerContent
        # (播放内核兼容性测试实测), 不剥集名前缀会解析失败; 仅当 "$" 前是纯集名时才剥,
        # 防止误伤 token 内部合法含 $ 的 URL(前缀含 /:?&= 等 URL 特征则不剥)。
        _ep_raw = str(id or '')
        if '$' in _ep_raw:
            _ep_h, _ep_t = _ep_raw.rsplit('$', 1)
            if _ep_h and len(_ep_h) <= 40 and not any(_c in _ep_h for _c in '/:?&='):
                id = _ep_t
        self._ensure_host()   # 懒加载: 首次请求前才探活
        result = {'parse': 0, 'url': '', 'header': {}}
        try:
            s = str(id)
            if '-' in s:
                vid, nid = s.split('-', 1)
            else:
                vid, nid = s, ''
            e = 'id=%s&nid=%s&key=%s&t={t}' % (vid, nid, _WC_KEY)
            url = '/api/mw-movie/anonymous/v2/video/episode/url?id=%s&nid=%s' % (vid, nid)
            j = self._get(url, e)
            lst = ((j.get('data') or {}).get('list') or [])
            pick = None
            for it in lst:                      # 优先按 flag 命中清晰度, 否则取第一条
                if flag and it.get('resolutionName') and str(flag) in str(it.get('resolutionName')):
                    pick = it
                    break
            if pick is None and lst:
                pick = lst[0]
            u = (pick or {}).get('url') or ''
            if u:
                result['url'] = u
                result['parse'] = 0
                result['header'] = {'User-Agent': _WC_UA,
                                    'Referer': self.host + '/'}
            else:
                result['parse'] = 1
                result['url'] = self.host + url
        except Exception:
            result['parse'] = 1
            result['url'] = str(id)
        return result

    def playerContent(self, *args, **kwargs):
        # 播放结果短 TTL 缓存: 重进同一集/来回切换免重复解析(2026-10-24 存优)
        _flag = str((args[0] if args else kwargs.get('flag')) or '')
        _rid = str((args[1] if len(args) > 1 else kwargs.get('id')) or '')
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
                    self._seq.schedule_next(self._playerContent_raw, _flag, _rid)
                return _hit
        _res = self._playerContent_raw(*args, **kwargs)
        if self._pc is not None and isinstance(_res, dict) and _res.get('parse') == 0 and _res.get('url'):
            self._pc.put(_pk, _res)
            if self._seq is not None:
                self._seq.schedule_next(self._playerContent_raw, _flag, _rid)
        return _res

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
