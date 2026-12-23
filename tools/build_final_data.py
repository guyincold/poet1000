# -*- coding: utf-8 -*-
"""
Build final verified 1000-poem dataset (v2) from live-fetched guwendao detail pages.
- 全球名句序列与锚点句库按正文内容 + 作者/题署一致性全量匹配（不依赖旧 URL hash 映射）
- 严格只收诗与词（诗经、楚辞、乐府、古体近体诗、词、近现代旧体诗词）；骈散赋曲铭联蒙学一律剔除
- 组诗合集页不入榜（仅单首页面；单首·其X页为正常单首）
- 每个版本页至多产出一个版本；同篇异版合并并合并标签，题名/正文取规范版本
"""
import json, re, os, sys, math, time, pathlib, collections
from collections import deque

sys.path.insert(0, str(pathlib.Path(__file__).parent))
from anchor_lines import ANCHORS
from poem_utils import align_quote_to_text, clean_line_text, norm_loose, text_norm_loose, line_match_quality, PUNC_RE
from genre_filter import is_prose_or_non_poetry, load_filter_meta, PROSE_TITLES, NON_POETRY_EXACT_EXTRA, QU_PAI_CORE

WORK = pathlib.Path(os.environ.get('POET_WORK_DIR', 'data_work'))
DATA_DIR = pathlib.Path('data')
DATA_DIR.mkdir(exist_ok=True)
TEMP = pathlib.Path(os.environ['TEMP'])
t0 = time.time()

meta = load_filter_meta()
CIPAI = meta['cipai_set']

live_details = json.loads((WORK / 'live_details.json').read_text(encoding='utf-8'))
target_cq = json.loads((WORK / 'target_candidate_quotes.json').read_text(encoding='utf-8'))
anchor_priors_raw = json.loads((WORK / 'anchor_priors.json').read_text(encoding='utf-8'))
# Recompute anchor priors cleanly for current ANCHORS length (order & bands stable)
band_members = collections.defaultdict(list)
for i, a in enumerate(ANCHORS):
    if a[3] in (0, 1, 2, 3, 4):
        band_members[a[3]].append(i)
def _G_rank(r):
    return 1120.0 / (1.0 + ((float(r) / 28.0) ** 0.62))

# 与全局 sentence 名次曲线 G(r) 同一坐标系：r_eq 表示该锚点句等效的全网名句榜名次
REQ_RANGE = {
    0: (1.0, 22.0),       # 顶级国民名句（另加少量共识先验 +25，集中前茅）
    1: (28.0, 230.0),     # 高度传唱名句
    2: (115.0, 650.0),    # 脍炙人口名句
    3: (330.0, 1550.0),   # 广为传诵名句
    4: (1400.0, 4200.0),  # 补充名句（低位校准，不抢高热度句子位置）
}
anchor_A_map = {}
for b, members in band_members.items():
    rlo, rhi = REQ_RANGE[b]
    n = len(members)
    for j, ai in enumerate(members):
        req = rlo if n == 1 else rlo + (rhi - rlo) * (j / (n - 1))
        a_val = _G_rank(req)
        if b == 0:
            a_val += 25.0
        anchor_A_map[ai] = a_val

print('loaded live details:', len(live_details), 'anchors count:', len(ANCHORS))

# School / anthology memberships
school_x_map = json.loads((TEMP / 'poet_cache/xiaoxue.aspx.json').read_text(encoding='utf-8'))
school_c_map = json.loads((TEMP / 'poet_cache/chuzhong.aspx.json').read_text(encoding='utf-8'))
school_g_map = json.loads((TEMP / 'poet_cache/gaozhong.aspx.json').read_text(encoding='utf-8'))
SCHOOL_BAD = set(meta['blacklist_hashes'])
SX = set(school_x_map) - SCHOOL_BAD
SC = set(school_c_map) - SCHOOL_BAD
SG = set(school_g_map) - SCHOOL_BAD

gushi = json.loads((TEMP / 'poet_cache/gushi_pages.json').read_text(encoding='utf-8'))
tag_pages = json.loads((TEMP / 'poet_cache/tag_pages_compact.json').read_text(encoding='utf-8'))
HASH_PATHS = collections.defaultdict(set)
for path, d in gushi.items():
    for h in d['hashes']:
        HASH_PATHS[h].add(path)
for t, arr in tag_pages.items():
    for h in arr:
        HASH_PATHS[h].add('tag:' + t)

# Global sentence data
sraw = (TEMP / 'chinese-gushiwen/sentence/sentence1-10000.json').read_text(encoding='utf-8').strip()
SENTS = [json.loads(l) for l in sraw.splitlines() if l.strip()]
sent_loose_map = collections.defaultdict(list)
SENT_INFO = {}
NON_POETRY_FROM_RE = re.compile(r'《(论语|孟子|庄子|荀子|老子|道德经|墨子|韩非子|管子|吕氏春秋|淮南子|史记|汉书|后汉书|三国志|资治通鉴|战国策|左传|国语|周易|易传|尚书|礼记|六韬|孙子|孙膑|菜根谭|围炉夜话|小窗幽记|格言联璧|增广贤文|幼学琼林|三字经|弟子规|千字文|百家姓|牡丹亭|西厢记|琵琶记|长生殿|桃花扇|聊斋志异|阅微草堂|随园诗话|人间词话|文心雕龙|六一诗话|沧浪诗话|世说新语|搜神记|红楼梦·第|水浒传·第|三国演义·第|西游记·第)')

def is_prose_source_from(full_from, ti):
    if NON_POETRY_FROM_RE.search(full_from):
        return True
    if not ti:
        return False
    for part in re.split(r'[/／]', ti):
        p = part.strip()
        pc = re.sub(r'[（(].*?[)）]$', '', p).strip()
        if p in PROSE_TITLES or p in NON_POETRY_EXACT_EXTRA or pc in PROSE_TITLES:
            return True
        if re.search(r'赋(·?并序)?$', pc) or pc.endswith('铭') or re.search(r'(?<!并)序$', pc) or re.search(r'(兮辞|去兮辞)', pc):
            return True
        head = re.split(r'[·・\s(（]', p)[0].strip()
        if head in QU_PAI_CORE and head in ('天净沙', '山坡羊', '折桂令', '蟾宫曲', '水仙子', '大德歌', '四块玉', '普天乐', '塞鸿秋', '殿前欢', '喜春来', '阳春曲', '凭阑人', '清江引'):
            return True
    return False

for i, s in enumerate(SENTS):
    r1 = i + 1
    m = re.match(r'^([^《]*)《(.+?)》', s['from'])
    au = (m.group(1).strip() if m else '') or '佚名'
    ti = (m.group(2).strip() if m else s['from'])
    SENT_INFO[r1] = (s['name'], au, ti, s['from'], is_prose_source_from(s['from'], ti))
    if not SENT_INFO[r1][4]:
        sent_loose_map[norm_loose(s['name'])].append(r1)

# Build global line candidate pool for Aho-Corasick + author fuzzy lookup
# item tuple: (kind, au, ti, orig_q, s_rank, A)
GLOBAL_ITEMS = []
norm_to_items = collections.defaultdict(list)
by_author_items = collections.defaultdict(list)

def norm_author_simple(a):
    a = (a or '').strip()
    if a.startswith('诗经') or a in ('汉乐府', '乐府'):
        return '佚名'
    a = re.sub(r'\(存疑\)$', '', a)
    return {'无名氏': '佚名', '未知': '佚名', '不详': '佚名'}.get(a, a)

def author_sim(a1, a2):
    a1 = norm_author_simple(a1)
    a2 = norm_author_simple(a2)
    if not a1 or not a2:
        return False
    if a1 == a2:
        return True
    if len(a1) >= 2 and len(a2) >= 2 and (a1 in a2 or a2 in a1):
        return True
    return False

def add_global_item(kind, au, ti, q, s_rank, A):
    qn = norm_loose(q)
    if len(qn) < 4:
        return
    idx = len(GLOBAL_ITEMS)
    GLOBAL_ITEMS.append((kind, au, ti, q, s_rank, A, qn))
    norm_to_items[qn].append(idx)
    by_author_items[norm_author_simple(au)].append(idx)

for r1, (q, au, ti, full_from, is_np) in SENT_INFO.items():
    if is_np:
        continue
    add_global_item('sent', au, ti, q, r1, 0.0)

BAD_ANCHOR_TITLES = {'岳阳楼记', '滕王阁序', '赤壁赋', '归去来兮辞', '洛神赋', '对联', '增广贤文', '琵琶记', '诫子书',
                     '天净沙·秋思', '山坡羊', '折桂令', '水仙子', '天净沙', '夜行船', '避暑录话', '增广贤文'}
for ai, (q, au, ti, band) in enumerate(ANCHORS):
    if band not in (0, 1, 2, 3, 4):
        continue
    if ti in BAD_ANCHOR_TITLES or ti in PROSE_TITLES:
        continue
    if is_prose_source_from('', ti) and ti not in ('劝学',):
        # 颜真卿/孟郊 劝学诗 title sometimes 劝学 -> allow via explicit au+poem text verification below (ti 劝学 safe if in poem)
        if ti != '劝学':
            continue
    add_global_item('anchor', au, ti, q, None, anchor_A_map.get(ai, 0.0))

# Pure Python Aho-Corasick over norm_loose patterns
class Aho:
    def __init__(self, patterns):
        self.next = [{}]
        self.fail = [0]
        self.out = [[]]
        for pid, pat in enumerate(patterns):
            node = 0
            for ch in pat:
                nx = self.next[node].get(ch)
                if nx is None:
                    nx = len(self.next)
                    self.next.append({})
                    self.fail.append(0)
                    self.out.append([])
                    self.next[node][ch] = nx
                node = nx
            self.out[node].append(pid)
        q = deque()
        for ch, nx in self.next[0].items():
            self.fail[nx] = 0
            q.append(nx)
        while q:
            r = q.popleft()
            for ch, nx in self.next[r].items():
                q.append(nx)
                f = self.fail[r]
                while f and ch not in self.next[f]:
                    f = self.fail[f]
                self.fail[nx] = self.next[f].get(ch, 0)
                if self.out[self.fail[nx]]:
                    self.out[nx].extend(self.out[self.fail[nx]])
    def find_pids(self, text):
        node = 0
        found = set()
        for ch in text:
            while node and ch not in self.next[node]:
                node = self.fail[node]
            node = self.next[node].get(ch, 0)
            if self.out[node]:
                found.update(self.out[node])
        return found

# Group patterns by norm string -> unique qn list (anchor and sentence share qn to save automaton states)
UNIQUE_QNS = list(norm_to_items.keys())
AHO = Aho(UNIQUE_QNS)
QN_TO_ITEMS = {qn: norm_to_items[qn] for qn in UNIQUE_QNS}
print('built Aho-Corasick: patterns', len(UNIQUE_QNS), 'global items', len(GLOBAL_ITEMS), 'in', round(time.time() - t0, 1), 's')


def lookup_s_rank_for_quote(q, live_au, live_title, live_aliases):
    qn = norm_loose(q)
    if not qn:
        return None
    cands = sent_loose_map.get(qn, [])
    for r in cands:
        _, sau, sti, _, _ = SENT_INFO[r]
        tsim, asim = title_consistency(sau, sti, live_au, live_title, live_aliases)
        if (asim >= 0.85 and tsim >= 0.35) or (tsim >= 0.85 and asim >= 0.55):
            return r
    # Unique prefix variant check within reasonable near quotes
    near = []
    for k in (qn[:8], qn[-8:]):
        if len(k) >= 8:
            # find via Aho for k? Simpler scan sent_loose_map keys sharing first 6 chars using dict lookup on k[:6] -> build map once lazily
            near.extend(_q6_index().get(k[:6], []))
    seen_r = set()
    for r in near:
        if r in seen_r:
            continue
        seen_r.add(r)
        _, sau, sti, _, _ = SENT_INFO[r]
        tsim, asim = title_consistency(sau, sti, live_au, live_title, live_aliases)
        if (asim >= 0.85 and tsim >= 0.4) or (tsim >= 0.85 and asim >= 0.55):
            if line_match_quality(q, norm_loose(SENT_INFO[r][0])) >= 0.96:
                return r
    return None

_Q6_IDX = None
def _q6_index():
    global _Q6_IDX
    if _Q6_IDX is None:
        _Q6_IDX = collections.defaultdict(list)
        for qn in sent_loose_map.keys():
            if len(qn) >= 6:
                _Q6_IDX[qn[:6]].append(sent_loose_map[qn][0])
    return _Q6_IDX


def title_consistency(s_au, s_ti, live_au, live_title, live_aliases):
    lt_all = [live_title] + list(live_aliases or [])
    lt_norms = [norm_loose(x) for x in lt_all if x]
    st_parts = [norm_loose(x) for x in re.split(r'[/／]', s_ti or '') if x]
    tsim = 0.0

    def strip_group(t):
        b = re.sub(r'·?其[' + CN_RE + r']', '', t or '')
        b = re.sub(r'[' + CN_RE + r'](首|题)$', '', b)
        return b

    for sp in st_parts:
        sp_clean = sp.replace('节选', '')
        for lp in lt_norms:
            lp_clean = lp.replace('节选', '')
            if sp_clean and lp_clean and sp_clean == lp_clean:
                tsim = max(tsim, 1.0)
            elif sp_clean and lp_clean and '·' not in sp_clean and '·' in lp_clean and lp_clean.split('·')[0] == sp_clean and sp_clean in CIPAI:
                tsim = max(tsim, 0.86)
            elif sp_clean and lp_clean and '·' not in lp_clean and '·' in sp_clean and sp_clean.split('·')[0] == lp_clean:
                tsim = max(tsim, 0.88)
            elif sp_clean and lp_clean and len(min(sp_clean, lp_clean, key=len)) >= 4 and (sp_clean in lp_clean or lp_clean in sp_clean):
                tsim = max(tsim, 0.86)
            else:
                b1, b2 = strip_group(sp_clean), strip_group(lp_clean)
                if b1 and b2 and len(b1) >= 2 and b1 == b2:
                    tsim = max(tsim, 0.92)

    if not tsim and s_ti and live_title:
        pre_s = norm_loose(s_ti.split('·')[0])
        pre_l = norm_loose(live_title.split('·')[0])
        if pre_s and pre_s == pre_l and len(pre_s) >= 2:
            tsim = 0.84

    au = norm_author_simple(live_au)
    sau = norm_author_simple(s_au)
    if not sau or not au:
        asim = 0.6
    elif au == sau:
        asim = 1.0
    elif author_sim(au, sau):
        asim = 0.9
    elif sau == '佚名' and au != '佚名':
        asim = 0.5
    elif au == '佚名' and sau != '佚名':
        asim = 0.55
    else:
        asim = 0.0
    return tsim, asim

CN_RE = '一二三四五六七八九十百零0-9'

def cn_num(n):
    digits = '零一二三四五六七八九'
    if n <= 10:
        return '十' if n == 10 else digits[n]
    if n < 20:
        return '十' + digits[n - 10]
    if n < 100:
        return digits[n // 10] + '十' + (digits[n % 10] if n % 10 else '')
    if n < 1000:
        s = digits[n // 100] + '百'
        r = n % 100
        if r == 0:
            return s
        if r < 10:
            return s + '零' + digits[r]
        return s + cn_num(r)
    return str(n)

def looks_like_verse_para_simple(pt):
    lines = [l for l in pt.split('\n') if l.strip()]
    if len(lines) < 2:
        return False
    cls = [len(norm_loose(x)) for l in lines for x in re.split(r'[，。！？；、]', l) if norm_loose(x)]
    if not cls:
        return False
    reg = sum(1 for L in cls if 2 <= L <= 11)
    # 排除纯散文段落
    return reg / len(cls) >= 0.75 and (reg / len(cls)) >= 0.75 and not (len(re.findall(r'[也矣耳焉]', pt)) >= 3 and len(lines) <= 2)

def is_group_comp_title(title, tags):
    t = title or ''
    t1 = re.split(r'[/／]', t)[0].strip()
    if t1 in ('九歌', '九章', '九辩', '九叹', '九思'):
        return True
    for part in re.split(r'[/／]', t):
        p = part.strip()
        if not p:
            continue
        # 去掉并序或节选标记后判断是否为 N首/N题 的组诗合集题名
        p_no_tail = re.sub(r'(·?并序|[·・]?(?:并序|小序)|[（(]节选[)）])$', '', p.strip())
        if re.search(r'·?其[' + CN_RE + r']', p_no_tail):
            continue  # 具体其X为单首
        b = re.sub(r'[（(]节选[)）]$', '', p_no_tail)
        if re.search(r'[' + CN_RE + r'](首|题)$', b):
            return True
    if '组诗' in tags and len(re.findall(r'·其[' + CN_RE + r']', t)) == 0 and re.search(r'[' + CN_RE + r']', t):
        return True
    return False

def clean_display_title_and_aliases(raw_title, tags, au_raw):
    rt = (raw_title or '').replace('（', '(').replace('）', ')').replace('　', ' ').strip()
    m = re.match(r'^([^\s·(]{2,6})\s+(.+)$', rt)
    if m and m.group(1) in CIPAI:
        rt = m.group(1) + '·' + m.group(2).strip()
    raw_parts = [x.strip() for x in re.split(r'[/／]', rt) if x.strip()]
    cleaned_parts = [re.sub(r'\(节选\)$', '（节选）', p) for p in raw_parts]
    main = cleaned_parts[0] if cleaned_parts else rt
    aliases = []

    # 诗经篇名（live author 字段为 诗经·国风·秦风，main 已直接是 关雎）
    if ('诗经' in tags or str(au_raw).startswith('诗经')) and '·' in main and (main.startswith('诗经') or main.split('·')[0] in ('国风', '小雅', '大雅', '周南', '秦风', '卫风', '郑风')):
        last = main.split('·')[-1]
        aliases.append(main)
        main = last
    if str(au_raw).startswith('诗经·') and au_raw not in ('诗经',):
        # au_raw = 诗经·国风·周南 -> 全名 国风·周南·关雎
        col = str(au_raw).replace('诗经·', '', 1)
        full_ref = f'{col}·{main}'
        aliases.append(full_ref)
        aliases.append('诗经·' + full_ref)
        aliases.append('诗经·' + main)

    for p in cleaned_parts:
        if p != main and p not in aliases:
            aliases.append(p)
    aliases = [a for a in dict.fromkeys(aliases) if a and a != main]
    return main, aliases[:6]

THEME_MAP = {
    '山水': '山水', '写山': '山水', '写水': '山水', '写景': '写景', '田园': '田园',
    '送别': '送别', '惜别': '送别', '思乡': '思乡', '思念': '相思', '相思': '相思',
    '爱情': '爱情', '闺怨': '闺怨', '悼亡': '悼亡', '月亮': '咏月', '月色': '咏月',
    '梅花': '梅花', '咏物': '咏物', '咏花': '咏花', '写花': '咏花', '边塞': '边塞',
    '战争': '战争', '怀古': '怀古', '咏史': '怀古', '咏史怀古': '怀古', '爱国': '爱国',
    '忧国忧民': '爱国', '励志': '励志', '哲理': '哲理', '读书': '读书', '劝学': '读书',
    '惜时': '惜时', '友情': '友情', '怀人': '怀人', '春天': '春景', '秋天': '秋思', '悲秋': '秋思', '秋思': '秋思',
    '宴饮': '宴饮', '饮酒': '宴饮', '羁旅': '羁旅', '讽喻': '讽喻', '讽刺': '讽喻', '豪放': '豪放', '婉约': '婉约',
    '隐逸': '隐逸', '归隐': '隐逸', '闲适': '闲适', '中秋节': '中秋', '中秋': '中秋', '节日': '节日',
    '春节': '节日', '清明节': '节日', '端午': '节日', '重阳节': '节日', '七夕节': '节日', '元宵节': '节日',
}

# Iconic representative line preferences (match by normalized substring inside candidate quote; prefer full couplet)
PREFERRED = [
    ('李白', '静夜思', '床前明月光疑是地上霜'),
    ('李白', '将进酒', '天生我材必有用千金散尽还复来'),
    ('李白', '行路难', '长风破浪会有时直挂云帆济沧海'),
    ('李白', '宣州谢', '抽刀断水水更流举杯消愁愁更愁'),
    ('李白', '望庐山瀑布', '飞流直下三千尺疑是银河落九天'),
    ('李白', '早发白帝城', '两岸猿声啼不住轻舟已过万重山'),
    ('李白', '黄鹤楼送孟浩然', '孤帆远影碧空尽唯见长江天际流'),
    ('李白', '赠汪伦', '桃花潭水深千尺不及汪伦送我情'),
    ('杜甫', '春望', '国破山河在城春草木深'),
    ('杜甫', '春夜喜雨', '随风潜入夜润物细无声'),
    ('杜甫', '登高', '无边落木萧萧下不尽长江滚滚来'),
    ('杜甫', '望岳', '会当凌绝顶一览众山小'),
    ('杜甫', '蜀相', '出师未捷身先死长使英雄泪满襟'),
    ('杜甫', '茅屋为秋风', '安得广厦千万间大庇天下寒士俱欢颜'),
    ('杜甫', '闻官军收河南河北', '白日放歌须纵酒青春作伴好还乡'),
    ('杜甫', '江南逢李龟年', '正是江南好风景落花时节又逢君'),
    ('白居易', '琵琶行', '同是天涯沦落人相逢何必曾相识'),
    ('白居易', '长恨歌', '在天愿作比翼鸟在地愿为连理枝'),
    ('白居易', '赋得古原草送别', '野火烧不尽春风吹又生'),
    ('白居易', '草', '野火烧不尽春风吹又生'),
    ('白居易', '钱塘湖春行', '几处早莺争暖树谁家新燕啄春泥'),
    ('白居易', '忆江南', '日出江花红胜火春来江水绿如蓝'),
    ('李商隐', '无题·相见时难', '春蚕到死丝方尽蜡炬成灰泪始干'),
    ('李商隐', '无题·昨夜星辰', '身无彩凤双飞翼心有灵犀一点通'),
    ('李商隐', '锦瑟', '此情可待成追忆只是当时已惘然'),
    ('李商隐', '夜雨寄北', '何当共剪西窗烛却话巴山夜雨时'),
    ('李商隐', '乐游原', '夕阳无限好只是近黄昏'),
    ('李商隐', '登乐游原', '夕阳无限好只是近黄昏'),
    ('崔护', '题都城南庄', '人面不知何处去桃花依旧笑春风'),
    ('孟郊', '游子吟', '谁言寸草心报得三春晖'),
    ('孟郊', '登科后', '春风得意马蹄疾一日看尽长安花'),
    ('贺知章', '咏柳', '不知细叶谁裁出二月春风似剪刀'),
    ('贺知章', '回乡偶书', '少小离家老大回乡音无改鬓毛衰'),
    ('王之涣', '登鹳雀楼', '欲穷千里目更上一层楼'),
    ('王之涣', '凉州词', '黄河远上白云间一片孤城万仞山'),
    ('王翰', '凉州词', '葡萄美酒夜光杯欲饮琵琶马上催'),
    ('王昌龄', '出塞', '秦时明月汉时关万里长征人未还'),
    ('王昌龄', '从军行', '黄沙百战穿金甲不破楼兰终不还'),
    ('王昌龄', '芙蓉楼送辛渐', '洛阳亲友如相问一片冰心在玉壶'),
    ('王昌龄', '闺怨', '忽见陌头杨柳色悔教夫婿觅封侯'),
    ('王维', '山居秋暝', '明月松间照清泉石上流'),
    ('王维', '送元二使安西', '劝君更尽一杯酒西出阳关无故人'),
    ('王维', '九月九日', '独在异乡为异客每逢佳节倍思亲'),
    ('王维', '鹿柴', '空山不见人但闻人语响'),
    ('王维', '竹里馆', '独坐幽篁里弹琴复长啸'),
    ('王维', '鸟鸣涧', '人闲桂花落夜静春山空'),
    ('王维', '使至塞上', '大漠孤烟直长河落日圆'),
    ('王维', '相思', '红豆生南国春来发几枝'),
    ('孟浩然', '春晓', '春眠不觉晓处处闻啼鸟'),
    ('孟浩然', '过故人庄', '绿树村边合青山郭外斜'),
    ('孟浩然', '宿建德江', '野旷天低树江清月近人'),
    ('常建', '题破山寺后禅院', '曲径通幽处禅房花木深'),
    ('张继', '枫桥夜泊', '月落乌啼霜满天江枫渔火对愁眠'),
    ('韦应物', '滁州西涧', '春潮带雨晚来急野渡无人舟自横'),
    ('张志和', '渔歌子', '西塞山前白鹭飞桃花流水鳜鱼肥'),
    ('刘禹锡', '乌衣巷', '旧时王谢堂前燕飞入寻常百姓家'),
    ('刘禹锡', '秋词', '自古逢秋悲寂寥我言秋日胜春朝'),
    ('刘禹锡', '酬乐天扬州', '沉舟侧畔千帆过病树前头万木春'),
    ('刘禹锡', '望洞庭', '湖光秋月两相和潭面无风镜未磨'),
    ('柳宗元', '江雪', '千山鸟飞绝万径人踪灭'),
    ('贾岛', '寻隐者不遇', '松下问童子言师采药去'),
    ('贾岛', '题李凝幽居', '鸟宿池边树僧敲月下门'),
    ('李绅', '悯农二首·其二', '锄禾日当午汗滴禾下土'),
    ('李绅', '悯农二首·其一', '春种一粒粟秋收万颗子'),
    ('杜牧', '清明', '清明时节雨纷纷路上行人欲断魂'),
    ('杜牧', '山行', '停车坐爱枫林晚霜叶红于二月花'),
    ('杜牧', '江南春', '南朝四百八十寺多少楼台烟雨中'),
    ('杜牧', '泊秦淮', '商女不知亡国恨隔江犹唱后庭花'),
    ('杜牧', '赤壁', '东风不与周郎便铜雀春深锁二乔'),
    ('杜牧', '过华清宫', '一骑红尘妃子笑无人知是荔枝来'),
    ('苏轼', '水调歌头·明月几时有', '但愿人长久千里共婵娟'),
    ('苏轼', '念奴娇·赤壁怀古', '大江东去浪淘尽千古风流人物'),
    ('苏轼', '定风波', '竹杖芒鞋轻胜马谁怕一蓑烟雨任平生'),
    ('苏轼', '江城子·乙卯', '十年生死两茫茫不思量自难忘'),
    ('苏轼', '江城子·密州出猎', '老夫聊发少年狂'),
    ('苏轼', '蝶恋花·春景', '枝上柳绵吹又少天涯何处无芳草'),
    ('苏轼', '题西林壁', '不识庐山真面目只缘身在此山中'),
    ('苏轼', '饮湖上初晴后雨', '欲把西湖比西子淡妆浓抹总相宜'),
    ('苏轼', '惠崇春江', '竹外桃花三两枝春江水暖鸭先知'),
    ('苏轼', '和董传留别', '粗缯大布裹生涯腹有诗书气自华'),
    ('苏轼', '卜算子·黄州', '拣尽寒枝不肯栖寂寞沙洲冷'),
    ('苏轼', '临江仙·送钱穆父', '人生如逆旅我亦是行人'),
    ('李清照', '一剪梅', '此情无计可消除才下眉头却上心头'),
    ('李清照', '声声慢', '寻寻觅觅冷冷清清凄凄惨惨戚戚'),
    ('李清照', '醉花阴', '莫道不销魂帘卷西风人比黄花瘦'),
    ('李清照', '武陵春', '物是人非事事休欲语泪先流'),
    ('李清照', '夏日绝句', '生当作人杰死亦为鬼雄'),
    ('辛弃疾', '青玉案', '众里寻他千百度蓦然回首那人却在灯火阑珊处'),
    ('辛弃疾', '破阵子', '醉里挑灯看剑梦回吹角连营'),
    ('辛弃疾', '永遇乐', '想当年金戈铁马气吞万里如虎'),
    ('辛弃疾', '西江月·夜行黄沙道中', '明月别枝惊鹊清风半夜鸣蝉'),
    ('辛弃疾', '丑奴儿', '少年不识愁滋味'),
    ('辛弃疾', '南乡子', '千古兴亡多少事悠悠不尽长江滚滚流'),
    ('柳永', '雨霖铃', '今宵酒醒何处杨柳岸晓风残月'),
    ('柳永', '蝶恋花', '衣带渐宽终不悔为伊消得人憔悴'),
    ('晏殊', '浣溪沙', '无可奈何花落去似曾相识燕归来'),
    ('晏殊', '蝶恋花', '昨夜西风凋碧树独上高楼望尽天涯路'),
    ('晏几道', '临江仙·梦后', '落花人独立微雨燕双飞'),
    ('欧阳修', '蝶恋花', '庭院深深深几许杨柳堆烟帘幕无重数'),
    ('欧阳修', '生查子', '月上柳梢头人约黄昏后'),
    ('秦观', '鹊桥仙', '两情若是久长时又岂在朝朝暮暮'),
    ('秦观', '浣溪沙·漠漠', '自在飞花轻似梦无边丝雨细如愁'),
    ('陆游', '游山西村', '山重水复疑无路柳暗花明又一村'),
    ('陆游', '示儿', '王师北定中原日家祭无忘告乃翁'),
    ('陆游', '书愤', '出师一表真名世千载谁堪伯仲间'),
    ('陆游', '冬夜读书示子聿', '纸上得来终觉浅绝知此事要躬行'),
    ('陆游', '十一月四日', '夜阑卧听风吹雨铁马冰河入梦来'),
    ('陆游', '卜算子·咏梅', '零落成泥碾作尘只有香如故'),
    ('王安石', '元日', '爆竹声中一岁除春风送暖入屠苏'),
    ('王安石', '泊船瓜洲', '春风又绿江南岸明月何时照我还'),
    ('王安石', '登飞来峰', '不畏浮云遮望眼自缘身在最高层'),
    ('王安石', '梅花', '墙角数枝梅凌寒独自开'),
    ('朱熹', '春日', '等闲识得东风面万紫千红总是春'),
    ('朱熹', '观书有感', '问渠那得清如许为有源头活水来'),
    ('朱熹', '观书有感', '问渠哪得清如许为有源头活水来'),
    ('杨万里', '小池', '小荷才露尖尖角早有蜻蜓立上头'),
    ('杨万里', '晓出净慈寺', '接天莲叶无穷碧映日荷花别样红'),
    ('杨万里', '宿新市徐公店', '儿童急走追黄蝶飞入菜花无处寻'),
    ('叶绍翁', '游园不值', '春色满园关不住一枝红杏出墙来'),
    ('于谦', '石灰吟', '粉骨碎身浑不怕要留清白在人间'),
    ('于谦', '石灰吟', '粉骨碎身全不怕要留清白在人间'),
    ('郑燮', '竹石', '千磨万击还坚劲任尔东西南北风'),
    ('龚自珍', '己亥杂诗·其五', '落红不是无情物化作春泥更护花'),
    ('龚自珍', '己亥杂诗', '九州生气恃风雷万马齐喑究可哀'),  # 不降优先级给错首：仅 九州生气 句本身在 其125 中出现时才加分
    ('文天祥', '过零丁洋', '人生自古谁无死留取丹心照汗青'),
    ('曹操', '短歌行', '对酒当歌人生几何'),
    ('曹操', '观沧海', '日月之行若出其中星汉灿烂若出其里'),
    ('曹操', '龟虽寿', '老骥伏枥志在千里烈士暮年壮心不已'),
    ('曹植', '七步诗', '本是同根生相煎何太急'),
    ('陶渊明', '饮酒', '采菊东篱下悠然见南山'),
    ('陶渊明', '归园田居·其三', '晨兴理荒秽带月荷锄归'),
    ('陶渊明', '归园田居·其一', '羁鸟恋旧林池鱼思故渊'),
    ('屈原', '离骚', '路漫漫其修远兮吾将上下而求索'),
    ('佚名', '关雎', '关关雎鸠在河之洲窈窕淑女君子好逑'),
    ('佚名', '蒹葭', '蒹葭苍苍白露为霜所谓伊人在水一方'),
    ('佚名', '击鼓', '执子之手与子偕老'),
    ('佚名', '长歌行', '少壮不努力老大徒伤悲'),
    ('毛泽东', '沁园春·雪', '俱往矣数风流人物还看今朝'),
    ('毛泽东', '沁园春·长沙', '独立寒秋湘江北去橘子洲头'),
    ('毛泽东', '七律·长征', '红军不怕远征难万水千山只等闲'),
    ('毛泽东', '卜算子·咏梅', '待到山花烂漫时她在丛中笑'),
    ('毛泽东', '七律·人民解放军占领南京', '天若有情天亦老人间正道是沧桑'),
    ('毛泽东', '忆秦娥·娄山关', '雄关漫道真如铁而今迈步从头越'),
    ('毛泽东', '采桑子·重阳', '人生易老天难老岁岁重阳'),
    ('鲁迅', '自嘲', '横眉冷对千夫指俯首甘为孺子牛'),
    ('鲁迅', '自题小像', '寄意寒星荃不察我以我血荐轩辕'),
]
PREFERRED.sort(key=lambda x: len(x[1]), reverse=True)

PREFERRED.append(('纳兰性德', '木兰', '人生若只如初见何事秋风悲画扇'))
PREFERRED.sort(key=lambda x: len(x[1]), reverse=True)

def preferred_bonus(live_title, live_au, qnorm):
    for au, ti, qpart in PREFERRED:
        if live_au == au and ti in live_title and norm_loose(qpart) in qnorm:
            return 180.0
    return 0.0

def G_of_rank(r1):
    return 1120.0 / (1.0 + ((r1 / 28.0) ** 0.62))

FORMAT_TAGS = ['五言绝句', '七言绝句', '五言律诗', '七言律诗', '五言古诗', '七言古诗']

def body_clauses_lengths(text):
    lines = [l for l in (text or '').split('\n') if l.strip()]
    txt = '\n'.join(lines)
    cls = [norm_loose(x) for x in re.split(r'[，。！？；、]', txt) if norm_loose(x)]
    return [len(c) for c in cls]

def is_jueju_pattern(text):
    cl = body_clauses_lengths(text)
    if len(cl) == 4 and all(c == 5 for c in cl):
        return '五言绝句'
    if len(cl) == 4 and all(c == 7 for c in cl):
        return '七言绝句'
    return None

FORCE_SHI_TITLES = {'三五七言', '秋风词', '花非花', '凤求凰', '琴歌'}

def is_ci_genre(title, tags, text, h, dynasty=''):
    tset = set(tags)
    tbase = re.split(r'[/／]', title or '')[0].strip()
    if tbase in FORCE_SHI_TITLES:
        return False
    # 先秦两汉魏晋南北朝歌谣杂言，皆属诗体（偶有词谱收录古调名，如三五七言，实为古体诗）
    if dynasty in ('先秦', '两汉', '汉代', '魏晋', '南北朝') and '词' not in tset and '宋词三百首' not in tset and not ('·' in title and tbase.split('·')[0] in CIPAI and dynasty in ('五代',)):
        if not (tset & {'宋词三百首', '宋词精选'}):
            return False
    # 诗经、楚辞永远是诗
    if '诗经' in tset or '楚辞' in tset or tset & {'小学古诗'} and False:
        return False
    if tset & {'宋词三百首', '宋词精选'}:
        return True
    if '唐诗三百首' in tset or '/gushi/tangshi.aspx' in HASH_PATHS[h]:
        return False
    if '乐府' in tset or '/gushi/yuefu.aspx' in HASH_PATHS[h]:
        # 乐府诗多为诗；若标题是典型词牌且句读为典型词体（非五七言齐整）则属词
        head = re.split(r'[·\s(（]', title)[0].strip()
        jue = is_jueju_pattern(text)
        cl = body_clauses_lengths(text)
        if head in CIPAI and not jue and cl and not all(c == 5 for c in cl) and not all(c == 7 for c in cl):
            return True
        return False
    # 词格式明确标签
    if tset & {'五言绝句', '七言绝句', '五言律诗', '七言律诗'}:
        return False
    jue = is_jueju_pattern(text)
    if jue:
        # 七言四句恰为某词牌的可能性极低（竹枝词等乐府七言绝句式亦归诗）
        if '词' in tset and '唐诗三百首' not in tset and jue == '七言绝句' and title.split('·')[0] in ('忆王孙', '捣练子'):
            return True
        return False
    head = re.split(r'[·\s(（]', title)[0].strip()
    if head in CIPAI:
        return True
    if (tset & {'豪放', '婉约'}) and '·' in title and (len(head) <= 6) and not jue:
        return True
    # 五代/宋/金/清 词牌·题 样式，句读长短错落（非五七言齐整古体）且无古体诗标志 -> 词
    if dynasty in ('五代', '宋代', '宋', '金朝', '清代', '清') and '·' in title:
        if not re.search(r'·?其[' + CN_RE + r']', title) and not (tset & {'古诗', '古体', '五言古诗', '七言古诗', '杂言古诗', '七言律诗', '五言律诗', '七言绝句', '五言绝句', '乐府', '唐诗三百首'}):
            cl = body_clauses_lengths(text)
            if cl and not all(c == 5 for c in cl) and not all(c == 7 for c in cl) and not all(c == 4 for c in cl):
                # 排除《歌/行/吟/曲》类诗题
                if not re.search(r'[歌行吟](·|$)', head):
                    return True
    return False

def compute_form_label(title, genre, tags, text, h):
    tset = set(tags)
    if genre == '词':
        return '词'
    if '诗经' in tset or '/gushi/shijing.aspx' in HASH_PATHS[h]:
        return '诗经'
    if '楚辞' in tset:
        return '楚辞'
    for ft in FORMAT_TAGS:
        if ft in tset:
            return ft
    tl = title
    for pre, f in (('七律', '七言律诗'), ('七绝', '七言绝句'), ('五律', '五言律诗'), ('五绝', '五言绝句')):
        if tl.startswith(pre + '·') or tl.startswith(pre + ' ') or tl.startswith(pre):
            if pre in ('七律', '五律', '七绝', '五绝'):
                return f
    if '乐府' in tset or '/gushi/yuefu.aspx' in HASH_PATHS[h]:
        return '乐府诗'
    cl = body_clauses_lengths(text)
    head = re.split(r'[·\s(（]', title)[0].strip()
    if len(cl) == 4 and all(c == 5 for c in cl):
        return '五言绝句'
    if len(cl) == 4 and all(c == 7 for c in cl):
        return '七言绝句'
    if head not in CIPAI:
        if len(cl) == 8 and all(c == 5 for c in cl):
            return '五言律诗'
        if len(cl) == 8 and all(c == 7 for c in cl):
            return '七言律诗'
    return '古体诗'

def B_live(h, tags, school, is_tang300, is_song300):
    t = set(tags or [])
    mp = HASH_PATHS.get(h, set())
    sc = 0.0
    if school == '小学':
        sc += 165
    elif school == '初中':
        sc += 135
    elif school == '高中':
        sc += 115
    if t & {'小学生必背古诗70首', '小学生必背古诗80首', '小学生必背古诗75首'} or '早教古诗100首' in t:
        sc += 25
    if is_tang300:
        sc += 60
    if is_song300:
        sc += 60
    if 'tag:千家诗' in mp or '千家诗' in t:
        sc += 35
    if '古诗三百首' in t or '/gushi/sanbai.aspx' in mp:
        sc += 25
    if 'tag:宋词精选' in mp or '/gushi/songci.aspx' in mp or '宋词精选' in t:
        sc += 30
    if '古诗十九首' in t or '/gushi/shijiu.aspx' in mp:
        sc += 30
    if t & {'诗经', '楚辞', '乐府'} or ({'/gushi/shijing.aspx', '/gushi/chuci.aspx', '/gushi/yuefu.aspx'} & mp):
        sc += 25
    if '中国诗词大会' in ' '.join(t) or ({'tag:中国诗词大会', 'tag:中国诗词大会2023', 'tag:中国诗词大会2024'} & mp):
        sc += 30
    return min(280.0, sc)

# Collect candidate quote IDs for a given body text from global Aho + same-author fuzzy + hash atl items
def find_quote_candidates_for_body(h, text, au, clean_title, aliases, school, tags, is_tang300, is_song300):
    nc = text_norm_loose(text)
    if not nc:
        return []

    cand_ids = set()
    # 1. Exact normalized matches via Aho-Corasick
    for pid in AHO.find_pids(nc):
        qn = UNIQUE_QNS[pid]
        cand_ids.update(QN_TO_ITEMS.get(qn, ()))

    # 2. Same-author fuzzy candidates (catch 1-char variant differences)
    au_norm = norm_author_simple(au)
    if au_norm in by_author_items:
        for cid in by_author_items[au_norm]:
            qn0 = GLOBAL_ITEMS[cid][6]
            if len(qn0) >= 6 and (qn0[:6] in nc or qn0[-6:] in nc or qn0 in nc):
                cand_ids.add(cid)
            elif line_match_quality(GLOBAL_ITEMS[cid][3], nc) >= 0.92:
                cand_ids.add(cid)

    bval = B_live(h, tags, school, is_tang300, is_song300)
    verified = collections.OrderedDict()  # key norm_loose(align.quote) -> entry

    # Also fetch atl juv map for this hash
    atl_list = (target_cq.get(h) or {}).get('q') or []

    for cid in cand_ids:
        kind, c_au, c_ti, raw_q, s_rank, A, _qn_item = GLOBAL_ITEMS[cid]
        # Author compatibility gate early (using live author)
        au_live = norm_author_simple(au)
        au_c = norm_author_simple(c_au)
        if kind == 'sent':
            au_exact = author_sim(au_live, au_c)
            if not au_exact and au_c != '佚名' and au_live != '佚名':
                continue
        else:
            if au_c and au_live and not author_sim(au_live, au_c) and au_c != '佚名' and au_live != '佚名':
                continue

        min_cov = 0.89 if kind == 'sent' else 0.83
        align = align_quote_to_text(raw_q, text, min_coverage=min_cov)
        if not align['ok']:
            continue
        if align['coverage'] < min_cov:
            continue

        tq = align['quote']
        tqn = norm_loose(tq)

        # Verify / lookup global sentence rank with title & author consistency on live poem
        sr = s_rank
        if kind == 'sent':
            # must match original sentence text strongly
            sent_text_n = norm_loose(SENT_INFO[sr][0])
            if line_match_quality(tq, sent_text_n) < 0.92:
                sr = None
            else:
                _, sau, sti, _, _ = SENT_INFO[sr]
                tsim, asim = title_consistency(sau, sti, au, clean_title, aliases)
                if not ((asim >= 0.85 and tsim >= 0.35) or (tsim >= 0.85 and asim >= 0.55)):
                    sr = None
        if sr is None:
            sr = lookup_s_rank_for_quote(tq, au, clean_title, aliases)

        tsim, asim = title_consistency(SENT_INFO[sr][1], SENT_INFO[sr][2], au, clean_title, aliases) if sr else (0.6, 0.9)

        # 防盗用他人同句：若全局 sentence 库中该名句有其原始归属篇目，而当前诗题名与原始篇名不符，则压低其锚点先验
        A_eff = A
        if A > 0:
            qn_all = norm_loose(tq)
            global_srs = sent_loose_map.get(qn_all, [])
            if global_srs:
                r_owner = global_srs[0]
                _, sau_o, sti_o, _, _ = SENT_INFO[r_owner]
                tsim_owner, _ = title_consistency(sau_o, sti_o, au, clean_title, aliases)
                if tsim_owner < 0.4:
                    A_eff = A * 0.70

        gval = G_of_rank(sr) if sr else 0.0
        # 句子的传播热度分（统一 G 尺度 + 课本/选本温和加成 0.55）
        fame = max(A_eff, (gval + 0.55 * bval) if sr else (0.0 if A_eff > 0 else -999))
        if fame < 0 and kind != 'anchor':
            fame = 25.0 + 0.55 * bval

        if fame <= 0:
            continue

        if sr and kind == 'sent':
            fame *= (0.88 + 0.12 * tsim) * (0.95 if asim < 0.8 else 1.0)
        elif sr and kind == 'anchor':
            # 锚点与公开名句序列双重印证：小幅共识加分
            fame += min(30.0, 0.05 * gval)
        if sr and A_eff > 0:
            fame += min(25.0, 0.035 * min(A_eff, gval))

        # 选代表句用的展示优先级（不影响跨诗排名的 fame 尺度）
        sc = fame
        qlen = len(tqn)
        sc += min(7.0, qlen * 0.4)  # 同篇内优先完整一联而非半截短句
        if qlen < 5:
            sc -= 25
        if qlen > 34:
            sc -= (qlen - 34) * 1.4
        sc += preferred_bonus(clean_title, au, tqn)

        # Attach juv link if a matching atl item has one
        juv_url = None
        for at in atl_list:
            aj = at.get('juv')
            if not aj:
                continue
            aq_n = norm_loose(at['q'])
            if aq_n and (aq_n in tqn or tqn in aq_n or line_match_quality(tq, aq_n) >= 0.88):
                juv_url = aj
                break

        entry = {
            't': tq, 's': align['spans'], 'score': round(sc, 3), 'fame': round(fame, 3), 's_rank': sr,
            'juv': juv_url, 'A': round(A_eff, 1), 'kind': kind,
        }
        key_q = norm_loose(tq)
        if key_q not in verified or entry['score'] > verified[key_q]['score']:
            verified[key_q] = entry

    if not verified:
        return []

    # Distinct non-substring quotes top 3
    vlist = list(verified.values())
    # 若短句是另一候选名句的真子串且热度相近，优先展示完整一联（仅影响选句，不影响跨篇 fame）
    for a in vlist:
        na = norm_loose(a['t'])
        for b in vlist:
            if a is b:
                continue
            nb = norm_loose(b['t'])
            if len(na) < len(nb) and na in nb and a['fame'] <= b['fame'] * 1.25 + 35:
                a['score'] -= 130
                break
    sorted_qs = sorted(vlist, key=lambda q: -q['score'])
    out_qs = []
    for q in sorted_qs:
        qn = norm_loose(q['t'])
        if any(qn in norm_loose(dq['t']) or norm_loose(dq['t']) in qn for dq in out_qs):
            continue
        out_qs.append(q)
        if len(out_qs) >= 3:
            break
    return out_qs


# Manual exclusion hooks
manual_exclude_hashes = set()
if (WORK / 'manual_exclude_hashes.json').exists():
    manual_exclude_hashes = set(json.loads((WORK / 'manual_exclude_hashes.json').read_text(encoding='utf-8')))

# Build per-page candidate entries (one per single page, or best single version for version pages)
body_candidates = []
filter_counts = collections.Counter()

for h, d in live_details.items():
    if not d or 'text' not in d or not d.get('text'):
        filter_counts['fetch_missing'] += 1
        continue
    if h in manual_exclude_hashes or h in SCHOOL_BAD or h in meta.get('yuanqu_hashes', set()):
        filter_counts['blacklist'] += 1
        continue
    if d.get('img_count', 0) > 0:
        filter_counts['inline_img'] += 1
        continue

    title_raw = d['title']
    tags = list(d.get('tags') or [])
    au_raw = d.get('author') or ''
    au = norm_author_simple(au_raw)
    # 诗经页 author 字段存放「诗经·国风·...」或「诗经」，补诗经标签并校正作者为佚名
    if str(au_raw).startswith('诗经') or '诗经' in tags or '/gushi/shijing.aspx' in HASH_PATHS[h]:
        if '诗经' not in tags:
            tags.append('诗经')
        au = '佚名' if not au or str(au_raw).startswith('诗经') or au in ('汉乐府', '乐府诗集', '乐府') else au
    if au in ('汉乐府', '乐府诗集', '乐府') or str(au_raw).startswith('汉乐府') or str(au_raw) == '乐府诗集':
        au = '佚名'
        if '乐府' not in tags:
            tags.append('乐府')
    if au == '' or au == '无名氏':
        au = '佚名'

    dy = d.get('dynasty') or ''
    if '诗经' in tags and dy in ('', '未知'):
        dy = '先秦'

    is_tang300 = '唐诗三百首' in tags or '/gushi/tangshi.aspx' in HASH_PATHS[h]
    is_song300 = '宋词三百首' in tags or '/gushi/songsan.aspx' in HASH_PATHS[h]
    school = None
    if h in SX or '小学生必背古诗70首' in tags or '小学生必背古诗80首' in tags:
        school = '小学'
    elif h in SC:
        school = '初中'
    elif h in SG:
        school = '高中'
    # 课本必背 badge 用严格 school 集合 + 必背 tag；另存 textbookTag 用于筛选可选？保持严谨用 SX/SC/SG 与必背 tags 即可
    # 注意 live `小学古诗` tag 很窄（56首），school_x 125 项更全，已包含

    # 组诗处理：优先只用「·其X」单首页；对无独立单首链接的小型组诗页，按 <p> 段落切分为单首并题作「…·其X」（后续与单首页按正文去重）
    group_sub_bodies = None  # None 表示非组诗单页处理；list[(title_raw_for_display, body_text, is_extracted)] 表示组诗拆出的单首列表
    if is_group_comp_title(title_raw, tags):
        # 书级大合集（如九歌全书 11 首）不拆，只处理明确 N首/N题 且段落干净的组诗
        t0_main = re.split(r'[/／]', title_raw)[0].strip()
        if t0_main in ('九歌', '九章', '九辩', '九叹', '九思'):
            filter_counts['book_chuci_collection'] += 1
            continue
        raw_paras = d.get('paras') or []
        # 仅当 <p> 数与题名首数大体吻合且每段都像一首完整诗时拆分，避免把长诗的行当组诗拆碎
        verse_ps = [pt for pt in raw_paras if len(norm_loose(pt)) >= 12 and looks_like_verse_para_simple(pt)]
        if len(raw_paras) >= 2 and len(verse_ps) == len(raw_paras) and len(raw_paras) <= 24:
            gb = re.sub(r'[（(]节选[)）]$', '', t0_main)
            gb = re.sub(r'·?并序$', '', gb)
            group_sub_bodies = []
            for idx_g, pt in enumerate(raw_paras, start=1):
                sub_t = f'{gb}·其{cn_num(idx_g)}'
                group_sub_bodies.append((sub_t, pt.replace('?', '？').replace('!', '！')))
        else:
            filter_counts['group_compilation_page'] += 1
            continue
    # 书名/大合集排除
    if title_raw in ('诗经', '楚辞', '全唐诗', '乐府诗集'):
        filter_counts['book_page'] += 1
        continue

    paras = d.get('paras') or [d['text']]
    vflags = d.get('version_flags') or [0] * len(paras)
    ver_idxs = [i for i, vf in enumerate(vflags) if vf > 0]

    # Candidate texts & prefaces to consider from this single-poem page
    text_variants = []
    if group_sub_bodies is not None:
        for gtitle, gtext in group_sub_bodies:
            text_variants.append((gtext, '', gtitle))
    elif len(ver_idxs) >= 2:
        # 版本页：每个版本独立评估，最终整页只保留最高分的一个版本
        for vi in ver_idxs:
            text_variants.append((paras[vi], '', title_raw))
    else:
        # 并序作品的序段单列（不混入正文 text 行，避免正文混入长段散文序）
        preface = ''
        body_text = d['text']
        if ('并序' in title_raw or '并序' in re.split(r'[/／]', title_raw)[0]) and len(paras) >= 2 and len(norm_loose(paras[0])) >= 10:
            preface = paras[0]
            body_text = '\n'.join(paras[1:]).strip()
        text_variants.append((body_text.replace('?', '？').replace('!', '！'), preface, title_raw))

    best_page_entry = None
    for body_text, preface, cur_title_raw in text_variants:
        clean_main_t, aliases = clean_display_title_and_aliases(cur_title_raw, tags, au_raw)
        if len(norm_loose(body_text)) < 10:
            continue
        # 严格文体过滤（对标题与正文）
        ex, why = is_prose_or_non_poetry(cur_title_raw, au, dy, tags, body_text, h, meta, CIPAI)
        if ex:
            filter_counts['genre:' + why] += 1
            continue

        qs = find_quote_candidates_for_body(h, body_text, au, clean_main_t, aliases, school, tags, is_tang300, is_song300)
        if not qs:
            filter_counts['no_verified_quote'] += 1
            continue

        # 版本页/组诗拆页取该页最高分的一首，不重复占位
        top_score = qs[0]['score']
        is_from_group_sub = (group_sub_bodies is not None)
        entry = {
            'h': h, 'raw_title': cur_title_raw, 'title': clean_main_t, 'aliases': aliases,
            'is_from_group_sub': is_from_group_sub,
            'author': au, 'dynasty': dy, 'tags': tags, 'text': body_text, 'preface': preface,
            'school': school, 'is_tang300': is_tang300, 'is_song300': is_song300,
            'qs': qs, 'url': d.get('url') or f'https://www.guwendao.net/shiwenv_{h}.aspx',
        }
        if group_sub_bodies is not None:
            # 组诗拆出的各单首均可独立参与（后续与原生单首页合并去重，取原生单首页题名）
            body_candidates.append(entry)
        elif best_page_entry is None or top_score > best_page_entry['qs'][0]['score']:
            best_page_entry = entry

    if group_sub_bodies is None and best_page_entry is not None:
        body_candidates.append(best_page_entry)

# Manual supplement poems absent from guwendao (verified textbook-standard original text)
MANUAL_VERIFIED = [
    {
        'h': 'manual_xiaminghan_jiuyishi', 'title': '就义诗', 'author': '夏明翰', 'dynasty': '近现代',
        'tags': ['爱国', '励志'], 'text': '砍头不要紧，只要主义真。\n杀了夏明翰，还有后来人。',
        'school': None, 'is_tang300': False, 'is_song300': False, 'preface': '',
        'q_raw': '砍头不要紧，只要主义真。', 'A': anchor_A_map.get(0, 900) * 0.88,
    },
]
# Compute exact A prior from ANCHORS lookup for 夏明翰 anchor if present
xia_A = None
for ai, (q, aau, ati, band) in enumerate(ANCHORS):
    if q.startswith('砍头不要紧') and aau == '夏明翰' and band in (1, 2, 3):
        xia_A = anchor_A_map.get(ai, 800.0)
        break

for mp in MANUAL_VERIFIED:
    au = mp['author']
    al = align_quote_to_text(mp['q_raw'], mp['text'])
    A_val = xia_A if xia_A is not None else 780.0
    bval = B_live(mp['h'], mp['tags'], None, False, False)
    sc = max(A_val, 0)
    body_candidates.append({
        'h': mp['h'], 'raw_title': mp['title'], 'title': mp['title'], 'aliases': [],
        'author': au, 'dynasty': mp['dynasty'], 'tags': mp['tags'], 'text': mp['text'], 'preface': '',
        'school': None, 'is_tang300': False, 'is_song300': False,
        'qs': [{'t': al['quote'], 's': al['spans'], 'score': round(sc, 3), 'fame': round(sc, 3), 's_rank': None, 'juv': None, 'A': round(A_val, 1)}],
        'url': '',
    })

print('single-poem candidates after live genre & quote verification:', len(body_candidates), 'filter summary:', filter_counts.most_common(12))

# Union-Find merge duplicate versions of same poem body
n_b = len(body_candidates)
parent = list(range(n_b))
def find(x):
    while parent[x] != x:
        parent[x] = parent[parent[x]]
        x = parent[x]
    return x
def union(a, b):
    ra, rb = find(a), find(b)
    if ra != rb:
        parent[rb] = ra

shingle_index = collections.defaultdict(list)
body_ncs = [norm_loose(e['text']) for e in body_candidates]
for i, e in enumerate(body_candidates):
    au_key = norm_author_simple(e['author'])
    nc = body_ncs[i]
    step = 4 if len(nc) > 30 else 2
    for pos in range(0, max(1, len(nc) - 9), step):
        if len(nc[pos:pos+10]) == 10:
            shingle_index[(au_key, nc[pos:pos+10])].append(i)

def bounded_lev(a, b, max_d):
    la, lb = len(a), len(b)
    if abs(la - lb) > max_d:
        return max_d + 1
    prev = list(range(lb + 1))
    for i in range(1, la + 1):
        cur = [i] + [0] * lb
        rmin = i
        for j in range(1, lb + 1):
            v = min(prev[j] + 1, cur[j - 1] + 1, prev[j - 1] + (0 if a[i-1] == b[j-1] else 1))
            cur[j] = v
            if v < rmin:
                rmin = v
        if rmin > max_d:
            return max_d + 1
        prev = cur
    return prev[lb]

def longest_common_substr_len(a, b):
    # DP length only, strings <= 2000 chars -> cap using difflib SequenceMatcher for speed on long strings
    import difflib
    m = difflib.SequenceMatcher(None, a, b, autojunk=False)
    return m.find_longest_match(0, len(a), 0, len(b)).size

pair_checked = set()
for key, ids in shingle_index.items():
    if len(ids) < 2 or len(ids) > 80:
        continue
    for ii in range(len(ids)):
        for jj in range(ii + 1, len(ids)):
            a, b = ids[ii], ids[jj]
            pair = (min(a, b), max(a, b))
            if pair in pair_checked:
                continue
            pair_checked.add(pair)
            ea, eb = body_candidates[a], body_candidates[b]
            au_eq = (norm_author_simple(ea['author']) == norm_author_simple(eb['author'])) or (ea['author'] == '佚名' and eb['author'] == '佚名')
            if not au_eq:
                continue
            na, nb = body_ncs[a], body_ncs[b]
            la, lb = len(na), len(nb)
            same = False
            if na == nb:
                same = True
            elif la >= 12 and lb >= 12:
                short, longs = (na, nb) if la <= lb else (nb, na)
                if short in longs and len(short) / len(longs) >= 0.72:
                    same = True
                elif la <= 150 and lb <= 150 and longest_common_substr_len(na, nb) >= max(10, int(0.45 * min(la, lb))):
                    # shared long contiguous run + similar length (versions with preface diff or minor edits)
                    d = bounded_lev(na, nb, max(1, int(min(la, lb) * 0.14)))
                    if d <= max(1, int(min(la, lb) * 0.14)) or la / max(1, lb) > 0.8:
                        # for different poems by same author avoid merging on small 4-line overlap: require title close OR edit close
                        if d <= max(1, int(min(la, lb) * 0.14)):
                            same = True
            if same:
                union(a, b)

# Also merge same (author, title) where LCS >= max(12, 0.5*min_len) (handles two versions with big different halves like 七步诗两版本)
title_author_groups = collections.defaultdict(list)
for i, e in enumerate(body_candidates):
    title_author_groups[(norm_author_simple(e['author']), e['title'])].append(i)
for key, ids in title_author_groups.items():
    if len(ids) < 2 or len(ids) > 20:
        continue
    for i in range(len(ids)):
        for j in range(i + 1, len(ids)):
            a, b = ids[i], ids[j]
            na, nb = body_ncs[a], body_ncs[b]
            lcs = longest_common_substr_len(na, nb)
            if lcs >= max(12, int(0.45 * min(len(na), len(nb)))):
                union(a, b)

# 完全相同的规范化正文合并（即便一页署佚名、一页署具体作者，也属同一文本页；后续优先保留署名明确且规范的页）
exact_nc_map = collections.defaultdict(list)
for i, e in enumerate(body_candidates):
    if len(body_ncs[i]) >= 20:
        exact_nc_map[body_ncs[i]].append(i)
for nc_k, ids in exact_nc_map.items():
    if len(ids) > 1:
        first_id = ids[0]
        for other_id in ids[1:]:
            union(first_id, other_id)

clusters = collections.defaultdict(list)
for i in range(n_b):
    clusters[find(i)].append(i)
print('clusters after body dedup:', len(clusters))

def canonical_priority(e):
    tags = set(e['tags'])
    p = 0.0
    if '（节选）' not in e['title'] and '节选' not in e['raw_title']:
        p += 30
    else:
        p -= 30
    if '唐诗三百首' in tags or '宋词三百首' in tags:
        p += 20
    if e['school']:
        p += 12
    if not e.get('is_from_group_sub'):
        p += 18
    if e['author'] != '佚名':
        p += 22
    if '·' in e['title'] and not re.search(r'·其[' + CN_RE + r']$', e['title']):
        p += 8
    if '/' not in e['raw_title']:
        p += 6
    # 简洁通行的题名适度加分（如「离思五首·其四」优于裸「离思」页）
    if re.search(r'·其[' + CN_RE + r']$', e['title']):
        p += 5
    p += min(6.0, len(e['qs']) * 1.5)
    return p

canonical_items = []
for root, members in clusters.items():
    members_sorted = sorted(members, key=lambda i: -canonical_priority(body_candidates[i]))
    best = body_candidates[members_sorted[0]]

    # Merge tags from all cluster members (for accurate genre/format/badges)
    merged_tags = []
    for mi in members_sorted:
        for t in body_candidates[mi]['tags']:
            if t not in merged_tags:
                merged_tags.append(t)
    for t in merged_tags:
        if t == '诗经' or t == '楚辞' or t == '乐府':
            pass

    # Pool quote raw candidates from all members: re-align to canonical text, and recompute score with merged tags
    school_best = None
    for mi in members_sorted:
        if body_candidates[mi]['school']:
            school_best = body_candidates[mi]['school']
            break
    is_tang300 = any(body_candidates[mi]['is_tang300'] for mi in members) or ('唐诗三百首' in merged_tags)
    is_song300 = any(body_candidates[mi]['is_song300'] for mi in members) or ('宋词三百首' in merged_tags)
    if is_tang300 and '唐诗三百首' not in merged_tags:
        merged_tags.append('唐诗三百首')
    if is_song300 and '宋词三百首' not in merged_tags:
        merged_tags.append('宋词三百首')
    if school_best == '小学' and '小学生必背古诗70首' not in merged_tags:
        pass

    bval = B_live(best['h'], merged_tags, school_best, is_tang300, is_song300)

    # Gather distinct candidate quotes by raw quote text from member qs plus run global finder on best text
    global_qs = find_quote_candidates_for_body(best['h'], best['text'], best['author'], best['title'], best['aliases'], school_best, merged_tags, is_tang300, is_song300)
    # Also align member-specific quote variants (already covered by global finder, so global_qs suffices!)
    final_qs = global_qs[:3]
    if not final_qs:
        continue

    canonical_items.append({
        'h': best['h'], 'is_from_group_sub': best.get('is_from_group_sub', False), 'raw_title': best['raw_title'], 'title': best['title'], 'aliases': best['aliases'],
        'author': best['author'], 'dynasty': best['dynasty'], 'tags': merged_tags, 'text': best['text'], 'preface': best.get('preface', ''),
        'school': school_best, 'is_tang300': is_tang300, 'is_song300': is_song300,
        'qs': final_qs, 'url': best['url'], 'score': final_qs[0].get('fame', final_qs[0]['score']),
        'cp': canonical_priority(best), 'member_hs': [body_candidates[mi]['h'] for mi in members],
    })

print('canonical items with verified global quotes:', len(canonical_items))

# 剔除与全篇并存的「节选」候选（如《离骚·节选》与全篇《离骚》只留全篇）
def jie_base_title(t):
    b = re.sub(r'[（(]节选[)）]$', '', t or '')
    b = re.sub(r'[·・]节选$', '', b)
    return b.strip()

non_jie_keys = set()
non_jie_texts_by_author = collections.defaultdict(list)
for it in canonical_items:
    if '节选' not in it['raw_title'] and '节选' not in it['title']:
        non_jie_keys.add((it['author'], jie_base_title(it['title'])))
        non_jie_keys.add((it['author'], jie_base_title(re.split(r'[/／]', it['raw_title'])[0])))
        non_jie_texts_by_author[it['author']].append(text_norm_loose(it['text']))

non_jie_kept = []
import difflib as _difflib
for it in canonical_items:
    if '节选' in it['raw_title'] or '节选' in it['title']:
        jt1 = jie_base_title(it['title'])
        jt2 = jie_base_title(re.split(r'[/／]', it['raw_title'])[0])
        if (it['author'], jt1) in non_jie_keys or (it['author'], jt2) in non_jie_keys:
            continue
        nc_c = text_norm_loose(it['text'])
        dup_long = False
        for full_nc in non_jie_texts_by_author.get(it['author'], []):
            m = _difflib.SequenceMatcher(None, nc_c, full_nc, autojunk=False).find_longest_match(0, len(nc_c), 0, len(full_nc)).size
            if m >= max(35, int(0.6 * len(nc_c))):
                dup_long = True
                break
        if dup_long:
            continue
    non_jie_kept.append(it)
canonical_items = non_jie_kept

# Stage 2: cross-reference clean corpus snapshots to repair small OCR character corruptions on live pages
# (e.g. 抬功眼 -> 抬望眼, 通等闲 -> 莫等闲), then re-align famous lines on the cleaned text.
from text_ref_cleaner import TextRefCleaner
canon_pre_sorted = sorted(canonical_items, key=lambda x: -x['score'])
CLEAN_N = min(len(canon_pre_sorted), 2800)
cleaner = TextRefCleaner().load()
cleaned_count = 0
enriched_tags_count = 0
clean_t0 = time.time()
for it in canon_pre_sorted[:CLEAN_N]:
    ct, ref_tags, ref_dyn = cleaner.clean_and_enrich(it['author'], it['text'])
    if it['dynasty'] in ('', '未知') and ref_dyn:
        it['dynasty'] = ref_dyn
    # 并入参考库的安全题材与选本标签（剔除组诗、文言、散曲等非诗标签）
    merged = list(it['tags'])
    for t in ref_tags:
        if t not in ('组诗', '小学文言文', '初中文言文', '高中文言文', '古文观止', '散曲', '元曲') and t not in merged:
            merged.append(t)
    if len(merged) != len(it['tags']):
        enriched_tags_count += 1
    it['tags'] = merged
    it['is_tang300'] = bool(it['is_tang300'] or '唐诗三百首' in merged)
    it['is_song300'] = bool(it['is_song300'] or '宋词三百首' in merged)
    # 小学必背 tag 若来自参考库且非合集页，可补 school
    if not it['school'] and ('小学生必背古诗70首' in merged or '小学生必背古诗80首' in merged):
        it['school'] = '小学'

    if ct != it['text']:
        qs_new = find_quote_candidates_for_body(it['h'], ct, it['author'], it['title'], it['aliases'], it['school'], merged, it['is_tang300'], it['is_song300'])
        if qs_new:
            it['text'] = ct
            it['qs'] = qs_new[:3]
            it['score'] = qs_new[0].get('fame', qs_new[0]['score'])
            cleaned_count += 1
    else:
        qs_new = find_quote_candidates_for_body(it['h'], it['text'], it['author'], it['title'], it['aliases'], it['school'], merged, it['is_tang300'], it['is_song300'])
        if qs_new:
            it['qs'] = qs_new[:3]
            it['score'] = qs_new[0].get('fame', qs_new[0]['score'])
print(f'reference tag enrichment updated {enriched_tags_count} poems')
print(f'reference text cleaning done: cleaned {cleaned_count}/{CLEAN_N} texts in {time.time()-clean_t0:.1f}s')

canonical_items = canon_pre_sorted


def sort_key(it):
    sr = it['qs'][0].get('s_rank')
    return (-it['score'], sr if sr else 999999, -it['cp'])

canonical_items.sort(key=sort_key)

# Selection with global headline quote uniqueness AND same-author body containment check
used_q_norms = []
used_q_gram_index = collections.defaultdict(list)

def quote_collision(qn, existing_qn):
    if qn == existing_qn:
        return True
    if len(qn) >= 8 and len(existing_qn) >= 8:
        short, lng = (qn, existing_qn) if len(qn) < len(existing_qn) else (existing_qn, qn)
        if len(short) / len(lng) >= 0.78 and short in lng:
            return True
    if abs(len(qn) - len(existing_qn)) <= 10 and len(qn) >= 8 and len(existing_qn) >= 8:
        b1 = set(qn[i:i+2] for i in range(len(qn) - 1))
        b2 = set(existing_qn[i:i+2] for i in range(len(existing_qn) - 1))
        jac = len(b1 & b2) / max(1, len(b1 | b2))
        if jac >= 0.74:
            return True
    return False

def is_quote_taken(qn):
    cands = set()
    for k in range(0, max(1, len(qn) - 3)):
        for idx in used_q_gram_index.get(qn[k:k+4], []):
            cands.add(idx)
    for idx in cands:
        if quote_collision(qn, used_q_norms[idx]):
            return True
    return False

def register_quote(qn):
    idx = len(used_q_norms)
    used_q_norms.append(qn)
    for k in range(0, max(1, len(qn) - 3)):
        used_q_gram_index[qn[k:k+4]].append(idx)

def body_contained_in_selected(it, selected_by_author):
    nc = text_norm_loose(it['text'])
    for sel_nc in selected_by_author.get(it['author'], []):
        if nc == sel_nc:
            return True
        s, l = (nc, sel_nc) if len(nc) <= len(sel_nc) else (sel_nc, nc)
        if len(s) >= 20 and s in l:
            return True
        if len(s) >= 12 and s in l and len(s) / max(1, len(l)) >= 0.55:
            return True
    return False

def body_shares_major_lines(it, sel_clause_map):
    cls = [norm_loose(x) for l in it['text'].split('\n') for x in re.split(r'[，。！？；]', l) if len(norm_loose(x)) >= 4]
    if len(cls) < 2:
        return False
    my_set = set(cls)
    my_total = sum(len(c) for c in set(cls))
    for sel_set in sel_clause_map.get(it['author'], []):
        shared_chars = sum(len(c) for c in (my_set & sel_set))
        # 共享两个以上分句且覆盖较短版本近半正文 -> 同一首诗的异文版本（如 夜宿山寺/题峰顶寺），不重复入榜
        if len(my_set & sel_set) >= 2 and shared_chars >= max(10, int(0.45 * min(my_total, sum(len(c) for c in sel_set)))):
            return True
    return False

def run_selection(pool):
    global used_q_norms, used_q_gram_index
    used_q_norms = []
    used_q_gram_index = collections.defaultdict(list)
    selected_by_author = collections.defaultdict(list)
    sel_clause_map = collections.defaultdict(list)
    selected = []
    skip_q = 0
    skip_body = 0
    for it in pool:
        if len(selected) >= 1000:
            break
        qn = norm_loose(it['qs'][0]['t'])
        if is_quote_taken(qn):
            skip_q += 1
            continue
        if body_contained_in_selected(it, selected_by_author) or body_shares_major_lines(it, sel_clause_map):
            skip_body += 1
            continue
        selected.append(it)
        register_quote(qn)
        selected_by_author[it['author']].append(text_norm_loose(it['text']))
        cls = set(norm_loose(x) for l in it['text'].split('\n') for x in re.split(r'[，。！？；]', l) if len(norm_loose(x)) >= 4)
        sel_clause_map[it['author']].append(cls)
    return selected, skip_q, skip_body

selected, skip_q, skip_body = run_selection(canonical_items)

# Manual exclusions refill hook
if (WORK / 'manual_rank_excludes.json').exists():
    excl = json.loads((WORK / 'manual_rank_excludes.json').read_text(encoding='utf-8'))
    excl_hashes = set(excl.get('hashes', []))
    excl_pairs = set((x[0], x[1]) for x in excl.get('author_title', []))
    excl_quotes = set(norm_loose(x) for x in excl.get('quotes', []))
    filtered_pool = [it for it in canonical_items if it['h'] not in excl_hashes and (it['author'], it['title']) not in excl_pairs and norm_loose(it['qs'][0]['t']) not in excl_quotes]
    # member hashes also excluded if listed
    filtered_pool = [it for it in filtered_pool if not (set(it['member_hs']) & excl_hashes)]
    selected, skip_q, skip_body = run_selection(filtered_pool)
    print('manual excludes applied -> pool', len(filtered_pool), 'selected', len(selected))

print(f'selected {len(selected)} (skipped quote collisions {skip_q}, body containment {skip_body})')
assert len(selected) >= 1000, f'Only {len(selected)} selected (<1000)'
selected = selected[:1000]

# Post labels
DYN_MAP = {
    '唐代': ('唐', '隋唐'), '唐': ('唐', '隋唐'),
    '隋代': ('隋', '隋唐'), '隋': ('隋', '隋唐'),
    '五代': ('五代', '五代'), '五代十国': ('五代', '五代'),
    '宋代': ('宋', '宋'), '宋': ('宋', '宋'),
    '金朝': ('金', '金元'), '金': ('金', '金元'), '辽': ('辽', '金元'), '辽朝': ('辽', '金元'), '元代': ('元', '金元'), '元': ('元', '金元'),
    '明代': ('明', '明'), '明': ('明', '明'),
    '清代': ('清', '清'), '清': ('清', '清'),
    '先秦': ('先秦', '先秦'), '春秋': ('先秦', '先秦'), '战国': ('先秦', '先秦'),
    '两汉': ('汉', '两汉'), '汉代': ('汉', '两汉'), '西汉': ('西汉', '两汉'), '东汉': ('东汉', '两汉'), '汉': ('汉', '两汉'), '汉乐府': ('汉', '两汉'),
    '魏晋': ('魏晋', '魏晋南北朝'), '三国': ('三国', '魏晋南北朝'), '南北朝': ('南北朝', '魏晋南北朝'), '南朝': ('南北朝', '魏晋南北朝'), '北朝': ('南北朝', '魏晋南北朝'),
    '近代': ('近代', '近现代'), '现代': ('现代', '近现代'), '当代': ('当代', '近现代'), '近现代': ('近现代', '近现代'),
    '未知': ('古', '先秦'),
}

def clean_themes(tags):
    out = []
    for t in tags or []:
        if t in THEME_MAP:
            m = THEME_MAP[t]
            if m not in out:
                out.append(m)
    priority = ['爱国', '送别', '山水', '田园', '爱情', '相思', '思乡', '咏月', '梅花', '咏物', '边塞', '怀古', '励志', '哲理', '羁旅', '闺怨', '悼亡', '春景', '秋思', '友情', '读书', '惜时', '豪放', '婉约', '讽喻', '宴饮', '闲适', '隐逸', '节日', '中秋', '战争', '写景', '咏花']
    out_sorted = sorted(out, key=lambda x: priority.index(x) if x in priority else 99)
    if not out_sorted:
        out_sorted = ['咏怀']
    return out_sorted[:4]

def tier_of_rank(r):
    if r <= 100:
        return '家喻户晓'
    if r <= 300:
        return '耳熟能详'
    if r <= 600:
        return '脍炙人口'
    return '为人称道'

final_poems = []
def clean_display_final_text(raw_t):
    lines = []
    for ln in raw_t.split('\n'):
        ln = re.sub(r'¤+(?=\s*$)', '。', ln)
        ln = ln.replace('¤', '').replace('?', '？').replace('!', '！')
        ln = ln.replace('𪩘', '巘')
        lines.append(ln)
    return '\n'.join(lines).strip()

for rank_idx, p in enumerate(selected, start=1):
    T = clean_display_final_text(p['text'])
    u16_prefix = [0] * (len(T) + 1)
    cnt_u = 0
    for i, ch in enumerate(T):
        u16_prefix[i] = cnt_u
        cnt_u += 2 if ord(ch) > 0xFFFF else 1
    u16_prefix[len(T)] = cnt_u

    qs_out = []
    for q in p['qs']:
        # Re-align exact quote to canonical text so spans & quote verbatim-consistent
        al = align_quote_to_text(q['t'], T)
        if not al['ok']:
            continue
        spans_cp = al['spans']
        valid_sp = []
        for s, e in spans_cp:
            if 0 <= s < e <= len(T) and '\n' not in T[s:e]:
                valid_sp.append([s, e])
        valid_sp.sort(key=lambda x: x[0])
        merged = []
        for a, b in valid_sp:
            if merged and a <= merged[-1][1] + 1 and b - merged[-1][0] <= 90 and '\n' not in T[merged[-1][1]:b]:
                merged[-1][1] = max(merged[-1][1], b)
            else:
                merged.append([a, b])
        qs_out.append({
            't': al['quote'],
            's': [[u16_prefix[a], u16_prefix[b]] for a, b in merged],
            'juv': q.get('juv') or '',
        })
        if len(qs_out) >= 3:
            break
    if not qs_out:
        raise RuntimeError(f'No valid spans for {p["title"]}')

    tags = p['tags']
    genre = '词' if is_ci_genre(p['title'], tags, T, p['h'], p.get('dynasty') or '') else '诗'
    form = compute_form_label(p['title'], genre, tags, T, p['h'])
    dy_short, era = DYN_MAP.get(p['dynasty'], (p['dynasty'] or '古', '近现代'))

    # 作者中有「欧阳修/朱淑真」并列存疑署名：显示第一位，余者保留在别名检索串
    author_disp = p['author']
    aliases = list(p['aliases'] or [])
    if '/' in author_disp or '／' in author_disp:
        parts_au = re.split(r'[/／]', author_disp)
        author_disp = parts_au[0].strip()
        aliases.append(p['author'])

    colls = []
    if p['school']:
        colls.append(p['school'] + '必背')
    if p['is_tang300'] or '唐诗三百首' in tags:
        colls.append('唐诗三百首')
        p['is_tang300'] = True
    if p['is_song300'] or '宋词三百首' in tags:
        colls.append('宋词三百首')
        p['is_song300'] = True
    if 'tag:千家诗' in HASH_PATHS[p['h']] or '千家诗' in tags or any('千家诗' in HASH_PATHS[mh] for mh in p['member_hs'] if 'tag:千家诗' in HASH_PATHS[mh]):
        colls.append('千家诗')
    if '诗经' in tags:
        colls.append('诗经')
    if '楚辞' in tags:
        colls.append('楚辞')

    colls = list(dict.fromkeys(colls))
    sr = p['qs'][0].get('s_rank')
    strong_line = (sr is not None and sr <= 2300) or (p['qs'][0].get('A', 0) >= 680)
    is_gem = (p['school'] is None) and (not p['is_tang300']) and (not p['is_song300']) and strong_line

    entry_uid = p['h'] if not p.get('is_from_group_sub') else f"{p['h']}_sub{rank_idx}"
    final_poems.append({
        'r': rank_idx,
        'vol': (rank_idx - 1) // 100 + 1,
        'id': entry_uid,
        'title': p['title'],
        'aliases': list(dict.fromkeys(a for a in aliases if a != p['title']))[:5],
        'author': author_disp,
        'dynasty': dy_short,
        'era': era,
        'genre': genre,
        'form': form,
        'preface': p.get('preface') or '',
        'quote': qs_out[0]['t'],
        'spans': qs_out[0]['s'],
        'qs': qs_out,
        'text': T,
        'u16len': cnt_u,
        'tags': clean_themes(tags),
        'collections': colls[:4],
        'allCollections': colls,
        'school': p['school'],
        'gem': is_gem,
        'tier': tier_of_rank(rank_idx),
        'sRank': sr if sr is not None else 0,
        'src': p['url'],
        'juv': qs_out[0].get('juv') or '',
    })

# 附加异文检索句（如底本「竹径通幽处」附检索句「曲径通幽处」），仅用于搜索命中，不作卡片代表句展示
all_anchor_raw_by_au = collections.defaultdict(list)
for ai, (aq, aau, ati, aband) in enumerate(ANCHORS):
    if aband in (0, 1, 2, 3, 4) and ati not in BAD_ANCHOR_TITLES:
        all_anchor_raw_by_au[aau].append(aq)

for fp in final_poems:
    T = fp['text']
    au0 = fp['author']
    cand_strs = []
    # From candidate quotes attached to original hash + anchors of this author
    orig_h = str(fp['id']).split('_sub')[0]
    for it in (target_cq.get(orig_h) or {}).get('q') or []:
        cand_strs.append(it.get('q') or '')
    cand_strs.extend(all_anchor_raw_by_au.get(au0, [])[:400])
    # Also SENTS of same author top entries for variants
    seen_a = set(norm_loose(q['t']) for q in fp['qs'])
    seen_a.add(norm_loose(fp['quote']))
    alts = []
    for cs in cand_strs:
        cs_n = norm_loose(cs)
        if len(cs_n) < 5 or cs_n in seen_a:
            continue
        al = align_quote_to_text(cs, T, min_coverage=0.83)
        if al['ok'] and al['coverage'] >= 0.85 and cs_n not in seen_a:
            seen_a.add(cs_n)
            alts.append(cs)
            if len(alts) >= 5:
                break
    fp['alt'] = alts

# Tasteful disambiguation when the exact same numbered-group title maps to genuinely distinct poems
ta_groups = collections.defaultdict(list)
for fp in final_poems:
    ta_groups[(fp['author'], fp['title'])].append(fp)
for (au_k, ti_k), arr in ta_groups.items():
    if len(arr) > 1 and re.search(r'[' + CN_RE + r']首·其', ti_k):
        for fp in arr:
            base_t = re.sub(r'[' + CN_RE + r']首·其[' + CN_RE + r']$', '', ti_k)
            first_clause = re.split(r'[，。！？；、\n]', fp['text'])[0].strip()
            first_clause = re.sub(r'\s+', '', first_clause)[:10]
            nt = f'{base_t}·{first_clause}' if first_clause else ti_k
            if nt != fp['title']:
                fp['aliases'] = list(dict.fromkeys([fp['title']] + fp['aliases']))[:5]
                fp['title'] = nt

# Integrity & quality assertions
assert len(final_poems) == 1000
assert [p['r'] for p in final_poems] == list(range(1, 1001))
quote_seen = set()
for p in final_poems:
    qn = norm_loose(p['quote'])
    assert qn not in quote_seen, f'duplicate headline quote at {p["r"]}: {p["quote"]}'
    quote_seen.add(qn)
    T = p['text']
    b = T.encode('utf-16-le')
    prev_e = -1
    hl = ''
    for s, e in p['spans']:
        assert 0 <= s < e <= p['u16len'] and s >= prev_e, f'Bad span rank {p["r"]}'
        prev_e = e
        seg = b[s*2:e*2].decode('utf-16-le')
        assert '\n' not in seg, f'Span crosses newline rank {p["r"]}'
        hl += seg
    hn = norm_loose(hl)
    qnn = norm_loose(p['quote'])
    assert hn and (hn in qnn or qnn in hn or line_match_quality(p['quote'], hn) >= 0.92), f'Highlight mismatch r={p["r"]}: q={p["quote"]!r} hl={hl!r}'
    # Never dangling punctuation at quote start/end
    assert p['quote'][0] not in '，。！？、；：' and p['quote'][-1] not in '，、；：', f'Dangling punct at rank {p["r"]}: {p["quote"]!r}'

# Check forbidden prose/cifu/qu/duilian examples
forbidden = ['落霞与孤鹜', '先天下之忧', '后天下之乐', '山不在高', '苔痕上阶绿', '枯藤老树昏鸦', '悟已往之不谏',
             '翩若惊鸿', '惟江上之清风', '醉翁之意不在酒', '出淤泥而不染', '学而不思则罔', '君子坦荡荡', '道可道非常道']
for fq in forbidden:
    m = [p['r'] for p in final_poems if fq in p['quote']]
    assert not m, f'Forbidden non-poetry quote in list: {fq} at {m}'

stats = {
    'count': len(final_poems),
    'authors': len(set(p['author'] for p in final_poems)),
    'genres': dict(collections.Counter(p['genre'] for p in final_poems)),
    'forms': dict(collections.Counter(p['form'] for p in final_poems)),
    'eras': {k: sum(1 for p in final_poems if p['era'] == k) for k in ['先秦', '两汉', '魏晋南北朝', '隋唐', '五代', '宋', '金元', '明', '清', '近现代']},
    'school': dict(collections.Counter(p['school'] for p in final_poems if p['school'])),
    'gems': sum(1 for p in final_poems if p['gem']),
    'anthologies': {
        '唐诗三百首': sum(1 for p in final_poems if '唐诗三百首' in p['allCollections']),
        '宋词三百首': sum(1 for p in final_poems if '宋词三百首' in p['allCollections']),
        '千家诗': sum(1 for p in final_poems if '千家诗' in p['allCollections']),
        '诗经': sum(1 for p in final_poems if '诗经' in p['allCollections']),
        '楚辞': sum(1 for p in final_poems if '楚辞' in p['allCollections']),
    },
}

meta_out = {
    'title': '千首名篇',
    'subtitle': '中国知名度最高的一千首诗词 · 以代表名句知名度为序',
    'count': 1000,
    'updated': '2026-12-23',
    'stats': stats,
}
obj = {'meta': meta_out, 'poems': final_poems}
(DATA_DIR / 'poems.json').write_text(json.dumps(obj, ensure_ascii=False, indent=1), encoding='utf-8')
js_payload = 'window.POEMS_DATA = ' + json.dumps(obj, ensure_ascii=False, separators=(',', ':')) + ';\n'
(DATA_DIR / 'poems.js').write_text(js_payload, encoding='utf-8')

print('STATS:', json.dumps(stats, ensure_ascii=False, indent=2))
lines = [f"{p['r']:4d} [{p['dynasty']}|{p['form']}|{p['genre']}] {p['author']}《{p['title']}》 | {p['quote'].replace(chr(10),' / ')} | {'GEM' if p['gem'] else ''} sR={p['sRank']}" for p in final_poems]
(WORK / 'review_1000.txt').write_text('\n'.join(lines), encoding='utf-8')
print('Wrote data/poems.json & data/poems.js:', round(len(js_payload.encode('utf-8'))/1024, 1), 'KB, elapsed:', round(time.time() - t0, 1), 's')
