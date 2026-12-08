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

  async function newImage() {
    showError('#s-error');
    const btn = $('#s-new'), request = ++state.imageRequest;
    btn.disabled = true;
    try {
      const item = await api('item', {
        family: $('#s-family').value, level: +$('#s-level').value, seed: state.seed, index: state.nextIndex++,
      });
      if (request !== state.imageRequest) return;     // a newer image was asked for while this one was drawn
      state.item = item;
      $('#s-img').src = item.image;
      $('#s-cap').textContent = item.title + ' · level ' + item.level + ' of ' + item.max_level + ' · ' + item.id;
      $('#s-question').textContent = item.question;
      $('#s-check').replaceChildren(el('b', '', item.checker.agrees ? 'Verified. ' : 'Not verified. '),
        'The generator fixed the answer as ' + item.answer + ' before drawing. The independent checker read ' +
        item.checker.read + ' from the pixels.' +
        (item.rejected.length ? ' ' + item.rejected.length + ' earlier candidate(s) were discarded as ambiguous.' : ''));
      $('#s-mut').hidden = true;
      $('#s-mut-check').hidden = true;
      $('#s-results').replaceChildren();
    } catch (e) {
      if (request !== state.imageRequest) return;
      showError('#s-error', e.message);
    }
    $('#s-stage').hidden = false;
    btn.disabled = false;
  }

  async function corrupt() {
    if (!state.item) return;
    showError('#s-error');
    const btn = $('#s-corrupt'), item = state.item;
    btn.disabled = true;
    try {
      const m = await api('mutate', ref(item));
      if (state.item !== item) return;                // a new image arrived while this one was being corrupted
      $('#s-mut-img').src = m.image;
      $('#s-mut-cap').textContent = 'Corrupted on purpose: ' + m.what;
      $('#s-mut').hidden = false;
      const c = $('#s-mut-check');
      c.replaceChildren(el('b', '', m.caught ? 'Caught. ' : 'Missed. '),
        'The label still says ' + m.label + ', but the checker read ' + m.checker_read + ' from the corrupted image' +
        (m.caught ? ', so this image would be thrown away.' : '.'));
      c.hidden = false;
    } catch (e) { showError('#s-error', e.message); } finally { btn.disabled = false; }
  }

  function fillRow(row, label, r) {
    row.replaceChildren(el('span', 'mode', label));
    if (r.error) {
      row.append(el('span', 'pill err', 'call failed'));
      const d = el('details'); d.append(el('summary', '', 'What went wrong'), el('pre', '', r.error)); d.open = true;
      row.append(d);
      return;
    }
    row.append(el('span', 'said', r.parsed === null ? 'no answer' : r.parsed),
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
    const btn = $('#s-ask'), item = state.item, jobs = [];
    btn.disabled = true;
    $('#s-results').replaceChildren();
    for (const m of models) {
      const card = el('div', 'res');
      card.append(title(m));
      for (const [mode, label] of [['image', 'With image'], ['blind', 'No image']]) {
        const row = el('div', 'row');
        row.append(el('span', 'mode', label), el('span', 'pill wait', 'asking'));
        card.append(row);
        jobs.push(api('ask', { ...ref(item), mode, ...m.request })
          .then(r => fillRow(row, label, r), e => fillRow(row, label, { error: e.message })));
      }
      const expected = el('div', 'row');
      expected.append(el('span', 'mode', 'Expected'), el('span', 'said', item.answer));
      card.append(expected);
      $('#s-results').append(card);
    }
    await Promise.all(jobs);
    btn.disabled = false;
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

  function finishChip(chip, r, level, n) {
    if (r.stopped) {                                  // cancelled by Stop: neither an answer nor a failure
      chip.className = 'chip';
      chip.textContent = '–';
      chip.title = 'Stopped before the model answered.';
      chip.setAttribute('aria-label', 'Level ' + level + ', image ' + n + ': stopped');
      return;
    }
    const what = r.error ? 'call failed' : r.correct ? 'correct' : 'wrong';
    chip.className = 'chip ' + (r.error ? 'err' : r.correct ? 'ok' : 'no');
    chip.textContent = r.error ? '!' : r.correct ? '✓' : '×';
    chip.title = r.error ? r.error : 'Expected ' + r.item.answer + ', model said ' + said(r);
    chip.setAttribute('aria-label', 'Level ' + level + ', image ' + n + ': ' + what + '. ' + chip.title);
    if (r.item) { chip.disabled = false; chip.addEventListener('click', () => showDetail(chip, r)); }
  }

  async function climb(m, fam, batch, seed, col) {
    const big = $('.big b', col), status = $('.status', col), rows = $('.rows', col);
    const maxMisses = state.meta.rule.stop_after_failed_levels;
    let passed = 0, misses = 0, topPassed = false, failedAny = false;
    for (let level = 1; level <= fam.max_level && misses < maxMisses && !state.stopAsked; level++) {
      status.textContent = 'Testing level ' + level + ' of ' + fam.max_level + '…';
      const row = el('div', 'lv'), chips = el('div', 'chips'), verdict = el('span', 'verdict');
      row.append(el('span', 'n', 'L' + level), chips, verdict);
      rows.append(row);
      const results = [];
      const tasks = Array.from({ length: batch }, (_, i) => async () => {
        const chip = el('button', 'chip wait', '·');
        chip.type = 'button'; chip.disabled = true;
        chip.setAttribute('aria-label', 'Level ' + level + ', image ' + (i + 1) + ': asking');
        chips.append(chip);
        let r;
        try {
          r = await api('ask', { family: fam.name, level, seed, index: level * 1000 + i,
            mode: 'image', with_image: true, ...m.request }, state.abort.signal);
        } catch (e) { r = { error: e.message, item: null, stopped: e.name === 'AbortError' }; }
        r.model = m.letter + ' · ' + m.name;
        results[i] = r;
        finishChip(chip, r, level, i + 1);
      });
      await pool(tasks, PARALLEL_CALLS);
      if (state.stopAsked) { verdict.textContent = 'stopped'; break; }
      const valid = results.filter(r => r && !r.error);
      if (!valid.length) {
        const first = results.find(r => r && r.error);
        verdict.textContent = 'error';
        status.textContent = 'Stopped at level ' + level + ': every call failed. ' + (first ? first.error : '');
        return;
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
    status.textContent = state.stopAsked ? 'Stopped by you. Highest level passed so far: ' + passed + '.'
      : topPassed && !failedAny ? 'Passed every level. This model did not break on this task.'
      : topPassed ? 'Reached the top: level ' + passed + ' passed, but at least one lower level failed on the way.'
      : passed === 0 ? 'Breaking point found: the model does not pass even level 1 of this task.'
      : 'Breaking point found: the model passes up to level ' + passed + ' and fails beyond it.';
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
    $('#l-start').disabled = true; $('#l-detail').hidden = true;
    $('#l-cols').replaceChildren();
    await Promise.all(models.map(m => {
      const col = el('div', 'col'), big = el('div', 'big'), status = el('p', 'status', 'Starting…');
      status.setAttribute('role', 'status');
      big.append(el('b', '', '0'), el('span', '', 'highest level passed, of ' + fam.max_level));
      col.append(title(m), big, el('div', 'rows'), status);
      $('#l-cols').append(col);
      return climb(m, fam, batch, seed, col).catch(e => { status.textContent = e.message; });
    }));
    state.ladderRunning = false;
    $('#l-start').disabled = false; stop.hidden = true;
  }

  function ladderHint() {
    const fam = family($('#l-family').value), batch = +$('#l-batch').value;
    const fewest = state.meta.rule.stop_after_failed_levels * batch;
    $('#l-hint').textContent = 'This task has ' + fam.max_level + ' levels. A run makes between ' + fewest + ' and ' +
      fam.max_level * batch + ' model calls per model, ' + PARALLEL_CALLS + ' at a time. Both models get the same images.';
  }

  // ------------------------------------------------------------------- init
  async function init() {
    try { state.meta = await api('meta'); } catch (e) { showError('#s-error', e.message); $('#s-stage').hidden = false; return; }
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
    $('#use-b').addEventListener('change', e => $('.slot[data-slot="1"]').classList.toggle('off', !e.target.checked));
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
    $('#try').addEventListener('click', async () => {     // one click: a fresh image and the checker at work
      $('#single').scrollIntoView();
      await newImage();
      await corrupt();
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
