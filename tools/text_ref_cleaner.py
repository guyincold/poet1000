# -*- coding: utf-8 -*-
"""
Cross-check live guwendao text against clean local corpus snapshots (lark reviewed 1524, poems_all 214k, poems-db extra 4k).
Repairs small local OCR/substitution errors in live pages (e.g. 抬功眼->抬望眼, 通等闲->莫等闲) without altering line breaks.
"""
import gzip, json, re, os, sys, difflib, collections, pathlib

sys.path.insert(0, str(pathlib.Path(__file__).parent))
from poem_utils import clean_line_text, norm_loose, text_norm_loose, to_loose_char, PUNC_CHARS

TEMP = pathlib.Path(os.environ['TEMP'])

class TextRefCleaner:
    def __init__(self):
        self.refs = []  # dict: au, title, text, nc, lines, prio
        self.seen_ref = set()
        self.line8_index = collections.defaultdict(list)
        self.author_index = collections.defaultdict(list)

    def _add_ref(self, au, title, content_list, prio, tags=None, dyn=''):
        au_clean = (au or '').strip()
        if au_clean.startswith('诗经'):
            au_clean = '佚名'
        tags = [t for t in (tags or []) if isinstance(t, str) and '\ufffd' not in t]
        lines = []
        raw_list = content_list if isinstance(content_list, list) else [str(content_list)]
        for seg in raw_list:
            s = re.sub(r'<br\s*/?>', '\n', str(seg), flags=re.I)
            s = re.sub(r'</p\s*>|<p[^>]*>', '\n', s, flags=re.I)
            for sub in s.split('\n'):
                # skip version 2 blocks in reference
                cl = clean_line_text(sub)
                if cl:
                    lines.append(cl)
        if not lines:
            return
        # Keep only first version if text contains 版本 labels (already stripped, skip multi-version long concat by length sanity? Keep whole ref; similarity ratio guards)
        text = '\n'.join(lines)
        nc = text_norm_loose(text)
        if len(nc) < 12 or len(nc) > 6000:
            return
        key = (au_clean, nc)
        if key in self.seen_ref:
            return
        self.seen_ref.add(key)
        ridx = len(self.refs)
        self.refs.append({'au': au_clean, 'title': title or '', 'text': text, 'nc': nc, 'lines': lines, 'prio': prio, 'tags': tags, 'dyn': dyn or ''})
        self.author_index[au_clean].append(ridx)
        # index 8-char prefixes of each line (for fast matching even when later characters corrupted)
        prefixes = set()
        for ln in lines:
            nln = norm_loose(ln)
            if len(nln) >= 8:
                prefixes.add(nln[:8])
            elif len(nln) >= 5:
                prefixes.add(nln[:5])
        # Also index sliding 8-grams near start of body for poems where corruption is in first 8 chars
        for p in prefixes:
            self.line8_index[p].append(ridx)
        for k in range(0, min(len(nc), 40), 8):
            if k + 8 <= len(nc):
                self.line8_index[nc[k:k+8]].append(ridx)

    def load(self):
        # 1. lark reviewed (priority 3)
        lark_p = TEMP / 'chinese-poetry-annotated/app-data/poems.json'
        if lark_p.exists():
            lark = json.loads(lark_p.read_text(encoding='utf-8'))
            for o in lark:
                if o.get('genre') in ('诗', '词', None):
                    self._add_ref(o.get('author'), o.get('title'), o.get('content') or [], 3, (o.get('tags') or []) + (o.get('collections') or []), o.get('dynasty') or '')

        # 2. poems_all (priority 2)
        pa = TEMP / 'chinese-poetry-annotated/raw/poems_all.jsonl.gz'
        known_hash_nc = set()
        with gzip.open(pa, 'rt', encoding='utf-8') as f:
            for line in f:
                o = json.loads(line)
                self._add_ref(o.get('author'), o.get('title'), o.get('content') or [], 2, o.get('tags') or [], o.get('dynasty') or '')

        # 3. poems-db additional (priority 1)
        for fn in sorted((TEMP / 'poems-db').glob('poems[1-4].json')):
            with fn.open('r', encoding='utf-8') as f:
                for line in f:
                    # skip lines with huge 300k char novels? quick length check
                    if len(line) > 60000:
                        continue
                    try:
                        o = json.loads(line)
                    except Exception:
                        continue
                    self._add_ref(o.get('author'), o.get('name'), o.get('content') or [], 1, o.get('tags') or [], o.get('dynasty') or '')

        return self

    def find_best_ref(self, live_au, live_text):
        live_au = (live_au or '').strip()
        if live_au.startswith('诗经'):
            live_au = '佚名'
        live_nc = text_norm_loose(live_text)
        if len(live_nc) < 12:
            return None
        cand_ids = collections.Counter()
        # Use line8 index across all refs (covers cross-author & author alias differences)
        prefixes = set()
        lines = live_text.split('\n')
        for ln in lines:
            nln = text_norm_loose(ln)
            if len(nln) >= 8:
                prefixes.add(nln[:8])
        for k in range(0, min(len(live_nc), 40), 8):
            if k + 8 <= len(live_nc):
                prefixes.add(live_nc[k:k+8])
        for p in prefixes:
            for rid in self.line8_index.get(p, ()):
                # filter by author compat on hit
                cand_ids[rid] += 1
        # Also author index scan with cheap 8-char sliding seeds from live_nc
        au_rids = self.author_index.get(live_au, [])
        # limit direct scan if huge: use gram prefix hits first
        cand_list = [rid for rid, cnt in cand_ids.items() if cnt >= 1]
        # Include refs of same author sharing first 6 chars via filter
        l6 = live_nc[:6]
        for rid in au_rids[:4000]:
            r = self.refs[rid]
            if r['nc'][:6] == l6:
                cand_list.append(rid)
        cand_list = list(dict.fromkeys(cand_list))
        if not cand_list:
            return None

        best = None
        best_key = None
        for rid in cand_list:
            r = self.refs[rid]
            rnc = r['nc']
            lr = len(rnc) / max(1, len(live_nc))
            if lr < 0.35 or lr > 4.5:
                continue
            sm = difflib.SequenceMatcher(None, live_nc, rnc, autojunk=False)
            ratio = sm.ratio()
            cov_live = sum(m.size for m in sm.get_matching_blocks()) / max(1, len(live_nc))
            if ratio < 0.86 and cov_live < 0.88:
                continue
            key = (min(1.0, cov_live) * 0.6 + min(ratio, 1.0) * 0.4 + (0.012 if r['prio'] == 3 else 0), r['prio'])
            if best_key is None or key > best_key:
                best_key = key
                best = r
        return best

    def clean_live_text(self, live_au, live_text):
        """Return (cleaned_text, changed_char_count, matched_ref_ratio_or_0)."""
        ref = self.find_best_ref(live_au, live_text)
        if ref is None:
            return live_text, 0, 0.0

        # Map normalized live char positions -> original indices in live_text (skipping punctuation/whitespace)
        orig_pos = []
        live_nchars = []
        for i, ch in enumerate(live_text):
            if ch in PUNC_CHARS or ch.isspace() or ch in '\n\r':
                continue
            orig_pos.append(i)
            live_nchars.append(to_loose_char(ch))
        lnc = ''.join(live_nchars)
        rnc = ref['nc']

        sm = difflib.SequenceMatcher(None, lnc, rnc, autojunk=False)
        cov_live0 = sum(m.size for m in sm.get_matching_blocks()) / max(1, len(lnc))
        if sm.ratio() < 0.86 and cov_live0 < 0.88:
            return live_text, 0, sm.ratio()

        # Build list of (op, live_orig_start, live_orig_end, replacement_text_chars)
        ops = []
        replaced_chars = 0
        prev_tag = None
        prev_end_n = 0
        tags = sm.get_opcodes()

        for ti, (tag, i1, i2, j1, j2) in enumerate(tags):
            if tag == 'equal':
                continue
            # Surrounding equal context lengths (normalized chars) for safety
            left_eq = (tags[ti - 1][2] - tags[ti - 1][1]) if ti > 0 and tags[ti - 1][0] == 'equal' else 0
            right_eq = (tags[ti + 1][2] - tags[ti + 1][1]) if ti + 1 < len(tags) and tags[ti + 1][0] == 'equal' else 0
            min_side = min(left_eq, right_eq)
            lseg = lnc[i1:i2]
            rseg = rnc[j1:j2]
            # Only replace small local substitutions/indel in strong matching context
            cjk_l = bool(lseg) and all(ord(ch) > 0x7f and not ch.isspace() for ch in lseg)
            cjk_r = bool(rseg) and all('\u4e00' <= ch <= '\u9fff' for ch in rseg)
            if tag == 'replace' and cjk_l and cjk_r and len(lseg) == len(rseg) and len(lseg) <= 4 and (min_side >= 4 or (min_side >= 3 and len(lseg) <= 3 and left_eq + right_eq >= 9)):
                os_idx = orig_pos[i1]
                oe_idx = orig_pos[i2 - 1] + 1
                repl = rseg
                ops.append((os_idx, oe_idx, repl))
                replaced_chars += len(lseg)
            elif tag == 'delete' and 1 <= len(lseg) <= 2 and min_side >= 5 and all('\u4e00' <= ch <= '\u9fff' for ch in lseg):
                os_idx = orig_pos[i1]
                oe_idx = orig_pos[i2 - 1] + 1
                # delete the normalized chars (and no surrounding punct? remove just those char spans individually)
                ops.append((os_idx, oe_idx, ''))
                replaced_chars += len(lseg)
            elif tag == 'insert' and 1 <= len(rseg) <= 2 and min_side >= 5 and all('\u4e00' <= ch <= '\u9fff' for ch in rseg):
                # insert reference char(s) at original index corresponding to start of insertion point
                ins_orig = orig_pos[i1] if i1 < len(orig_pos) else len(live_text)
                # Place before punctuation? Insertion inside word context (between CJK chars) -> orig_pos[i1] is exact position of following CJK char
                ops.append((ins_orig, ins_orig, rseg))
                replaced_chars += len(rseg)

        max_allowed = max(6, int(len(lnc) * 0.06))
        if not ops or replaced_chars > max_allowed:
            return live_text, 0, sm.ratio()

        # Apply ops from right to left so indices stay valid; avoid overlapping ranges
        ops.sort(key=lambda x: (x[0], x[1]), reverse=True)
        accepted = []
        last_start = len(live_text) + 10
        for s, e, repl in ops:
            if e <= last_start or s == e and s <= last_start:
                # apply
                live_text = live_text[:s] + repl + live_text[e:]
                last_start = s
                accepted.append((s, e, repl))
            elif s == e == last_start:
                live_text = live_text[:s] + repl + live_text[e:]
                last_start = s
                accepted.append((s, e, repl))
        return live_text, replaced_chars, sm.ratio()

    def clean_and_enrich(self, live_au, live_text):
        """Return (clean_text, safe_ref_tags_list, ref_dynasty)."""
        ref = self.find_best_ref(live_au, live_text)
        if ref is None:
            return live_text, [], ''
        ct, chg, rat = self.clean_live_text(live_au, live_text)
        # Only borrow theme & anthology tags, never structural prose/组诗 tags
        SAFE_COLLS = {'唐诗三百首', '宋词三百首', '宋词精选', '千家诗', '古诗三百首', '古诗十九首',
                      '小学生必背古诗70首', '小学生必背古诗80首', '早教古诗100首', '乐府', '诗经', '楚辞'}
        THEME_OK = {'山水', '写山', '写水', '写景', '田园', '送别', '惜别', '思乡', '思念', '相思', '爱情', '闺怨', '悼亡',
                    '月亮', '月色', '梅花', '咏物', '咏花', '写花', '边塞', '战争', '怀古', '咏史', '咏史怀古', '爱国',
                    '忧国忧民', '励志', '哲理', '读书', '惜时', '友情', '怀人', '春天', '秋天', '悲秋', '秋思', '宴饮',
                    '饮酒', '羁旅', '讽喻', '讽刺', '豪放', '婉约', '隐逸', '归隐', '闲适', '中秋节', '中秋', '节日', '春节'}
        safe_tags = []
        for t in ref.get('tags') or []:
            if t in SAFE_COLLS or t in THEME_OK:
                if t not in safe_tags:
                    safe_tags.append(t)
        return ct, safe_tags, ref.get('dyn') or ''

if __name__ == '__main__':
    import time
    t0 = time.time()
    c = TextRefCleaner().load()
    print('loaded ref cleaner:', len(c.refs), 'refs, line8 keys', len(c.line8_index), 'in', round(time.time() - t0, 1), 's')
    live = json.loads(pathlib.Path('data_work/live_details.json').read_text(encoding='utf-8'))
    for h in ['19f9f352c186', '15cd220102d6']:
        d = live.get(h)
        if d:
            t, chg, rat = c.clean_live_text(d['author'], d['text'])
            print('===', h, d['title'], 'changed chars:', chg, 'ref ratio:', round(rat, 3))
            print(t[:300])
