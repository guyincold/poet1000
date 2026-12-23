# -*- coding: utf-8 -*-
"""Strict genre filter: only 诗 and 词 (including 诗经、楚辞、乐府、旧体诗与词), excluding 文、骈文、赋、序、铭、对联、散曲、戏曲、蒙学韵文、新诗与伪托诗."""
import re
import json
import os
import pathlib

TEMP = pathlib.Path(os.environ['TEMP'])

PROSE_TITLES = {
    '滕王阁序', '岳阳楼记', '醉翁亭记', '桃花源记', '陋室铭', '爱莲说', '兰亭集序', '兰亭序',
    '赤壁赋', '前赤壁赋', '后赤壁赋', '阿房宫赋', '秋声赋', '洛神赋', '别赋', '恨赋', '小石潭记',
    '三峡', '与朱元思书', '答谢中书书', '记承天寺夜游', '师说', '马说', '劝学', '逍遥游', '陈情表',
    '出师表', '报任安书', '廉颇蔺相如列传', '鸿门宴', '荆轲刺秦王', '曹刿论战', '邹忌讽齐王纳谏',
    '过秦论', '伶官传序', '五代史伶官传序', '六国论', '游褒禅山记', '石钟山记', '项脊轩志',
    '归去来兮辞', '归去来兮辞并序', '归去来兮辞·并序', '伤仲永', '五柳先生传', '送东阳马生序',
    '核舟记', '狼', '口技', '扁鹊见蔡桓公', '愚公移山', '论语十二章', '《论语》十二章', '论语',
    '孟子', '孟子三章', '得道多助，失道寡助', '富贵不能淫', '生于忧患，死于安乐', '鱼我所欲也',
    '大学之道', '人皆有不忍之心', '兼爱', '老子四章', '五石之瓠', '北冥有鱼', '庄子与惠子游于濠梁之上',
    '虽有嘉肴', '大道之行也', '孔子语录', '伯牙绝弦', '司马光', '守株待兔', '精卫填海',
    '王戎不取道旁李', '囊萤夜读', '铁杵成针', '古人谈读书', '自相矛盾', '杨氏之子', '两小儿辩日',
    '曹冲称象', '学弈', '咏雪', '陈太丘与友期行', '诫子书', '小圣施威降大圣', '穿井得一人', '杞人忧天',
    '孙权劝学', '卖油翁', '活板', '周亚夫军细柳', '湖心亭看雪', '陈涉世家', '陈涉世家(节选)',
    '唐雎不辱使命', '窦娥冤', '游园', '子路、曾皙、冉有、公西华侍坐', '齐桓晋文之事', '庖丁解牛',
    '烛之武退秦师', '谏逐客书', '与妻书', '促织', '谏太宗十思疏', '答司马谏议书', '登泰山记',
    '屈原列传', '苏武传', '过秦论(上篇)', '种树郭橐驼传', '祭十二郎文', '项羽之死', '方山子传',
    '大铁椎传', '狱中杂记', '陶庵梦忆序', '春夜宴从弟桃花园序', '游兰溪', '苦斋记', '过小孤山大孤山',
    '少年中国说', '少年中国说(节选)', '少年中国说（节选）', '对韵歌', '古对今', '人之初', '姓氏歌',
    '三字经', '百家姓', '千字文', '弟子规', '增广贤文', '声律启蒙', '笠翁对韵', '幼学琼林', '朱子家训',
    '名贤集', '女儿经', '太公家教', '急就篇', '道德经', '老子', '庄子', '荀子', '韩非子', '墨子',
    '礼记', '大学', '中庸', '尚书', '周易', '易传', '春秋', '左传', '国语', '战国策', '史记', '汉书',
    '后汉书', '三国志', '资治通鉴', '菜根谭', '围炉夜话', '小窗幽记', '格言联璧', '呻吟语',
    '鬼谷子', '管子', '列子', '商君书', '吕氏春秋', '淮南子', '孔子家语', '晏子春秋', '六韬',
    '孙子兵法', '孙膑兵法', '尉缭子', '吴子', '司马法', '三略', '文心雕龙',
    '稼说送张琥', '六一诗话', '人间词话', '诗品', '沧浪诗话', '随园诗话', '艺概',
    '书室联', '自题联', '题书室联', '春联', '对联', '格言联', '座右铭',
    '避暑录话', '送孟东野序', '送李愿归盘谷序', '原道', '原毁', '进学解', '讳辩', '争臣论',
    '祭鳄鱼文', '吊古战场文', '北山移文', '与陈伯之书', '芜城赋', '别赋', '恨赋', '春赋', '小园赋',
    '哀江南赋', '哀江南赋序', '月赋', '雪赋', '高唐赋', '神女赋', '登徒子好色赋', '风赋', '子虚赋',
    '上林赋', '长门赋', '大人赋', '羽猎赋', '甘泉赋', '二京赋', '西京赋', '东京赋', '南都赋',
    '三都赋', '蜀都赋', '吴都赋', '魏都赋', '江赋', '海赋', '洞箫赋', '琴赋', '鹏鸟赋', '鵩鸟赋',
    '吊屈原赋', '秋声赋', '前赤壁赋', '后赤壁赋', '木假山记', '喜雨亭记', '放鹤亭记', '黄州快哉亭记',
    '超然台记', '凌虚台记', '墨池记', '醒心亭记', '丰乐亭记', '真州东园记', '偃虹堤记', '相州昼锦堂记',
    '仁说', '驳复仇议', '桐叶封弟辨', '箕子碑', '吊魏武帝文', '辨奸论', '贾谊论', '晁错论', '留侯论',
    '范增论', '管仲论', '乐毅论', '蔺相如完璧归赵论', '豫让论', '司马季主论卜', '卖柑者言', '深虑论',
    '藏书', '报刘一丈书', '与陈道士书', '答李翊书', '答李秀才书', '答尉迟生书', '与于襄阳书',
    '与崔群书', '与孟尚书书', '与冯宿论文书', '送董邵南序', '送杨少尹序', '送王含秀才序', '送廖道士序',
    '送温处士赴河阳军序', '送石处士序', '送李愿归盘谷序', '送高闲上人序', '送孟东野序', '送窦从事序',
    '春夜宴桃李园序', '春夜宴诸从弟桃李园序', '桃李园序',
}

# Famous non-poems whose title may end in 记/传/辞 or be generic
NON_POETRY_EXACT_EXTRA = {
    '滕王阁序', '岳阳楼记', '醉翁亭记', '归去来兮辞', '兰亭集序', '兰亭序', '陋室铭', '爱莲说',
    '前出师表', '后出师表', '出师表', '陈情表', '谏逐客书', '报任安书', '答苏武书', '与宋元思书',
    '与朱元思书', '答谢中书书', '山中与裴秀才迪书', '孟襄阳集', '哀江南赋序', '北山移文', '与陈伯之书',
    '三月三日兰亭诗序', '桃花涧修禊诗序', '游斜川诗序', '清溪泛舟诗序', '春夜宴序', '重送钱起诗序',
    '六一诗话', '沧浪诗话', '人间词话', '乐府指迷', '词源', '词综', '随园诗话', '碧鸡漫志',
    '诫子书', '训俭示康', '谏水记闻', '涑水记闻', '答司马谏议书', '答曾公立书', '答王深甫书',
    '答曹植书', '与杨德祖书', '与吴质书', '与朝歌令吴质书', '报孙会宗书', '杨恽报孙会宗书',
    '寄欧阳舍人书', '赠黎安二生序', '送陈庭学序', '送天台陈庭学序', '送薛存义序', '送薛存义之任序',
    '梓人传', '种树郭橐驼传', '童区寄传', '捕蛇者说', '蝜蝂传', '临江之麋', '黔之驴', '永某氏之鼠',
    '三戒', '三戒并序', '蝜蝂传', '哀溺文', '招海贾文', '骂尸虫文', '憎王孙文', '惩咎赋', '梦归赋',
    '闵己赋', '佩韦赋', '解崇赋', '设渔者对智伯', '愚溪诗序', '愚溪对', '永州韦使君新堂记', '钴鉧潭记',
    '钴鉧潭西小丘记', '袁家渴记', '石渠记', '石涧记', '小石城山记', '始得西山宴游记', '永州八记',
    '左迁蓝关示侄孙湘序', '送齐皞下第序', '送牛堪序', '送辛子序', '赠崔复州序', '送浮屠文畅师序',
    '送文畅上人东游序', '送廖道士序', '送窦平事序', '送区册序', '送张道士序', '送灵师序',
    '长恨歌传', '莺莺传', '李娃传', '霍小玉传', '柳毅传', '南柯太守传', '枕中记', '离魂记',
    '任氏传', '谢小娥传', '昆仑奴', '聂隐娘', '红线', '虬髯客传', '会真记', '补江总白猿传',
    '高力士外传', '明皇杂录', '开元天宝遗事', '唐摭言', '登科记考', '容斋随笔', '梦溪笔谈',
    '东京梦华录', '武林旧事', '都城纪胜', '西湖老人繁胜录', '醉翁谈录', '清异录', '江淮异人录',
}

# Apocryphal / misattributed internet poems to exclude (伪托诗词)
APOCRYPHA_TITLES = {
    '清平乐·画堂晨起', '画堂晨起', '清平乐 画堂晨起',
}
APOCRYPHA_HASHES = {
    'dd1ce6896a44',  # 李白 清平乐·画堂晨起 (网络伪托)
}

PROSE_KEYWORDS_IN_TITLE = [
    '家训', '三字经', '弟子规', '千字文', '百家姓', '增广贤文', '声律启蒙', '笠翁对韵', '幼学琼林',
    '名贤集', '对联', '春联', '集句联', '联语', '楹联', '杂剧', '传奇·', '楔子', '宫调',
]

CHUCI_POEM_TITLES = {
    '离骚', '离骚（节选）', '离骚(节选)',
    '国殇', '九歌·国殇', '湘夫人', '九歌·湘夫人', '湘君', '九歌·湘君', '山鬼', '九歌·山鬼',
    '少司命', '九歌·少司命', '大司命', '九歌·大司命', '东君', '九歌·东君', '云中君', '九歌·云中君',
    '河伯', '九歌·河伯', '礼魂', '九歌·礼魂',
    '橘颂', '九章·橘颂', '涉江', '九章·涉江', '哀郢', '九章·哀郢', '怀沙', '九章·怀沙',
    '抽思', '九章·抽思', '思美人', '九章·思美人', '惜往日', '九章·惜往日', '悲回风', '九章·悲回风',
}

QU_PAI_CORE = {
    '天净沙', '山坡羊', '折桂令', '蟾宫曲', '水仙子', '大德歌', '四块玉', '凭阑人', '阳春曲', '喜春来',
    '殿前欢', '清江引', '塞鸿秋', '庆东原', '驻马听', '十二月', '尧民歌', '快活三', '鲍老儿', '耍孩儿',
    '骂玉郎', '采茶歌', '鹦鹉曲', '骤雨打新荷', '金字经', '胡十八', '叨叨令', '拨不断', '寿阳曲', '落梅风',
    '湘妃怨', '普天乐', '醉中天', '醉太平', '一半儿', '寨儿令', '柳营曲', '小梁州', '醉高歌', '黑漆弩',
    '干荷叶', '梧叶儿', '夜行船', '乔木查', '青杏子', '挂枝儿', '端正好', '滚绣球', '倘秀才', '笑和尚',
    '白鹤子', '十二月过尧民歌', '般涉调', '哨遍套', '仙吕', '正宫', '南吕', '中吕', '越调', '双调',
}

# Known sanqu pieces with cipai that overlap ci-pai names: explicit author + title prefix pairs
EXPLICIT_SANQU_PAIRS = {
    ('张可久', '卖花声'), ('张可久', '人月圆'), ('张可久', '水仙子'), ('张可久', '折桂令'), ('张可久', '天净沙'),
    ('张可久', '沉醉东风'), ('张可久', '清江引'), ('张可久', '朝天子'), ('张可久', '红绣鞋'),
    ('徐再思', '折桂令'), ('徐再思', '蟾宫曲'), ('徐再思', '水仙子'), ('徐再思', '天净沙'), ('徐再思', '凭阑人'),
    ('徐再思', '阳春曲'), ('徐再思', '喜春来'), ('徐再思', '殿前欢'),
    ('马致远', '天净沙'), ('马致远', '寿阳曲'), ('马致远', '落梅风'), ('马致远', '四块玉'), ('马致远', '清江引'),
    ('马致远', '蟾宫曲'), ('马致远', '折桂令'), ('马致远', '拨不断'), ('马致远', '庆东原'), ('马致远', '夜行船'),
    ('白朴', '天净沙'), ('白朴', '阳春曲'), ('白朴', '寄生草'), ('白朴', '沉醉东风'), ('白朴', '庆东原'),
    ('白朴', '喜春来'), ('白朴', '得胜乐'), ('白朴', '驻马听'), ('白朴', '墙头马上'),
    ('关汉卿', '大德歌'), ('关汉卿', '四块玉'), ('关汉卿', '一枝花'), ('关汉卿', '南吕一枝花'), ('关汉卿', '双调乔牌儿'),
    ('关汉卿', '沉醉东风'), ('关汉卿', '碧玉箫'), ('关汉卿', '普天乐'), ('关汉卿', '谢天香'),
    ('乔吉', '折桂令'), ('乔吉', '蟾宫曲'), ('乔吉', '水仙子'), ('乔吉', '天净沙'), ('乔吉', '凭阑人'), ('乔吉', '卖花声'),
    ('乔吉', '殿前欢'), ('乔吉', '清江引'), ('乔吉', '满庭芳'), ('乔吉', '小桃红'),
    ('张养浩', '山坡羊'), ('张养浩', '折桂令'), ('张养浩', '水仙子'), ('张养浩', '朝天曲'), ('张养浩', '殿前欢'),
    ('张养浩', '庆东原'), ('张养浩', '沉醉东风'), ('张养浩', '喜春来'),
    ('贯云石', '水仙子'), ('贯云石', '折桂令'), ('贯云石', '小梁州'), ('贯云石', '清江引'), ('贯云石', '寿阳曲'),
    ('贯云石', '殿前欢'), ('贯云石', '红绣鞋'), ('贯云石', '塞鸿秋'),
    ('张鸣善', '普天乐'), ('张鸣善', '水仙子'), ('张鸣善', '折桂令'), ('张鸣善', '蟾宫曲'),
    ('查德卿', '蟾宫曲'), ('查德卿', '折桂令'), ('查德卿', '寄生草'), ('查德卿', '一半儿'), ('查德卿', '殿前欢'),
    ('赵孟頫', '后庭花'), ('刘时中', '山坡羊'), ('刘时中', '端正好'), ('睢景臣', '般涉调'),
    ('王实甫', '十二月过尧民歌'), ('王实甫', '十二月'), ('王实甫', '尧民歌'), ('王实甫', '西厢记'),
    ('汤式', '山坡羊'), ('汤式', '天净沙'), ('王磐', '朝天子'), ('冯惟敏', '沉醉东风'),
}

SANQU_AUTHORS_STRICT = {
    '关汉卿', '马致远', '白朴', '郑光祖', '张可久', '乔吉', '贯云石', '徐再思', '张养浩', '王和卿',
    '盍西村', '睢景臣', '钟嗣成', '曹德', '高克礼', '薛昂夫', '吴西逸', '李致远', '景元启', '查德卿',
    '周德清', '汪元亨', '兰楚芳', '张鸣善', '刘庭信', '汤式', '王磐', '康海', '王九思', '冯惟敏', '陈铎',
}


def is_prose_or_non_poetry(title, author, dynasty, tags, text, hash_id='', meta=None, cipai_set=None):
    """
    Returns (is_excluded: bool, reason: str).
    Strictly excludes prose, parallel prose, fu, inscriptions, prefaces, couplets, sanqu/drama, primers,
    modern free verse (新诗), apocrypha.
    `text` should be clean poem body without inline annotations.
    """
    meta = meta or {}
    cipai_set = cipai_set or set()
    tags = set(tags or [])
    t = (title or '').strip()
    au = (author or '').strip()
    dy = (dynasty or '').strip()
    parts = [x.strip() for x in re.split(r'[/／]', t)] + [t]
    is_chuci_title = any(re.sub(r'[（(]节选[)）]$', '', p.strip()) in CHUCI_POEM_TITLES for p in parts if p)

    # 1. Hard blacklists by hash
    if hash_id:
        if hash_id in meta.get('blacklist_hashes', set()) or hash_id in APOCRYPHA_HASHES:
            return True, 'blacklist_hash'
        if hash_id in meta.get('yuanqu_hashes', set()) or hash_id in meta.get('sanqu_hashes', set()):
            return True, 'yuanqu_hash'

    # 2. Hard non-poetry tags
    if tags & {'元曲三百首', '散曲', '元曲', '散曲精选'}:
        return True, 'qu_tag'
    if tags & {'对联'}:
        return True, 'couplet_tag'
    if tags & {'辞赋精选', '骈文', '铭文'} and not is_chuci_title:
        return True, 'fu_pian_tag'

    if tags & {'小学文言文', '初中文言文', '高中文言文', '文言文', '古文观止'}:
        # Allow 诗经、楚辞、乐府 poetic pieces mislabeled with 文言文 tag (e.g. 离骚), only if genuinely verse
        if tags & {'诗经', '楚辞', '乐府'} or is_chuci_title or str(title).startswith('诗经·'):
            pass
        else:
            return True, 'wenyan_tag'

    # 3. Explicit prose titles & structural suffixes on every title alias
    for p in parts:
        if not p:
            continue
        p_clean = re.sub(r'[（(]节选[)）]$', '', p).strip()
        p_norm = p.replace('（', '(').replace('）', ')')
        if p in APOCRYPHA_TITLES or p_clean in APOCRYPHA_TITLES:
            return True, 'apocrypha_title'
        if (p in PROSE_TITLES or p_clean in PROSE_TITLES or p in NON_POETRY_EXACT_EXTRA or p_clean in NON_POETRY_EXACT_EXTRA) and not is_chuci_title:
            # Guard: some poems share short name with prose titles — e.g. 曹植/李白 《咏雪》? 咏雪 excluded only as school prose;
            # Check: if tagged 诗经/楚辞/乐府 or 唐诗三百首 etc and text is clearly 4-line/8-line verse, override for non-exact-prose items
            hard_prose = p in ('滕王阁序', '岳阳楼记', '醉翁亭记', '陋室铭', '爱莲说', '兰亭集序', '兰亭序', '赤壁赋', '前赤壁赋', '后赤壁赋', '阿房宫赋', '洛神赋', '桃花源记', '归去来兮辞')
            if hard_prose or not (tags & {'唐诗三百首', '宋词三百首', '诗经', '楚辞', '乐府'} and p_clean in ('咏雪', '三峡', '狼', '劝学', '师说', '马说', '孟子', '大学', '中庸')):
                # 颜 真卿《劝学》 is poem and tagged 早教古诗100首/小学生必背 — do not block 劝学 if tags show poetry/anthology and text is 28 chars verse!
                if p_clean == '劝学' and len(re.sub(r'\W', '', text)) <= 32 and not (tags & {'高中文言文', '古文观止', '小学文言文', '初中文言文'}):
                    pass
                else:
                    return True, 'prose_title:' + p
        # 赋 ending (not 赋得...)
        if re.search(r'赋(·?并序)?$', p_clean) and not p_clean.endswith('赋得'):
            return True, 'fu_suffix'
        if p_clean.endswith('铭') or p_clean.endswith('箴'):
            return True, 'ming_suffix'
        if re.search(r'(?<!并)序$', p_clean):
            return True, 'xu_suffix'
        if re.search(r'(兮辞|去兮辞)(·?并序)?$', p_clean):
            return True, 'ci_fu_suffix'

    for kw in PROSE_KEYWORDS_IN_TITLE:
        if kw in t:
            return True, 'prose_kw:' + kw

    if t.startswith('杂剧') or t.startswith('传奇') or '〔' in t or '【' in t:
        return True, 'drama_bracket'
    # Avoid songs / modern lyrics
    if au in ('李叔同',) and ('送别' in t):
        return True, 'song_lyric'

    # 4. 曲 (散曲/戏曲) detection
    p0 = re.split(r'[·・\s(（/／]', t)[0].strip()
    cipai_head = t.split('·')[0].split('（')[0].split('(')[0].strip()

    if cipai_head in QU_PAI_CORE or p0 in QU_PAI_CORE:
        # Never exclude clearly Tang/Song ci poems that belong to 300 Tang / 300 Song or 词牌 lists unless in qu blacklist
        if (tags & {'唐诗三百首', '宋词三百首', '宋词精选'}) and hash_id not in meta.get('yuanqu_hashes', set()):
            pass
        elif cipai_head in cipai_set and dy in ('唐代', '五代', '宋代', '宋代', '辽', '金朝', '清代', '近代'):
            # e.g. 满庭芳/卖花声/人月圆 in cipai_set -> treat as ci unless explicitly sanqu pair
            if (au, cipai_head) in EXPLICIT_SANQU_PAIRS:
                return True, 'explicit_sanqu_pair'
        else:
            return True, 'qu_pai_core'

    if (au, cipai_head) in EXPLICIT_SANQU_PAIRS and (dy == '元代' or au in ('张养浩', '张可久', '乔吉', '徐再思', '关汉卿', '马致远', '白朴', '贯云石')):
        # 张可久《人月圆》/《满庭芳》 almost all are 曲 unless tagged 宋词 (张可久是元代散曲大家)
        if not (tags & {'宋词三百首', '宋词精选'}) or au in ('张可久', '乔吉', '徐再思', '张养浩'):
            return True, 'explicit_sanqu_pair'

    # 楚辞明确篇目跳过下面的曲/韵文节奏误判（含兮）
    if is_chuci_title:
        return False, ''

    # 5. 现代新诗 exclusion (allow 近现代旧体诗/词)
    if dy in ('现代', '当代', '近现代') or au in ('毛泽东', '鲁迅', '陈毅', '夏明翰', '吉鸿昌'):
        # Whitelist known 旧体诗词 authors
        old_style_modern_authors = {'毛泽东', '鲁迅', '陈毅', '夏明翰', '吉鸿昌', '郁达夫', '柳亚子', '苏曼殊', '于右任', '黄遵宪', '康有为', '梁启超', '秋瑾', '谭嗣同', '邹容', '陈去病', '高旭', '于右任', '林庚白', '聂绀弩', '胡风', '钱钟书'}
        if au not in old_style_modern_authors:
            # check verse regularity via normalized text without punctuation
            clauses = [re.sub(r'[^\u4e00-\u9fff]', '', x) for x in re.split(r'[，。！？；\n]', text or '')]
            cl_lens = [len(x) for x in clauses if len(x) >= 2]
            if cl_lens:
                avg_l = sum(cl_lens) / len(cl_lens)
                # If tagged 词牌/cipai or regular 诗, allow; else if free verse irregular -> exclude
                head_in_cipai = cipai_head in cipai_set
                regular_verse = sum(1 for L in cl_lens if 4 <= L <= 8) >= max(1, int(len(cl_lens) * 0.65))
                if not head_in_cipai and not regular_verse:
                    return True, 'modern_free_verse'
                if max(cl_lens, default=0) > 20 and not head_in_cipai:
                    return True, 'modern_free_verse_long'

    # 6. Verse form sanity for body (exclude pure prose paragraphs that slipped past title/tags)
    clean_t = re.sub(r'\s+', '', text or '')
    clean_t = re.sub(r'[，。！？、；：·…—－“”‘’"\'()（）]', '', clean_t)
    if len(clean_t) < 10:
        return True, 'too_short'

    # Prose rhythm test: many clauses with 也/矣/耳/焉/乎 or very uneven long clauses -> flag as prose_body
    prose_particles = len(re.findall(r'[也矣耳焉乎]', text or ''))
    if not (tags & {'诗经', '楚辞', '乐府'}) and prose_particles >= 5 and len(clean_t) < 300:
        return True, 'prose_particles'

    return False, ''


def load_filter_meta():
    work = pathlib.Path('data_work')
    meta = {}
    fp = work / 'school_and_filter_meta.json'
    if fp.exists():
        raw = json.loads(fp.read_text(encoding='utf-8'))
        meta['cipai'] = set(raw.get('cipai', []))
        meta['blacklist_hashes'] = set(raw.get('school_bad_hashes', []))
    else:
        meta['cipai'] = set()
        meta['blacklist_hashes'] = set()

    # Load school bad hashes directly from cache to be safe
    school_bad_titles = set()
    for name in ['xiaoxue', 'chuzhong', 'gaozhong']:
        sp = TEMP / 'poet_cache' / f'{name}.aspx.json'
        if sp.exists():
            pass

    tp_file = TEMP / 'poet_cache/tag_pages_compact.json'
    if not tp_file.exists():
        tp_file = TEMP / 'poet_cache/tag_pages.json'
    if tp_file.exists():
        tp = json.loads(tp_file.read_text(encoding='utf-8'))
        meta['yuanqu_hashes'] = set(tp.get('元曲三百首', [])) | set(tp.get('散曲', []))
    else:
        meta['yuanqu_hashes'] = set()
    meta['sanqu_hashes'] = set()
    meta['blacklist_hashes'] |= meta['yuanqu_hashes']
    meta['cipai_set'] = meta['cipai']
    return meta
