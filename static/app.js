(function () {
  var toggle = document.querySelector('[data-theme-toggle]');
  if (!toggle) return;
  var root = document.documentElement;
  var label = toggle.querySelector('[data-theme-label]');

  function current() {
    return root.dataset.theme === 'brutal' ? 'brutal' : 'store';
  }

  function paint() {
    var isBrutal = current() === 'brutal';
    if (label) label.textContent = isBrutal ? 'B' : 'A';
    toggle.classList.toggle('is-brutal', isBrutal);
  }

  toggle.addEventListener('click', function () {
    var next = current() === 'brutal' ? 'store' : 'brutal';
    root.dataset.theme = next;
    try { localStorage.setItem('pf-theme', next); } catch (e) {}
    paint();
  });

  paint();
})();

(function () {
  var btn = document.querySelector('.like-btn');
  if (!btn) return;

  var key = 'pf-liked-' + btn.dataset.likeKey;
  var countEl = btn.querySelector('.like-count');
  var labelEl = btn.querySelector('.like-label');
  var labelText = labelEl ? labelEl.textContent : '';
  var liked = false;

  try { liked = localStorage.getItem(key) === '1'; } catch (e) {}

  function paint(isLiked, count) {
    btn.classList.toggle('is-liked', isLiked);
    if (typeof count === 'number' && countEl) countEl.textContent = count;
    if (labelEl) labelEl.textContent = isLiked ? (btn.dataset.likedText || labelText) : labelText;
  }

  paint(liked);

  btn.addEventListener('click', function () {
    if (btn.classList.contains('is-liked') || btn.disabled) return;
    btn.disabled = true;
    fetch(btn.dataset.likeUrl, { method: 'POST', headers: { 'Accept': 'application/json' } })
      .then(function (resp) { return resp.ok ? resp.json() : null; })
      .then(function (data) {
        if (!data || !data.ok) return;
        try { localStorage.setItem(key, '1'); } catch (e) {}
        paint(true, data.likes);
      })
      .catch(function () {})
      .then(function () { btn.disabled = false; });
  });
})();

(function () {
  var dlg = document.getElementById('featured-picker');
  if (!dlg) return;

  var form = dlg.querySelector('.picker-form');
  var hidden = form ? form.querySelector('input[name="pid"]') : null;
  var search = dlg.querySelector('.picker-search');
  var empty = dlg.querySelector('.picker-empty');
  var items = Array.prototype.slice.call(dlg.querySelectorAll('.picker-item'));
  var base = (dlg.dataset.fillBase || '').replace(/\/0$/, '/');

  function filter() {
    var q = search ? (search.value || '').trim().toLowerCase() : '';
    var shown = 0;
    items.forEach(function (item) {
      var hit = !q || (item.dataset.title || '').indexOf(q) > -1;
      item.hidden = !hit;
      if (hit) shown += 1;
    });
    if (empty) empty.hidden = shown > 0;
  }

  Array.prototype.forEach.call(document.querySelectorAll('[data-slot-open]'), function (btn) {
    btn.addEventListener('click', function () {
      form.action = base + btn.dataset.slotOpen;
      if (search) search.value = '';
      filter();
      if (typeof dlg.showModal === 'function') dlg.showModal();
      else dlg.setAttribute('open', 'open');
      if (search) search.focus();
    });
  });

  var close = dlg.querySelector('[data-slot-close]');
  if (close) close.addEventListener('click', function () { dlg.close(); });

  dlg.addEventListener('click', function (e) {
    if (e.target === dlg) dlg.close();
  });

  if (search) search.addEventListener('input', filter);

  items.forEach(function (item) {
    item.addEventListener('click', function () {
      if (!hidden) return;
      hidden.value = item.dataset.pid;
      form.submit();
    });
  });
})();

(function () {
  var panel = document.querySelector('[data-poll]');
  if (!panel) return;

  var url = panel.dataset.poll;
  var badge = document.querySelector('[data-project-badge]');
  var button = document.querySelector('[data-deploy-btn]');
  var visit = document.querySelector('[data-visit]');
  var stateEl = panel.querySelector('[data-state]');
  var progress = panel.querySelector('[data-progress]');
  var logBox = panel.querySelector('[data-log]');
  var failures = 0;

  function render(data) {
    if (stateEl && data.state_label) stateEl.textContent = data.state_label;
    if (progress) progress.style.width = (data.progress || 0) + '%';

    (data.steps || []).forEach(function (step) {
      var li = panel.querySelector('li[data-step="' + step.key + '"]');
      if (li) li.className = step.state;
    });

    if (logBox && data.logs) {
      logBox.textContent = data.logs.map(function (entry) {
        return '[' + entry.time + '] ' + entry.text;
      }).join('\n');
      logBox.scrollTop = logBox.scrollHeight;
    }

    if (badge && data.badge) {
      badge.textContent = data.badge.text;
      badge.className = 'badge ' + data.badge.class;
    }
    if (button && data.deploy_label) {
      button.textContent = data.deploy_label;
      button.disabled = !!data.active;
    }
    if (visit && data.status === 'success' && data.url) {
      visit.href = data.url;
      visit.hidden = false;
    }
  }

  function tick() {
    fetch(url, { headers: { 'Accept': 'application/json' }, cache: 'no-store' })
      .then(function (resp) { return resp.ok ? resp.json() : null; })
      .then(function (data) {
        if (!data) return;
        failures = 0;
        render(data);
        if (data.active) window.setTimeout(tick, 2000);
      })
      .catch(function () {
        failures += 1;
        if (failures <= 3) window.setTimeout(tick, 3000);
      });
  }

  tick();
})();
