"""Downloads CDFW's freshwater regulation map shapes (the data behind CDFW's own
"Freshwater Regulations Interactive Map") into water/cdfw.json for Open Waters.
Source: California Department of Fish and Wildlife, regLinkFishing service, license CC BY.
Layers: 1 = lakes with special rules, 2 = stream stretches, 3 = "and tributaries" areas.
Runs on GitHub (see .github/workflows/cdfwregs.yml)."""
import json, os, time, urllib.parse, urllib.request, datetime

SVC = 'https://services2.arcgis.com/Uq9r85Potqm3MfRV/ArcGIS/rest/services/regLinkFishing/FeatureServer'
LAYERS = {'lakes': 1, 'streams': 2, 'tribs': 3}

def get(url, tries=4):
    for a in range(tries):
        try:
            req = urllib.request.Request(url, headers={'User-Agent': 'OpenWaters-builder'})
            return json.load(urllib.request.urlopen(req, timeout=120))
        except Exception:
            if a == tries - 1: raise
            time.sleep(5 * (a + 1))

def layer(n):
    out = []
    for page in range(10):
        q = urllib.parse.urlencode({'where': '1=1', 'outFields': 'feat_desc,reg_number', 'returnGeometry': 'true',
            'outSR': '4326', 'f': 'geojson', 'maxAllowableOffset': '0.0002', 'geometryPrecision': '5',
            'orderByFields': 'OBJECTID', 'resultOffset': str(page * 1000), 'resultRecordCount': '1000'})
        j = get('%s/%d/query?%s' % (SVC, n, q))
        if 'error' in j: raise RuntimeError(j['error'])
        f = j.get('features') or []
        for x in f:
            p = x.get('properties') or {}
            x['properties'] = {'code': (p.get('reg_number') or '').strip(), 'desc': (p.get('feat_desc') or '').strip()}
            x.pop('id', None)
        out += f
        if not ((j.get('properties') or {}).get('exceededTransferLimit') or j.get('exceededTransferLimit')) or not f: break
    return out

data = {'source': 'California Department of Fish and Wildlife (CC BY)', 'fetched': datetime.date.today().isoformat()}
for k, n in LAYERS.items():
    data[k] = layer(n)
    print(k, len(data[k]))
if min(len(data[k]) for k in LAYERS) == 0: raise SystemExit('a layer came back empty; keeping the old file')
os.makedirs('water', exist_ok=True)
with open('water/cdfw.json', 'w') as fh: json.dump(data, fh, separators=(',', ':'))
with open('water/cdfw_list.txt', 'w') as fh:   # plain list for checking against the app's rules
    for k in LAYERS:
        for x in sorted(data[k], key=lambda x: x['properties']['code']):
            fh.write('%s\t%s\t%s\n' % (k, x['properties']['code'], x['properties']['desc'].replace('\n', ' ')))
print('saved', os.path.getsize('water/cdfw.json'), 'bytes')
