import os, re, json, time, hashlib, subprocess, pathlib, urllib.parse, concurrent.futures
from lxml import html as LH

TEMP = pathlib.Path(os.environ['TEMP'])
CACHE = TEMP / 'poet_cache' / 'lists'
CACHE.mkdir(parents=True, exist_ok=True)
UA = 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36'
BASE = 'https://www.guwendao.net'

def fetch_raw_once(url):
    key = hashlib.sha1(url.encode('utf-8')).hexdigest()
    fp = CACHE / f'{key}.html'
    if fp.exists() and fp.stat().st_size > 100:
        return fp.read_text(encoding='utf-8'), True
    out = CACHE / f'{key}.part'
    for attempt in range(4):
        subprocess.run(['curl.exe', '-sS', '-L', '--max-time', '30', '-A', UA, url, '-o', str(out)], capture_output=True)
        if out.exists() and out.stat().st_size > 0:
            txt = out.read_text(encoding='utf-8', errors='replace')
            out.replace(fp)
            time.sleep(0.3)
            return txt, False
        time.sleep(1.5 * (attempt + 1))
    raise RuntimeError(f'fetch failed: {url}')

def fetch(url, max_hops=6):
    seen = set()
    cur = url
    for _ in range(max_hops):
        if cur in seen:
            break
        seen.add(cur)
        txt, _ = fetch_raw_once(cur)
        # JS redirect? only follow if page is tiny or script redirect at top before real content
        m = re.search(r'''window\.location\.href\s*=\s*['"]([^'"]+)['"]''', txt)
        if m and len(txt) < 600:
            nxt = urllib.parse.urljoin(cur, m.group(1))
            cur = nxt
            continue
        # HTTP meta refresh
        mm = re.search(r'<meta[^>]+http-equiv=["\']refresh["\'][^>]+content=["\'][^"\']*url=([^"\'>]+)', txt, re.I)
        if mm and len(txt) < 5000:
            cur = urllib.parse.urljoin(cur, mm.group(1).strip())
            continue
        return txt, cur
    return txt, cur

def parse_poem_links(raw):
    doc = LH.fromstring(raw)
    title = ''.join(doc.xpath('//title/text()')).strip()
    # main content is usually in div with class containing 'main' and left col width
    # Let's find all shiwenv links whose ancestors are NOT inside class='right' or class='tool' etc
    items = []
    seen = set()
    for a in doc.xpath('//a[contains(@href, "shiwenv_")]'):
        href = a.get('href', '')
        m = re.search(r'shiwenv_([0-9a-f]+)\.aspx', href)
        if not m:
            continue
        # skip if inside right sidebar (but include if inside main left)
        cls_chain = []
        in_right = False
        p = a.getparent()
        while p is not None:
            c = p.get('class') or ''
            cls_chain.append(c)
            if c.split() and ('right' in c.split() or 'right3' in c.split()):
                in_right = True
            p = p.getparent()
        if in_right:
            continue
        txt = re.sub(r'\s+', ' ', ''.join(a.itertext())).strip()
        h = m.group(1)
        # Keep all entries per hash on page, dedup by (hash, txt)
        k = (h, txt)
        if k not in seen:
            seen.add(k)
            items.append({'hash': h, 'text': txt, 'cls': cls_chain[:3]})
    # pagination links
    page_nums = [1]
    page_hrefs = []
    for a in doc.xpath('//a[@href]'):
        href = a.get('href')
        if 'page=' in href or re.search(r'[?&]p=\d+', href):
            page_hrefs.append(href)
            mm = re.search(r'[?&](?:page|p)=(\d+)', href)
            if mm:
                page_nums.append(int(mm.group(1)))
    return title, items, max(page_nums), page_hrefs[:10]

if __name__ == '__main__':
    # Fetch /gushi/ index
    raw, final_url = fetch(BASE + '/gushi/')
    print('gushi index final url:', final_url, 'len', len(raw))
    doc = LH.fromstring(raw)
    gushi_links = sorted(set(a.get('href') for a in doc.xpath('//a[starts-with(@href, "/gushi/")]') if a.get('href')))
    print('gushi links:', len(gushi_links), gushi_links[:80])
    print('title:', ''.join(doc.xpath('//title/text()')))

    for path in ['/gushi/xiaoxue.aspx', '/shiwens/default.aspx?tstr=' + urllib.parse.quote('唐诗三百首'), '/shiwens/default.aspx?tstr=' + urllib.parse.quote('元曲三百首'), '/shiwens/default.aspx?tstr=' + urllib.parse.quote('宋词精选')]:
        raw, fu = fetch(urllib.parse.urljoin(BASE, path))
        title, items, maxp, phrefs = parse_poem_links(raw)
        print('PAGE', path, '->', fu, '|', title, '| items', len(items), 'maxp', maxp, 'phrefs', phrefs[:3])
        for it in items[:8]:
            print('   ', it['hash'], it['text'][:60], it['cls'])
