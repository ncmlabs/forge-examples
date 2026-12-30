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

  function el(tag, className, text) {
    var node = document.createElement(tag);
    if (className) node.className = className;
    if (text !== undefined) node.textContent = text;
    return node;
  }

  // ── Safe Markdown renderer ────────────────────────────────────

  function normalizeHref(raw) {
    var href = String(raw || '').trim();
    if (!href) return null;
    if (href.indexOf('/docs?slug=') === 0) {
      var slug = href.slice('/docs?slug='.length);
      try {
        slug = decodeURIComponent(slug);
      } catch (err) {
        // Keep the literal slug when the query is not valid percent-encoding.
      }
      return '#/page/' + encodeURIComponent(slug);
    }
    if (href.indexOf('#/') === 0) return href;
    try {
      var url = new URL(href, window.location.href);
      if (url.protocol === 'http:' || url.protocol === 'https:') return url.href;
    } catch (err) {
      // Disallowed or malformed URL: render as text below.
    }
    return null;
  }

  function appendInline(text, parent) {
    var i = 0;
    var buffer = '';

    function flush() {
      if (buffer) {
        parent.appendChild(document.createTextNode(buffer));
        buffer = '';
      }
    }

    while (i < text.length) {
      var ch = text.charAt(i);

      if (ch === '`') {
        var endCode = text.indexOf('`', i + 1);
        if (endCode > i + 1) {
          flush();
          parent.appendChild(el('code', null, text.slice(i + 1, endCode)));
          i = endCode + 1;
          continue;
        }
      }

      if (ch === '[') {
        var linkMatch = /^\[([^\]]+)\]\(([^)\s]+)\)/.exec(text.slice(i));
        if (linkMatch) {
          flush();
          var label = linkMatch[1];
          var rawHref = linkMatch[2];
          var href = normalizeHref(rawHref);
          if (href) {
            var a = el('a');
            a.href = href;
            if (!href.startsWith('#')) {
              a.target = '_blank';
              a.rel = 'noopener noreferrer';
            }
            appendInline(label, a);
            parent.appendChild(a);
          } else {
            appendInline(label, parent);
            parent.appendChild(document.createTextNode(' (' + rawHref + ')'));
          }
          i += linkMatch[0].length;
          continue;
        }
      }

      if (text.slice(i, i + 2) === '**') {
        var endBold = text.indexOf('**', i + 2);
        if (endBold > i + 2) {
          flush();
          var strong = el('strong');
          appendInline(text.slice(i + 2, endBold), strong);
          parent.appendChild(strong);
          i = endBold + 2;
          continue;
        }
      }

      if (ch === '*') {
        var endItalic = text.indexOf('*', i + 1);
        if (endItalic > i + 1 && text.charAt(i + 1) !== '*') {
          flush();
          var em = el('em');
          appendInline(text.slice(i + 1, endItalic), em);
          parent.appendChild(em);
          i = endItalic + 1;
          continue;
        }
      }

      buffer += ch;
      i += 1;
    }
    flush();
  }

  function splitTableRow(line) {
    var trimmed = line.trim();
    if (trimmed.charAt(0) === '|') trimmed = trimmed.slice(1);
    if (trimmed.charAt(trimmed.length - 1) === '|') trimmed = trimmed.slice(0, -1);
    return trimmed.split('|').map(function (cell) { return cell.trim(); });
  }

  function isTableSeparator(line) {
    return /^\s*\|?\s*:?-{3,}:?\s*(\|\s*:?-{3,}:?\s*)*\|?\s*$/.test(line);
  }

  function isBlockStart(line) {
    return /^\s*(?:#{1,6}\s|>|```|[-*+]\s|\d+\.\s|---+\s*$)/.test(line);
  }

  function renderBlocks(lines, parent) {
    var i = 0;
    while (i < lines.length) {
      var line = lines[i];

      if (/^\s*$/.test(line)) {
        i += 1;
        continue;
      }

      var fence = /^\s*```([\w-]*)\s*$/.exec(line);
      if (fence) {
        var codeLines = [];
        var lang = fence[1];
        i += 1;
        while (i < lines.length && !/^\s*```\s*$/.test(lines[i])) {
          codeLines.push(lines[i]);
          i += 1;
        }
        if (i < lines.length) i += 1;
        var pre = el('pre');
        var code = el('code', lang ? 'language-' + lang : null, codeLines.join('\n'));
        pre.appendChild(code);
        var copyButton = el('button', 'copy-button', 'Copy');
        copyButton.type = 'button';
        copyButton.setAttribute('aria-label', 'Copy code block');
        copyButton.addEventListener('click', function () {
          if (!navigator.clipboard) {
            copyButton.textContent = 'Unavailable';
            return;
          }
          navigator.clipboard.writeText(code.textContent).then(function () {
            copyButton.textContent = 'Copied';
            window.setTimeout(function () { copyButton.textContent = 'Copy'; }, 1500);
          }).catch(function () {
            copyButton.textContent = 'Copy failed';
          });
        });
        pre.appendChild(copyButton);
        parent.appendChild(pre);
        continue;
      }

      var heading = /^(#{1,6})\s+(.*)$/.exec(line);
      if (heading) {
        var level = Math.min(heading[1].length, 4);
        var h = el('h' + level);
        appendInline(heading[2].replace(/\s+#+\s*$/, ''), h);
        parent.appendChild(h);
        i += 1;
        continue;
      }

      if (/^\s*(---|\*\*\*|___)\s*$/.test(line)) {
        parent.appendChild(el('hr'));
        i += 1;
        continue;
      }

      if (line.trim().charAt(0) === '|' && i + 1 < lines.length && isTableSeparator(lines[i + 1])) {
        var headers = splitTableRow(line);
        i += 2;
        var table = el('table');
        var thead = el('thead');
        var headRow = el('tr');
        headers.forEach(function (cell) {
          var th = el('th');
          th.scope = 'col';
          appendInline(cell, th);
          headRow.appendChild(th);
        });
        thead.appendChild(headRow);
        table.appendChild(thead);
        var tbody = el('tbody');
        while (i < lines.length && lines[i].trim().charAt(0) === '|') {
          var cells = splitTableRow(lines[i]);
          var row = el('tr');
          for (var c = 0; c < headers.length; c += 1) {
            var td = el('td');
            appendInline(cells[c] || '', td);
            row.appendChild(td);
          }
          tbody.appendChild(row);
          i += 1;
        }
        table.appendChild(tbody);
        parent.appendChild(table);
        continue;
      }

      if (/^\s*>/.test(line)) {
        var quoteLines = [];
        while (i < lines.length && /^\s*>/.test(lines[i])) {
          quoteLines.push(lines[i].replace(/^\s*>\s?/, ''));
          i += 1;
        }
        var quote = el('blockquote');
        renderBlocks(quoteLines, quote);
        parent.appendChild(quote);
        continue;
      }

      if (/^\s*[-*+]\s+/.test(line)) {
        var list = el('ul');
        while (i < lines.length && /^\s*[-*+]\s+/.test(lines[i])) {
          var li = el('li');
          appendInline(lines[i].replace(/^\s*[-*+]\s+/, ''), li);
          list.appendChild(li);
          i += 1;
        }
        parent.appendChild(list);
        continue;
      }

      if (/^\s*\d+\.\s+/.test(line)) {
        var ordered = el('ol');
        while (i < lines.length && /^\s*\d+\.\s+/.test(lines[i])) {
          var oli = el('li');
          appendInline(lines[i].replace(/^\s*\d+\.\s+/, ''), oli);
          ordered.appendChild(oli);
          i += 1;
        }
        parent.appendChild(ordered);
        continue;
      }

      var paragraphLines = [line];
      i += 1;
      while (i < lines.length && !/^\s*$/.test(lines[i]) && !isBlockStart(lines[i])) {
        paragraphLines.push(lines[i]);
        i += 1;
      }
      var p = el('p');
      appendInline(paragraphLines.join(' '), p);
      parent.appendChild(p);
    }
  }

  function renderMarkdown(text, container) {
    renderBlocks(String(text || '').split(/\r?\n/), container);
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
