// Shared safe Markdown renderer for the FORGE static demos.
// No framework, no CDN, and no innerHTML: every server string is rendered
// through DOM text nodes after Markdown parsing.

(function (global) {
  'use strict';

  function el(tag, className, text) {
    var node = document.createElement(tag);
    if (className) node.className = className;
    if (text !== undefined) node.textContent = text;
    return node;
  }

  function normalizeHref(raw) {
    var href = String(raw || '').trim();
    if (!href) return null;
    if (href.indexOf('#/') === 0) return href;
    try {
      var url = new URL(href, window.location.href);
      if (url.protocol === 'http:' || url.protocol === 'https:') return url.href;
    } catch (err) {
      // Disallowed or malformed URL: render as text below.
    }
    return null;
  }

  function appendInline(text, parent, resolveHref) {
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
          var href = resolveHref(rawHref);
          if (href) {
            var a = el('a');
            a.href = href;
            if (!href.startsWith('#')) {
              a.target = '_blank';
              a.rel = 'noopener noreferrer';
            }
            appendInline(label, a, resolveHref);
            parent.appendChild(a);
          } else {
            appendInline(label, parent, resolveHref);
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
          appendInline(text.slice(i + 2, endBold), strong, resolveHref);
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
          appendInline(text.slice(i + 1, endItalic), em, resolveHref);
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

  function renderBlocks(lines, parent, resolveHref) {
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
        appendInline(heading[2].replace(/\s+#+\s*$/, ''), h, resolveHref);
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
          appendInline(cell, th, resolveHref);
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
            appendInline(cells[c] || '', td, resolveHref);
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
        renderBlocks(quoteLines, quote, resolveHref);
        parent.appendChild(quote);
        continue;
      }

      if (/^\s*[-*+]\s+/.test(line)) {
        var list = el('ul');
        while (i < lines.length && /^\s*[-*+]\s+/.test(lines[i])) {
          var li = el('li');
          appendInline(lines[i].replace(/^\s*[-*+]\s+/, ''), li, resolveHref);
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
          appendInline(lines[i].replace(/^\s*\d+\.\s+/, ''), oli, resolveHref);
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
      appendInline(paragraphLines.join(' '), p, resolveHref);
      parent.appendChild(p);
    }
  }

  function renderMarkdown(text, container, resolveHref) {
    renderBlocks(String(text || '').split(/\r?\n/), container, resolveHref || normalizeHref);
  }

  global.ForgeMarkdown = {
    el: el,
    normalizeHref: normalizeHref,
    renderMarkdown: renderMarkdown
  };
})(window);
