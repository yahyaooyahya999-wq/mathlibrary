/* EduNex — library UI */
(function () {
  'use strict';

  var LEVELS = [
    { slug: 'tronc-commun', label: 'Tronc Commun', note: 'Les bases du programme, chapitre par chapitre.' },
    { slug: '1ere-bac', label: '1ère Bac', note: 'Approfondissement et préparation au bac.' },
    { slug: '2eme-bac', label: '2ème Bac', note: 'Révision, contrôles et examens blancs.' }
  ];

  var CATEGORIES = [
    { slug: 'cours', label: 'Cours' },
    { slug: 'exercices', label: 'Exercices corrigés' },
    { slug: 'series', label: 'Séries de révision' },
    { slug: 'diagnostics', label: 'Tests diagnostiques' },
    { slug: 'controles', label: 'Contrôles' },
    { slug: 'devoirs', label: 'Devoirs à la maison' },
    { slug: 'examens-blancs', label: 'Examens blancs' }
  ];

  var SUBJECTS = [
    { slug: 'mathematiques', label: 'Mathématiques', color: '#0f766e' },
    { slug: 'physique-chimie', label: 'Physique-Chimie', color: '#2563eb' },
    { slug: 'svt', label: 'SVT', color: '#059669' },
    { slug: 'informatique', label: 'Informatique', color: '#7c3aed' },
    { slug: 'education-islamique', label: 'Éducation islamique', color: '#b45309' },
    { slug: 'histoire-geographie', label: 'Histoire-Géographie', color: '#b91c1c' },
    { slug: 'francais', label: 'Français', color: '#c026d3' },
    { slug: 'anglais', label: 'Anglais', color: '#0891b2' },
    { slug: 'philosophie', label: 'Philosophie', color: '#4f46e5' },
    { slug: 'sciences-sociales', label: 'Sciences Sociales', color: '#0e7490' },
    { slug: 'arabe', label: 'Arabe', color: '#d97706' }
  ];

  var state = {
    config: null,
    pdfDoc: null,
    pdfPage: 1,
    pdfPageCount: 0,
    pdfZoom: 1.2,
    pdfRendering: false,
    pdfPendingPage: null,
    outlineSelected: null,
    pdfTask: null
  };

  var app = document.getElementById('app');
  var toastEl = document.getElementById('toast');
  var toastTimer = null;

  function esc(v) {
    return String(v == null ? '' : v)
      .replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;')
      .replace(/"/g, '&quot;').replace(/'/g, '&#39;');
  }

  function toast(msg, type) {
    if (!toastEl) return;
    toastEl.textContent = msg;
    toastEl.className = 'toast show' + (type === 'error' ? ' error' : '');
    clearTimeout(toastTimer);
    toastTimer = setTimeout(function () { toastEl.className = 'toast'; }, 3200);
  }

  async function api(path, opts) {
    var res = await fetch(path, opts || {});
    var data = null;
    try { data = await res.json(); } catch (e) { data = null; }
    if (!res.ok || (data && data.ok === false)) {
      throw new Error((data && data.error) || ('Erreur ' + res.status));
    }
    return data;
  }

  function levelLabel(slug) {
    if (!slug) return 'Tous les niveaux';
    var found = LEVELS.filter(function (l) { return l.slug === slug; })[0];
    return found ? found.label : slug;
  }

  function catLabel(slug) {
    if (!slug) return 'Toutes les ressources';
    var found = CATEGORIES.filter(function (c) { return c.slug === slug; })[0];
    return found ? found.label : slug;
  }

  function subjectLabel(slug) {
    if (!slug) return 'Toutes les matières';
    var found = SUBJECTS.filter(function (s) { return s.slug === slug; })[0];
    return found ? found.label : slug;
  }

  function subjectColor(slug) {
    var found = SUBJECTS.filter(function (s) { return s.slug === slug; })[0];
    return found ? found.color : '#6b7280';
  }

  function subjectHref(level, slug, cat) {
    return '#/matiere/' + encodeURIComponent(level || 'tronc-commun')
      + '/' + encodeURIComponent(slug || '') + (cat ? '/' + encodeURIComponent(cat) : '');
  }

  function syncActiveNav() {
    var hash = location.hash || '#/';
    Array.prototype.forEach.call(document.querySelectorAll('.primary-nav .nav-link'), function (el) {
      var href = el.getAttribute('href') || '';
      el.classList.toggle('active', href !== '#/' && href !== '#/ressources' && hash.indexOf(href.slice(1)) === 0);
    });
    var nav = document.getElementById('primaryNav');
    if (nav) nav.classList.remove('open');
  }

  function goTop() {
    window.scrollTo({ top: 0, behavior: 'auto' });
  }

  function emptyState(message) {
    return '<div class="empty">' + esc(message) + '</div>';
  }

  function docCard(d) {
    d = d || {};
    return '' +
      '<article class="doc-card">' +
        '<span class="tag">' + esc(catLabel(d.category_slug || d.category)) + '</span>' +
        '<h3>' + esc(d.title || d.filename) + '</h3>' +
        '<div class="sub">' + esc(d.subject_label || subjectLabel(d.subject_slug)) + ' · ' +
          esc(d.chapter || 'Chapitre non classé') + ' · ' + esc(levelLabel(d.level)) + '</div>' +
        '<div class="foot"><span>' + esc(d.size_label || '') + '</span>' +
          '<a class="btn btn-ghost btn-small" href="#/doc/' + encodeURIComponent(d.id) + '">Ouvrir</a>' +
        '</div>' +
      '</article>';
  }

  function chapterRow(ch, idx, level) {
    var docs = ch.docs || [];
    var first = docs[0];
    var target = first ? '#/doc/' + encodeURIComponent(first.id)
                       : '#/niveau/' + encodeURIComponent(level || 'tronc-commun');
    return '' +
      '<a class="chapter-row" href="' + target + '">' +
        '<span class="chapter-index">' + String(idx + 1).padStart(2, '0') + '</span>' +
        '<span><h3>' + esc(ch.chapter || ch.title || 'Chapitre') + '</h3>' +
        '<span class="meta">' + esc(ch.subject || '') + (docs.length ? ' · ' + docs.length + ' ressource' + (docs.length > 1 ? 's' : '') : '') + '</span></span>' +
        '<span class="open">Ouvrir →</span>' +
      '</a>';
  }

  function lessonCard(d) {
    d = d || {};
    return '' +
      '<a class="bezel-card" href="#/doc/' + encodeURIComponent(d.id) + '">' +
        '<span class="lesson-kicker">' + esc(d.subject_label || subjectLabel(d.subject_slug)) + ' · ' +
          esc(catLabel(d.category_slug || d.category)) + '</span>' +
        '<span class="lesson-card-title">' + esc(d.title || d.filename) + '</span>' +
        '<span class="lesson-card-open">Ouvrir <span aria-hidden="true">→</span></span>' +
      '</a>';
  }

  function chapterSection(ch, idx) {
    var docs = ch.docs || [];
    return '' +
      '<section class="chapter-block">' +
        '<h2 class="chapter-heading"><span>' + String(idx + 1).padStart(2, '0') + '</span>' +
          esc(ch.chapter || ch.title || 'Chapitre') + '</h2>' +
        (docs.length ? '<div class="doc-grid">' + docs.map(docCard).join('') + '</div>' : '') +
      '</section>';
  }

  function subjectCard(s) {
    s = s || {};
    var levels = s.levels || {};
    var targetLevel = LEVELS.filter(function (l) { return levels[l.slug]; })[0];
    var href = subjectHref(targetLevel ? targetLevel.slug : 'tronc-commun', s.slug);
    return '' +
      '<a class="subject-card" style="--subject-color:' + esc(subjectColor(s.slug)) + '" href="' + href + '">' +
        '<span class="subject-card-bar"></span>' +
        '<span class="subject-card-label">Matière</span>' +
        '<h3>' + esc(s.label || subjectLabel(s.slug)) + '</h3>' +
        '<span class="card-foot"><span>' + esc(s.count || 0) + ' ressource' + (s.count > 1 ? 's' : '') + '</span>' +
        '<span class="arrow">→</span></span>' +
      '</a>';
  }

  function subjectChips(level, subjects, active, cat) {
    var allHref = cat ? '#/niveau/' + encodeURIComponent(level) + '/' + encodeURIComponent(cat)
                      : '#/niveau/' + encodeURIComponent(level);
    return '<div class="chips subject-chips">' +
      '<a class="chip' + (active ? '' : ' active') + '" href="' + allHref + '">Toutes les matières</a>' +
      (subjects || []).map(function (s) {
        return '<a class="chip' + (s.slug === active ? ' active' : '') + '"' +
          ' style="--subject-color:' + esc(subjectColor(s.slug)) + '"' +
          ' href="' + subjectHref(level, s.slug, cat) + '">' +
          esc(s.label || subjectLabel(s.slug)) + '<span class="count">' + esc(s.count || 0) + '</span></a>';
      }).join('') + '</div>';
  }

  function renderHome(data) {
    var stats = (data && data.stats) || {};
    return '' +
      '<section class="hero"><div class="container">' +
        '<div class="eyebrow">Lycée · Maroc</div>' +
        '<h1>La bibliothèque libre des maths du lycée.</h1>' +
        '<p class="lead">Cours, exercices corrigés, contrôles et examens pour le Tronc Commun, la 1ère Bac et la 2ème Bac. Tout est lisible directement dans le navigateur, et les nouveaux documents sont publiés automatiquement.</p>' +
        '<div class="hero-actions">' +
          '<a class="btn btn-primary" href="#/ressources">Parcourir les ressources →</a>' +
          '<a class="btn btn-ghost" href="#/niveau/tronc-commun/cours">Voir les cours</a>' +
        '</div>' +
        '<div class="hero-note">' +
          '<span><b>' + esc(stats.documents || 0) + '</b> documents</span>' +
          '<span><b>' + esc(stats.chapters || 0) + '</b> chapitres</span>' +
          '<span><b>' + esc(stats.subjects || 0) + '</b> matières</span>' +
        '</div>' +
      '</div></section>' +
      '<section class="section-tight"><div class="container">' +
        '<div class="section-head"><div><div class="eyebrow">Bibliothèque</div><h2>Choisissez votre niveau.</h2>' +
        '<p class="lead">Chaque niveau regroupe ses chapitres, ses cours, ses exercices corrigés et ses contrôles.</p></div></div>' +
        '<div class="level-grid">' + LEVELS.map(function (l, i) {
          var count = 0;
          ((data && data.levels) || []).forEach(function (x) { if (x.slug === l.slug) count = x.count || 0; });
          return '<a class="level-card" href="#/niveau/' + l.slug + '">' +
            '<span class="num">0' + (i + 1) + '</span>' +
            '<h3>' + esc(l.label) + '</h3><p>' + esc(l.note) + '</p>' +
            '<span class="card-foot"><span>' + esc(count) + ' ressource' + (count > 1 ? 's' : '') + '</span><span class="arrow">→</span></span>' +
          '</a>';
        }).join('') + '</div>' +
      '</div></section>' +
      '<section class="section-tight subject-section"><div class="container">' +
        '<div class="section-head"><div><div class="eyebrow">Matières</div><h2>Choisissez une matière.</h2>' +
        '<p class="lead">Mathématiques, Physique-Chimie, SVT et toutes les autres matières du lycée.</p></div></div>' +
        '<div class="subject-grid">' + (((data && data.subjects) || []).length
          ? data.subjects.map(subjectCard).join('') : emptyState('Aucune matière pour le moment.')) + '</div>' +
      '</div></section>' +
      '<section class="section section-dark"><div class="container">' +
        '<div class="eyebrow">Mode d’emploi</div><h2>Comment utiliser la bibliothèque.</h2>' +
        '<div class="steps">' +
          '<div class="step"><div class="num">01</div><h3>Choisissez votre niveau</h3><p>Tronc Commun, 1ère Bac ou 2ème Bac. La page du niveau liste tous ses chapitres.</p></div>' +
          '<div class="step"><div class="num">02</div><h3>Choisissez la matière</h3><p>Mathématiques, Physique-Chimie, SVT… puis ouvrez le chapitre voulu.</p></div>' +
          '<div class="step"><div class="num">03</div><h3>Travaillez à votre rythme</h3><p>Lisez le cours directement en ligne et utilisez la table des matières pour passer d’une partie à l’autre. Le PDF reste téléchargeable.</p></div>' +
        '</div>' +
      '</div></section>';
  }

  function renderLevel(level, data) {
    var d = data || {};
    var cats = d.categories || [];
    var chapters = d.chapters || [];
    return '' +
      '<div class="container"><div class="breadcrumb"><a href="#/">Accueil</a><span class="sep">/</span><span>' + esc(levelLabel(level)) + '</span></div>' +
      '<div class="page-head"><div><h1>' + esc(levelLabel(level)) + '</h1>' +
      '<p>Retrouvez les ressources classées par type et par chapitre.</p></div>' +
      '<span class="count-badge">' + esc(d.total || 0) + ' ressources</span></div>' +
      '<h2 class="section-subtitle">Matières</h2>' +
      subjectChips(level, d.subjects, '') +
      '<h2 class="section-subtitle">Types de ressources</h2>' +
      '<div class="chips">' + cats.map(function (c) {
        return '<a class="chip" href="#/niveau/' + encodeURIComponent(level) + '/' + encodeURIComponent(c.slug) + '">' +
          esc(c.label) + '<span class="count">' + esc(c.count || 0) + '</span></a>';
      }).join('') + '</div>' +
      '<h2 style="font-size:24px;margin-bottom:6px">Chapitres</h2>' +
      (chapters.length ? '<div class="chapter-list">' + chapters.map(function (ch, i) { return chapterRow(ch, i, level); }).join('') + '</div>' : emptyState('Aucun chapitre pour ce niveau pour le moment.')) +
      '<div style="height:36px"></div><h2 style="font-size:24px;margin-bottom:6px">Ajouts récents</h2>' +
      ((d.recent && d.recent.length) ? '<div class="doc-grid">' + d.recent.map(docCard).join('') + '</div>' : emptyState('Aucun document récent.')) +
      '</div>';
  }

  function renderCategory(level, cat, data) {
    var d = data || {};
    var chapters = d.chapters || [];
    return '' +
      '<div class="container"><div class="breadcrumb"><a href="#/">Accueil</a><span class="sep">/</span>' +
      '<a href="#/niveau/' + encodeURIComponent(level) + '">' + esc(levelLabel(level)) + '</a><span class="sep">/</span><span>' + esc(catLabel(cat)) + '</span></div>' +
      '<div class="page-head"><div><h1>' + esc(catLabel(cat)) + '</h1>' +
      '<p>' + esc(levelLabel(level)) + ' · ressources classées dans l’ordre des chapitres.</p></div>' +
      '<span class="count-badge">' + esc(d.total || 0) + ' ressources</span></div>' +
      '<h2 class="section-subtitle">Matières</h2>' +
      subjectChips(level, d.subjects, '', cat) +
      '<h2 class="section-subtitle">Types de ressources</h2>' +
      '<div class="chips">' + CATEGORIES.map(function (c) {
        return '<a class="chip' + (c.slug === cat ? ' active' : '') + '" href="#/niveau/' + encodeURIComponent(level) + '/' + encodeURIComponent(c.slug) + '">' +
          esc(c.label) + '</a>';
      }).join('') + '</div>' +
      (chapters.length ? chapters.map(function (ch, i) { return chapterSection(ch, i); }).join('') : emptyState('Aucune ressource dans cette catégorie.')) +
      '</div>';
  }

  function renderSubject(level, slug, data, cat) {
    var d = data || {};
    var label = d.subject_label || subjectLabel(slug);
    var chapters = d.chapters || [];
    var categories = d.categories || [];
    var color = subjectColor(slug);
    var crumb = '<div class="breadcrumb"><a href="#/">Accueil</a><span class="sep">/</span>' +
      '<a href="#/niveau/' + encodeURIComponent(level) + '">' + esc(levelLabel(level)) + '</a><span class="sep">/</span>';
    crumb += cat
      ? '<a href="' + subjectHref(level, slug) + '">' + esc(label) + '</a><span class="sep">/</span><span>' + esc(catLabel(cat)) + '</span>'
      : '<span>' + esc(label) + '</span>';
    crumb += '</div>';
    return '' +
      '<div class="container">' + crumb +
        '<div class="page-head subject-head" style="--subject-color:' + esc(color) + '">' +
          '<div><div class="eyebrow">Matière</div><h1>' + esc(label) + (cat ? ' · ' + esc(catLabel(cat)) : '') + '</h1>' +
          '<p>' + esc(levelLabel(level)) + ' · ' + esc(cat ? 'ressources de cette catégorie' : 'cours, exercices et contrôles') + '</p></div>' +
          '<span class="count-badge">' + esc(d.total || 0) + ' ressources</span>' +
        '</div>' +
        subjectChips(level, d.subjects, slug, cat) +
        '<h2 class="section-subtitle">Types de ressources</h2>' +
        '<div class="chips">' +
          '<a class="chip' + (cat ? '' : ' active') + '" href="' + subjectHref(level, slug) + '">Toutes</a>' +
          categories.map(function (c) {
            return '<a class="chip' + (c.slug === cat ? ' active' : '') + '" href="' +
              subjectHref(level, slug, c.slug) + '">' + esc(c.label) +
              '<span class="count">' + esc(c.count || 0) + '</span></a>';
          }).join('') + '</div>' +
        (chapters.length ? chapters.map(chapterSection).join('')
          : emptyState('Aucune ressource pour cette matière.')) +
        (!cat && d.recent && d.recent.length
          ? '<div style="height:36px"></div><h2 class="section-subtitle">Ajouts récents</h2>' +
            '<div class="doc-grid">' + d.recent.map(docCard).join('') + '</div>' : '') +
      '</div>';
  }

  function renderSubjectsPage(data) {
    var subjects = (data && data.subjects) || [];
    return '' +
      '<div class="container"><div class="breadcrumb"><a href="#/">Accueil</a><span class="sep">/</span><span>Toutes les matières</span></div>' +
      '<div class="page-head"><div><h1>Toutes les matières</h1>' +
      '<p>Parcourez les ressources par matière, du Tronc Commun à la 2ème Bac.</p></div>' +
      '<span class="count-badge">' + subjects.length + ' matières</span></div>' +
      (subjects.length ? '<div class="subject-grid">' + subjects.map(subjectCard).join('') + '</div>'
        : emptyState('Aucune matière pour le moment.')) + '</div>';
  }

  function renderResources(data) {
    var items = (data && data.items) || [];
    var q = (data && data.query) || '';
    var level = (data && data.level) || '';
    var cat = (data && data.category) || '';
    var subject = (data && data.subject) || '';
    return '' +
      '<div class="container"><div class="breadcrumb"><a href="#/">Accueil</a><span class="sep">/</span><span>Toutes les ressources</span></div>' +
      '<div class="page-head"><div><h1>Toutes les ressources</h1><p>Cherchez un chapitre, un type de document ou un niveau.</p></div>' +
      '<span class="count-badge">' + esc(items.length) + ' résultats</span></div>' +
      '<div class="search-bar">' +
        '<input class="input" id="searchInput" placeholder="Rechercher…" value="' + esc(q) + '">' +
        '<select class="select" id="levelFilter"><option value="">Tous les niveaux</option>' + LEVELS.map(function (l) {
          return '<option value="' + l.slug + '"' + (l.slug === level ? ' selected' : '') + '>' + esc(l.label) + '</option>';
        }).join('') + '</select>' +
        '<select class="select" id="subjectFilter"><option value="">Toutes les matières</option>' + SUBJECTS.map(function (s) {
          return '<option value="' + s.slug + '"' + (s.slug === subject ? ' selected' : '') + '>' + esc(s.label) + '</option>';
        }).join('') + '</select>' +
        '<select class="select" id="catFilter"><option value="">Toutes les catégories</option>' + CATEGORIES.map(function (c) {
          return '<option value="' + c.slug + '"' + (c.slug === cat ? ' selected' : '') + '>' + esc(c.label) + '</option>';
        }).join('') + '</select>' +
      '</div>' +
      (items.length ? '<div class="doc-grid">' + items.map(docCard).join('') + '</div>' : emptyState('Aucun document trouvé.')) +
      '</div>';
  }

  function renderArticle(doc, data, related) {
    if (!doc) return '<div class="container"><div class="empty">Document introuvable.</div></div>';
    var article = data || {};
    var blocks = article.blocks || [];
    var toc = article.toc || [];
    var cat = catLabel(doc.category_slug || doc.category);
    var level = doc.level || 'tronc-commun';
    var id = encodeURIComponent(doc.id);
    var content = blocks.map(function (b) {
      if (b.type === 'h') {
        var tag = (b.level || 0) > 0 ? 'h3' : 'h2';
        return '<' + tag + ' class="lesson-section" id="' + esc(b.id) + '">' + esc(b.text) + '</' + tag + '>';
      }
      if (b.type === 'callout') {
        return '<div class="lesson-callout"><span class="callout-label">' + esc(b.label) + '</span>' +
          '<p>' + esc(b.text) + '</p></div>';
      }
      if (b.type === 'image') {
        return '<figure class="lesson-figure">' +
          '<img loading="lazy" src="/api/doc/' + id + '/image/' + encodeURIComponent(b.xref) + '" alt="' + esc(b.caption) + '">' +
          '<figcaption>' + esc(b.caption) + (b.label ? ' <span class="figure-symbols">(' + esc(b.label) + ')</span>' : '') + '</figcaption></figure>';
      }
      if (b.type === 'math') {
        return '<p class="lesson-math">' + esc(b.text) + '</p>';
      }
      return '<p class="lesson-paragraph">' + esc(b.text) + '</p>';
    }).join('');
    if (!article.available) {
      content = emptyState('Le texte de ce document n’a pas pu être extrait. Ouvrez le PDF pour le consulter.');
    }
    var tocHtml = toc.length
      ? toc.map(function (t, i) {
          return '<button type="button" class="toc-link depth-' + Math.min(t.level || 0, 3) + '" data-target="' + esc(t.id) + '">' +
            '<span class="toc-num">' + String(i + 1).padStart(2, '0') + '</span>' +
            '<span class="toc-title">' + esc(t.title) + '</span></button>';
        }).join('')
      : '<p class="outline-empty">Aucun titre détecté dans ce document.</p>';
    return '' +
      '<section class="lesson-hero"><div class="container lesson-container">' +
        '<div class="breadcrumb"><a href="#/">Accueil</a><span class="sep">/</span>' +
          '<a href="#/niveau/' + encodeURIComponent(level) + '">' + esc(levelLabel(level)) + '</a><span class="sep">/</span>' +
          '<a href="' + subjectHref(level, doc.subject_slug) + '">' + esc(doc.subject_label || subjectLabel(doc.subject_slug)) + '</a><span class="sep">/</span>' +
          '<a href="#/niveau/' + encodeURIComponent(level) + '/' + encodeURIComponent(doc.category_slug || 'cours') + '">' + esc(cat) + '</a><span class="sep">/</span>' +
          '<span>' + esc(doc.chapter || 'Document') + '</span></div>' +
        '<div class="lesson-badges"><span class="lesson-kicker">' + esc(doc.subject_label || subjectLabel(doc.subject_slug)) + ' · ' + esc(cat) + '</span>' +
          '<span class="lesson-level">' + esc(levelLabel(level)) + '</span></div>' +
        '<h1>' + esc(doc.title || doc.filename) + '</h1>' +
        '<div class="lesson-meta"><span>' + esc(article.read_minutes || 1) + ' min de lecture</span>' +
          '<span class="dot">·</span><span>' + esc(doc.chapter || 'Chapitre non classé') + '</span></div>' +
        '<div class="lesson-actions">' +
          '<a class="btn btn-emerald" href="/api/doc/' + id + '/file?download=1">Télécharger le PDF <span class="btn-size">' + esc(doc.size_label || '') + '</span></a>' +
          '<a class="btn btn-ghost" href="#/pdf/' + id + '">Voir le PDF</a>' +
        '</div>' +
      '</div></section>' +
      '<section class="lesson-body"><div class="container lesson-layout">' +
        '<article class="lesson-article">' + content +
          (related && related.length ? '<section class="lesson-related"><h2>Ressources liées</h2>' +
            '<div class="lesson-grid">' + related.map(lessonCard).join('') + '</div></section>' : '') +
        '</article>' +
        '<aside class="lesson-aside">' +
          '<div class="lesson-toc-card"><h3>Table des matières</h3><nav id="lessonToc">' + tocHtml + '</nav></div>' +
          '<div class="panel lesson-file"><h3>Le fichier</h3>' +
            '<div class="meta-row"><span>Niveau</span><span>' + esc(levelLabel(level)) + '</span></div>' +
            '<div class="meta-row"><span>Matière</span><span>' + esc(doc.subject_label || doc.subject || '—') + '</span></div>' +
            '<div class="meta-row"><span>Fichier</span><span title="' + esc(doc.filename) + '">' + esc(doc.filename) + '</span></div>' +
            '<div class="meta-row"><span>Pages</span><span>' + esc(article.pages || '—') + '</span></div>' +
          '</div>' +
        '</aside>' +
      '</div></section>';
  }

  function bindArticleToc() {
    var links = Array.prototype.slice.call(document.querySelectorAll('.toc-link'));
    if (!links.length) return;
    var targets = links.map(function (b) { return document.getElementById(b.getAttribute('data-target')); });
    links.forEach(function (btn, i) {
      btn.addEventListener('click', function () {
        var target = targets[i];
        if (target) target.scrollIntoView({ behavior: 'smooth', block: 'start' });
      });
    });
    var sync = function () {
      var y = window.scrollY + 150;
      var active = null;
      targets.forEach(function (el, i) { if (el && el.offsetTop <= y) active = links[i]; });
      links.forEach(function (el) { el.classList.toggle('active', el === active); });
    };
    window.addEventListener('scroll', sync, { passive: true });
    sync();
  }

  function renderPdfViewer(doc) {
    if (!doc) return '<div class="container"><div class="empty">Document introuvable.</div></div>';
    return '' +
      '<div class="container"><div class="breadcrumb"><a href="#/">Accueil</a><span class="sep">/</span>' +
      '<a href="#/niveau/' + encodeURIComponent(doc.level || 'tronc-commun') + '">' + esc(levelLabel(doc.level)) + '</a><span class="sep">/</span>' +
      '<span>' + esc(doc.chapter || 'Document') + '</span></div>' +
      '<div class="page-head"><div><h1 style="font-size:34px">' + esc(doc.title || doc.filename) + '</h1>' +
      '<p>' + esc(catLabel(doc.category_slug || doc.category)) + ' · ' + esc(doc.chapter || 'Chapitre non classé') + '</p></div>' +
      '<a class="btn btn-ghost btn-small" href="#/niveau/' + encodeURIComponent(doc.level || 'tronc-commun') + '">Retour au niveau</a></div>' +
      '<div class="viewer-grid">' +
        '<section class="viewer-main">' +
          '<div class="viewer-toolbar">' +
            '<span class="title">' + esc(doc.filename) + '</span>' +
            '<button class="tool-btn" id="pdfPrev" type="button" title="Page précédente">←</button>' +
            '<span class="page-indicator"><span id="pdfPageNum">1</span> / <span id="pdfPageCount">—</span></span>' +
            '<button class="tool-btn" id="pdfNext" type="button" title="Page suivante">→</button>' +
            '<button class="tool-btn" id="pdfZoomOut" type="button" title="Réduire">−</button>' +
            '<span class="page-indicator" id="pdfZoomLabel">120%</span>' +
            '<button class="tool-btn" id="pdfZoomIn" type="button" title="Agrandir">+</button>' +
            '<button class="tool-btn" id="pdfFit" type="button" title="Adapter à la largeur">↔</button>' +
            '<button class="tool-btn" id="pdfFull" type="button" title="Plein écran">⛶</button>' +
          '</div>' +
          '<div class="canvas-wrap" id="pdfCanvasWrap">' +
            '<div class="pdf-loading" id="pdfLoading"><div class="spinner"></div><div>Chargement du PDF…</div></div>' +
            '<canvas id="pdfCanvas" style="display:none"></canvas>' +
          '</div>' +
        '</section>' +
        '<aside class="viewer-side">' +
          '<div class="panel"><h3>' + esc(doc.title || doc.filename) + '</h3><div class="sub">Informations</div>' +
            '<div class="meta-row"><span>Niveau</span><span>' + esc(levelLabel(doc.level)) + '</span></div>' +
            '<div class="meta-row"><span>Matière</span><span>' + esc(doc.subject || '—') + '</span></div>' +
            '<div class="meta-row"><span>Catégorie</span><span>' + esc(catLabel(doc.category_slug || doc.category)) + '</span></div>' +
            '<div class="meta-row"><span>Chapitre</span><span>' + esc(doc.chapter || '—') + '</span></div>' +
            '<div class="meta-row"><span>Fichier</span><span title="' + esc(doc.filename) + '">' + esc(doc.filename) + '</span></div>' +
            '<div class="meta-row"><span>Taille</span><span>' + esc(doc.size_label || '') + '</span></div>' +
          '</div>' +
          '<div class="panel"><h3>Sommaire du cours</h3><div class="sub">Axes du document</div>' +
            '<div class="viewer-outline" id="pdfOutline"><div class="outline-empty">Chargement du sommaire…</div></div>' +
          '</div>' +
          '<div class="panel side-actions">' +
            '<a class="btn btn-primary btn-small" href="/api/doc/' + encodeURIComponent(doc.id) + '/file?download=1" target="_blank" rel="noopener">Télécharger le PDF</a>' +
            '<a class="btn btn-ghost btn-small" href="/api/doc/' + encodeURIComponent(doc.id) + '/file" target="_blank" rel="noopener">Ouvrir dans un onglet</a>' +
          '</div>' +
        '</aside>' +
      '</div></div>';
  }

  function renderAdminLogin(errorMsg) {
    return '' +
      '<div class="container"><div class="page-head"><div><h1>Administration</h1>' +
      '<p>Connectez-vous pour g?rer les publications.</p></div></div>' +
      '<div class="panel" style="max-width:520px"><h3>Connexion</h3>' +
      (errorMsg ? '<div class="empty" style="margin:10px 0;color:#b91c1c;background:#fff5f5">' + esc(errorMsg) + '</div>' : '') +
      '<form id="adminLoginForm" style="display:grid;gap:12px;margin-top:12px">' +
        '<div class="field"><label>Mot de passe</label><input id="adminPassword" type="password" autocomplete="current-password" required></div>' +
        '<button class="btn btn-primary" id="adminLoginBtn" type="submit">Se connecter</button>' +
      '</form></div></div>';
  }

  function bindAdminLogin() {
    var form = document.getElementById('adminLoginForm');
    if (!form) return;
    form.addEventListener('submit', async function (e) {
      e.preventDefault();
      var btn = document.getElementById('adminLoginBtn');
      if (btn) { btn.disabled = true; btn.textContent = 'Connexion.'; }
      try {
        var password = (document.getElementById('adminPassword') || {}).value || '';
        await api('/api/admin/login', {
          method: 'POST',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({ password: password })
        });
        toast('Connect?.');
        await route();
      } catch (err) {
        app.innerHTML = renderAdminLogin(err.message || 'Mot de passe incorrect.');
        bindAdminLogin();
      }
    });
  }

  function renderAdmin(data) {
    var d = data || {};
    var jobs = d.jobs || [];
    return '' +
      '<div class="container"><div class="breadcrumb"><a href="#/">Accueil</a><span class="sep">/</span><span>Administration</span></div>' +
      '<div class="page-head"><div><h1>Administration</h1><p>Déposez un DOCX : il sera converti et publié automatiquement. Le dossier est aussi surveillé en continu.</p></div>' +
      '<span class="count-badge">' + esc(d.sync_status || 'Synchronisation active') + '</span></div>' +
      '<div class="admin-grid">' +
        '<section class="panel"><h3>Publier un document DOCX</h3><div class="sub">Conversion avec LibreOffice si disponible, sinon avec le moteur intégré.</div>' +
          '<form id="docxUploadForm">' +
            '<div class="field"><label for="docxFile">Fichier .docx</label>' +
              '<div class="file-drop"><input id="docxFile" name="file" type="file" accept=".docx"></div>' +
              '<span class="hint">Le titre et le chapitre sont déduits du nom et de l’emplacement du fichier.</span></div>' +
            '<div class="field"><label for="docxSubject">Matière</label><select class="select" id="docxSubject" name="subject">' +
              (state.config && state.config.subjects ? state.config.subjects : []).map(function (s) {
                return '<option value="' + esc(s.key) + '">' + esc(s.label) + '</option>';
              }).join('') +
            '</select></div>' +
            '<div class="field"><label for="docxCategory">Catégorie</label><select class="select" id="docxCategory" name="category">' +
              CATEGORIES.map(function (c) { return '<option value="' + c.slug + '">' + esc(c.label) + '</option>'; }).join('') +
            '</select></div>' +
            '<div class="field"><label for="docxChapter">Chapitre</label><input class="input" id="docxChapter" name="chapter" placeholder="Les polynômes"></div>' +
            '<div class="field"><label for="docxLevel">Niveau</label><select class="select" id="docxLevel" name="level">' +
              LEVELS.map(function (l) { return '<option value="' + l.slug + '">' + esc(l.label) + '</option>'; }).join('') +
            '</select></div>' +
            '<button class="btn btn-primary" id="docxSubmit" type="submit">Publier le DOCX</button>' +
          '</form>' +
        '</section>' +
        '<section class="panel"><h3>Tâches de conversion</h3><div class="sub">Statut des derniers documents maîtres.</div>' +
          (jobs.length ? jobs.map(function (j) {
            var st = String(j.status || 'pending');
            return '<div class="job"><span>' + esc(j.filename || j.id) + '</span>' +
              '<span style="display:flex;align-items:center;gap:8px">' +
                '<span class="status ' + (st === 'done' || st === 'published' ? 'done' : st === 'error' || st === 'failed' ? 'error' : 'pending') + '">' + esc(st) + '</span>' +
                (st === 'error' || st === 'failed' ? '<button class="btn btn-ghost btn-small" data-retry="' + esc(j.id) + '" type="button">Réessayer</button>' : '') +
              '</span></div>';
          }).join('') : emptyState('Aucune tâche de conversion.')) +
        '</section>' +
      '</div></div>';
  }

  /* ---------------- PDF viewer ---------------- */
  function stopPdfTask() {
    if (state.pdfTask && typeof state.pdfTask.destroy === 'function') {
      try { state.pdfTask.destroy(); } catch (e) { /* ignore */ }
    }
    state.pdfTask = null;
    state.pdfDoc = null;
    state.pdfRendering = false;
    state.pdfPendingPage = null;
    state.outlineSelected = null;
  }

  async function loadPdf(id) {
    stopPdfTask();
    var url = '/api/doc/' + encodeURIComponent(id) + '/file';
    var loading = document.getElementById('pdfLoading');
    var canvas = document.getElementById('pdfCanvas');
    try {
      var task = window.pdfjsLib.getDocument({ url: url });
      state.pdfTask = task;
      var pdf = await task.promise;
      if (!document.getElementById('pdfCanvas')) return;
      state.pdfDoc = pdf;
      state.pdfPageCount = pdf.numPages;
      var countEl = document.getElementById('pdfPageCount');
      if (countEl) countEl.textContent = String(pdf.numPages);
      if (loading) loading.style.display = 'none';
      if (canvas) canvas.style.display = 'block';
      await renderPdfPage(1);
      loadPdfOutline(pdf).catch(function () { renderPdfOutline([]); });
    } catch (e) {
      console.error('PDF load error', e);
      renderPdfOutline([]);
      if (loading) {
        loading.innerHTML = '<div style="margin-bottom:10px">Impossible d’afficher le PDF dans le lecteur intégré.</div>' +
          '<a class="btn btn-primary btn-small" href="' + esc(url) + '" target="_blank" rel="noopener">Ouvrir le PDF</a>';
      }
    }
  }

  async function renderPdfPage(num) {
    var pdf = state.pdfDoc;
    if (!pdf) return;
    if (state.pdfRendering) { state.pdfPendingPage = num; return; }
    state.pdfRendering = true;
    try {
      var page = await pdf.getPage(num);
      var el = document.getElementById('pdfCanvas');
      if (!el) return;
      var viewport = page.getViewport({ scale: state.pdfZoom });
      var ctx = el.getContext('2d');
      el.width = Math.floor(viewport.width);
      el.height = Math.floor(viewport.height);
      el.style.width = Math.floor(viewport.width) + 'px';
      el.style.height = Math.floor(viewport.height) + 'px';
      await page.render({ canvasContext: ctx, viewport: viewport }).promise;
      state.pdfPage = num;
      var numEl = document.getElementById('pdfPageNum');
      if (numEl) numEl.textContent = String(num);
      var zEl = document.getElementById('pdfZoomLabel');
      if (zEl) zEl.textContent = Math.round(state.pdfZoom * 100) + '%';
      syncOutlineActive(num);
    } catch (e) {
      console.error('PDF render error', e);
      toast('Erreur lors de l’affichage de la page PDF.', 'error');
    } finally {
      state.pdfRendering = false;
      if (state.pdfPendingPage !== null) {
        var p = state.pdfPendingPage;
        state.pdfPendingPage = null;
        renderPdfPage(p);
      }
    }
  }

  function changePdfPage(delta) {
    if (!state.pdfDoc) return;
    var next = state.pdfPage + delta;
    if (next < 1 || next > state.pdfPageCount) return;
    renderPdfPage(next);
  }

  function changePdfZoom(delta) {
    if (!state.pdfDoc) return;
    state.pdfZoom = Math.min(3, Math.max(0.5, Math.round((state.pdfZoom + delta) * 10) / 10));
    renderPdfPage(state.pdfPage);
  }

  async function fitPdfWidth() {
    if (!state.pdfDoc) return;
    try {
      var page = await state.pdfDoc.getPage(state.pdfPage);
      var wrap = document.getElementById('pdfCanvasWrap');
      var available = wrap.clientWidth - 32;
      var viewport = page.getViewport({ scale: 1 });
      state.pdfZoom = Math.max(0.5, Math.min(3, available / viewport.width));
      renderPdfPage(state.pdfPage);
    } catch (e) { /* ignore */ }
  }

  function togglePdfFullscreen() {
    var el = document.getElementById('pdfCanvasWrap');
    if (!el) return;
    if (!document.fullscreenElement) {
      if (el.requestFullscreen) el.requestFullscreen().catch(function () {});
    } else if (document.exitFullscreen) {
      document.exitFullscreen().catch(function () {});
    }
  }

  async function resolveOutlineDest(pdf, dest) {
    try {
      if (!dest) return null;
      var d = dest;
      if (typeof dest === 'string') d = await pdf.getDestination(dest);
      if (Array.isArray(d) && d[0]) {
        var ref = d[0];
        if (typeof ref === 'object' && ref !== null && typeof ref.num === 'number') return (await pdf.getPageIndex(ref)) + 1;
        if (typeof ref === 'number') return ref + 1;
      }
      if (d && typeof d === 'object' && typeof d.num === 'number') return (await pdf.getPageIndex(d)) + 1;
      return null;
    } catch (e) { return null; }
  }

  async function normalizeOutline(pdf, items, depth) {
    var out = [];
    for (var i = 0; i < (items || []).length; i++) {
      var it = items[i];
      var page = await resolveOutlineDest(pdf, it.dest || null);
      var title = String(it.title || '').replace(/\s+/g, ' ').trim();
      if (!title) title = page ? ('Page ' + page) : 'Section';
      out.push({ title: title, page: page, depth: depth, items: await normalizeOutline(pdf, it.items || [], depth + 1) });
    }
    return out;
  }

  function flattenOutline(items, out) {
    for (var i = 0; i < (items || []).length; i++) {
      var it = items[i];
      out.push(it);
      if (it.items && it.items.length) flattenOutline(it.items, out);
    }
    return out;
  }

  async function extractHeadingsOutline(pdf) {
    var maxPages = Math.min(pdf.numPages || 0, 12);
    var lines = [];
    for (var p = 1; p <= maxPages; p++) {
      try {
        var page = await pdf.getPage(p);
        var tc = await page.getTextContent();
        var line = '';
        var maxH = 0;
        var lastY = null;
        var push = function () {
          var t = line.replace(/\s+/g, ' ').trim();
          if (t && t.length >= 3 && t.length <= 160 && /[A-Za-z0-9\u0600-\u06FF]/.test(t)) {
            lines.push({ title: t, page: p, h: maxH });
          }
          line = ''; maxH = 0;
        };
        for (var j = 0; j < (tc.items || []).length; j++) {
          var item = tc.items[j];
          var str = item.str || '';
          if (!str) continue;
          var tr = item.transform || [1, 0, 0, 1, 0, 0];
          var y = Math.round((tr[5] || 0) * 10) / 10;
          var h = Math.abs(tr[3] || tr[0] || 0);
          if (lastY !== null && Math.abs(y - lastY) > 2) push();
          line += str;
          if (h > maxH) maxH = h;
          lastY = y;
        }
        push();
      } catch (e) { /* ignore page */ }
    }
    if (!lines.length) return [];

    var clean = function (t) { return t.replace(/[.\s]+$/, '').trim(); };
    var headingPattern = /^(?:(?:chapitre|section|activit[ée]|exercice|introduction|conclusion|bibliographie|annexe|r[ée]sum[ée])\b[\s:.]|\d+(?:\.\d+)*[.)]?\s+[A-Za-zÀ-ÿ\u0600-\u06FF]|[IVXL]+\.\s+[A-Za-zÀ-ÿ\u0600-\u06FF])/i;
    var numbered = [];
    var plain = [];
    for (var k = 0; k < lines.length; k++) {
      var l = lines[k];
      var t = l.title.trim();
      if (t.length < 3 || t.length > 90 || /[.!?]$/.test(t)) continue;
      if (/^\s*(page|pages?\s+\d+)\b.*\d+\s*(sur|de|of|\/)\s*\d+/i.test(t)) continue;
      var letters = (t.match(/[A-Za-zÀ-ÿ\u0600-\u06FF]/g) || []).length;
      if (letters < 3 || letters / t.length < 0.35) continue;
      if (/[=+\-−*/^≈≤≥]/.test(t) || /\d+\s+\d/.test(t)) continue;
      if (headingPattern.test(t)) {
        var m = t.match(/^(\d+(?:\.\d+)*)\.?\s/);
        var depth = m ? Math.min(m[1].split('.').length - 1, 3) : 0;
        numbered.push({ title: t, page: l.page, h: l.h, depth: depth });
      } else if (t.length <= 70) {
        plain.push(l);
      }
    }
    var source = numbered;
    if (!source.length) {
      var sizes = plain.map(function (x) { return x.h; }).filter(Boolean).sort(function (a, b) { return b - a; });
      var top = sizes[Math.floor(sizes.length * 0.15)] || sizes[0] || 0;
      source = plain.filter(function (x) { return x.h >= top - 0.5; })
                    .map(function (x) { return { title: x.title, page: x.page, h: x.h, depth: 0 }; });
    }
    var picked = [];
    var seen = new Set();
    for (var n = 0; n < source.length; n++) {
      var s = source[n];
      var key = clean(s.title).toLowerCase();
      if (seen.has(key)) continue;
      seen.add(key);
      picked.push({ title: s.title, page: s.page, depth: s.depth || 0, items: [] });
      if (picked.length >= 30) break;
    }
    return picked;
  }

  async function loadPdfOutline(pdf) {
    var outline = [];
    try {
      var raw = await pdf.getOutline();
      if (raw && raw.length) outline = await normalizeOutline(pdf, raw, 0);
    } catch (e) { outline = []; }
    if (!outline.length) {
      try { outline = await extractHeadingsOutline(pdf); } catch (e) { outline = []; }
    }
    renderPdfOutline(outline || []);
  }

  function renderPdfOutline(items) {
    var host = document.getElementById('pdfOutline');
    if (!host) return;
    state.outlineSelected = null;
    var flat = flattenOutline(items || [], []);
    if (!flat.length) {
      host.innerHTML = '<div class="outline-empty">Aucun sommaire détecté dans ce PDF. Astuce : utilisez un DOCX avec des titres (styles) pour générer les axes automatiquement.</div>';
      return;
    }
    host.innerHTML = flat.map(function (it, idx) {
      var depth = Math.min(it.depth || 0, 3);
      var page = it.page ? Number(it.page) : null;
      var pageAttr = page ? ' data-page="' + page + '"' : '';
      var disabled = page ? '' : ' disabled';
      var safeTitle = esc(it.title || ('Section ' + (idx + 1)));
      return '<button type="button" class="outline-item depth-' + depth + '"' + pageAttr + disabled + ' title="' + safeTitle + '">' +
        '<span class="outline-dot" aria-hidden="true"></span><span class="outline-text">' + safeTitle + '</span>' +
        '<span class="outline-page">' + (page ? ('p. ' + page) : '') + '</span></button>';
    }).join('');
    Array.prototype.forEach.call(host.querySelectorAll('.outline-item[data-page]'), function (btn) {
      btn.addEventListener('click', function () {
        var p = parseInt(btn.getAttribute('data-page'), 10);
        if (p && state.pdfDoc) {
          state.outlineSelected = btn;
          renderPdfPage(p);
          var wrap = document.getElementById('pdfCanvasWrap');
          if (wrap) wrap.scrollIntoView({ block: 'start', behavior: 'smooth' });
        }
      });
    });
    syncOutlineActive(state.pdfPage || 1);
  }

  function syncOutlineActive(pageNum) {
    var host = document.getElementById('pdfOutline');
    if (!host) return;
    var items = Array.prototype.slice.call(host.querySelectorAll('.outline-item[data-page]'));
    var active = null;
    var selected = state.outlineSelected;
    if (selected && items.indexOf(selected) !== -1 &&
        parseInt(selected.getAttribute('data-page'), 10) === pageNum) active = selected;
    if (!active) {
      for (var i = 0; i < items.length; i++) {
        var p = parseInt(items[i].getAttribute('data-page'), 10);
        if (p && p <= pageNum) active = items[i];
      }
    }
    items.forEach(function (el) { el.classList.toggle('active', el === active); });
  }

  function bindPdfControls() {
    var bind = function (id, fn) {
      var el = document.getElementById(id);
      if (el) el.addEventListener('click', fn);
    };
    bind('pdfPrev', function () { changePdfPage(-1); });
    bind('pdfNext', function () { changePdfPage(1); });
    bind('pdfZoomOut', function () { changePdfZoom(-0.2); });
    bind('pdfZoomIn', function () { changePdfZoom(0.2); });
    bind('pdfFit', fitPdfWidth);
    bind('pdfFull', togglePdfFullscreen);
  }

  /* ---------------- Admin ---------------- */
  function bindAdmin() {
    var logoutBtn = document.getElementById('adminLogoutBtn');
    if (logoutBtn) logoutBtn.addEventListener('click', async function(){
      try { await api('/api/admin/logout', {method:'POST'}); } catch(e) {}
      toast('D?connect?.');
      route();
    });
    var form = document.getElementById('docxUploadForm');
    if (form) {
      form.addEventListener('submit', async function (e) {
        e.preventDefault();
        var input = document.getElementById('docxFile');
        if (!input || !input.files || !input.files[0]) { toast('Choisissez un fichier .docx.', 'error'); return; }
        var file = input.files[0];
        var btn = document.getElementById('docxSubmit');
        if (btn) { btn.disabled = true; btn.textContent = 'Publication…'; }
        try {
          var fd = new FormData();
          fd.append('file', file);
          fd.append('subject', document.getElementById('docxSubject').value || '');
          fd.append('category', document.getElementById('docxCategory').value || 'cours');
          fd.append('chapter', document.getElementById('docxChapter').value || '');
          fd.append('level', document.getElementById('docxLevel').value || 'tronc-commun');
          await api('/api/admin/docx/upload', { method: 'POST', body: fd });
          toast('DOCX envoyé : la conversion va démarrer automatiquement.');
          await route();
        } catch (err) {
          toast(err.message || 'Échec de l’envoi.', 'error');
          if (btn) { btn.disabled = false; btn.textContent = 'Publier le DOCX'; }
        }
      });
    }
    Array.prototype.forEach.call(document.querySelectorAll('[data-retry]'), function (btn) {
      btn.addEventListener('click', async function () {
        try {
          await api('/api/admin/docx/retry', {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({ id: btn.getAttribute('data-retry') })
          });
          toast('Nouvelle tentative lancée.');
          await route();
        } catch (err) { toast(err.message || 'Échec.', 'error'); }
      });
    });
    var active = Array.prototype.some.call(document.querySelectorAll('.status'), function (el) {
      return /^(queued|running)$/.test(el.textContent.trim());
    });
    if (active) {
      var poll = setInterval(async function () {
        if (!document.getElementById('docxUploadForm')) { clearInterval(poll); return; }
        try {
          clearInterval(poll);
          await route();
        } catch (e) { clearInterval(poll); }
      }, 5000);
    }
  }

  function bindResources(opts) {
    var input = document.getElementById('searchInput');
    var levelSel = document.getElementById('levelFilter');
    var subjectSel = document.getElementById('subjectFilter');
    var catSel = document.getElementById('catFilter');
    var apply = function () {
      var q = input ? input.value.trim() : '';
      var l = levelSel ? levelSel.value : '';
      var s = subjectSel ? subjectSel.value : '';
      var c = catSel ? catSel.value : '';
      var params = new URLSearchParams();
      if (q) params.set('q', q);
      if (l) params.set('level', l);
      if (s) params.set('subject', s);
      if (c) params.set('category', c);
      location.hash = '#/ressources' + (params.toString() ? '?' + params.toString() : '');
    };
    var timer = null;
    if (input) input.addEventListener('input', function () { clearTimeout(timer); timer = setTimeout(apply, 350); });
    if (levelSel) levelSel.addEventListener('change', apply);
    if (subjectSel) subjectSel.addEventListener('change', apply);
    if (catSel) catSel.addEventListener('change', apply);
  }

  /* ---------------- Router ---------------- */
  function parseHash() {
    var raw = (location.hash || '#/').replace(/^#\/?/, '');
    var qIndex = raw.indexOf('?');
    var query = qIndex >= 0 ? raw.slice(qIndex + 1) : '';
    var path = qIndex >= 0 ? raw.slice(0, qIndex) : raw;
    var parts = path.split('/').filter(Boolean).map(decodeURIComponent);
    return { parts: parts, query: new URLSearchParams(query) };
  }

  async function route() {
    stopPdfTask();
    syncActiveNav();
    var r = parseHash();
    var parts = r.parts;
    app.innerHTML = '<div class="loading-state"><div class="spinner"></div><p>Chargement de la bibliothèque…</p></div>';
    try {
      if (!parts.length) {
        var home = await api('/api/home');
        app.innerHTML = renderHome(home);
      } else if (parts[0] === 'niveau' && parts[1]) {
        if (parts[2]) {
          var catData = await api('/api/category/' + encodeURIComponent(parts[1]) + '/' + encodeURIComponent(parts[2]));
          app.innerHTML = renderCategory(parts[1], parts[2], catData);
        } else {
          var levelData = await api('/api/level/' + encodeURIComponent(parts[1]));
          app.innerHTML = renderLevel(parts[1], levelData);
        }
      } else if (parts[0] === 'matieres') {
        var allSubjects = await api('/api/home');
        app.innerHTML = renderSubjectsPage(allSubjects);
      } else if (parts[0] === 'matiere' && parts[1] && parts[2]) {
        var matiereData = await api('/api/matiere/' + encodeURIComponent(parts[1]) + '/' +
          encodeURIComponent(parts[2]) + (parts[3] ? '/' + encodeURIComponent(parts[3]) : ''));
        app.innerHTML = renderSubject(parts[1], parts[2], matiereData, parts[3] || '');
      } else if (parts[0] === 'ressources') {
        var params = new URLSearchParams();
        ['q', 'level', 'subject', 'category'].forEach(function (k) { if (r.query.get(k)) params.set(k, r.query.get(k)); });
        var resData = await api('/api/documents' + (params.toString() ? '?' + params.toString() : ''));
        app.innerHTML = renderResources(Object.assign({
          query: r.query.get('q') || '', level: r.query.get('level') || '',
          subject: r.query.get('subject') || '', category: r.query.get('category') || ''
        }, resData));
        bindResources();
      } else if ((parts[0] === 'doc' || parts[0] === 'pdf') && parts[1]) {
        var docData = await api('/api/doc/' + encodeURIComponent(parts[1]));
        app.innerHTML = renderPdfViewer(docData.item);
        bindPdfControls();
        if (window.pdfjsLib) {
          window.pdfjsLib.GlobalWorkerOptions.workerSrc = '/static/vendor/pdfjs/pdf.worker.min.js';
          loadPdf(parts[1]);
        }
      } else if (parts[0] === 'admin') {
        var adminData = null;
        try {
          adminData = await api('/api/admin/state');
        } catch (e) {
          if (String(e.message || '').toLowerCase().indexOf('connect') >= 0 || String(e.message || '').indexOf('401') >= 0 || String(e.message || '').toLowerCase().indexOf('auth') >= 0) {
            app.innerHTML = renderAdminLogin();
            bindAdminLogin();
            goTop();
            return;
          }
          throw e;
        }
        app.innerHTML = renderAdmin(adminData);
        bindAdmin();
      } else {
        app.innerHTML = '<div class="container"><div class="empty">Page introuvable. <a href="#/">Retour à l’accueil</a></div></div>';
      }
      goTop();
    } catch (err) {
      app.innerHTML = '<div class="container"><div class="empty">Impossible de charger cette page : ' + esc(err.message) + '.</div></div>';
      toast(err.message || 'Erreur de chargement.', 'error');
    }
  }

  async function init() {
    try {
      state.config = await api('/api/config');
      if (state.config.levels && state.config.levels.length) LEVELS = state.config.levels;
      if (state.config.categories && state.config.categories.length) CATEGORIES = state.config.categories;
      if (state.config.subjects && state.config.subjects.length) SUBJECTS = state.config.subjects;
    } catch (e) { /* use defaults */ }
    var header = document.getElementById('siteHeader');
    var headerScrolled = null;
    var headerTicking = false;
    var updateHeader = function () {
      var on = window.scrollY > 8;
      if (on !== headerScrolled) {
        headerScrolled = on;
        if (header) header.classList.toggle('scrolled', on);
      }
      headerTicking = false;
    };
    window.addEventListener('scroll', function () {
      if (headerTicking) return;
      headerTicking = true;
      window.requestAnimationFrame(updateHeader);
    }, { passive: true });
    updateHeader();
    var toggle = document.getElementById('menuToggle');
    if (toggle) toggle.addEventListener('click', function () {
      var nav = document.getElementById('primaryNav');
      if (nav) nav.classList.toggle('open');
    });
    window.addEventListener('hashchange', route);
    await route();
  }

  if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', init);
  else init();
})();
