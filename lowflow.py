"""Copies CDFW's posted low-flow open/closed table into lowflow.json for the Open Waters app."""
import json, re, sys, datetime, urllib.request
from html.parser import HTMLParser

PAGES = ['https://wildlife.ca.gov/Fishing/Inland/Low-Flow/North-Coast',
         'https://wildlife.ca.gov/Fishing/Inland/Low-Flow/Central-Coast',
         'https://wildlife.ca.gov/Fishing/Inland/Low-Flow/South-Central-Coast']

class Tables(HTMLParser):
    def __init__(self):
        super().__init__(); self.tables = []; self.row = None; self.cell = None; self.depth = 0
    def handle_starttag(self, tag, a):
        if tag == 'table': self.depth += 1; self.tables.append([])
        elif tag == 'tr' and self.depth: self.row = []
        elif tag in ('td', 'th') and self.row is not None: self.cell = []
        elif tag == 'br' and self.cell is not None: self.cell.append(' ')
    def handle_endtag(self, tag):
        if tag in ('td', 'th') and self.cell is not None:
            self.row.append(re.sub(r'\s+', ' ', ''.join(self.cell)).strip()); self.cell = None
        elif tag == 'tr' and self.row is not None:
            if self.row and self.tables: self.tables[-1].append(self.row)
            self.row = None
        elif tag == 'table': self.depth = max(0, self.depth - 1)
    def handle_data(self, d):
        if self.cell is not None: self.cell.append(d)

def iso(s):
    m = re.match(r'^\s*(\d{1,2})/(\d{1,2})/(\d{4})', s or '')
    return '%s-%02d-%02d' % (m.group(3), int(m.group(1)), int(m.group(2))) if m else None

def status(s):
    s = (s or '').strip().lower()
    if s.startswith('open'): return 'open'
    if s.startswith('closed'): return 'closed'
    return None

def parse(html, today):
    t = Tables(); t.feed(html)
    out = {}
    for tab in t.tables:
        if len(tab) < 2: continue
        head = tab[0]
        if head and head[0].lower().startswith('date'):          # one row per date, one column per river
            upd = 1 if len(head) > 1 and 'update' in head[1].lower() else None
            for row in tab[1:]:
                d = iso(row[0]) if row else None
                if not d: continue
                for i, name in enumerate(head):
                    if i == 0 or i == upd or i >= len(row) or not name: continue
                    st = status(row[i])
                    if st: out.setdefault(name, []).append({'date': d, 'status': st, 'posted': row[upd] if upd is not None and upd < len(row) else ''})
        else:                                                    # one row per river: name ... Open/Closed
            for row in tab:
                if len(row) < 2 or iso(row[0]): continue
                st = next((status(c) for c in row[1:] if status(c)), None)
                if st and row[0]: out.setdefault(row[0], []).append({'date': today, 'status': st, 'posted': ''})
    return out

def main():
    now = datetime.datetime.utcnow()
    today = (now - datetime.timedelta(hours=8)).strftime('%Y-%m-%d')
    waters, ok = {}, []
    for url in PAGES:
        try:
            req = urllib.request.Request(url, headers={'User-Agent': 'Mozilla/5.0 (Open Waters low-flow reader)'})
            html = urllib.request.urlopen(req, timeout=60).read().decode('utf-8', 'replace')
            got = parse(html, today)
            for k, v in got.items(): waters.setdefault(k, []).extend(v)
            if got: ok.append(url)
            print(url, '->', len(got), 'waters')
        except Exception as e:
            print(url, 'failed:', e)
    try: old = json.load(open('lowflow.json'))
    except Exception: old = {}
    if not waters:
        print('nothing read; keeping the old file'); return
    for k in waters: waters[k] = sorted({r['date']: r for r in waters[k]}.values(), key=lambda r: r['date'])[-30:]
    checked = now.strftime('%Y-%m-%dT%H:%M:%SZ')
    if old.get('waters') == waters and old.get('checked', '') > (now - datetime.timedelta(hours=6)).strftime('%Y-%m-%dT%H:%M:%SZ'):
        print('no change'); return
    json.dump({'checked': checked, 'sources': ok, 'waters': waters}, open('lowflow.json', 'w'), indent=1)
    print('wrote lowflow.json')

if __name__ == '__main__':
    main()
