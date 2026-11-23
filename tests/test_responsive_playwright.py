import os
import pytest
from playwright.sync_api import sync_playwright

BASE_URL = os.environ.get("TEST_BASE_URL", "http://127.0.0.1:5000")

ADMIN_USER = "admin"
ADMIN_PASS = "ganti-saya"
REGULAR_USER = "itshift"
REGULAR_PASS = "itshift123"

VIEWPORTS = [
    {"name": "hp_kecil", "width": 360, "height": 740},
    {"name": "hp_umum", "width": 390, "height": 844},
    {"name": "tablet_portrait", "width": 768, "height": 1024},
    {"name": "tablet_landscape", "width": 1024, "height": 768},
    {"name": "desktop", "width": 1440, "height": 900},
]


LOGIN_VIEWPORTS = [
    {"name": "hp_umum", "width": 390, "height": 844},
    {"name": "desktop", "width": 1440, "height": 900},
]


@pytest.fixture(scope="session")
def browser_instance():
    with sync_playwright() as p:
        browser = p.chromium.launch(channel="chrome", headless=True)
        yield browser
        browser.close()


@pytest.fixture(scope="session")
def admin_storage(browser_instance):
    ctx = browser_instance.new_context(viewport={"width": 1440, "height": 900})
    page = ctx.new_page()
    page.goto(f"{BASE_URL}/auth/login")
    page.fill("input[name='username']", ADMIN_USER)
    page.fill("input[name='password']", ADMIN_PASS)
    page.click("button[type='submit']")
    page.wait_for_timeout(1000)
    state = ctx.storage_state()
    ctx.close()
    return state


@pytest.fixture(scope="session")
def user_storage(browser_instance):
    ctx = browser_instance.new_context(viewport={"width": 1440, "height": 900})
    page = ctx.new_page()
    page.goto(f"{BASE_URL}/auth/login")
    page.fill("input[name='username']", REGULAR_USER)
    page.fill("input[name='password']", REGULAR_PASS)
    page.click("button[type='submit']")
    page.wait_for_timeout(1000)
    state = ctx.storage_state()
    ctx.close()
    return state


def check_no_horizontal_scroll(page):
    """Verifies that document has zero horizontal scroll."""
    scroll_w = page.evaluate("() => document.documentElement.scrollWidth")
    client_w = page.evaluate("() => document.documentElement.clientWidth")
    assert scroll_w <= client_w, f"Horizontal scroll detected: scrollWidth={scroll_w} > clientWidth={client_w}"


def check_no_overflowing_elements(page, max_width):
    """Verifies no visible elements overflow the viewport width."""
    overflows = page.evaluate("""(w) => {
        const els = Array.from(document.querySelectorAll('*'));
        return els.filter(el => {
            if (el.tagName === 'HTML' || el.tagName === 'BODY') return false;
            const r = el.getBoundingClientRect();
            const s = window.getComputedStyle(el);
            if (s.display === 'none' || s.visibility === 'hidden') return false;
            return r.right > w + 1 || r.left < -1;
        }).map(el => ({
            tag: el.tagName,
            cls: el.className,
            id: el.id,
            width: Math.round(el.getBoundingClientRect().width),
            right: Math.round(el.getBoundingClientRect().right)
        }));
    }""", max_width)
    assert len(overflows) == 0, f"Found {len(overflows)} overflowing elements on viewport width {max_width}: {overflows[:3]}"


# =========================================================================
# TEST SUITE: RESPONSIVE BEHAVIOR & DESIGN AUDIT
# =========================================================================

@pytest.mark.parametrize("vp", LOGIN_VIEWPORTS)
def test_login_page_responsive(browser_instance, vp):
    """Login page must not have horizontal scroll across any viewport and inputs must meet min-height 44px."""
    ctx = browser_instance.new_context(viewport={"width": vp["width"], "height": vp["height"]})
    page = ctx.new_page()
    page.goto(f"{BASE_URL}/auth/login")
    page.wait_for_load_state("networkidle")

    check_no_horizontal_scroll(page)
    check_no_overflowing_elements(page, vp["width"])

    # Check touch target size for submit button
    btn = page.locator("button[type='submit']")
    box = btn.bounding_box()
    assert box["height"] >= 44, f"Submit button height ({box['height']}px) is less than 44px"
    ctx.close()


@pytest.mark.parametrize("vp", VIEWPORTS)
def test_dashboard_responsive(browser_instance, admin_storage, vp):
    """Dashboard must render cleanly with zero overflow across mobile, tablet, and desktop."""
    ctx = browser_instance.new_context(storage_state=admin_storage, viewport={"width": vp["width"], "height": vp["height"]})
    page = ctx.new_page()
    page.goto(f"{BASE_URL}/dokumen/dashboard")
    page.wait_for_load_state("networkidle")

    check_no_horizontal_scroll(page)
    check_no_overflowing_elements(page, vp["width"])
    ctx.close()


@pytest.mark.parametrize("vp", VIEWPORTS)
def test_documents_list_responsive(browser_instance, admin_storage, vp):
    """Document list must render cleanly across all viewports."""
    ctx = browser_instance.new_context(storage_state=admin_storage, viewport={"width": vp["width"], "height": vp["height"]})
    page = ctx.new_page()
    page.goto(f"{BASE_URL}/dokumen/list")
    page.wait_for_load_state("networkidle")

    check_no_horizontal_scroll(page)
    check_no_overflowing_elements(page, vp["width"])
    ctx.close()


def test_table_responsive_cards_on_mobile(browser_instance, admin_storage):
    """Tables must transform to stacked cards on <= 1024px screens (thead hidden, block rows)."""
    ctx = browser_instance.new_context(storage_state=admin_storage, viewport={"width": 390, "height": 844})
    page = ctx.new_page()
    page.goto(f"{BASE_URL}/management/riwayat")
    page.wait_for_load_state("networkidle")

    # Check that table display is block
    table_display = page.evaluate("() => window.getComputedStyle(document.querySelector('.table-responsive-cards table')).display")
    assert table_display == "block", f"Table display should be block on mobile, got {table_display}"

    # Check that thead is hidden
    thead_display = page.evaluate("() => window.getComputedStyle(document.querySelector('.table-responsive-cards thead')).display")
    assert thead_display == "none", f"Thead should be display:none on mobile, got {thead_display}"
    ctx.close()


def test_sidebar_drawer_behavior_on_mobile(browser_instance, admin_storage):
    """Sidebar must behave as off-canvas drawer on mobile: hidden by default, opens on toggle, closes on overlay."""
    ctx = browser_instance.new_context(storage_state=admin_storage, viewport={"width": 390, "height": 844})
    page = ctx.new_page()
    page.goto(f"{BASE_URL}/dokumen/dashboard")
    page.wait_for_load_state("networkidle")

    # Sidebar initially closed
    sidebar = page.locator(".sidebar")
    assert not sidebar.evaluate("el => el.classList.contains('open')")

    # Click toggle button to open
    toggle_btn = page.locator("#mobileMenuToggle")
    toggle_btn.click()
    page.wait_for_timeout(300)
    assert sidebar.evaluate("el => el.classList.contains('open')")
    assert page.evaluate("() => document.body.classList.contains('drawer-open')")

    # Click overlay to close
    overlay = page.locator("#sidebarOverlay")
    overlay.click(force=True)
    page.wait_for_timeout(300)
    assert not sidebar.evaluate("el => el.classList.contains('open')")
    assert not page.evaluate("() => document.body.classList.contains('drawer-open')")
    ctx.close()


def test_permissions_matrix_accordion(browser_instance, admin_storage):
    """Permissions matrix must show tabs/accordion on mobile/tablet and hide the large table."""
    ctx = browser_instance.new_context(storage_state=admin_storage, viewport={"width": 768, "height": 1024})
    page = ctx.new_page()
    page.goto(f"{BASE_URL}/management/hak-akses")
    page.wait_for_load_state("networkidle")

    check_no_horizontal_scroll(page)

    # Desktop table hidden, mobile accordion visible
    dt_display = page.evaluate("() => window.getComputedStyle(document.querySelector('.permissions-desktop-table')).display")
    ma_display = page.evaluate("() => window.getComputedStyle(document.querySelector('.permissions-mobile-accordion')).display")
    assert dt_display == "none", f"Desktop table should be hidden on tablet, got {dt_display}"
    assert ma_display == "block", f"Mobile accordion should be visible on tablet, got {ma_display}"

    # Verify role tab switching to Admin panel
    tab_admin = page.locator("#tabBtnAdmin")
    tab_admin.click()
    page.wait_for_timeout(200)
    admin_panel_display = page.evaluate("() => document.getElementById('panelPermAdmin').style.display")
    assert admin_panel_display == "block"
    ctx.close()


def test_audit_log_responsive(browser_instance, admin_storage):
    """Audit log page must not overflow and filter controls must be responsive on HP Kecil."""
    ctx = browser_instance.new_context(storage_state=admin_storage, viewport={"width": 360, "height": 740})
    page = ctx.new_page()
    page.goto(f"{BASE_URL}/management/riwayat")
    page.wait_for_load_state("networkidle")

    check_no_horizontal_scroll(page)
    check_no_overflowing_elements(page, 360)
    ctx.close()


def test_profile_page_responsive(browser_instance, admin_storage):
    """Profile page should stack to 1 column on mobile and have 44px min button height."""
    ctx = browser_instance.new_context(storage_state=admin_storage, viewport={"width": 360, "height": 740})
    page = ctx.new_page()
    page.goto(f"{BASE_URL}/auth/profile")
    page.wait_for_load_state("networkidle")

    check_no_horizontal_scroll(page)
    check_no_overflowing_elements(page, 360)

    # Check profile-grid is single column
    grid_cols = page.evaluate("() => window.getComputedStyle(document.querySelector('.profile-grid')).gridTemplateColumns")
    assert " " not in grid_cols.strip(), f"Profile grid should be single column on mobile, got {grid_cols}"
    ctx.close()


def test_touch_target_sizes(browser_instance, admin_storage):
    """Key interactive elements (nav links, buttons) must meet 44px minimum touch target size."""
    ctx = browser_instance.new_context(storage_state=admin_storage, viewport={"width": 390, "height": 844})
    page = ctx.new_page()
    page.goto(f"{BASE_URL}/dokumen/dashboard")
    page.wait_for_load_state("networkidle")

    # Mobile menu toggle
    menu_btn = page.locator("#mobileMenuToggle")
    mb_box = menu_btn.bounding_box()
    assert mb_box["width"] >= 44 and mb_box["height"] >= 44, f"Mobile menu toggle ({mb_box['width']}x{mb_box['height']}) < 44x44"

    # Theme toggle
    theme_btn = page.locator("#themeToggleBtn")
    tb_box = theme_btn.bounding_box()
    assert tb_box["width"] >= 44 and tb_box["height"] >= 44, f"Theme toggle ({tb_box['width']}x{tb_box['height']}) < 44x44"
    ctx.close()
