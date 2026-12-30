/* FORGE Sentinel — overview and insights front end (textContent only). */
(function () {
  'use strict';

  var params = new URLSearchParams(window.location.search);
  var server = (params.get('server') || 'http://127.0.0.1:3001').replace(/\/+$/, '');
  var observerBase = params.get('observer') || '../../observer/static/';
  var observerPrefix = observerBase + (observerBase.indexOf('?') === -1 ? '?' : '&');
  var metrics = [
    ['commits_this_week', 'metric-velocity'],
    ['unmerged_branches', 'metric-branches'],
    ['codebase_size', 'metric-size']
  ];
  var healthLabels = ['healthy', 'degraded', 'critical'];

  function el(id) {
    return document.getElementById(id);
  }

  function setStatus(message, isError) {
    var status = el('api-status');
    status.textContent = message;
    status.classList.toggle('error', Boolean(isError));
  }

  function setConfidence(id, confidence) {
    el(id).textContent = confidence ? 'confidence: ' + confidence : '';
  }

  ['tree', 'topology', 'costs'].forEach(function (view) {
    el('link-' + view).href = observerPrefix + 'server=' + encodeURIComponent(server) + '#' + view;
  });

  function showHealth(health) {
    var label = health && health.label ? health.label : 'unknown';
    var badge = el('health-label');
    badge.textContent = label;
    badge.className = 'badge health-' + (healthLabels.indexOf(label) >= 0 ? label : 'unknown');
    setConfidence('health-confidence', health && health.confidence ? health.confidence : 'unknown');
  }

  function showMetric(metric, valueId) {
    var valueEl = el(valueId);
    var stateEl = el(valueId + '-state');
    if (metric && metric.available) {
      valueEl.textContent = metric.value;
      valueEl.classList.remove('unavailable');
      stateEl.textContent = '';
      return;
    }
    valueEl.textContent = 'unavailable';
    valueEl.classList.add('unavailable');
    stateEl.textContent = 'not readable from this repository';
  }

  function showInsight(textId, confidenceId, insight, emptyText) {
    if (!insight || !insight.available) {
      el(textId).textContent = emptyText;
      setConfidence(confidenceId, insight && insight.confidence ? insight.confidence : 'unknown');
      return;
    }
    el(textId).textContent = insight.text;
    setConfidence(confidenceId, insight.confidence);
  }

  function renderOverview(data) {
    showHealth(data.health);
    metrics.forEach(function (pair) {
      showMetric(data[pair[0]], pair[1]);
    });
    showInsight('overview-insight', 'overview-insight-confidence', data.latest_insight,
      'No insight stored yet. Run a scan.');
  }

  function renderCommits(data) {
    var body = el('commits-body');
    var state = el('commits-state');
    body.textContent = '';
    if (!data.available) {
      state.textContent = 'Recent commits unavailable (' + (data.status || 'unknown') + ').';
      return;
    }
    if (!data.commits || data.commits.length === 0) {
      state.textContent = 'No commits returned.';
      return;
    }
    state.textContent = data.commits.length + ' commit(s) on the current branch.';
    data.commits.forEach(function (commit) {
      var row = document.createElement('tr');
      [commit.hash, commit.message, commit.author, commit.age].forEach(function (value) {
        var cell = document.createElement('td');
        cell.textContent = value == null ? '' : String(value);
        row.appendChild(cell);
      });
      body.appendChild(row);
    });
  }

  function renderInsights(data) {
    showInsight('insights-latest', 'insights-latest-confidence', data.latest,
      'No insight stored yet. Run a scan.');
    showInsight('insights-analysis', 'insights-analysis-confidence', data.analysis,
      'No analysis stored yet. Run a scan.');
  }

  function showDisconnected() {
    showHealth(null);
    metrics.forEach(function (pair) {
      showMetric(null, pair[1]);
    });
    ['overview-insight', 'insights-latest', 'insights-analysis'].forEach(function (id) {
      el(id).textContent = 'API unavailable.';
      setConfidence(id + '-confidence', 'unknown');
    });
    el('commits-body').textContent = '';
    el('commits-state').textContent = 'Recent commits unavailable (API unreachable).';
  }

  function fetchJson(path) {
    return fetch(server + path, { headers: { Accept: 'application/json' } }).then(function (response) {
      if (!response.ok) {
        throw new Error(path + ' returned HTTP ' + response.status);
      }
      return response.json();
    });
  }

  function loadOverview() {
    return fetchJson('/overview').then(renderOverview);
  }

  function loadCommits() {
    return fetchJson('/recent_commits').then(renderCommits);
  }

  function loadInsights() {
    return fetchJson('/insights').then(renderInsights);
  }

  function refresh() {
    setStatus('Connecting to ' + server + '…', false);
    return Promise.all([loadOverview(), loadCommits(), loadInsights()]).then(function () {
      setStatus('Connected to ' + server, false);
    }).catch(function (error) {
      showDisconnected();
      setStatus('API unavailable at ' + server + '. Start the FORGE server and reload. (' + error.message + ')', true);
    });
  }

  function waitForInsight() {
    var attempts = 10;
    function poll() {
      return fetchJson('/insights').then(function (data) {
        if ((data.latest && data.latest.available) || attempts <= 0) {
          return data;
        }
        attempts -= 1;
        return new Promise(function (resolve) {
          setTimeout(resolve, 400);
        }).then(poll);
      });
    }
    return poll();
  }

  var scanning = false;

  function runScan() {
    if (scanning) {
      return;
    }
    scanning = true;
    var button = el('scan-button');
    button.disabled = true;
    button.textContent = 'Scanning…';
    el('scan-result').textContent = 'Running scan…';
    el('scan-state').textContent = '';
    setStatus('Scanning ' + server + '…', false);
    fetchJson('/scan').then(function (report) {
      el('scan-result').textContent = report.result || 'Scan finished.';
      el('scan-state').textContent = 'health: ' + report.health.label + ' (' + report.health.confidence + ')';
      return waitForInsight().then(function () {
        return Promise.all([loadOverview(), loadCommits(), loadInsights()]);
      });
    }).then(function () {
      setStatus('Scan complete. Connected to ' + server, false);
    }).catch(function (error) {
      el('scan-result').textContent = 'Scan failed.';
      el('scan-state').textContent = error.message;
      setStatus('Scan failed at ' + server + ' (' + error.message + ')', true);
    }).then(function () {
      scanning = false;
      button.disabled = false;
      button.textContent = 'Run scan';
    });
  }

  el('scan-button').addEventListener('click', runScan);
  refresh();
})();
