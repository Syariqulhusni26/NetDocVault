/**
 * NetDocVault - Access Control (Hak Akses) & Per-User Modal Controller
 * Pure Vanilla JS (No Frameworks, CSP-Safe)
 */
(function () {
  'use strict';

  function tr(key, params) {
    return typeof window.t === 'function' ? window.t(key, params) : key;
  }

  function csrfToken() {
    if (typeof window.getCsrfToken === 'function') return window.getCsrfToken();
    const meta = document.querySelector('meta[name="csrf-token"]');
    return meta ? meta.getAttribute('content') : '';
  }

  function esc(str) {
    const div = document.createElement('div');
    div.textContent = str == null ? '' : String(str);
    return div.innerHTML;
  }

  /* ── Top-Level Page Tabs (Per User vs Role Matrix) ── */
  const tabUsersBtn = document.getElementById('permTabUsers');
  const tabRolesBtn = document.getElementById('permTabRoles');
  const panelUsers = document.getElementById('permPanelUsers');
  const panelRoles = document.getElementById('permPanelRoles');

  function activateMainTab(tab) {
    const showUsers = tab === 'users';
    if (tabUsersBtn) tabUsersBtn.classList.toggle('active', showUsers);
    if (tabRolesBtn) tabRolesBtn.classList.toggle('active', !showUsers);
    if (panelUsers) panelUsers.style.display = showUsers ? 'block' : 'none';
    if (panelRoles) panelRoles.style.display = showUsers ? 'none' : 'block';
  }

  if (tabUsersBtn) tabUsersBtn.addEventListener('click', () => activateMainTab('users'));
  if (tabRolesBtn) tabRolesBtn.addEventListener('click', () => activateMainTab('roles'));

  /* ── User Table Search & Role Filter ── */
  const userSearchInput = document.getElementById('permUserSearch');
  const roleFilterSelect = document.getElementById('permRoleFilter');
  const userTableRows = Array.from(document.querySelectorAll('.perm-user-row'));
  const noMatchRow = document.getElementById('permNoUsersMatch');

  function applyUserFilter() {
    const q = (userSearchInput ? userSearchInput.value : '').trim().toLowerCase();
    const roleVal = roleFilterSelect ? roleFilterSelect.value : '';
    let visibleCount = 0;

    userTableRows.forEach((trEl) => {
      const hay = (trEl.getAttribute('data-search') || '').toLowerCase();
      const rowRole = trEl.getAttribute('data-role') || '';
      const matches = (!q || hay.includes(q)) && (!roleVal || rowRole === roleVal);
      trEl.style.display = matches ? '' : 'none';
      if (matches) visibleCount += 1;
    });

    if (noMatchRow) {
      noMatchRow.style.display = visibleCount === 0 ? '' : 'none';
    }
  }

  if (userSearchInput) userSearchInput.addEventListener('input', applyUserFilter);
  if (roleFilterSelect) roleFilterSelect.addEventListener('change', applyUserFilter);

  /* ── Mobile Accordion Role Switcher inside Role Matrix ── */
  const tabBtnUser = document.getElementById('tabBtnUser');
  const tabBtnAdmin = document.getElementById('tabBtnAdmin');
  const panelPermUser = document.getElementById('panelPermUser');
  const panelPermAdmin = document.getElementById('panelPermAdmin');

  function switchMobileRoleTab(role) {
    const isUser = role === 'user';
    if (panelPermUser) panelPermUser.style.display = isUser ? 'block' : 'none';
    if (panelPermAdmin) panelPermAdmin.style.display = isUser ? 'none' : 'block';
    if (tabBtnUser) tabBtnUser.className = isUser ? 'btn btn-sm btn-ink' : 'btn btn-sm btn-secondary';
    if (tabBtnAdmin) tabBtnAdmin.className = isUser ? 'btn btn-sm btn-secondary' : 'btn btn-sm btn-ink';
  }

  if (tabBtnUser) tabBtnUser.addEventListener('click', () => switchMobileRoleTab('user'));
  if (tabBtnAdmin) tabBtnAdmin.addEventListener('click', () => switchMobileRoleTab('admin'));

  /* ── Role Permission Matrix Toggle ── */
  document.querySelectorAll('.js-role-perm-toggle').forEach((chk) => {
    chk.addEventListener('change', () => {
      const role = chk.getAttribute('data-role');
      const permCode = chk.getAttribute('data-perm');
      const enabled = chk.checked;

      fetch('/api/permissions/role', {
        method: 'POST',
        headers: {
          'Content-Type': 'application/json',
          'X-CSRFToken': csrfToken(),
        },
        body: JSON.stringify({ role, perm_code: permCode, enabled }),
      })
        .then((r) => r.json())
        .then((res) => {
          if (res.status === 'success') {
            // Keep desktop & mobile duplicate toggles synced
            document
              .querySelectorAll(`.js-role-perm-toggle[data-role="${role}"][data-perm="${permCode}"]`)
              .forEach((other) => {
                other.checked = enabled;
              });
            if (window.showToast) {
              window.showToast(tr('perm.role_updated', { code: permCode, role: role.toUpperCase() }), 'success');
            }
          } else {
            chk.checked = !enabled;
            if (window.showToast) window.showToast(res.message || tr('perm.save_failed'), 'error');
          }
        })
        .catch(() => {
          chk.checked = !enabled;
          if (window.showToast) window.showToast(tr('perm.network_error'), 'error');
        });
    });
  });

  /* ── Per-User Access Modal ── */
  const modalBackdrop = document.getElementById('userAccessModal');
  const modalAvatarEl = document.getElementById('modalUserAvatar');
  const modalTitleEl = document.getElementById('modalUserTitle');
  const modalSubEl = document.getElementById('modalUserSubtitle');
  const modalRoleBadgeEl = document.getElementById('modalUserRoleBadge');
  const modalCloseBtn = document.getElementById('modalAccessCloseBtn');
  const modalCancelBtn = document.getElementById('modalAccessCancelBtn');
  const modalSaveBtn = document.getElementById('modalAccessSaveBtn');
  const modalResetBtn = document.getElementById('modalAccessResetBtn');
  const modalClearanceSelect = document.getElementById('modalClearanceSelect');
  const modalPermSearch = document.getElementById('modalPermSearch');
  const modalPermsContainer = document.getElementById('modalPermsContainer');
  const modalSummaryText = document.getElementById('modalOverrideSummary');

  let activeProfile = null;
  let draftOverrides = {}; // perm_code -> 'allow' | 'deny' | null
  let currentUserIdOnServer = modalBackdrop ? modalBackdrop.getAttribute('data-current-user-id') : '';

  const CLEARANCE_LABELS = {
    0: 'Lv 0 (Publik)',
    1: 'Lv 1 (Internal)',
    2: 'Lv 2 (Terbatas)',
    3: 'Lv 3 (Rahasia)',
  };

  function updateFooterCounter() {
    if (!modalSummaryText) return;
    let allowCnt = 0;
    let denyCnt = 0;
    Object.values(draftOverrides).forEach((val) => {
      if (val === 'allow') allowCnt += 1;
      else if (val === 'deny') denyCnt += 1;
    });
    if (allowCnt === 0 && denyCnt === 0) {
      modalSummaryText.textContent = tr('perm.summary_inherit');
    } else {
      modalSummaryText.textContent = tr('perm.summary_counts', { allow: allowCnt, deny: denyCnt });
    }
  }

  function renderModalGroups() {
    if (!modalPermsContainer || !activeProfile) return;
    const filterQ = (modalPermSearch ? modalPermSearch.value : '').trim().toLowerCase();
    const targetUser = activeProfile.user;
    const isSelf = String(targetUser.id) === String(currentUserIdOnServer);

    modalPermsContainer.innerHTML = '';

    activeProfile.groups.forEach((grp) => {
      const visibleItems = grp.items.filter((item) => {
        if (!filterQ) return true;
        return (
          item.name.toLowerCase().includes(filterQ) ||
          item.code.toLowerCase().includes(filterQ) ||
          (item.description || '').toLowerCase().includes(filterQ)
        );
      });
      if (!visibleItems.length) return;

      const hdr = document.createElement('div');
      hdr.className = 'perm-group-header';
      hdr.textContent = grp.label;
      modalPermsContainer.appendChild(hdr);

      visibleItems.forEach((item) => {
        const row = document.createElement('div');
        row.className = 'perm-modal-item';

        const info = document.createElement('div');
        info.className = 'perm-modal-item-info';

        const titleRow = document.createElement('div');
        titleRow.className = 'perm-modal-item-title';
        titleRow.innerHTML = `
          <span>${esc(item.name)}</span>
          <code class="font-mono text-xs" style="color: var(--primary);">${esc(item.code)}</code>
          <span class="perm-role-badge ${item.role_default ? 'is-on' : ''}">
            ${esc(item.role_default ? tr('perm.role_on') : tr('perm.role_off'))}
          </span>
        `;
        info.appendChild(titleRow);

        const desc = document.createElement('div');
        desc.className = 'text-xs text-muted';
        desc.style.marginTop = '4px';
        desc.textContent = item.description || '';
        info.appendChild(desc);

        row.appendChild(info);

        const currentVal = draftOverrides[item.code] !== undefined ? draftOverrides[item.code] : item.override;
        const lockCritical = isSelf && ['manage_permissions', 'user.kelola', 'manage_users'].includes(item.code);

        const segGroup = document.createElement('div');
        segGroup.className = 'perm-seg-group';
        segGroup.setAttribute('role', 'group');
        segGroup.setAttribute('aria-label', item.name);

        const choices = [
          { val: null, label: tr('perm.state_inherit'), activeCls: 'active-inherit' },
          { val: 'allow', label: tr('perm.state_allow'), activeCls: 'active-allow' },
          { val: 'deny', label: tr('perm.state_deny'), activeCls: 'active-deny', disabled: lockCritical },
        ];

        choices.forEach((ch) => {
          const btn = document.createElement('button');
          btn.type = 'button';
          btn.className = 'perm-seg-btn' + (currentVal === ch.val ? ' ' + ch.activeCls : '');
          btn.textContent = ch.label;
          if (ch.disabled) {
            btn.disabled = true;
            btn.title = tr('perm.self_lock_guard');
          }
          btn.addEventListener('click', () => {
            draftOverrides[item.code] = ch.val;
            renderModalGroups();
            updateFooterCounter();
          });
          segGroup.appendChild(btn);
        });

        row.appendChild(segGroup);
        modalPermsContainer.appendChild(row);
      });
    });

    if (!modalPermsContainer.children.length) {
      const emptyEl = document.createElement('div');
      emptyEl.className = 'text-sm text-muted';
      emptyEl.style.padding = '24px';
      emptyEl.style.textAlign = 'center';
      emptyEl.textContent = tr('perm.no_perm_match');
      modalPermsContainer.appendChild(emptyEl);
    }
  }

  function openUserAccessModal(userId) {
    if (!modalBackdrop) return;
    activeProfile = null;
    draftOverrides = {};
    if (modalPermSearch) modalPermSearch.value = '';
    if (modalPermsContainer) {
      modalPermsContainer.innerHTML = `<div class="text-sm text-muted" style="padding: 24px; text-align: center;">${esc(tr('common.loading'))}</div>`;
    }
    modalBackdrop.classList.add('is-open');
    document.body.style.overflow = 'hidden';

    fetch(`/api/permissions/user/${userId}`)
      .then((r) => r.json())
      .then((data) => {
        if (data.status !== 'success') {
          closeUserAccessModal();
          if (window.showToast) window.showToast(data.message || tr('perm.load_failed'), 'error');
          return;
        }
        activeProfile = data;
        const u = data.user;
        if (modalAvatarEl) modalAvatarEl.textContent = (u.full_name || u.username || 'U').slice(0, 2).toUpperCase();
        if (modalTitleEl) modalTitleEl.textContent = u.full_name;
        if (modalSubEl) modalSubEl.textContent = `@${u.username}`;
        if (modalRoleBadgeEl) {
          modalRoleBadgeEl.textContent = u.role.toUpperCase();
          modalRoleBadgeEl.className = 'chip ' + (u.role === 'admin' ? 'chip-blue' : 'chip-gray');
        }
        if (modalClearanceSelect) modalClearanceSelect.value = String(u.clearance_level);

        data.groups.forEach((g) => {
          g.items.forEach((it) => {
            draftOverrides[it.code] = it.override;
          });
        });

        renderModalGroups();
        updateFooterCounter();
      })
      .catch(() => {
        closeUserAccessModal();
        if (window.showToast) window.showToast(tr('perm.network_error'), 'error');
      });
  }

  function closeUserAccessModal() {
    if (!modalBackdrop) return;
    modalBackdrop.classList.remove('is-open');
    document.body.style.overflow = '';
    activeProfile = null;
  }

  document.querySelectorAll('.js-open-user-access').forEach((btn) => {
    btn.addEventListener('click', () => {
      const uid = btn.getAttribute('data-user-id');
      if (uid) openUserAccessModal(uid);
    });
  });

  if (modalCloseBtn) modalCloseBtn.addEventListener('click', closeUserAccessModal);
  if (modalCancelBtn) modalCancelBtn.addEventListener('click', closeUserAccessModal);
  if (modalBackdrop) {
    modalBackdrop.addEventListener('click', (e) => {
      if (e.target === modalBackdrop) closeUserAccessModal();
    });
  }
  document.addEventListener('keydown', (e) => {
    if (e.key === 'Escape' && modalBackdrop && modalBackdrop.classList.contains('is-open')) {
      closeUserAccessModal();
    }
  });

  if (modalPermSearch) {
    modalPermSearch.addEventListener('input', renderModalGroups);
  }

  if (modalResetBtn) {
    modalResetBtn.addEventListener('click', () => {
      Object.keys(draftOverrides).forEach((k) => {
        draftOverrides[k] = null;
      });
      renderModalGroups();
      updateFooterCounter();
    });
  }

  function updateRowSummaryDom(userId, summary) {
    const rowEl = document.querySelector(`.perm-user-row[data-user-id="${userId}"]`);
    if (!rowEl || !summary) return;

    const clearanceCell = rowEl.querySelector('.js-user-clearance-badge');
    if (clearanceCell) {
      clearanceCell.textContent = CLEARANCE_LABELS[summary.clearance_level] || `Lv ${summary.clearance_level}`;
    }

    const badgesWrap = rowEl.querySelector('.perm-override-badges');
    if (badgesWrap) {
      badgesWrap.innerHTML = '';
      if (summary.allow_count === 0 && summary.deny_count === 0) {
        const span = document.createElement('span');
        span.className = 'chip chip-gray text-xs';
        span.textContent = tr('perm.row_inherit');
        badgesWrap.appendChild(span);
      } else {
        if (summary.allow_count > 0) {
          const spA = document.createElement('span');
          spA.className = 'chip chip-green text-xs';
          spA.textContent = `+${summary.allow_count} Allow`;
          badgesWrap.appendChild(spA);
        }
        if (summary.deny_count > 0) {
          const spD = document.createElement('span');
          spD.className = 'chip chip-red text-xs';
          spD.textContent = `-${summary.deny_count} Deny`;
          badgesWrap.appendChild(spD);
        }
      }
    }
  }

  if (modalSaveBtn) {
    modalSaveBtn.addEventListener('click', () => {
      if (!activeProfile) return;
      const uid = activeProfile.user.id;
      const clearanceVal = modalClearanceSelect ? parseInt(modalClearanceSelect.value, 10) : activeProfile.user.clearance_level;

      modalSaveBtn.disabled = true;
      fetch('/api/permissions/user/bulk', {
        method: 'POST',
        headers: {
          'Content-Type': 'application/json',
          'X-CSRFToken': csrfToken(),
        },
        body: JSON.stringify({
          user_id: uid,
          overrides: draftOverrides,
          clearance_level: clearanceVal,
        }),
      })
        .then((r) => r.json())
        .then((res) => {
          modalSaveBtn.disabled = false;
          if (res.status === 'success') {
            updateRowSummaryDom(uid, res.summary);
            closeUserAccessModal();
            if (window.showToast) window.showToast(tr('perm.user_saved'), 'success');
          } else {
            if (window.showToast) window.showToast(res.message || tr('perm.save_failed'), 'error');
          }
        })
        .catch(() => {
          modalSaveBtn.disabled = false;
          if (window.showToast) window.showToast(tr('perm.network_error'), 'error');
        });
    });
  }
})();
