import os, re, json, pathlib, urllib.parse, concurrent.futures, time
from lxml import html as LH
from fetch_lists import fetch, parse_poem_links, BASE, CACHE

# Seed from xiaoxue & tangshi cached pages
seeds = [
    '/gushi/xiaoxue.aspx',
    '/gushi/chuzhong.aspx',
    '/gushi/gaozhong.aspx',
    '/gushi/tangshi.aspx',
    '/gushi/songci.aspx',
]

found_gushi = set(p for p in seeds)

# crawl /gushi/*.aspx links breadth-first (limited)
queue = list(seeds)
visited = set()
gushi_titles = {}
pages_data = {}

for _round in range(3):
    batch = [u for u in queue if u not in visited][:80]
    if not batch:
        break
    queue = [u for u in queue if u in visited or u in batch]
    next_links = set()
    def work(path):
        try:
            raw, fu = fetch(urllib.parse.urljoin(BASE, path))
            return path, raw, fu, None
        except Exception as e:
            return path, None, None, str(e)

    with concurrent.futures.ThreadPoolExecutor(max_workers=3) as ex:
        for path, raw, fu, err in ex.map(work, batch):
            visited.add(path)
            if err or not raw:
                print('ERR', path, err)
                continue
            doc = LH.fromstring(raw)
            title = ''.join(doc.xpath('//title/text()')).strip()
            # Skip app download page or non-gushi
            if 'APP下载' in title and len(raw) < 10000:
                print('SKIP app page', path)
                continue
            all_hrefs = [a.get('href') for a in doc.xpath('//a[starts-with(@href, "/gushi/")]')]
            for h in all_hrefs:
                if re.match(r'^/gushi/[a-zA-Z0-9_\-]+\.aspx$', h or ''):
                    next_links.add(h)
            # Extract main poem items (exclude right sidebar)
            _, items, maxp, _ = parse_poem_links(raw)
            hashes = []
            for it in items:
                if it['hash'] not in hashes:
                    hashes.append(it['hash'])
            pages_data[path] = {'url': urllib.parse.urljoin(BASE, path), 'final_url': fu, 'title': title, 'count': len(hashes), 'hashes': hashes}
            gushi_titles[path] = title
            print(f'OK {path:32s} {title[:28]:30s} poems={len(hashes)}')
    for l in sorted(next_links):
        if l not in visited and l not in queue:
            queue.append(l)
    # continue crawling new ones up to reasonable count (only /gushi/ static anthology pages)
    queue = [q for q in queue if q not in visited]
    if len(visited) > 80:
        break

out_path = pathlib.Path(os.environ['TEMP']) / 'poet_cache' / 'gushi_pages.json'
out_path.write_text(json.dumps(pages_data, ensure_ascii=False, indent=2), encoding='utf-8')
print('saved', len(pages_data), 'pages to', out_path)

# Also fetch tag-paginated lists: 宋词精选, 元曲三百首, 散曲, 中国诗词大会...
tags_to_fetch = ['宋词精选', '元曲三百首', '散曲', '中国诗词大会2023', '中国诗词大会2024', '中国诗词大会2025', '中国诗词大会']
tag_pages = {}
for t in tags_to_fetch:
    hashes = []
    for p in range(1, 80):
        qs = urllib.parse.urlencode({'tstr': t, 'page': p})
        try:
            raw, fu = fetch(f'{BASE}/shiwens/default.aspx?{qs}')
        except Exception as e:
            print('tag fetch err', t, p, e)
            break
        _, items, _, _ = parse_poem_links(raw)
        page_hashes = []
        for it in items:
            # only items with non-empty text (poem title link, not tool links)
            if it['text'] and it['hash'] not in page_hashes:
                page_hashes.append(it['hash'])
        if not page_hashes:
            break
        # stop if page repeats page 1
        new_count = 0
        for h in page_hashes:
            if h not in hashes:
                hashes.append(h)
                new_count += 1
        if new_count == 0:
            break
        # if fewer than typical page size (10), likely last page
        if len(page_hashes) < 10:
            break
    tag_pages[t] = hashes
    print(f'TAG {t}: {len(hashes)} hashes')

tag_out = pathlib.Path(os.environ['TEMP']) / 'poet_cache' / 'tag_pages.json'
tag_out.write_text(json.dumps(tag_pages, ensure_ascii=False, indent=2), encoding='utf-8')
