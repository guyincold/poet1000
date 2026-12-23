# -*- coding: utf-8 -*-
"""Shared text cleaning, normalization, quote matching and highlight-span alignment."""
import re
import html as _html

PUNC_CHARS = set('，。！？、；：·…—－“”‘’"\'()（）[]【】《》〈〉「」『』～~-?!,.;:/' + '／|<> ')
PUNC_RE = re.compile(r'[\s　，。！？、；：·…—－“”‘’"\'\(\)（）\[\]《》〈〉【】〔〕「」『』~～?!,.;:\-<>/／|]', re.U)
TAG_STRIP_RE = re.compile(r'<[^>]+>')
PAREN_RE = re.compile(r'\([^()]*\)|（[^（）]*）')

# Conservative cross-edition common variants used ONLY for alignment comparison, never mutating display text
_VARIANT_TABLE = str.maketrans({
    '沈': '沉',
    '惟': '唯',
    '著': '着',
    '哪': '那',
})

def loose_char(ch):
    return _VARIANT_TABLE.get(ord(ch), ch) if isinstance(_VARIANT_TABLE, dict) else None

# str.maketrans returns dict keyed by ord
def to_loose_char(ch):
    return _VARIANT_TABLE.get(ord(ch), ch)

def clean_line_text(s):
    if not s:
        return ''
    s = s.replace('&nbsp;', ' ')
    s = _html.unescape(s)
    s = TAG_STRIP_RE.sub('', s)
    # Remove inline collation annotations like (一作：...) （通：...） (余 通：馀)
    for _ in range(3):
        s2 = PAREN_RE.sub('', s)
        if s2 == s:
            break
        s = s2
    # Unclosed annotation at end of a line
    s = re.sub(r'[（(][^（）()\n]{0,60}(?:一作|原作|通：|通“|亦作|版本)[^（）()\n]*$', '', s)
    # Remove trailing tags/labels such as （版本一）
    s = re.sub(r'^[　\s]+', '', s)
    return s.strip(' \t\r\n　')

def norm_chars(s):
    return PUNC_RE.sub('', clean_line_text(s) or (s or '') if s else '')

def norm_loose(s):
    s = clean_line_text(s) if s is not None else ''
    return ''.join(to_loose_char(ch) for ch in PUNC_RE.sub('', s or ''))

def text_norm_loose(text):
    """Normalize already-clean display text without re-stripping parentheses."""
    return ''.join(to_loose_char(ch) for ch in PUNC_RE.sub('', text or ''))

def split_clauses_norm(q):
    q_clean = clean_line_text(q)
    parts = re.split(r'[，。！？；\n\r]+', q_clean)
    return [text_norm_loose(p) for p in parts if text_norm_loose(p)]

def bounded_edit(a, b, max_d=2):
    la, lb = len(a), len(b)
    if abs(la - lb) > max_d:
        return max_d + 1
    prev = list(range(lb + 1))
    for i in range(1, la + 1):
        cur = [i] + [0] * lb
        row_min = i
        ca = a[i - 1]
        for j in range(1, lb + 1):
            v = min(prev[j] + 1, cur[j - 1] + 1, prev[j - 1] + (0 if ca == b[j - 1] else 1))
            cur[j] = v
            if v < row_min:
                row_min = v
        if row_min > max_d:
            return max_d + 1
        prev = cur
    return prev[lb]

def best_clause_window(cl, ntxt, start_from=0, end_limit=None):
    """Find best (pos, length, quality) for clause cl in ntxt within [start_from, end_limit)."""
    if end_limit is None:
        end_limit = len(ntxt)
    # Exact search inside bounds
    pos = ntxt.find(cl, start_from, end_limit)
    if pos >= 0:
        return pos, len(cl), 1.0
    L = len(cl)
    if L < 3:
        return -1, 0, 0.0
    max_d = 1 if L <= 7 else (2 if L <= 12 else 3)
    cand_starts = set()
    seed_offsets = [0, max(0, L // 2 - 1), max(0, L - 2)]
    seeds = [(off, cl[off:off + 2]) for off in seed_offsets]
    for off, sd in seeds:
        if not sd:
            continue
        s_search = start_from
        cnt = 0
        while cnt < 60:
            q = ntxt.find(sd, s_search, end_limit)
            if q < 0:
                break
            base = q - off
            for delta in (-2, -1, 0, 1, 2):
                s0 = base + delta
                if start_from <= s0 <= end_limit - max(2, L - max_d):
                    cand_starts.add(s0)
            s_search = q + 1
            cnt += 1
    best = None
    best_d = max_d + 1
    for s0 in sorted(cand_starts):
        for w in (L - 1, L, L + 1):
            if w < L - max_d:
                continue
            sub = ntxt[s0:s0 + w]
            if len(sub) != w:
                continue
            d = bounded_edit(cl, sub, max_d)
            if d <= max_d and d < best_d:
                best_d = d
                best = (s0, w)
                if d == 0:
                    break
        if best_d == 0:
            break
    if best is None:
        return -1, 0, 0.0
    return best[0], best[1], max(0.3, 1.0 - best_d / max(1, L) * 1.5)


def align_quote_to_text(quote, text, min_coverage=0.88):
    """
    Align a famous quote to clean display `text`.
    Returns dict:
      {'ok': bool, 'coverage': float, 'spans': [[s,e],...], 'quote': exact_substring_of_text}
    `spans` never cross newlines and never overlap.
    """
    if not quote or not text:
        return {'ok': False, 'coverage': 0.0, 'spans': [], 'quote': ''}

    # Build char mapping from loose-normalized chars -> original index in text
    orig_indices = []
    nchars = []
    for i, ch in enumerate(text):
        if ch in PUNC_CHARS or ch.isspace() or ch == '\n' or ch == '\r':
            continue
        orig_indices.append(i)
        nchars.append(to_loose_char(ch))
    ntxt = ''.join(nchars)
    qn = norm_loose(quote)
    if len(qn) < 3 or not ntxt:
        return {'ok': False, 'coverage': 0.0, 'spans': [], 'quote': ''}

    # Fast path: exact contiguous normalized match
    p_exact = ntxt.find(qn)
    if p_exact >= 0:
        n_start = p_exact
        n_end = p_exact + len(qn)  # exclusive in ntxt
        orig_s = orig_indices[n_start]
        orig_e = orig_indices[n_end - 1] + 1
        coverage = 1.0
        clause_bounds = [(n_start, n_end)]
    else:
        clauses = [c for c in split_clauses_norm(quote) if c]
        if not clauses:
            return {'ok': False, 'coverage': 0.0, 'spans': [], 'quote': ''}
        # Greedy ordered alignment with bounded forward window
        clause_bounds = []
        prev_end = 0
        total_weight = 0.0
        matched_weight = 0.0
        unmatched_clauses = []
        for idx, c in enumerate(clauses):
            w = max(1, len(c))
            total_weight += w if len(c) >= 3 else 0.6
            # search window: allow up to 16 chars gap (punctuation removed) from prev_end, at most 1 skipped tiny clause
            max_look = prev_end + len(c) + 22
            p0, wl, qual = best_clause_window(c, ntxt, prev_end, min(len(ntxt), max_look))
            # If failed, try slightly wider window for first or last clause (preface / trailing variant)
            if p0 < 0 and idx in (0, len(clauses) - 1):
                p0, wl, qual = best_clause_window(c, ntxt, max(0, prev_end - 6), min(len(ntxt), prev_end + len(c) + 45))
            if p0 >= 0 and qual >= 0.6:
                # Check contiguity: distance from prev_end reasonable
                gap = p0 - prev_end
                if idx > 0 and gap > 22:
                    unmatched_clauses.append(c)
                    continue
                clause_bounds.append((p0, p0 + wl))
                prev_end = p0 + wl
                wt = w if len(c) >= 3 else 0.6
                matched_weight += wt * qual
            else:
                unmatched_clauses.append(c)

        if not clause_bounds:
            return {'ok': False, 'coverage': 0.0, 'spans': [], 'quote': ''}
        coverage = matched_weight / max(1e-6, total_weight)
        # Require high fidelity and no big omitted middle chunks
        if coverage < min_coverage:
            return {'ok': False, 'coverage': coverage, 'spans': [], 'quote': ''}
        # Check span compactness (prevent stitching distant repeated lines)
        min_nc = clause_bounds[0][0]
        max_nc = clause_bounds[-1][1]
        total_q_chars = len(qn)
        if max_nc - min_nc > total_q_chars + 26:
            return {'ok': False, 'coverage': coverage, 'spans': [], 'quote': ''}
        if len(unmatched_clauses) > max(1, len(clauses) // 5):
            return {'ok': False, 'coverage': coverage, 'spans': [], 'quote': ''}
        # Also verify quoted characters coverage directly by concatenating matched ntxt slices
        matched_nc_text = ''.join(ntxt[a:b] for a, b in clause_bounds)
        # If missing a whole short clause in middle, slice compactness catches it. Compute true char match estimate
        coverage = min(coverage, len(matched_nc_text) / max(1, total_q_chars) * 1.06)
        if coverage < max(0.80, min_coverage - 0.03):
            return {'ok': False, 'coverage': coverage, 'spans': [], 'quote': ''}
        orig_s = orig_indices[clause_bounds[0][0]]
        orig_e = orig_indices[clause_bounds[-1][1] - 1] + 1

    # Trim trailing non-terminal punctuation (，、；：) so quote never ends with a dangling comma
    while orig_e > orig_s and text[orig_e - 1] in ('，', '、', '；', '：', ' '):
        orig_e -= 1
    # Include an immediate closing sentence mark 。！？ if present right at orig_e
    if orig_e < len(text) and text[orig_e] in ('。', '！', '？'):
        orig_e += 1

    # Boundary integrity: must not start or end in the middle of a poetic clause.
    # Note: if quote ends with 。！？ it IS a complete sentence even when next sentence follows immediately on same line.
    k = orig_s - 1
    while k >= 0 and text[k] in (' ', '\t', '　', '\r'):
        k -= 1
    if k >= 0 and text[k] not in ('\n', '，', '。', '！', '？', '；', '：', '「', '『', '（', '('):
        return {'ok': False, 'coverage': coverage, 'spans': [], 'quote': ''}
    ends_with_terminal_mark = (orig_e > orig_s and text[orig_e - 1] in ('。', '！', '？'))
    if not ends_with_terminal_mark and orig_e < len(text):
        ch_next = text[orig_e]
        if ch_next not in ('\n', '\r', ' ', '\t', '　', '，', '。', '！', '？', '；', '：', '」', '』', '）', ')'):
            return {'ok': False, 'coverage': coverage, 'spans': [], 'quote': ''}

    # Trim leading whitespace and punctuation (only whitespace) safely
    while orig_s < orig_e and text[orig_s].isspace():
        orig_s += 1

    exact_slice = text[orig_s:orig_e].strip()
    if not exact_slice:
        return {'ok': False, 'coverage': 0.0, 'spans': [], 'quote': ''}
    # Compute slice offset (since strip may shift start)
    lead = len(text[orig_s:orig_e]) - len(text[orig_s:orig_e].lstrip())
    start_real = orig_s + lead
    end_real = start_real + len(exact_slice)

    # Build per-line non-overlapping spans covering [start_real, end_real)
    spans = []
    cur = start_real
    for line_part in text[start_real:end_real].split('\n'):
        seg_len = len(line_part)
        seg_s = cur
        seg_e = cur + seg_len
        # Trim trailing whitespace within segment
        seg_txt = text[seg_s:seg_e].strip(' \t　')
        if seg_txt:
            trim_l = len(text[seg_s:seg_e]) - len(text[seg_s:seg_e].lstrip(' \t　'))
            a = seg_s + trim_l
            b = a + len(seg_txt)
            if b > a:
                spans.append([a, b])
        cur += seg_len + 1  # +1 for '\n'

    # Cap excessively long quotes: if span covers > 90 non-punct chars it's probably not a single 名句 excerpt
    if len(text_norm_loose(exact_slice)) > 90:
        return {'ok': False, 'coverage': coverage, 'spans': [], 'quote': ''}

    return {
        'ok': True,
        'coverage': round(coverage, 4),
        'spans': spans,
        'quote': exact_slice,
    }


def line_match_quality(quote, ntxt):
    """Fast quality score 0..1 for matching quote against pre-normalized poem string ntxt."""
    qn = norm_loose(quote)
    if len(qn) < 3 or not ntxt:
        return 0.0
    if qn in ntxt:
        return 1.0
    clauses = [c for c in split_clauses_norm(quote) if len(c) >= 2]
    if not clauses:
        return 0.0
    total = sum(len(c) for c in clauses)
    got = 0.0
    prev = 0
    for c in clauses:
        p, w, q = best_clause_window(c, ntxt, prev, min(len(ntxt), prev + len(c) + 22))
        if p >= 0 and q >= 0.55:
            got += len(c) * q
            prev = p + w
    cov = got / max(1, total)
    return cov if cov >= 0.84 else 0.0
