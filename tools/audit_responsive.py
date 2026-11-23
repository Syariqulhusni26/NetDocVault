import os
import sys
import json
import time
from playwright.sync_api import sync_playwright

BASE_URL = "http://127.0.0.1:5000"
BEFORE_DIR = os.path.abspath("docs/responsive-audit/before")
AFTER_DIR = os.path.abspath("docs/responsive-audit/after")
os.makedirs(BEFORE_DIR, exist_ok=True)
os.makedirs(AFTER_DIR, exist_ok=True)

VIEWPORTS = [
    {"name": "hp_kecil", "width": 360, "height": 740, "device": "HP Kecil (360x740)"},
    {"name": "hp_umum", "width": 390, "height": 844, "device": "HP Umum (390x844)"},
    {"name": "hp_besar", "width": 430, "height": 932, "device": "HP Besar (430x932)"},
    {"name": "hp_landscape", "width": 844, "height": 390, "device": "HP Landscape (844x390)"},
    {"name": "tablet_portrait_768", "width": 768, "height": 1024, "device": "Tablet Portrait (768x1024)"},
    {"name": "tablet_portrait_820", "width": 820, "height": 1180, "device": "Tablet Portrait (820x1180)"},
    {"name": "tablet_landscape_1024", "width": 1024, "height": 768, "device": "Tablet Landscape (1024x768)"},
    {"name": "tablet_landscape_1180", "width": 1180, "height": 820, "device": "Tablet Landscape (1180x820)"},
    {"name": "laptop", "width": 1366, "height": 768, "device": "Laptop (1366x768)"},
    {"name": "desktop", "width": 1440, "height": 900, "device": "Desktop (1440x900)"},
]

PAGES = [
    {"slug": "login", "url": "/auth/login", "role": "anon", "name": "Login"},
    {"slug": "dashboard", "url": "/dokumen/dashboard", "role": "admin", "name": "Dashboard"},
    {"slug": "daftar_dokumen", "url": "/dokumen/list", "role": "admin", "name": "Daftar Dokumen"},
    {"slug": "upload_dokumen", "url": "/dokumen/upload", "role": "admin", "name": "Upload Dokumen"},
    {"slug": "detail_dokumen", "url": "/dokumen/1", "role": "admin", "name": "Detail Dokumen"},
    {"slug": "diff_viewer", "url": "/dokumen/1/diff?v1=1&v2=2", "role": "admin", "name": "Diff Viewer"},
    {"slug": "rollback", "url": "/dokumen/1/rollback/1", "role": "admin", "name": "Rollback Versi"},
    {"slug": "audit_log", "url": "/management/riwayat", "role": "admin", "name": "Riwayat / Audit Log"},
    {"slug": "hak_akses", "url": "/management/hak-akses", "role": "admin", "name": "Hak Akses"},
    {"slug": "pengguna", "url": "/management/pengguna", "role": "admin", "name": "Pengguna"},
    {"slug": "kategori", "url": "/management/kategori", "role": "admin", "name": "Kategori"},
    {"slug": "profil", "url": "/auth/profile", "role": "admin", "name": "Profil Pengguna"},
    {"slug": "error_404", "url": "/halaman-tidak-ditemukan-404", "role": "admin", "name": "Error 404"},
    # User biasa pages
    {"slug": "user_dashboard", "url": "/dokumen/dashboard", "role": "user", "name": "Dashboard (User)"},
    {"slug": "user_daftar_dokumen", "url": "/dokumen/list", "role": "user", "name": "Daftar Dokumen (User)"},
    {"slug": "user_profil", "url": "/auth/profile", "role": "user", "name": "Profil (User)"},
]

JS_AUDIT_ELEMENTS = """() => {
    const scrollWidth = document.documentElement.scrollWidth;
    const clientWidth = document.documentElement.clientWidth;
    const hasHorizontalScroll = scrollWidth > clientWidth;
    
    // Find overflowing elements
    const overflowingElements = [];
    const all = document.querySelectorAll('*');
    for (let el of all) {
        if (el.tagName === 'HTML' || el.tagName === 'BODY') continue;
        const rect = el.getBoundingClientRect();
        if (rect.right > window.innerWidth + 1 || rect.left < -1) {
            let desc = el.tagName.toLowerCase();
            if (el.id) desc += '#' + el.id;
            if (el.className && typeof el.className === 'string') {
                desc += '.' + el.className.trim().split(/\\s+/).slice(0, 2).join('.');
            }
            // filter out hidden/display none
            const style = window.getComputedStyle(el);
            if (style.display !== 'none' && style.visibility !== 'hidden' && rect.width > 0 && rect.height > 0) {
                overflowingElements.push({
                    selector: desc,
                    rect: { left: Math.round(rect.left), right: Math.round(rect.right), width: Math.round(rect.width) },
                    overflowPx: Math.round(rect.right - window.innerWidth)
                });
            }
        }
    }

    // Touch targets < 44x44
    const smallTouchTargets = [];
    const interactive = document.querySelectorAll('button, a, input[type="submit"], input[type="button"], select, .btn, .btn-icon, .nav-item');
    for (let el of interactive) {
        const style = window.getComputedStyle(el);
        if (style.display === 'none' || style.visibility === 'hidden') continue;
        const rect = el.getBoundingClientRect();
        if (rect.width > 0 && rect.height > 0) {
            if (rect.width < 44 || rect.height < 44) {
                let desc = el.tagName.toLowerCase();
                if (el.id) desc += '#' + el.id;
                if (el.className && typeof el.className === 'string') {
                    desc += '.' + el.className.trim().split(/\\s+/).slice(0, 2).join('.');
                }
                const text = (el.innerText || el.getAttribute('aria-label') || el.getAttribute('title') || '').trim().slice(0, 25);
                smallTouchTargets.push({
                    selector: desc,
                    text: text,
                    size: `${Math.round(rect.width)}x${Math.round(rect.height)}`
                });
            }
        }
    }

    // Tables check
    const tables = [];
    for (let t of document.querySelectorAll('table')) {
        const parent = t.parentElement;
        const rect = t.getBoundingClientRect();
        tables.push({
            tableWidth: Math.round(rect.width),
            parentWidth: Math.round(parent.getBoundingClientRect().width),
            scrollable: t.scrollWidth > parent.clientWidth,
            isTransformedToCards: window.getComputedStyle(t).display === 'block'
        });
    }

    return {
        scrollWidth,
        clientWidth,
        hasHorizontalScroll,
        overflowingCount: overflowingElements.length,
        overflowingElements: overflowingElements.slice(0, 10),
        smallTouchTargetsCount: smallTouchTargets.length,
        smallTouchTargets: smallTouchTargets.slice(0, 10),
        tables
    };
}"""

def run_audit(target_dir_name="before"):
    out_dir = os.path.abspath(f"docs/responsive-audit/{target_dir_name}")
    os.makedirs(out_dir, exist_ok=True)
    report_file = os.path.join(out_dir, "audit_raw.json")
    
    results = []

    with sync_playwright() as p:
        browser = p.chromium.launch(channel="chrome", headless=True)
        
        # 1. Login as Admin
        admin_ctx = browser.new_context(viewport={"width": 1440, "height": 900})
        admin_page = admin_ctx.new_page()
        admin_page.goto(f"{BASE_URL}/auth/login")
        admin_page.fill("input[name='username']", "admin")
        admin_page.fill("input[name='password']", "ganti-saya")
        admin_page.click("button[type='submit']")
        admin_page.wait_for_timeout(1000)
        admin_state = admin_ctx.storage_state()
        admin_ctx.close()

        # 2. Login as User
        user_ctx = browser.new_context(viewport={"width": 1440, "height": 900})
        user_page = user_ctx.new_page()
        user_page.goto(f"{BASE_URL}/auth/login")
        user_page.fill("input[name='username']", "itshift")
        user_page.fill("input[name='password']", "itshift123")
        user_page.click("button[type='submit']")
        user_page.wait_for_timeout(1000)
        user_state = user_ctx.storage_state()
        user_ctx.close()

        print("Authentication states established.")

        # Key viewports to audit extensively
        # We will audit each page across representative mobile (360, 390), landscape (844x390), tablet (768, 820, 1024), and desktop (1366, 1440)
        audit_viewports = VIEWPORTS

        for p_info in PAGES:
            print(f"\\n--- Auditing: {p_info['name']} ({p_info['url']}) ---")
            state = None
            if p_info["role"] == "admin":
                state = admin_state
            elif p_info["role"] == "user":
                state = user_state

            for vp in audit_viewports:
                for theme in ["light", "dark"]:
                    ctx = browser.new_context(
                        viewport={"width": vp["width"], "height": vp["height"]},
                        storage_state=state
                    )
                    page = ctx.new_page()

                    try:
                        resp = page.goto(f"{BASE_URL}{p_info['url']}", wait_until="networkidle", timeout=8000)
                    except Exception as e:
                        try:
                            resp = page.goto(f"{BASE_URL}{p_info['url']}", wait_until="load", timeout=8000)
                        except Exception as e2:
                            print(f"Error loading {p_info['slug']} at {vp['width']}x{vp['height']}: {e2}")
                            ctx.close()
                            continue

                    # Apply theme
                    if theme == "dark":
                        page.evaluate("document.documentElement.setAttribute('data-theme', 'dark');")
                    else:
                        page.evaluate("document.documentElement.removeAttribute('data-theme');")
                    page.wait_for_timeout(200)

                    # Evaluate responsive metrics
                    audit_res = page.evaluate(JS_AUDIT_ELEMENTS)

                    # Take screenshot for key devices (390x844 HP, 768x1024 Tablet, 1440x900 Desktop, 844x390 Landscape)
                    screenshot_name = f"{p_info['slug']}_{vp['width']}x{vp['height']}_{theme}.png"
                    screenshot_path = os.path.join(out_dir, screenshot_name)
                    
                    # Capture screenshot
                    if vp["width"] in [360, 390, 768, 844, 1024, 1440]:
                        try:
                            page.screenshot(path=screenshot_path, full_page=False)
                        except Exception as e:
                            pass

                    record = {
                        "page": p_info["name"],
                        "slug": p_info["slug"],
                        "url": p_info["url"],
                        "role": p_info["role"],
                        "viewport": vp["device"],
                        "width": vp["width"],
                        "height": vp["height"],
                        "theme": theme,
                        "hasHorizontalScroll": audit_res["hasHorizontalScroll"],
                        "scrollWidth": audit_res["scrollWidth"],
                        "clientWidth": audit_res["clientWidth"],
                        "overflowingCount": audit_res["overflowingCount"],
                        "overflowingElements": audit_res["overflowingElements"],
                        "smallTouchTargetsCount": audit_res["smallTouchTargetsCount"],
                        "smallTouchTargets": audit_res["smallTouchTargets"],
                        "tables": audit_res["tables"],
                        "screenshot": screenshot_name if os.path.exists(screenshot_path) else None
                    }
                    results.append(record)

                    if audit_res["hasHorizontalScroll"]:
                        print(f"  [HORIZONTAL SCROLL] {vp['device']} | {theme} | {audit_res['scrollWidth']}px > {audit_res['clientWidth']}px | Overflow: {len(audit_res['overflowingElements'])} elements")
                    
                    ctx.close()

        browser.close()

    with open(report_file, "w", encoding="utf-8") as f:
        json.dump(results, f, indent=2)

    print(f"\\nAudit finished! Total checks: {len(results)}. Results saved to {report_file}")

if __name__ == "__main__":
    mode = sys.argv[1] if len(sys.argv) > 1 else "before"
    run_audit(mode)
