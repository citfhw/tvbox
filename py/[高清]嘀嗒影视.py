# -*- coding: utf-8 -*-
# FongMi/TVBox Python Spider - 嘀嗒影视 didahd.xyz
import re, json, html, base64, binascii, hashlib, time
from urllib.parse import urljoin, quote, unquote
try:
    from Crypto.Cipher import AES
    from Crypto.Util.Padding import unpad
except Exception:
    AES = None
    def unpad(data, bs): return data

try:
    from base.spider import Spider as BaseSpider
except Exception:
    class BaseSpider(object):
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
    from _playcache import PlayCache, SeqPrefetch
except Exception:
    PlayCache = SeqPrefetch = None



class Spider(BaseSpider):
    def __init__(self):
        self.host = 'https://www.didahd.xyz'
        self.headers = {
            'User-Agent':'Mozilla/5.0 (Linux; Android 12) AppleWebKit/537.36 Chrome/120 Mobile Safari/537.36',
            'Referer':self.host + '/',
            'Accept':'text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8'
        }
        self.classes = [
            {'type_id':'1','type_name':'电影'},
            {'type_id':'2','type_name':'电视剧'},
            {'type_id':'3','type_name':'纪录片'},
            {'type_id':'4','type_name':'动漫'},
            {'type_id':'5','type_name':'综艺'}
        ]

    def getName(self): return '嘀嗒影视'
    def getDependence(self): return []
    def init(self, extend=''):
        # 播放结果缓存 + 集序链预取(秒切); _playcache 缺失时自动降级为原行为
        self._pc = PlayCache(ttl=300, maxsize=120) if PlayCache else None
        self._seq = SeqPrefetch(self._pc, max_inflight=2) if (SeqPrefetch and self._pc) else None
    def isVideoFormat(self, url): return bool(re.search(r'\.(m3u8|mp4|flv|mkv)(\?|$)', str(url), re.I))
    def manualVideoCheck(self): return True
    def action(self, action): return None
    def destroy(self): pass
    def liveContent(self, url): return {'list': []}
    def localProxy(self, param): return [404, 'text/plain', 'Not Found']

    def log(self, msg):
        try: print('[嘀嗒影视] ' + str(msg))
        except Exception: pass

    def getHtml(self, url, referer=None):
        if not url.startswith('http'): url = urljoin(self.host, url)
        h = dict(self.headers)
        if referer: h['Referer'] = referer
        try:
            r = self.fetch(url, headers=h, timeout=15)
            if hasattr(r, 'content'):
                enc = getattr(r, 'encoding', None) or 'utf-8'
                return r.content.decode(enc, 'ignore')
            return getattr(r, 'text', '') or ''
        except Exception as e:
            self.log('请求失败 %s %s' % (url, e)); return ''

    def postHtml(self, url, data, referer=None):
        if not url.startswith('http'): url = urljoin(self.host, url)
        h = dict(self.headers)
        if referer: h['Referer'] = referer
        h['Content-Type'] = 'application/x-www-form-urlencoded'
        try:
            if hasattr(super(), 'post'):
                r = self.post(url, headers=h, data=data, timeout=15)
            else:
                raise Exception('no post')
            if hasattr(r, 'content'):
                enc = getattr(r, 'encoding', None) or 'utf-8'
                return r.content.decode(enc, 'ignore')
            return getattr(r, 'text', '') or ''
        except Exception as e:
            self.log('POST失败 %s %s' % (url, e)); return ''

    def clean(self, s):
        s = html.unescape(str(s or ''))
        s = re.sub(r'<script[\s\S]*?</script>|<style[\s\S]*?</style>', ' ', s, flags=re.I)
        s = re.sub(r'<[^>]+>', ' ', s)
        return re.sub(r'\s+', ' ', s).strip()

    def fix(self, u):
        if not u: return ''
        u = html.unescape(str(u)).replace('\\/', '/').strip()
        return urljoin(self.host, u)

    def homeContent(self, filter):
        return {'class': self.classes, 'filters': self.makeFilters() if filter else {}}

    def makeFilters(self):
        years = [{'n':'全部','v':''}] + [{'n':str(y),'v':str(y)} for y in range(2026, 2009, -1)]
        areas = [{'n':'全部','v':''}] + [{'n':x,'v':x} for x in ['大陆','香港','台湾','美国','日本','韩国','英国','法国','德国','泰国','印度','其它']]
        langs = [{'n':'全部','v':''}] + [{'n':x,'v':x} for x in ['国语','英语','粤语','韩语','日语','泰语','其它']]
        bys = [{'n':'时间','v':'time'},{'n':'人气','v':'hits'},{'n':'评分','v':'score'}]
        letters = [{'n':'全部','v':''}] + [{'n':c,'v':c} for c in list('ABCDEFGHIJKLMNOPQRSTUVWXYZ')] + [{'n':'0-9','v':'0-9'}]
        fs = [{'key':'area','name':'地区','value':areas},{'key':'year','name':'年份','value':years},{'key':'lang','name':'语言','value':langs},{'key':'letter','name':'字母','value':letters},{'key':'by','name':'排序','value':bys}]
        return {c['type_id']:fs for c in self.classes}

    def homeVideoContent(self):
        return {'list': self.parseList(self.getHtml(self.host + '/'))[:30]}

    def buildCategoryUrl(self, tid, pg, extend):
        pg = str(pg or '1'); ext = extend or {}
        area = str(ext.get('area','') or '')
        by = str(ext.get('by','') or '')
        lang = str(ext.get('lang','') or '')
        letter = str(ext.get('letter','') or '')
        year = str(ext.get('year','') or '')
        if any([area, by, lang, letter, year]):
            # 真实 href 是 12 段 join：tid-area-by-lang-空-空-空-空-pg-空-空-year
            # 例：/show/1-----------2025.html -> /show/1--------2---2025.html
            p = '' if pg == '1' else pg
            fields = [str(tid), area, by, lang, '', '', '', '', p, '', '', year]
            return self.host + '/show/' + '-'.join(fields) + '.html'
        if pg == '1': return self.host + '/type/%s.html' % tid
        return self.host + '/type/%s-%s.html' % (tid, pg)

    def isNoResultPage(self, txt):
        return bool(re.search(r'没有找到您想要的结果|没有找到.*?结果|搜索无结果|暂无数据', txt or '', re.I))

    def categoryContent(self, tid, pg, filter, extend):
        url = self.buildCategoryUrl(tid, pg, extend or {})
        txt = self.getHtml(url, self.host + '/')
        # ★ 以「能否解析出卡片」为准: 站点侧栏/推荐位常带"暂无数据""没有找到"等字样,
        #   光凭关键词会把有结果的筛选页(如 lang=国语 12 条)误判成空 → 筛选点了没反应。
        vods = self.parseList(txt)
        if not vods and self.isNoResultPage(txt):
            vods = []
        return {'list':vods, 'page':int(pg or 1), 'pagecount':999999 if vods else int(pg or 1), 'limit':len(vods), 'total':999999 if vods else 0}

    def isAppLanding(self, txt):
        # 站点已改版为「嘀嗒影视-追剧神器」APP 下载落地页(2026-12): 所有旧网页路由均返回同一落地页, 无 myui-vodlist
        return bool(txt) and ('追剧神器' in txt or 'rebozj' in txt) and 'myui-vodlist' not in txt

    def warnAppOnly(self):
        if not getattr(self, '_app_only_warned', False):
            self._app_only_warned = True
            self.log('站点已改为APP下载落地页(追剧神器)，网页采集源失效')

    def parseList(self, txt):
        if self.isAppLanding(txt):
            self.warnAppOnly(); return []
        vods, seen = [], set()
        blocks = re.findall(r'(<a\b(?=[^>]*class=["\'][^"\']*myui-vodlist__thumb[^"\']*["\'])(?=[^>]*href=["\'][^"\']*/detail/\d+\.html["\'])[\s\S]*?</a>)', txt or '', re.I)
        if not blocks:
            blocks = re.findall(r'(<div\b[^>]*class=["\'][^"\']*myui-vodlist__box[^"\']*["\'][\s\S]*?</div>\s*</div>)', txt or '', re.I)
        if not blocks:
            blocks = re.findall(r'(<a\b[^>]+href=["\'][^"\']*/detail/\d+\.html["\'][\s\S]*?</a>)', txt or '', re.I)
        for b in blocks:
            try:
                hm = re.search(r'href=["\']([^"\']*/detail/(\d+)\.html)["\']', b, re.I)
                if not hm: continue
                vid = self.fix(hm.group(1))
                if vid in seen: continue
                seen.add(vid)
                tm = re.search(r'title=["\']([^"\']+)["\']', b, re.I) or re.search(r'alt=["\']([^"\']+)["\']', b, re.I) or re.search(r'<h4[^>]*>[\s\S]*?<a[^>]*>([\s\S]*?)</a>', b, re.I)
                title = self.clean(tm.group(1)) if tm else ''
                pm = re.search(r'(?:data-original|data-src)=["\']([^"\']+)["\']', b, re.I) or re.search(r'<img[^>]+src=["\']((?!/template/|/static/)[^"\']+)["\']', b, re.I)
                rm = re.search(r'<span[^>]*class=["\'][^"\']*pic-text[^"\']*["\'][^>]*>([\s\S]*?)</span>', b, re.I)
                if title:
                    vods.append({'vod_id':vid,'vod_name':title,'vod_pic':self.fix(pm.group(1)) if pm else '', 'vod_remarks':self.clean(rm.group(1)) if rm else ''})
            except Exception as e:
                self.log('列表单条失败 %s' % e)
        return vods

    def detailContent(self, ids):
        url = ids[0]
        txt = self.getHtml(url, self.host + '/')
        if self.isAppLanding(txt):
            self.warnAppOnly(); return {'list': []}
        mt = re.search(r'<h1[^>]*class=["\'][^"\']*title[^"\']*["\'][^>]*>([\s\S]*?)</h1>', txt, re.I) or re.search(r'<title>(.*?)\s*-\s*嘀嗒影视', txt, re.S)
        title = self.clean(mt.group(1)) if mt else ''
        pic_block = re.search(r'<a[^>]*class=["\'][^"\']*myui-vodlist__thumb[^"\']*picture[^"\']*["\'][\s\S]*?</a>', txt, re.I)
        picm = None
        if pic_block:
            pb = pic_block.group(0)
            picm = re.search(r'(?:data-original|data-src)=["\']([^"\']+)["\']', pb, re.I) or re.search(r'<img[^>]+src=["\']((?!/template/|/static/)[^"\']+)["\']', pb, re.I)
        def info(name):
            m = re.search(r'<span[^>]*class=["\'][^"\']*text-muted[^"\']*["\'][^>]*>%s[:：]</span>([\s\S]*?)(?:<span[^>]*class=["\'][^"\']*split-line|</p>)' % name, txt, re.I)
            return self.clean(m.group(1)) if m else ''
        cm = re.search(r'剧情简介[:：]</span>[\s\S]*?<span>([\s\S]*?)</span>', txt, re.I) or re.search(r'剧情简介[:：]</span>([\s\S]*?)<br', txt, re.I)
        content = self.clean(cm.group(1)) if cm else ''
        tab_area = re.search(r'<ul[^>]*class=["\'][^"\']*nav-tabs[^"\']*active[^"\']*["\'][^>]*>([\s\S]*?)</ul>', txt, re.I)
        names = [self.clean(x[1]) for x in re.findall(r'href=["\']#playlist(\d+)["\'][^>]*>([\s\S]*?)</a>', tab_area.group(1) if tab_area else '', re.I)]
        groups = []
        for m in re.finditer(r'<div[^>]*id=["\']playlist(\d+)["\'][^>]*>([\s\S]*?)(?=<div[^>]*id=["\']playlist\d+["\']|</div>\s*</div>\s*<!--|<!-- 下载地址|$)', txt, re.I):
            groups.append(m.group(2))
        play_from, play_url = [], []
        for i,g in enumerate(groups):
            eps, used = [], set()
            for h,n in re.findall(r'<a\b[^>]+href=["\']([^"\']*/play/\d+-\d+-\d+\.html)["\'][^>]*>([\s\S]*?)</a>', g, re.I):
                fu = self.fix(h)
                if fu in used: continue
                used.add(fu)
                name = self.clean(n) or ('第%d集' % (len(eps)+1))
                eps.append(name + '$' + fu)
            if eps:
                line = names[i] if i < len(names) and names[i] else '线路%d' % (i+1)
                if re.search(r'网盘|云盘|夸克|百度|UC|PikPak|阿里', line, re.I):
                    continue
                play_from.append(line); play_url.append('#'.join(eps))
        if not play_url:
            eps=[]
            for h,n in re.findall(r'href=["\']([^"\']*/play/\d+-\d+-\d+\.html)["\'][^>]*>([\s\S]*?)</a>', txt, re.I):
                item=(self.clean(n) or '播放') + '$' + self.fix(h)
                if item not in eps: eps.append(item)
            if eps: play_from, play_url = ['默认'], ['#'.join(eps)]
        vod = {'vod_id':url,'vod_name':title,'vod_pic':self.fix(picm.group(1)) if picm else '', 'type_name':info('分类'), 'vod_year':info('年份')[:4], 'vod_area':info('地区'), 'vod_remarks':info('更新时间'), 'vod_actor':info('主演'), 'vod_director':info('导演'), 'vod_content':content, 'vod_play_from':'$$$'.join(play_from), 'vod_play_url':'$$$'.join(play_url)}
        if self._seq is not None:
            for _ln, _uu in zip(str(vod.get("vod_play_from") or "").split("$$$"),
                              str(vod.get("vod_play_url") or "").split("$$$")):
                _chain = [x.split('$', 1)[1] if '$' in x else x for x in _uu.split('#') if x]
                if _chain:
                    self._seq.add_chain(_ln, _chain)
                    self._seq.schedule_next(self._resolve_play, _ln, _chain[0])
        return {'list':[vod]}

    def searchContent(self, key, quick, pg='1'):
        url = self.host + '/search/%s-------------.html' % quote(key)
        txt = self.getHtml(url, self.host + '/')
        vods = [] if self.isNoResultPage(txt) else self.parseList(txt)
        return {'list':vods, 'page':int(pg or 1), 'pagecount':1, 'limit':len(vods), 'total':len(vods)}

    def decodePlayerUrl(self, data):
        url = data.get('url','') if isinstance(data, dict) else ''
        enc = str(data.get('encrypt','0')) if isinstance(data, dict) else '0'
        try:
            if enc == '1': url = unquote(url)
            elif enc == '2': url = unquote(base64.b64decode(url).decode('utf-8','ignore'))
            elif enc == '3' and re.fullmatch(r'[0-9a-fA-F]+', url or ''):
                # didahd 的 artplayer 线路要求把 hex 原文作为 url 参数，解码值仅作备用
                return url
        except Exception as e:
            self.log('播放器URL解码失败 %s' % e)
        return url.replace('\\/', '/')

    def decodeArtUrl(self, cipher_text, timestamp):
        if not AES or not cipher_text or not timestamp: return ''
        try:
            seed = str(timestamp) + 'RY7e48naFXPsLJC'
            md5 = hashlib.md5(seed.encode('utf-8')).hexdigest()
            key = md5[16:32].encode('utf-8')
            iv = md5[0:16].encode('utf-8')
            raw = cipher_text.replace('\\/', '/')
            dec = AES.new(key, AES.MODE_CBC, iv).decrypt(base64.b64decode(raw))
            return unpad(dec, 16).decode('utf-8', 'ignore')
        except Exception as e:
            self.log('artplayer AES解密失败 %s' % e); return ''
    def parseSmartPlay(self, txt, timestamp, referer):
        try:
            if 'isSmartPlay' not in txt or 'true' not in txt[:8000]: return ''
            vm = re.search(r'const\s+playPageUrl\s*=\s*["\']([^"\']+)', txt, re.I)
            cm = re.search(r'const\s+secretKeySeed\s*=\s*["\']([^"\']+)', txt, re.I)
            if not vm or not cm or not timestamp: return ''
            api = 'https://hd.ticktockwow.com/smartplay-cache/api/webvideo_ty.php'
            t = int(time.time())
            body = json.dumps({'vkey':vm.group(1), 'code':cm.group(1), 't':t, 'signature':hashlib.md5(str(t).encode('utf-8')).hexdigest()})
            h = dict(self.headers)
            h.update({'Referer':self.host + '/static/player/artplayer/', 'Origin':self.host, 'Content-Type':'application/json', 'Accept':'application/json,text/plain,*/*'})
            r = self.post(api, headers=h, data=body, timeout=15)
            text = r.content.decode(getattr(r, 'encoding', None) or 'utf-8', 'ignore') if hasattr(r, 'content') else (getattr(r, 'text', '') or '')
            js = json.loads(text)
            enc = (js or {}).get('url','')
            u = self.decodeArtUrl(enc, timestamp)
            u = u.replace('\\/', '/') if u else ''
            return u if self.isVideoFormat(u) else ''
        except Exception as e:
            self.log('smartplay解析失败 %s' % e); return ''

    def makePlayHeader(self, url):
        # 播放端优先“空防盗链头”：不主动带 Referer/Origin，避免第三方 CDN 因来源不匹配而限速/卡顿。
        # 实测 didahd 的 didahd secure、天翼云、快手、超星、小红书分片均可用 UA-only；p.ananas 空 UA 可能 403，所以保留 UA。
        h = {'User-Agent':self.headers['User-Agent']}
        try:
            if re.search(r'\.m3u8(?:\?|$)|qd-tjwq-person\.tjtele\.com|ctyunxs\.cn|PERSONCLOUD|video_m3u8/secure\.php', url, re.I):
                r = self.fetch(url, headers=h, timeout=8)
                txt = r.content[:2048].decode('utf-8', 'ignore') if hasattr(r, 'content') else (getattr(r, 'text', '') or '')[:2048]
                # 只做健康探测，不再返回 Referer/Origin；减少 EXO 分片请求卡顿。
                if '#EXTM3U' not in txt and txt:
                    self.log('m3u8探测异常片段 ' + txt[:60].replace('\n',' '))
        except Exception as e:
            self.log('播放头检测失败 %s' % e)
        return h

    def parseArtPlayer(self, raw_url, referer, next_url=''):
        if not raw_url or re.match(r'https?://(?:pan\.quark|pan\.baidu|www\.aliyundrive|drive\.uc)', raw_url, re.I): return ''
        art = self.host + '/static/player/artplayer/?url=' + quote(raw_url, safe='')
        if next_url: art += '&next=' + quote(next_url, safe='')
        txt = self.getHtml(art, referer)
        ts = re.search(r'const\s+timestamp\s*=\s*["\']([^"\']+)', txt, re.I)
        if not ts: return ''
        sm = self.parseSmartPlay(txt, ts.group(1), referer)
        if sm: return sm
        qm = re.search(r'const\s+qualities\s*=\s*(\[[\s\S]*?\]);', txt, re.I)
        if not qm: return ''
        try:
            arr = json.loads(qm.group(1))
            for it in arr:
                u = self.decodeArtUrl(it.get('url',''), ts.group(1))
                if u:
                    u = self.fix(u)
                    if self.isVideoFormat(u): return u
        except Exception as e:
            self.log('artplayer qualities解析失败 %s' % e)
        return ''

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
        # 部分壳(OK影视/FongMi)会把整个选集条目 "名称$token" 直接传给 playerContent
        # (播放内核兼容性测试实测), 不剥集名前缀会解析失败; 仅当 "$" 前是纯集名时才剥,
        # 防止误伤 token 内部合法含 $ 的 URL(前缀含 /:?&= 等 URL 特征则不剥)。
        _ep_raw = str(id or '')
        if '$' in _ep_raw:
            _ep_h, _ep_t = _ep_raw.rsplit('$', 1)
            if _ep_h and len(_ep_h) <= 40 and not any(_c in _ep_h for _c in '/:?&='):
                id = _ep_t
        if self.isVideoFormat(id): return {'parse':0, 'url':id, 'header':self.makePlayHeader(id)}
        txt = self.getHtml(id, self.host + '/')
        data = None
        m = re.search(r'var\s+player_[a-zA-Z0-9_]+\s*=\s*(\{[\s\S]*?\})\s*</script>', txt, re.I)
        if m:
            try: data = json.loads(m.group(1))
            except Exception as e: self.log('播放器JSON失败 %s' % e)
        url = self.decodePlayerUrl(data or {})
        if self.isVideoFormat(url):
            fu = self.fix(url)
            return {'parse':0, 'url':fu, 'header':self.makePlayHeader(fu)}
        final = self.parseArtPlayer(url, id, (data or {}).get('link_next',''))
        if final:
            return {'parse':0, 'url':final, 'header':self.makePlayHeader(final)}
        mm = re.search(r'(https?:\\?/\\?/[^"\']+?\.(?:m3u8|mp4)[^"\']*)', txt, re.I)
        if mm:
            u = self.fix(mm.group(1))
            return {'parse':0, 'url':u, 'header':self.makePlayHeader(u)}
        if url and re.match(r'https?://', url):
            return {'parse':1, 'url':url, 'header':self.headers}
        return {'parse':1, 'url':id, 'header':self.headers}

spider = Spider()

# ============================================================================
# [自动补丁] 播放线路按实测分辨率/码率排序：3840 > 1920 > 1280 > 1080 > ...
#   1. master m3u8 -> 读 RESOLUTION / BANDWIDTH（最准）
#   2. 媒体列表 m3u8 -> 首片体积 / 时长 估算码率（加密分片同样有效）
#   3. 以上都拿不到 -> 按线路名关键词兜底（4K/蓝光/1080P/720P...）
#   探测并发执行、单条 4s 超时、整体 7s 封顶、结果内存缓存；任何异常自动回退原顺序。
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
_LQ_DISK_CACHE = _lq_os.path.join(_lq_tempfile.gettempdir(), 'lq_cache_38499dd7.json')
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
