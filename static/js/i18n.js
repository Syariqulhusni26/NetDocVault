/**
 * NetDocVault Client-side Internationalization (i18n) Engine
 * Reads dictionary from <script type="application/json" id="i18n-data">
 * Provides global function t(key, params, count)
 */
(function() {
  'use strict';

  let translations = {};
  const dataEl = document.getElementById('i18n-data');
  if (dataEl) {
    try {
      translations = JSON.parse(dataEl.textContent || '{}');
    } catch (e) {
      console.warn('[i18n] Failed to parse i18n data payload', e);
    }
  }

  function t(key, params, count) {
    let msg = translations[key];
    if (msg === undefined || msg === null) {
      msg = key; // Fallback to provided key
    }

    // Support plural forms if message is formatted as an object or pipe separated
    if (typeof msg === 'object' && msg !== null) {
      if (count === 1 && msg.one) {
        msg = msg.one;
      } else if (msg.other) {
        msg = msg.other;
      }
    } else if (typeof msg === 'string' && msg.includes('||')) {
      const parts = msg.split('||').map(s => s.trim());
      msg = count === 1 ? parts[0] : (parts[1] || parts[0]);
    }

    // Interpolate placeholders: %(key)s or {key}
    if (params && typeof params === 'object') {
      for (const [k, v] of Object.entries(params)) {
        msg = msg.replace(new RegExp(`%\\(${k}\\)s`, 'g'), v);
        msg = msg.replace(new RegExp(`\\{${k}\\}`, 'g'), v);
      }
    }

    return msg;
  }

  const I18N = {
    t: t,
    getLocale: function() {
      return document.documentElement.getAttribute('lang') || 'id';
    },
    isEnglish: function() {
      return this.getLocale() === 'en';
    },
    timeAgo: function(date) {
      if (!date) return '-';
      const d = (date instanceof Date) ? date : new Date(date);
      if (isNaN(d.getTime())) return '-';
      const now = new Date();
      const diff = Math.floor((now - d) / 1000);
      const isEn = this.isEnglish();
      if (diff < 60) return isEn ? 'just now' : 'baru saja';
      const min = Math.floor(diff / 60);
      if (min < 60) return isEn ? (min === 1 ? '1 minute ago' : `${min} minutes ago`) : `${min} menit lalu`;
      const hrs = Math.floor(min / 60);
      if (hrs < 24) return isEn ? (hrs === 1 ? '1 hour ago' : `${hrs} hours ago`) : `${hrs} jam lalu`;
      const days = Math.floor(hrs / 24);
      if (days === 1) return isEn ? 'yesterday' : 'kemarin';
      if (days < 30) return isEn ? `${days} days ago` : `${days} hari lalu`;
      const months = Math.floor(days / 30);
      if (months < 12) return isEn ? (months === 1 ? '1 month ago' : `${months} months ago`) : `${months} bulan lalu`;
      const years = Math.floor(days / 365);
      return isEn ? (years === 1 ? '1 year ago' : `${years} years ago`) : `${years} tahun lalu`;
    },
    formatNumber: function(num) {
      if (num === null || num === undefined) return '0';
      const n = parseInt(num, 10);
      if (isNaN(n)) return String(num);
      return n.toLocaleString(this.isEnglish() ? 'en-US' : 'id-ID');
    },
    catalog: translations
  };

  // Expose globally
  window.I18N = I18N;
  window.t = t;
})();
