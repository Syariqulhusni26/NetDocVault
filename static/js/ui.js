/**
 * NetDocVault UI Script - Ember Dashboard Theme
 * Pure Vanilla JavaScript (No Frameworks)
 */

// Initialize immediately before paint to prevent flicker
(function () {
  const savedTheme = localStorage.getItem('netdocvault-theme') || 'system';
  const prefersDark = window.matchMedia('(prefers-color-scheme: dark)').matches;
  if (savedTheme === 'dark' || (savedTheme === 'system' && prefersDark)) {
    document.documentElement.setAttribute('data-theme', 'dark');
  } else {
    document.documentElement.removeAttribute('data-theme');
  }
})();

document.addEventListener('DOMContentLoaded', () => {
  initThemeToggle();
  initSidebar();
  initToastFromFlashes();
  initConfirmModals();
  initFormValidation();
  initTimeAgo();
  initCountUp();
  initNotificationDropdown();
  initProfileDropdown();
  initCollapsibleFilters();
  initResponsiveSearchPlaceholders();
  initAvatarCropper();
});

/* ==========================================================================
   Theme Management with Circular View Transitions API
   ========================================================================== */
function initThemeToggle() {
  const toggleBtn = document.getElementById('themeToggleBtn');
  if (!toggleBtn) return;

  toggleBtn.addEventListener('click', (e) => {
    const current = document.documentElement.getAttribute('data-theme') === 'dark' ? 'dark' : 'light';
    const next = current === 'dark' ? 'light' : 'dark';

    // Check if View Transitions API is supported
    if (!document.startViewTransition || window.matchMedia('(prefers-reduced-motion: reduce)').matches) {
      applyTheme(next);
      return;
    }

    const x = e.clientX || window.innerWidth / 2;
    const y = e.clientY || 0;
    const endRadius = Math.hypot(
      Math.max(x, window.innerWidth - x),
      Math.max(y, window.innerHeight - y)
    );

    const transition = document.startViewTransition(() => {
      applyTheme(next);
    });

    transition.ready.then(() => {
      const clipPath = [
        `circle(0px at ${x}px ${y}px)`,
        `circle(${endRadius}px at ${x}px ${y}px)`
      ];
      document.documentElement.animate(
        {
          clipPath: current === 'dark' ? [...clipPath].reverse() : clipPath
        },
        {
          duration: 400,
          easing: 'ease-in-out',
          pseudoElement: current === 'dark' ? '::view-transition-old(root)' : '::view-transition-new(root)'
        }
      );
    });
  });

  // Listen to system dark mode changes
  window.matchMedia('(prefers-color-scheme: dark)').addEventListener('change', (e) => {
    const saved = localStorage.getItem('netdocvault-theme');
    if (!saved || saved === 'system') {
      applyTheme(e.matches ? 'dark' : 'light', false);
    }
  });
}

function applyTheme(theme, save = true) {
  if (theme === 'dark') {
    document.documentElement.setAttribute('data-theme', 'dark');
  } else {
    document.documentElement.removeAttribute('data-theme');
  }

  if (save) {
    localStorage.setItem('netdocvault-theme', theme);
    // Sync with backend API
    fetch('/api/theme', {
      method: 'POST',
      headers: {
        'Content-Type': 'application/json',
        'X-CSRFToken': getCsrfToken()
      },
      body: JSON.stringify({ theme })
    }).catch(() => {});
  }

  // Trigger chart re-render if chart exists
  if (window.onThemeChanged) {
    window.onThemeChanged(theme);
  }
}

/* ==========================================================================
   Sidebar Management (Collapse Desktop + Mobile Drawer)
   ========================================================================== */
function initSidebar() {
  const sidebar = document.getElementById('appSidebar');
  const overlay = document.getElementById('sidebarOverlay');
  const desktopToggle = document.getElementById('sidebarDesktopToggle');
  const mobileToggle = document.getElementById('mobileMenuToggle');

  function openDrawer() {
    if (!sidebar) return;
    sidebar.classList.add('open');
    if (overlay) overlay.classList.add('active');
    document.body.classList.add('drawer-open');
  }

  function closeDrawer() {
    if (!sidebar) return;
    sidebar.classList.remove('open');
    if (overlay) overlay.classList.remove('active');
    document.body.classList.remove('drawer-open');
  }

  // Restore desktop collapsed preference (> 1024px)
  const isCollapsed = localStorage.getItem('netdocvault-sidebar-collapsed') === 'true';
  if (sidebar && isCollapsed && window.innerWidth > 1024) {
    sidebar.classList.add('collapsed');
  }

  if (desktopToggle && sidebar) {
    desktopToggle.addEventListener('click', () => {
      sidebar.classList.toggle('collapsed');
      localStorage.setItem('netdocvault-sidebar-collapsed', sidebar.classList.contains('collapsed'));
    });
  }

  if (mobileToggle) {
    mobileToggle.addEventListener('click', (e) => {
      e.stopPropagation();
      openDrawer();
    });
  }

  if (overlay) {
    overlay.addEventListener('click', closeDrawer);
    overlay.addEventListener('touchstart', closeDrawer, { passive: true });
  }

  // Close drawer on clicking any nav link on mobile/tablet
  if (sidebar) {
    sidebar.querySelectorAll('.nav-item').forEach(link => {
      link.addEventListener('click', () => {
        if (window.innerWidth <= 1024) {
          closeDrawer();
        }
      });
    });
  }

  // Close on Escape key
  document.addEventListener('keydown', (e) => {
    if (e.key === 'Escape' && sidebar && sidebar.classList.contains('open')) {
      closeDrawer();
    }
  });

  // Handle window resize from mobile to desktop
  window.addEventListener('resize', () => {
    if (window.innerWidth > 1024 && sidebar && sidebar.classList.contains('open')) {
      closeDrawer();
    }
  });
}

/* ==========================================================================
   Toast Notification System (Pure Vanilla JS)
   ========================================================================== */
function getOrCreateToastContainer() {
  let container = document.querySelector('.toast-container');
  if (!container) {
    container = document.createElement('div');
    container.className = 'toast-container';
    document.body.appendChild(container);
  }
  return container;
}

window.showToast = function (message, type = 'info', duration = 5000) {
  const container = getOrCreateToastContainer();
  const toast = document.createElement('div');
  toast.className = `toast toast-${type}`;

  const icons = {
    success: '✓',
    error: '✕',
    warning: '⚠',
    info: 'ℹ'
  };

  toast.innerHTML = `
    <div class="toast-icon">${icons[type] || 'ℹ'}</div>
    <div class="toast-body">${message}</div>
    <button type="button" class="toast-close" aria-label="Tutup">&times;</button>
    <div class="toast-progress" style="animation-duration: ${duration}ms;"></div>
  `;

  container.appendChild(toast);

  const closeBtn = toast.querySelector('.toast-close');
  const dismiss = () => {
    toast.classList.add('toast-hiding');
    setTimeout(() => toast.remove(), 300);
  };

  closeBtn.addEventListener('click', dismiss);
  const timer = setTimeout(dismiss, duration);

  toast.addEventListener('mouseenter', () => clearTimeout(timer));
  toast.addEventListener('mouseleave', () => setTimeout(dismiss, 2000));
};

function initToastFromFlashes() {
  const flashElements = document.querySelectorAll('.server-flash-msg');
  flashElements.forEach((el) => {
    const category = el.getAttribute('data-category') || 'info';
    const message = el.textContent.trim();
    if (message) {
      const typeMap = {
        message: 'info',
        error: 'error',
        danger: 'error',
        warning: 'warning',
        success: 'success',
        info: 'info'
      };
      window.showToast(message, typeMap[category] || 'info');
    }
    el.remove();
  });
}

/* ==========================================================================
   Custom Confirmation Modal System
   ========================================================================== */
function initConfirmModals() {
  const cancelText = window.t ? window.t('common.cancel') : 'Batal';
  const proceedText = window.t ? window.t('common.confirm') : 'Lanjutkan';
  const defaultTitle = window.t ? window.t('common.confirm') : 'Konfirmasi Tindakan';

  let modalBackdrop = document.getElementById('globalConfirmModal');
  if (!modalBackdrop) {
    modalBackdrop = document.createElement('div');
    modalBackdrop.id = 'globalConfirmModal';
    modalBackdrop.className = 'modal-backdrop';
    modalBackdrop.innerHTML = `
      <div class="modal-content">
        <div class="modal-icon" id="confirmModalIcon">
          <svg xmlns="http://www.w3.org/2000/svg" width="28" height="28" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><circle cx="12" cy="12" r="10"/><path d="M12 16v-4"/><path d="M12 8h.01"/></svg>
        </div>
        <h3 class="modal-title" id="confirmModalTitle">${defaultTitle}</h3>
        <p class="modal-desc" id="confirmModalDesc"></p>
        <div class="modal-actions">
          <button type="button" class="btn btn-secondary" id="confirmModalCancel">${cancelText}</button>
          <button type="button" class="btn btn-primary" id="confirmModalProceed">${proceedText}</button>
        </div>
      </div>
    `;
    document.body.appendChild(modalBackdrop);
  }

  const cancelBtn = document.getElementById('confirmModalCancel');
  const proceedBtn = document.getElementById('confirmModalProceed');

  function openConfirm(title, message, isDanger = false, onConfirm) {
    document.getElementById('confirmModalTitle').textContent = title || defaultTitle;
    document.getElementById('confirmModalDesc').textContent = message || (window.t ? window.t('modal.delete_confirm') : 'Apakah Anda yakin ingin melanjutkan tindakan ini?');

    const iconDiv = document.getElementById('confirmModalIcon');
    if (isDanger) {
      proceedBtn.className = 'btn btn-danger';
      iconDiv.style.backgroundColor = 'var(--chip-red-bg)';
      iconDiv.style.color = 'var(--chip-red-text)';
    } else {
      proceedBtn.className = 'btn btn-primary';
      iconDiv.style.backgroundColor = 'var(--chip-blue-bg)';
      iconDiv.style.color = 'var(--chip-blue-text)';
    }

    modalBackdrop.classList.add('is-open');

    const handleCancel = () => {
      modalBackdrop.classList.remove('is-open');
      cleanup();
    };

    const handleProceed = () => {
      modalBackdrop.classList.remove('is-open');
      cleanup();
      if (onConfirm) onConfirm();
    };

    const cleanup = () => {
      cancelBtn.removeEventListener('click', handleCancel);
      proceedBtn.removeEventListener('click', handleProceed);
    };

    cancelBtn.addEventListener('click', handleCancel);
    proceedBtn.addEventListener('click', handleProceed);
  }

  // Intercept data-confirm elements
  document.addEventListener('submit', (e) => {
    const form = e.target;
    if (form.hasAttribute('data-confirm') && !form.dataset.confirmed) {
      e.preventDefault();
      const message = form.getAttribute('data-confirm');
      const isDanger = form.hasAttribute('data-danger');
      openConfirm('Konfirmasi Tindakan', message, isDanger, () => {
        form.dataset.confirmed = 'true';
        form.submit();
      });
    }
  });
}

/* ==========================================================================
   Form Validation & Submit Loading State
   ========================================================================== */
function initFormValidation() {
  document.querySelectorAll('form').forEach((form) => {
    form.addEventListener('submit', (e) => {
      if (!form.checkValidity()) {
        e.preventDefault();
        const firstInvalid = form.querySelector(':invalid');
        if (firstInvalid) {
          firstInvalid.classList.add('is-invalid');
          firstInvalid.focus();
        }
        return;
      }

      // Add loading spinner to submit button
      const submitBtn = form.querySelector('button[type="submit"]:not(.no-spin)');
      if (submitBtn && !submitBtn.disabled) {
        submitBtn.disabled = true;
        const originalText = submitBtn.innerHTML;
        const loadingText = window.t ? window.t('common.loading') : 'Memproses...';
        submitBtn.innerHTML = `
          <svg class="animate-spin" style="animation: spin 1s linear infinite; width:16px; height:16px; display:inline-block; vertical-align:middle; margin-right:6px;" xmlns="http://www.w3.org/2000/svg" fill="none" viewBox="0 0 24 24">
            <circle cx="12" cy="12" r="10" stroke="currentColor" stroke-width="4" style="opacity:0.25;"></circle>
            <path fill="currentColor" d="M4 12a8 8 0 018-8v8H4z"></path>
          </svg> ${loadingText}
        `;
        // Restore if user navigates back
        window.addEventListener('pageshow', () => {
          submitBtn.disabled = false;
          submitBtn.innerHTML = originalText;
        });
      }
    });

    // Real-time input validation cleanup
    form.querySelectorAll('.form-control').forEach((input) => {
      input.addEventListener('input', () => {
        if (input.checkValidity()) {
          input.classList.remove('is-invalid');
          input.classList.add('is-valid');
        } else {
          input.classList.remove('is-valid');
        }
      });
    });
  });

  // Password Strength Bar
  const passwordInput = document.getElementById('new_password') || document.getElementById('password');
  const strengthMeter = document.getElementById('passwordStrengthBar');
  if (passwordInput && strengthMeter) {
    passwordInput.addEventListener('input', () => {
      const val = passwordInput.value;
      let score = 0;
      if (val.length >= 6) score += 25;
      if (val.length >= 10) score += 25;
      if (/[A-Z]/.test(val) && /[a-z]/.test(val)) score += 25;
      if (/[0-9]/.test(val) || /[^A-Za-z0-9]/.test(val)) score += 25;

      strengthMeter.style.width = score + '%';
      if (score <= 25) {
        strengthMeter.style.backgroundColor = '#EF4444';
      } else if (score <= 50) {
        strengthMeter.style.backgroundColor = '#F59E0B';
      } else if (score <= 75) {
        strengthMeter.style.backgroundColor = '#3B82F6';
      } else {
        strengthMeter.style.backgroundColor = '#22C55E';
      }
    });
  }
}

/* ==========================================================================
   Localized Relative Time (TimeAgo)
   ========================================================================== */
function initTimeAgo() {
  const elements = document.querySelectorAll('.time-ago');
  elements.forEach((el) => {
    const raw = el.getAttribute('data-time');
    if (!raw) return;
    if (window.I18N && window.I18N.timeAgo) {
      el.title = el.textContent.trim() || raw;
      el.textContent = window.I18N.timeAgo(raw);
    }
  });
}

/* ==========================================================================
   Count-Up Animation on Stats Numbers
   ========================================================================== */
function initCountUp() {
  const numbers = document.querySelectorAll('.count-up');
  numbers.forEach((el) => {
    const target = parseInt(el.textContent.replace(/[^0-9]/g, ''), 10);
    if (isNaN(target) || target === 0) return;

    let current = 0;
    const duration = 800;
    const stepTime = Math.max(16, duration / target);
    const increment = Math.ceil(target / (duration / stepTime));

    const timer = setInterval(() => {
      current += increment;
      if (current >= target) {
        current = target;
        clearInterval(timer);
      }
      el.textContent = window.I18N ? window.I18N.formatNumber(current) : current.toLocaleString('id-ID');
    }, stepTime);
  });
}

/* ==========================================================================
   Notification Bell Dropdown
   ========================================================================== */
function initNotificationDropdown() {
  const bellBtn = document.getElementById('notifBellBtn');
  const panel = document.getElementById('notifDropdownPanel');
  if (!bellBtn || !panel) return;

  bellBtn.addEventListener('click', (e) => {
    e.stopPropagation();
    panel.classList.toggle('is-open');

    // Fetch live notifications if panel just opened
    if (panel.classList.contains('is-open')) {
      fetch('/api/notifications')
        .then((r) => r.json())
        .then((data) => {
          if (data.status === 'success' && data.items.length > 0) {
            const list = panel.querySelector('.notif-list');
            if (list) {
              list.innerHTML = data.items.map((item) => `
                <div class="dropdown-item">
                  <div class="chip-dot" style="background-color: ${item.type === 'security' ? 'var(--accent)' : 'var(--primary)'}"></div>
                  <div>
                    <div style="font-weight: 600; font-size: 0.85rem;">${item.action}</div>
                    <div class="text-sm text-muted">${item.detail}</div>
                    <div class="text-xs text-muted" style="margin-top: 2px;">${item.time} &middot; ${item.user}</div>
                  </div>
                </div>
              `).join('');
            }
          }
        })
        .catch(() => {});
    }
  });

  document.addEventListener('click', (e) => {
    if (!panel.contains(e.target) && !bellBtn.contains(e.target)) {
      panel.classList.remove('is-open');
    }
  });
}

/* ==========================================================================
   Profile Avatar Cropping & Upload (Pure Canvas)
   ========================================================================== */
function initAvatarCropper() {
  const avatarInput = document.getElementById('avatarFileInput');
  const previewImg = document.getElementById('avatarCropPreview');
  const placeholder = document.getElementById('avatarPlaceholder');
  const uploadForm = document.getElementById('avatarUploadForm');
  if (!avatarInput || !uploadForm) return;

  avatarInput.addEventListener('change', () => {
    const file = avatarInput.files[0];
    if (file) {
      // Validate file format
      const validTypes = ['image/jpeg', 'image/png', 'image/webp'];
      if (!validTypes.includes(file.type)) {
        if (typeof showToast === 'function') {
          showToast('Format foto profil harus JPG, PNG, atau WEBP.', 'error');
        } else {
          alert('Format foto profil harus JPG, PNG, atau WEBP.');
        }
        return;
      }

      const reader = new FileReader();
      reader.onload = (e) => {
        if (previewImg) {
          previewImg.src = e.target.result;
          previewImg.style.display = 'block';
        }
        if (placeholder) {
          placeholder.style.display = 'none';
        }
        if (typeof showToast === 'function') {
          showToast('Mengunggah foto profil baru...', 'info');
        }
        uploadForm.submit();
      };
      reader.readAsDataURL(file);
    }
  });
}

/* ==========================================================================
   Profile Avatar Dropdown / Bottom Sheet
   ========================================================================== */
function initProfileDropdown() {
  const btn = document.getElementById('profileMenuBtn');
  const panel = document.getElementById('profileDropdownPanel');
  const notifPanel = document.getElementById('notifDropdownPanel');
  if (!btn || !panel) return;

  btn.addEventListener('click', (e) => {
    e.stopPropagation();
    if (notifPanel) notifPanel.classList.remove('is-open');
    panel.classList.toggle('is-open');
    btn.setAttribute('aria-expanded', panel.classList.contains('is-open') ? 'true' : 'false');
  });

  document.addEventListener('click', (e) => {
    if (!panel.contains(e.target) && !btn.contains(e.target)) {
      panel.classList.remove('is-open');
      btn.setAttribute('aria-expanded', 'false');
    }
  });

  document.addEventListener('keydown', (e) => {
    if (e.key === 'Escape') {
      panel.classList.remove('is-open');
      btn.setAttribute('aria-expanded', 'false');
    }
  });
}

/* ==========================================================================
   Collapsible Filters for Mobile (Audit Log, etc.)
   ========================================================================== */
function initCollapsibleFilters() {
  const toggleBtn = document.getElementById('toggleFilterBtn');
  const form = document.getElementById('auditFilterForm');
  if (!toggleBtn || !form) return;

  toggleBtn.addEventListener('click', () => {
    const isOpen = form.classList.toggle('is-open');
    toggleBtn.setAttribute('aria-expanded', isOpen ? 'true' : 'false');
  });
}

/* ==========================================================================
   Responsive Search Input Placeholders
   ========================================================================== */
function initResponsiveSearchPlaceholders() {
  const inputs = document.querySelectorAll('input[data-short-placeholder]');
  if (!inputs.length) return;

  function updatePlaceholders() {
    const isMobile = window.innerWidth <= 640;
    inputs.forEach((input) => {
      const short = input.getAttribute('data-short-placeholder');
      const orig = input.getAttribute('data-original-placeholder') || input.getAttribute('placeholder');
      if (!input.getAttribute('data-original-placeholder')) {
        input.setAttribute('data-original-placeholder', orig);
      }
      input.placeholder = (isMobile && short) ? short : orig;
    });
  }

  updatePlaceholders();
  window.addEventListener('resize', updatePlaceholders);
}

/* Helper to get CSRF token from page meta or form */
function getCsrfToken() {
  const meta = document.querySelector('meta[name="csrf-token"]');
  if (meta) return meta.getAttribute('content');
  const input = document.querySelector('input[name="csrf_token"]');
  return input ? input.value : '';
}
