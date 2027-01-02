import 'assets://js/lib/crypto-js.js';
var __ESM_SPIDER__ = null;
/* ═══ 多端兼容垫片（2027-01-02 · OK影视 5.1.6 + CupO-X 双端） ═══
 * · OK影视 的 req(url, opts) 同步返回 {code,headers,content}，CupO-X 的 req 返回 Promise；
 *   这里统一返回 Promise（.then / await 两端都成立），响应头补一份小写别名（HTTP/1.1 的 Set-Cookie 也能命中）。
 * · OK影视 只认 opts.timeout（毫秒），第 3 参 timeout 被忽略；CupO-X 的 opts.timeout 秒/毫秒皆可。
 *   这里把第 3 参并入 opts.timeout，并把 ≤1000 的值按秒折算成毫秒。 */
var __reqRaw = req;
function __req(url, opts, timeoutMs) {
    var o = (opts && typeof opts === 'object') ? opts : {};
    var t = Number(o.timeout), t3 = Number(timeoutMs);
    if (!(t > 0)) t = 0;
    if (!(t3 > 0)) t3 = 0;
    if (t > 0 || t3 > 0) {
        var use = t > 0 ? t : t3;
        if (use <= 1000) use = use * 1000;
        if (o.timeout !== use) {
            var c = {};
            for (var k in o) c[k] = o[k];
            c.timeout = use;
            o = c;
        }
    }
    function norm(x) {
        try {
            if (x && x.headers && typeof x.headers === 'object') {
                for (var hk in x.headers) {
                    var lk = String(hk).toLowerCase();
                    if (lk !== hk && x.headers[lk] === undefined) x.headers[lk] = x.headers[hk];
                }
            }
        } catch (e) { }
        return x;
    }
    var r = __reqRaw(url, o);
    if (r && typeof r.then === 'function') return r.then(norm);
    return Promise.resolve(norm(r));
}

// 瓜子影视.js —— CupO-X 猫源（移植自 py/[高清]瓜子.py，2027-01-01）
// 协议：AES-128-CBC 信封（request_key=hex 大写 AES(params, rand16 key/iv)），
//   keys=b64(RSA-PKCS1v15(JSON{key,iv}))，form urlencode POST，全部文本形态。
//   响应 data.response_key(hex) 用 RSA 私钥解出 key/iv 再 AES 解。
// 鉴权：refresh -> signIn(new_key=SHA1(ms+androidId) 大写 hex, old_key=18 字节构造串
//   HMAC-SHA1)，403 才 signUp；401/403 清 token 重登一次；渠道头三套轮换。
// 相对 py 版的简化（CupO-X 边界，见指南）：
//   - 无 DoH/本机代理通道：域名池顺序竞速兜底
//   - 无 localProxy：UA 白名单 CDN（vd.wmvbo.com）直出，可能 403
//   - play 不做 m3u8/SPS 深度探测：按清晰度降序 resolve，诱饵域名触发重登换源
//   - 不移植 _lq 排序补丁 / HEVC guard / danmaku / 设备文件持久化（内存态）

var GZ_HOSTS = [
    'https://sdapi.wjwyms.com', 'https://api.w32z7vtd.com',
    'https://apinew.qksov.com', 'https://apinew.qwepe.com',
    'https://gzapi.45366fut.com', 'https://gzapi.n55zw7th.com',
    'https://gzapi.tt9butrf.com', 'https://gzapi.unggfd5u.com',
    'https://apinew.uozvr.com', 'https://api.h27sq4f.com',
    'https://api.wbhxjjv.com', 'https://sdapi.e2wu4ht.com',
    'https://sdapi.7wstgq6.com', 'https://api.nstpsw.com',
    'https://api.anctjd.com', 'https://sdapi.ug2wcj.com',
    'https://sdapi.r4u3kw.com', 'https://api.rmedphk.com',
    'https://api.6a7nnf7.com', 'https://api.umygrx3.com',
];
var GZ_SIGN_SALT = '*&zvdvdvddbfikkkumtmdwqppp?|4Y!s!2br';
var GZ_HMAC_KEY = 'd6fc3a4a06adbde89223bvefedc24fecde188aaa9161';
var GZ_ANDROID_ID = '1a2b3c4d5e6f7g8h';
var GZ_RSA_PUB_B64 = 'MIGfMA0GCSqGSIb3DQEBAQUAA4GNADCBiQKBgQDUM5+/y8sPsWkd1/RQS64X259EUwxFXFE5HlA65MqrxnPs0JqoSRojSDy5QhwvROlaD6TwRQHKMY2OAZ6SnQeUJsChTEFIR9qUkwrs3/MVUMxjsv6JS6Oe/juclyJGTgVmDhB55EafXsD0SQYVj/QXXsxR6ewR5E2kL52yAAD4yQIDAQAB';
var GZ_RSA_PRIV_B64 = 'MIICdgIBADANBgkqhkiG9w0BAQEFAASCAmAwggJcAgEAAoGAe6hKrWLi1zQmjTT1ozbE4QdFeJGNxubxld6GrFGximxfMsMB6BpJhpcTouAqywAFppiKetUBBbXwYsYU1wNr648XVmPmCMCy4rY8vdliFnbMUj086DU6Z+/oXBdWU3/b1G0DN3E9wULRSwcKZT3wj/cCI1vsCm3gj2R5SqkA9Y0CAwEAAQKBgAJH+4CxV0/zBVcLiBCHvSANm0l7HetybTh/j2p0Y1sTXro4ALwAaCTUeqdBjWiLSo9lNwDHFyq8zX90+gNxa7c5EqcWV9FmlVXr8VhfBzcZo1nXeNdXFT7tQ2yah/odtdcx+vRMSGJd1t/5k5bDd9wAvYdIDblMAg+wiKKZ5KcdAkEA1cCakEN4NexkF5tHPRrR6XOY/XHfkqXxEhMqmNbB9U34saTJnLWIHC8IXys6Qmzz30TtzCjuOqKRRy+FMM4TdwJBAJQZFPjsGC+RqcG5UvVMiMPhnwe/bXEehShK86yJK/g/UiKrO87h3aEu5gcJqBygTq3BBBoH2md3pr/W+hUMWBsCQQChfhTIrdDinKi6lRxrdBnn0Ohjg2cwuqK5zzU9p/N+S9x7Ck8wUI53DKm8jUJE8WAG7WLj/oCOWEh+ic6NIwTdAkEAj0X8nhx6AXsgCYRql1klbqtVmL8+95KZK7PnLWG/IfjQUy3pPGoSaZ7fdquG8bq8oyf5+dzjE/oTXcByS+6XRQJAP/5ciy1bL3NhUhsaOVy55MHXnPjdcTX0FaLi+ybXZIfIQ2P4rb19mVq1feMbCXhz+L1rG8oat5lYKfpe8k83ZA==';
var GZ_PROFILES = [
    { code: 'GZ0055', Version: '2611020', PackageName: 'com.l80f432b87.m257eee687.kdb80302e720261212', Ver: '3.0.6.5' },
    { code: 'GZ0313', Version: '2610029', PackageName: 'com.x60cfee554.w83230d2f4.uec8ed91b320261202', Ver: '3.0.6.4' },
    { code: 'GZ0055', Version: '2604028', PackageName: 'com.j72416e313.k5597a3177.r29942581220260512', Ver: '3.0.4.7' },
];
var GZ_UA = 'okhttp/3.12.0';
var GZ_PHONE_MODEL = 'xiaomi-redmi note 8 pro';
var GZ_PLAY_UA = 'Lavf/57.83.100';
var GZ_PLAY_REFERER = 'http://WJiZxLXA2.com/';
var GZ_DECOY_HOSTS = ['wanglaoshi.xn--fiqs8s'];
var GZ_TOKEN_TTL_MS = 1800000;
var GZ_CATEGORIES = [['1', '电影'], ['2', '电视剧'], ['4', '动漫'], ['3', '综艺'], ['64', '短剧'], ['5', '海外剧'], ['74', 'AI漫剧'], ['72', '音乐'], ['73', '电影解说'], ['70', '电竞解说'], ['71', '体育解说']];
var GZ_SUBS = {
    '1': [['0', '全部'], ['5', '动作片'], ['29', '悬疑片'], ['6', '喜剧片'], ['7', '爱情片'], ['8', '科幻片'], ['9', '恐怖片'], ['10', '剧情片'], ['11', '战争片'], ['36', '动画片'], ['20', '纪录片'], ['38', '灾难片'], ['61', '犯罪片']],
    '2': [['0', '全部'], ['12', '国产剧'], ['13', '香港剧'], ['14', '台湾剧'], ['15', '欧美剧'], ['16', '日本剧'], ['17', '韩国剧'], ['18', '海外剧'], ['19', '泰国剧'], ['69', '新加坡剧']],
    '4': [['0', '全部'], ['30', '中国动漫'], ['31', '日本动漫'], ['32', '韩国动漫'], ['33', '欧美动漫']],
    '3': [['0', '全部'], ['22', '大陆综艺'], ['23', '港台综艺'], ['24', '日韩综艺'], ['25', '欧美综艺'], ['44', '海外综艺']],
};
var GZ_AREAS = [['0', '全部'], ['大陆', '大陆'], ['香港', '香港'], ['台湾', '台湾'], ['欧美', '俄罗斯,加拿大,德国,意大利,法国,欧美,美国,英国,西班牙'], ['日本', '日本'], ['韩国', '韩国'], ['泰国', '泰国'], ['其他', '其他,印度,新加坡,马来西亚']];
var GZ_SORTS = [['d_id', '综合'], ['d_addtime', '最新'], ['d_hits', '最热'], ['d_score', '高分']];
var GZ_ADULT_RE = /(情色|色情|成人|伦理|倫理|理论|理論|三级|三級|无码|無碼|有码|有碼|步兵|骑兵|騎兵|福利|自拍|探花|偷拍|露点|露點|激情|肉番|里番|裏番|岛国|島國|島国|情欲|情慾|淫|同性)/i;
var GZ_EPISODE_TYPES = ['电视剧', '动漫', '综艺', '短剧', 'AI漫剧'];

// ---------------- 状态 ----------------
var GZ = {
    hostIdx: 0, badHosts: {}, profileIdx: 0,
    token: '', tokenId: '', tokenTime: 0,
    scheme: '', authBlockUntil: 0, renewAt: 0, authBusy: false,
    cache: {}, linesCache: {}, playRef: GZ_PLAY_REFERER, metaLoaded: false,
    navCache: null, resolveCache: {},
};

// ---------------- 基础工具 ----------------
function gzClean(s) { return String(s == null ? '' : s).replace(/[\x00-\x1f\x7f]/g, '').trim(); }
function gzSanitize(s) { return String(s || '').replace(/[$#|]/g, ' ').trim(); }
function gzRand16() {
    var chars = 'abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789', s = '';
    for (var i = 0; i < 16; i++) s += chars.charAt(Math.floor(Math.random() * chars.length));
    return s;
}
function gzJavaHash(s) {
    var h = 0; s = String(s || '');
    for (var i = 0; i < s.length; i++) h = (31 * h + s.charCodeAt(i)) | 0;
    return h;
}
function gzInt4(v) {
    v = v | 0;
    return [((v >>> 24) & 255), ((v >>> 16) & 255), ((v >>> 8) & 255), (v & 255)];
}
function gzBytesHexUpper(bytes) {
    var HEX = '0123456789ABCDEF', s = '';
    for (var i = 0; i < bytes.length; i++) s += HEX.charAt(bytes[i] >> 4) + HEX.charAt(bytes[i] & 15);
    return s;
}
function gzHexToBytes(hex) {
    var out = new Uint8Array(hex.length >> 1);
    for (var i = 0; i < out.length; i++) out[i] = parseInt(hex.substr(i * 2, 2), 16);
    return out;
}
function gzB64ToBytes(b64) {
    var bin = atob(String(b64 || '')), out = new Uint8Array(bin.length);
    for (var i = 0; i < bin.length; i++) out[i] = bin.charCodeAt(i) & 255;
    return out;
}
function gzBytesToB64(bytes) {
    var s = '';
    for (var i = 0; i < bytes.length; i++) s += String.fromCharCode(bytes[i]);
    return btoa(s);
}
function gzBytesToUtf8(bytes) {
    var s = '', i = 0;
    while (i < bytes.length) {
        var c = bytes[i];
        if (c < 0x80) { s += String.fromCharCode(c); i += 1; }
        else if (c < 0xe0) { s += String.fromCharCode(((c & 31) << 6) | (bytes[i + 1] & 63)); i += 2; }
        else if (c < 0xf0) { s += String.fromCharCode(((c & 15) << 12) | ((bytes[i + 1] & 63) << 6) | (bytes[i + 2] & 63)); i += 3; }
        else {
            var cp = ((c & 7) << 18) | ((bytes[i + 1] & 63) << 12) | ((bytes[i + 2] & 63) << 6) | (bytes[i + 3] & 63);
            cp -= 0x10000;
            s += String.fromCharCode(0xd800 + (cp >> 10), 0xdc00 + (cp & 1023));
            i += 4;
        }
    }
    return s;
}
function gzWaToBytes(wa) {
    if (wa && typeof wa.toBytes === 'function') return wa.toBytes();
    var out = new Uint8Array(wa.sigBytes);
    for (var i = 0; i < wa.sigBytes; i++) out[i] = (wa.words[i >>> 2] >>> (24 - (i % 4) * 8)) & 0xff;
    return out;
}
function gzWaFromBytes(u8) {
    var WA = CryptoJS.lib.WordArray;
    if (typeof WA.fromBytes === 'function') return WA.fromBytes(u8);
    if (typeof WA.create === 'function') return WA.create(u8);
    var hex = '';
    for (var i = 0; i < u8.length; i++) hex += ('0' + (u8[i] & 255).toString(16)).slice(-2);
    return CryptoJS.enc.Hex.parse(hex);
}

function gzUtf8ToBytes(str) {
    var out = [];
    for (var i = 0; i < str.length; i++) {
        var c = str.charCodeAt(i);
        if (c >= 0xd800 && c < 0xdc00 && i + 1 < str.length) {
            c = 0x10000 + ((c - 0xd800) << 10) + (str.charCodeAt(i + 1) - 0xdc00);
            i++;
        }
        if (c < 0x80) out.push(c);
        else if (c < 0x800) out.push(0xc0 | (c >> 6), 0x80 | (c & 63));
        else if (c < 0x10000) out.push(0xe0 | (c >> 12), 0x80 | ((c >> 6) & 63), 0x80 | (c & 63));
        else out.push(0xf0 | (c >> 18), 0x80 | ((c >> 12) & 63), 0x80 | ((c >> 6) & 63), 0x80 | (c & 63));
    }
    return out;
}
function gzQnum(k) {
    var s = String(k || '').trim().toLowerCase();
    var m = /(\d{3,4})/.exec(s);
    if (m) return parseInt(m[1], 10);
    if (['4k', 'uhd', '2160p', '原画'].indexOf(s) >= 0) return 2160;
    if (['8k', '4320p'].indexOf(s) >= 0) return 4320;
    if (['2k', '1440p'].indexOf(s) >= 0) return 1440;
    return 0;
}
function gzFmtRemarks(vodContinu) {
    var c = parseInt(vodContinu) || 0;
    if (c <= 0) return '电影';
    if (c > 100000) { var s = String(c); return '更新至' + s.slice(-4, -2) + '/' + s.slice(-2); }
    return '更新至' + c + '集';
}

// ---------------- AES-128-CBC ----------------
function gzAesEncryptHexUpper(plain, key, iv) {
    var enc = CryptoJS.AES.encrypt(
        CryptoJS.enc.Utf8.parse(String(plain)),
        CryptoJS.enc.Utf8.parse(String(key)),
        { iv: CryptoJS.enc.Utf8.parse(String(iv)), mode: CryptoJS.mode.CBC, padding: CryptoJS.pad.Pkcs7 });
    return gzBytesHexUpper(gzWaToBytes(enc.ciphertext));
}
function gzAesDecryptHex(hex, key, iv) {
    var ct = CryptoJS.enc.Hex.parse(String(hex || ''));
    var cp = (CryptoJS.lib.WordArray && CryptoJS.lib.WordArray.fromBytes)
        ? new CryptoJS.lib.CipherParams(ct)
        : CryptoJS.lib.CipherParams.create({ ciphertext: ct });
    var dec = CryptoJS.AES.decrypt(cp, CryptoJS.enc.Utf8.parse(String(key)), {
        iv: CryptoJS.enc.Utf8.parse(String(iv)), mode: CryptoJS.mode.CBC, padding: CryptoJS.pad.Pkcs7,
    });
    return gzBytesToUtf8(gzWaToBytes(dec));
}

// ---------------- RSA PKCS#1 v1.5（BigInt modPow，公钥加密 + 私钥解密） ----------------
function gzModPow(base, exp, mod) {
    var result = 1n, b = base % mod, e = exp;
    while (e > 0n) {
        if (e & 1n) result = (result * b) % mod;
        b = (b * b) % mod;
        e >>= 1n;
    }
    return result;
}
function gzBytesToBig(bytes) {
    var v = 0n;
    for (var i = 0; i < bytes.length; i++) v = (v << 8n) | BigInt(bytes[i]);
    return v;
}
function gzBigToBytes(v, len) {
    var out = new Uint8Array(len);
    for (var i = len - 1; i >= 0 && v > 0n; i--) { out[i] = Number(v & 255n); v >>= 8n; }
    return out;
}
function gzDerRead(buf, i) {
    var tag = buf[i]; i++;
    var ln = buf[i]; i++;
    if (ln & 0x80) {
        var n = ln & 0x7f, v = 0;
        for (var j = 0; j < n; j++) v = v * 256 + buf[i + j];
        i += n; ln = v;
    }
    return [tag, buf.slice(i, i + ln), i + ln];
}
var GZ_RSA_PUB = null, GZ_RSA_PRIV = null;
function gzRsaPub() {
    if (GZ_RSA_PUB) return GZ_RSA_PUB;
    var der = gzB64ToBytes(GZ_RSA_PUB_B64);
    var spki = gzDerRead(der, 0)[1];
    var i = 0;
    i = gzDerRead(spki, i)[2];          // algorithm
    var bits = gzDerRead(spki, i);      // BIT STRING
    var bb = bits[1];
    if (bb[0] === 0) bb = bb.slice(1);  // 未用位数 0
    var rs = gzDerRead(bb, 0)[1];
    var nb = gzDerRead(rs, 0), eb = gzDerRead(rs, nb[2]);
    GZ_RSA_PUB = { n: gzBytesToBig(nb[1]), e: gzBytesToBig(eb[1]) };
    return GZ_RSA_PUB;
}
function gzRsaPriv() {
    if (GZ_RSA_PRIV) return GZ_RSA_PRIV;
    var der = gzB64ToBytes(GZ_RSA_PRIV_B64);
    var outer = gzDerRead(der, 0)[1];
    var r1 = gzDerRead(outer, 0);        // version
    var r2 = gzDerRead(outer, r1[2]);    // 第二个元素：0x02=PKCS#1 的 n；0x30=PKCS#8 的 AlgorithmIdentifier
    var pkcs1, j;
    if (r2[0] === 0x02) {
        pkcs1 = outer;
        j = r1[2];                       // 从 n 开始
    } else {
        // PKCS#8: AlgorithmIdentifier -> OCTET STRING -> 内层 PKCS#1 SEQUENCE
        var oct = gzDerRead(outer, r2[2]);
        pkcs1 = gzDerRead(oct[1], 0)[1];
        j = gzDerRead(pkcs1, 0)[2];      // 内层 version
    }
    var nb = gzDerRead(pkcs1, j); j = nb[2];
    var eb = gzDerRead(pkcs1, j); j = eb[2];
    var db = gzDerRead(pkcs1, j);
    GZ_RSA_PRIV = { n: gzBytesToBig(nb[1]), d: gzBytesToBig(db[1]) };
    return GZ_RSA_PRIV;
}
function gzRsaEncryptB64(msg) {
    var p = gzRsaPub(), k = (p.n.toString(2).length + 7) >> 3;
    var m = gzUtf8ToBytes(String(msg));
    if (m.length > k - 11) throw new Error('rsa msg too long');
    var pad = [];
    while (pad.length < k - m.length - 3) pad.push(1 + Math.floor(Math.random() * 255));
    var block = [0, 2].concat(pad, [0], m);
    var c = gzModPow(gzBytesToBig(block), p.e, p.n);
    return gzBytesToB64(gzBigToBytes(c, k));
}
function gzRsaDecryptB64(s) {
    var p = gzRsaPriv(), k = (p.n.toString(2).length + 7) >> 3;
    var c = gzB64ToBytes(s);
    var em = gzBigToBytes(gzModPow(gzBytesToBig(c), p.d, p.n), k);
    if (em[0] !== 0 || em[1] !== 2) throw new Error('rsa bad padding');
    var idx = -1;
    for (var i = 2; i < em.length; i++) { if (em[i] === 0) { idx = i; break; } }
    if (idx < 0) throw new Error('rsa no separator');
    return em.slice(idx + 1);
}

// ---------------- 设备身份 ----------------
function gzNewKeyMs() {
    return CryptoJS.SHA1(String(Date.now()) + GZ_ANDROID_ID).toString(CryptoJS.enc.Hex).toUpperCase();
}
function gzNewKeyUuid() {
    var u = 'xxxxxxxx-xxxx-4xxx-yxxx-xxxxxxxxxxxx'.replace(/[xy]/g, function (c) {
        var r = Math.random() * 16 | 0;
        return (c === 'x' ? r : ((r & 3) | 8)).toString(16);
    });
    return CryptoJS.SHA1(u).toString(CryptoJS.enc.Hex).toUpperCase();
}
function gzOldKey(style) {
    var now = Math.floor(Date.now() / 1000);
    var rnd = (Math.random() * 4294967296) | 0;
    var buf = gzInt4(now).concat(gzInt4(rnd), [3, 0]);
    var macHexOrB64;
    if (style === 'gz') {
        buf = buf.concat(gzInt4(gzJavaHash(GZ_ANDROID_ID)));
        var mac = CryptoJS.HmacSHA1(gzWaFromBytes(new Uint8Array(buf)), GZ_HMAC_KEY);
        macHexOrB64 = mac.toString(CryptoJS.enc.Base64);
    } else {
        var rb = [];
        for (var i = 0; i < 8; i++) rb.push(Math.floor(Math.random() * 256));
        var rndHex = gzBytesHexUpper(rb).toLowerCase();
        buf = buf.concat(gzInt4(gzJavaHash(rndHex)));
        var mac2 = CryptoJS.HmacSHA1(gzWaFromBytes(new Uint8Array(buf)), GZ_HMAC_KEY);
        macHexOrB64 = mac2.toString(CryptoJS.enc.Hex);
    }
    buf = buf.concat(gzInt4(gzJavaHash(macHexOrB64)));
    return buf;
}
function gzSchemes() {
    var out = [];
    if (GZ.scheme === '501') {
        out.push([gzNewKeyUuid(), gzBytesToB64(new Uint8Array(gzOldKey('gz'))), '501']);
        out.push([gzNewKeyMs(), gzBytesHexUpper(gzOldKey('aw')).toLowerCase(), 'aw']);
    } else if (GZ.scheme === 'aw') {
        out.push([gzNewKeyMs(), gzBytesHexUpper(gzOldKey('aw')).toLowerCase(), 'aw']);
        out.push([gzNewKeyUuid(), gzBytesToB64(new Uint8Array(gzOldKey('gz'))), '501']);
    } else {
        out.push([gzNewKeyMs(), gzBytesHexUpper(gzOldKey('aw')).toLowerCase(), 'aw']);
        out.push([gzNewKeyUuid(), gzBytesToB64(new Uint8Array(gzOldKey('gz'))), '501']);
    }
    return out;
}

// ---------------- 传输层 ----------------
function gzSleep(ms) { return new Promise(function (res) { setTimeout(res, ms); }); }
function gzHeaders(profileIdx, host) {
    var p = GZ_PROFILES[profileIdx] || GZ_PROFILES[0];
    return {
        'Cache-Control': 'no-cache', 'lang': 'zh_cn', 'User-Agent': GZ_UA,
        'Content-Type': 'application/x-www-form-urlencoded; charset=UTF-8',
        'code': p.code, 'Version': p.Version, 'PackageName': p.PackageName,
        'Ver': p.Ver, 'api-ver': p.Ver, 'Referer': host,
    };
}
function gzHostsOrdered() {
    var now = Date.now();
    var good = GZ_HOSTS.filter(function (h) { return (GZ.badHosts[h] || 0) <= now; });
    if (!good.length) good = GZ_HOSTS.slice();
    if (GZ.hostIdx >= 0 && GZ.hostIdx < GZ_HOSTS.length && good.indexOf(GZ_HOSTS[GZ.hostIdx]) >= 0) {
        var first = GZ_HOSTS[GZ.hostIdx];
        good = [first].concat(good.filter(function (h) { return h !== first; }));
    }
    return good;
}
function gzFormEncode(form) {
    var keys = Object.keys(form);
    return keys.map(function (k) {
        return encodeURIComponent(k) + '=' + encodeURIComponent(form[k] == null ? '' : String(form[k]));
    }).join('&');
}
// 信封：AES+RSA 加密 params，域名循环，返回 Promise<{code, obj}>
function gzEnvelope(path, params, allowProfileSwitch) {
    var aesKey = gzRand16(), aesIv = gzRand16();
    var plain = JSON.stringify(params || {});
    var requestKey = gzAesEncryptHexUpper(plain, aesKey, aesIv);
    var keys = gzRsaEncryptB64(JSON.stringify({ key: aesKey, iv: aesIv }));
    var t = String(Math.floor(Date.now() / 1000));
    var signSrc = 'token_id=,token=' + GZ.token + ',phone_type=1,request_key=' + requestKey
        + ',app_id=1,time=' + t + ',keys=' + keys + GZ_SIGN_SALT;
    var signature = md5X(signSrc).toUpperCase();
    var form = {
        token_id: '', token: GZ.token, phone_type: '1',
        request_key: requestKey, app_id: '1', time: t, keys: keys,
        signature: signature, phone_model: GZ_PHONE_MODEL, ad_version: '1',
    };
    var body = gzFormEncode(form);
    var profiles = allowProfileSwitch === false ? [GZ.profileIdx]
        : [GZ.profileIdx].concat([0, 1, 2].filter(function (i) { return i !== GZ.profileIdx; }));
    return (async function () {
        var last = { code: null, obj: null };
        for (var pi = 0; pi < profiles.length; pi++) {
            var code = null, obj = null;
            var hosts = gzHostsOrdered().slice(0, 6);
            for (var hi = 0; hi < hosts.length; hi++) {
                var host = hosts[hi];
                code = null;
                var r = null;
                try {
                    r = await __req(host + path, {
                        method: 'POST', headers: gzHeaders(profiles[pi], host),
                        body: body, postType: 'form',
                    }, 26000);
                } catch (e) { r = null; }
                if (r && r.code === 200 && r.content) {
                    try { obj = JSON.parse(r.content); } catch (e) { obj = null; }
                    if (obj && typeof obj === 'object' && !Array.isArray(obj)) {
                        GZ.hostIdx = GZ_HOSTS.indexOf(host);
                        code = parseInt(obj.code) || 0;
                        break;
                    }
                }
                GZ.badHosts[host] = Date.now() + 120000;
                obj = null;
            }
            if (code === null) { last = { code: null, obj: null }; continue; }
            if (code === 200) { GZ.profileIdx = profiles[pi]; return { code: 200, obj: obj }; }
            last = { code: code, obj: obj };
            if (code === 401 || code === 403) continue;
            return last;
        }
        return last;
    })();
}
function gzUnwrap(outer) {
    if (!outer || typeof outer !== 'object') return null;
    var data = outer.data;
    if (!data || typeof data !== 'object') return null;
    if (!data.response_key) return data;
    try {
        var info = JSON.parse(gzBytesToUtf8(gzRsaDecryptB64(data.keys || '')));
        var plain = gzAesDecryptHex(data.response_key, String(info.key || ''), String(info.iv || ''));
        return JSON.parse(plain);
    } catch (e) { return null; }
}
function gzApplyAuth(data) {
    if (data && typeof data === 'object' && data.token) {
        GZ.token = String(data.token);
        if (data.app_user_id) GZ.tokenId = String(data.app_user_id);
        GZ.tokenTime = Date.now();
        return true;
    }
    return false;
}
function gzEnsureAuth(force) {
    var nowMs = Date.now();
    if (!force && GZ.token && nowMs - GZ.tokenTime < GZ_TOKEN_TTL_MS) return Promise.resolve(true);
    if (!force && GZ.authBlockUntil > nowMs) return Promise.resolve(false);
    if (GZ.authBusy) return Promise.resolve(!!GZ.token);
    GZ.authBusy = true;
    function trySchemes(schemes, idx) {
        if (idx >= schemes.length) return Promise.resolve(false);
        var nk = schemes[idx][0], ok = schemes[idx][1], tag = schemes[idx][2];
        return gzEnvelope('/App/Authentication/Device/signIn', { new_key: nk, old_key: ok }, true)
            .then(function (res) {
                if (res.code === 200 && gzApplyAuth(gzUnwrap(res.obj))) {
                    GZ.scheme = tag;
                    return true;
                }
                if (res.code === 403) {
                    return gzEnvelope('/App/Authentication/Device/signUp', { new_key: nk, old_key: ok, recommend_id: '' }, true)
                        .then(function (res2) {
                            if (res2.code === 200 && gzApplyAuth(gzUnwrap(res2.obj))) {
                                GZ.scheme = tag;
                                return true;
                            }
                            return trySchemes(schemes, idx + 1);
                        });
                }
                return trySchemes(schemes, idx + 1);
            });
    }
    var p;
    if (GZ.token) {
        p = gzEnvelope('/App/Authentication/Authenticator/refresh', {}, false).then(function (res) {
            GZ.token = '';
            if (res.code === 200 && gzApplyAuth(gzUnwrap(res.obj))) return true;
            return trySchemes(gzSchemes(), 0);
        }, function () { GZ.token = ''; return trySchemes(gzSchemes(), 0); });
    } else {
        p = trySchemes(gzSchemes(), 0);
    }
    return p.then(function (ok) {
        GZ.authBusy = false;
        if (!ok && !GZ.token) GZ.authBlockUntil = Date.now() + 60000;
        return !!GZ.token;
    }, function () { GZ.authBusy = false; return !!GZ.token; });
}
function gzApi(path, params, ttl) {
    return gzEnsureAuth(false).then(function (ok) {
        if (!ok && !GZ.token) return null;
        var cacheKey = ttl ? (path + '|' + JSON.stringify(params)) : null;
        if (cacheKey) {
            var hit = GZ.cache[cacheKey];
            if (hit && Date.now() - hit[1] < ttl * 1000) return hit[0];
        }
        function attempt(n) {
            return gzEnvelope(path, params, true).then(function (res) {
                if (res.code === 200) {
                    var data = gzUnwrap(res.obj);
                    if (ttl && data !== null && data !== undefined) GZ.cache[cacheKey] = [data, Date.now()];
                    return data;
                }
                if ((res.code === 401 || res.code === 403) && n === 0) {
                    GZ.token = '';
                    return gzEnsureAuth(true).then(function () { return attempt(1); });
                }
                return null;
            });
        }
        return attempt(0);
    });
}

// ---------------- 列表项 ----------------
function gzPick(d, keys) {
    for (var i = 0; i < keys.length; i++) {
        var v = d[keys[i]];
        if (v != null && String(v).trim() !== '') return String(v).trim();
    }
    return '';
}
function gzNormPic(url) {
    if (!url) return '';
    var u = String(url).trim().replace(/\\\//g, '/').replace(/\\/g, '');
    for (var i = 0; i < 4; i++) {
        var n = u.replace(/&amp;/g, '&').replace(/&quot;/g, '"').replace(/&lt;/g, '<').replace(/&gt;/g, '>');
        if (n === u) break;
        u = n;
    }
    if (u.indexOf('#') >= 0) u = u.split('#')[0].trim();
    if (u.indexOf('//') === 0) u = 'https:' + u;
    if (u.indexOf('http') !== 0) return u;
    var tail = u.split('://')[1];
    if (tail.indexOf('/') < 0 || !tail.split('/').slice(1).join('/').replace(/^\/+|\/+$/g, '')) return '';
    var low = u.toLowerCase();
    if (low.indexOf('wsrv.nl/?') >= 0 || low.indexOf('weserv.nl/?') >= 0 || low.indexOf('x-oss-process=') >= 0) return u;
    // 图源主机（images.67c6c7a.com 等）国内多数网络 TLS 握手失败/超时，全部经 wsrv.nl 转发出图
    return 'https://wsrv.nl/?url=' + encodeURIComponent(u.replace(/^https?:\/\//, '')) + '&output=jpg';
}
function gzImg(pic) {
    var p = String(pic || '').trim();
    if (!p) return '';
    if (p.indexOf('//') === 0) p = 'https:' + p;
    else if (p.indexOf('/') === 0) p = GZ_HOSTS[0] + p;
    else if (p.toLowerCase().indexOf('http') !== 0) p = GZ_HOSTS[0] + '/' + p.replace(/^\/+/, '');
    return gzNormPic(p);
}
function gzIterItems(obj) {
    var found = [];
    function walk(o) {
        if (o && typeof o === 'object' && !Array.isArray(o)) {
            var ks = Object.keys(o);
            for (var i = 0; i < ks.length; i++) walk(o[ks[i]]);
        } else if (Array.isArray(o)) {
            if (o.length && typeof o[0] === 'object' && o[0] && !Array.isArray(o[0])) {
                var first = o[0];
                var hasId = ['vod_id', 'c_id', 'id', 'vid'].some(function (k) { return first[k]; });
                var hasName = ['vod_name', 'c_name', 'name', 'title'].some(function (k) { return first[k]; });
                if (hasId && hasName) { found.push(o); return; }
            }
            for (var j = 0; j < o.length; j++) walk(o[j]);
        }
    }
    walk(obj);
    return found;
}
function gzVodItem(it) {
    if (!it || typeof it !== 'object') return null;
    var vid = gzPick(it, ['vod_id', 'c_id', 'id', 'vid']);
    var name = gzSanitize(gzPick(it, ['vod_name', 'c_name', 'name', 'title', 'vod_title']));
    if (!vid || !name) return null;
    if (GZ_ADULT_RE.test(String(it.tags || ''))) return null;
    var continu = parseInt(it.vod_continu) || 0;
    var dType = gzClean(it.d_type);
    if (GZ_EPISODE_TYPES.indexOf(dType) < 0 && continu === 0) continu = 1;
    var pic = gzPick(it, ['vod_pic', 'c_pic', 'pic', 'vod_pic_thumb', 'img', 'cover', 'vod_pic_slide']);
    return {
        vod_id: vid + '/' + continu, vod_name: name, vod_pic: gzImg(pic),
        vod_remarks: gzFmtRemarks(it.vod_continu),
    };
}
function gzVodList(obj) {
    var out = [], seen = {};
    var arrs = gzIterItems(obj);
    for (var a = 0; a < arrs.length; a++) {
        var arr = arrs[a];
        for (var i = 0; i < arr.length; i++) {
            var item = gzVodItem(arr[i]);
            if (!item) continue;
            var key = item.vod_id || item.vod_name;
            if (seen[key]) continue;
            seen[key] = 1;
            out.push(item);
        }
    }
    return out;
}

// ---------------- 导航/筛选 ----------------
function gzLocalHome() {
    var classes = GZ_CATEGORIES.map(function (c) { return { type_id: c[0], type_name: c[1] }; });
    var y = new Date().getFullYear();
    var years = [];
    for (var v = y; v > y - 10; v--) years.push([String(v), String(v)]);
    var filters = {};
    GZ_CATEGORIES.forEach(function (c) {
        var tid = c[0], fl = [];
        if (GZ_SUBS[tid]) {
            fl.push({ key: 'sub', name: '类型', value: GZ_SUBS[tid].map(function (s) { return { n: s[1], v: s[0] }; }) });
        }
        fl.push({ key: 'area', name: '地区', value: GZ_AREAS.map(function (s) { return { n: s[1], v: s[0] }; }) });
        fl.push({ key: 'year', name: '年份', value: [{ n: '全部', v: '0' }].concat(years.map(function (s) { return { n: s[1], v: s[0] }; })) });
        fl.push({ key: 'sort', name: '排序', value: GZ_SORTS.map(function (s) { return { n: s[1], v: s[0] }; }) });
        filters[tid] = fl;
    });
    return { class: classes, filters: filters };
}
function gzFlattenNav(o, out) {
    if (o && typeof o === 'object' && !Array.isArray(o)) {
        var ks = Object.keys(o);
        for (var i = 0; i < ks.length; i++) gzFlattenNav(o[ks[i]], out);
    } else if (Array.isArray(o)) {
        for (var j = 0; j < o.length; j++) {
            var v = o[j];
            if (v && typeof v === 'object' && !Array.isArray(v)) out.push(v);
            else gzFlattenNav(v, out);
        }
    }
}
function gzParseNav(obj) {
    var classes = [], filters = {}, flat = [];
    gzFlattenNav(obj, flat);
    for (var i = 0; i < flat.length; i++) {
        var it = flat[i];
        var tid = it.type_id || it.tid || it.nav_id;
        var tname = it.type_name || it.nav_name || it.name;
        if (tid == null || !tname || !/^\d+$/.test(String(tid))) continue;
        var cid = String(tid);
        var groups = it.filter || it.filters || it.extend || [];
        var items = [];
        if (Array.isArray(groups)) {
            for (var g = 0; g < groups.length; g++) {
                var grp = groups[g];
                if (!grp || typeof grp !== 'object') continue;
                var key = grp.key || grp.k;
                var vals = grp.value || grp.values || grp.list;
                if (!key || !Array.isArray(vals)) continue;
                var arr = [];
                for (var v2 = 0; v2 < vals.length; v2++) {
                    var vv = vals[v2];
                    if (!vv || typeof vv !== 'object') continue;
                    var n = vv.n || vv.name || vv.show_name;
                    var val = vv.v != null ? vv.v : vv.value;
                    if (n == null || val == null) continue;
                    arr.push({ n: String(n), v: String(val) });
                }
                if (arr.length) items.push({ key: String(key), name: String(grp.name || key), value: arr });
            }
        }
        if (items.length) filters[cid] = items;
        classes.push({ type_id: cid, type_name: String(tname) });
    }
    var seen = {}, uniq = [];
    for (var c = 0; c < classes.length; c++) {
        if (seen[classes[c].type_id]) continue;
        seen[classes[c].type_id] = 1;
        uniq.push(classes[c]);
    }
    return [uniq, filters];
}
function gzLoadNav() {
    if (GZ.navCache !== null) return Promise.resolve(GZ.navCache);
    function tryPath(paths, idx) {
        if (idx >= paths.length) { GZ.navCache = false; return Promise.resolve(false); }
        return gzApi(paths[idx], {}, 600).then(function (obj) {
            if (!obj) return tryPath(paths, idx + 1);
            var nav = gzParseNav(obj);
            if (nav[0].length >= 2) { GZ.navCache = nav; return nav; }
            return tryPath(paths, idx + 1);
        }, function () { return tryPath(paths, idx + 1); });
    }
    return tryPath(['/App/Resource/Config/getVodNav', '/App/Resource/Config/getNav'], 0);
}

// ---------------- 线路/剧集 ----------------
function gzParseGroups(obj) {
    var groups = [];
    function candsOf(play) {
        var items = [];
        if (play && typeof play === 'object' && !Array.isArray(play)) {
            var ks = Object.keys(play);
            for (var i = 0; i < ks.length; i++) {
                var k = ks[i], v = play[k], p = '';
                if (v && typeof v === 'object') p = String(v.param || v.url || '');
                else if (typeof v === 'string') p = v;
                p = gzSanitize(p);
                if (p) items.push([String(k), gzQnum(k), p]);
            }
        } else if (typeof play === 'string') {
            var p2 = gzSanitize(play);
            if (p2) items.push(['', 0, p2]);
        }
        return items;
    }
    function walk(o, ctx) {
        if (o && typeof o === 'object' && !Array.isArray(o)) {
            var play = o.play;
            if (play) {
                var title = o.title || o.name || o.episode || o.vod_name || '';
                var cands = candsOf(play);
                for (var i = 0; i < cands.length; i++) {
                    groups.push({
                        name: cands[i][0] || ctx.name || '', cid: ctx.cid,
                        eps: [{ name: String(title), cands: [[cands[i][1], cands[i][2]]] }],
                    });
                }
                return;
            }
            var nctx = { name: ctx.name, cid: ctx.cid };
            var nameKeys = ['name', 'cloud_name', 'vurl_cloud_name', 'vurl_name', 'source_name', 'title'];
            for (var n = 0; n < nameKeys.length; n++) {
                if (typeof o[nameKeys[n]] === 'string' && o[nameKeys[n]]) { nctx.name = o[nameKeys[n]]; break; }
            }
            if (o.vurl_cloud_id != null) nctx.cid = o.vurl_cloud_id;
            var ks = Object.keys(o);
            for (var k2 = 0; k2 < ks.length; k2++) walk(o[ks[k2]], nctx);
        } else if (Array.isArray(o)) {
            for (var j = 0; j < o.length; j++) walk(o[j], ctx);
        }
    }
    walk(obj, {});
    var merged = {}, order = [];
    for (var g = 0; g < groups.length; g++) {
        var grp = groups[g];
        var key = (grp.cid == null ? '' : grp.cid) + '|' + (grp.name || '');
        if (!merged[key]) { merged[key] = { name: grp.name || '', cid: grp.cid, eps: [] }; order.push(key); }
        merged[key].eps = merged[key].eps.concat(grp.eps);
    }
    return order.map(function (k) { return merged[k]; });
}
function gzLines(vid) {
    if (GZ.linesCache[vid]) return Promise.resolve(GZ.linesCache[vid]);
    var sigSeen = {}, out = [];
    function dedup(groups) {
        var res = [];
        for (var i = 0; i < groups.length; i++) {
            var eps = groups[i].eps || [];
            if (!eps.length) continue;
            var parts = [];
            for (var e = 0; e < eps.length; e++) {
                var cands = eps[e].cands || [];
                for (var c = 0; c < cands.length; c++) parts.push(cands[c][0] + ':' + cands[c][1]);
            }
            var sig = md5X(parts.join('#'));
            if (sigSeen[sig]) continue;
            sigSeen[sig] = 1;
            res.push(groups[i]);
        }
        return res;
    }
    return gzApi('/App/Resource/Vod/vurlDetail', {
        vod_id: vid, token_id: GZ.tokenId, token: GZ.token,
        mobile_time: String(Math.floor(Date.now() / 1000)),
    }, 60).then(function (obj) {
        var groups = obj ? dedup(gzParseGroups(obj)) : [];
        if (groups.length) return groups;
        var cids = ['2', '1', '3', '4'];
        var idx = 0;
        function tryCid() {
            if (idx >= cids.length) return Promise.resolve([]);
            var cid = cids[idx];
            return gzApi('/App/Resource/Vurl/show', { vurl_cloud_id: cid, vod_d_id: vid }, 60)
                .then(function (obj2) {
                    var g = obj2 ? gzParseGroups(obj2) : [];
                    for (var i = 0; i < g.length; i++) {
                        g[i].cid = cid;
                        if (!g[i].name) g[i].name = '线路' + cid;
                    }
                    if (g.length && cid === '2') return g;   // py: cid==2 有结果即停
                    idx++;
                    return tryCid().then(function (rest) {
                        return g.concat(rest);
                    });
                });
        }
        return tryCid().then(function (more) {
            var all = dedup(groups.concat(more));
            for (var i = 0; i < all.length; i++) {
                if (!all[i].name) all[i].name = '瓜子影视' + (i + 1);
            }
            GZ.linesCache[vid] = all;
            return all;
        });
    });
}

// ---------------- 鉴权元信息 ----------------
function gzEnsureMeta() {
    if (GZ.metaLoaded) return Promise.resolve();
    GZ.metaLoaded = true;
    return gzApi('/App/UserInfo/getUserInfo', {}, 600).then(function (info) {
        var ref = gzClean((info || {}).playRef);
        if (ref.indexOf('http') === 0) GZ.playRef = ref;
    }, function () { });
}

// ---------------- 壳接口 ----------------
function gzHomeRecommend() {
    return gzEnsureMeta().then(function () {
        return gzApi('/App/IndexList/indexList', {
            area: '0', year: '0', pageSize: '30', sort: 'd_hits', page: '1', tid: '1',
        }, 300);
    }).then(function (data) {
        var items = gzVodList(data).slice(0, 12);
        if (items.length) return items;
        return gzApi('/App/IndexList/choiceList', { pid: '1' }, 300).then(function (d2) {
            return gzVodList(d2).slice(0, 12);
        }, function () { return []; });
    }, function () { return []; });
}
function gzHome() {
    var base = gzLocalHome();
    return gzLoadNav().then(function (nav) {
        if (nav && nav[1]) {
            for (var tid in nav[1]) {
                if (nav[1][tid] && nav[1][tid].length) base.filters[tid] = nav[1][tid];
            }
        }
        return gzHomeRecommend().then(function (items) {
            base.list = items;
            return JSON.stringify(base);
        }, function () { base.list = []; return JSON.stringify(base); });
    }, function () {
        return gzHomeRecommend().then(function (items) {
            base.list = items;
            return JSON.stringify(base);
        }, function () { base.list = []; return JSON.stringify(base); });
    });
}
function gzHomeVod() {
    return gzHomeRecommend().then(function (items) {
        return JSON.stringify({ list: items });
    }, function () { return JSON.stringify({ list: [] }); });
}
function gzCatParams(tid, page, extend) {
    extend = extend || {};
    return {
        area: gzClean(extend.area) || '0',
        year: gzClean(extend.year) || '0',
        pageSize: '30',
        sort: gzClean(extend.sort) || 'd_id',
        sub: gzClean(extend.sub) || '0',
        page: String(page),
        tid: String(tid),
    };
}
function gzCategory(tid, pg, filter, extend) {
    var page = Math.max(1, parseInt(pg) || 1);
    tid = gzClean(tid) || '1';
    var paths = ['/App/IndexList/indexList'];
    if (tid === '64') paths = ['/App/Resource/ShortDramaChannel/showList', '/App/Resource/Vod/microVodList'].concat(paths);
    var idx = 0;
    function tryPath() {
        if (idx >= paths.length) {
            return Promise.resolve(JSON.stringify({ list: [], page: page, pagecount: page, limit: 30, total: 0 }));
        }
        return gzApi(paths[idx], gzCatParams(tid, page, extend), 300).then(function (data) {
            var items = data ? gzVodList(data) : [];
            if (!items.length) { idx++; return tryPath(); }
            var total = 0;
            if (data && typeof data === 'object') total = parseInt(data.total) || 0;
            var pagecount = total ? Math.max(page, Math.ceil(total / 30)) : 9999;
            return JSON.stringify({ list: items, page: page, pagecount: pagecount, limit: 30, total: total || 999999 });
        }, function () { idx++; return tryPath(); });
    }
    return Promise.resolve().then(tryPath);
}
// detail 参数双形态兼容（sim 传字符串 ids，ids[0] 会取单字符）
function gzDetail(ids) {
    var sid = String(Array.isArray(ids) ? ids[0] : ids || '').trim();
    var vid = sid.split('/')[0];
    if (!vid) return Promise.resolve(JSON.stringify({ list: [] }));
    return gzEnsureAuth(false).then(function () {
        var pInfo = gzApi('/App/IndexPlay/playInfo', {
            token_id: GZ.tokenId, vod_id: vid,
            mobile_time: String(Math.floor(Date.now() / 1000)), token: GZ.token,
        }, 120);
        return Promise.all([pInfo, gzLines(vid)]);
    }).then(function (rs) {
        var info = rs[0] || {};
        var lines = rs[1] || [];
        var vi = (info && typeof info === 'object') ? info.vodInfo : null;
        if (!vi || typeof vi !== 'object' || !Object.keys(vi).length) {
            return JSON.stringify({ list: [] });
        }
        var playFrom = [], playUrl = [];
        var grm = '瓜子影视';
        for (var i = 0; i < lines.length; i++) {
            var ln = lines[i], eps = ln.eps || [];
            var epsArr = [];
            for (var e = 0; e < eps.length; e++) {
                var name = gzSanitize(eps[e].name) || ('第' + (e + 1) + '集');
                var cands = [];
                var cc = eps[e].cands || [];
                var best = cc.length ? cc[0][0] : 0;
                for (var c = 0; c < cc.length; c++) {
                    var q = cc[c][0], p = cc[c][1];
                    if (q >= 240 && p.indexOf('||') < 0) p = p + '||' + String(q);
                    cands.push([q, p]);
                }
                var payload = JSON.stringify({ v: 2, vid: vid, q: best, n: name, i: e, c: cands });
                var b64 = gzBytesToB64(gzUtf8ToBytes(payload));
                epsArr.push(name + '$' + b64);
            }
            if (epsArr.length) {
                var lineName = gzSanitize(ln.name);
                playFrom.push(lineName ? (grm + '-' + lineName) : grm);
                playUrl.push(epsArr.join('#'));
            }
        }
        var item = {
            vod_id: vid,
            vod_name: gzSanitize(vi.vod_name),
            vod_pic: gzImg(vi.vod_pic),
            vod_year: gzClean(vi.vod_year || vi.vod_addtime),
            vod_area: gzClean(vi.vod_area),
            vod_actor: gzClean(vi.vod_actor),
            vod_director: gzClean(vi.vod_director),
            vod_remarks: gzClean(vi.new_continue),
            vod_content: gzClean(vi.vod_use_content || vi.vod_content),
            vod_play_from: playFrom.join('$$$'),
            vod_play_url: playUrl.join('$$$'),
        };
        if (!playUrl.length) item.vod_remarks = item.vod_remarks || '暂无片源';
        return JSON.stringify({ list: [item] });
    }, function () { return JSON.stringify({ list: [] }); });
}
function gzSearch(wd, quick, pg) {
    var page = Math.max(1, parseInt(pg) || 1);
    var key = gzClean(wd);
    if (!key) return Promise.resolve(JSON.stringify({ list: [], page: page, pagecount: 1 }));
    return gzApi('/App/Index/findMoreVod', { keywords: key, order_val: '1', page: String(page) })
        .then(function (data) {
            return JSON.stringify({ list: gzVodList(data), page: page, pagecount: 9999, limit: 30 });
        }, function () { return JSON.stringify({ list: [], page: page, pagecount: 9999, limit: 30 }); });
}

// ---------------- 播放 ----------------
function gzIsDecoy(url) {
    try {
        var m = /^https?:\/\/([^\/?#]+)/i.exec(String(url || ''));
        var host = m ? m[1].toLowerCase() : '';
        if (!host) return false;
        for (var i = 0; i < GZ_DECOY_HOSTS.length; i++) {
            if (host.indexOf(GZ_DECOY_HOSTS[i]) >= 0) return true;
        }
    } catch (e) { }
    return false;
}
function gzResolve(param, flag) {
    var raw = gzClean(param);
    if (!raw) return Promise.resolve('');
    if (raw.indexOf('http') === 0) return Promise.resolve(raw);
    var resolution = '';
    if (raw.indexOf('||') >= 0) {
        var parts = raw.split('||');
        raw = parts[0];
        resolution = parts.slice(1).join('||').split('@')[0];
    }
    var params = {};
    raw.split('&').forEach(function (seg) {
        if (seg.indexOf('=') >= 0) {
            var kv = seg.split('=');
            var k = kv[0] === 'vod_d_id' ? 'vod_id' : kv[0];
            try { params[k] = decodeURIComponent(kv.slice(1).join('=')); } catch (e) { params[k] = kv.slice(1).join('='); }
        }
    });
    if (!Object.keys(params).length) return Promise.resolve('');
    if (!('domain_type' in params)) params.domain_type = '8';
    if (!('type' in params)) params.type = 'play';
    if (resolution) params.resolution = resolution;
    else if (flag) {
        var fl = gzClean(flag);
        var m = /-(\d{3,4})$/.exec(fl);
        params.resolution = m ? m[1] : fl;
    }
    var ck = raw + '|' + (params.resolution || '');
    var hit = GZ.resolveCache[ck];
    if (hit && hit[1] > Date.now()) return Promise.resolve(hit[0]);
    function callShowOne() {
        return gzApi('/App/Resource/VurlDetail/showOne', params, 0).then(function (data) {
            if (!data || typeof data !== 'object') return '';
            return gzClean(data.url || data.play_url);
        }, function () { return ''; });
    }
    return callShowOne().then(function (url) {
        if (url && gzIsDecoy(url) && Date.now() - GZ.renewAt > 60000) {
            // 凭证失效：站点静默回样片（wanglaoshi*），清 token 重登再取一次
            GZ.renewAt = Date.now();
            GZ.token = ''; GZ.tokenId = ''; GZ.tokenTime = 0; GZ.scheme = '';
            GZ.authBlockUntil = 0; GZ.cache = {}; GZ.authBusy = false;
            return gzEnsureAuth(true).then(function () { return callShowOne(); }, function () { return url; });
        }
        return url;
    }).then(function (url) {
        if (url && ck) {
            var n = Object.keys(GZ.resolveCache).length;
            if (n > 120) GZ.resolveCache = {};
            GZ.resolveCache[ck] = [url, Date.now() + 180000];
        }
        return url;
    });
}
function gzParsePid(pid) {
    var raw = gzClean(pid);
    var payload = null, cands = [];
    var texts = [raw];
    if (raw.indexOf('{') !== 0) {
        try {
            var decoded = gzBytesToUtf8(gzB64ToBytes(raw));
            if (decoded.replace(/^\s+/, '').indexOf('{') === 0) texts.unshift(decoded);
        } catch (e) { }
    }
    for (var t = 0; t < texts.length; t++) {
        if (texts[t].replace(/^\s+/, '').indexOf('{') !== 0) continue;
        try {
            var obj = JSON.parse(texts[t]);
            if (obj && typeof obj === 'object' && obj.c) {
                payload = obj;
                var cc = obj.c || [];
                for (var i = 0; i < cc.length; i++) {
                    var q = parseInt(cc[i][0]) || 0;
                    var p = String(cc[i][1]);
                    if (p) cands.push([q, p]);
                }
                break;
            }
        } catch (e) { }
    }
    if (!cands.length) cands = [[0, raw]];
    cands.sort(function (a, b) { return b[0] - a[0]; });
    return [payload, cands.filter(function (c) { return c[1]; })];
}
function gzSwitchLine(payload, flag) {
    var vid = payload.vid;
    if (!vid) return Promise.resolve('');
    var name = gzSanitize(payload.n);
    var idx = payload.i;
    var fl = gzSanitize(flag);
    var pref = '瓜子影视-';
    if (pref && fl.indexOf(pref) === 0) fl = fl.slice(pref.length);
    return gzLines(String(vid)).then(function (lines) {
        var chain = Promise.resolve('');
        lines.forEach(function (ln) {
            if (gzSanitize(ln.name) === fl) return;
            var ep = null;
            var eps = ln.eps || [];
            if (name) {
                for (var e = 0; e < eps.length; e++) {
                    if (gzSanitize(eps[e].name) === name) { ep = eps[e]; break; }
                }
            }
            if (ep === null && typeof idx === 'number' && idx >= 0 && idx < eps.length) ep = eps[idx];
            if (!ep) return;
            var cands = (ep.cands || []).slice(0, 4);
            chain = chain.then(function (prev) {
                if (prev) return prev;
                var ci = 0;
                function tryCand() {
                    if (ci >= cands.length) return Promise.resolve('');
                    var c = cands[ci];
                    ci++;
                    return gzResolve(c[1], flag).then(function (u) {
                        if (u) return u;
                        return tryCand();
                    });
                }
                return tryCand();
            });
        });
        return chain;
    }, function () { return ''; });
}
function gzPlay(flag, id, vipFlags) {
    var pid = String(id || '');
    if (pid.indexOf('$') >= 0) {
        var idx$ = pid.lastIndexOf('$');
        var head = pid.slice(0, idx$), tail = pid.slice(idx$ + 1);
        if (head && head.length <= 40 && !/[:\/?&=]/.test(head)) pid = tail;
    }
    pid = gzClean(pid);
    var header = { 'User-Agent': GZ_PLAY_UA, 'Referer': GZ.playRef || GZ_PLAY_REFERER };
    var fail = JSON.stringify({ parse: 0, url: '', header: header });
    if (!pid) return Promise.resolve(fail);
    var pr = gzParsePid(pid);
    var payload = pr[0], cands = pr[1];
    var ci = 0;
    function tryCands() {
        if (ci >= cands.length) return Promise.resolve('');
        var c = cands[ci];
        ci++;
        return gzResolve(c[1], flag).then(function (u) {
            if (u && !gzIsDecoy(u)) return u;
            return tryCands();
        });
    }
    return tryCands().then(function (url) {
        if (url) return url;
        if (payload) return gzSwitchLine(payload, flag);
        return '';
    }).then(function (url) {
        if (!url && cands.length) {
            return gzResolve(cands[0][1], flag);   // 全失败时交首选直链让播放器自试
        }
        return url;
    }).then(function (url) {
        if (!url) return fail;
        return JSON.stringify({ parse: 0, url: url, header: header, adblock: 0 });
    }, function () { return fail; });
}

__ESM_SPIDER__ = {
    init: function () { return ''; },
    home: gzHome,
    homeVod: gzHomeVod,
    category: gzCategory,
    detail: gzDetail,
    search: gzSearch,
    play: gzPlay,
};

export function __jsEvalReturn() {
    return __ESM_SPIDER__;
}
