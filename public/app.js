'use strict';
// Breakpoint live demo. No third-party code runs on this page. The server holds no API key:
// every model call uses a key typed here. Keys are kept only in the input fields (never
// localStorage, cookies or the URL) and are sent to this site's own API over HTTPS with
// the one request that needs them.
(() => {
  const $ = (sel, root = document) => root.querySelector(sel);
  const el = (tag, cls, text) => {
    const n = document.createElement(tag);
    if (cls) n.className = cls;
    if (text !== undefined) n.textContent = text;     // always textContent: model replies are untrusted
    return n;
  };
  const OTHER = '';                                   // value of the "Other…" choice in the model picker
  const OTHER_NOTE = ' A model you type in must accept images too.';
  const PARALLEL_CALLS = 4;

  // All page state lives here. Nothing is persisted.
  const newSeed = () => crypto.getRandomValues(new Uint32Array(1))[0] >>> 1;
  const state = {
    seed: newSeed(),     // new images for every visit
    meta: null,          // tasks, providers and the pass rule, from the server
    item: null,          // the image in the single-test panel
    nextIndex: 0,
    ladderRunning: false,
    stopAsked: false,
    abort: null,         // cancels the ladder's calls that are still in flight when Stop is pressed
    imageRequest: 0,     // counts single-test image requests, so a slow old reply cannot replace a newer one
  };

  async function api(route, body, signal) {
    const opt = body ? { method: 'POST', headers: { 'content-type': 'application/json' }, body: JSON.stringify(body) } : {};
    if (signal) opt.signal = signal;
    let res, data;
    try {
      res = await fetch('/api/index?r=' + route, opt);
    } catch (e) {
      if (e.name === 'AbortError') throw e;           // Stop was pressed: not a failure
      throw new Error('Could not reach the server. Check your connection and try again.');
    }
    try { data = await res.json(); } catch (e) { data = { error: 'The server took too long or failed (HTTP ' + res.status + ').' }; }
    if (!res.ok) throw new Error(data.error || 'Request failed (HTTP ' + res.status + ').');
    return data;
  }

  // Anonymous usage events: what was clicked, never a key, an image, a question or a reply. They go
  // to this site's own API (which decides what is kept), and only when the server says it records them.
  const session = [...crypto.getRandomValues(new Uint8Array(12))].map(b => b.toString(16).padStart(2, '0')).join('');
  const tags = {};
  const query = new URLSearchParams(location.search);
  const src = (query.get('src') || '').toLowerCase();
  if (/^[a-z0-9_-]{1,24}$/.test(src)) tags.source = src;
  try {
    if (query.has('me')) {
      if (query.get('me') === '0') localStorage.removeItem('owner'); else localStorage.setItem('owner', '1');
      query.delete('me');
      history.replaceState(null, '', location.pathname + (query.toString() ? '?' + query : '') + location.hash);
    }
    if (localStorage.getItem('owner')) tags.owner = true;
  } catch (e) { /* storage is blocked */ }
  function track(event, props = {}) {
    if (!state.meta || !state.meta.analytics) return;
    fetch('/api/index?r=step', { method: 'POST', headers: { 'content-type': 'application/json' }, keepalive: true,
      body: JSON.stringify({ event, session, props: { ...props, ...tags } }) }).catch(() => {});
  }
  const outcome = r => (r.error ? 'failed' : r.correct ? 'correct' : 'wrong');

  // Every wait is shown the same way: a spinner and a few words saying what is happening.
  const spinner = () => { const s = el('span', 'spin'); s.setAttribute('aria-hidden', 'true'); return s; };

  function busy(btn, label) {
    if (!btn.dataset.label) btn.dataset.label = btn.textContent;
    btn.replaceChildren(spinner(), label);
    btn.disabled = true;
    btn.classList.add('busy');
    btn.setAttribute('aria-busy', 'true');
  }

  function idle(btn) {
    if (btn.dataset.label) { btn.textContent = btn.dataset.label; delete btn.dataset.label; }
    btn.disabled = false;
    btn.classList.remove('busy');
    btn.removeAttribute('aria-busy');
  }

  function showError(id, msg) {
    const box = $(id);
    box.textContent = msg || '';
    box.hidden = !msg;
  }

  const said = r => (r.parsed === null ? 'nothing usable' : r.parsed);
  const family = name => state.meta.families.find(f => f.name === name);
  const provider = name => state.meta.providers.find(p => p.name === name);

  // ---------------------------------------------------------------- models
  // The server describes each provider (label, note, suggested models, whether it needs a key
  // or a base URL), so adding a provider there needs no change here.
  function syncSlot(slot) {
    const p = provider($('.provider', slot).value);
    const pick = $('.model-pick', slot);
    if (pick.dataset.provider !== p.name) {           // refill only when the provider changes
      pick.replaceChildren(...p.models.map(id => new Option(id, id)), new Option('Other…', OTHER));
      pick.dataset.provider = p.name;
      $('.key', slot).value = '';                     // a key for one provider must never reach another
      $('.base-url', slot).value = '';
    }
    const typed = !p.models.length || pick.value === OTHER;
    $('.f-pick', slot).hidden = !p.models.length;
    $('.f-id', slot).hidden = !typed;
    $('.f-url', slot).hidden = !p.needs_base_url;
    $('.model-id', slot).placeholder = p.placeholder;
    $('.slot-note', slot).textContent = p.note + (typed && p.models.length ? OTHER_NOTE : '');
  }

  function readModels() {
    const out = [];
    document.querySelectorAll('.slot').forEach((slot, i) => {
      if (slot.classList.contains('off')) return;
      const p = provider($('.provider', slot).value), letter = 'AB'[i];
      const id = $('.f-id', slot).hidden ? $('.model-pick', slot).value : $('.model-id', slot).value.trim();
      const key = $('.key', slot).value.trim(), baseUrl = $('.base-url', slot).value.trim();
      if (!id) throw new Error('Model ' + letter + ': enter a model id.');
      if (!key) throw new Error('Model ' + letter + ': paste your ' + p.label + ' API key in step 1 to ask a model.');
      if (p.needs_base_url && !baseUrl) throw new Error('Model ' + letter + ': enter the base URL.');
      const request = { model: { provider: p.name, id }, key };
      if (p.needs_base_url) request.model.base_url = baseUrl;
      out.push({ letter, name: id, request });
    });
    return out;
  }

  function modelsOrComplain(errorBox) {
    try { return readModels(); } catch (e) {
      showError(errorBox, e.message);
      $('#models').scrollIntoView();
      const empty = [...document.querySelectorAll('.slot:not(.off) .key')].find(k => !k.value.trim());
      if (empty) empty.focus({ preventScroll: true });
      return null;
    }
  }

  function title(m) {
    const t = el('div', 'res-title');
    t.append(el('span', 'tag' + (m.letter === 'B' ? ' b' : ''), m.letter), el('span', '', m.name));
    return t;
  }

  // ----------------------------------------------------------- single test
  const ref = item => ({ family: item.family, level: item.level, seed: item.seed, index: item.index });

  function showItem(item) {
    $('#s-img').src = item.image;
    $('#s-cap').textContent = item.title + ' · level ' + item.level + ' of ' + item.max_level + ' · ' + item.id;
    $('#s-question').textContent = item.question;
    $('#s-check').replaceChildren(
      verdictHead(item.checker.agrees ? 'Verified' : 'Not verified', [['Correct answer', item.answer]]),
      el('p', '', 'The generator fixed this answer before drawing anything. The independent checker then read ' +
        item.checker.read + ' from the pixels' + (item.checker.agrees ? ', so the two agree.' : ', so the two disagree.') +
        (item.rejected.length ? ' ' + item.rejected.length + ' earlier candidate(s) were discarded as ambiguous.' : '')));
  }

  // The top line of a checker box: the verdict on the left, the numbers that matter in large type on the right.
  function verdictHead(verdict, values) {
    const head = el('div', 'check-head');
    head.append(el('b', '', verdict));
    for (const [label, value] of values) {
      const v = el('span', 'value');
      v.append(el('span', '', label), el('strong', '', value));
      head.append(v);
    }
    return head;
  }

  // While an image is being drawn the old one is dimmed under a spinner and cannot be acted on.
  function imageLoading(on) {
    $('#s-frame').classList.toggle('loading', on);
    $('#s-side').classList.toggle('loading', on);
    for (const id of ['#s-ask', '#s-corrupt'])
      if (!$(id).classList.contains('busy')) $(id).disabled = on || !state.item;
  }

  async function newImage() {
    showError('#s-error');
    const btn = $('#s-new'), request = ++state.imageRequest;
    busy(btn, 'Drawing…');
    imageLoading(true);
    $('#s-cap').textContent = 'Drawing a new image…';
    $('#s-check').replaceChildren(spinner(), 'Drawing the image and checking its answer…');
    $('#s-mut').hidden = true;                        // nothing about the previous image stays on screen
    $('#s-mut-check').hidden = true;
    $('#s-results').replaceChildren();
    try {
      const item = await api('item', {
        family: $('#s-family').value, level: +$('#s-level').value, seed: state.seed, index: state.nextIndex++,
      });
      if (request !== state.imageRequest) return;     // a newer image was asked for while this one was drawn
      state.item = item;
      track('image_generated', { family: item.family, level: item.level });
    } catch (e) {
      if (request !== state.imageRequest) return;
      showError('#s-error', e.message + (state.item ? ' The previous image is shown again.' : ''));
    }
    if (state.item) showItem(state.item);
    else { $('#s-cap').textContent = 'No image yet.'; $('#s-check').replaceChildren(); }
    imageLoading(false);
    idle(btn);
  }

  async function corrupt() {
    if (!state.item) return;
    showError('#s-error');
    const btn = $('#s-corrupt'), item = state.item, request = state.imageRequest;
    const current = () => state.item === item && request === state.imageRequest;
    const frame = $('#s-mut-frame'), check = $('#s-mut-check');
    busy(btn, 'Corrupting…');
    $('#s-mut-img').removeAttribute('src');           // the place where the result will appear, shown at once
    frame.classList.add('loading');
    $('#s-mut-cap').textContent = 'Corrupting the image…';
    $('#s-mut').hidden = false;
    check.replaceChildren(spinner(), 'Running the checker on the corrupted image…');
    check.hidden = false;
    try {
      const m = await api('mutate', ref(item));
      if (!current()) return;                         // a new image was asked for while this one was being corrupted
      $('#s-mut-img').src = m.image;
      track('image_corrupted', { family: item.family, level: item.level, caught: m.caught });
      $('#s-mut-cap').textContent = 'Corrupted on purpose: ' + m.what;
      check.replaceChildren(
        verdictHead(m.caught ? 'Caught' : 'Missed', [['Label says', m.label], ['Checker read', m.checker_read]]),
        el('p', '', m.caught ? 'The label no longer matches the corrupted picture, so this image would be thrown away.'
          : 'The checker did not notice the change in the corrupted picture.'));
    } catch (e) {
      if (current()) { showError('#s-error', e.message); $('#s-mut').hidden = true; check.hidden = true; }
    } finally {
      frame.classList.remove('loading');
      idle(btn);
      btn.disabled = $('#s-frame').classList.contains('loading');
    }
  }

  function fillRow(row, label, r) {
    row.replaceChildren(el('span', 'mode', label));
    if (r.error) {
      row.append(el('span', 'pill err', 'call failed'));
      const d = el('details'); d.append(el('summary', '', 'What went wrong'), el('pre', '', r.error)); d.open = true;
      row.append(d);
      return;
    }
    row.append(el('span', 'said ' + (r.correct ? 'ok' : 'no'), r.parsed === null ? 'no answer' : r.parsed),
      el('span', 'pill ' + (r.correct ? 'ok' : 'no'), r.correct ? 'correct' : 'wrong'),
      el('span', 'secs', r.seconds + ' s'));
    const d = el('details'); d.append(el('summary', '', 'Full reply'), el('pre', '', r.reply));
    row.append(d);
  }

  async function askModels() {
    if (!state.item) return;
    showError('#s-error');
    const models = modelsOrComplain('#s-error');
    if (!models) return;
    const btn = $('#s-ask'), item = state.item, jobs = [], started = Date.now();
    const locked = ['#s-new', '#s-family', '#s-level', '#try'].map(id => $(id));
    busy(btn, 'Asking…');
    locked.forEach(c => { c.disabled = true; });      // the picture cannot change under a pending answer
    $('#s-results').replaceChildren();
    const clock = setInterval(() => {                 // a live timer, so a slow model never looks frozen
      const secs = Math.round((Date.now() - started) / 1000);
      document.querySelectorAll('#s-results .pill.wait').forEach(p => { p.textContent = 'asking · ' + secs + ' s'; });
    }, 1000);
    for (const m of models) {
      const card = el('div', 'res'), expected = el('div', 'expected'), replies = {}, calls = [];
      expected.append(el('span', '', 'Correct answer'), el('b', '', item.answer));
      card.append(title(m), expected);                // the answer to compare against comes first
      for (const [mode, label] of [['image', 'With image'], ['blind', 'No image']]) {
        const row = el('div', 'row');
        row.append(el('span', 'mode', label), el('span', 'pill wait', 'asking · 0 s'));
        card.append(row);
        calls.push(api('ask', { ...ref(item), mode, ...m.request })
          .then(r => r, e => ({ error: e.message }))
          .then(r => { replies[mode] = r; fillRow(row, label, r); }));
      }
      const verdict = el('p', 'takeaway');
      verdict.hidden = true;
      card.append(verdict);
      jobs.push(Promise.all(calls).then(() => {       // one plain sentence on what the two answers mean
        const seen = replies.image, blind = replies.blind;
        track('model_asked', { provider: m.request.model.provider, model: m.name, family: item.family, level: item.level,
          with_image: outcome(seen), no_image: outcome(blind) });
        if (seen.error) return;
        verdict.textContent = !seen.correct ? 'Wrong with the image in front of it: the model misread this picture.'
          : blind.error ? 'Right with the image.'
          : blind.correct ? 'Right with the image, but also right without it: this one could be guessed.'
          : 'Right with the image and wrong without it: the model really read the picture.';
        verdict.classList.add(seen.correct ? 'ok' : 'no');
        verdict.hidden = false;
      }));
      $('#s-results').append(card);
    }
    await Promise.all(jobs);
    clearInterval(clock);
    locked.forEach(c => { c.disabled = false; });
    idle(btn);
  }

  // --------------------------------------------------------- breaking point
  async function pool(tasks, width) {
    let next = 0;
    const worker = async () => { while (next < tasks.length && !state.stopAsked) await tasks[next++](); };
    await Promise.all(Array.from({ length: Math.min(width, tasks.length) }, worker));
  }

  // The same rule as level_passed() in vtf/protocol.py; the numbers come from the server.
  function levelPassed(correct, asked, chance) {
    const rule = state.meta.rule;
    return asked > 0 && correct / asked >= Math.max(rule.threshold, chance + rule.margin_over_chance);
  }

  function showDetail(chip, r) {
    document.querySelectorAll('.chip.sel').forEach(c => c.classList.remove('sel'));
    chip.classList.add('sel');
    $('#d-img').src = r.item.image;
    $('#d-title').textContent = r.model + ' · ' + r.item.title + ' · level ' + r.item.level + ' · ' + r.item.id;
    $('#d-question').textContent = r.item.question;
    $('#d-verdict').textContent = r.error ? 'The call failed, so this image is not counted.'
      : 'Expected ' + r.item.answer + '. The model said ' + said(r) + ', which is ' + (r.correct ? 'correct.' : 'wrong.');
    $('#d-reply').textContent = r.error || r.reply;
    $('#l-detail').hidden = false;
  }

  function setStatus(status, text, running) {
    status.className = 'status ' + (running ? 'running' : 'done');
    status.replaceChildren(...(running ? [spinner()] : []), text);
  }

  function stopChip(chip, level, n) {                 // cancelled by Stop: neither an answer nor a failure
    chip.className = 'chip';
    chip.textContent = '–';
    chip.title = 'Stopped before the model answered.';
    chip.setAttribute('aria-label', 'Level ' + level + ', image ' + n + ': stopped');
  }

  function finishChip(chip, r, level, n) {
    if (r.stopped) { stopChip(chip, level, n); return; }
    const what = r.error ? 'call failed' : r.correct ? 'correct' : 'wrong';
    chip.className = 'chip ' + (r.error ? 'err' : r.correct ? 'ok' : 'no');
    chip.textContent = r.error ? '!' : r.correct ? '✓' : '×';
    chip.title = r.error ? r.error : 'Expected ' + r.item.answer + ', model said ' + said(r);
    chip.setAttribute('aria-label', 'Level ' + level + ', image ' + n + ': ' + what + '. ' + chip.title);
    if (r.item) { chip.disabled = false; chip.addEventListener('click', () => { showDetail(chip, r); track('square_opened'); }); }
  }

  async function climb(m, fam, batch, seed, col) {
    const big = $('.big b', col), status = $('.status', col), rows = $('.rows', col);
    const maxMisses = state.meta.rule.stop_after_failed_levels;
    let passed = 0, misses = 0, topPassed = false, failedAny = false;
    const wrong = [];                                 // every image the model got wrong, in the order asked
    for (let level = 1; level <= fam.max_level && misses < maxMisses && !state.stopAsked; level++) {
      const row = el('div', 'lv'), chips = el('div', 'chips'), verdict = el('span', 'verdict');
      row.append(el('span', 'n', 'L' + level), chips, verdict);
      rows.append(row);
      const results = [];
      let answered = 0;
      const progress = () => setStatus(status, 'Testing level ' + level + ' of ' + fam.max_level + ' · ' +
        answered + ' of ' + batch + ' images answered', true);
      progress();
      const chipEls = Array.from({ length: batch }, (_, i) => {      // every square of the level is visible from the start
        const chip = el('button', 'chip queued', '·');
        chip.type = 'button'; chip.disabled = true;
        chip.setAttribute('aria-label', 'Level ' + level + ', image ' + (i + 1) + ': waiting its turn');
        chips.append(chip);
        return chip;
      });
      const tasks = chipEls.map((chip, i) => async () => {
        chip.className = 'chip wait';
        chip.setAttribute('aria-label', 'Level ' + level + ', image ' + (i + 1) + ': being asked');
        let r;
        try {
          r = await api('ask', { family: fam.name, level, seed, index: level * 1000 + i,
            mode: 'image', with_image: true, ...m.request }, state.abort.signal);
        } catch (e) { r = { error: e.message, item: null, stopped: e.name === 'AbortError' }; }
        r.model = m.letter + ' · ' + m.name;
        results[i] = r;
        finishChip(chip, r, level, i + 1);
        if (r.item && !r.error && !r.correct) wrong.push({ level, index: i, chip, r });
        if (!state.stopAsked) { answered++; progress(); }
      });
      await pool(tasks, PARALLEL_CALLS);
      if (state.stopAsked) {
        chipEls.forEach((chip, i) => { if (chip.classList.contains('queued')) stopChip(chip, level, i + 1); });
        verdict.textContent = 'stopped';
        break;
      }
      const valid = results.filter(r => r && !r.error);
      if (!valid.length) {
        const first = results.find(r => r && r.error);
        verdict.textContent = 'error';
        setStatus(status, 'Stopped at level ' + level + ': every call failed. ' + (first ? first.error : ''), false);
        return { outcome: 'failed', passed };
      }
      const correct = valid.filter(r => r.correct).length;
      const chance = valid.reduce((s, r) => s + r.item.chance, 0) / valid.length;
      const ok = levelPassed(correct, valid.length, chance);
      verdict.textContent = correct + '/' + valid.length + (ok ? ' pass' : ' fail');
      verdict.classList.add(ok ? 'pass' : 'fail');
      if (ok) { passed = level; misses = 0; } else { misses++; failedAny = true; }
      topPassed = ok && level === fam.max_level;
      big.textContent = passed;
    }
    setStatus(status, state.stopAsked ? 'Stopped by you. Highest level passed so far: ' + passed + '.'
      : topPassed && !failedAny ? 'Finished. Passed every level: this model did not break on this task.'
      : topPassed ? 'Finished. Reached the top: level ' + passed + ' passed, but at least one lower level failed on the way.'
      : passed === 0 ? 'Finished. Breaking point found: the model does not pass even level 1 of this task.'
      : 'Finished. Breaking point found: the model passes up to level ' + passed + ' and fails beyond it.', false);
    // Show a failure without being asked: the first wrong image above the highest level passed.
    // A square the visitor already opened, or the other model's failure, is left in place.
    wrong.sort((a, b) => a.level - b.level || a.index - b.index);
    const example = wrong.find(w => w.level > passed) || wrong[0];
    if (example && !state.stopAsked && $('#l-detail').hidden) {
      showDetail(example.chip, example.r);
      status.append(' The first image it got wrong at level ' + example.level + ' is shown below.');
    }
    return { outcome: state.stopAsked ? 'stopped' : topPassed ? 'top' : 'finished', passed };
  }

  async function runLadder() {
    if (state.ladderRunning) return;
    showError('#l-error');
    const models = modelsOrComplain('#l-error');
    if (!models) return;
    const fam = family($('#l-family').value), batch = +$('#l-batch').value;
    const seed = newSeed();                           // every run draws images nobody has seen before
    const stop = $('#l-stop');
    state.ladderRunning = true; state.stopAsked = false; state.abort = new AbortController();
    stop.textContent = 'Stop'; stop.disabled = false; stop.hidden = false;
    const locked = [$('#l-family'), $('#l-batch')];
    busy($('#l-start'), 'Running…'); $('#l-detail').hidden = true;
    locked.forEach(c => { c.disabled = true; });
    track('ladder_started', { family: fam.name, batch, models: models.length });
    $('#l-cols').replaceChildren();
    await Promise.all(models.map(m => {
      const col = el('div', 'col'), big = el('div', 'big'), status = el('p', 'status');
      status.setAttribute('role', 'status');
      setStatus(status, 'Starting…', true);
      big.append(el('b', '', '0'), el('span', '', 'highest level passed, of ' + fam.max_level));
      col.append(title(m), big, status, el('p', 'tap', 'Click any square to see that image and what the model said.'), el('div', 'rows'));   // progress sits above the rows, where it is seen
      $('#l-cols').append(col);
      return climb(m, fam, batch, seed, col).then(done => track('ladder_finished', {
        provider: m.request.model.provider, model: m.name, family: fam.name, batch,
        outcome: done.outcome, breaking_point: done.passed,
      }), e => setStatus(status, e.message, false));
    }));
    state.ladderRunning = false;
    idle($('#l-start')); stop.hidden = true;
    locked.forEach(c => { c.disabled = false; });
  }

  function ladderHint() {
    const fam = family($('#l-family').value), batch = +$('#l-batch').value;
    const fewest = state.meta.rule.stop_after_failed_levels * batch;
    $('#l-hint').textContent = 'This task has ' + fam.max_level + ' levels. A run makes between ' + fewest + ' and ' +
      fam.max_level * batch + ' model calls per model, ' + PARALLEL_CALLS + ' at a time. Both models get the same images.';
  }

  // ------------------------------------------------------------------- init
  async function init() {
    // Until the server has described the tasks and providers, the menus say so and nothing can be started.
    const menus = [$('#s-family'), $('#l-family'), ...document.querySelectorAll('.slot .provider')];
    const starters = [$('#s-new'), $('#l-start'), $('#try')];
    menus.forEach(m => { m.replaceChildren(new Option('Loading…', '')); m.disabled = true; });
    starters.forEach(b => { b.disabled = true; });
    $('#s-check').replaceChildren(spinner(), 'Connecting to the server…');
    try { state.meta = await api('meta'); } catch (e) {
      showError('#s-error', e.message + ' Reload the page to try again.');
      menus.forEach(m => m.replaceChildren(new Option('Unavailable', '')));
      $('#s-cap').textContent = 'No image yet.';
      $('#s-check').replaceChildren();
      imageLoading(false);
      return;
    }
    menus.forEach(m => { m.replaceChildren(); m.disabled = false; });
    starters.forEach(b => { b.disabled = false; });
    for (const sel of [$('#s-family'), $('#l-family')])
      for (const f of state.meta.families) sel.append(new Option(f.title, f.name));
    document.querySelectorAll('.slot').forEach(slot => {
      const p = $('.provider', slot);
      for (const info of state.meta.providers) p.append(new Option(info.label, info.name));
      p.addEventListener('change', () => syncSlot(slot));
      $('.model-pick', slot).addEventListener('change', e => {
        syncSlot(slot);
        if (e.target.value === OTHER) $('.model-id', slot).focus();   // straight to typing
      });
      syncSlot(slot);
    });
    $('#use-b').addEventListener('change', e => {
      $('.slot[data-slot="1"]').classList.toggle('off', !e.target.checked);
      track('compare_toggled', { on: e.target.checked });
    });
    const opened = { narrow: window.innerWidth < 760 };
    try {                                             // the site the visitor came from: its name only, never the full address
      const from = new URL(document.referrer).hostname.toLowerCase();
      if (from && from !== location.hostname) opened.referrer = from;
    } catch (e) { /* no referrer */ }
    track('page_opened', opened);
    for (const [selector, target] of [['a[href^="/report"]', 'scorecard'], ['a[href*="github.com"]', 'github'], ['a[href="#how"]', 'how']])
      document.querySelectorAll(selector).forEach(a => a.addEventListener('click', () => track('link_clicked', { target })));
    const lvl = $('#s-level'), syncLevel = () => {
      const fam = family($('#s-family').value);
      $('#s-level-out').textContent = lvl.value + ' of ' + fam.max_level;
      $('#s-level-note').textContent = 'Level ' + lvl.value + ': ' + fam.levels[lvl.value - 1];
    };
    $('#s-family').addEventListener('change', () => {
      lvl.max = family($('#s-family').value).max_level;
      if (+lvl.value > +lvl.max) lvl.value = lvl.max;
      syncLevel();
      newImage();                                     // the picture always matches the chosen task and level
    });
    lvl.addEventListener('input', syncLevel);
    lvl.addEventListener('change', newImage);
    $('#s-new').addEventListener('click', newImage);
    $('#try').addEventListener('click', async e => {      // one click: a fresh image and the checker at work
      const btn = e.currentTarget;
      track('try_clicked');
      $('#single').scrollIntoView();
      busy(btn, 'Drawing an image…');
      await newImage();
      busy(btn, 'Corrupting it…');
      await corrupt();
      idle(btn);
    });
    $('#s-ask').addEventListener('click', askModels);
    $('#s-corrupt').addEventListener('click', corrupt);
    $('#l-start').addEventListener('click', runLadder);
    $('#l-stop').addEventListener('click', e => {
      state.stopAsked = true;
      state.abort.abort();
      e.target.textContent = 'Stopping…'; e.target.disabled = true;
    });
    $('#l-family').addEventListener('change', ladderHint);
    $('#l-batch').addEventListener('change', ladderHint);
    ladderHint();
    syncLevel();
    newImage();
  }
  init();
})();
