import json
from collections import defaultdict

with open('docs/responsive-audit/before/audit_raw.json', 'r', encoding='utf-8') as f:
    data = json.load(f)

print(f"Total audits: {len(data)}")
overflows = [d for d in data if d['hasHorizontalScroll']]
print(f"Audits with horizontal scroll: {len(overflows)}")

pages = defaultdict(lambda: defaultdict(list))
for r in data:
    p = r['page']
    vp = r['viewport']
    theme = r['theme']
    
    issues = []
    if r['hasHorizontalScroll']:
        diff = r['scrollWidth'] - r['clientWidth']
        issues.append(f"Scroll horizontal ({diff}px)")
        
    for el in r['overflowingElements']:
        issues.append(f"Elemen meluber: {el['selector']} (+{el['overflowPx']}px)")
        
    for t in r['tables']:
        if t['scrollable'] and not t['isTransformedToCards']:
            issues.append(f"Tabel scrollable {t['tableWidth']}px > {t['parentWidth']}px (belum card)")

    if r['smallTouchTargetsCount'] > 0:
        issues.append(f"{r['smallTouchTargetsCount']} target sentuh < 44x44px")
        
    if issues:
        pages[p][vp].extend(issues)

summary_table = []
for p, vps in pages.items():
    print(f"\n=== {p} ===")
    for vp, issue_list in vps.items():
        unique_issues = list(dict.fromkeys(issue_list))
        print(f"  [{vp}]: {', '.join(unique_issues[:4])}")
