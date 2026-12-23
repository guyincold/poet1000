# -*- coding: utf-8 -*-
import os, re, json, time, hashlib, pathlib, urllib.parse, concurrent.futures, collections, sys

sys.path.insert(0, str(pathlib.Path(__file__).parent))
from anchor_lines import ANCHORS
from lxml import html as LH

TEMP = pathlib.Path(os.environ['TEMP'])
CACHE = TEMP / 'poet_cache' / 'astr'
CACHE.mkdir(parents=True, exist_ok=True)
WORK = pathlib.Path('data_work')
WORK.mkdir(exist_ok=True)
UA = 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36'
BASE = 'https://www.guwendao.net'

sraw = (TEMP / 'chinese-gushiwen/sentence/sentence1-10000.json').read_text(encoding='utf-8').strip()
SENTS = [json.loads(l) for l in sraw.splitlines() if l.strip()]

NON_POET_AUTHORS = {
    '荀子', '孔子', '孟子', '庄子', '墨子', '老子', '韩非子', '韩非', '左丘明', '司马迁', '班固', '范晔',
    '陈寿', '司马光', '刘向', '刘安', '吕不韦', '列子', '列御寇', '管子', '管仲', '商鞅', '鬼谷', '鬼谷子',
    '孙武', '孙膑', '尉缭', '吴起', '贾谊', '晁错', '董仲舒', '扬雄', '王充', '王弼', '郭象', '葛洪',
    '颜之推', '刘勰', '钟嵘', '司空图', '严羽', '张岱', '张潮', '洪应明', '陈继儒', '吕坤', '王永彬', '金缨',
    '曾国藩', '张英', '张廷玉', '王守仁', '王阳明', '朱熹', '程颢', '程颐', '周敦颐', '张载', '陆九渊',
    '李渔', '李汝珍', '兰陵笑笑生', '罗贯中', '施耐庵', '吴承恩', '冯梦龙', '凌濛初', '吴敬梓', '蒲松龄',
    '纪昀', '刘鹗', '吴趼人', '李宝嘉', '曾朴', '石玉昆', '俞万春', '文康', '魏秀仁', '陈森', '韩邦庆',
    '王实甫', '汤显祖', '洪昇', '孔尚任', '关汉卿', '马致远', '白朴', '郑光祖', '张可久', '乔吉', '徐再思',
    '张养浩', '贯云石', '睢景臣', '钟嗣成', '高明', '沈璟', '梁辰鱼', '李开先', '屠隆', '梅鼎祚',
    '孟子及其弟子', '孔子及其弟子', '荀子及其弟子', '庄子及其弟子', '墨子及其弟子', '左丘明',
    '司马相如',  # 司马相如《子虚赋》《上林赋》非诗，但《凤求凰》是诗！不要全局排除司马相如
}
NON_POET_AUTHORS.discard('司马相如')
# 司马相如 / 卓文君 / 屈原 / 宋玉: 宋玉 mostly 赋/文, exclude 宋玉 from top-author crawl except anchors
NON_POET_AUTHORS.update(['宋玉', '晁错', '枚乘', '邹阳', '东方朔', '扬雄', '班固', '张衡', '蔡邕', '王粲'])  # 王粲《登楼赋》非诗，《七哀诗》是诗! remove 王粲
NON_POET_AUTHORS.discard('王粲')
NON_POET_AUTHORS.discard('曹操')  # safety

# Count sentences per author
au_cnt = collections.Counter()
for s in SENTS:
    m = re.match(r'^([^《]+)《', s['from'])
    if m:
        a = m.group(1).strip()
        au_cnt[a] += 1

# Rank authors by sentence count, filter non-poets
ordered_authors = [a for a, _ in au_cnt.most_common(500) if a not in NON_POET_AUTHORS and len(a) <= 8]

# Add all anchor authors & curated famous poets explicitly
extra_authors = [a[1] for a in ANCHORS if a[1] and a[1] not in NON_POET_AUTHORS]
extra_authors += [
    '李白', '杜甫', '苏轼', '王维', '白居易', '李商隐', '辛弃疾', '陆游', '李清照', '纳兰性德', '李煜', '刘禹锡',
    '杜牧', '李贺', '王安石', '孟浩然', '柳宗元', '韩愈', '岑参', '高适', '王昌龄', '王勃', '骆宾王', '贺知章',
    '王之涣', '王湾', '常建', '张继', '韦应物', '刘长卿', '贾岛', '孟郊', '元稹', '张籍', '朱庆馀', '张祜',
    '温庭筠', '韦庄', '晏殊', '晏几道', '欧阳修', '柳永', '秦观', '秦观', '苏轼', '周邦彦', '贺铸', '张先',
    '宋祁', '范仲淹', '岳飞', '朱熹', '杨万里', '范成大', '叶绍翁', '林升', '卢钺', '卢梅坡', '林逋', '苏麟',
    '张若虚', '陈子昂', '张九龄', '宋之问', '沈佺期', '杜审言', '刘方平', '顾况', '卢纶', '李益', '王建',
    '曹植', '曹操', '曹丕', '陶渊明', '谢灵运', '谢朓', '鲍照', '庾信', '阮籍', '嵇康', '刘桢', '徐干', '王粲',
    '左思', '陆机', '潘岳', '张协', '郭璞', '颜延之', '谢庄', '江淹', '阴铿', '何逊', '吴均', '王籍',
    '王翰', '张旭', '刘希夷', '崔颢', '祖咏', '綦毋潜', '储光羲', '王昌龄', '王翰', '崔护', '戎昱', '戴叔伦',
    '韦庄', '杜荀鹤', '罗隐', '郑谷', '韩偓', '吴融', '司空图', '齐己', '贯休', '杜光庭', '花蕊夫人',
    '冯延巳', '李璟', '牛希济', '顾夐', '欧阳炯', '鹿虔扆', '和凝', '张泌', '皇甫松', '薛昭蕴',
    '葛立方', '叶梦得', '朱敦儒', '张元干', '张孝祥', '陈与义', '陈亮', '刘克庄', '姜夔', '吴文英', '史达祖',
    '蒋捷', '周密', '王沂孙', '张炎', '文天祥', '谢枋得', '林景熙', '汪元量', '郑思肖', '刘辰翁', '王清惠',
    '赵翼', '黄景仁', '龚自珍', '郑燮', '王士祯', '王士禛', '查慎行', '厉鹗', '钱起', '翁卷', '赵师秀', '徐照', '徐玑',
    '赵汝愚', '陈师道', '陈与义', '吕本中', '曾几', '张耒', '晁补之', '晁冲之', '陈师道', '秦观', '苏洵',
    '苏辙', '曾巩', '司马光', '王令', '孔平仲', '张俞', '梅尧臣', '苏舜钦', '刘敞', '文同', '道潜', '惠洪',
    '陆游', '刘过', '严仁', '赵长卿', '康与之', '鲁逸仲', '朱淑真', '李清照', '吴激', '蔡松年', '元好问',
    '萨都剌', '虞集', '杨载', '揭傒斯', '黄溍', '柳贯', '吴莱', '倪瓒', '高启', '杨基', '徐贲', '刘基',
    '宋濂', '方孝孺', '解缙', '杨士奇', '李东阳', '李梦阳', '何景明', '徐祯卿', '边贡', '康海', '王九思',
    '王世贞', '李攀龙', '谢榛', '宗臣', '梁有誉', '徐中行', '吴国伦', '归有光', '唐顺之', '王慎中',
    '戚继光', '俞大猷', '海瑞', '汤显祖', '袁宏道', '袁宗道', '袁中道', '钟惺', '谭元春', '刘侗',
    '陈子龙', '夏完淳', '钱谦益', '吴伟业', '王夫之', '黄宗羲', '顾炎武', '屈大均', '陈恭尹', '梁佩兰',
    '施闰章', '宋琬', '朱彝尊', '陈维崧', '王士祯', '查嗣庭', '沈德潜', '袁枚', '蒋士铨', '翁方纲',
    '张问陶', '黎简', '宋湘', '黄遵宪', '康有为', '梁启超', '丘逢甲', '夏曾佑', '陈三立', '郑孝胥',
    '陈衍', '沈曾植', '俞明震', '易顺鼎', '樊增祥', '王闿运', '张之洞', '李鸿章', '左宗棠', '张佩纶',
    '秋瑾', '鲁迅', '毛泽东', '陈毅', '谭嗣同', '吉鸿昌', '林则徐', '于谦', '戚继光', '唐寅', '杨慎',
    '徐渭', '李梦阳', '何景明', '唐温如', '唐珙', '志南', '道潜', '惠能', '黄蘖禅师', '王梵志', '寒山',
    '拾得', '皎然', '灵澈', '贯休', '齐己', '杜荀鹤', '张谓', '苏雪林', '陈淑兰', '贺双卿', '顾太清',
    '吴藻', '徐灿', '柳如是', '李香君', '董小宛', '卞玉京', '陈圆圆', '叶小鸾', '商景兰', '沈宜修',
    '江映涟', '熊琏', '席佩兰', '骆绮兰', '孙云凤', '关锳', '赵庆熺', '项鸿祚', '蒋春霖', '姚燮',
    '贝青乔', '金和', '王拯', '龙启瑞', '祁寯藻', '程恩泽', '何绍基', '郑珍', '莫友芝', '曾国藩',
    '张裕钊', '吴汝纶', '薛福成', '林纾', '严复', '王韬', '冯桂芬', '洪仁玕', '洪秀全', '杨秀清',
    '石达开', '陈玉成', '李秀成', '张宗禹', '张炳南',
]
# Clean dedup keep order
seen = set()
authors = []
for a in ordered_authors[:380] + extra_authors:
    a = a.strip()
    if not a or a in seen or a in NON_POET_AUTHORS or len(a) > 8 or '弟子' in a or '学派' in a:
        continue
    # remove obvious 小说/曲 authors when listed
    if a in NON_POET_AUTHORS:
        continue
    seen.add(a)
    authors.append(a)

print('Authors to fetch top lines for:', len(authors))

TOP60 = set([
    '李白', '杜甫', '苏轼', '王维', '白居易', '李商隐', '辛弃疾', '陆游', '李清照', '纳兰性德',
    '李煜', '刘禹锡', '杜牧', '李贺', '王安石', '孟浩然', '柳宗元', '韩愈', '岑参', '高适',
    '王昌龄', '王勃', '秦观', '晏殊', '晏几道', '欧阳修', '柳永', '温庭筠', '韦庄', '毛泽东',
    '鲁迅', '陶渊明', '曹植', '曹操', '屈原', '李白', '姜夔', '周邦彦', '张先', '贺铸',
    '黄庭坚', '陈与义', '杨万里', '朱熹', '范成大', '岳飞', '文天祥', '唐寅', '杨慎', '龚自珍',
    '秋瑾', '谭嗣同', '陈毅', '张九龄', '张继', '韦应物', '刘长卿', '贾岛', '孟郊', '元稹',
])

def cache_key(url):
    return hashlib.sha1(url.encode('utf-8')).hexdigest()

def fetch_one(url):
    fp = CACHE / (cache_key(url) + '.html')
    if fp.exists() and fp.stat().st_size > 2000:
        txt = fp.read_text(encoding='utf-8', errors='replace')
        if '推荐名句' not in (re.search(r'<title>(.*?)</title>', txt).group(1) if re.search(r'<title>(.*?)</title>', txt) else ''):
            return txt, True
        # still valid if it's a real author page? Check for juv links
        if '/mingju/juv_' in txt:
            return txt, True
        return txt, True
    out = CACHE / (cache_key(url) + '.part')
    for attempt in range(3):
        subprocess.run(['curl.exe', '-sS', '-L', '--max-time', '25', '-A', UA, url, '-o', str(out)], capture_output=True)
        if out.exists() and out.stat().st_size > 1000:
            txt = out.read_text(encoding='utf-8', errors='replace')
            out.replace(fp)
            return txt, False
        time.sleep(1.0 * (attempt + 1))
    return '', False

import subprocess

def parse_astr_page(raw, expected_author):
    doc = LH.fromstring(raw)
    title = ''.join(doc.xpath('//title/text()')).strip()
    # Validate this is the author's page, not fallback 推荐名句
    if title.startswith('推荐名句') and expected_author not in title:
        return [], title, False
    out = []
    seen_juv = set()
    for cont in doc.xpath('//div[contains(@class, "cont")]'):
        juv_a = None
        for a in cont.xpath('.//a[contains(@href, "/mingju/juv_")]'):
            juv_a = a
            break
        if juv_a is None:
            continue
        juv_href = juv_a.get('href')
        if juv_href in seen_juv:
            continue
        seen_juv.add(juv_href)
        quote = re.sub(r'\s+', '', ''.join(juv_a.itertext())).strip()
        # unescape HTML entities handled by lxml
        shiwen_hash = None
        stitle = ''
        for a in cont.xpath('.//a[contains(@href, "shiwenv_")]'):
            m = re.search(r'shiwenv_([0-9a-f]+)\.aspx', a.get('href') or '')
            if m:
                shiwen_hash = m.group(1)
                stitle = ''.join(a.itertext()).strip()
                break
        # Also check guwen/bookv links (non-shiwen sources like 诗经? shijing on gushiwen is shiwenv)
        if not quote:
            continue
        out.append({
            'quote': quote,
            'juv': 'https://www.guwendao.net' + juv_href if juv_href.startswith('/') else juv_href,
            'hash': shiwen_hash,
            'stitle': stitle,
        })
    return out, title, True

tasks = []
for a in authors:
    tasks.append((a, 1))
    if a in TOP60:
        tasks.append((a, 2))

print('Total astr page requests:', len(tasks))
t0 = time.time()
page_results = {}
author_titles = {}
done = 0

def worker(task):
    a, p = task
    url = f'{BASE}/mingjus/default.aspx?{urllib.parse.urlencode({"astr": a, "page": p})}'
    raw, from_cache = fetch_one(url)
    time.sleep(0.28 if not from_cache else 0.02)
    if not raw:
        return a, p, [], ''
    items, title, valid = parse_astr_page(raw, a)
    for idx, it in enumerate(items):
        it['author_page'] = a
        it['page_num'] = p
        it['pos_in_page'] = idx + 1
        it['pos_overall'] = (p - 1) * 50 + (idx + 1)
    return a, p, (items if valid else []), title

with concurrent.futures.ThreadPoolExecutor(max_workers=3) as ex:
    futs = [ex.submit(worker, t) for t in tasks]
    for fut in concurrent.futures.as_completed(futs):
        a, p, items, title = fut.result()
        page_results[(a, p)] = items
        if p == 1:
            author_titles[a] = title
        done += 1
        if done % 40 == 0:
            print(f'progress {done}/{len(tasks)} elapsed {time.time()-t0:.0f}s', flush=True)

clean_results = {}
for a in authors:
    merged = []
    seen_juv = set()
    for p in (1, 2):
        for it in page_results.get((a, p), []):
            if it['juv'] in seen_juv:
                continue
            seen_juv.add(it['juv'])
            merged.append(it)
    for i, it in enumerate(merged):
        it['rank_in_author'] = i + 1
    if merged:
        clean_results[a] = merged

out_file = WORK / 'author_top_lines.json'
out_file.write_text(json.dumps(clean_results, ensure_ascii=False, indent=1), encoding='utf-8')
unique_hashes = set()
no_hash_count = 0
for items in clean_results.values():
    for it in items:
        if it.get('hash'):
            unique_hashes.add(it['hash'])
        else:
            no_hash_count += 1
print('Saved authors with lines:', len(clean_results), 'total lines:', sum(len(v) for v in clean_results.values()),
      'unique poem hashes:', len(unique_hashes), 'lines without shiwen hash:', no_hash_count,
      'elapsed:', round(time.time() - t0, 1))
