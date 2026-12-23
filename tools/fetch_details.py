# -*- coding: utf-8 -*-
"""Fetch and parse live guwendao shiwenv detail pages politely with persistent HTTP connections and disk cache."""
import os, re, sys, json, time, html, threading, http.client, pathlib, urllib.parse, concurrent.futures
from lxml import html as LH

sys.path.insert(0, str(pathlib.Path(__file__).parent))
from poem_utils import clean_line_text

TEMP = pathlib.Path(os.environ['TEMP'])
HTML_CACHE = TEMP / 'poet_cache' / 'details'
JSON_CACHE = TEMP / 'poet_cache' / 'detail_json'
HTML_CACHE.mkdir(parents=True, exist_ok=True)
JSON_CACHE.mkdir(parents=True, exist_ok=True)

UA = 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36'
HOST = 'www.guwendao.net'

_thread_local = threading.local()

def get_conn():
    c = getattr(_thread_local, 'conn', None)
    if c is None:
        c = http.client.HTTPSConnection(HOST, timeout=20)
        _thread_local.conn = c
    return c

def http_get(path_or_url):
    visited = set()
    cur_path = path_or_url
    for hop in range(4):
        if cur_path in visited:
            break
        visited.add(cur_path)
        for attempt in range(3):
            try:
                c = get_conn()
                c.request('GET', cur_path, headers={
                    'User-Agent': UA,
                    'Accept': 'text/html,application/xhtml+xml,*/*;q=0.8',
                    'Accept-Language': 'zh-CN,zh;q=0.9',
                    'Accept-Encoding': 'identity',
                    'Connection': 'keep-alive',
                })
                resp = c.getresponse()
                status = resp.status
                body = resp.read()
                if status in (301, 302, 303, 307, 308):
                    loc = resp.getheader('Location') or ''
                    if loc.startswith('http'):
                        p = urllib.parse.urlparse(loc)
                        if p.netloc and p.netloc != HOST:
                            return status, loc, body.decode('utf-8', errors='replace')
                        cur_path = p.path + (('?' + p.query) if p.query else '')
                    else:
                        cur_path = loc
                    break
                if status == 200:
                    txt = body.decode('utf-8', errors='replace')
                    return status, cur_path, txt
            except Exception:
                try:
                    _thread_local.conn.close()
                except Exception:
                    pass
                _thread_local.conn = None
                time.sleep(0.6 * (attempt + 1))
        else:
            continue
        # break from for loop due to redirect -> handle hop loop
        continue
    return 0, cur_path, ''


def parse_detail_html(raw_html, hash_id):
    try:
        doc = LH.fromstring(raw_html)
    except Exception as e:
        return None, f'html_parse:{e}'

    page_titles = doc.xpath('//title/text()')
    page_title = page_titles[0] if page_titles else ''
    if 'APP下载' in page_title or len(raw_html) < 5000:
        return None, 'app_or_tiny_page:' + page_title[:40]

    # Find zhengwen container
    zw_nodes = doc.xpath('//div[starts-with(@id, "zhengwen")]')
    zhengwen = None
    contson = None
    for z in zw_nodes:
        cs = z.xpath('.//div[contains(@class, "contson")]')
        h1s = z.xpath('.//h1')
        if cs and h1s:
            zhengwen = z
            contson = cs[0]
            break
    if zhengwen is None or contson is None:
        # fallback search contson directly
        cs_all = doc.xpath('//div[contains(@class, "contson")]')
        if cs_all:
            contson = cs_all[0]
            h1s = doc.xpath('//div[starts-with(@id, "zhengwen")]//h1') or doc.xpath('//h1')
        else:
            return None, 'no_contson'
    else:
        h1s = zhengwen.xpath('.//h1')

    title = re.sub(r'\s+', ' ', ''.join(h1s[0].itertext())).strip() if h1s else ''
    title = title.replace('\u3000', ' ').strip()
    if not title:
        return None, 'no_title'

    # Author & dynasty
    author = ''
    dynasty = ''
    sp_list = (zhengwen.xpath('.//p[contains(@class, "source")]') if zhengwen is not None else []) or doc.xpath('//p[contains(@class, "source")]')
    if sp_list:
        sp = sp_list[0]
        sp_txt = ' '.join(''.join(sp.itertext()).split())
        md = re.search(r'〔([^〕]+)〕', sp_txt) or re.search(r'\[([^\]]+)\]', sp_txt)
        if md:
            dynasty = md.group(1).strip()
        authors = []
        for a in sp.xpath('.//a'):
            href = a.get('href') or ''
            if 'authorv' in href:
                at = ''.join(a.itertext()).strip()
                if at and at not in authors:
                    authors.append(at)
        author = '、'.join(authors)
    if not dynasty:
        # fallback from title page title `_唐代·` etc
        m = re.search(r'_([^_]{1,6})古诗', page_title)
        if m:
            dynasty = m.group(1)

    # Extract via DOM traversal to preserve <p> block boundaries and <br> line breaks cleanly.
    inner_full_html = LH.tostring(contson, encoding='unicode')
    img_count = len(re.findall(r'<img\b', inner_full_html, flags=re.I))

    def clean_fragment_html(raw_html_fragment):
        s = re.sub(r'<br\s*/?>', '\n', raw_html_fragment, flags=re.I)
        def repl_img(m):
            tag = m.group(0)
            alt_m = re.search(r'\balt=["\']([^"\']*)["\']', tag, flags=re.I)
            return alt_m.group(1).strip() if alt_m and alt_m.group(1).strip() else ''
        s = re.sub(r'<img\b[^>]*>', repl_img, s, flags=re.I)
        s = re.sub(r'<[^>]+>', '', s)
        return html.unescape(s)

    def inner_of_element(el):
        s = LH.tostring(el, encoding='unicode')
        gt = s.find('>')
        # find matching outer closing tag
        close_tag = '</' + el.tag + '>'
        last_close = s.rfind(close_tag)
        if gt < 0 or last_close < 0:
            return clean_fragment_html(s)
        return clean_fragment_html(s[gt + 1:last_close])

    raw_blocks = []  # list of raw strings (each corresponds to a <p> or a plain-text block)
    non_p_raw = [contson.text or '']

    def flush_non_p():
        nonlocal non_p_raw
        joined = ''.join(non_p_raw)
        non_p_raw = []
        if joined.strip():
            raw_blocks.append(joined)

    for child in contson.iterchildren():
        tag = (child.tag or '').lower() if isinstance(child.tag, str) else ''
        if tag == 'p':
            flush_non_p()
            raw_blocks.append(inner_of_element(child))
        elif tag == 'br':
            non_p_raw.append('\n')
        elif tag == 'div':
            cls = child.get('class') or ''
            # class small are stanza spacers / version separators without content or with labels
            inner_t = inner_of_element(child).strip()
            if inner_t and '版本' in inner_t and len(inner_t) <= 10:
                flush_non_p()
                raw_blocks.append(inner_t)
            elif inner_t and 'small' not in cls:
                # block div content (rare)
                flush_non_p()
                raw_blocks.append(inner_t)
            else:
                non_p_raw.append('\n')
        else:
            # inline element directly in contson (span, font, a etc)
            non_p_raw.append(inner_of_element(child))
        if child.tail:
            non_p_raw.append(child.tail)
    flush_non_p()

    CN_VER = {'一': 1, '二': 2, '三': 3, '四': 4, '五': 5, '六': 6, '七': 7, '八': 8, '九': 9, '十': 10}
    paras_text = []
    version_flags = []  # 0 = normal paragraph, 1/2/... = explicit 版本N paragraph
    for rb in raw_blocks:
        raw_lines = rb.split('\n')
        block_clean = []
        ver_flag = 0
        for rl in raw_lines:
            rl0 = rl.strip(' \t\r\n　')
            if not rl0:
                continue
            mv = re.search(r'[（(]\s*版本([一二三四五六七八九十]+)\s*[)）]\s*$', rl0) or re.match(r'^[（(\s]*版本([一二三四五六七八九十]+)[)）\s]*$', rl0)
            if mv:
                ver_flag = CN_VER.get(mv.group(1), 0)
                rl0 = re.sub(r'[（(]\s*版本[一二三四五六七八九十]+\s*[)）]\s*$', '', rl0)
                rl0 = re.sub(r'^[（(\s]*版本[一二三四五六七八九十]+[)）\s]*', '', rl0).strip()
            cl = clean_line_text(rl0)
            if cl:
                block_clean.append(cl)
        if block_clean:
            paras_text.append('\n'.join(block_clean))
            version_flags.append(ver_flag)

    # If there are explicit version paragraphs (版本一, 版本二...), do NOT concatenate them into one text here:
    # Final build will select one version containing the quote. For default `text` pick 版本一 block if present.
    ver_indices = [i for i, vf in enumerate(version_flags) if vf > 0]
    if ver_indices:
        first_ver = ver_indices[0]
        chosen_paras_for_default = [paras_text[first_ver]]
    else:
        chosen_paras_for_default = paras_text

    all_lines = []
    for ptxt in chosen_paras_for_default:
        all_lines.extend([x for x in ptxt.split('\n') if x])
    text = '\n'.join(all_lines).strip()
    if not text:
        return None, 'empty_text'

    # Tags (only tstr tags from the poem's tag box, not sidebar filter cloud)
    tag_nodes = doc.xpath('//div[contains(concat(" ", normalize-space(@class), " "), " tag ")]')
    tags = []
    for tn in tag_nodes[:2]:
        for a in tn.xpath('.//a[contains(@href, "tstr=")]'):
            tt = ''.join(a.itertext()).strip()
            if tt and tt not in tags:
                tags.append(tt)
        if tags:
            break

    # Also get `more` famous lines? Not on page. Check canonical url if meta link present
    return {
        'hash': hash_id,
        'url': f'https://www.guwendao.net/shiwenv_{hash_id}.aspx',
        'page_title': page_title,
        'title': title,
        'author': author,
        'dynasty': dynasty,
        'tags': tags,
        'lines': all_lines,
        'paras': paras_text,
        'version_flags': version_flags,
        'text': text,
        'img_count': img_count,
        'source': 'guwendao_live',
    }, ''


def process_hash(h):
    jp = JSON_CACHE / f'{h}.json'
    if jp.exists() and jp.stat().st_size > 200:
        try:
            d = json.loads(jp.read_text(encoding='utf-8'))
            if d.get('hash') == h and d.get('text'):
                return h, d, True
        except Exception:
            pass

    hp = HTML_CACHE / f'{h}.html'
    raw = None
    from_cache = False
    if hp.exists() and hp.stat().st_size > 8000:
        raw = hp.read_text(encoding='utf-8', errors='replace')
        if 'contson' in raw and 'zhengwen' in raw:
            from_cache = True
        else:
            raw = None

    if raw is None:
        status, cur_path, raw = http_get(f'/shiwenv_{h}.aspx')
        # follow JS redirect if tiny script redirect (and still a shiwenv URL on same host)
        if raw and len(raw) < 600:
            m = re.search(r'''window\.location\.href\s*=\s*['"]([^'"]+)['"]''', raw)
            if m:
                new_u = urllib.parse.urljoin('https://' + HOST, m.group(1))
                pp = urllib.parse.urlparse(new_u)
                if pp.netloc == HOST and pp.path != f'/shiwenv_{h}.aspx':
                    time.sleep(0.45)
                    status, cur_path, raw = http_get(pp.path + (('?' + pp.query) if pp.query else ''))
        if raw and len(raw) > 8000:
            hp.write_text(raw, encoding='utf-8')
        time.sleep(0.55)  # polite rate limit per worker
    else:
        time.sleep(0.01)

    d, err = parse_detail_html(raw or '', h)
    if d is None and not from_cache:
        # one retry after brief pause
        time.sleep(1.0)
        status, cur_path, raw2 = http_get(f'/shiwenv_{h}.aspx')
        time.sleep(0.55)
        if raw2 and len(raw2) > 8000:
            d2, err2 = parse_detail_html(raw2, h)
            if d2 is not None:
                raw = raw2
                d = d2
                hp.write_text(raw, encoding='utf-8')
    if d is None:
        return h, {'hash': h, 'error': err}, False
    jp.write_text(json.dumps(d, ensure_ascii=False), encoding='utf-8')
    return h, d, from_cache


def main():
    work = pathlib.Path('data_work')
    targets = json.loads((work / 'live_targets.json').read_text(encoding='utf-8'))
    print('Targets to fetch/process:', len(targets), flush=True)
    t0 = time.time()
    ok_count = 0
    cache_hits = 0
    fail_list = []
    lock = threading.Lock()
    done = 0
    out_json = work / 'live_details.json'
    results = {}

    # Preload any already saved JSON cache quickly without network? process_hash handles it via threads.
    with concurrent.futures.ThreadPoolExecutor(max_workers=4) as ex:
        futs = {ex.submit(process_hash, h): h for h in targets}
        for fut in concurrent.futures.as_completed(futs):
            h, d, cached = fut.result()
            done += 1
            if 'text' in d and d.get('title'):
                results[h] = d
                ok_count += 1
                if cached:
                    cache_hits += 1
            else:
                fail_list.append((h, d.get('error', 'unknown')))
            if done % 100 == 0:
                with lock:
                    out_json.write_text(json.dumps(results, ensure_ascii=False), encoding='utf-8')
                print(f'progress {done}/{len(targets)} ok={ok_count} fails={len(fail_list)} elapsed={time.time()-t0:.0f}s', flush=True)

    out_json.write_text(json.dumps(results, ensure_ascii=False), encoding='utf-8')
    (work / 'live_fetch_fails.json').write_text(json.dumps(fail_list, ensure_ascii=False, indent=1), encoding='utf-8')
    print(f'DONE. total_ok={len(results)} fails={len(fail_list)} elapsed={time.time()-t0:.1f}s', flush=True)
    if fail_list[:30]:
        print('sample fails:', fail_list[:30], flush=True)

if __name__ == '__main__':
    main()
