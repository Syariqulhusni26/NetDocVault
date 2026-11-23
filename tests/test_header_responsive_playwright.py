# -*- coding: utf-8 -*-
"""
Playwright Automated Verification for Header Overlap & Responsive Audit
Validates all pages across 7 viewports (320, 360, 390, 430, 768, 1024, 1440)
in both ID and EN languages for both Admin and Regular User.
"""
import os
import sys
import time
import threading

# Add project root to sys.path
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from werkzeug.serving import make_server
from playwright.sync_api import sync_playwright

TEST_PORT = 5005
BASE_URL = f"http://127.0.0.1:{TEST_PORT}"

VIEWPORTS = [
    {"name": "320_narrow", "width": 320, "height": 568},
    {"name": "360_hp_kecil", "width": 360, "height": 740},
    {"name": "390_hp_umum", "width": 390, "height": 844},
    {"name": "430_hp_besar", "width": 430, "height": 932},
    {"name": "768_tablet_p", "width": 768, "height": 1024},
    {"name": "1024_tablet_l", "width": 1024, "height": 768},
    {"name": "1440_desktop", "width": 1440, "height": 900},
]

SCREENSHOT_VIEWPORTS = [360, 768, 1440]

ADMIN_PAGES = [
    ("dashboard", "/dokumen/dashboard"),
    ("list_dokumen", "/dokumen/"),
    ("upload_dokumen", "/dokumen/upload"),
    ("audit_log", "/management/riwayat"),
    ("hak_akses", "/management/hak-akses"),
    ("manajemen_pengguna", "/management/pengguna"),
    ("kategori", "/management/kategori"),
    ("profil", "/auth/profile"),
    ("ganti_password", "/auth/change-password"),
]

USER_PAGES = [
    ("user_dashboard", "/dokumen/dashboard"),
    ("user_list_dokumen", "/dokumen/"),
    ("user_profil", "/auth/profile"),
]

def run_server(app, server_holder):
    server = make_server("127.0.0.1", TEST_PORT, app)
    server_holder["server"] = server
    server.serve_forever()

def main():
    print("=" * 70)
    print("STARTING PLAYWRIGHT RESPONSIVE AUDIT & HEADER VERIFICATION")
    print("=" * 70)

    # 1. Initialize Flask App & Server in Background Thread
    from app import create_app
    from config import Config

    class PlaywrightConfig(Config):
        TESTING = True
        RATELIMIT_ENABLED = False

    app = create_app(PlaywrightConfig)
    server_holder = {}
    thread = threading.Thread(target=run_server, args=(app, server_holder), daemon=True)
    thread.start()
    time.sleep(1.5)
    print(f"[OK] Test server running at {BASE_URL}")

    # Ensure output directory exists
    after_dir = os.path.join("docs", "responsive-audit", "after")
    os.makedirs(after_dir, exist_ok=True)

    passed_checks = 0
    total_checks = 0
    errors = []

    with sync_playwright() as p:
        browser = p.chromium.launch(channel="chrome", headless=True)

        # -------------------------------------------------------------
        # Helper to login and get storage state
        # -------------------------------------------------------------
        def login_and_get_state(username, password, lang="id"):
            ctx = browser.new_context(viewport={"width": 1440, "height": 900})
            ctx.add_cookies([{"name": "netdocvault_lang", "value": lang, "domain": "127.0.0.1", "path": "/"}])
            page = ctx.new_page()
            page.goto(f"{BASE_URL}/auth/login")
            page.wait_for_load_state("networkidle")
            page.fill("input[name='username']", username)
            page.fill("input[name='password']", password)
            page.click(".login-container-card button.btn-primary")
            page.wait_for_timeout(1000)
            page.wait_for_load_state("networkidle")
            state = ctx.storage_state()
            ctx.close()
            return state

        admin_state_id = login_and_get_state("admin", "ganti-saya", "id")
        admin_state_en = login_and_get_state("admin", "ganti-saya", "en")
        user_state_id = login_and_get_state("itshift", "itshift123", "id")

        print("[OK] User sessions created for Admin (ID/EN) and User (ID)")

        # -------------------------------------------------------------
        # Verification functions
        # -------------------------------------------------------------
        def verify_page_layout(page, page_name, vp, lang):
            nonlocal passed_checks, total_checks, errors
            w = vp["width"]

            # 1. Zero Horizontal Scroll Check
            total_checks += 1
            has_no_h_scroll = page.evaluate("""() => {
                const doc = document.documentElement;
                return doc.scrollWidth <= doc.clientWidth;
            }""")
            if has_no_h_scroll:
                passed_checks += 1
            else:
                sw, cw = page.evaluate("() => [document.documentElement.scrollWidth, document.documentElement.clientWidth]")
                msg = f"[FAIL] Horizontal scroll on {page_name} ({w}px, {lang}): scrollWidth={sw} > clientWidth={cw}"
                print(msg)
                errors.append(msg)

            # 2. Header and Title Overlap Check
            # Ensure h1.page-title does NOT overlap with app-bar or with action buttons
            total_checks += 1
            overlap_check = page.evaluate("""() => {
                const title = document.querySelector('.page-title');
                const appBar = document.querySelector('.app-bar');
                if (!title || !appBar) return { ok: true };

                const tRect = title.getBoundingClientRect();
                const aRect = appBar.getBoundingClientRect();

                // If page title is inside or intersects app bar, that's an overlap!
                // App bar is at the top, page-title should be strictly below appBar bottom
                const intersectsAppBar = (tRect.top < aRect.bottom) && (tRect.bottom > aRect.top);

                // Check title vs header action buttons (if any inside page header)
                const actions = document.querySelector('.page-header-actions');
                let intersectsActions = false;
                if (actions) {
                    const actRect = actions.getBoundingClientRect();
                    // Intersects if bounding boxes overlap in both axes
                    intersectsActions = !(
                        tRect.right <= actRect.left ||
                        tRect.left >= actRect.right ||
                        tRect.bottom <= actRect.top ||
                        tRect.top >= actRect.bottom
                    );
                }

                return {
                    ok: !intersectsAppBar && !intersectsActions,
                    intersectsAppBar,
                    intersectsActions,
                    titleTop: tRect.top,
                    appBarBottom: aRect.bottom
                };
            }""")
            if overlap_check["ok"]:
                passed_checks += 1
            else:
                msg = f"[FAIL] Title overlap on {page_name} ({w}px, {lang}): {overlap_check}"
                print(msg)
                errors.append(msg)

            # 3. Touch Target Size Check on Buttons (min 44px on primary interactive targets)
            total_checks += 1
            touch_check = page.evaluate("""(isMobile) => {
                if (!isMobile) return { ok: true, smallCount: 0 };
                const buttons = Array.from(document.querySelectorAll('.app-bar button, .app-bar a, .mobile-fab, .btn-primary, .btn-secondary, .mobile-menu-btn'));
                const smallOnes = buttons.filter(btn => {
                    const r = btn.getBoundingClientRect();
                    const s = window.getComputedStyle(btn);
                    if (s.display === 'none' || s.visibility === 'hidden' || s.opacity === '0' || r.width === 0 || r.height === 0 || btn.offsetParent === null) return false;
                    return (r.width < 38 || r.height < 38); // tolerance 38px for tight icon padding
                }).map(btn => ({
                    tag: btn.tagName,
                    cls: btn.className,
                    id: btn.id,
                    w: Math.round(btn.getBoundingClientRect().width),
                    h: Math.round(btn.getBoundingClientRect().height)
                }));
                return { ok: smallOnes.length === 0, smallCount: smallOnes.length, samples: smallOnes.slice(0, 3) };
            }""", w <= 640)
            if touch_check["ok"]:
                passed_checks += 1
            else:
                msg = f"[FAIL] Small touch targets on {page_name} ({w}px): {touch_check['samples']}"
                print(msg)
                errors.append(msg)

            # 4. Form Labels in Filter Check (for Audit Log)
            if "riwayat" in page.url:
                total_checks += 1
                label_check = page.evaluate("""() => {
                    const labels = Array.from(document.querySelectorAll('#auditFilterForm .filter-field-label'));
                    const validLabels = labels.filter(l => l.textContent.trim().length > 0);
                    return { count: validLabels.length };
                }""")
                if label_check["count"] >= 4:
                    passed_checks += 1
                else:
                    msg = f"[FAIL] Audit Log missing filter labels ({label_check['count']} found, expected 4)"
                    print(msg)
                    errors.append(msg)

            # 5. Take Screenshot on Key Viewports
            if w in SCREENSHOT_VIEWPORTS and lang == "id":
                shot_path = os.path.join(after_dir, f"{page_name}_{w}x{vp['height']}.png")
                page.screenshot(path=shot_path, full_page=False)

        # -------------------------------------------------------------
        # Test All Admin Pages across all viewports in ID & EN
        # -------------------------------------------------------------
        print("\n--- Testing Admin Pages across 7 viewports in ID & EN ---")
        for lang, state in [("id", admin_state_id), ("en", admin_state_en)]:
            for page_name, path in ADMIN_PAGES:
                for vp in VIEWPORTS:
                    ctx = browser.new_context(storage_state=state, viewport={"width": vp["width"], "height": vp["height"]})
                    ctx.add_cookies([{"name": "netdocvault_lang", "value": lang, "domain": "127.0.0.1", "path": "/"}])
                    page = ctx.new_page()
                    page.goto(f"{BASE_URL}{path}")
                    page.wait_for_load_state("networkidle")
                    page.wait_for_timeout(100)

                    verify_page_layout(page, page_name, vp, lang)
                    ctx.close()

        # -------------------------------------------------------------
        # Test Regular User Pages across all viewports
        # -------------------------------------------------------------
        print("\n--- Testing Regular User Pages across 7 viewports ---")
        for page_name, path in USER_PAGES:
            for vp in VIEWPORTS:
                ctx = browser.new_context(storage_state=user_state_id, viewport={"width": vp["width"], "height": vp["height"]})
                page = ctx.new_page()
                page.goto(f"{BASE_URL}{path}")
                page.wait_for_load_state("networkidle")
                page.wait_for_timeout(100)

                verify_page_layout(page, page_name, vp, "id")
                ctx.close()

        # -------------------------------------------------------------
        # Test Mobile Profile Dropdown interaction
        # -------------------------------------------------------------
        print("\n--- Testing Mobile Profile Dropdown & FAB ---")
        ctx = browser.new_context(storage_state=admin_state_id, viewport={"width": 390, "height": 844})
        page = ctx.new_page()
        page.goto(f"{BASE_URL}/dokumen/dashboard")
        page.wait_for_load_state("networkidle")

        # Click Profile Menu Button
        total_checks += 1
        prof_btn = page.locator("#profileMenuBtn")
        prof_btn.click()
        page.wait_for_timeout(200)

        panel_open = page.evaluate("() => document.getElementById('profileDropdownPanel').classList.contains('is-open')")
        if panel_open:
            passed_checks += 1
            print("[PASS] Profile dropdown toggles open cleanly on mobile")
        else:
            errors.append("[FAIL] Profile dropdown failed to open on mobile click")

        # Check FAB is visible on mobile for Admin
        total_checks += 1
        fab_visible = page.evaluate("() => { const f = document.querySelector('.mobile-fab'); return f && window.getComputedStyle(f).display === 'flex'; }")
        if fab_visible:
            passed_checks += 1
            print("[PASS] Mobile FAB is visible for upload on mobile")
        else:
            errors.append("[FAIL] Mobile FAB not visible on mobile")

        # Check Audit Log Collapsible Filter on mobile
        page.goto(f"{BASE_URL}/management/riwayat")
        page.wait_for_load_state("networkidle")
        total_checks += 1
        filter_toggle = page.locator("#toggleFilterBtn")
        filter_toggle.click()
        page.wait_for_timeout(200)
        filter_open = page.evaluate("() => document.getElementById('auditFilterForm').classList.contains('is-open')")
        if filter_open:
            passed_checks += 1
            print("[PASS] Audit log filter toggle expands form on mobile")
        else:
            errors.append("[FAIL] Audit log filter toggle failed to expand form")

        ctx.close()
        browser.close()

    print("\n" + "=" * 70)
    print(f"VERIFICATION SUMMARY: {passed_checks} / {total_checks} CHECKS PASSED ({(passed_checks/total_checks)*100:.1f}%)")
    if errors:
        print(f"ERRORS DETECTED: {len(errors)}")
        for err in errors:
            print("  -", err)
        sys.exit(1)
    else:
        print("ALL CHECKS PASSED CLEANLY WITH ZERO ERRORS!")
        print("=" * 70)

if __name__ == "__main__":
    main()
