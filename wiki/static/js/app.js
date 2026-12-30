// FORGE Wiki — static front end for the typed JSON API.
// No framework, no CDN, and no innerHTML: every server string is rendered
// through DOM text nodes after Markdown parsing.

(function () {
  'use strict';

  var DEFAULT_SERVER = 'http://127.0.0.1:3000';
  var serverUrl = resolveServer();
  var viewToken = 0;

  var view = document.getElementById('view');
  var statusEl = document.getElementById('status');
  var pageNav = document.getElementById('page-nav');

  function resolveServer() {
    var raw = new URLSearchParams(window.location.search).get('server');
    if (!raw) return DEFAULT_SERVER;
    try {
      var url = new URL(raw);
      if (url.protocol !== 'http:' && url.protocol !== 'https:') return DEFAULT_SERVER;
      return url.href.replace(/\/+$/, '');
    } catch (err) {
      return DEFAULT_SERVER;
    }
  }

  function setStatus(message, isError) {
    statusEl.textContent = message || '';
    statusEl.className = isError ? 'status error' : 'status';
  }

  var ForgeMarkdown = window.ForgeMarkdown;
  var el = ForgeMarkdown.el;

  // Wiki links (`/docs?slug=...`) rewrite to the hash route; all other links
  // follow the shared renderer's http/https/hash rules.
  function normalizeHref(raw) {
    var href = String(raw || '').trim();
    if (href.indexOf('/docs?slug=') === 0) {
      var slug = href.slice('/docs?slug='.length);
      try {
        slug = decodeURIComponent(slug);
      } catch (err) {
        // Keep the literal slug when the query is not valid percent-encoding.
      }
      return '#/page/' + encodeURIComponent(slug);
    }
    return ForgeMarkdown.normalizeHref(href);
  }

  function renderMarkdown(text, container) {
    ForgeMarkdown.renderMarkdown(text, container, normalizeHref);
  }


  // ── API helpers ───────────────────────────────────────────────

  function api(path) {
    return fetch(serverUrl + path, { headers: { Accept: 'application/json' } })
      .then(function (response) {
        return response.json().catch(function () { return null; }).then(function (data) {
          return { ok: response.ok, status: response.status, data: data };
        });
      });
  }

  function errorMessage(result) {
    if (result.data && result.data.status) return String(result.data.status);
    return 'HTTP ' + result.status;
  }

  function confidenceBadge(confidence) {
    var value = String(confidence || 'unknown').toLowerCase();
    if (value !== 'sure' && value !== 'unsure') value = 'unknown';
    var badge = el('span', 'badge badge-' + value, value);
    var titles = {
      sure: 'High confidence: the answer passed the sure threshold.',
      unsure: 'Medium confidence: review before relying on this answer.',
      unknown: 'Low confidence: verify against the documentation.'
    };
    badge.title = titles[value];
    return badge;
  }

  function showError(message, token) {
    if (token !== viewToken) return;
    setStatus(message, true);
    view.replaceChildren(el('div', 'notice error', message));
  }

  function appendMarkdown(parent, text, className) {
    var wrapper = el('div', className || 'prose');
    renderMarkdown(text, wrapper);
    parent.appendChild(wrapper);
    return wrapper;
  }

  // ── Sidebar ───────────────────────────────────────────────────

  function markActivePage(slug) {
    pageNav.querySelectorAll('a[data-slug]').forEach(function (a) {
      if (a.getAttribute('data-slug') === slug) {
        a.setAttribute('aria-current', 'page');
      } else {
        a.removeAttribute('aria-current');
      }
    });
  }

  function loadPageNav() {
    api('/pages').then(function (result) {
      pageNav.replaceChildren();
      if (!result.ok || !result.data || !Array.isArray(result.data.pages)) {
        pageNav.appendChild(el('p', 'muted', 'Could not load pages.'));
        return;
      }
      if (result.data.pages.length === 0) {
        pageNav.appendChild(el('p', 'muted', 'No pages yet.'));
        return;
      }
      result.data.pages.forEach(function (page) {
        var a = el('a', null, page.title || page.slug);
        a.href = '#/page/' + encodeURIComponent(page.slug);
        a.setAttribute('data-slug', page.slug);
        pageNav.appendChild(a);
      });
      markActivePage(currentSlugFromHash());
    }).catch(function () {
      pageNav.replaceChildren(el('p', 'muted', 'Could not reach ' + serverUrl + '.'));
    });
  }

  // ── Routes ────────────────────────────────────────────────────

  function currentSlugFromHash() {
    var match = /^#\/page\/(.+)$/.exec(window.location.hash || '');
    if (!match) return null;
    try {
      return decodeURIComponent(match[1]);
    } catch (err) {
      return match[1];
    }
  }

  function parseRoute() {
    var hash = window.location.hash || '';
    if (!hash || hash === '#' || hash === '#/') {
      return { name: 'page', slug: 'home' };
    }
    var pageMatch = /^#\/page\/(.*)$/.exec(hash);
    if (pageMatch) {
      var slug = pageMatch[1];
      try {
        slug = decodeURIComponent(slug);
      } catch (err) {
        // Keep raw slug when decoding fails.
      }
      return { name: 'page', slug: slug };
    }
    if (hash.indexOf('#/search') === 0) {
      var searchParams = new URLSearchParams(hash.split('?')[1] || '');
      return { name: 'search', q: searchParams.get('q') || '' };
    }
    if (hash.indexOf('#/ask') === 0) {
      var askParams = new URLSearchParams(hash.split('?')[1] || '');
      return { name: 'ask', question: askParams.get('question') || '' };
    }
    return { name: 'notfound' };
  }

  function navigate(hash) {
    if (window.location.hash === hash) {
      renderRoute();
    } else {
      window.location.hash = hash;
    }
  }

  function renderPageFormView(route, token) {
    view.replaceChildren();
    var form = el('form');
    form.noValidate = true;
    var label = el('label', null, route.name === 'search' ? 'Search the wiki' : 'Ask a question');
    label.htmlFor = route.name === 'search' ? 'search-input' : 'ask-input';
    form.appendChild(label);

    var input;
    if (route.name === 'search') {
      input = el('input');
      input.type = 'search';
      input.id = 'search-input';
      input.name = 'q';
      input.placeholder = 'e.g. task, pool, confidence';
      input.value = route.q || '';
      form.appendChild(input);
    } else {
      input = el('textarea');
      input.id = 'ask-input';
      input.name = 'question';
      input.rows = 3;
      input.placeholder = 'e.g. What is a task?';
      input.value = route.question || '';
      form.appendChild(input);
    }

    var button = el('button', null, route.name === 'search' ? 'Search' : 'Ask');
    button.type = 'submit';
    form.appendChild(button);

    var resultArea = el('div');
    resultArea.id = route.name === 'search' ? 'search-result' : 'ask-result';
    resultArea.setAttribute('aria-live', 'polite');

    form.addEventListener('submit', function (event) {
      event.preventDefault();
      var value = input.value.trim();
      if (!value) {
        resultArea.replaceChildren(el('div', 'notice', route.name === 'search'
          ? 'Enter a search query.'
          : 'Enter a question.'));
        input.focus();
        return;
      }
      var hash = route.name === 'search'
        ? '#/search?q=' + encodeURIComponent(value)
        : '#/ask?question=' + encodeURIComponent(value);
      navigate(hash);
    });

    view.appendChild(el('h1', 'page-title', route.name === 'search' ? 'Search' : 'Ask the wiki'));
    view.appendChild(form);
    view.appendChild(resultArea);

    if (route.name === 'search' && !route.q) {
      setStatus('Type a query to search the documentation.', false);
      input.focus();
      return;
    }
    if (route.name === 'ask' && !route.question) {
      setStatus('Type a question to ask the documentation.', false);
      input.focus();
      return;
    }

    setStatus(route.name === 'search' ? 'Searching…' : 'Thinking…', false);
    button.disabled = true;

    var path = route.name === 'search'
      ? '/search?q=' + encodeURIComponent(route.q)
      : '/ask?question=' + encodeURIComponent(route.question);

    api(path).then(function (result) {
      if (token !== viewToken) return;
      button.disabled = false;
      setStatus('', false);
      if (!result.data) {
        resultArea.replaceChildren(el('div', 'notice error', errorMessage(result)));
        return;
      }
      if (!result.ok) {
        resultArea.replaceChildren(el('div', 'notice error',
          'Request failed (' + errorMessage(result) + ').'));
        return;
      }

      if (route.name === 'search') {
        var card = el('section', 'result');
        card.setAttribute('aria-label', 'Search results');
        var head = el('div', 'result-head');
        head.appendChild(el('h2', null, 'Results for “' + result.data.query + '”'));
        head.appendChild(confidenceBadge(result.data.confidence));
        card.appendChild(head);
        appendMarkdown(card, result.data.results);
        if (result.data.status === 'no_results') {
          card.appendChild(el('p', 'muted', 'No confident results matched this query.'));
        }
        resultArea.replaceChildren(card);
      } else {
        var answerCard = el('section', 'answer');
        answerCard.setAttribute('aria-label', 'Answer');
        var answerHead = el('div', 'answer-head');
        answerHead.appendChild(el('h2', null, 'Answer'));
        answerHead.appendChild(confidenceBadge(result.data.confidence));
        answerCard.appendChild(answerHead);
        appendMarkdown(answerCard, result.data.answer);
        var sources = result.data.sources || [];
        if (sources.length > 0) {
          var sourcesBox = el('div', 'sources');
          sourcesBox.appendChild(el('h3', null, 'Sources'));
          var list = el('ul');
          sources.forEach(function (slug) {
            var li = el('li');
            var a = el('a', null, slug);
            a.href = '#/page/' + encodeURIComponent(slug);
            li.appendChild(a);
            list.appendChild(li);
          });
          sourcesBox.appendChild(list);
          answerCard.appendChild(sourcesBox);
        } else {
          answerCard.appendChild(el('p', 'muted', result.data.confidence === 'unsure'
            ? 'This unsure answer names no source page.'
            : 'This answer names no source page.'));
        }
        resultArea.replaceChildren(answerCard);
      }
    }).catch(function () {
      if (token !== viewToken) return;
      button.disabled = false;
      setStatus('', false);
      resultArea.replaceChildren(el('div', 'notice error',
        'Could not reach the FORGE server at ' + serverUrl + '.'));
    });
  }

  function renderPageView(route, token) {
    view.replaceChildren();
    if (!route.slug) {
      navigate('#/page/home');
      return;
    }
    markActivePage(route.slug);
    setStatus('Loading page…', false);
    api('/page?slug=' + encodeURIComponent(route.slug)).then(function (result) {
      if (token !== viewToken) return;
      setStatus('', false);
      if (!result.data) {
        showError('Request failed (' + errorMessage(result) + ').', token);
        return;
      }
      if (result.data.status === 'not_found') {
        view.replaceChildren();
        view.appendChild(el('h1', 'page-title', 'Page not found'));
        view.appendChild(el('p', null, 'No wiki page named “' + route.slug + '”.'));
        var home = el('a', null, 'Go to the home page');
        home.href = '#/page/home';
        view.appendChild(home);
        return;
      }
      if (!result.ok) {
        showError('Could not load page (' + errorMessage(result) + ').', token);
        return;
      }
      var content = String(result.data.content || '');
      var lines = content.split(/\r?\n/);
      if (/^#\s+/.test(lines[0] || '')) lines.shift();
      view.replaceChildren(el('h1', 'page-title', result.data.title || route.slug));
      appendMarkdown(view, lines.join('\n'), 'prose');
    }).catch(function () {
      if (token !== viewToken) return;
      setStatus('', false);
      view.replaceChildren(el('div', 'notice error',
        'Could not reach the FORGE server at ' + serverUrl + '.'));
    });
  }

  function renderRoute() {
    var token = ++viewToken;
    var route = parseRoute();
    if (route.name === 'page') {
      renderPageView(route, token);
    } else if (route.name === 'search' || route.name === 'ask') {
      renderPageFormView(route, token);
    } else {
      view.replaceChildren(el('h1', 'page-title', 'Not found'));
      view.appendChild(el('p', null, 'Unknown route.'));
      var link = el('a', null, 'Back to the wiki');
      link.href = '#/page/home';
      view.appendChild(link);
      setStatus('', false);
    }
  }

  window.addEventListener('hashchange', renderRoute);
  loadPageNav();
  renderRoute();
})();
