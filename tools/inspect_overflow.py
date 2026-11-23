import json

with open('docs/responsive-audit/after/audit_raw.json', 'r', encoding='utf-8') as f:
    data = json.load(f)

for d in data:
    if d['overflowingCount'] > 0:
        print(f"Page: {d['page']} | Viewport: {d['viewport']} | Theme: {d['theme']}")
        for el in d['overflowingElements']:
            print(f"   {el['selector']} | rect: {el['rect']} | +{el['overflowPx']}px")
