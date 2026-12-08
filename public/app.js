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
    detailRequest: 0,    // the same for the image opened from a square
    recorded: null,      // the recorded run (recorded.json), loaded the first time it is played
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
      clearSlotError(slot);
    }
    const typed = !p.models.length || pick.value === OTHER;
    $('.f-pick', slot).hidden = !p.models.length;
    $('.f-id', slot).hidden = !typed;
    $('.f-url', slot).hidden = !p.needs_base_url;
    $('.model-id', slot).placeholder = p.placeholder;
    $('.slot-note', slot).textContent = p.note + (typed && p.models.length ? OTHER_NOTE : '');
  }

  // A missing key, model id or base URL is reported in step 1, under the field that needs it.
  function clearSlotError(slot) {
    $('.slot-error', slot).hidden = true;
    slot.querySelectorAll('[aria-invalid]').forEach(f => f.removeAttribute('aria-invalid'));
  }

  function missing(slot, field, short, message) {
    return Object.assign(new Error(message), { slot, field, short });
  }

  function readModels(action) {
    const out = [], again = ', then press ' + action + ' again.';
    document.querySelectorAll('.slot').forEach((slot, i) => {
      if (slot.classList.contains('off')) return;
      const p = provider($('.provider', slot).value), letter = 'AB'[i];
      const id = $('.f-id', slot).hidden ? $('.model-pick', slot).value : $('.model-id', slot).value.trim();
      const key = $('.key', slot).value.trim(), baseUrl = $('.base-url', slot).value.trim();
      if (p.needs_base_url && !baseUrl)
        throw missing(slot, '.base-url', 'a base URL', 'Enter the endpoint\'s base URL here' + again);
      if (!id) throw missing(slot, '.model-id', 'a model id', 'Type the model id here' + again);
      if (!key) throw missing(slot, '.key', 'an API key', 'Paste your ' + p.label + ' API key here' + again);
      const request = { model: { provider: p.name, id }, key };
      if (p.needs_base_url) request.model.base_url = baseUrl;
      out.push({ letter, name: id, request });
    });
    return out;
  }

  function modelsOrComplain(errorBox, action) {
    document.querySelectorAll('.slot').forEach(clearSlotError);
    try { return readModels(action); } catch (e) {
      if (!e.slot) throw e;
      const field = $(e.field, e.slot), box = $('.slot-error', e.slot);
      box.textContent = e.message;
      field.closest('label').after(box);              // directly under the field it is about
      box.hidden = false;
      field.setAttribute('aria-invalid', 'true');
      showError(errorBox, 'Nothing was sent: Model ' + 'AB'[e.slot.dataset.slot] + ' in step 1 still needs ' + e.short +
        '. The field is marked there.');
      e.slot.scrollIntoView({ block: 'center' });
      field.focus({ preventScroll: true });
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

  async function corrupt(reveal) {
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
      if (reveal) check.scrollIntoView({ block: 'nearest' });   // the outcome is on screen, wherever the button was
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
    const models = modelsOrComplain('#s-error', 'Ask the model');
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
    $('#s-results').scrollIntoView({ block: 'nearest' });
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

  // `reveal` scrolls the panel into view: a square can be far above it, most of all on a phone.
  // A square of the recorded run has no image yet: the server draws it again from the recorded seed.
  async function showDetail(chip, r, reveal) {
    const request = ++state.detailRequest, frame = $('#d-frame');
    document.querySelectorAll('.chip.sel').forEach(c => c.classList.remove('sel'));
    chip.classList.add('sel');
    $('#d-title').textContent = r.model + ' · ' + r.item.title + ' · level ' + r.item.level + ' · ' + r.item.id;
    $('#d-verdict').textContent = r.error ? 'The call failed, so this image is not counted.'
      : 'Expected ' + r.item.answer + '. The model said ' + said(r) + ', which is ' + (r.correct ? 'correct.' : 'wrong.');
    $('#d-reply').textContent = r.error || r.reply;
    $('#l-detail').hidden = false;
    if (reveal) $('#l-detail').scrollIntoView({ block: 'nearest' });
    if (r.ref && !r.item.image) {
      $('#d-img').removeAttribute('src');
      frame.classList.add('loading');
      $('#d-question').replaceChildren(spinner(), 'Drawing this image again from the recorded seed…');
      try {
        const item = await api('item', r.ref);
        Object.assign(r.item, { image: item.image, question: item.question, changed: item.answer !== r.item.answer });
      } catch (e) {
        if (request === state.detailRequest) { frame.classList.remove('loading'); $('#d-question').textContent = e.message; }
        return;
      }
      if (request !== state.detailRequest) return;    // another square was opened while this image was drawn
    }
    frame.classList.remove('loading');
    $('#d-img').src = r.item.image;
    $('#d-question').textContent = r.item.question +
      (r.item.changed ? '\n\nNote: the generator has changed since this run, so this picture may differ from the one the model saw.' : '');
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
    if (r.item) { chip.disabled = false; chip.addEventListener('click', () => { showDetail(chip, r, true); track('square_opened'); }); }
  }

  // One model's column: its name, the big number, the progress line and the rows of squares.
  function addColumn(m, fam, tap) {
    const col = el('div', 'col'), big = el('div', 'big'), status = el('p', 'status');
    status.setAttribute('role', 'status');
    setStatus(status, 'Starting…', true);
    big.append(el('b', '', '0'), el('span', '', 'highest level passed, of ' + fam.max_level));
    col.append(title(m), big, status, el('p', 'tap', tap), el('div', 'rows'));   // progress sits above the rows, where it is seen
    $('#l-cols').append(col);
    return col;
  }

  function addLevel(rows, level, batch) {             // every square of the level is visible from the start
    const row = el('div', 'lv'), chips = el('div', 'chips'), verdict = el('span', 'verdict');
    row.append(el('span', 'n', 'L' + level), chips, verdict);
    rows.append(row);
    const chipEls = Array.from({ length: batch }, (_, i) => {
      const chip = el('button', 'chip queued', '·');
      chip.type = 'button'; chip.disabled = true;
      chip.setAttribute('aria-label', 'Level ' + level + ', image ' + (i + 1) + ': waiting its turn');
      chips.append(chip);
      return chip;
    });
    return { chipEls, verdict };
  }

  function finalStatus(status, passed, topPassed, failedAny) {
    setStatus(status, state.stopAsked ? 'Stopped by you. Highest level passed so far: ' + passed + '.'
      : topPassed && !failedAny ? 'Finished. Passed every level: this model did not break on this task.'
      : topPassed ? 'Finished. Reached the top: level ' + passed + ' passed, but at least one lower level failed on the way.'
      : passed === 0 ? 'Finished. Breaking point found: the model does not pass even level 1 of this task.'
      : 'Finished. Breaking point found: the model passes up to level ' + passed + ' and fails beyond it.', false);
  }

  // Show a failure without being asked: the first wrong image above the highest level passed.
  // A square the visitor already opened, or the other model's failure, is left in place.
  function openExample(wrong, passed, status) {
    wrong.sort((a, b) => a.level - b.level || a.index - b.index);
    const example = wrong.find(w => w.level > passed) || wrong[0];
    if (example && !state.stopAsked && $('#l-detail').hidden) {
      showDetail(example.chip, example.r);
      status.append(' The first image it got wrong at level ' + example.level + ' is shown below.');
    }
  }

  async function climb(m, fam, batch, seed, col) {
    const big = $('.big b', col), status = $('.status', col), rows = $('.rows', col);
    const maxMisses = state.meta.rule.stop_after_failed_levels;
    let passed = 0, misses = 0, topPassed = false, failedAny = false;
    const wrong = [];                                 // every image the model got wrong, in the order asked
    for (let level = 1; level <= fam.max_level && misses < maxMisses && !state.stopAsked; level++) {
      const { chipEls, verdict } = addLevel(rows, level, batch);
      const results = [];
      let answered = 0;
      const progress = () => setStatus(status, 'Testing level ' + level + ' of ' + fam.max_level + ' · ' +
        answered + ' of ' + batch + ' images answered', true);
      progress();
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
    finalStatus(status, passed, topPassed, failedAny);
    openExample(wrong, passed, status);
    return { outcome: state.stopAsked ? 'stopped' : topPassed ? 'top' : 'finished', passed };
  }

  async function runLadder() {
    if (state.ladderRunning) return;
    showError('#l-error');
    const models = modelsOrComplain('#l-error', 'Find breaking point');
    if (!models) return;
    const fam = family($('#l-family').value), batch = +$('#l-batch').value;
    const seed = newSeed();                           // every run draws images nobody has seen before
    const finish = ladderStarted($('#l-start'), 'Running…');
    track('ladder_started', { family: fam.name, batch, models: models.length });
    await Promise.all(models.map(m => {
      const col = addColumn(m, fam, 'Click any square to see that image and what the model said.');
      return climb(m, fam, batch, seed, col).then(done => track('ladder_finished', {
        provider: m.request.model.provider, model: m.name, family: fam.name, batch,
        outcome: done.outcome, breaking_point: done.passed,
      }), e => setStatus($('.status', col), e.message, false));
    }));
    finish();
  }

  // What a live run and a recorded one share: one at a time, Stop on show, the controls locked, the
  // old result cleared, and the page moved so the controls and the new result are both on screen.
  function ladderStarted(btn, label, note) {
    const stop = $('#l-stop'), others = ['#l-start', '#l-replay', '#watch', '#l-family', '#l-batch'].map(id => $(id)).filter(c => c !== btn);
    state.ladderRunning = true; state.stopAsked = false; state.abort = new AbortController();
    stop.textContent = 'Stop'; stop.disabled = false; stop.hidden = false;
    busy(btn, label);
    others.forEach(c => { c.disabled = true; });
    $('#l-detail').hidden = true;
    $('#l-cols').replaceChildren();
    $('#l-note').textContent = note || '';
    $('#l-note').hidden = !note;
    $('#ladder .controls').scrollIntoView();
    return () => {
      state.ladderRunning = false;
      idle(btn); stop.hidden = true;
      others.forEach(c => { c.disabled = false; });
      if (!$('#l-detail').hidden) $('#l-detail').scrollIntoView({ block: 'nearest' });   // "shown below" is on screen
    };
  }

  // -------------------------------------------------------- recorded run
  // Without a key a visitor can still watch a model break: the run behind the scorecard is replayed
  // square by square. Nothing is asked of any model. An opened square's image is drawn again by the
  // server from the recorded seed.
  const pause = ms => new Promise(resolve => setTimeout(resolve, ms));

  async function replay(m, fam, run, rec, col) {
    const big = $('.big b', col), status = $('.status', col), rows = $('.rows', col);
    let passed = 0, failedAny = false, topPassed = false;
    const wrong = [];
    for (const lv of run.levels) {
      if (state.stopAsked) break;
      const { chipEls, verdict } = addLevel(rows, lv.level, lv.replies.length);
      setStatus(status, 'Replaying level ' + lv.level + ' of ' + fam.max_level, true);
      for (const [i, [index, answer, parsed, correct]] of lv.replies.entries()) {
        chipEls[i].className = 'chip wait';
        await pause(60);
        if (state.stopAsked) break;
        const r = { correct, parsed, model: m.letter + ' · ' + m.name + ' · recorded',
          reply: 'The recorded run kept the model\'s final answer, not its full reply.',
          ref: { family: fam.name, level: lv.level, seed: rec.seed, index, recorded: true },
          item: { answer, level: lv.level, title: fam.title,
            id: fam.name + '-L' + String(lv.level).padStart(2, '0') + '-' + String(index).padStart(3, '0') } };
        finishChip(chipEls[i], r, lv.level, i + 1);
        if (!correct) wrong.push({ level: lv.level, index: i, chip: chipEls[i], r });
      }
      if (state.stopAsked) {
        chipEls.forEach((chip, i) => { if (chip.disabled) stopChip(chip, lv.level, i + 1); });
        verdict.textContent = 'stopped';
        break;
      }
      verdict.textContent = lv.replies.filter(r => r[3]).length + '/' + lv.replies.length + (lv.passed ? ' pass' : ' fail');
      verdict.classList.add(lv.passed ? 'pass' : 'fail');
      if (lv.passed) passed = lv.level; else failedAny = true;
      topPassed = lv.passed && lv.level === fam.max_level;
      big.textContent = passed;
      await pause(200);
    }
    finalStatus(status, passed, topPassed, failedAny);
    openExample(wrong, passed, status);
  }

  async function playRecorded() {
    if (state.ladderRunning) return;
    showError('#l-error');
    const fam = family($('#l-family').value);
    const finish = ladderStarted($('#l-replay'), 'Replaying…', 'Loading the recorded run…');
    track('replay_started', { family: fam.name });
    try {
      if (!state.recorded) {
        const res = await fetch('recorded.json');
        if (!res.ok) throw new Error('HTTP ' + res.status);
        state.recorded = await res.json();
      }
      const rec = state.recorded;
      $('#l-note').textContent = 'Recorded run, the one behind the full scorecard: two Gemini models on the same images, ' +
        rec.batch + ' per level. No model is being asked and no key is used. To test a model yourself, add a key in step 1.';
      await Promise.all(rec.tasks[fam.name].map((run, i) => {
        const m = { letter: 'AB'[i], name: rec.models[i] };
        return replay(m, fam, run, rec, addColumn(m, fam, 'Recorded run. Click any square to see that image and the model\'s answer.'));
      }));
    } catch (e) {
      $('#l-note').hidden = true;
      showError('#l-error', 'The recorded run could not be loaded. Check your connection and try again.');
    }
    finish();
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
    const starters = [$('#s-new'), $('#l-start'), $('#l-replay'), $('#try'), $('#watch')];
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
      clearSlotError($('.slot[data-slot="1"]'));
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
      $('#s-stage').scrollIntoView();                 // the image, not the section heading
      busy(btn, 'Drawing an image…');
      await newImage();
      busy(btn, 'Corrupting it…');
      await corrupt();
      $('#s-mut').scrollIntoView();                   // the corrupted image with the checker's verdict under it
      idle(btn);
    });
    $('#s-ask').addEventListener('click', askModels);
    $('#s-corrupt').addEventListener('click', () => corrupt(true));
    $('#l-start').addEventListener('click', runLadder);
    $('#l-replay').addEventListener('click', playRecorded);
    $('#watch').addEventListener('click', playRecorded);
    document.querySelectorAll('.slot').forEach(slot => slot.addEventListener('input', () => clearSlotError(slot)));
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
