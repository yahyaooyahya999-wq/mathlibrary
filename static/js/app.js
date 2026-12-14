/* ============================================
   MathLibrary - Frontend App
   Vanilla JS SPA
   ============================================ */
(() => {
  'use strict';

  // ---------------------------
  // State
  // ---------------------------
  const state = {
    config: null,
    network: null,
    stats: null,
    currentRoute: null,
    currentParams: null,
    pollTimer: null,
    lastScanAt: null,
    lastTotalDocs: null,
    searchTimer: null,
    isSearching: false,
    // PDF viewer
    pdfDoc: null,
    pdfPage: 1,
    pdfPageCount: 0,
    pdfZoom: 1.1,
    pdfRendering: false,
    pdfPendingPage: null,
    pdfDocId: null,
  };

  const SUBJECT_LABELS = {
    'Mathematics': 'Mathématiques',
    'Physics-Chemistry': 'Physique-Chimie',
    'SVT': 'SVT',
    'Informatique': 'Informatique',
    'Éducation Islamique': 'Éducation Islamique',
    'Histoire': 'Histoire',
    'Français': 'Français',
    'English': 'English'
  };

  const SUBJECT_DESCS = {
    'Mathematics': 'Cours, exercices, séries et contrôles pour construire des bases solides en mathématiques.',
    'Physics-Chemistry': 'Ressources de physique et chimie organisées par chapitre pour apprendre et réviser.',
    'SVT': 'Documents de sciences de la vie et de la Terre pour comprendre, pratiquer et se préparer.',
    'Informatique': "Cours et exercices d'informatique : algorithmique, programmation et logique.",
    'Éducation Islamique': "Ressources d'éducation islamique pour approfondir et réviser le programme.",
    'Histoire': "Documents d'histoire pour comprendre les grandes étapes et se préparer aux évaluations.",
    'Français': 'Cours, textes et exercices de français pour progresser en lecture et en expression.',
    'English': 'Lessons, exercises and documents to improve your English skills.'
  };

  const SUBJECT_THEMES = {
    'Mathematics': 'math',
    'Physics-Chemistry': 'pc',
    'SVT': 'svt',
    'Informatique': 'info',
    'Éducation Islamique': 'islamique',
    'Histoire': 'histoire',
    'Français': 'francais',
    'English': 'english'
  };

  const THEME_BADGES = {
    math: 'badge-blue',
    pc: 'badge-purple',
    svt: 'badge-green',
    info: 'badge-teal',
    islamique: 'badge-gold',
    histoire: 'badge-amber',
    francais: 'badge-rose',
    english: 'badge-indigo'
  };

  const CATEGORY_ICONS = {
    'Cours': '<svg viewBox="0 0 24 24" width="16" height="16" fill="none" stroke="currentColor" stroke-width="1.8"><path d="M4 19.5v-15A2.5 2.5 0 0 1 6.5 2H20v20H6.5a2.5 2.5 0 0 1 0-5H20"/><path d="M8 7h6"/></svg>',
    'Exercices': '<svg viewBox="0 0 24 24" width="16" height="16" fill="none" stroke="currentColor" stroke-width="1.8"><path d="M9 11l2 2 4-5"/><path d="M20 12a8 8 0 1 1-16 0 8 8 0 0 1 16 0Z"/></svg>',
    'Séries': '<svg viewBox="0 0 24 24" width="16" height="16" fill="none" stroke="currentColor" stroke-width="1.8"><path d="M8 6h13M8 12h13M8 18h13M3 6h.01M3 12h.01M3 18h.01"/></svg>',
    'Contrôles': '<svg viewBox="0 0 24 24" width="16" height="16" fill="none" stroke="currentColor" stroke-width="1.8"><path d="M9 5H7a2 2 0 0 0-2 2v12a2 2 0 0 0 2 2h10a2 2 0 0 0 2-2v-1"/><path d="M9 5a2 2 0 0 0 2 2h2a2 2 0 0 0 2-2"/><path d="M9 5a2 2 0 0 1 2-2h2a2 2 0 0 1 2 2"/><path d="m15 13 2 2 4-5"/></svg>',
    'Corrections': '<svg viewBox="0 0 24 24" width="16" height="16" fill="none" stroke="currentColor" stroke-width="1.8"><path d="M20 6 9 17l-5-5"/></svg>'
  };

  const CATEGORY_CLASS = {
    'Cours': 'cat-cours',
    'Exercices': 'cat-exercices',
    'Séries': 'cat-series',
    'Contrôles': 'cat-controles',
    'Corrections': 'cat-corrections'
  };

  // ---------------------------
  // Utilities
  // ---------------------------
  function esc(str) {
    if (str === null || str === undefined) return '';
    return String(str)
      .replace(/&/g, '&amp;')
      .replace(/</g, '&lt;')
      .replace(/>/g, '&gt;')
      .replace(/"/g, '&quot;')
      .replace(/'/g, '&#39;');
  }

  function cssEscape(str) {
    if (window.CSS && CSS.escape) return CSS.escape(str);
    return String(str).replace(/[^a-zA-Z0-9_\-]/g, '\\$&');
  }

  function subjectLabel(name) { return SUBJECT_LABELS[name] || name; }

  function subjectIcon(name) {
    if (name === 'Mathematics') return '<svg viewBox="0 0 24 24" width="24" height="24" fill="none" stroke="currentColor" stroke-width="1.8"><path d="M4 7h4l2 10 4-14 2 6h4"/></svg>';
    if (name === 'Physics-Chemistry') return '<svg viewBox="0 0 24 24" width="24" height="24" fill="none" stroke="currentColor" stroke-width="1.8"><path d="M9 3h6"/><path d="M10 9V3h4v6l4.2 7.3A2 2 0 0 1 16.5 19h-9a2 2 0 0 1-1.7-2.7L10 9Z"/><path d="M8 14h8"/></svg>';
    if (name === 'SVT') return '<svg viewBox="0 0 24 24" width="24" height="24" fill="none" stroke="currentColor" stroke-width="1.8"><path d="M12 22c5-2 8-6.5 8-11a8 8 0 1 0-16 0c0 4.5 3 9 8 11Z"/><path d="M12 22V8"/><path d="M12 12c-2-1-3.5-1.5-5.5-1.5"/><path d="M12 15c2-1 3.5-1.5 5.5-1.5"/></svg>';
    if (name === 'Informatique') return '<svg viewBox="0 0 24 24" width="24" height="24" fill="none" stroke="currentColor" stroke-width="1.8"><rect x="3" y="4" width="18" height="13" rx="2"/><path d="M8 21h8M12 17v4"/><path d="m9 9 2 2-2 2"/></svg>';
    if (name === 'Éducation Islamique') return '<svg viewBox="0 0 24 24" width="24" height="24" fill="none" stroke="currentColor" stroke-width="1.8"><path d="M4 5.5A2.5 2.5 0 0 1 6.5 3H12v18H6.5A2.5 2.5 0 0 1 4 18.5Z"/><path d="M20 5.5A2.5 2.5 0 0 0 17.5 3H12v18h5.5a2.5 2.5 0 0 0 2.5-2.5Z"/><path d="M12 8v4"/></svg>';
    if (name === 'Histoire') return '<svg viewBox="0 0 24 24" width="24" height="24" fill="none" stroke="currentColor" stroke-width="1.8"><path d="M3 21h18"/><path d="M5 21V8l7-5 7 5v13"/><path d="M9 21v-6h6v6"/><path d="M9 11h.01M15 11h.01"/></svg>';
    if (name === 'Français') return '<svg viewBox="0 0 24 24" width="24" height="24" fill="none" stroke="currentColor" stroke-width="1.8"><path d="M4 19.5v-15A2.5 2.5 0 0 1 6.5 2H20v20H6.5a2.5 2.5 0 0 1 0-5H20"/><path d="M8 7h6M8 10h4"/></svg>';
    if (name === 'English') return '<svg viewBox="0 0 24 24" width="24" height="24" fill="none" stroke="currentColor" stroke-width="1.8"><path d="M4 5h7M7.5 5v14M4.5 19h6"/><path d="M20 12h-5a2 2 0 0 0-2 2v0a2 2 0 0 0 2 2h2a2 2 0 0 1 2 2v0a2 2 0 0 1-2 2h-4"/><path d="M13 19h6"/></svg>';
    return '<svg viewBox="0 0 24 24" width="24" height="24" fill="none" stroke="currentColor" stroke-width="1.8"><circle cx="12" cy="12" r="8"/></svg>';
  }

  function subjectSlugClass(name) {
    return SUBJECT_THEMES[name] || 'math';
  }

  function themeBadge(name) {
    return THEME_BADGES[subjectSlugClass(name)] || 'badge-gray';
  }

  function fmtDate(s) {
    if (!s) return '—';
    // expect "YYYY-MM-DD HH:MM:SS" or similar
    const m = String(s).match(/(\d{4})-(\d{2})-(\d{2})(?:[ T](\d{2}):(\d{2}))?/);
    if (!m) return esc(s);
    const months = ['jan.', 'fév.', 'mars', 'avr.', 'mai', 'juin', 'juil.', 'août', 'sept.', 'oct.', 'nov.', 'déc.'];
    const day = parseInt(m[3], 10);
    const mon = months[parseInt(m[2], 10) - 1] || m[2];
    const year = m[1];
    const time = m[4] ? ` à ${m[4]}:${m[5]}` : '';
    return `${day} ${mon} ${year}${time}`;
  }

  function fmtDateShort(s) {
    if (!s) return '—';
    const m = String(s).match(/(\d{4})-(\d{2})-(\d{2})(?:[ T](\d{2}):(\d{2}))?/);
    if (!m) return esc(s);
    return `${m[3]}/${m[2]}/${m[1]}`;
  }

  function toast(message, type = 'info') {
    const container = document.getElementById('toastContainer');
    const el = document.createElement('div');
    el.className = `toast ${type}`;
    el.textContent = message;
    container.appendChild(el);
    setTimeout(() => {
      el.style.opacity = '0';
      el.style.transition = 'opacity 0.2s';
      setTimeout(() => el.remove(), 200);
    }, 3200);
  }

  async function copyText(text) {
    try {
      if (navigator.clipboard && window.isSecureContext) {
        await navigator.clipboard.writeText(text);
      } else {
        const ta = document.createElement('textarea');
        ta.value = text;
        ta.style.position = 'fixed';
        ta.style.opacity = '0';
        document.body.appendChild(ta);
        ta.select();
        document.execCommand('copy');
        ta.remove();
      }
      toast('Adresse copiée.', 'success');
    } catch (e) {
      toast('Copie impossible. Sélectionnez l\'adresse manuellement.', 'warn');
    }
  }
  window.appCopy = copyText;

  async function api(url, options = {}) {
    const isForm = typeof FormData !== 'undefined' && options.body instanceof FormData;
    const res = await fetch(url, {
      headers: {
        'Accept': 'application/json',
        ...(!isForm && options.body ? {'Content-Type': 'application/json'} : {}),
        ...(options.headers || {}),
      },
      ...options,
    });
    const text = await res.text();
    let data = null;
    try { data = JSON.parse(text); } catch (e) { /* ignore */ }
    if (!res.ok) {
      const msg = (data && data.error) ? data.error : `Erreur HTTP ${res.status}`;
      const err = new Error(msg);
      err.status = res.status;
      throw err;
    }
    return data;
  }

  function isCloud() {
    return !!(state.config && state.config.mode === 'cloud');
  }

  // The content hash is part of the URL so a regenerated PDF is never served
  // from a stale browser/proxy cache after a DOCX replacement.
  function pdfUrl(doc, download = false) {
    const params = [];
    if (download) params.push('download=1');
    if (doc && doc.sha256) params.push('v=' + encodeURIComponent(String(doc.sha256).slice(0, 16)));
    return `/api/doc/${encodeURIComponent(doc.id)}/file${params.length ? '?' + params.join('&') : ''}`;
  }

  function fmtBytes(n) {
    let value = Number(n) || 0;
    if (value < 1024) return `${Math.round(value)} o`;
    value /= 1024;
    if (value < 1024) return `${value.toFixed(1)} Ko`;
    value /= 1024;
    if (value < 1024) return `${value.toFixed(1)} Mo`;
    return `${(value / 1024).toFixed(2)} Go`;
  }

  function applyMode() {
    const cloud = isCloud();
    const openBtn = document.getElementById('openFolderBtn');
    if (openBtn) openBtn.style.display = cloud ? 'none' : '';
    const note = document.getElementById('sidebarNote');
    if (note) note.textContent = cloud
      ? 'Bibliothèque publique · En ligne'
      : 'Bibliothèque locale · Hors ligne';
    const footerText = document.getElementById('footerText');
    if (footerText) footerText.textContent = cloud
      ? 'MathLibrary · Plateforme pédagogique publique'
      : 'MathLibrary · Plateforme locale pour le Tronc Commun Scientifique';
    const pill = document.getElementById('syncPill');
    if (pill) pill.title = cloud ? 'État de la publication et de la synchronisation' : 'État de synchronisation';
  }

  function focusSearch() {
    const input = document.getElementById('globalSearch');
    if (input) { input.focus(); input.select(); }
  }
  window.appFocusSearch = focusSearch;

  function setSync(status, text) {
    const dot = document.getElementById('syncDot');
    const label = document.getElementById('syncText');
    dot.className = 'sync-dot ' + (status || '');
    label.textContent = text;
  }

  function navigate(hash) {
    window.location.hash = hash;
  }
  window.navigate = navigate; // for inline handlers

  function setActiveNav(routeKey) {
    document.querySelectorAll('.nav-item[data-route]').forEach(el => {
      el.classList.toggle('active', el.dataset.route === routeKey);
    });
  }

  function closeSidebar() {
    document.querySelector('.sidebar').classList.remove('open');
    const overlay = document.querySelector('.sidebar-overlay');
    if (overlay) overlay.classList.remove('open');
    const btn = document.getElementById('mobileMenuBtn');
    if (btn) btn.setAttribute('aria-expanded', 'false');
  }
  // ---------------------------
  // Rendering helpers
  // ---------------------------
  function pageHeader({ breadcrumb = '', title, subtitle = '', actions = '' }) {
    return `
      <div class="page-header">
        <div class="page-header-row">
          <div>
            ${breadcrumb ? `<div class="breadcrumb">${breadcrumb}</div>` : ''}
            <h1 class="page-title">${title}</h1>
            ${subtitle ? `<p class="page-subtitle">${subtitle}</p>` : ''}
          </div>
          ${actions ? `<div class="page-actions">${actions}</div>` : ''}
        </div>
      </div>
    `;
  }

  function docRow(doc, options = {}) {
    const showContext = options.showContext;
    const contextParts = [];
    if (showContext) {
      contextParts.push(subjectLabel(doc.subject));
      contextParts.push(doc.category);
      contextParts.push(doc.chapter);
    }
    const metaParts = [];
    if (showContext) metaParts.push(`<span>${esc(contextParts.join(' · '))}</span>`);
    metaParts.push(`<span>${esc(doc.size_label || '')}</span>`);
    metaParts.push(`<span>Ajouté le ${esc(doc.added_label || fmtDateShort(doc.added_at))}</span>`);
    const meta = metaParts.join('<span class="dot"></span>');

    return `
      <div class="doc-row" data-doc-id="${esc(doc.id)}">
        <div class="doc-icon pdf" aria-hidden="true">
          <svg viewBox="0 0 24 24" width="20" height="20" fill="none" stroke="currentColor" stroke-width="1.8"><path d="M14 2H7a2 2 0 0 0-2 2v16a2 2 0 0 0 2 2h10a2 2 0 0 0 2-2V8Z"/><path d="M14 2v6h6"/><path d="M9 15h6M9 11h2"/></svg>
        </div>
        <div class="doc-body">
          <div class="doc-title"><a href="#/doc/${encodeURIComponent(doc.id)}">${esc(doc.title || doc.filename)}</a></div>
          <div class="doc-meta">${meta}</div>
        </div>
        <div class="doc-actions">
          <a class="btn btn-sm btn-primary" href="#/doc/${encodeURIComponent(doc.id)}">Ouvrir</a>
          <a class="btn btn-sm btn-secondary" href="${esc(pdfUrl(doc, true))}" title="Télécharger le PDF">Télécharger</a>
        </div>
      </div>
    `;
  }

  function docRowCompact(doc) {
    const meta = `
      <span>${esc(subjectLabel(doc.subject))}</span>
      <span class="dot"></span>
      <span>${esc(doc.category)}</span>
      <span class="dot"></span>
      <span>${esc(doc.chapter)}</span>
    `;
    return `
      <div class="doc-row">
        <div class="doc-icon pdf" aria-hidden="true">
          <svg viewBox="0 0 24 24" width="20" height="20" fill="none" stroke="currentColor" stroke-width="1.8"><path d="M14 2H7a2 2 0 0 0-2 2v16a2 2 0 0 0 2 2h10a2 2 0 0 0 2-2V8Z"/><path d="M14 2v6h6"/><path d="M9 15h6M9 11h2"/></svg>
        </div>
        <div class="doc-body">
          <div class="doc-title"><a href="#/doc/${encodeURIComponent(doc.id)}">${esc(doc.title || doc.filename)}</a></div>
          <div class="doc-meta">${meta}</div>
        </div>
        <div class="doc-actions">
          <a class="btn btn-sm btn-secondary" href="#/doc/${encodeURIComponent(doc.id)}">Ouvrir</a>
        </div>
      </div>
    `;
  }

  function emptyBlock(title, message, actionHtml = '') {
    return `
      <div class="empty-state">
        <div class="empty-icon" aria-hidden="true">
          <svg viewBox="0 0 24 24" width="24" height="24" fill="none" stroke="currentColor" stroke-width="1.8"><path d="M14 2H7a2 2 0 0 0-2 2v16a2 2 0 0 0 2 2h10a2 2 0 0 0 2-2V8Z"/><path d="M14 2v6h6"/></svg>
        </div>
        <h3>${esc(title)}</h3>
        <p>${message}</p>
        ${actionHtml}
      </div>
    `;
  }

  function loadingBlock(message = 'Chargement...') {
    return `
      <div class="loading-state">
        <div class="spinner"></div>
        <p>${esc(message)}</p>
      </div>
    `;
  }
  // ---------------------------
  // Home page
  // ---------------------------
  async function renderHome() {
    setActiveNav('home');
    const main = document.getElementById('mainContent');
    main.innerHTML = loadingBlock('Chargement de la bibliothèque...');

    let stats;
    try {
      stats = await api('/api/stats');
      state.stats = stats;
    } catch (e) {
      main.innerHTML = emptyBlock('Impossible de charger', esc(e.message), '<button class="btn btn-primary" onclick="location.reload()">Réessayer</button>');
      return;
    }

    // Update nav counts
    updateNavCounts(stats.subjects || {});

    const recent = stats.recent || [];
    const subjectCards = (state.config?.subjects || ['Mathematics','Physics-Chemistry','SVT','Informatique','Éducation Islamique','Histoire','Français','English']).map(s => {
      const total = (stats.subjects && stats.subjects[s]) || 0;
      const cls = subjectSlugClass(s);
      return `
        <a class="subject-card" href="#/subject/${encodeURIComponent(s)}">
          <div class="subject-card-top">
            <div class="subject-icon ${cls}" aria-hidden="true">${subjectIcon(s)}</div>
            <span class="badge ${themeBadge(s)}">${total} document${total > 1 ? 's' : ''}</span>
          </div>
          <h3>${esc(subjectLabel(s))}</h3>
          <p class="subject-desc">${esc(SUBJECT_DESCS[s] || '')}</p>
          <div class="category-pills">
            ${(state.config?.categories || ['Cours','Exercices','Séries','Contrôles','Corrections']).map(c => `<span class="category-pill">${esc(c)}</span>`).join('')}
          </div>
          <div class="subject-meta">
            <span class="meta-count">${total} ressource${total > 1 ? 's' : ''} indexée${total > 1 ? 's' : ''}</span>
            <span class="meta-arrow">Explorer <svg viewBox="0 0 24 24" width="16" height="16" fill="none" stroke="currentColor" stroke-width="1.8" aria-hidden="true"><path d="M5 12h14M13 6l6 6-6 6"/></svg></span>
          </div>
        </a>
      `;
    }).join('');

    const recentHtml = recent.length
      ? `<div class="card"><div class="doc-list">${recent.map(d => docRowCompact(d)).join('')}</div></div>`
      : emptyBlock('Aucun document pour le moment', 'Ajoutez des fichiers PDF dans le dossier <strong>MathLibrary</strong> (par matière, catégorie et chapitre). Ils apparaîtront ici automatiquement.', `<button class="btn btn-primary" onclick="window.appOpenFolder()">Ouvrir le dossier MathLibrary</button>`);

    // Recently accessed chapters from localStorage
    const recentChapters = getRecentChapters();
    const recentChaptersHtml = recentChapters.length ? `
      <div class="section">
        <div class="section-header">
          <div>
            <h2 class="section-title">Chapitres consultés récemment</h2>
            <p class="section-sub">Reprenez là où vous vous êtes arrêté.</p>
          </div>
        </div>
        <div class="chapter-grid">
          ${recentChapters.map(ch => `
            <a class="chapter-card" href="#/chapter/${encodeURIComponent(ch.subject)}/${encodeURIComponent(ch.chapter)}">
              <div class="chapter-card-top">
                <div class="chapter-icon" aria-hidden="true">
                  <svg viewBox="0 0 24 24" width="20" height="20" fill="none" stroke="currentColor" stroke-width="1.8"><path d="M3 7a2 2 0 0 1 2-2h5l2 2h7a2 2 0 0 1 2 2v8a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2Z"/></svg>
                </div>
                <span class="badge ${themeBadge(ch.subject)}">${esc(subjectLabel(ch.subject))}</span>
              </div>
              <h3>${esc(ch.chapter)}</h3>
              <div class="chapter-sub">Ouvrir le chapitre</div>
            </a>
          `).join('')}
        </div>
      </div>
    ` : '';

    const libRoot = esc(stats.library_root || '');
    const cloud = isCloud();
    const lastSyncLabel = stats.last_scan_at ? fmtDate(stats.last_scan_at) : '';

    main.innerHTML = `
      <section class="hero">
        <div class="hero-copy">
          <div class="eyebrow"><span class="eyebrow-dot"></span>${cloud ? 'Bibliothèque pédagogique en ligne' : 'Bibliothèque pédagogique locale'}</div>
          <h1 class="hero-title">Votre espace pour le <span class="accent">Tronc Commun Scientifique</span></h1>
          <p class="hero-desc">${cloud
            ? 'Cours, exercices, séries, contrôles et corrections en PDF, organisés par matière et par chapitre. Consultez-les en ligne ou téléchargez-les librement, sans compte.'
            : 'Organisez vos cours, exercices, séries et contrôles en PDF. Déposez vos fichiers dans le dossier MathLibrary : ils sont détectés et publiés automatiquement sur le site.'}</p>
          <div class="hero-actions">
            ${cloud ? `
              <button class="btn btn-primary" onclick="window.appFocusSearch()">
                <svg viewBox="0 0 24 24" width="16" height="16" fill="none" stroke="currentColor" stroke-width="1.8" aria-hidden="true"><circle cx="11" cy="11" r="7"/><path d="M20 20l-3.5-3.5"/></svg>
                Rechercher un document
              </button>
              <a class="btn btn-secondary" href="#/admin">Espace administrateur</a>
            ` : `
              <button class="btn btn-primary" onclick="window.appOpenFolder()">
                <svg viewBox="0 0 24 24" width="16" height="16" fill="none" stroke="currentColor" stroke-width="1.8" aria-hidden="true"><path d="M3 7.5A1.5 1.5 0 0 1 4.5 6H9l2 2h8.5A1.5 1.5 0 0 1 21 9.5v8a1.5 1.5 0 0 1-1.5 1.5h-15A1.5 1.5 0 0 1 3 17.5v-10Z"/></svg>
                Ouvrir le dossier MathLibrary
              </button>
              <a class="btn btn-secondary" href="#/admin">Panneau d'administration</a>
            `}
          </div>
        </div>
        <div class="hero-stats">
          <div class="stat-card">
            <div class="stat-value">${Number(stats.total_documents || 0)}</div>
            <div class="stat-label">Documents</div>
          </div>
          <div class="stat-card">
            <div class="stat-value">${Number(stats.total_chapters || 0)}</div>
            <div class="stat-label">Chapitres</div>
          </div>
          <div class="stat-card">
            <div class="stat-value">${(state.config?.subjects || ['Mathematics','Physics-Chemistry','SVT','Informatique','Éducation Islamique','Histoire','Français','English']).length}</div>
            <div class="stat-label">Matières</div>
          </div>
        </div>
      </section>

      <div class="info-bar">
        ${cloud ? `
          <svg viewBox="0 0 24 24" width="16" height="16" fill="none" stroke="currentColor" stroke-width="1.8" aria-hidden="true" style="flex-shrink:0"><circle cx="12" cy="12" r="9"/><path d="M3 12h18"/><path d="M12 3c2.5 2.5 3.5 5.5 3.5 9s-1 6.5-3.5 9c-2.5-2.5-3.5-5.5-3.5-9S9.5 5.5 12 3Z"/></svg>
          <span>Bibliothèque publique — ${Number(stats.total_documents || 0)} document(s) en ligne.</span>
          <span class="muted">Dernière mise à jour : ${esc(lastSyncLabel || 'en attente de synchronisation')}.</span>
        ` : `
          <svg viewBox="0 0 24 24" width="16" height="16" fill="none" stroke="currentColor" stroke-width="1.8" aria-hidden="true" style="flex-shrink:0"><path d="M3 7.5A1.5 1.5 0 0 1 4.5 6H9l2 2h8.5A1.5 1.5 0 0 1 21 9.5v8a1.5 1.5 0 0 1-1.5 1.5h-15A1.5 1.5 0 0 1 3 17.5v-10Z"/></svg>
          <span>Dossier de la bibliothèque : <code>${libRoot}</code></span>
          <span class="muted">— déposez un PDF dans le bon sous-dossier, il sera publié automatiquement.</span>
          ${(state.network && state.network.lan_urls && state.network.lan_urls.length) ? `<span class="lan-chip">iPad : <code>${esc(state.network.lan_urls[0])}</code></span>` : ''}
        `}
      </div>

      <div class="section" style="margin-top:8px;">
        <div class="section-header">
          <div>
            <h2 class="section-title">Matières</h2>
            <p class="section-sub">Accédez aux ressources par matière et par chapitre.</p>
          </div>
        </div>
        <div class="subject-grid">${subjectCards}</div>
      </div>

      ${recentChaptersHtml}

      <div class="section">
        <div class="section-header">
          <div>
            <h2 class="section-title">Documents récents</h2>
            <p class="section-sub">Les derniers PDF ajoutés à la bibliothèque.</p>
          </div>
          <a class="section-link" href="#/admin">${isCloud() ? "Espace administrateur" : "Voir l'administration"} →</a>
        </div>
        ${recentHtml}
      </div>
    `;

    // footer root
    const footerRoot = document.getElementById('footerRoot');
    if (footerRoot) {
      footerRoot.textContent = stats.library_root
        ? `Dossier : ${stats.library_root}`
        : (isCloud() ? 'Bibliothèque en ligne' : '');
    }
  }
  // ---------------------------
  // Subject page
  // ---------------------------
  async function renderSubject(subjectName) {
    const subject = subjectName;
    setActiveNav('subject-' + subject);
    const main = document.getElementById('mainContent');
    main.innerHTML = loadingBlock('Chargement de la matière...');

    let data;
    try {
      data = await api('/api/subject/' + encodeURIComponent(subject));
    } catch (e) {
      main.innerHTML = emptyBlock('Matière introuvable', esc(e.message), '<a class="btn btn-primary" href="#/">Retour à l\'accueil</a>');
      return;
    }

    const chapters = data.chapters || [];
    const counts = data.category_counts || {};
    const total = Object.values(counts).reduce((a,b) => a + (Number(b)||0), 0);
    const cls = subjectSlugClass(subject);

    const chaptersHtml = chapters.length ? `
      <div class="chapter-grid">
        ${chapters.map(ch => {
          const c = ch.counts || {};
          const chTotal = Object.values(c).reduce((a,b)=>a+(Number(b)||0),0);
          const pills = (data.categories || []).filter(cat => (c[cat]||0) > 0).map(cat =>
            `<span class="chapter-stat"><strong>${Number(c[cat])}</strong> ${esc(cat.toLowerCase())}</span>`
          ).join('');
          return `
            <a class="chapter-card" href="#/chapter/${encodeURIComponent(subject)}/${encodeURIComponent(ch.name)}">
              <div class="chapter-card-top">
                <div class="chapter-icon" aria-hidden="true">
                  <svg viewBox="0 0 24 24" width="20" height="20" fill="none" stroke="currentColor" stroke-width="1.8"><path d="M3 7a2 2 0 0 1 2-2h5l2 2h7a2 2 0 0 1 2 2v8a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2Z"/></svg>
                </div>
                <span class="count-pill">${chTotal}</span>
              </div>
              <h3>${esc(ch.name)}</h3>
              <div class="chapter-sub">${chTotal} document${chTotal > 1 ? 's' : ''}</div>
              <div class="chapter-stats">
                ${pills || '<span class="chapter-stat">Aucun document pour l\'instant</span>'}
              </div>
            </a>
          `;
        }).join('')}
      </div>
    ` : emptyBlock(
      'Aucun chapitre pour le moment',
      `Créez un dossier de chapitre dans <strong>${esc(subjectLabel(subject))}</strong> (par exemple dans Cours ou Exercices). Il sera reconnu automatiquement.`,
      `<button class="btn btn-primary" onclick="window.appOpenFolder('${esc(subject)}')">Ouvrir le dossier de la matière</button>`
    );

    main.innerHTML = `
      <div class="subject-hero ${cls}">
        <div class="subject-hero-left">
          <div class="subject-hero-icon" aria-hidden="true">${subjectIcon(subject)}</div>
          <div>
            <div class="breadcrumb">
              <a href="#/">Accueil</a>
              <span class="sep">/</span>
              <span class="current">${esc(subjectLabel(subject))}</span>
            </div>
            <h1>${esc(subjectLabel(subject))}</h1>
            <p>${esc(SUBJECT_DESCS[subject] || '')} Les documents sont organisés par chapitre et par catégorie.</p>
          </div>
        </div>
        <div class="subject-hero-stats">
          <div class="mini-stat">
            <div class="mini-stat-value">${total}</div>
            <div class="mini-stat-label">Documents</div>
          </div>
          <div class="mini-stat">
            <div class="mini-stat-value">${chapters.length}</div>
            <div class="mini-stat-label">Chapitres</div>
          </div>
        </div>
      </div>

      <div class="info-bar">
        ${isCloud() ? `
          <svg viewBox="0 0 24 24" width="16" height="16" fill="none" stroke="currentColor" stroke-width="1.8" aria-hidden="true" style="flex-shrink:0"><circle cx="12" cy="12" r="9"/><path d="M12 7v5l3 3"/></svg>
          <span>Les documents sont publiés automatiquement depuis la bibliothèque du professeur. Choisissez un chapitre ci-dessous.</span>
        ` : `
          <svg viewBox="0 0 24 24" width="16" height="16" fill="none" stroke="currentColor" stroke-width="1.8" aria-hidden="true" style="flex-shrink:0"><circle cx="12" cy="12" r="9"/><path d="M12 7v5l3 3"/></svg>
          <span>Astuce : déposez un PDF dans <code>${esc(subject)} / Cours / &lt;Chapitre&gt; /</code> pour le publier automatiquement.</span>
          <button class="btn btn-ghost btn-sm" style="margin-left:auto;" onclick="window.appOpenFolder('${esc(subject)}')">Ouvrir ce dossier</button>
        `}
      </div>

      <div class="section" style="margin-top:8px;">
        <div class="section-header">
          <div>
            <h2 class="section-title">Chapitres</h2>
            <p class="section-sub">Choisissez un chapitre pour voir les cours, exercices, séries, contrôles et corrections.</p>
          </div>
          ${isCloud() ? '' : `
          <button class="btn btn-secondary btn-sm" onclick="window.appPromptNewChapter('${esc(subject)}')">
            <svg viewBox="0 0 24 24" width="15" height="15" fill="none" stroke="currentColor" stroke-width="1.8" aria-hidden="true"><path d="M12 5v14M5 12h14"/></svg>
            Nouveau chapitre
          </button>`}
        </div>
        ${chaptersHtml}
      </div>
    `;
  }
  // ---------------------------
  // Chapter page
  // ---------------------------
  async function renderChapter(subject, chapter) {
    setActiveNav('subject-' + subject);
    const main = document.getElementById('mainContent');
    main.innerHTML = loadingBlock('Chargement du chapitre...');

    let data;
    try {
      data = await api(`/api/chapter?subject=${encodeURIComponent(subject)}&chapter=${encodeURIComponent(chapter)}`);
    } catch (e) {
      main.innerHTML = emptyBlock('Chapitre introuvable', esc(e.message), `<a class="btn btn-primary" href="#/subject/${encodeURIComponent(subject)}">Retour à la matière</a>`);
      return;
    }

    saveRecentChapter(subject, chapter);

    const grouped = data.grouped || {};
    const categories = data.categories || ['Cours','Exercices','Séries','Contrôles','Corrections'];
    const total = data.total || 0;

    const blocks = categories.map(cat => {
      const docs = grouped[cat] || [];
      const icon = CATEGORY_ICONS[cat] || CATEGORY_ICONS['Cours'];
      const cls = CATEGORY_CLASS[cat] || 'cat-cours';
      const folderPath = `${subject}/${cat}/${chapter}`;
      return `
        <div class="card category-block">
          <div class="category-block-header">
            <div class="category-block-title">
              <span class="category-block-icon ${cls}" aria-hidden="true">${icon}</span>
              <span>${esc(cat)}</span>
              <span class="count-pill">${docs.length}</span>
            </div>
            <button class="btn btn-ghost btn-sm" onclick="window.appOpenFolder('${esc(folderPath)}')" title="Ouvrir ce dossier dans l'Explorateur">
              <svg viewBox="0 0 24 24" width="15" height="15" fill="none" stroke="currentColor" stroke-width="1.8" aria-hidden="true"><path d="M3 7.5A1.5 1.5 0 0 1 4.5 6H9l2 2h8.5A1.5 1.5 0 0 1 21 9.5v8a1.5 1.5 0 0 1-1.5 1.5h-15A1.5 1.5 0 0 1 3 17.5v-10Z"/></svg>
              Ouvrir le dossier
            </button>
          </div>
          <div class="category-block-body">
            ${docs.length
              ? `<div class="doc-list">${docs.map(d => docRow(d)).join('')}</div>`
              : `<div class="empty-inline">
                   <span>Aucun document dans cette catégorie.</span>
                   <button class="btn btn-ghost btn-sm" onclick="window.appOpenFolder('${esc(folderPath)}')">Déposer un PDF</button>
                 </div>`
            }
          </div>
        </div>
      `;
    }).join('');

    main.innerHTML = `
      ${pageHeader({
        breadcrumb: `
          <a href="#/">Accueil</a>
          <span class="sep">/</span>
          <a href="#/subject/${encodeURIComponent(subject)}">${esc(subjectLabel(subject))}</a>
          <span class="sep">/</span>
          <span class="current">${esc(chapter)}</span>
        `,
        title: esc(chapter),
        subtitle: `${total} document${total > 1 ? 's' : ''} dans ce chapitre. Ajoutez un PDF dans le bon dossier et il apparaîtra automatiquement.`,
        actions: `
          <button class="btn btn-secondary" onclick="window.appOpenFolder('${esc(subject + '/Cours/' + chapter)}')">
            <svg viewBox="0 0 24 24" width="16" height="16" fill="none" stroke="currentColor" stroke-width="1.8" aria-hidden="true"><path d="M3 7.5A1.5 1.5 0 0 1 4.5 6H9l2 2h8.5A1.5 1.5 0 0 1 21 9.5v8a1.5 1.5 0 0 1-1.5 1.5h-15A1.5 1.5 0 0 1 3 17.5v-10Z"/></svg>
            Ouvrir le dossier du chapitre
          </button>
        `
      })}

      <div class="info-bar">
        <svg viewBox="0 0 24 24" width="16" height="16" fill="none" stroke="currentColor" stroke-width="1.8" aria-hidden="true" style="flex-shrink:0"><path d="M12 2v4M12 18v4M4.93 4.93l2.83 2.83M16.24 16.24l2.83 2.83M2 12h4M18 12h4M4.93 19.07l2.83-2.83M16.24 7.76l2.83-2.83"/></svg>
        <span>Publication automatique : placez vos fichiers dans <code>${esc(subject)} / &lt;Catégorie&gt; / ${esc(chapter)} /</code></span>
      </div>

      ${blocks}
    `;
  }
  // ---------------------------
  // PDF Viewer
  // ---------------------------
  async function renderDoc(docId) {
    setActiveNav(null);
    const main = document.getElementById('mainContent');
    main.innerHTML = loadingBlock('Chargement du document...');

    let data;
    try {
      data = await api('/api/doc/' + encodeURIComponent(docId));
    } catch (e) {
      main.innerHTML = emptyBlock('Document introuvable', esc(e.message), '<a class="btn btn-primary" href="#/">Retour à l\'accueil</a>');
      return;
    }
    const doc = data.item;
    state.pdfDocId = doc.id;
    state.pdfDoc = null;
    state.pdfPage = 1;
    state.pdfPageCount = 0;
    state.pdfZoom = 1.1;
    state.pdfRendering = false;
    state.pdfPendingPage = null;

    // mark nav for subject
    setActiveNav('subject-' + doc.subject);
    saveRecentChapter(doc.subject, doc.chapter);

    const fileUrl = pdfUrl(doc, false);
    const downloadUrl = pdfUrl(doc, true);

    main.innerHTML = `
      ${pageHeader({
        breadcrumb: `
          <a href="#/">Accueil</a>
          <span class="sep">/</span>
          <a href="#/subject/${encodeURIComponent(doc.subject)}">${esc(subjectLabel(doc.subject))}</a>
          <span class="sep">/</span>
          <a href="#/chapter/${encodeURIComponent(doc.subject)}/${encodeURIComponent(doc.chapter)}">${esc(doc.chapter)}</a>
          <span class="sep">/</span>
          <span class="current">${esc(doc.title || doc.filename)}</span>
        `,
        title: esc(doc.title || doc.filename),
        subtitle: `${esc(subjectLabel(doc.subject))} · ${esc(doc.category)} · ${esc(doc.chapter)}`,
        actions: `
          <a class="btn btn-secondary" href="${downloadUrl}">
            <svg viewBox="0 0 24 24" width="16" height="16" fill="none" stroke="currentColor" stroke-width="1.8" aria-hidden="true"><path d="M12 3v12"/><path d="m7 11 5 5 5-5"/><path d="M5 19h14"/></svg>
            Télécharger
          </a>
          <a class="btn btn-secondary" href="${fileUrl}" target="_blank" rel="noopener">Ouvrir dans un onglet</a>
        `
      })}

      <div class="viewer-layout">
        <div class="card viewer-main" id="viewerMain">
          <div class="viewer-toolbar">
            <div class="viewer-toolbar-group">
              <button class="icon-btn" id="pdfPrev" type="button" title="Page précédente" aria-label="Page précédente">
                <svg viewBox="0 0 24 24" width="18" height="18" fill="none" stroke="currentColor" stroke-width="1.8"><path d="m15 18-6-6 6-6"/></svg>
              </button>
              <span class="viewer-page-indicator"><span id="pdfPageNum">1</span> / <span id="pdfPageCount">—</span></span>
              <button class="icon-btn" id="pdfNext" type="button" title="Page suivante" aria-label="Page suivante">
                <svg viewBox="0 0 24 24" width="18" height="18" fill="none" stroke="currentColor" stroke-width="1.8"><path d="m9 6 6 6-6 6"/></svg>
              </button>
            </div>
            <div class="viewer-toolbar-group">
              <button class="icon-btn" id="pdfZoomOut" type="button" title="Zoom arrière" aria-label="Zoom arrière">
                <svg viewBox="0 0 24 24" width="18" height="18" fill="none" stroke="currentColor" stroke-width="1.8"><circle cx="11" cy="11" r="7"/><path d="M20 20l-3.5-3.5M8 11h6"/></svg>
              </button>
              <span class="zoom-label" id="pdfZoomLabel">110%</span>
              <button class="icon-btn" id="pdfZoomIn" type="button" title="Zoom avant" aria-label="Zoom avant">
                <svg viewBox="0 0 24 24" width="18" height="18" fill="none" stroke="currentColor" stroke-width="1.8"><circle cx="11" cy="11" r="7"/><path d="M20 20l-3.5-3.5M11 8v6M8 11h6"/></svg>
              </button>
              <button class="icon-btn" id="pdfFitWidth" type="button" title="Ajuster à la largeur" aria-label="Ajuster à la largeur">
                <svg viewBox="0 0 24 24" width="18" height="18" fill="none" stroke="currentColor" stroke-width="1.8"><path d="M3 7V5h4M17 5h4v2M21 17v2h-4M7 19H3v-2M7 12h10M9 9l-3 3 3 3M15 9l3 3-3 3"/></svg>
              </button>
              <button class="icon-btn" id="pdfFullscreen" type="button" title="Plein écran" aria-label="Plein écran">
                <svg viewBox="0 0 24 24" width="18" height="18" fill="none" stroke="currentColor" stroke-width="1.8"><path d="M8 3H5a2 2 0 0 0-2 2v3M21 8V5a2 2 0 0 0-2-2h-3M16 21h3a2 2 0 0 0 2-2v-3M3 16v3a2 2 0 0 0 2 2h3"/></svg>
              </button>
            </div>
          </div>
          <div class="viewer-canvas-wrap" id="pdfCanvasWrap">
            <div class="viewer-loading" id="pdfLoading">
              <div class="spinner"></div>
              <p>Chargement du PDF...</p>
            </div>
            <canvas id="pdfCanvas" style="display:none;"></canvas>
          </div>
        </div>

        <aside class="viewer-side">
          <div class="card viewer-doc-card">
            <div class="viewer-doc-title">${esc(doc.title || doc.filename)}</div>
            <div class="viewer-meta">
              <div class="viewer-meta-row"><span class="viewer-meta-label">Matière</span><span class="viewer-meta-value">${esc(subjectLabel(doc.subject))}</span></div>
              <div class="viewer-meta-row"><span class="viewer-meta-label">Catégorie</span><span class="viewer-meta-value">${esc(doc.category)}</span></div>
              <div class="viewer-meta-row"><span class="viewer-meta-label">Chapitre</span><span class="viewer-meta-value">${esc(doc.chapter)}</span></div>
              <div class="viewer-meta-row"><span class="viewer-meta-label">Fichier</span><span class="viewer-meta-value" title="${esc(doc.filename)}">${esc(doc.filename)}</span></div>
              <div class="viewer-meta-row"><span class="viewer-meta-label">Taille</span><span class="viewer-meta-value">${esc(doc.size_label || '')}</span></div>
              <div class="viewer-meta-row"><span class="viewer-meta-label">Ajouté le</span><span class="viewer-meta-value">${esc(doc.added_label || fmtDate(doc.added_at))}</span></div>
            </div>
            <div class="viewer-side-actions">
              <a class="btn btn-primary" href="${downloadUrl}">
                <svg viewBox="0 0 24 24" width="16" height="16" fill="none" stroke="currentColor" stroke-width="1.8" aria-hidden="true"><path d="M12 3v12"/><path d="m7 11 5 5 5-5"/><path d="M5 19h14"/></svg>
                Télécharger le PDF
              </a>
              <a class="btn btn-secondary" href="${fileUrl}" target="_blank" rel="noopener">Ouvrir dans un nouvel onglet</a>
              <a class="btn btn-secondary" href="#/chapter/${encodeURIComponent(doc.subject)}/${encodeURIComponent(doc.chapter)}">Retour au chapitre</a>
            </div>
          </div>
        </aside>
      </div>
    `;

    bindViewerControls();
    loadPdf(fileUrl);
  }

  function bindViewerControls() {
    const prev = document.getElementById('pdfPrev');
    const next = document.getElementById('pdfNext');
    const zin = document.getElementById('pdfZoomIn');
    const zout = document.getElementById('pdfZoomOut');
    const fit = document.getElementById('pdfFitWidth');
    const fs = document.getElementById('pdfFullscreen');
    if (prev) prev.addEventListener('click', () => changePdfPage(-1));
    if (next) next.addEventListener('click', () => changePdfPage(1));
    if (zin) zin.addEventListener('click', () => changePdfZoom(0.1));
    if (zout) zout.addEventListener('click', () => changePdfZoom(-0.1));
    if (fit) fit.addEventListener('click', fitPdfWidth);
    if (fs) fs.addEventListener('click', togglePdfFullscreen);
  }

  async function loadPdf(url) {
    const loading = document.getElementById('pdfLoading');
    const canvas = document.getElementById('pdfCanvas');
    try {
      if (!window.pdfjsLib) {
        throw new Error("La bibliothèque PDF.js n'est pas chargée.");
      }
      window.pdfjsLib.GlobalWorkerOptions.workerSrc = '/static/vendor/pdfjs/pdf.worker.min.js';
      const task = window.pdfjsLib.getDocument({ url });
      const pdf = await task.promise;
      state.pdfDoc = pdf;
      state.pdfPageCount = pdf.numPages;
      const countEl = document.getElementById('pdfPageCount');
      if (countEl) countEl.textContent = String(pdf.numPages);
      if (loading) loading.style.display = 'none';
      if (canvas) canvas.style.display = 'block';
      await renderPdfPage(1);
    } catch (e) {
      console.error('PDF load error', e);
      if (loading) {
        loading.innerHTML = `
          <div style="color:#f3caca; font-size:15px; margin-bottom:10px;">Impossible d'afficher le PDF dans le lecteur intégré.</div>
          <div style="color:#d7dce2; font-size:13px; line-height:1.7; max-width:520px; margin:0 auto 16px;">${esc(e.message || 'Erreur inconnue')}. Vous pouvez ouvrir ou télécharger le fichier directement.</div>
          <a class="btn btn-primary" href="${esc(url)}" target="_blank" rel="noopener">Ouvrir le PDF</a>
        `;
      }
    }
  }

  async function renderPdfPage(num) {
    const pdf = state.pdfDoc;
    if (!pdf) return;
    if (state.pdfRendering) { state.pdfPendingPage = num; return; }
    state.pdfRendering = true;
    try {
      const page = await pdf.getPage(num);
      const viewport = page.getViewport({ scale: state.pdfZoom });
      const canvas = document.getElementById('pdfCanvas');
      const ctx = canvas.getContext('2d');
      canvas.width = Math.floor(viewport.width);
      canvas.height = Math.floor(viewport.height);
      canvas.style.width = Math.floor(viewport.width) + 'px';
      canvas.style.height = Math.floor(viewport.height) + 'px';
      await page.render({ canvasContext: ctx, viewport }).promise;
      state.pdfPage = num;
      const numEl = document.getElementById('pdfPageNum');
      if (numEl) numEl.textContent = String(num);
      const zEl = document.getElementById('pdfZoomLabel');
      if (zEl) zEl.textContent = Math.round(state.pdfZoom * 100) + '%';
    } catch (e) {
      console.error('PDF render error', e);
      toast('Erreur lors de l\'affichage de la page PDF.', 'error');
    } finally {
      state.pdfRendering = false;
      if (state.pdfPendingPage !== null) {
        const p = state.pdfPendingPage;
        state.pdfPendingPage = null;
        renderPdfPage(p);
      }
    }
  }

  function changePdfPage(delta) {
    if (!state.pdfDoc) return;
    const next = state.pdfPage + delta;
    if (next < 1 || next > state.pdfPageCount) return;
    renderPdfPage(next);
  }

  function changePdfZoom(delta) {
    if (!state.pdfDoc) return;
    const next = Math.min(3.0, Math.max(0.5, Math.round((state.pdfZoom + delta) * 10) / 10));
    state.pdfZoom = next;
    renderPdfPage(state.pdfPage);
  }

  async function fitPdfWidth() {
    if (!state.pdfDoc) return;
    try {
      const page = await state.pdfDoc.getPage(state.pdfPage);
      const wrap = document.getElementById('pdfCanvasWrap');
      const available = wrap.clientWidth - 48; // padding
      const viewport = page.getViewport({ scale: 1 });
      const scale = Math.max(0.5, Math.min(3, available / viewport.width));
      state.pdfZoom = scale;
      renderPdfPage(state.pdfPage);
    } catch (e) { /* ignore */ }
  }

  function togglePdfFullscreen() {
    const el = document.getElementById('viewerMain');
    if (!el) return;
    if (!document.fullscreenElement) {
      if (el.requestFullscreen) el.requestFullscreen().catch(()=>{});
    } else {
      if (document.exitFullscreen) document.exitFullscreen().catch(()=>{});
    }
  }
  // ---------------------------
  // Cloud administration (public site)
  // ---------------------------
  function renderCloudLogin(main, message) {
    main.innerHTML = `
      ${pageHeader({
        breadcrumb: `<a href="#/">Accueil</a><span class="sep">/</span><span class="current">Administration</span>`,
        title: 'Administration',
        subtitle: "Accès réservé au propriétaire de la bibliothèque.",
        actions: `<a class="btn btn-secondary" href="#/">Retour au site</a>`
      })}
      <div class="login-layout">
        <form class="card login-card" id="adminLoginForm" autocomplete="off">
          <div class="login-icon" aria-hidden="true">
            <svg viewBox="0 0 24 24" width="24" height="24" fill="none" stroke="currentColor" stroke-width="1.8"><rect x="4" y="10" width="16" height="11" rx="2"/><path d="M8 10V7a4 4 0 0 1 8 0v3"/><path d="M12 14v3"/></svg>
          </div>
          <h2 class="login-title">Connexion administrateur</h2>
          <p class="login-hint">Saisissez le mot de passe défini lors de l'installation du serveur.</p>
          ${message ? `<div class="login-error">${esc(message)}</div>` : ''}
          <label class="form-label" for="adminPassword">Mot de passe</label>
          <input class="form-input" id="adminPassword" type="password" autocomplete="current-password" required>
          <button class="btn btn-primary btn-block" type="submit" id="adminLoginBtn" style="margin-top:14px;">Se connecter</button>
          <p class="login-note">Le site public reste accessible sans compte : seule la gestion est protégée.</p>
        </form>
      </div>
    `;
    const form = document.getElementById('adminLoginForm');
    const input = document.getElementById('adminPassword');
    if (input) setTimeout(() => input.focus(), 50);
    form.addEventListener('submit', async (event) => {
      event.preventDefault();
      const btn = document.getElementById('adminLoginBtn');
      const password = input.value;
      if (!password) return;
      btn.disabled = true;
      btn.textContent = 'Connexion...';
      try {
        await api('/api/admin/login', { method: 'POST', body: JSON.stringify({ password }) });
        toast('Connexion réussie.', 'success');
        await renderCloudAdmin();
      } catch (e) {
        btn.disabled = false;
        btn.textContent = 'Se connecter';
        renderCloudLogin(main, e.message || 'Connexion impossible.');
      }
    });
  }

  async function logoutAdmin() {
    try {
      await api('/api/admin/logout', { method: 'POST', body: '{}' });
    } catch (e) { /* ignore */ }
    toast('Vous êtes déconnecté.', 'success');
    await renderCloudAdmin();
  }
  window.appLogout = logoutAdmin;

  async function deleteCloudDoc(docId) {
    const confirmed = window.confirm(
      'Retirer ce document du site public ?\n\n' +
      "Le fichier sur le PC n'est pas touché. S'il existe encore dans le dossier MathLibrary, " +
      'il sera republié à la prochaine synchronisation : pour le retirer définitivement, ' +
      'supprimez-le du dossier local.'
    );
    if (!confirmed) return;
    try {
      await api(`/api/admin/doc/${encodeURIComponent(docId)}/delete`, { method: 'POST', body: '{}' });
      toast('Document retiré du site.', 'success');
      await renderCloudAdmin();
    } catch (e) {
      if (e.status === 401) {
        renderCloudLogin(document.getElementById('mainContent'), 'Session expirée, reconnectez-vous.');
        return;
      }
      toast(e.message || 'Suppression impossible.', 'error');
    }
  }
  window.appDeleteDoc = deleteCloudDoc;

  // ---------------------------
  // DOCX -> PDF publishing (admin)
  // ---------------------------
  const DOCX_STATE_LABELS = {
    queued: 'En attente', running: 'Conversion...', done: 'Publié', error: 'Erreur',
  };
  const DOCX_STATE_BADGES = {
    queued: 'badge-warn', running: 'badge-warn', done: 'badge-green', error: 'badge-rose',
  };
  let docxPollTimer = null;

  function docxJobHtml(job) {
    const state = job.state || '';
    const error = job.error ? `<span class="err-text">${esc(job.error)}</span>` : '';
    const retry = state === 'error'
      ? `<button class="btn btn-sm btn-secondary" onclick="window.appDocxRetry('${esc(job.id)}')">Réessayer</button>` : '';
    const link = job.doc_id && state === 'done'
      ? `<a class="btn btn-sm btn-secondary" href="#/doc/${Number(job.doc_id)}">Voir le PDF</a>` : '';
    const master = job.doc_id && state === 'done'
      ? `<a class="btn btn-sm btn-secondary" href="/api/admin/doc/${Number(job.doc_id)}/docx">DOCX source</a>` : '';
    return `
      <div class="log-item">
        <span class="log-time">${esc((job.updated_at || '').replace('T', ' ').slice(0, 16))}</span>
        <span class="badge ${esc(DOCX_STATE_BADGES[state] || '')}">${esc(DOCX_STATE_LABELS[state] || state || 'Inconnu')}</span>
        <span class="log-msg"><strong>${esc(job.title || job.filename || 'DOCX')}</strong> — ${esc(job.step || '')}${error}</span>
        <span class="cell-actions">${link}${master}${retry}</span>
      </div>
    `;
  }

  function renderDocxJobs(jobs) {
    const host = document.getElementById('docxJobsList');
    if (!host) return;
    const list = jobs || [];
    host.innerHTML = list.length
      ? list.map(docxJobHtml).join('')
      : `<div class="table-empty">Aucune conversion DOCX pour le moment.</div>`;
    if (docxPollTimer) { clearTimeout(docxPollTimer); docxPollTimer = null; }
    if (list.some(j => j.state === 'queued' || j.state === 'running')) {
      docxPollTimer = setTimeout(async () => {
        try {
          const data = await api('/api/admin/docx/jobs');
          renderDocxJobs(data.items || []);
        } catch (e) { /* session expirée : le prochain rechargement corrigera */ }
      }, 2500);
    }
  }

  window.appDocxModeChanged = function () {
    const docId = document.getElementById('docxDocId');
    const fields = document.getElementById('docxNewFields');
    if (fields) fields.style.display = docId && docId.value ? 'none' : '';
  };

  window.appDocxSelect = function (docId) {
    const select = document.getElementById('docxDocId');
    if (!select) return;
    select.value = String(Number(docId));
    window.appDocxModeChanged();
    document.getElementById('docxUploadCard')?.scrollIntoView({ behavior: 'smooth', block: 'center' });
  };

  window.appDocxRetry = async function (jobId) {
    try {
      await api(`/api/admin/docx/job/${encodeURIComponent(jobId)}/retry`, {
        method: 'POST', body: '{}',
      });
      toast('Nouvelle tentative lancée.', 'success');
      await renderCloudAdmin();
    } catch (e) {
      toast(e.message || 'Réessai impossible.', 'error');
    }
  };

  window.appDocxUpload = async function (event) {
    event.preventDefault();
    const fileInput = document.getElementById('docxFile');
    const file = fileInput && fileInput.files && fileInput.files[0];
    const status = document.getElementById('docxUploadStatus');
    const btn = document.getElementById('docxUploadBtn');
    if (!file) { toast('Choisissez un fichier .docx.', 'warn'); return; }
    const body = new FormData();
    body.append('file', file);
    const docId = document.getElementById('docxDocId');
    if (docId && docId.value) {
      body.append('doc_id', docId.value);
    } else {
      const map = { docxSubject: 'subject', docxCategory: 'category', docxChapter: 'chapter', docxTitle: 'title' };
      Object.keys(map).forEach((id) => {
        const field = document.getElementById(id);
        if (field && field.value.trim()) body.append(map[id], field.value.trim());
      });
    }
    if (btn) { btn.disabled = true; btn.textContent = 'Envoi...'; }
    if (status) status.textContent = 'DOCX envoyé, conversion en cours...';
    try {
      await api('/api/admin/docx/upload', { method: 'POST', body });
      toast('DOCX reçu. Le PDF sera publié automatiquement.', 'success');
      await renderCloudAdmin();
    } catch (e) {
      if (e.status === 401) {
        renderCloudLogin(document.getElementById('mainContent'), 'Session expirée, reconnectez-vous.');
        return;
      }
      if (status) status.textContent = e.message || 'Échec de l\'envoi.';
      toast(e.message || 'Échec de l\'envoi.', 'error');
    } finally {
      if (btn) { btn.disabled = false; btn.textContent = 'Envoyer et convertir'; }
    }
  };

  async function renderCloudAdmin() {
    const main = document.getElementById('mainContent');
    main.innerHTML = loadingBlock('Vérification de la session...');

    let session;
    try {
      session = await api('/api/admin/session');
    } catch (e) {
      main.innerHTML = emptyBlock('Erreur', esc(e.message), '<button class="btn btn-primary" onclick="window.appRender()">Réessayer</button>');
      return;
    }
    if (!session.authenticated) {
      renderCloudLogin(main);
      return;
    }

    main.innerHTML = loadingBlock("Chargement de l'administration...");
    let data;
    try {
      data = await api('/api/admin/overview');
    } catch (e) {
      if (e.status === 401) {
        renderCloudLogin(main, 'Session expirée, reconnectez-vous.');
        return;
      }
      main.innerHTML = emptyBlock('Erreur', esc(e.message), '<button class="btn btn-primary" onclick="window.appRender()">Réessayer</button>');
      return;
    }

    const stats = data.stats || {};
    const sync = data.sync || {};
    const agent = sync.agent || {};
    const docs = data.documents || [];
    const logs = data.logs || [];
    const publicUrl = data.public_url || '';
    const online = !!sync.online;
    const agentState = agent.status || (online ? 'ok' : 'offline');
    const dotClass = agentState === 'ok' ? 'ok' : (agentState === 'offline' ? 'err' : 'busy');
    const dotLabel = { ok: 'Synchronisé', warning: 'Attention', offline: 'Hors ligne' }[agentState] || 'Inconnu';
    const lastChange = agent.last_change_at || agent.last_sync_at || stats.last_scan_at;

    const docRows = docs.length ? docs.slice(0, 300).map(doc => `
      <tr>
        <td>
          <div class="cell-title">${esc(doc.title || doc.filename)}</div>
          <div class="cell-muted mono">${esc(doc.filename)}</div>
        </td>
        <td class="cell-muted">${esc(subjectLabel(doc.subject))}</td>
        <td class="cell-muted">${esc(doc.category)}</td>
        <td class="cell-muted">${esc(doc.chapter)}</td>
        <td class="cell-muted">${esc(doc.size_label || '')}</td>
        <td class="cell-muted">${esc(doc.added_label || '')}</td>
        <td class="cell-actions">
          <a class="btn btn-sm btn-secondary" href="#/doc/${encodeURIComponent(doc.id)}">Voir</a>
          <button class="btn btn-sm btn-secondary" onclick="window.appEditDoc(${Number(doc.id)})">Modifier</button>
          <button class="btn btn-sm btn-secondary" onclick="window.appDocxSelect(${Number(doc.id)})" title="Remplacer avec un DOCX">DOCX</button>
          <button class="btn btn-sm btn-danger" onclick="window.appDeleteDoc(${Number(doc.id)})">Retirer</button>
        </td>
      </tr>
    `).join('') : `<tr><td colspan="7" class="table-empty">Aucun document publié pour le moment. Ajoutez des PDF dans le dossier MathLibrary sur le PC : ils apparaîtront automatiquement.</td></tr>`;

    const logHtml = logs.length ? logs.map(entry => `
      <div class="log-item">
        <span class="log-time">${esc((entry.ts || '').replace('T', ' ').slice(0, 16))}</span>
        <span class="log-level ${esc(entry.level || 'info')}">${esc(entry.level || 'info')}</span>
        <span class="log-msg">${esc(entry.message || '')}</span>
      </div>
    `).join('') : `<div class="table-empty">Aucun événement pour le moment.</div>`;

    main.innerHTML = `
      ${pageHeader({
        breadcrumb: `<a href="#/">Accueil</a><span class="sep">/</span><span class="current">Administration</span>`,
        title: 'Administration',
        subtitle: "Surveillez la publication et gérez les documents en ligne. Les fichiers restent gérés depuis le PC.",
        actions: `
          <a class="btn btn-secondary" href="${esc(publicUrl || '#/')}" target="_blank" rel="noopener">Voir le site</a>
          <button class="btn btn-secondary" onclick="window.appRender()">Actualiser</button>
          <button class="btn btn-primary" onclick="window.appLogout()">Se déconnecter</button>
        `
      })}

      <div class="admin-stats">
        <div class="admin-stat-card">
          <div class="admin-stat-label">Documents publiés</div>
          <div class="admin-stat-value">${Number(stats.total_documents || 0)}</div>
          <div class="admin-stat-note">Visibles par tous les visiteurs</div>
        </div>
        <div class="admin-stat-card">
          <div class="admin-stat-label">Chapitres</div>
          <div class="admin-stat-value">${Number(stats.total_chapters || 0)}</div>
          <div class="admin-stat-note">Chapitres contenant des documents</div>
        </div>
        <div class="admin-stat-card">
          <div class="admin-stat-label">Dernière mise à jour</div>
          <div class="admin-stat-value small">${esc(lastChange ? fmtDate(lastChange) : 'Jamais')}</div>
          <div class="admin-stat-note">Publication automatique depuis le PC</div>
        </div>
        <div class="admin-stat-card">
          <div class="admin-stat-label">En attente</div>
          <div class="admin-stat-value">${Number(agent.pending || 0)}</div>
          <div class="admin-stat-note">${Number(agent.errors || 0)} erreur(s) signalée(s)</div>
        </div>
        <div class="admin-stat-card">
          <div class="admin-stat-label">Stockage PDF</div>
          <div class="admin-stat-value small">${esc(fmtBytes(sync.storage_bytes || 0))}</div>
          <div class="admin-stat-note">${esc(sync.backend === 's3' ? 'Stockage objet S3' : 'Disque du serveur')}</div>
        </div>
      </div>

      ${online ? '' : `
      <div class="info-bar warn-bar">
        <svg viewBox="0 0 24 24" width="16" height="16" fill="none" stroke="currentColor" stroke-width="1.8" aria-hidden="true" style="flex-shrink:0"><path d="M12 9v4"/><path d="M12 17h.01"/><path d="M10.3 4.5l-7.4 12.8A2 2 0 0 0 4.6 20h14.8a2 2 0 0 0 1.7-2.7l-7.4-12.8a2 2 0 0 0-3.4 0Z"/></svg>
        <span>L'agent de synchronisation du PC ne répond plus. Le site reste en ligne avec les derniers documents publiés. Vérifiez que le PC est allumé et connecté, puis lancez <code>Sync-Status.bat</code>.</span>
      </div>`}

      <div class="card" style="margin-bottom:20px;">
        <div class="category-block-header">
          <div class="category-block-title">
            <span class="sync-dot ${dotClass}" aria-hidden="true"></span>
            <span>État de la synchronisation</span>
            <span class="badge ${agentState === 'ok' ? 'badge-green' : (agentState === 'offline' ? 'badge-rose' : 'badge-warn')}">${esc(dotLabel)}</span>
          </div>
          <span class="count-pill">${esc(agent.hostname || 'PC inconnu')}</span>
        </div>
        <div class="sync-grid">
          <div class="sync-item"><span class="sync-label">Dernière activité</span><span class="sync-value">${esc(agent.last_sync_at ? fmtDate(agent.last_sync_at) : '—')}</span></div>
          <div class="sync-item"><span class="sync-label">Dernier changement publié</span><span class="sync-value">${esc(agent.last_change_at ? fmtDate(agent.last_change_at) : '—')}</span></div>
          <div class="sync-item"><span class="sync-label">Documents sur le PC</span><span class="sync-value">${Number(agent.documents_local || 0)}</span></div>
          <div class="sync-item"><span class="sync-label">Documents en ligne</span><span class="sync-value">${Number(agent.documents_server || stats.total_documents || 0)}</span></div>
          <div class="sync-item"><span class="sync-label">PDF non classés</span><span class="sync-value">${Number(agent.unclassified || 0)}</span></div>
          <div class="sync-item"><span class="sync-label">Intervalle de contrôle</span><span class="sync-value">${agent.interval_seconds ? Number(agent.interval_seconds) + ' s' : '—'}</span></div>
          <div class="sync-item wide"><span class="sync-label">Dossier local</span><span class="sync-value mono">${esc(agent.library_root || '—')}</span></div>
          <div class="sync-item wide"><span class="sync-label">Dernière erreur</span><span class="sync-value ${agent.last_error ? 'err-text' : ''}">${esc(agent.last_error || 'Aucune')}</span></div>
        </div>
      </div>

      <div class="card" id="docxUploadCard" style="margin-bottom:20px;">
        <div class="category-block-header">
          <div class="category-block-title">
            <span class="category-block-icon cat-series" aria-hidden="true">
              <svg viewBox="0 0 24 24" width="16" height="16" fill="none" stroke="currentColor" stroke-width="1.8"><path d="M14 2H7a2 2 0 0 0-2 2v16a2 2 0 0 0 2 2h10a2 2 0 0 0 2-2V8Z"/><path d="M14 2v6h6"/><path d="M9 13h6M9 17h4"/></svg>
            </span>
            <span>Publier une leçon depuis un DOCX</span>
          </div>
          <span class="count-pill">Source unique</span>
        </div>
        <div style="padding:16px;">
          <p class="cell-muted" style="margin-top:0;">
            Déposez le fichier Word : il est conservé sur le serveur comme source, converti en PDF,
            puis la nouvelle version remplace l'ancienne automatiquement. Aucun export PDF manuel.
          </p>
          <form id="docxUploadForm" onsubmit="window.appDocxUpload(event)">
            <div class="sync-grid">
              <div class="sync-item wide">
                <label class="form-label" for="docxDocId">Leçon existante à remplacer (facultatif)</label>
                <select class="form-input" id="docxDocId" onchange="window.appDocxModeChanged()">
                  <option value="">— Nouvelle leçon —</option>
                  ${docs.map(d => `<option value="${Number(d.id)}">${esc(d.title || d.filename)} — ${esc(subjectLabel(d.subject))} / ${esc(d.chapter)}</option>`).join('')}
                </select>
              </div>
              <div class="sync-item wide" id="docxNewFields">
                <div class="sync-grid">
                  <div class="sync-item">
                    <label class="form-label" for="docxSubject">Matière</label>
                    <select class="form-input" id="docxSubject">
                      ${(state.config?.subjects || []).map(s => `<option value="${esc(s)}">${esc(subjectLabel(s))}</option>`).join('')}
                    </select>
                  </div>
                  <div class="sync-item">
                    <label class="form-label" for="docxCategory">Catégorie</label>
                    <select class="form-input" id="docxCategory">
                      ${(state.config?.categories || []).map(c => `<option value="${esc(c)}">${esc(c)}</option>`).join('')}
                    </select>
                  </div>
                  <div class="sync-item wide">
                    <label class="form-label" for="docxChapter">Chapitre</label>
                    <input class="form-input" id="docxChapter" type="text" placeholder="Ex. Polynômes" maxlength="200">
                  </div>
                  <div class="sync-item wide">
                    <label class="form-label" for="docxTitle">Titre (facultatif)</label>
                    <input class="form-input" id="docxTitle" type="text" placeholder="Titre du cours" maxlength="300">
                  </div>
                </div>
              </div>
              <div class="sync-item wide">
                <label class="form-label" for="docxFile">Fichier DOCX</label>
                <input class="form-input" id="docxFile" type="file" accept=".docx,application/vnd.openxmlformats-officedocument.wordprocessingml.document" required>
              </div>
            </div>
            <div style="margin-top:14px;display:flex;gap:10px;align-items:center;flex-wrap:wrap;">
              <button class="btn btn-primary" type="submit" id="docxUploadBtn">Envoyer et convertir</button>
              <span class="cell-muted" id="docxUploadStatus"></span>
            </div>
          </form>
        </div>
      </div>

      <div class="card" style="margin-bottom:20px;">
        <div class="category-block-header">
          <div class="category-block-title">
            <span class="sync-dot ${(data.docx_jobs || []).some(j => j.state === 'error') ? 'err' : 'ok'}" aria-hidden="true"></span>
            <span>Conversions DOCX</span>
            <span class="count-pill">${(data.docx_jobs || []).length}</span>
          </div>
        </div>
        <div class="log-list" id="docxJobsList"></div>
      </div>

      <div class="admin-grid">
        <div class="card">
          <div class="category-block-header">
            <div class="category-block-title">
              <span class="category-block-icon cat-cours" aria-hidden="true">
                <svg viewBox="0 0 24 24" width="16" height="16" fill="none" stroke="currentColor" stroke-width="1.8"><path d="M14 2H7a2 2 0 0 0-2 2v16a2 2 0 0 0 2 2h10a2 2 0 0 0 2-2V8Z"/><path d="M14 2v6h6"/></svg>
              </span>
              <span>Documents publiés</span>
              <span class="count-pill">${docs.length}</span>
            </div>
          </div>
          <div class="table-wrap">
            <table class="table">
              <thead><tr><th>Document</th><th>Matière</th><th>Catégorie</th><th>Chapitre</th><th>Taille</th><th>Ajouté</th><th>Actions</th></tr></thead>
              <tbody>${docRows}</tbody>
            </table>
          </div>
          ${docs.length > 300 ? `<div class="table-empty">Affichage limité aux 300 premiers documents.</div>` : ''}
        </div>

        <div class="card">
          <div class="category-block-header">
            <div class="category-block-title">
              <span class="category-block-icon cat-series" aria-hidden="true">
                <svg viewBox="0 0 24 24" width="16" height="16" fill="none" stroke="currentColor" stroke-width="1.8"><path d="M12 8v5l3 3"/><circle cx="12" cy="12" r="9"/></svg>
              </span>
              <span>Journal du serveur</span>
            </div>
          </div>
          <div class="log-list">${logHtml}</div>
        </div>
      </div>

      <div class="info-bar" style="margin-top:20px;">
        <svg viewBox="0 0 24 24" width="16" height="16" fill="none" stroke="currentColor" stroke-width="1.8" aria-hidden="true" style="flex-shrink:0"><circle cx="12" cy="12" r="9"/><path d="M12 7v5l3 3"/></svg>
        <span>Gestion des fichiers : <code>MathLibrary / Matière / Catégorie / Chapitre / fichier.pdf</code>. Toute modification sur le PC est publiée ou retirée automatiquement.</span>
      </div>
    `;
    renderDocxJobs(data.docx_jobs || []);
  }

  async function renderAdmin() {
    setActiveNav('admin');
    if (isCloud()) return renderCloudAdmin();
    const main = document.getElementById('mainContent');
    main.innerHTML = loadingBlock("Chargement de l'administration...");

    let stats, unclassified, docs, network;
    try {
      [stats, unclassified, docs, network] = await Promise.all([
        api('/api/stats'),
        api('/api/unclassified'),
        api('/api/documents'),
        api('/api/network')
      ]);
      state.stats = stats;
      state.network = network;
    } catch (e) {
      main.innerHTML = emptyBlock('Erreur', esc(e.message), '<button class="btn btn-primary" onclick="window.appRender()">Réessayer</button>');
      return;
    }

    const un = unclassified.items || [];
    const allDocs = docs.items || [];
    const log = stats.log || [];

    const unRows = un.length ? un.map(item => `
      <tr>
        <td>
          <div class="cell-title">${esc(item.filename)}</div>
          <div class="cell-muted mono">${esc(item.rel_path)}</div>
        </td>
        <td class="cell-muted">${esc(item.size_label || '')}</td>
        <td class="cell-muted">${esc(item.mtime_label || '')}</td>
        <td class="cell-actions">
          <button class="btn btn-sm btn-secondary" onclick="window.appOpenFolderPath('${esc(item.rel_path.split('/').slice(0,-1).join('/'))}')">Ouvrir le dossier</button>
        </td>
      </tr>
    `).join('') : `<tr><td colspan="4" class="table-empty">Aucun document non classé. Tous les PDF détectés sont bien rangés.</td></tr>`;

    const docRows = allDocs.length ? allDocs.slice(0, 300).map(doc => `
      <tr>
        <td>
          <div class="cell-title">${esc(doc.title || doc.filename)}</div>
          <div class="cell-muted mono">${esc(doc.filename)}</div>
        </td>
        <td class="cell-muted">${esc(subjectLabel(doc.subject))}</td>
        <td class="cell-muted">${esc(doc.category)}</td>
        <td class="cell-muted">${esc(doc.chapter)}</td>
        <td class="cell-muted">${esc(doc.added_label || '')}</td>
        <td class="cell-actions">
          <a class="btn btn-sm btn-secondary" href="#/doc/${encodeURIComponent(doc.id)}">Voir</a>
          <button class="btn btn-sm btn-secondary" onclick="window.appEditDoc(${Number(doc.id)})">Modifier</button>
        </td>
      </tr>
    `).join('') : `<tr><td colspan="6" class="table-empty">Aucun document indexé pour le moment.</td></tr>`;

    const logHtml = log.length ? log.map(entry => `
      <div class="log-item">
        <span class="log-time">${esc((entry.ts || '').replace('T',' ').slice(0,16))}</span>
        <span class="log-level ${esc(entry.level || 'info')}">${esc(entry.level || 'info')}</span>
        <span class="log-msg">${esc(entry.message || '')}</span>
      </div>
    `).join('') : `<div class="table-empty">Aucun événement pour le moment.</div>`;

    const lanUrls = (network && network.lan_urls) || [];
    const lanRows = lanUrls.length
      ? lanUrls.map(u => `
          <div class="lan-url-row">
            <code>${esc(u)}</code>
            <button class="btn btn-sm btn-secondary" type="button" onclick="window.appCopy('${esc(u)}')">Copier</button>
          </div>
        `).join('')
      : `<div class="table-empty">Aucune adresse réseau détectée. Vérifiez que le PC est connecté au Wi-Fi / réseau local.</div>`;

    main.innerHTML = `
      ${pageHeader({
        breadcrumb: `<a href="#/">Accueil</a><span class="sep">/</span><span class="current">Administration</span>`,
        title: 'Administration',
        subtitle: "Surveillez la bibliothèque, rescannez les dossiers et corrigez les informations des documents si nécessaire.",
        actions: `
          <button class="btn btn-secondary" onclick="window.appOpenFolder()">
            <svg viewBox="0 0 24 24" width="16" height="16" fill="none" stroke="currentColor" stroke-width="1.8" aria-hidden="true"><path d="M3 7.5A1.5 1.5 0 0 1 4.5 6H9l2 2h8.5A1.5 1.5 0 0 1 21 9.5v8a1.5 1.5 0 0 1-1.5 1.5h-15A1.5 1.5 0 0 1 3 17.5v-10Z"/></svg>
            Ouvrir MathLibrary
          </button>
          <button class="btn btn-primary" id="rescanBtn" onclick="window.appRescan()">
            <svg viewBox="0 0 24 24" width="16" height="16" fill="none" stroke="currentColor" stroke-width="1.8" aria-hidden="true"><path d="M3 12a9 9 0 1 0 3-6.7"/><path d="M3 4v5h5"/></svg>
            Rescanner les dossiers
          </button>
        `
      })}

      <div class="admin-stats">
        <div class="admin-stat-card">
          <div class="admin-stat-label">Documents indexés</div>
          <div class="admin-stat-value">${Number(stats.total_documents || 0)}</div>
          <div class="admin-stat-note">PDF détectés et publiés</div>
        </div>
        <div class="admin-stat-card">
          <div class="admin-stat-label">Chapitres</div>
          <div class="admin-stat-value">${Number(stats.total_chapters || 0)}</div>
          <div class="admin-stat-note">Chapitres contenant des documents</div>
        </div>
        <div class="admin-stat-card">
          <div class="admin-stat-label">Dernière synchronisation</div>
          <div class="admin-stat-value small">${esc(stats.last_scan_at ? fmtDate(stats.last_scan_at) : 'Jamais')}</div>
          <div class="admin-stat-note">Rescan automatique au démarrage + surveillance en continu</div>
        </div>
        <div class="admin-stat-card">
          <div class="admin-stat-label">Non classés</div>
          <div class="admin-stat-value">${Number(stats.unclassified_count || 0)}</div>
          <div class="admin-stat-note">PDF hors structure attendue</div>
        </div>
      </div>

      <div class="info-bar">
        <svg viewBox="0 0 24 24" width="16" height="16" fill="none" stroke="currentColor" stroke-width="1.8" aria-hidden="true" style="flex-shrink:0"><path d="M12 9v4"/><path d="M12 17h.01"/><path d="M10.3 4.5l-7.4 12.8A2 2 0 0 0 4.6 20h14.8a2 2 0 0 0 1.7-2.7l-7.4-12.8a2 2 0 0 0-3.4 0Z"/></svg>
        <span>Règle de classement : <code>Matière / Catégorie / Chapitre / fichier.pdf</code>. Les fichiers non conformes apparaissent dans "Documents non classés".</span>
      </div>

      <div class="card" style="margin-bottom:20px;">
        <div class="category-block-header">
          <div class="category-block-title">
            <span class="category-block-icon cat-series" aria-hidden="true">
              <svg viewBox="0 0 24 24" width="16" height="16" fill="none" stroke="currentColor" stroke-width="1.8"><rect x="4" y="2" width="16" height="20" rx="2"/><path d="M9 18h6"/></svg>
            </span>
            <span>Accès depuis iPad / téléphone</span>
          </div>
          <span class="badge badge-green">Même Wi-Fi</span>
        </div>
        <div class="lan-panel">
          <p class="lan-hint">Ouvrez l'une de ces adresses dans Safari (iPad) ou Chrome (téléphone), sur le même réseau Wi-Fi que ce PC :</p>
          ${lanRows}
          <p class="lan-hint muted">Si une adresse ne répond pas, vérifiez le pare-feu Windows (lancez <code>Setup-LAN-Access.bat</code> une seule fois).</p>
        </div>
      </div>

      <div class="admin-grid">
        <div style="display:flex; flex-direction:column; gap:20px;">
          <div class="card">
            <div class="category-block-header">
              <div class="category-block-title">
                <span class="category-block-icon cat-controles" aria-hidden="true">
                  <svg viewBox="0 0 24 24" width="16" height="16" fill="none" stroke="currentColor" stroke-width="1.8"><path d="M12 9v4"/><path d="M12 17h.01"/><path d="M10.3 4.5l-7.4 12.8A2 2 0 0 0 4.6 20h14.8a2 2 0 0 0 1.7-2.7l-7.4-12.8a2 2 0 0 0-3.4 0Z"/></svg>
                </span>
                <span>Documents non classés</span>
                <span class="count-pill">${un.length}</span>
              </div>
            </div>
            <div class="table-wrap">
              <table class="table">
                <thead><tr><th>Fichier</th><th>Taille</th><th>Modifié</th><th>Action</th></tr></thead>
                <tbody>${unRows}</tbody>
              </table>
            </div>
          </div>

          <div class="card">
            <div class="category-block-header">
              <div class="category-block-title">
                <span class="category-block-icon cat-cours" aria-hidden="true">
                  <svg viewBox="0 0 24 24" width="16" height="16" fill="none" stroke="currentColor" stroke-width="1.8"><path d="M14 2H7a2 2 0 0 0-2 2v16a2 2 0 0 0 2 2h10a2 2 0 0 0 2-2V8Z"/><path d="M14 2v6h6"/></svg>
                </span>
                <span>Tous les documents</span>
                <span class="count-pill">${allDocs.length}</span>
              </div>
            </div>
            <div class="table-wrap">
              <table class="table">
                <thead><tr><th>Document</th><th>Matière</th><th>Catégorie</th><th>Chapitre</th><th>Ajouté</th><th>Actions</th></tr></thead>
                <tbody>${docRows}</tbody>
              </table>
            </div>
            ${allDocs.length > 300 ? `<div class="table-empty">Affichage limité aux 300 premiers documents. Utilisez la recherche pour trouver un document précis.</div>` : ''}
          </div>
        </div>

        <div class="card">
          <div class="category-block-header">
            <div class="category-block-title">
              <span class="category-block-icon cat-series" aria-hidden="true">
                <svg viewBox="0 0 24 24" width="16" height="16" fill="none" stroke="currentColor" stroke-width="1.8"><path d="M12 8v5l3 3"/><circle cx="12" cy="12" r="9"/></svg>
              </span>
              <span>Journal de synchronisation</span>
            </div>
          </div>
          <div class="log-list">${logHtml}</div>
        </div>
      </div>
    `;
  }
  // ---------------------------
  // Recent chapters (localStorage)
  // ---------------------------
  const RECENT_CHAPTERS_KEY = 'mathlibrary_recent_chapters';

  function getRecentChapters() {
    try {
      const raw = localStorage.getItem(RECENT_CHAPTERS_KEY);
      const arr = raw ? JSON.parse(raw) : [];
      return Array.isArray(arr) ? arr.slice(0, 6) : [];
    } catch { return []; }
  }

  function saveRecentChapter(subject, chapter) {
    if (!subject || !chapter) return;
    try {
      let arr = getRecentChapters();
      arr = arr.filter(x => !(x.subject === subject && x.chapter === chapter));
      arr.unshift({ subject, chapter, at: new Date().toISOString() });
      localStorage.setItem(RECENT_CHAPTERS_KEY, JSON.stringify(arr.slice(0, 8)));
    } catch { /* ignore */ }
  }

  // ---------------------------
  // Actions
  // ---------------------------
  async function openFolder(subpath) {
    if (isCloud()) {
      toast("Cette action n'est disponible que sur le PC qui héberge la bibliothèque.", 'info');
      return;
    }
    try {
      setSync('busy', 'Ouverture...');
      const res = await api('/api/open-folder', {
        method: 'POST',
        body: JSON.stringify(subpath ? { subpath } : {})
      });
      if (res && res.ok) {
        toast('Dossier ouvert dans l\'Explorateur Windows.', 'success');
      }
      setSync('ok', 'Synchronisé');
    } catch (e) {
      setSync('err', 'Erreur');
      toast(e.message || "Impossible d'ouvrir le dossier.", 'error');
    }
  }
  window.appOpenFolder = (subpath) => openFolder(subpath);
  window.appOpenFolderPath = (subpath) => openFolder(subpath);

  async function rescanLibrary() {
    if (isCloud()) {
      toast("La publication est automatique : aucune action nécessaire ici.", 'info');
      return;
    }
    const btn = document.getElementById('rescanBtn');
    if (btn) { btn.disabled = true; btn.textContent = 'Scan en cours...'; }
    setSync('busy', 'Scan en cours...');
    try {
      const res = await api('/api/rescan', { method: 'POST', body: '{}' });
      const s = res.summary || {};
      toast(`Scan terminé : +${s.added||0} ajouté(s), ~${s.updated||0} mis à jour, -${s.pruned||0} supprimé(s).`, 'success');
      await refreshStats();
      await renderRoute(); // refresh current view
      setSync('ok', 'Synchronisé');
    } catch (e) {
      toast(e.message || 'Erreur pendant le scan.', 'error');
      setSync('err', 'Erreur');
    } finally {
      if (btn) { btn.disabled = false; btn.innerHTML = '<svg viewBox="0 0 24 24" width="16" height="16" fill="none" stroke="currentColor" stroke-width="1.8" aria-hidden="true"><path d="M3 12a9 9 0 1 0 3-6.7"/><path d="M3 4v5h5"/></svg> Rescanner les dossiers'; }
    }
  }
  window.appRescan = rescanLibrary;

  async function editDoc(docId) {
    let doc;
    try {
      const data = await api('/api/doc/' + encodeURIComponent(docId));
      doc = data.item;
    } catch (e) {
      toast(e.message, 'error');
      return;
    }
    const overlay = document.getElementById('modalOverlay');
    const body = document.getElementById('modalBody');
    const footer = document.getElementById('modalFooter');
    document.getElementById('modalTitle').textContent = 'Modifier le document';

    const subjects = (state.config && state.config.subjects) || ['Mathematics','Physics-Chemistry','SVT','Informatique','Éducation Islamique','Histoire','Français','English'];
    const categories = (state.config && state.config.categories) || ['Cours','Exercices','Séries','Contrôles','Corrections'];

    body.innerHTML = `
      <div class="form-group">
        <label class="form-label" for="editTitle">Titre affiché</label>
        <input class="form-input" id="editTitle" type="text" value="${esc(doc.title || '')}">
        <div class="form-hint">Ce titre est affiché sur le site. Le fichier original n'est pas renommé.</div>
      </div>
      <div class="form-group">
        <label class="form-label" for="editSubject">Matière</label>
        <select class="form-select" id="editSubject">
          ${subjects.map(s => `<option value="${esc(s)}" ${s===doc.subject?'selected':''}>${esc(subjectLabel(s))}</option>`).join('')}
        </select>
      </div>
      <div class="form-group">
        <label class="form-label" for="editCategory">Catégorie</label>
        <select class="form-select" id="editCategory">
          ${categories.map(c => `<option value="${esc(c)}" ${c===doc.category?'selected':''}>${esc(c)}</option>`).join('')}
        </select>
      </div>
      <div class="form-group">
        <label class="form-label" for="editChapter">Chapitre</label>
        <input class="form-input" id="editChapter" type="text" value="${esc(doc.chapter || '')}">
        <div class="form-hint">Pour un classement durable, placez aussi le fichier dans le bon dossier. Cette correction met à jour l'index.</div>
      </div>
      <div class="form-group">
        <div class="form-label">Fichier original</div>
        <div class="mono muted" style="word-break:break-all;">${esc(doc.rel_path || '')}</div>
      </div>
    `;
    footer.innerHTML = `
      <button class="btn btn-secondary" type="button" id="modalCancel">Annuler</button>
      <button class="btn btn-primary" type="button" id="modalSave">Enregistrer</button>
    `;
    overlay.classList.add('open');
    overlay.setAttribute('aria-hidden', 'false');

    document.getElementById('modalCancel').onclick = closeModal;
    document.getElementById('modalSave').onclick = async () => {
      const payload = {
        id: doc.id,
        title: document.getElementById('editTitle').value.trim(),
        subject: document.getElementById('editSubject').value,
        category: document.getElementById('editCategory').value,
        chapter: document.getElementById('editChapter').value.trim(),
      };
      try {
        await api('/api/doc/update', { method: 'POST', body: JSON.stringify(payload) });
        toast('Document mis à jour.', 'success');
        closeModal();
        await refreshStats();
        renderRoute();
      } catch (e) {
        toast(e.message || 'Erreur lors de la mise à jour.', 'error');
      }
    };
  }
  window.appEditDoc = editDoc;

  function closeModal() {
    const overlay = document.getElementById('modalOverlay');
    overlay.classList.remove('open');
    overlay.setAttribute('aria-hidden', 'true');
  }

  function promptNewChapter(subject) {
    const overlay = document.getElementById('modalOverlay');
    const body = document.getElementById('modalBody');
    const footer = document.getElementById('modalFooter');
    document.getElementById('modalTitle').textContent = 'Nouveau chapitre';
    body.innerHTML = `
      <div class="form-group">
        <label class="form-label" for="newChapterName">Nom du chapitre</label>
        <input class="form-input" id="newChapterName" type="text" placeholder="Ex. Trigonométrie">
        <div class="form-hint">Le dossier du chapitre sera créé dans toutes les catégories de <strong>${esc(subjectLabel(subject))}</strong> (Cours, Exercices, Séries, Contrôles, Corrections).</div>
      </div>
    `;
    footer.innerHTML = `
      <button class="btn btn-secondary" type="button" id="modalCancel">Annuler</button>
      <button class="btn btn-primary" type="button" id="modalSave">Créer le chapitre</button>
    `;
    overlay.classList.add('open');
    overlay.setAttribute('aria-hidden', 'false');
    document.getElementById('modalCancel').onclick = closeModal;
    const save = async () => {
      const name = document.getElementById('newChapterName').value.trim();
      if (!name) { toast('Veuillez saisir un nom de chapitre.', 'warn'); return; }
      try {
        await api('/api/chapters/ensure', { method: 'POST', body: JSON.stringify({ subject, chapter: name }) });
        toast('Chapitre créé.', 'success');
        closeModal();
        renderRoute();
      } catch (e) {
        toast(e.message || 'Erreur lors de la création.', 'error');
      }
    };
    document.getElementById('modalSave').onclick = save;
    document.getElementById('newChapterName').addEventListener('keydown', (e) => { if (e.key === 'Enter') { e.preventDefault(); save(); } });
    setTimeout(() => document.getElementById('newChapterName').focus(), 50);
  }
  window.appPromptNewChapter = promptNewChapter;
  // ---------------------------
  // Search
  // ---------------------------
  function setupSearch() {
    const input = document.getElementById('globalSearch');
    const results = document.getElementById('searchResults');
    if (!input || !results) return;

    const closeResults = () => { results.classList.remove('open'); results.innerHTML = ''; };

    input.addEventListener('input', () => {
      const q = input.value.trim();
      clearTimeout(state.searchTimer);
      if (!q) { closeResults(); return; }
      state.searchTimer = setTimeout(() => runSearch(q), 220);
    });

    input.addEventListener('focus', () => {
      if (input.value.trim() && results.innerHTML.trim()) results.classList.add('open');
    });

    input.addEventListener('keydown', (e) => {
      if (e.key === 'Escape') { closeResults(); input.blur(); }
    });

    document.addEventListener('click', (e) => {
      if (!e.target.closest('.topbar-search')) closeResults();
    });

    // Ctrl+K shortcut
    document.addEventListener('keydown', (e) => {
      if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === 'k') {
        e.preventDefault();
        input.focus();
        input.select();
      }
    });
  }

  function highlight(text, q) {
    const t = String(text || '');
    const qi = q.toLowerCase();
    const idx = t.toLowerCase().indexOf(qi);
    if (idx === -1) return esc(t);
    return esc(t.slice(0, idx)) + '<mark class="search-highlight">' + esc(t.slice(idx, idx + q.length)) + '</mark>' + esc(t.slice(idx + q.length));
  }

  async function runSearch(q) {
    const results = document.getElementById('searchResults');
    try {
      const data = await api('/api/search?q=' + encodeURIComponent(q));
      const chapters = data.chapters || [];
      const docs = data.items || [];
      const subjects = data.subjects || [];
      if (!chapters.length && !docs.length && !subjects.length) {
        results.innerHTML = `<div class="search-empty">Aucun résultat pour « ${esc(q)} ».</div>`;
        results.classList.add('open');
        return;
      }

      let html = '';
      if (subjects.length) {
        html += `<div class="search-group-title">Matières</div>`;
        html += subjects.slice(0, 4).map(s => `
          <a class="search-result-item" href="#/subject/${encodeURIComponent(s.subject)}">
            <div class="search-result-icon" aria-hidden="true">
              <svg viewBox="0 0 24 24" width="16" height="16" fill="none" stroke="currentColor" stroke-width="1.8"><path d="M4 19.5v-15A2.5 2.5 0 0 1 6.5 2H20v20H6.5a2.5 2.5 0 0 1 0-5H20"/></svg>
            </div>
            <div class="search-result-body">
              <div class="search-result-title">${highlight(subjectLabel(s.subject), q)}</div>
              <div class="search-result-meta">Matière</div>
            </div>
          </a>
        `).join('');
      }
      if (chapters.length) {
        html += `<div class="search-group-title">Chapitres</div>`;
        html += chapters.slice(0, 6).map(ch => `
          <a class="search-result-item" href="#/chapter/${encodeURIComponent(ch.subject)}/${encodeURIComponent(ch.chapter)}">
            <div class="search-result-icon" aria-hidden="true">
              <svg viewBox="0 0 24 24" width="16" height="16" fill="none" stroke="currentColor" stroke-width="1.8"><path d="M3 7a2 2 0 0 1 2-2h5l2 2h7a2 2 0 0 1 2 2v8a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2Z"/></svg>
            </div>
            <div class="search-result-body">
              <div class="search-result-title">${highlight(ch.chapter, q)}</div>
              <div class="search-result-meta">${esc(subjectLabel(ch.subject))}</div>
            </div>
          </a>
        `).join('');
      }
      if (docs.length) {
        html += `<div class="search-group-title">Documents</div>`;
        html += docs.slice(0, 8).map(doc => `
          <a class="search-result-item" href="#/doc/${encodeURIComponent(doc.id)}">
            <div class="search-result-icon pdf" aria-hidden="true">
              <svg viewBox="0 0 24 24" width="16" height="16" fill="none" stroke="currentColor" stroke-width="1.8"><path d="M14 2H7a2 2 0 0 0-2 2v16a2 2 0 0 0 2 2h10a2 2 0 0 0 2-2V8Z"/><path d="M14 2v6h6"/></svg>
            </div>
            <div class="search-result-body">
              <div class="search-result-title">${highlight(doc.title || doc.filename, q)}</div>
              <div class="search-result-meta">${esc(subjectLabel(doc.subject))} · ${esc(doc.category)} · ${esc(doc.chapter)}</div>
            </div>
          </a>
        `).join('');
      }
      results.innerHTML = html;
      results.classList.add('open');

      // close on click
      results.querySelectorAll('a.search-result-item').forEach(a => {
        a.addEventListener('click', () => {
          results.classList.remove('open');
          document.getElementById('globalSearch').value = '';
        });
      });
    } catch (e) {
      results.innerHTML = `<div class="search-empty">Erreur de recherche.</div>`;
      results.classList.add('open');
    }
  }
  // ---------------------------
  // Routing
  // ---------------------------
  function parseHash() {
    const hash = window.location.hash || '#/';
    const path = hash.replace(/^#/, '');
    const parts = path.split('/').filter(Boolean);
    if (parts.length === 0) return { name: 'home', params: {} };
    if (parts[0] === 'subject' && parts[1]) return { name: 'subject', params: { subject: decodeURIComponent(parts[1]) } };
    if (parts[0] === 'chapter' && parts[1] && parts[2]) return { name: 'chapter', params: { subject: decodeURIComponent(parts[1]), chapter: decodeURIComponent(parts.slice(2).join('/')) } };
    if (parts[0] === 'doc' && parts[1]) return { name: 'doc', params: { id: decodeURIComponent(parts[1]) } };
    if (parts[0] === 'admin') return { name: 'admin', params: {} };
    return { name: 'home', params: {} };
  }

  async function renderRoute() {
    const route = parseHash();
    state.currentRoute = route.name;
    state.currentParams = route.params;
    closeSidebar();
    // close search
    const sr = document.getElementById('searchResults');
    if (sr) sr.classList.remove('open');

    try {
      switch (route.name) {
        case 'home': await renderHome(); break;
        case 'subject': await renderSubject(route.params.subject); break;
        case 'chapter': await renderChapter(route.params.subject, route.params.chapter); break;
        case 'doc': await renderDoc(route.params.id); break;
        case 'admin': await renderAdmin(); break;
        default: await renderHome();
      }
    } catch (e) {
      console.error('Render error', e);
      const main = document.getElementById('mainContent');
      main.innerHTML = emptyBlock('Erreur d\'affichage', esc(e.message || 'Une erreur est survenue.'), '<a class="btn btn-primary" href="#/">Retour à l\'accueil</a>');
    }
    window.scrollTo({ top: 0, behavior: 'instant' });
  }
  window.appRender = renderRoute;

  // ---------------------------
  // Stats / sync polling
  // ---------------------------
  function updateNavCounts(subjects) {
    for (const [name, count] of Object.entries(subjects || {})) {
      const el = document.getElementById('nav-count-' + name);
      if (el) el.textContent = String(count);
    }
  }

  async function refreshStats() {
    try {
      const stats = await api('/api/stats');
      const prevScan = state.lastScanAt;
      const prevTotal = state.lastTotalDocs;
      state.stats = stats;
      state.lastScanAt = stats.last_scan_at;
      state.lastTotalDocs = stats.total_documents;
      updateNavCounts(stats.subjects || {});
      const footerRoot = document.getElementById('footerRoot');
      if (footerRoot && stats.library_root) footerRoot.textContent = `Dossier : ${stats.library_root}`;
      if (isCloud()) {
        if (!stats.last_scan_at) {
          setSync('busy', 'En attente de synchro');
        } else {
          const last = Date.parse(stats.last_scan_at);
          const ageMs = Number.isFinite(last) ? Date.now() - last : 0;
          if (ageMs > 36 * 3600 * 1000) setSync('busy', 'Synchro ancienne');
          else setSync('ok', 'À jour');
        }
      } else {
        setSync('ok', 'Synchronisé');
      }

      // Auto-refresh current page when library changed (new/removed files detected)
      const changed = (prevScan && stats.last_scan_at && prevScan !== stats.last_scan_at)
        || (prevTotal !== null && prevTotal !== stats.total_documents);
      if (changed) {
        // Don't disrupt the PDF viewer while reading
        if (state.currentRoute !== 'doc') {
          renderRoute();
        } else {
          // show a subtle toast
          toast('La bibliothèque a été mise à jour.', 'info');
        }
      }
      return stats;
    } catch (e) {
      setSync('err', 'Hors connexion');
      return null;
    }
  }

  function startPolling() {
    if (state.pollTimer) clearInterval(state.pollTimer);
    state.pollTimer = setInterval(refreshStats, 5000);
  }
  // ---------------------------
  // Init
  // ---------------------------
  async function init() {
    // Sidebar mobile overlay
    const overlay = document.createElement('div');
    overlay.className = 'sidebar-overlay';
    overlay.addEventListener('click', closeSidebar);
    document.body.appendChild(overlay);

    const mobileBtn = document.getElementById('mobileMenuBtn');
    if (mobileBtn) {
      mobileBtn.addEventListener('click', () => {
        const sidebar = document.querySelector('.sidebar');
        const isOpen = sidebar.classList.toggle('open');
        overlay.classList.toggle('open', isOpen);
        mobileBtn.setAttribute('aria-expanded', isOpen ? 'true' : 'false');
      });
    }

    // Modal close
    document.getElementById('modalClose').addEventListener('click', closeModal);
    document.getElementById('modalOverlay').addEventListener('click', (e) => {
      if (e.target.id === 'modalOverlay') closeModal();
    });
    document.addEventListener('keydown', (e) => {
      if (e.key === 'Escape') closeModal();
    });

    // Open folder button
    document.getElementById('openFolderBtn').addEventListener('click', () => openFolder());

    // Search
    setupSearch();

    // Load config
    try {
      const cfg = await api('/api/config');
      state.config = cfg;
      applyMode();
      const footerRoot = document.getElementById('footerRoot');
      if (footerRoot && cfg.library_root) footerRoot.textContent = `Dossier : ${cfg.library_root}`;
    } catch (e) {
      console.error('Config load failed', e);
      state.config = { subjects: ['Mathematics','Physics-Chemistry','SVT','Informatique','Éducation Islamique','Histoire','Français','English'], categories: ['Cours','Exercices','Séries','Contrôles','Corrections'] };
      applyMode();
    }

    // Network info (LAN URLs for iPad / phone) - local mode only
    if (isCloud()) {
      state.network = null;
    } else {
      try {
        state.network = await api('/api/network');
      } catch (e) {
        state.network = null;
      }
    }

    // Initial stats
    await refreshStats();

    // Route
    window.addEventListener('hashchange', renderRoute);
    await renderRoute();

    // Poll for changes (watcher updates)
    startPolling();
  }

  // Expose render for admin refresh
  window.appRender = renderRoute;

  if (document.readyState === 'loading') {
    document.addEventListener('DOMContentLoaded', init);
  } else {
    init();
  }
})();
