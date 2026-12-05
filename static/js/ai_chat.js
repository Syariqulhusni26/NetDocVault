/**
 * NetDocVault AI Document Assistant UI Controller
 * Pure Vanilla JS — safe whitelist Markdown renderer, citation cards,
 * responsive history drawer, viewer modal/tab, feedback, and AbortController cancel.
 */
(function () {
  'use strict';

  const root = document.getElementById('aiChatRoot');
  if (!root) return;

  const isEnabled = root.getAttribute('data-ai-enabled') === 'true';
  const convSidebar = document.getElementById('aiConvSidebar');
  const convOverlay = document.getElementById('aiDrawerOverlay');
  const openDrawerBtn = document.getElementById('aiDrawerToggleBtn');
  const closeDrawerBtn = document.getElementById('aiDrawerCloseBtn');
  const newChatBtn = document.getElementById('aiNewChatBtn');
  const convListEl = document.getElementById('aiConvList');

  const messagesEl = document.getElementById('aiMessagesArea');
  const emptyPromptEl = document.getElementById('aiEmptyPrompts');
  const catScopeEl = document.getElementById('aiScopeCategory');
  const docScopeEl = document.getElementById('aiScopeDocument');

  const formEl = document.getElementById('aiQueryForm');
  const textareaEl = document.getElementById('aiQuestionInput');
  const charCounterEl = document.getElementById('aiCharCounter');
  const sendBtn = document.getElementById('aiSendBtn');
  const cancelBtn = document.getElementById('aiCancelBtn');

  const viewerModal = document.getElementById('aiViewerModal');
  const viewerTitleEl = document.getElementById('aiViewerTitle');
  const viewerFrameEl = document.getElementById('aiViewerFrame');
  const viewerDownloadEl = document.getElementById('aiViewerDownload');
  const viewerDetailEl = document.getElementById('aiViewerDetail');
  const viewerCloseBtn = document.getElementById('aiViewerCloseBtn');

  let activeConvId = null;
  let activeAbortCtrl = null;
  let lastSubmittedQuestion = '';

  function tr(key, params) {
    return (typeof window.t === 'function') ? window.t(key, params) : key;
  }

  function csrfToken() {
    const meta = document.querySelector('meta[name="csrf-token"]');
    return meta ? meta.getAttribute('content') : '';
  }

  function escapeHtml(str) {
    return String(str || '')
      .replace(/&/g, '&amp;')
      .replace(/</g, '&lt;')
      .replace(/>/g, '&gt;')
      .replace(/"/g, '&quot;')
      .replace(/'/g, '&#39;');
  }

  /**
   * Whitelist-only Markdown renderer:
   * Escapes raw HTML first, never emits external <a> or <img> tags,
   * converts [n] markers into clickable citation buttons.
   */
  function renderSafeMarkdown(rawText) {
    let text = String(rawText || '');

    // Extract fenced code blocks first
    const codeBlocks = [];
    text = text.replace(/```([A-Za-z0-9_-]*)\n([\s\S]*?)```/g, function (_m, _lang, code) {
      const idx = codeBlocks.length;
      codeBlocks.push('<pre><code>' + escapeHtml(code.trimEnd()) + '</code></pre>');
      return '@@CODEBLOCK_' + idx + '@@';
    });

    // Escape everything else safely
    let safe = escapeHtml(text);

    // Inline code
    safe = safe.replace(/`([^`\n]+)`/g, '<code>$1</code>');

    // Bold & italic
    safe = safe.replace(/\*\*([^*\n]+)\*\*/g, '<strong>$1</strong>');
    safe = safe.replace(/\*([^*\n]+)\*/g, '<em>$1</em>');

    // Internal links ONLY (/dokumen/...)
    safe = safe.replace(/\[([^\]]+)\]\((\/dokumen\/[A-Za-z0-9_/?=&#.%-]+)\)/g, '<a href="$2">$1</a>');

    // Citation markers [1], [2]...
    safe = safe.replace(/\[(\d+)\]/g, '<button type="button" class="ai-cite-chip" data-cite-rank="$1">[$1]</button>');

    // Process line-by-line into paragraphs, lists, headings, blockquotes
    const lines = safe.split(/\r?\n/);
    const out = [];
    let listType = null;

    function closeList() {
      if (listType) {
        out.push(listType === 'ol' ? '</ol>' : '</ul>');
        listType = null;
      }
    }

    for (const line of lines) {
      const trimmed = line.trim();
      if (!trimmed) {
        closeList();
        continue;
      }
      if (/^@@CODEBLOCK_(\d+)@@$/.test(trimmed)) {
        closeList();
        const idx = parseInt(trimmed.match(/^@@CODEBLOCK_(\d+)@@$/)[1], 10);
        out.push(codeBlocks[idx] || '');
        continue;
      }
      if (/^&gt;\s?(.*)$/.test(trimmed)) {
        closeList();
        out.push('<blockquote>' + trimmed.replace(/^&gt;\s?/, '') + '</blockquote>');
        continue;
      }
      if (/^#{1,3}\s+(.+)$/.test(trimmed)) {
        closeList();
        out.push('<p><strong>' + trimmed.replace(/^#{1,3}\s+/, '') + '</strong></p>');
        continue;
      }
      if (/^\d+\.\s+(.+)$/.test(trimmed)) {
        if (listType !== 'ol') {
          closeList();
          out.push('<ol>');
          listType = 'ol';
        }
        out.push('<li>' + trimmed.replace(/^\d+\.\s+/, '') + '</li>');
        continue;
      }
      if (/^[-*]\s+(.+)$/.test(trimmed)) {
        if (listType !== 'ul') {
          closeList();
          out.push('<ul>');
          listType = 'ul';
        }
        out.push('<li>' + trimmed.replace(/^[-*]\s+/, '') + '</li>');
        continue;
      }
      closeList();
      out.push('<p>' + trimmed + '</p>');
    }
    closeList();

    return out.join('');
  }

  /* ── Drawer Controls (Mobile / Tablet) ── */
  function openConvDrawer() {
    if (convSidebar) convSidebar.classList.add('open');
    if (convOverlay) convOverlay.classList.add('open');
    document.body.style.overflow = 'hidden';
  }

  function closeConvDrawer() {
    if (convSidebar) convSidebar.classList.remove('open');
    if (convOverlay) convOverlay.classList.remove('open');
    document.body.style.overflow = '';
  }

  if (openDrawerBtn) openDrawerBtn.addEventListener('click', openConvDrawer);
  if (closeDrawerBtn) closeDrawerBtn.addEventListener('click', closeConvDrawer);
  if (convOverlay) convOverlay.addEventListener('click', closeConvDrawer);

  /* ── Document Viewer (Modal on >=768px, New Tab on Mobile) ── */
  function openCitationDocument(cit) {
    if (!cit || !cit.viewer_url) return;
    if (window.innerWidth < 768) {
      window.open(cit.viewer_url, '_blank', 'noopener,noreferrer');
      return;
    }
    if (!viewerModal) return;
    viewerTitleEl.textContent = `${cit.document_title} (v${cit.version_number}) — ${cit.location_label}`;
    viewerFrameEl.src = cit.viewer_url;
    viewerDownloadEl.href = cit.download_url || '#';
    viewerDetailEl.href = cit.detail_url || '#';
    viewerModal.classList.add('is-open');
  }

  function closeViewerModal() {
    if (!viewerModal) return;
    viewerModal.classList.remove('is-open');
    if (viewerFrameEl) viewerFrameEl.src = 'about:blank';
  }

  if (viewerCloseBtn) viewerCloseBtn.addEventListener('click', closeViewerModal);
  if (viewerModal) {
    viewerModal.addEventListener('click', function (e) {
      if (e.target === viewerModal) closeViewerModal();
    });
  }

  /* ── Conversation History ── */
  async function loadConversations() {
    if (!convListEl) return;
    try {
      const resp = await fetch('/ai/api/conversations');
      if (!resp.ok) return;
      const data = await resp.json();
      const items = data.conversations || [];
      convListEl.innerHTML = '';

      if (!items.length) {
        const empty = document.createElement('div');
        empty.className = 'text-xs text-muted';
        empty.style.padding = '12px';
        empty.textContent = tr('ai.empty_history');
        convListEl.appendChild(empty);
        return;
      }

      items.forEach((c) => {
        const row = document.createElement('div');
        row.className = 'ai-conv-item' + (c.id === activeConvId ? ' active' : '');
        row.setAttribute('data-conv-id', c.id);

        const titleSpan = document.createElement('span');
        titleSpan.className = 'ai-conv-title';
        titleSpan.textContent = c.title;
        row.appendChild(titleSpan);

        const delBtn = document.createElement('button');
        delBtn.type = 'button';
        delBtn.className = 'ai-conv-del-btn';
        delBtn.title = tr('common.delete');
        delBtn.innerHTML = '&times;';
        delBtn.addEventListener('click', async (ev) => {
          ev.stopPropagation();
          if (!window.confirm(tr('ai.delete_conv_confirm'))) return;
          const dResp = await fetch(`/ai/api/conversations/${c.id}`, {
            method: 'DELETE',
            headers: { 'X-CSRFToken': csrfToken() },
          });
          if (dResp.ok) {
            if (activeConvId === c.id) resetToNewChat();
            loadConversations();
          }
        });
        row.appendChild(delBtn);

        row.addEventListener('click', () => {
          openConversation(c.id);
          closeConvDrawer();
        });
        convListEl.appendChild(row);
      });
    } catch (_e) {
      /* Ignore silently */
    }
  }

  async function openConversation(convId) {
    try {
      const resp = await fetch(`/ai/api/conversations/${convId}`);
      if (!resp.ok) return;
      const data = await resp.json();
      activeConvId = convId;
      clearMessagesUI();
      (data.messages || []).forEach((m) => {
        if (m.role === 'user') {
          appendUserMessage(m.content);
        } else {
          appendAssistantMessage({
            message_id: m.id,
            answer: m.content,
            status: m.status,
            citations: m.citations || [],
            feedback: m.feedback,
          });
        }
      });
      loadConversations();
    } catch (_e) {}
  }

  function clearMessagesUI() {
    if (!messagesEl) return;
    Array.from(messagesEl.querySelectorAll('.ai-msg-row')).forEach((n) => n.remove());
    if (emptyPromptEl) emptyPromptEl.style.display = 'none';
  }

  function resetToNewChat() {
    activeConvId = null;
    if (!messagesEl) return;
    Array.from(messagesEl.querySelectorAll('.ai-msg-row')).forEach((n) => n.remove());
    if (emptyPromptEl) emptyPromptEl.style.display = 'block';
    loadConversations();
  }

  if (newChatBtn) {
    newChatBtn.addEventListener('click', () => {
      resetToNewChat();
      closeConvDrawer();
      if (textareaEl) textareaEl.focus();
    });
  }

  /* ── Render Messages & Citations ── */
  function appendUserMessage(text) {
    if (emptyPromptEl) emptyPromptEl.style.display = 'none';
    const row = document.createElement('div');
    row.className = 'ai-msg-row user';
    const bubble = document.createElement('div');
    bubble.className = 'ai-msg-bubble';
    bubble.textContent = text;
    row.appendChild(bubble);
    messagesEl.appendChild(row);
    messagesEl.scrollTop = messagesEl.scrollHeight;
  }

  function appendLoadingSkeleton() {
    if (emptyPromptEl) emptyPromptEl.style.display = 'none';
    const row = document.createElement('div');
    row.className = 'ai-msg-row assistant ai-loading-row';
    row.innerHTML = `
      <div class="ai-msg-bubble">
        <div class="text-xs text-muted" style="margin-bottom: 8px;">${escapeHtml(tr('ai.loading_msg'))}</div>
        <div class="ai-skeleton">
          <div class="ai-skeleton-line" style="width: 92%;"></div>
          <div class="ai-skeleton-line" style="width: 78%;"></div>
          <div class="ai-skeleton-line" style="width: 55%;"></div>
        </div>
      </div>
    `;
    messagesEl.appendChild(row);
    messagesEl.scrollTop = messagesEl.scrollHeight;
    return row;
  }

  function appendAssistantMessage(res) {
    const row = document.createElement('div');
    row.className = 'ai-msg-row assistant';
    const bubble = document.createElement('div');
    bubble.className = 'ai-msg-bubble';

    // Status badge
    const metaRow = document.createElement('div');
    metaRow.className = 'ai-msg-meta-row';
    const chip = document.createElement('span');
    if (res.status === 'answered') {
      chip.className = 'chip chip-green text-xs';
      chip.textContent = tr('ai.status_answered');
    } else if (res.status === 'refused') {
      chip.className = 'chip chip-yellow text-xs';
      chip.textContent = tr('ai.status_refused');
    } else {
      chip.className = 'chip chip-red text-xs';
      chip.textContent = tr('ai.status_error');
    }
    metaRow.appendChild(chip);
    bubble.appendChild(metaRow);

    // Markdown body
    const body = document.createElement('div');
    body.className = 'ai-markdown-body';
    body.innerHTML = renderSafeMarkdown(res.answer || '');
    bubble.appendChild(body);

    // Error Retry Button
    if (res.status === 'error' && lastSubmittedQuestion) {
      const retryBtn = document.createElement('button');
      retryBtn.type = 'button';
      retryBtn.className = 'btn btn-sm btn-secondary';
      retryBtn.style.marginTop = '10px';
      retryBtn.style.minHeight = '44px';
      retryBtn.textContent = tr('ai.retry');
      retryBtn.addEventListener('click', () => {
        submitQuestion(lastSubmittedQuestion);
      });
      bubble.appendChild(retryBtn);
    }

    // Citation Cards
    const cits = res.citations || [];
    if (cits.length) {
      const citsList = document.createElement('div');
      citsList.className = 'ai-citations-list';

      cits.forEach((cit) => {
        const card = document.createElement('div');
        card.className = 'ai-citation-card';
        card.setAttribute('data-card-rank', String(cit.rank));

        const hdr = document.createElement('div');
        hdr.className = 'ai-citation-header';
        const titleEl = document.createElement('div');
        titleEl.className = 'ai-citation-title';
        titleEl.textContent = `[${cit.rank}] ${cit.document_title}`;
        hdr.appendChild(titleEl);

        const verChip = document.createElement('span');
        if (cit.is_current_version) {
          verChip.className = 'chip chip-green text-xs';
          verChip.textContent = `v${cit.version_number} (${tr('ai.active_ver')})`;
        } else {
          verChip.className = 'chip chip-yellow text-xs';
          verChip.textContent = tr('ai.outdated_ver', { ver: cit.version_number, cur: cit.current_version_number });
        }
        hdr.appendChild(verChip);
        card.appendChild(hdr);

        const metaEl = document.createElement('div');
        metaEl.className = 'ai-citation-meta';
        metaEl.textContent = `${cit.location_label} • ${cit.section_path}`;
        card.appendChild(metaEl);

        if (cit.is_rendered_office) {
          const noteEl = document.createElement('div');
          noteEl.className = 'text-xs text-muted';
          noteEl.textContent = tr('ai.rendered_pdf_note');
          card.appendChild(noteEl);
        }

        const actions = document.createElement('div');
        actions.className = 'ai-citation-actions';

        const openBtn = document.createElement('button');
        openBtn.type = 'button';
        openBtn.className = 'btn btn-sm btn-primary';
        openBtn.textContent = tr('ai.open_doc');
        openBtn.addEventListener('click', () => openCitationDocument(cit));
        actions.appendChild(openBtn);

        const copyBtn = document.createElement('button');
        copyBtn.type = 'button';
        copyBtn.className = 'btn btn-sm btn-secondary';
        copyBtn.textContent = tr('ai.copy_cite');
        copyBtn.addEventListener('click', () => {
          const citeText = `${cit.document_title} (v${cit.version_number}), ${cit.location_label}, ${cit.section_path}`;
          if (navigator.clipboard) {
            navigator.clipboard.writeText(citeText).then(() => {
              if (window.showToast) window.showToast(tr('ai.cite_copied'), 'success');
            }).catch(() => {});
          }
        });
        actions.appendChild(copyBtn);

        card.appendChild(actions);
        citsList.appendChild(card);
      });

      bubble.appendChild(citsList);

      // Wire inline [n] chip click -> highlight card
      body.querySelectorAll('.ai-cite-chip').forEach((chipBtn) => {
        chipBtn.addEventListener('click', () => {
          const rk = chipBtn.getAttribute('data-cite-rank');
          citsList.querySelectorAll('.ai-citation-card').forEach((c) => c.classList.remove('highlighted'));
          const target = citsList.querySelector(`.ai-citation-card[data-card-rank="${rk}"]`);
          if (target) {
            target.classList.add('highlighted');
            target.scrollIntoView({ behavior: 'smooth', block: 'nearest' });
          }
        });
      });
    }

    // Feedback controls (for answered / refused messages that have message_id)
    if (res.message_id && res.status !== 'error') {
      const fbRow = document.createElement('div');
      fbRow.className = 'ai-feedback-row';

      const upBtn = document.createElement('button');
      upBtn.type = 'button';
      upBtn.className = 'ai-fb-btn' + (res.feedback && res.feedback.rating === 'up' ? ' active-up' : '');
      upBtn.setAttribute('aria-label', 'Thumbs Up');
      upBtn.innerHTML = '<img src="/static/icons/thumbs-up.svg" alt="" style="width:16px;height:16px;">';

      const downBtn = document.createElement('button');
      downBtn.type = 'button';
      downBtn.className = 'ai-fb-btn' + (res.feedback && res.feedback.rating === 'down' ? ' active-down' : '');
      downBtn.setAttribute('aria-label', 'Thumbs Down');
      downBtn.innerHTML = '<img src="/static/icons/thumbs-down.svg" alt="" style="width:16px;height:16px;">';

      const reasonBox = document.createElement('div');
      reasonBox.className = 'ai-fb-reason-box';
      reasonBox.style.display = 'none';
      reasonBox.innerHTML = `
        <span class="text-xs text-muted" style="font-weight:700;">${escapeHtml(tr('ai.feedback_reason_prompt'))}</span>
        <select class="form-control ai-fb-reason-select" style="flex:1; min-width:160px; min-height:44px; font-size:16px;">
          <option value="wrong_answer">${escapeHtml(tr('ai.reason_wrong_answer'))}</option>
          <option value="wrong_citation">${escapeHtml(tr('ai.reason_wrong_citation'))}</option>
          <option value="incomplete">${escapeHtml(tr('ai.reason_incomplete'))}</option>
          <option value="other">${escapeHtml(tr('ai.reason_other'))}</option>
        </select>
        <button type="button" class="btn btn-sm btn-primary ai-fb-submit-btn" style="min-height:44px;">${escapeHtml(tr('ai.submit_feedback'))}</button>
      `;

      async function sendFeedback(rating, reason) {
        const resp = await fetch('/ai/api/feedback', {
          method: 'POST',
          headers: {
            'Content-Type': 'application/json',
            'X-CSRFToken': csrfToken(),
          },
          body: JSON.stringify({ message_id: res.message_id, rating, reason }),
        });
        if (resp.ok) {
          if (window.showToast) window.showToast(tr('ai.feedback_thanks'), 'success');
        }
      }

      upBtn.addEventListener('click', () => {
        upBtn.classList.add('active-up');
        downBtn.classList.remove('active-down');
        reasonBox.style.display = 'none';
        sendFeedback('up', '');
      });

      downBtn.addEventListener('click', () => {
        downBtn.classList.add('active-down');
        upBtn.classList.remove('active-up');
        reasonBox.style.display = 'flex';
      });

      reasonBox.querySelector('.ai-fb-submit-btn').addEventListener('click', () => {
        const reason = reasonBox.querySelector('.ai-fb-reason-select').value;
        reasonBox.style.display = 'none';
        sendFeedback('down', reason);
      });

      fbRow.appendChild(upBtn);
      fbRow.appendChild(downBtn);
      fbRow.appendChild(reasonBox);
      bubble.appendChild(fbRow);
    }

    row.appendChild(bubble);
    messagesEl.appendChild(row);
    messagesEl.scrollTop = messagesEl.scrollHeight;
  }

  /* ── Submit Question ── */
  async function submitQuestion(qText) {
    const question = (qText || '').trim();
    if (!question) return;
    if (question.length > 1000) {
      if (window.showToast) window.showToast(tr('ai.char_limit_err'), 'error');
      return;
    }

    lastSubmittedQuestion = question;
    appendUserMessage(question);
    const loaderRow = appendLoadingSkeleton();

    if (sendBtn) sendBtn.style.display = 'none';
    if (cancelBtn) cancelBtn.style.display = 'inline-flex';
    if (textareaEl) {
      textareaEl.value = '';
      updateCharCounter();
    }

    activeAbortCtrl = new AbortController();
    try {
      const bodyPayload = {
        question: question,
        conversation_id: activeConvId,
        category_id: catScopeEl ? catScopeEl.value : '',
        document_id: docScopeEl ? docScopeEl.value : '',
      };
      const resp = await fetch('/ai/api/query', {
        method: 'POST',
        headers: {
          'Content-Type': 'application/json',
          'X-CSRFToken': csrfToken(),
        },
        body: JSON.stringify(bodyPayload),
        signal: activeAbortCtrl.signal,
      });

      const data = await resp.json().catch(() => ({}));
      loaderRow.remove();

      if (data.conversation_id) activeConvId = data.conversation_id;

      if (!resp.ok && !data.answer) {
        appendAssistantMessage({
          status: 'error',
          answer: data.error || tr('ai.status_error'),
          citations: [],
        });
      } else {
        appendAssistantMessage(data);
        loadConversations();
      }
    } catch (err) {
      loaderRow.remove();
      if (err && err.name === 'AbortError') {
        return;
      }
      appendAssistantMessage({
        status: 'error',
        answer: tr('ai.status_error'),
        citations: [],
      });
    } finally {
      activeAbortCtrl = null;
      if (sendBtn) sendBtn.style.display = 'inline-flex';
      if (cancelBtn) cancelBtn.style.display = 'none';
    }
  }

  if (cancelBtn) {
    cancelBtn.addEventListener('click', () => {
      if (activeAbortCtrl) activeAbortCtrl.abort();
    });
  }

  function updateCharCounter() {
    if (!textareaEl || !charCounterEl) return;
    const len = textareaEl.value.length;
    charCounterEl.textContent = `${len} / 1000`;
    charCounterEl.classList.toggle('over', len > 1000);
  }

  if (textareaEl) {
    textareaEl.addEventListener('input', updateCharCounter);
    textareaEl.addEventListener('keydown', (e) => {
      if (e.key === 'Enter' && !e.shiftKey) {
        e.preventDefault();
        if (isEnabled) submitQuestion(textareaEl.value);
      }
    });
  }

  if (formEl) {
    formEl.addEventListener('submit', (e) => {
      e.preventDefault();
      if (isEnabled && textareaEl) submitQuestion(textareaEl.value);
    });
  }

  // Sample question buttons
  document.querySelectorAll('.ai-sample-btn').forEach((btn) => {
    btn.addEventListener('click', () => {
      const q = btn.getAttribute('data-question') || btn.textContent.trim();
      if (textareaEl) {
        textareaEl.value = q;
        updateCharCounter();
      }
      if (isEnabled) submitQuestion(q);
    });
  });

  // Initial load of conversation history
  loadConversations();
})();
