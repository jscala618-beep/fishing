"""Builds the zoomed-out water map for Open Waters (lakes, rivers and larger creeks of California)
from the USGS National Hydrography Dataset, saved as small files in water/s/ so the app loads fast.
Runs on GitHub (see .github/workflows/buildwater.yml). Safe to re-run: it skips squares built
in the last 120 days and stops on its own before GitHub's 6-hour limit."""
import json, os, sys, time, urllib.parse, urllib.request, concurrent.futures as cf, datetime

NHD = 'https://hydro.nationalmap.gov/arcgis/rest/services/nhd/MapServer'
# FCODE is a number on every USGS layer (FTYPE is text on these zoomed-out layers)
NAMED = "GNIS_NAME IS NOT NULL AND GNIS_NAME <> ' '"
LAKES = NAMED + " AND ((FCODE >= 39000 AND FCODE < 40000) OR (FCODE >= 43600 AND FCODE < 43700))"
STREAMS = NAMED + " AND ((FCODE >= 46000 AND FCODE < 46100) OR FCODE = 55800 OR FCODE = 33400)"
T, OFF = 0.25, 0.0005           # same squares and detail as the app
OUT = 'water/s'
MAX_AGE = 120 * 86400
BUDGET = 5 * 3600               # stop starting new squares after 5 hours
KEEP = ('gnis_name', 'gnis_id', 'ftype', 'fcode', 'permanent_identifier', 'objectid', 'comid')

def state_at(lat, lon):          # same rough border as the app: None = California
    if lat > 42.0: return 'OR'
    if lat < 32.53: return 'MX'
    if lat >= 39.0: return 'NV' if lon > -120.0 else None
    if lat >= 35.0: return 'NV' if lon > -120.0 + (39.0 - lat) * (5.37 / 4.0) else None
    return 'AZ' if lon > -114.6 else None

def tiles():
    for x in range(int(-124.6 // T), int(-114.0 // T) + 1):
        for y in range(int(32.4 // T), int(42.0 // T) + 1):
            pts = [(y * T + i * T / 4, x * T + j * T / 4) for i in range(5) for j in range(5)]
            if any(state_at(a, b) is None and a <= 42.0 for a, b in pts):
                yield x, y

def get(url, tries=4):
    for a in range(tries):
        try:
            req = urllib.request.Request(url, headers={'User-Agent': 'OpenWaters-builder'})
            return json.load(urllib.request.urlopen(req, timeout=90))
        except Exception as e:
            if a == tries - 1: raise
            time.sleep(3 * (a + 1))

def query(layer, where, bb):
    out = []
    for page in range(6):
        q = urllib.parse.urlencode({'where': where, 'geometry': ','.join('%.5f' % v for v in bb), 'geometryType': 'esriGeometryEnvelope',
            'inSR': '4326', 'spatialRel': 'esriSpatialRelIntersects', 'outFields': '*', 'returnGeometry': 'true',  # all fields: names differ between layers; only a few are kept
            'outSR': '4326', 'f': 'geojson', 'maxAllowableOffset': str(OFF), 'geometryPrecision': '5',
            'resultOffset': str(page * 2000), 'resultRecordCount': '2000'})
        j = get('%s/%d/query?%s' % (NHD, layer, q))
        if 'error' in j: raise RuntimeError(j['error'])
        f = j.get('features') or []
        for x in f:
            p = {k.lower(): v for k, v in (x.get('properties') or {}).items()}
            x['properties'] = {k: p.get(k) for k in KEEP if p.get(k) is not None}
            x.pop('id', None)
        out += f
        more = j.get('exceededTransferLimit') or (j.get('properties') or {}).get('exceededTransferLimit')
        if not more or not f: break
    return out

# ---------- county lines (Census TIGERweb), so the app knows the county with no outside lookup ----------
TIGER = 'https://tigerweb.geo.census.gov/arcgis/rest/services/TIGERweb/State_County/MapServer/1/query'
COUNTY_OFF = 0.001  # about 100 m of detail along county lines

def counties():
    out = {}
    for code, st in (('06', 'CA'), ('41', 'OR')):
        lst = []
        for page in range(20):
            q = urllib.parse.urlencode({'where': "STATE='%s'" % code, 'outFields': 'NAME', 'returnGeometry': 'true', 'outSR': '4326',
                'f': 'geojson', 'maxAllowableOffset': str(COUNTY_OFF), 'geometryPrecision': '4', 'orderByFields': 'NAME',
                'resultOffset': str(page * 10), 'resultRecordCount': '10'})
            j = get(TIGER + '?' + q)
            if 'error' in j: raise RuntimeError(j['error'])
            f = j.get('features') or []
            for x in f:
                name = ((x.get('properties') or {}).get('NAME') or '').replace(' County', '').strip()
                g = x.get('geometry') or {}
                polys = g.get('coordinates') or []
                if g.get('type') == 'Polygon': polys = [polys]
                rings, s_, w_, n_, e_ = [], 90, 180, -90, -180
                for poly in polys:
                    for ring in poly:                     # outer edges and holes: the app counts crossings, so holes work
                        flat, px, py = [], 0, 0
                        for lon, lat in ring:
                            ix, iy = round(lat * 1e4), round(lon * 1e4)
                            flat += [ix - px, iy - py]; px, py = ix, iy   # each point stored as the step from the last one
                            s_, n_, w_, e_ = min(s_, lat), max(n_, lat), min(w_, lon), max(e_, lon)
                        rings.append(flat)
                if name and rings:
                    lst.append({'n': name, 'bb': [round(s_, 4), round(w_, 4), round(n_, 4), round(e_, 4)], 'r': rings})
            if len(f) < 10: break
        print(st, len(lst), 'counties')
        out[st] = lst
    if len(out.get('CA', [])) != 58 or len(out.get('OR', [])) != 36:
        raise RuntimeError('county count looks wrong: CA %d, OR %d' % (len(out.get('CA', [])), len(out.get('OR', []))))
    os.makedirs('water', exist_ok=True)
    with open('water/counties.json', 'w') as fh:
        json.dump({'built': datetime.datetime.utcnow().strftime('%Y-%m-%dT%H:%M:%SZ'), 'states': out}, fh, separators=(',', ':'))
    print('county lines saved:', os.path.getsize('water/counties.json') // 1024, 'KB')

def build(xy):
    x, y = xy
    path = '%s/%d_%d.json' % (OUT, x, y)
    bb = (x * T, y * T, (x + 1) * T, (y + 1) * T)
    lk = query(10, LAKES, bb)
    st = query(4, STREAMS, bb)
    with open(path, 'w') as fh:
        json.dump({'t': int(time.time()), 'lk': lk, 'st': st}, fh, separators=(',', ':'))
    return path, len(lk), len(st)

def fresh(xy):
    try:
        with open('%s/%d_%d.json' % (OUT, xy[0], xy[1])) as fh: return time.time() - json.load(fh)['t'] < MAX_AGE
    except Exception: return False

def main():
    sys.stdout.reconfigure(line_buffering=True)  # show progress live in the GitHub log
    os.makedirs(OUT, exist_ok=True)
    start = time.time()
    try: counties()
    except Exception as e: print('county lines failed (the app keeps using the online lookup):', e)
    todo = [t for t in tiles() if not fresh(t)]
    print(len(todo), 'squares to build')
    done = bad = 0
    with cf.ThreadPoolExecutor(3) as ex:          # 3 at a time, to be polite to the USGS server
        futs = {}
        it = iter(todo)
        def submit():
            if time.time() - start > BUDGET: return False
            t = next(it, None)
            if t is None: return False
            futs[ex.submit(build, t)] = t; return True
        for _ in range(3): submit()
        while futs:
            f = next(cf.as_completed(list(futs)))
            t = futs.pop(f)
            try: path, a, b = f.result(); done += 1; print(path, a, 'lakes', b, 'streams')
            except Exception as e:
                bad += 1; print('failed', t, e)
                if bad >= 20 and done == 0: print('stopping: the first 20 squares all failed'); futs.clear(); break
            submit()
    names = sorted(n[:-5] for n in os.listdir(OUT) if n.endswith('.json') and n != 'index.json')
    with open(OUT + '/index.json', 'w') as fh:
        json.dump({'built': datetime.datetime.utcnow().strftime('%Y-%m-%dT%H:%M:%SZ'), 'tiles': names}, fh, separators=(',', ':'))
    print('built', done, 'failed', bad, 'total saved', len(names))

if __name__ == '__main__':
    main()
