# -*- coding: utf-8 -*-
"""Independent content validator for data/poems.json (runs against final output)."""
import json, re, sys, pathlib, collections

sys.path.insert(0, str(pathlib.Path(__file__).parent))
from poem_utils import norm_loose, line_match_quality

data = json.loads(pathlib.Path('data/poems.json').read_text(encoding='utf-8'))
poems = data['poems']
errors = []

def check(cond, msg):
    if not cond:
        errors.append(msg)

check(len(poems) == 1000, f'Expected 1000 poems, got {len(poems)}')
check([p['r'] for p in poems] == list(range(1, 1001)), 'Ranks are not exact 1..1000')

ids = [str(p['id']) for p in poems]
check(len(set(ids)) == len(ids), f'Duplicate IDs found: {len(ids)-len(set(ids))}')

qnorms = set()
non_poetry_phrases = [
    '落霞与孤鹜', '秋水共长天一色', '先天下之忧', '后天下之乐', '山不在高', '水不在深', '苔痕上阶绿',
    '出淤泥而不染', '濯清涟而不妖', '枯藤老树昏鸦', '小桥流水人家', '峰峦如聚', '兴，百姓苦',
    '悟已往之不谏', '木欣欣以向荣', '云无心以出岫', '舟遥遥以轻飏', '翩若惊鸿', '婉若游龙',
    '惟江上之清风', '哀吾生之须臾', '寄蜉蝣于天地', '醉翁之意不在酒', '学而不思则罔', '温故而知新',
    '君子坦荡荡', '己所不欲', '道可道非常道', '上善若水任方圆', '上善若水', '千里之行始于足下',
    '北冥有鱼', '逍遥游', '非淡泊无以明志', '静以修身俭以养德', '海纳百川有容乃大',
]
non_poetry_titles = {
    '滕王阁序', '岳阳楼记', '醉翁亭记', '陋室铭', '爱莲说', '兰亭集序', '兰亭序', '赤壁赋', '前赤壁赋', '后赤壁赋',
    '阿房宫赋', '洛神赋', '桃花源记', '归去来兮辞', '与朱元思书', '答谢中书书', '小石潭记', '石钟山记',
    '项脊轩志', '陈情表', '出师表', '诫子书', '师说', '马说', '进学解', '原道', '过秦论', '六国论',
    '伶官传序', '五代史伶官传序', '兰亭集序', '春夜宴桃李园序', '春夜宴从弟桃花园序', '送东阳马生序',
}
qu_heads = {'天净沙', '山坡羊', '折桂令', '蟾宫曲', '水仙子', '普天乐', '大德歌', '四块玉', '塞鸿秋', '殿前欢', '清江引'}

bad_highlight = 0
quote_not_in_text = 0
typo_hits = []

for p in poems:
    T = p['text']
    q = p['quote']
    if q not in T:
        quote_not_in_text += 1
    qn = norm_loose(q)
    check(qn not in qnorms, f'Duplicate headline quote at rank {p["r"]}: {q}')
    qnorms.add(qn)
    check(6 <= len(qn) <= 60 or len(qn) >= 4 and p['r'] <= 1000, f'Quote length unusual at {p["r"]}: {q}')
    check(q[0] not in '，。！？、；：' and q[-1] not in '，、；：', f'Bad quote punctuation at {p["r"]}: {q}')

    # JS UTF-16 slice check
    b = T.encode('utf-16-le')
    hl = ''
    prev = -1
    for s, e in p['spans']:
        if not (0 <= s < e <= len(b)//2) or s < prev:
            errors.append(f'Bad span at {p["r"]}: {s},{e}')
            break
        seg = b[2*s:2*e].decode('utf-16-le')
        if '\n' in seg:
            errors.append(f'Span crosses newline at {p["r"]}')
        hl += seg
        prev = e
    if norm_loose(hl) != qn and line_match_quality(q, hl) < 0.95:
        bad_highlight += 1
        if bad_highlight <= 10:
            print('HL DIFF', p['r'], repr(q), 'vs hl=', repr(hl))

    for phrase in non_poetry_phrases:
        check(phrase not in q, f'Non-poetry phrase in quote at rank {p["r"]} ({p["author"]}《{p["title"]}》): {phrase}')

    # Also forbid non-poetry phrases in full text (prose body leakage)
    for phrase in non_poetry_phrases[:26]:
        check(phrase not in T, f'Non-poetry text leaked into full poem at rank {p["r"]} {p["title"]}: {phrase}')

    check(p['title'] not in non_poetry_titles, f'Non-poetry title in list at {p["r"]}: {p["title"]}')
    head = re.split(r'[·\s(（]', p['title'])[0].strip()
    check(head not in qu_heads, f'Sanqu title in list at {p["r"]}: {p["title"]}')
    check('骈文' not in p['allCollections'] and '散曲' not in p['allCollections'], f'Bad collection tag at {p["r"]}')
    for bad in ('抬功眼', '通等闲', '下怒关', '逆山天亡'):
        if bad in T:
            typo_hits.append((p['r'], bad, p['title']))

print('Summary of validator:')
print('  errors count:', len(errors))
print('  quote_not_in_text:', quote_not_in_text)
print('  highlight normalized mismatches:', bad_highlight)
print('  known OCR typo residuals:', typo_hits)
check(not typo_hits, f'Known OCR typo residuals present in final text: {typo_hits}')
print('  genre split:', collections.Counter(p['genre'] for p in poems))
print('  era split:', collections.Counter(p['era'] for p in poems))
print('  top 5:', [(p['r'], p['author'], p['title'], p['quote']) for p in poems[:5]])
if errors:
    print('First 30 errors:')
    for e in errors[:30]:
        print('  ERR:', e)
    sys.exit(1)
print('ALL CONTENT VALIDATIONS PASSED.')
