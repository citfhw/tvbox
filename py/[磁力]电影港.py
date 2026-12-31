# -*- coding: utf-8 -*-
# ============================================================================
# [磁力]电影港 —— www.dyg7.com（EmpireCMS + dygang 皮肤）Python Spider
#
# 站点形态（2026-12-06 实测）：
#   /dy/ 、/dy/{aqp|bangumi|donghuapian|jlp|jqp|kbp|khp|tvplay|zzp}/   电影及子类
#   /dsj/ 、/dsj/{dlj|omj|rhj}/                                       电视剧
#   /dongman/ 动漫    /zyjm/ 综艺    /duanju/ 短剧
#   翻页：目录级 index_{page}.html（第 1 页无后缀），底部「尾页」给出总页数
#   列表卡片：<li class="p1 m1"><a class="link-hover" href="/dy/khp/24829.html" title="片名">
#             <img data-original="封面">…<p class="name">片名</p>…<p class="other"><i>正片</i></p>
#   详情：<div class="ct-l"> 内是一串 <div>◎字段: 值</div>（片名/年代/产地/类别/导演/主演/简介…）
#   播放：「播放列表」下有 N 个 class="playfrom" 区块（视频播列表一/二/三/四、ykyun），
#         每个区块内 <a title='第01集' href="/e/DownSys/play/?classid=21&id=25624&pathid1=0&bf=0">
#         注意 4 条线的 URL 参数不同：pathid1/2/3/4 + bf=0/1/2/3，不能只换 pathid。
#   中间页 /e/DownSys/play/ 两种形态（都要支持）：
#     A) ckplayer：var video=['https://host/…/index.m3u8->video/mp4', …]   ← 直接给绝对地址
#     B) iframe：  <iframe src="https://play.dyttzyv.com/share/<hash>"> → share 页里
#                  url: "/20261005/32141_00795764/index.m3u8?sign=…"     ← 相对路径，按 share 域拼
#   下载区：magnet:?xt=urn:btih:…
#
# tab 与分类筛选（2026-12-06 重写，对齐站点顶部导航）：
#   tab 只留 5 个大类：电影 / 电视剧 / 短剧 / 动漫 / 综艺节目；每类的子类做成筛选面板
#   （filters → extend.cate → 目录 slug），一次选一个子类。电影 9 子类、电视剧 3 子类，
#   短剧/动漫/综艺站点无子类故不给面板。
#   **站点自带的「按类型/年份/地区」筛选（/e/action/ListInfo.php?classid=N&ph=1&leixing=|nianfen=|diqu=）
#   实测全部 0 条**（含站点自己给出的链接，如 classid=1&leixing=动作片 返回 0 详情链接，
#   页面只剩筛选栏）→ 不做成 filters，避免点进去空白。
#
# 线路（2026-12-06 按用户要求调整）：**只输出磁力线**。四个「视频播列表」在线线路
#       实测插播视频广告（片头/片中贴片），已全部从 vod_play_from 摘掉；
#       _play_lines()/_resolve_play()/_from_share() 与 playerContent 的 m3u8 分支
#       保留在文件里（要恢复接回 detailContent 即可）。
#       磁力线路原样返回 parse=0（本壳自带「迅雷磁力」引擎，会自己下 .torrent 再按
#       种子里的文件逐个 index 播）。
#
# 命名规则（2026-12-06 用户要求，逐条对着真机验收过）：
#   * 片名 = <title> 去掉「_电影港-新版…」；**detailContent 里别再写 `for name, items`
#     这种循环变量**——会把片名 name 覆盖掉，非电影 tab 片名全变成「磁力」（已踩）。
#   * 线路名（vod_play_from）**优先按「这组磁力里到底有哪几季」命名**（2026-12-08 用户要求）：
#     从表头 + 该表每条磁力标题里抽季号（`第二季` / `第4-5季全` / `S08E01` / `Season 3`），
#     统一成阿拉伯数字并按连续区间压缩——`第3、4、5季` → `第3-5季`、单季 → `第6季`。
#     抽不到季号才按老规则回落：表头版本名 → 「画质 + 集数区间」（如 `4K 67~105`）；
#     电影 tab 不受影响，仍用版本名（如 `4K 国粤双语`）。
#   * 选集名（vod_play_url）= 集号（`01-04`）；同组内同名（同集不同画质）才补
#     `4K`/`1080P`；整条名字都是画质标签的电影标题改用 `_ver_label()`，**绝不回落「磁力」**。
#   * magnet 链接交出去前走 `_mag_clean()`：去 `xl=`（体积字节数，避免壳端再挂 `[1.05 GB]`
#     角标）、把带水印的 `dn=` 改写成干净片名，保留 `xt=`/`tr=`。
#   **壳端限制（脚本改不了）**：OK影视 播磁力时，选集条目的文字与 `[860.8 MB]` 体积
#     来自种子内部文件清单（logcat: `cache/thunder/<hash>/<btih>.torrent?name=…&index=N`），
#     所以选集里仍会看到种子作者塞的「[最新电影www.dyg7.com]」尾巴与体积角标。
#
# 附（历史形态，留作参考）：A/B 两条在线路都解出 m3u8（master 内含 3000k/hls/mixed.m3u8，
#       .ts 首片 731KB）。
# 搜索：EmpireCMS POST /e/search/index.php（keyboard/show/tbname/tempid）→ 302 到
#       /e/search/result/?searchid=N → 结果页与列表页同结构。
# ============================================================================
import base64
import html as htmlmod
import json
import re
import socket
import ssl
import threading
import time
from collections import OrderedDict
from concurrent.futures import ThreadPoolExecutor, wait, FIRST_COMPLETED
from urllib.parse import quote, unquote, urljoin, urlsplit

try:
    import socketserver as _ss
    from http.server import BaseHTTPRequestHandler as _BHR
    _HAS_PX = True
except Exception:
    _HAS_PX = False

HOSTS = ['https://www.dyg7.com']
HOST = HOSTS[0]
UA = ('Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 '
      '(KHTML, like Gecko) Chrome/126.0.0.0 Safari/537.36')

# ---------------- 封面图加速代理（详情页加载速度） ----------------
# 实测（2026-12-06）：封面图床 www.66tutup.com（103.219.153.43/46/37）单连接吞吐只有
#   6~25 KB/s 且**按 IP 波动极大**——同一张 54KB 海报，.46 稳定 2.4~2.7s，.37/.43 会飘到
#   5~6.7s；curl 走默认多 IP 重试时更差（实测一次 16.8s），这就是点开详情后封面长时间黑块的原因。
#   该图床**无缩略图变体**（_300x300 / !w300 / thumb / s_ 全 404），图片本身无法再瘦身。
# 做法：vod_pic 改成 127.0.0.1 本地代理地址，代理**同时向 3 个 IP 发起同一请求、取最先到手的**
#   （实测 2.09 / 0.17 / 1.79s，永远不踩慢节点），结果进 16MB LRU 内存缓存，并把获胜 IP 记到
#   队首；详情页 HTML 一到就后台预取，壳来取图时往往已命中（命中耗时 1ms 级）。
# 开关：ext 里 `accel=0` 关闭；端口起不来 / 拉图失败一律回落原图直链（不搞坏站点）。
_PX_PORT = 0
_PX_LOCK = threading.Lock()
_PX_ACCEL = True
_PX_IPS = {}                    # host -> [ip, ...]（首个为实测最快）
_PX_WORKERS = 12                # 每图 3 个 IP 竞速，最多同时 4 张图
_PX_POOL = None
_PX_WARM = None
_IMG_SEM = threading.Semaphore(10)
_PX_IMG_MAXB = 16 * 1024 * 1024
_PX_IMG = OrderedDict()         # url -> (content-type, bytes)
_PX_IMG_BYTES = 0
_PX_IMG_LOCK = threading.Lock()
_PX_FLIGHT = {}
_PX_FLIGHT_LOCK = threading.Lock()

# tab = 站点顶部导航的 5 个大类（顺序照搬站点：电影/电视剧/短剧/动漫/综艺节目）
CLASSES = [
    {'type_id': 'dy', 'type_name': '电影'},
    {'type_id': 'dsj', 'type_name': '电视剧'},
    {'type_id': 'duanju', 'type_name': '短剧'},
    {'type_id': 'dongman', 'type_name': '动漫'},
    {'type_id': 'zyjm', 'type_name': '综艺节目'},
]

# 子类筛选：tab -> [(显示名, 目录 slug)]，slug 直接拼在 tab 目录下（/dy/bangumi/）
# 顺序按站点导航；「全部」= 该 tab 根目录
SUBS = {
    'dy': [('全部', ''), ('动作片', 'bangumi'), ('喜剧片', 'tvplay'), ('爱情片', 'aqp'),
           ('科幻片', 'khp'), ('剧情片', 'jqp'), ('恐怖片', 'kbp'), ('战争片', 'zzp'),
           ('纪录片', 'jlp'), ('动画片', 'donghuapian')],
    'dsj': [('全部', ''), ('国剧', 'dlj'), ('日韩剧', 'rhj'), ('欧美剧', 'omj')],
}

FILTERS = {}
for _tid, _subs in SUBS.items():
    FILTERS[_tid] = [{
        'key': 'cate',
        'name': '分类',
        'value': [{'n': n, 'v': v} for n, v in _subs],
    }]

# 合法 slug 表（防止 extend 里塞任意路径）
_VALID = {tid: {v for _, v in subs if v} for tid, subs in SUBS.items()}


def _pick_cate(tid, extend):
    """从 extend 取子类 slug；兼容 dict / JSON 串 / 'a=b&c=d' 三种形态。"""
    d = {}
    if isinstance(extend, dict):
        d = extend
    elif extend:
        try:
            d = json.loads(extend)
        except Exception:
            d = {}
            for kv in str(extend).replace('?', '&').split('&'):
                if '=' in kv:
                    k, v = kv.split('=', 1)
                    d[k.strip()] = unquote(v.strip())
    if not isinstance(d, dict):
        return ''
    v = str(d.get('cate') or '').strip().strip('/')
    return v if v in _VALID.get(tid, set()) else ''


_ORD = {'一': 1, '二': 2, '三': 3, '四': 4, '五': 5, '六': 6, '七': 7, '八': 8, '九': 9, '十': 10}


def _clean(s):
    s = re.sub(r'<[^>]+>', '', s or '')
    s = htmlmod.unescape(s)
    return re.sub(r'\s+', ' ', s).strip()


_SESSION = None
_SESSION_ALT = None
_SESS_LOCK = threading.Lock()
# 站点只有 1 个 IP（43.231.8.164），但 TCP 建连抖动极大：实测同步 10 次，
# time_connect 出现 0.07s / 3.07s / 11.14s——SYN 丢包后走系统重传（1s/2s/4s），
# 用户侧就是"点开详情转圈十几秒"。
# 2026-12-26 详情页提速（原方案：Session 复用 + connect 2.5s 重试 3 次，单次最坏
# 3×(2.5+12)=43.5s；且空闲 keep-alive 被中间设备静默吞掉时会白等满读超时）：
#   ① 两条 Session 各自 keep-alive，正常直接命中暖连接（0.2~0.3s）；
#   ② **错峰竞速**：首发 0.65s 没回就立刻用另一条 Session 再开一条连接（同一 IP
#      的第二条 SYN 往往直接过），谁先回用谁——不再赌单条 SYN；
#   ③ 空闲 >4.5s 主动丢旧连接换新 Session：避开"半死 keep-alive 卡到读超时"；
#   ④ connect 1.6s / read 6s，整次 _fetch 总预算 7s（最多两轮），详情页转圈
#      最坏 7s 封顶；解析本身 <10ms，不是瓶颈。
_HTTP_TIMEOUT = (1.6, 6.0)
_IDLE_RESET = 4.5
_HEDGE_DELAY = 0.65
_FETCH_BUDGET = 7.0
_LAST_PAGE_IO = 0.0
_FETCH_POOL = None
_FETCH_POOL_LOCK = threading.Lock()


def _make_sess():
    import requests
    try:
        import urllib3
        urllib3.disable_warnings()
    except Exception:
        pass
    s = requests.Session()
    s.verify = False
    # ★ 2026-12-31 兼容 MarcoMovie：宿主把 HTTPAdapter 换成 UnsupportedAdapter，
    #   且 Session.mount 直接抛 UnsupportedFeature（自定义连接池不可用）；
    #   宿主自带受管连接池，用默认适配器即可，失败也不影响请求。
    try:
        from requests.adapters import HTTPAdapter
        ad = HTTPAdapter(pool_connections=8, pool_maxsize=8, max_retries=0)
        s.mount('https://', ad)
        s.mount('http://', ad)
    except Exception:
        pass
    s.headers.update({'User-Agent': UA,
                      'Accept-Language': 'zh-CN,zh;q=0.9'})
    return s


def _sess(alt=False):
    global _SESSION, _SESSION_ALT
    cur = _SESSION_ALT if alt else _SESSION
    if cur is not None:
        return cur
    with _SESS_LOCK:
        cur = _SESSION_ALT if alt else _SESSION
        if cur is None:
            cur = _make_sess()
            if alt:
                _SESSION_ALT = cur
            else:
                _SESSION = cur
    return cur


def _sess_reset():
    global _SESSION, _SESSION_ALT
    with _SESS_LOCK:
        for s in (_SESSION, _SESSION_ALT):
            if s is not None:
                try:
                    s.close()
                except Exception:
                    pass
        _SESSION = None
        _SESSION_ALT = None


def _fetch_pool():
    global _FETCH_POOL
    if _FETCH_POOL is None:
        with _FETCH_POOL_LOCK:
            if _FETCH_POOL is None:
                _FETCH_POOL = ThreadPoolExecutor(max_workers=12)
    return _FETCH_POOL


def _fetch_race(url, hd, budget, first_alt=False):
    """同一 URL 最多两条连接错峰竞速，budget 秒内拿不到就返回 ''。"""
    def _one(alt):
        try:
            r = _sess(alt).get(url, headers=hd, timeout=_HTTP_TIMEOUT)
            r.encoding = 'utf-8'
            if r.status_code < 400:
                return r.text
        except Exception:
            pass
        return ''

    pool = _fetch_pool()
    deadline = time.time() + max(0.5, budget)
    f1 = pool.submit(_one, first_alt)
    f2 = None
    try:
        done, pending = wait([f1], timeout=_HEDGE_DELAY,
                             return_when=FIRST_COMPLETED)
        for f in done:
            try:
                tx = f.result()
            except Exception:
                tx = ''
            if tx:
                return tx
        # 首发未回（或已失败）→ 立刻用另一条 Session 再开一条连接
        f2 = pool.submit(_one, not first_alt)
        pending.add(f2)
        while pending:
            remain = deadline - time.time()
            if remain <= 0:
                break
            done, pending = wait(pending, timeout=remain,
                                 return_when=FIRST_COMPLETED)
            if not done:
                break
            for f in done:
                try:
                    tx = f.result()
                except Exception:
                    tx = ''
                if tx:
                    return tx
        return ''
    finally:
        for f in (f1, f2):
            if f is not None:
                f.cancel()


def _fetch(url, referer=None, timeout=None, data=None):
    global _LAST_PAGE_IO
    hd = {'Accept': 'text/html,application/xhtml+xml,*/*;q=0.8'}
    if referer:
        hd['Referer'] = referer
    try:
        # 距上次页面请求超过 _IDLE_RESET 秒：旧 keep-alive 可能已被中间设备静默丢弃
        if _LAST_PAGE_IO and (time.time() - _LAST_PAGE_IO) > _IDLE_RESET:
            _sess_reset()
        t0 = time.time()
        _LAST_PAGE_IO = t0
        budget = _FETCH_BUDGET
        if isinstance(timeout, (tuple, list)):
            budget = max(float(timeout[-1]), 2.0)
        # 第一轮：暖连接首发 + 0.65s 后第二条连接竞速
        text = _fetch_race(url, hd, min(budget * 0.7, 4.8), False)
        if text:
            _LAST_PAGE_IO = time.time()
            return text
        # 两条都失手（链路级抖动）：换全新会话，用剩余预算再赌一轮
        remain = budget - (time.time() - t0)
        if remain > 1.0:
            _sess_reset()
            text = _fetch_race(url, hd, remain, True)
        _LAST_PAGE_IO = time.time()
        return text or ''
    except Exception:
        return ''


def _post(url, data, referer=None, timeout=None, allow_redirects=False):
    global _LAST_PAGE_IO
    hd = {'Content-Type': 'application/x-www-form-urlencoded',
          'Referer': referer or (HOST + '/')}
    try:
        if _LAST_PAGE_IO and (time.time() - _LAST_PAGE_IO) > _IDLE_RESET:
            _sess_reset()
        r = _sess().post(url, data=data, headers=hd,
                         timeout=timeout or _HTTP_TIMEOUT,
                         allow_redirects=allow_redirects)
        r.encoding = 'utf-8'
        _LAST_PAGE_IO = time.time()
        return r
    except Exception:
        return None


# ---------------------------------------------------------------- 图片加速代理
def _b64e(s):
    return base64.urlsafe_b64encode(str(s).encode('utf-8')).decode('ascii').rstrip('=')


def _b64d(s):
    s = str(s)
    return base64.urlsafe_b64decode((s + '=' * (-len(s) % 4)).encode('ascii')).decode('utf-8')


def _img_dechunk(b):
    out = b''
    while True:
        i = b.find(b'\r\n')
        if i < 0:
            break
        try:
            n = int(b[:i].split(b';')[0], 16)
        except Exception:
            break
        if n <= 0:
            break
        out += b[i + 2:i + 2 + n]
        b = b[i + 2 + n + 2:]
    return out


def _img_raw(host, ip, port, path, ref='', rng=None, timeout=15):
    """连指定 IP、SNI 仍是 host（证书不校验），返回 (status, headers, body)。

    全局信号量限连接数：图床同域 3 个 IP，预热 + 按需竞速叠起来很容易打到 20+ 连接，
    实测会被抽掉几张（图片永远空白）。10 路以内稳定。
    """
    got = _IMG_SEM.acquire(timeout=25)
    if not got:
        raise Exception('img busy')
    try:
        return _img_raw_inner(host, ip, port, path, ref, rng, timeout)
    finally:
        _IMG_SEM.release()


def _img_raw_inner(host, ip, port, path, ref='', rng=None, timeout=15):
    sock = socket.create_connection((ip, port), timeout=timeout)
    ss = sock
    try:
        ss = ssl._create_unverified_context().wrap_socket(sock, server_hostname=host)
        host_hdr = host if port in (443, 80) else '%s:%d' % (host, port)
        lines = ['GET %s HTTP/1.1' % path,
                 'Host: %s' % host_hdr,
                 'User-Agent: %s' % UA,
                 'Accept: image/*,*/*;q=0.8',
                 'Accept-Encoding: identity',
                 'Connection: close']
        if ref:
            lines.append('Referer: %s' % ref)
        if rng:
            lines.append('Range: %s' % rng)
        ss.sendall(('\r\n'.join(lines) + '\r\n\r\n').encode('latin1'))
        buf = b''
        while True:
            c = ss.recv(65536)
            if not c:
                break
            buf += c
            if len(buf) > 12 * 1024 * 1024:
                break
    finally:
        try:
            ss.close()
        except Exception:
            pass
        if ss is not sock:
            try:
                sock.close()
            except Exception:
                pass
    head, _, body = buf.partition(b'\r\n\r\n')
    hl = head.split(b'\r\n')
    try:
        status = int(hl[0].split()[1])
    except Exception:
        status = 0
    hd = {}
    for ln in hl[1:]:
        if b':' in ln:
            k, v = ln.split(b':', 1)
            hd[k.strip().lower().decode('latin1')] = v.strip().decode('latin1')
    if 'chunked' in hd.get('transfer-encoding', '').lower():
        body = _img_dechunk(body)
    return status, hd, body


def _img_ips(host, port):
    with _PX_LOCK:
        c = _PX_IPS.get(host)
        if c:
            return list(c)
    ips = []
    try:
        for it in socket.getaddrinfo(host, port, socket.AF_INET, socket.SOCK_STREAM):
            ip = it[4][0]
            if ip not in ips:
                ips.append(ip)
    except Exception:
        ips = []
    with _PX_LOCK:
        _PX_IPS[host] = ips
    return list(ips)


def _img_note(host, ip):
    """把本次成功的 IP 提到首位，后续直接用它。"""
    with _PX_LOCK:
        cur = _PX_IPS.get(host) or []
        if cur and cur[0] == ip:
            return
        _PX_IPS[host] = [ip] + [x for x in cur if x != ip]


def _img_one(host, ip, port, path, ref):
    st, hd, body = _img_raw(host, ip, port, path, ref, None, timeout=10)
    if st != 200 or not body:
        raise Exception('status %s' % st)
    return hd.get('content-type') or 'image/jpeg', body


def _img_fetch_fast(url, ref=''):
    """单连接按"最快 IP 优先"取图，供列表页批量预热用（不竞速，省连接数）。"""
    sp = urlsplit(url)
    host = sp.hostname
    if not host:
        raise Exception('bad url')
    port = sp.port or (443 if sp.scheme == 'https' else 80)
    path = (sp.path or '/') + (('?' + sp.query) if sp.query else '')
    last = None
    for ip in _img_ips(host, port)[:3]:
        try:
            ct, body = _img_one(host, ip, port, path, ref)
            _img_note(host, ip)
            return ct, body
        except Exception as e:
            last = e
    raise last if last is not None else Exception('img fetch failed')


def _img_one_delayed(host, ip, port, path, ref, delay, win):
    if delay:
        time.sleep(delay)
        if win.get('ip'):
            raise Exception('skip')
    ct, body = _img_one(host, ip, port, path, ref)
    if win.get('ip'):
        raise Exception('skip')
    win['ip'] = ip
    return ct, body


def _img_fetch(url, ref=''):
    """多 IP 竞速整份拉取；返回 (content-type, bytes)。异常由调用方回落直链。

    为什么不按 Range 分段：同一张 54KB 的海报，单连接 2.4~6.7s（各 IP 波动很大，
    .46 稳在 2.4~2.7s，.37/.43 会飘到 5~6.7s），4 段并发反而 2.8s——分段省下的
    传输时间抵不过 4 次额外的 TLS 握手（每次 0.7~1.5s），且该图床 416 对小文件
    不稳。真正值钱的是**同时向 3 个 IP 发起同一请求，取最先到手的那个**：
    实测 3 次分别 2.09 / 0.17 / 1.79s，永远不会踩到慢节点（curl 单连曾 16.8s）。
    """
    sp = urlsplit(url)
    host = sp.hostname
    if not host:
        raise Exception('bad url')
    port = sp.port or (443 if sp.scheme == 'https' else 80)
    path = (sp.path or '/') + (('?' + sp.query) if sp.query else '')
    ips = _img_ips(host, port)[:3]
    if not ips:
        raise Exception('dns failed')
    # 三个 IP 同时发起、取最先到手的：实测 A/B 中位 2.82s vs 错峰 3.5s，
    # 且全并发更稳（2.05~3.6s，错峰会飘到 4.1s）——窄带下三路争抢的损失
    # 小于"首个 IP 恰好是慢节点"的风险。
    win = {'ip': ''}
    ip_of = {}
    for ip in ips:
        ip_of[_px_pool().submit(_img_one_delayed, host, ip, port, path, ref,
                                0, win)] = ip
    pending = set(ip_of)
    last = None
    while pending:
        done, pending = wait(pending, timeout=28, return_when=FIRST_COMPLETED)
        for f in done:
            try:
                r = f.result()
                if r and r[1]:
                    _img_note(host, ip_of[f])
                    for x in pending:
                        x.cancel()
                    return r
            except Exception as e:
                last = e
        if not done:
            break
    raise last if last is not None else Exception('img fetch failed')


def _img_cache_get(url):
    with _PX_IMG_LOCK:
        c = _PX_IMG.get(url)
        if c is not None:
            _PX_IMG.move_to_end(url)
        return c


def _img_cache_put(url, val):
    global _PX_IMG_BYTES
    with _PX_IMG_LOCK:
        _PX_IMG[url] = val
        _PX_IMG.move_to_end(url)
        _PX_IMG_BYTES = sum(len(v[1]) for v in _PX_IMG.values())
        while _PX_IMG_BYTES > _PX_IMG_MAXB and len(_PX_IMG) > 1:
            _, old = _PX_IMG.popitem(last=False)
            _PX_IMG_BYTES -= len(old[1])


class _Job(object):
    def __init__(self):
        self.ev = threading.Event()
        self.val = None
        self.err = None

    def done(self, val=None, err=None):
        self.val = val
        self.err = err
        self.ev.set()

    def wait(self, t):
        self.ev.wait(t)
        if self.err is not None:
            raise self.err
        return self.val


def _img_get(url, ref='', fast=False):
    """单飞：同一个 URL 的并发请求只拉一次。fast=列表预热，走单连接。"""
    c = _img_cache_get(url)
    if c is not None:
        return c
    with _PX_FLIGHT_LOCK:
        job = _PX_FLIGHT.get(url)
        owner = job is None
        if owner:
            job = _Job()
            _PX_FLIGHT[url] = job
    if not owner:
        # 壳按需请求最多等 3s：预热的 job 可能在队列里排队或卡在慢节点上，
        # 实测量到过一张图等 26s（排在 6 个预热任务后面）——宁可自己再拉一次。
        v = job.wait(4.0)
        if v:
            return v
        val = _img_fetch_fast(url, ref)
        _img_cache_put(url, val)
        return val
    # 主路径走单连接（IP 记忆已把最快的排在最前），只有它整条链路都失败才动用
    # 三 IP 竞速——竞速每张图要 3 条连接，10 张图叠起来会被图床抽掉几张（实测空白）。
    try:
        val = _img_fetch_fast(url, ref)
    except Exception:
        val = _img_fetch(url, ref)
    try:
        _img_cache_put(url, val)
        job.done(val)
        return val
    except Exception as e:
        job.done(err=e)
        raise
    finally:
        with _PX_FLIGHT_LOCK:
            _PX_FLIGHT.pop(url, None)


def _px_pool():
    global _PX_POOL
    if _PX_POOL is None:
        _PX_POOL = ThreadPoolExecutor(max_workers=_PX_WORKERS)
    return _PX_POOL


def _px_warm_pool():
    """列表预热用的小池：多连接能叠带宽，但连太多反而互相抢（实测 12 路预热 + 9 路按需
    同时打，单张从 1.4s 掉到 6.8s）；6 路是这张窄带图床的甜点。"""
    global _PX_WARM
    if _PX_WARM is None:
        _PX_WARM = ThreadPoolExecutor(max_workers=6)
    return _PX_WARM


def _px_handler():
    class _H(_BHR):
        protocol_version = 'HTTP/1.1'

        def log_message(self, *a):
            pass

        def do_GET(self):
            self._do(False)

        def do_HEAD(self):
            self._do(True)

        def _do(self, head_only):
            from urllib.parse import urlparse, parse_qs
            try:
                pr = urlparse(self.path)
                q = parse_qs(pr.query)
                if not q.get('u'):
                    body = b'dyg7 img accel proxy'
                    self.send_response(200)
                    self.send_header('Content-Type', 'text/plain')
                    self.send_header('Content-Length', str(len(body)))
                    self.end_headers()
                    if not head_only:
                        self.wfile.write(body)
                    return
                u = _b64d(q['u'][0])
                ref = _b64d(q['r'][0]) if q.get('r') else HOST + '/'
                try:
                    ct, data = _img_get(u, ref)
                except Exception:
                    # 拉不到就 302 回原图，壳自己再取，不影响功能
                    self.send_response(302)
                    self.send_header('Location', u)
                    self.send_header('Content-Length', '0')
                    self.end_headers()
                    return
                self.send_response(200)
                self.send_header('Content-Type', ct)
                self.send_header('Content-Length', str(len(data)))
                self.send_header('Cache-Control', 'public, max-age=604800')
                self.send_header('Access-Control-Allow-Origin', '*')
                self.end_headers()
                if not head_only:
                    self.wfile.write(data)
            except Exception:
                try:
                    self.send_response(500)
                    self.send_header('Content-Length', '0')
                    self.end_headers()
                except Exception:
                    pass

    return _H


def _px_start():
    global _PX_PORT
    with _PX_LOCK:
        if _PX_PORT:
            return _PX_PORT
        if not _HAS_PX:
            return 0
        try:
            srv = _ss.ThreadingTCPServer(('127.0.0.1', 0), _px_handler())
            srv.daemon_threads = True
            srv.allow_reuse_address = True
            _PX_PORT = srv.server_address[1]
            threading.Thread(target=srv.serve_forever, daemon=True).start()
        except Exception:
            _PX_PORT = 0
        return _PX_PORT


def _img_wrap(url):
    """封面图 → 本地代理地址；关闭/失败一律原样返回。"""
    if not url or not _PX_ACCEL:
        return url
    try:
        p = _px_start()
        if not p:
            return url
        return 'http://127.0.0.1:%d/i?u=%s&r=%s' % (p, _b64e(url), _b64e(HOST + '/'))
    except Exception:
        return url


def _img_warm(url):
    """详情页返回前先把图拉进缓存，壳来取时直接命中。"""
    if not url or not _PX_ACCEL:
        return
    try:
        if not _px_start():
            return
        _px_pool().submit(_img_get, url, HOST + '/')
    except Exception:
        pass


def _img_unwrap(p):
    """从代理地址反解原图 URL（列表预热用）。"""
    if not p or '?u=' not in p:
        return ''
    for kv in p.split('?', 1)[1].split('&'):
        if kv.startswith('u='):
            try:
                return _b64d(kv[2:])
            except Exception:
                return ''
    return ''


def _img_prefetch(urls, limit=0):
    """列表页图片预热。**默认关闭（limit=0），实测有害，别再开。**

    2026-12-06 实机 A/B（雷电模拟器，电影分类首屏）：
      预热 5 张 → 5s 出 3/5，12s 出 8/10，但**每轮都有 1~2 张永远空白**
                  （侦战 5007.jpg 反复中招）；禁用预热 → 4s 出 3/5、10s 首屏 5/5 全出。
    原因：壳自己就会对首屏 10 张并发请求，预热再叠 5 条单连接 → 同域 3 个 IP 上
    十几条连接抢那 40~55KB/s 的窄带，图床开始抽请求；被抽掉的那张在 Glide 里就是永久空白
    （它不会重试）。留着这个开关只是为了以后换到宽带图床时能一键打开。
    """
    if not urls or not _PX_ACCEL or limit <= 0:
        return
    try:
        if not _px_start():
            return
    except Exception:
        return
    pool = _px_warm_pool()
    for u in list(urls)[:limit]:
        if not u:
            continue
        try:
            pool.submit(_img_get, u, HOST + '/', True)
        except Exception:
            pass


# ---------------------------------------------------------------- 列表
_CARD_LI = re.compile(r'<li class="p1[^"]*">(.*?)</li>', re.S)


def _cards(h):
    out = []
    for li in _CARD_LI.findall(h or ''):
        m = re.search(r'<a[^>]+href="(/[a-z]+/[a-z0-9/]*?\d+\.html)"[^>]*?(?:title="([^"]*)")?', li)
        if not m:
            continue
        u = m.group(1)
        name = _clean(m.group(2))
        if not name:
            nm = re.search(r'<p class="name">([^<]*)</p>', li)
            name = _clean(nm.group(1)) if nm else ''
        if not name:
            continue
        pic = (re.search(r'data-original="([^"]*)"', li) or [None, ''])[1]
        rem = (re.search(r'<p class="other"><i>([^<]*)</i>', li) or [None, ''])[1]
        out.append({
            'vod_id': u,
            'vod_name': name,
            'vod_pic': _img_wrap(_clean(pic)),
            'vod_remarks': _clean(rem),
        })
    return out


def _pagecount(h):
    m = re.search(r'href="[^"]*index_(\d+)\.html"[^>]*>\s*尾页', h or '')
    if m:
        return int(m.group(1))
    nums = [int(x) for x in re.findall(r'index_(\d+)\.html', h or '')]
    return max(nums) if nums else 1


# ---------------------------------------------------------------- 详情
# 2026-12-10 修 BUG（用户：「播放页面 简介 演员 导演等信息需来自主站域名」）：
# 站点详情字段是 **`◉　年　　代　2026`**（列表符号换成 ◉、字段名用全角空格撑开、
# **完全没有冒号**），只有少数页还是 `◎…`。旧实现卡在两条死条件上——
#   ① 只认 `◎`：`◉` 一个都匹配不到（`◎` 只出现在 `<meta name="description">` 的
#      截断副本里，所以旧代码从 head 里那段起算，拿到的还是残句）；
#   ② 只认 `[:：]`：即便认对了符号，`◉　年　　代　2026` 没有冒号，照样解析失败。
# 结果 45 个抽样页里 **42 个** 的年份/产地/类别/导演/主演全空，真机详情只剩
# 「站源/类型/简介」。现在改成：定位 `<div class="ct-l">` → 切到第一个 `<hr` →
# 按行拆（`</div>` `<br>` `</p>` 都算换行）→ 行首是 ◉/◎/● 就开新字段，
# 不是就作为续行追加（主演名单/简介正文都是多行的）。
_FMARK = '◉◎●▪▶'
# 字段名靠白名单认（不靠空格数量猜：`片　　名` 和 `年　　代` 的空格宽度还不一样）
_FKEYS = sorted([
    '豆瓣评分', '豆瓣链接', 'IMDb评分', 'IMDb链接', '上映日期', '单集片长',
    '译名', '片名', '年代', '产地', '类别', '语言', '字幕', '片长', '集数', '季数',
    '导演', '编剧', '主演', '演员', '简介', '类型', '地区', '又名', '名称', '标签',
    '备注', '评分', '格式', '大小', '更新', '主持', '嘉宾', '首播', '剧情', '状态',
], key=len, reverse=True)


def _ct_seg(h):
    """取出详情信息区（`<div class="ct-l">` 到第一个 `<hr`），避开 head 里的 meta 残句。"""
    s = h or ''
    i = s.find('class="ct-l"')
    if i < 0:
        j = s.find('</head>')
        i = s.find('◎', j if j > 0 else 0)
        if i < 0:
            return ''
    s = s[i:]
    k = s.find('<hr')
    return s[:k] if k > 0 else s[:12000]


def _kv(ln):
    """`◉　年　　代　2026` → ('年代', '2026')；`◎年代: 2026` 也认。"""
    t = ln.lstrip(_FMARK + ' \t\u3000')
    compact = re.sub(r'\s+', '', t)
    for k in _FKEYS:
        if compact.startswith(k):
            # 回到原串定位「字段名最后一个字符」，后面才是值（保住值里的空格/全角·）
            n = 0
            for i, ch in enumerate(t):
                if not ch.isspace():
                    n += 1
                    if n == len(k):
                        return k, t[i + 1:].strip().lstrip(':：').strip()
            return k, ''
    m = re.match(r'([^:：\s]{1,8})\s*[:：]\s*(.*)$', t)
    if m:
        return m.group(1), m.group(2).strip()
    m = re.match(r'(\S{1,6})\s+(.+)$', t)
    if m:
        return m.group(1), m.group(2).strip()
    return '', t


def _fields(h):
    """→ (字段dict, 简介, 信息区原文)。字段键：片名/年代/产地/类别/导演/主演/…"""
    seg = _ct_seg(h)
    if not seg:
        return {}, '', ''
    s = re.sub(r'<(?:br|/p|/div|/li)\s*/?>', '\n', seg)
    s = re.sub(r'<[^>]+>', '', s)
    s = htmlmod.unescape(s).replace('\xa0', ' ')
    lines = [re.sub(r'\s+', ' ', x).strip() for x in s.split('\n')]
    fields, intro, cur = {}, '', None
    for ln in [x for x in lines if x]:
        if ln[0] in _FMARK:
            k, v = _kv(ln)
            if k == '简介':
                cur, intro = 'intro', v
            elif k:
                if not fields.get(k):
                    fields[k] = v
                cur = k
            else:
                cur = None
        elif cur == 'intro':
            intro += ln            # 中文段落直接拼，不要空格
        elif cur:
            fields[cur] = (fields.get(cur, '') + ' ' + ln).strip()  # 主演/导演多行名单
    # 主演名单可能十几行，详情页只显示一行，截断省流量也够看
    for k, cap in (('主演', 200), ('演员', 200), ('导演', 120), ('编剧', 120)):
        if len(fields.get(k, '')) > cap:
            fields[k] = fields[k][:cap].strip()
    return fields, intro.strip()[:1500], seg


def _play_lines(h):
    """[(线路名, [(集名, play_path)])]，按 class="playfrom" 区块切。

    **当前不进线路**：这些在线线路含视频贴片广告，已按用户要求从 detailContent 摘除；
    函数保留，恢复时在 detailContent 里接回 for 循环即可。"""
    marks = [m.start() for m in re.finditer(r'class="playfrom', h or '')]
    out = []
    for i, p in enumerate(marks):
        end = marks[i + 1] if i + 1 < len(marks) else len(h)
        seg = h[p:end]
        nm = re.search(r'</i>\s*([^<]{1,30})\s*</li>', seg)
        raw = _clean(nm.group(1)) if nm else ''
        plays = re.findall(
            r'<a\s+title=[\'"]([^\'"]*)[\'"]\s+href=\s*[\'"](/e/DownSys/play/\?[^\'"]+)[\'"]', seg)
        if not plays:
            continue
        eps = []
        for t, u in plays:
            eps.append((_clean(t) or '正片', htmlmod.unescape(u)))
        out.append((raw, eps))
    return out


def _magnets(h):
    out, seen = [], set()
    for u, t in re.findall(r'<a[^>]+href="(magnet:\?xt=urn:btih:[^"]+)"[^>]*>([^<]*)</a>', h or ''):
        u = htmlmod.unescape(u)
        if u in seen:
            continue
        seen.add(u)
        out.append((_strip_wm(t) or '磁力', u))
    return out


def _ep_short(name):
    """'67.1080p…' 风格的集名 → '67'（认不出返回空串）。"""
    m = re.match(r'\s*(\d{1,4}(?:\s*[-~]\s*\d{1,4})?)', name or '')
    return re.sub(r'\s+', '', m.group(1)) if m else ''


def _num_span(name):
    """'01-15.1080p…' → ('01', '15')；'16.1080p…' → ('16', '16')。"""
    nums = re.findall(r'\d{1,4}', _ep_short(name) or '')
    if not nums:
        return '', ''
    return nums[0], nums[-1]


def _group_label(items):
    """一张表（一个版本/季）→ 线路名：画质 + 集数区间（表头没给版本名时用）。

    站点多数表的 td 里只有「磁力：<a>片名</a>」，没有版本名（沧元图/诛仙动画多季
    同页就是这种），旧实现只能回落「磁力」，多条线路就变成 磁力/磁力2/磁力3。
    """
    labs = [_quality(t) for t, _u in items]
    q = max(set(labs), key=labs.count) if labs else ''
    rng = ''
    if len(items) > 1:
        a = _num_span(items[0][0])[0]
        b = _num_span(items[-1][0])[1]
        if a and b and a != b:
            rng = '%s~%s' % (a, b)
    return ' '.join(x for x in (q, rng) if x).strip()


# ---------------------------------------------------------------- 季号识别
# 2026-12-08 用户要求：线路名要看得出「这条线里有第几季」。
# 站点一页塞多季同页时表头常常是空的（万物生灵：表0 只有一条 `第七季全`、表1 是
# `第六季01-04`+`第六季05-06`、表2 是 `第4-5季全`+`第三季01..06`），旧实现只能按画质
# 回落成 `1080P / 1080P2 / 1080P3`，用户看到的三条线无法区分是哪几季。
# 现在从「表头 + 该表每条磁力标题」里抽季号：`第二季` / `第4-5季` / `第11季` / `S08E01`
# / `Season 3` 全认，中文数字转阿拉伯，连续区间压成 `第3-5季`。
_CN_DIGIT = {'零': 0, '一': 1, '二': 2, '两': 2, '三': 3, '四': 4,
             '五': 5, '六': 6, '七': 7, '八': 8, '九': 9}
_CN_CHARS = '零一二两三四五六七八九十'
_RE_S_CN = re.compile(
    r'第\s*([0-9]{1,2}|[%s]{1,3})\s*(?:[-~—–至到]\s*([0-9]{1,2}|[%s]{1,3}))?\s*[季部]'
    % (_CN_CHARS, _CN_CHARS))
_RE_S_EN = re.compile(r'(?<![A-Za-z])S\s*(\d{1,2})\s*E\s*\d{1,3}', re.I)
_RE_S_WORD = re.compile(r'Season\s*(\d{1,2})', re.I)


def _cn2int(s):
    """'三'→3、'十一'→11、'二十一'→21；'05'→5；认不出返回 None。"""
    s = (s or '').strip()
    if not s:
        return None
    if s.isdigit():
        return int(s)
    if not all(ch in _CN_CHARS for ch in s):
        return None
    if '十' in s:
        a, _, b = s.partition('十')
        if len(b) > 1 or (a and a not in _CN_DIGIT) or (b and b not in _CN_DIGIT):
            return None
        return (_CN_DIGIT[a] if a else 1) * 10 + (_CN_DIGIT[b] if b else 0)
    return _CN_DIGIT.get(s) if len(s) == 1 else None


def _seasons_in(text):
    """从一段标题里抽所有季号（列表，可能多个）。"""
    out = []
    t = text or ''
    for m in _RE_S_CN.finditer(t):
        a = _cn2int(m.group(1))
        b = _cn2int(m.group(2)) if m.group(2) else None
        if a is None:
            continue
        if b is None or b < a or b - a > 20:
            b = a
        out.extend(range(a, b + 1))
    for m in _RE_S_EN.finditer(t):
        out.append(int(m.group(1)))
    for m in _RE_S_WORD.finditer(t):
        out.append(int(m.group(1)))
    return [x for x in out if 0 < x <= 99]


def _fmt_seasons(ss):
    """{1,2,3,5} → '第1-3季、第5季'。"""
    nums = sorted(ss)
    spans, a, b = [], nums[0], nums[0]
    for x in nums[1:]:
        if x == b + 1:
            b = x
        else:
            spans.append((a, b))
            a = b = x
    spans.append((a, b))
    txt = '、'.join(('第%d季' % a) if a == b else ('第%d-%d季' % (a, b)) for a, b in spans)
    return txt[:24]


def _season_label(head, items):
    """一组磁力 → 季名，如 `第3-5季` / `第6季`；整组都抽不到季号返回 ''。

    表头优先：站点会把「续作」按自己的季号挂表头，而种子文件名用的是另一套编号
    （实习医生风云 2026 续作：表头 `第十季`，种子里却全是 `Scrubs.2026.S01E01`）——
    两边对不上时信表头，否则会出「第1季、第10季」这种鬼名。
    表头没写季号（万物生灵大部分表）才用种子名里的季号；两边有交集说明是跨季打包，取并集。
    """
    hs = set(_seasons_in(head))
    ins = set()
    for t, _u in items:
        ins.update(_seasons_in(t))
    if hs:
        ss = (hs | ins) if (hs & ins) else hs
    else:
        ss = ins
    return _fmt_seasons(ss) if ss else ''


_TBL_RE = re.compile(r'<table[^>]*cellspacing="1".*?</table>', re.S)
_MAG_A_RE = re.compile(r'<a[^>]+href="(magnet:\?[^"]+)"[^>]*>([^<]*)</a>')


# 站点水印/广告方括号：[最新电影www.dyg7.com]、[电影港地址发布页]、【www.dygang.me】等
# 这些字串**同时出现在 magnet 的 dn= 参数里**，而 OK影视 会把 dn 当选集名显示，
# 所以必须在名字这一层就洗掉（2026-12-06 实机：选集里每条都拖着 […dyg7.com] 尾巴）。
_WM_RE = re.compile(
    r'[\[\(【][^\[\]\(\)【】]{0,60}?'
    r'(?:www\.|\.(?:com|net|me|tv|cc|xyz|top|info|org)|电影港|最新电影|地址发布|收藏|备用|dyg\d)'
    r'[^\[\]\(\)【】]{0,60}[\]\)】]', re.I)

_Q_TAGS = (('2160', '4K'), ('4k', '4K'), ('1080', '1080P'), ('720', '720P'), ('480', '480P'))
_LANG_RE = re.compile(r'(国语|粤语|双语|中字|中英|英字|内封|内嵌|外挂|韩语|日语|英语|无字)')


def _strip_wm(s):
    """去掉名字里的站点水印方括号（可连续多层）。"""
    t = _clean(s)
    for _ in range(3):
        t2 = _WM_RE.sub(' ', t)
        if t2 == t:
            break
        t = t2
    return re.sub(r'\s{2,}', ' ', t).strip(' .-_|,，')


def _quality(s):
    """从标题里认画质：2160p/4k→4K、1080p→1080P…（认不出返回空串）。"""
    low = (s or '').lower()
    for k, lab in _Q_TAGS:
        if k in low:
            return lab
    return ''


def _ver_label(t):
    """版本名（电影用）：2160p.国粤双语.HD内封中字无水印.mkv → '4K 国粤双语'。"""
    raw = re.sub(r'\.(mp4|mkv|avi|rmvb|mov|torrent|wmv)$', '', _strip_wm(t), flags=re.I).strip()
    q = _quality(raw)
    # 先把纯噪声词（画质/封装/水印）整段抹掉，剩下的才是能区分版本的字（语言、帧率）
    raw = re.sub(r'(无水印|高清|内封|内嵌|外挂|中英双字|中文字幕|中字|英字|HD|BD|HDR|'
                 r'WEB-?DL|蓝光|国语中字|HEVC|H26[45]|X26[45]|AAC|MKV|MP4)', ' ', raw, flags=re.I)
    toks = [x for x in re.split(r'[._\-\s]+', raw) if x and not _quality(x)]
    langs = [x for x in toks if _LANG_RE.search(x)]
    fps = [x for x in toks if re.fullmatch(r'\d{2,3}fps', x, re.I)]
    tail = ' '.join((fps[:1] + langs[:1]))
    return ((q + ' ' if q else '') + tail).strip()[:18]


def _ep_name(t):
    """磁力标题 → 选集名。

    站点标题两种形态：
      剧集 01-04.2160p.HD国语中字无水印.mp4  → 截到画质标签为止 → '01-04'
      电影 2160p.国粤双语.HD内封中字无水印.mkv → 开头就是画质，截完全是空的
    **BUG（2026-12-06 实机）**：旧实现截空后一律回落 '磁力'，于是非电影 tab 的
    选集里十几条全叫「磁力」。现在截空则改用版本名（画质+语言），绝不退化成「磁力」。
    """
    raw = re.sub(r'^磁\s*力\s*[:：]?\s*', '', _strip_wm(t))
    raw = re.sub(r'\.(mp4|mkv|avi|rmvb|mov|torrent|wmv)$', '', raw, flags=re.I).strip()
    s = re.sub(r'[.\-_\s]*(2160p|1080p|720p|480p|4K|HDR|HD|SD)\b.*$', '', raw, flags=re.I)
    s = s.strip(' .-_|,，')
    if s:
        return s[:30]
    return (_ver_label(raw) or raw or '磁力')[:30]


def _mag_clean(u, name=''):
    """交给壳之前的 magnet 净化（2026-12-06 用户要求）：

    1) 去掉 `xl=`（体积字节数）——壳端会把它渲染成体积角标，选集名不显示体积；
    2) `dn=` 里带站点水印（[…最新电影www.dyg7.com]），统一改写成干净片名，
       壳端也是拿 dn 当选集名显示的；
    3) `xt=`（btih）与 `tr=`（tracker）一律保留，否则下载器找不到种子/节点。
    """
    try:
        head, _sep, qs = (u or '').partition('?')
        keep = []
        for p in [x for x in qs.split('&') if x]:
            if p.split('=', 1)[0].lower() in ('xl', 'dn'):
                continue
            keep.append(p)
        nm = re.sub(r'\.(mp4|mkv|avi|rmvb|mov|torrent|wmv)$', '', _strip_wm(name or ''), flags=re.I).strip()
        if nm:
            keep.insert(0, 'dn=' + quote(nm, safe=''))
        return head + '?' + '&'.join(keep)
    except Exception:
        return u


def _magnet_groups(h):
    """按 <table cellspacing="1"> 把磁力分组：[(组名, [(集名, magnet)])]。

    站点结构（2026-12-06 实测）：一张 cellspacing=1 的表 = 一个版本/季，
    表内每个 <a href="magnet:...">就是一个下载项：
      「坏猴子 第二季」→ 表0「第二季」1 条 + 表2「第一季」9 条（每集一个）
      「十万狂花入梦来」→ 表0 6 条（01-11 / 12-17 / … / 全集打包）
      「不为人知的故事」→ 表0 2 条（01-04 2160p / 01-08 1080p，其实是两种画质）
    电影（/dy/）通常一张表里就是几个不同版本，仍然按"一磁力一线路"处理。
    """
    out = []
    for tb in _TBL_RE.findall(h or ''):
        items = []
        for mm in _MAG_A_RE.finditer(tb):
            u = htmlmod.unescape(mm.group(1))
            t = _strip_wm(mm.group(2))          # 只洗水印，**保留画质**（选集名在输出时再收）
            if not u or any(u == x[1] for x in items):
                continue
            items.append((t, u))
        if not items:
            continue
        i = tb.find('magnet:')
        head = tb[:max(0, i)]
        head = re.sub(r'<a\b[^>]*$', '', head)      # 去掉最后一个未闭合的 <a 标签
        head = re.sub(r'<[^>]+>', ' ', head)
        head = _strip_wm(head)
        head = re.sub(r'磁\s*力\s*[:：]?', '', head).strip()
        out.append((head[:10], items))              # 空串表示"表头没版本名"，由调用方补
    return out


def _pans(h):
    """[(网盘标签, 版本名, 链接)] —— 保留解析能力但**不进线路**（用户确认只要 magnet）。

    站点每个下载表格 td 内是「版本名 <br> 迅雷/夸克/百度链接」；如以后要恢复网盘线路，
    直接把它接回 detailContent 即可。"""
    out, seen = [], set()
    pats = (('夸克网盘', r'https://pan\.quark\.cn/s/[^\s"\'<>]+'),
            ('百度网盘', r'https://pan\.baidu\.com/s/[^\s"\'<>]+'),
            ('迅雷网盘', r'https://pan\.xunlei\.com/s/[^\s"\'<>]+'))
    for td in re.findall(r'<td[^>]*>(.*?)</td>', h or '', re.S):
        ver = _clean(td.split('<br', 1)[0])[:18]
        for tag, pat in pats:
            for u in re.findall(pat, td):
                u = htmlmod.unescape(u).rstrip('"\'')
                if u in seen:
                    continue
                seen.add(u)
                out.append((tag, ver, u))
    return out


# ---------------------------------------------------------------- 播放解析
_RE_M3U8 = re.compile(r'["\'](https?://[^"\']+?\.m3u8[^"\']*)["\']')
_RE_IFRAME = re.compile(r'<iframe[^>]+src=["\'](https?://[^"\']+/share/[^"\']+)["\']')


def _from_share(share_url):
    origin = '/'.join(share_url.split('/')[:3])
    sh = _fetch(share_url, referer=HOST + '/')
    if not sh:
        return ''
    m = _RE_M3U8.search(sh)
    if m:
        return m.group(1)
    m = re.search(r'["\'](/[^"\']+?\.m3u8[^"\']*)["\']', sh)
    if m:
        u = m.group(1)
        return u if u.startswith('http') else origin + u
    return ''


def _resolve_play(play_url):
    """play 页 → m3u8；先绝对地址（ckplayer var video），再 iframe → share 页。"""
    h = _fetch(play_url, referer=HOST + '/')
    if not h:
        return ''
    m = _RE_M3U8.search(h)
    if m:
        return m.group(1)
    fr = _RE_IFRAME.search(h)
    if fr:
        return _from_share(fr.group(1))
    return ''


# ---------------------------------------------------------------- Spider
try:
    from base.spider import Spider as _BaseSpider
except Exception:
    class _BaseSpider(object):
        def init(self, extend=''):
            pass

        def getName(self):
            return ''

        def destroy(self):
            pass


# 详情结果短缓存（2026-12-26）：同一 url 5 分钟内只拉一次页面
_DETAIL_CACHE = OrderedDict()      # url -> (ts, vod dict)
_DETAIL_CACHE_LOCK = threading.Lock()
_DETAIL_TTL = 300.0
_DETAIL_CACHE_MAX = 24

class Spider(_BaseSpider):

    def init(self, extend=''):
        global HOST, _PX_ACCEL
        try:
            ex = json.loads(extend) if extend else {}
        except Exception:
            ex = {}
            for kv in str(extend or '').replace('?', '&').split('&'):
                if '=' in kv:
                    k, v = kv.split('=', 1)
                    ex[k.strip()] = unquote(v.strip())
        if not isinstance(ex, dict):
            ex = {}
        h = ex.get('host')
        if isinstance(h, str) and h.startswith('http'):
            HOST = h.rstrip('/')
        _PX_ACCEL = str(ex.get('accel', '1')).strip().lower() not in ('0', 'false', 'no', 'off')
        try:
            import urllib3
            urllib3.disable_warnings()
        except Exception:
            pass
        return None

    def getName(self):
        return '电影港'

    def destroy(self):
        pass

    def homeContent(self, filter=False):
        return {'class': CLASSES, 'filters': FILTERS}

    def homeVideoContent(self):
        lst = _cards(_fetch(HOST + '/'))
        _img_prefetch([_img_unwrap(v['vod_pic']) for v in lst])
        return {'list': lst}

    def categoryContent(self, tid, pg=1, filter=False, extend=''):
        try:
            tid = str(tid or 'dy').strip().strip('/')
            pg = int(pg or 1)
            # 兼容旧缓存里的 'dy/aqp' 这类复合 tid（重写前 17 个平铺分类的标识）
            if '/' in tid:
                path = '/' + tid + '/'
            else:
                cate = _pick_cate(tid, extend)
                path = '/%s/%s' % (tid, cate + '/' if cate else '')
            if pg > 1:
                path += 'index_%d.html' % pg
            h = _fetch(HOST + path)
            lst = _cards(h)
            _img_prefetch([_img_unwrap(v['vod_pic']) for v in lst])
            return {
                'page': pg,
                'pagecount': _pagecount(h),
                'limit': len(lst),
                'total': 99999,
                'list': lst,
            }
        except Exception:
            return {'page': 1, 'pagecount': 1, 'limit': 0, 'total': 0, 'list': []}

    def detailContent(self, ids):
        try:
            vid = str(ids[0] if isinstance(ids, list) else ids)
            url = vid if vid.startswith('http') else HOST + vid
            # 短 TTL 缓存：返回详情再进退、或壳二次取详情时 0 请求直接出页
            now = time.time()
            with _DETAIL_CACHE_LOCK:
                hit = _DETAIL_CACHE.get(url)
                if hit and (now - hit[0]) < _DETAIL_TTL:
                    _DETAIL_CACHE.move_to_end(url)
                    return {'list': [dict(hit[1])]}
            h = _fetch(url, referer=HOST + '/')
            if not h:
                return {'list': []}
            tm = re.search(r'<title>([^<]*)</title>', h)
            name = _clean(tm.group(1)) if tm else ''
            name = re.sub(r'_?电影港.*$', '', name).strip()
            # 手机版标题尾巴：`…[全集]-在线免费观看-`（只去尾巴，保留 [全集] 等备注）
            name = re.sub(r'\s*[-_ ]*(?:在线免费观看|在线观看|免费观看)[-_ ]*$', '', name).strip()
            # 海报：新版 `.ct-l` 里是 `<p><img alt="" src="...">`，属性顺序不固定，
            # 旧正则 `<img src=` 卡死 → vod_pic 一直为空；这里放宽到任意属性顺序
            cm = re.search(r'<div class="ct-l">.*?<img[^>]+?src="([^"]+)"', h, re.S) or \
                 re.search(r'<meta[^>]+property="og:image"[^>]+content="([^"]+)"', h)
            pic = cm.group(1).strip() if cm else ''
            # 封面图床单连接只有 6~20KB/s，点开详情后要等好几秒；改走本地代理。
            # 这里**不做预热**：详情页左侧是播放器窗口（实测不显示海报），预热只会跟
            # 播放器/后续请求抢那 40KB/s 的窄带，把"点开详情"拖得更慢。
            pic_url = _img_wrap(pic)
            fields, intro, _body = _fields(h)

            year = fields.get('年代', '')
            area = fields.get('产地', '') or fields.get('地区', '')
            cate = fields.get('类别', '') or fields.get('类型', '')
            director = fields.get('导演', '')
            actor = fields.get('主演', '')

            # 只保留磁力线：四条「视频播列表」在线线路实测含视频广告，已按用户要求摘除。
            # 分组规则（2026-12-06 用户要求）：非电影 tab（电视剧/短剧/动漫/综艺）里
            # **同一 cellspacing 表格内的磁力属于同一版本的多集**，应做成一条线路 + 选集；
            # 电影 tab 保持"一磁力一线路"（那是不同画质/版本，不是集）。
            path = urlsplit(url).path
            groups = _magnet_groups(h)
            mags = _magnets(h)

            play_from, play_url = [], []
            if mags and groups and not path.startswith('/dy/'):
                # **注意别再叫 name**：2026-12-06 实机 BUG —— 这里 `for name, items`
                # 覆盖了上面的片名 name，非电影 tab 片名全变成「磁力」。
                seen = {}
                for gname, items in groups:
                    # 命名优先级（2026-12-08）：这组磁力里实际有哪几季 → 表头 → 画质+集数区间。
                    # 万物生灵那种「一页多季、表头全空」的页面，靠季号才能分清
                    # 1080P/1080P2/1080P3 到底谁是谁（用户要求：改成 第7季 / 第6季 / 第3-5季）。
                    lab = _season_label(gname, items) or gname or _group_label(items) or '磁力'
                    if lab in seen:
                        # 同名（同季不同画质/不同打包）先补画质，还重再补序号
                        base = lab
                        q = (_group_label(items).split(' ')[0] if items else '')
                        cand = ('%s %s' % (base, q)) if (q and q.upper() not in base.upper()) else ''
                        if cand and cand not in seen:
                            lab = cand
                        else:
                            k = 2
                            while ('%s%d' % (base, k)) in seen:
                                k += 1
                            lab = '%s%d' % (base, k)
                    seen[lab] = 1
                    # 同组里出现同名集（同一集的不同画质）时，补画质区分，避免两行都叫 67
                    names = [_ep_name(t) for t, _u in items]
                    dup = len(set(names)) < len(names)
                    eps = []
                    for (t, u), nm in zip(items, names):
                        if dup:
                            q = _quality(t)
                            if q and q not in nm:
                                nm = '%s %s' % (nm, q)
                        eps.append('%s$%s' % (nm, _mag_clean(u, t)))
                    play_from.append(lab)
                    play_url.append('#'.join(eps))
            elif mags:
                # 电影 tab：一磁力一版本，线路名直接用版本名（画质+语言），比「磁力1/2/3」直观
                seen = {}
                for t, u in mags:
                    lab = _ver_label(t) or '磁力'
                    seen[lab] = seen.get(lab, 0) + 1
                    if seen[lab] > 1:
                        lab = '%s%d' % (lab, seen[lab])
                    play_from.append(lab)
                    play_url.append('%s$%s' % (_ver_label(t) or t[:24], _mag_clean(u, t)))
            else:
                # 短剧/综艺/部分剧集页面**没有磁力**（只有在线 m3u8 或网盘）。以前这里会
                # 输出一条空的「磁力」线路，点进去什么都没有；改成回落到站点在线线路，
                # 至少能播（这几条含贴片广告，属站点自身行为）。
                for i, (ln, eps) in enumerate(_play_lines(h)):
                    play_from.append(ln or ('在线%d' % (i + 1)))
                    play_url.append('#'.join('%s$%s' % (t, u) for t, u in eps))

            # 简介里附上磁力明文，方便不进播放也能复制（网盘链接按需求不展示）
            extra = []
            for t, u in mags:
                extra.append('磁力：%s\n%s' % (t, u))
            content = intro
            if extra:
                content = (content + '\n\n' + '\n'.join(extra)).strip()

            v = {
                'vod_id': vid,
                'vod_name': name,
                'vod_pic': pic_url,
                'type_name': cate or '电影港',
                'vod_type': cate,
                'vod_year': year,
                'vod_area': area,
                'vod_remarks': '',
                'vod_actor': actor,
                'vod_director': director,
                'vod_content': content or intro,
                'vod_play_from': '$$$'.join(play_from) if play_from else '磁力',
                'vod_play_url': '$$$'.join(play_url),
            }
            with _DETAIL_CACHE_LOCK:
                _DETAIL_CACHE[url] = (time.time(), v)
                try:
                    _DETAIL_CACHE.move_to_end(url)
                except Exception:
                    pass
                while len(_DETAIL_CACHE) > _DETAIL_CACHE_MAX:
                    _DETAIL_CACHE.popitem(last=False)
            return {'list': [v]}
        except Exception:
            return {'list': []}

    def searchContent(self, key, quick=False, pg='1'):
        try:
            r = _post(HOST + '/e/search/index.php', {
                'keyboard': key,
                'show': 'title',
                'tbname': 'news',
                'tempid': '1',
                'Submit22': '搜索',
                'starttime': '0000-00-00',
                'endtime': '0000-00-00',
                'startprice': '0',
                'endprice': '0',
            }, referer=HOST + '/')
            if r is None:
                return {'list': []}
            loc = r.headers.get('Location', '')
            if not loc:
                return {'list': []}
            res = urljoin(HOST + '/e/search/index.php', loc)
            return {'list': _cards(_fetch(res, referer=HOST + '/'))}
        except Exception:
            return {'list': []}

    def playerContent(self, flag, id, vipFlags=None):
        pid = str(id or '').strip()
        # 壳可能把 "集名$id" 整条传进来
        if '$' in pid:
            head, tail = pid.rsplit('$', 1)
            if head and len(head) <= 40 and not any(c in head for c in '/:?&='):
                pid = tail
        try:
            if pid.startswith('magnet:'):
                return {'parse': 0, 'url': pid, 'header': json.dumps({'User-Agent': UA})}
            if pid.startswith('http') and 'pan.' in pid.split('/')[2]:
                return {'parse': 1, 'playUrl': '', 'url': pid,
                        'header': json.dumps({'User-Agent': UA, 'Referer': HOST + '/'})}
            if not pid.startswith('http'):
                pid = HOST + pid
            m3u8 = _resolve_play(pid)
            if not m3u8:
                # 解不出就把播放中间页丢给壳内浏览器
                return {'parse': 1, 'playUrl': '', 'url': pid,
                        'header': json.dumps({'User-Agent': UA, 'Referer': HOST + '/'})}
            origin = '/'.join(m3u8.split('/')[:3])
            return {'parse': 0, 'url': m3u8,
                    'header': json.dumps({'User-Agent': UA, 'Referer': origin + '/'})}
        except Exception:
            return {}

    def isVideoFormat(self, url):
        return False

    def manualVideoCheck(self):
        return False
