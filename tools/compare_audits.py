import json

with open('docs/responsive-audit/before/audit_raw.json', 'r', encoding='utf-8') as f:
    before = json.load(f)

with open('docs/responsive-audit/after/audit_raw.json', 'r', encoding='utf-8') as f:
    after = json.load(f)

print(f"Total Before: {len(before)}, Total After: {len(after)}")

before_scroll = [d for d in before if d['hasHorizontalScroll']]
after_scroll = [d for d in after if d['hasHorizontalScroll']]
print(f"Horizontal Scroll: Before = {len(before_scroll)}, After = {len(after_scroll)}")

# Overflowing elements count
before_overflow = sum(d['overflowingCount'] for d in before)
after_overflow = sum(d['overflowingCount'] for d in after)
print(f"Overflowing Elements Count: Before = {before_overflow}, After = {after_overflow}")

# Small touch targets count
before_touch = sum(d['smallTouchTargetsCount'] for d in before)
after_touch = sum(d['smallTouchTargetsCount'] for d in after)
print(f"Small Touch Targets Count: Before = {before_touch}, After = {after_touch}")

# Check any remaining overflow in after
print("\n--- Details of Remaining After Overflow (if any) ---")
for d in after:
    if d['overflowingCount'] > 0:
        print(f"Page: {d['page']} | Viewport: {d['viewport']} | Elements: {[e['selector'] for e in d['overflowingElements']]}")
