// FORGE Sensei — static front end for the typed JSON API.
// No framework, no CDN, and no innerHTML: strings become DOM text nodes and
// answers/reviews render through the shared Markdown renderer.

(function () {
  'use strict';

  var DEFAULT_SERVER = 'http://127.0.0.1:3000';
  var server = resolveServer();
  var ForgeMarkdown = window.ForgeMarkdown;
  var el = ForgeMarkdown.el;

  var connectionEl = document.getElementById('connection');
  var statusTextEl = document.getElementById('status-text');
  var askResultEl = document.getElementById('ask-result');
  var reviewResultEl = document.getElementById('review-result');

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

  function setConnection(message, isError) {
    connectionEl.textContent = message || '';
    connectionEl.className = isError ? 'status error' : 'status';
  }

  function confidenceBadge(tier) {
    var value = String(tier || 'unknown').toLowerCase();
    if (value !== 'sure' && value !== 'unsure') value = 'unknown';
    var badge = el('span', 'badge badge-' + value, value);
    var titles = {
      sure: 'High confidence: the model answered directly.',
      unsure: 'Medium confidence: the answer is uncertain and should be verified.',
      unknown: 'Low confidence: no reliable answer could be produced.'
    };
    badge.title = titles[value];
    return badge;
  }

  function appendMarkdown(parent, text, className) {
    var wrapper = el('div', className || 'prose');
    ForgeMarkdown.renderMarkdown(String(text || ''), wrapper);
    parent.appendChild(wrapper);
    return wrapper;
  }

  function requestJson(path, options) {
    var opts = options || {};
    opts.headers = opts.headers || {};
    opts.headers.Accept = 'application/json';
    return fetch(server + path, opts).then(function (response) {
      return response.json().catch(function () { return null; }).then(function (data) {
        return { ok: response.ok, status: response.status, data: data };
      });
    });
  }

  function errorText(result, field) {
    if (result.data && result.data[field]) return String(result.data[field]);
    return 'HTTP ' + result.status;
  }

  function showResult(container, heading, body, tier, extra) {
    container.replaceChildren();
    var card = el('section', 'result');
    var head = el('div', 'result-head');
    head.appendChild(el('h3', null, heading));
    if (tier !== undefined) head.appendChild(confidenceBadge(tier));
    card.appendChild(head);
    appendMarkdown(card, body);
    if (extra) card.appendChild(el('p', 'hint', extra));
    if (tier === 'unsure') {
      card.appendChild(el('p', 'hint', 'The model was not confident; verify before relying on this.'));
    }
    if (tier === 'unknown') {
      card.appendChild(el('p', 'hint', 'No confident answer was produced.'));
    }
    container.appendChild(card);
  }

  function showFailure(container, message) {
    container.replaceChildren(el('div', 'notice error', message));
  }

  function loadStatus() {
    setConnection('Connecting to ' + server + '…', false);
    return requestJson('/api/status').then(function (result) {
      if (!result.ok || !result.data || !result.data.status) {
        statusTextEl.textContent = 'Status unavailable.';
        setConnection('Status failed at ' + server + ' (' + errorText(result, 'status') + ')', true);
        return;
      }
      statusTextEl.textContent = result.data.status;
      setConnection('Connected to ' + server, false);
    }).catch(function () {
      statusTextEl.textContent = 'API unavailable.';
      setConnection('Could not reach ' + server + '. Start the FORGE server and reload.', true);
    });
  }

  function showUnreachable(container) {
    showFailure(container, 'Could not reach the FORGE server at ' + server + '.');
    setConnection('Could not reach ' + server + '.', true);
  }

  document.getElementById('ask-form').addEventListener('submit', function (event) {
    event.preventDefault();
    var input = document.getElementById('ask-input');
    var button = event.target.querySelector('button[type="submit"]');
    var question = input.value.trim();
    if (!question) {
      showFailure(askResultEl, 'Enter a question.');
      input.focus();
      return;
    }
    button.disabled = true;
    askResultEl.replaceChildren(el('p', 'muted', 'Thinking…'));
    requestJson('/api/ask', {
      method: 'POST',
      headers: { 'Content-Type': 'application/x-www-form-urlencoded' },
      body: new URLSearchParams({ question: question }).toString()
    }).then(function (result) {
      button.disabled = false;
      if (!result.data || !result.ok) {
        showFailure(askResultEl, 'Request failed (' + errorText(result, 'answer') + ').');
        return;
      }
      var data = result.data;
      var sources = Number(data.sources_used || 0);
      var extra = 'Sources used: ' + sources;
      if (data.confidence_tier === 'unsure') {
        extra += '. The answer is uncertain; verify against the FORGE reference.';
      }
      showResult(askResultEl, 'Answer', data.answer, data.confidence_tier, extra);
      setConnection('Connected to ' + server, false);
    }).catch(function () {
      button.disabled = false;
      showUnreachable(askResultEl);
    });
  });

  document.getElementById('review-form').addEventListener('submit', function (event) {
    event.preventDefault();
    var input = document.getElementById('review-input');
    var button = event.target.querySelector('button[type="submit"]');
    var code = input.value;
    if (!code.trim()) {
      showFailure(reviewResultEl, 'Enter FORGE code to review.');
      input.focus();
      return;
    }
    button.disabled = true;
    reviewResultEl.replaceChildren(el('p', 'muted', 'Reviewing…'));
    requestJson('/api/review', {
      method: 'POST',
      headers: { 'Content-Type': 'application/x-www-form-urlencoded' },
      body: new URLSearchParams({ code: code }).toString()
    }).then(function (result) {
      button.disabled = false;
      if (!result.data || !result.ok) {
        showFailure(reviewResultEl, 'Request failed (' + errorText(result, 'result') + ').');
        return;
      }
      showResult(reviewResultEl, 'Review', result.data.result);
      setConnection('Connected to ' + server, false);
    }).catch(function () {
      button.disabled = false;
      showUnreachable(reviewResultEl);
    });
  });

  document.getElementById('refresh-button').addEventListener('click', loadStatus);
  loadStatus();
})();
