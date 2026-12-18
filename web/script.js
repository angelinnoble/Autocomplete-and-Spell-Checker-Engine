/* One text area: live spell-check underlines + autocomplete popup at the cursor. */
const WORD_CHAR = '[\\p{L}\\p{M}\\p{Nd}]';
const WORD_RE = new RegExp(`${WORD_CHAR}+`, 'gu');

const editor = document.getElementById('editor');
const backdrop = document.getElementById('backdrop');   // draws the red underlines
const mirror = document.getElementById('mirror');       // invisible copy, used to find the cursor position
const popup = document.getElementById('popup');
const wrap = document.getElementById('edWrap');
const statusEl = document.getElementById('status');

const known = new Map();      // lower-case word -> true (ok) / false (misspelled)
let justTyped = false;        // don't underline the word still being typed
let checkTimer, popupTimer, seq = 0, active = -1;

const esc = s => s.replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;');
const matchCase = (orig, repl) =>
  orig && orig[0] !== orig[0].toLowerCase() ? repl[0].toUpperCase() + repl.slice(1) : repl;

function wordAt(pos) {                                   // whole word touching the caret
  for (const m of editor.value.matchAll(WORD_RE))
    if (m.index <= pos && pos <= m.index + m[0].length)
      return { text: m[0], start: m.index, end: m.index + m[0].length };
  return null;
}


/* ---------- red underlines ---------- */
function paint() {
  const text = editor.value, caret = editor.selectionStart;
  const typing = justTyped && document.activeElement === editor;
  let html = '', last = 0, bad = 0, total = 0;
  for (const m of text.matchAll(WORD_RE)) {
    const w = m[0], s = m.index, e = s + w.length;
    html += esc(text.slice(last, s)); total++;
    if (known.get(w.toLowerCase()) === false && !(typing && caret === e)) { html += `<mark>${esc(w)}</mark>`; bad++; }
    else html += esc(w);
    last = e;
  }
  backdrop.innerHTML = html + esc(text.slice(last)) + '\n';
  backdrop.scrollTop = editor.scrollTop;
  statusEl.textContent = `${total} word${total === 1 ? '' : 's'} · ${bad} possible misspelling${bad === 1 ? '' : 's'}`;
}

async function checkWords() {
  const unknown = [...new Set([...editor.value.matchAll(WORD_RE)].map(m => m[0].toLowerCase()))]
    .filter(w => !known.has(w));
  for (let i = 0; i < unknown.length; i += 200) {
    const chunk = unknown.slice(i, i + 200);
    try {
      const res = await fetch('/api/misspelled', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ words: chunk }) });
      const bad = new Set((await res.json()).misspelled);
      chunk.forEach(w => known.set(w, !bad.has(w)));
    } catch { statusEl.textContent = 'Could not connect to the Python server.'; return; }
  }
  paint();
}

/* ---------- popup ---------- */
const hidePopup = () => { popup.hidden = true; active = -1; seq++; };
const rows = () => [...popup.querySelectorAll('.ac-item')];
function highlight(i) { rows().forEach((r, n) => r.classList.toggle('active', n === i)); active = i; }

function placePopup(start) {                             // put the popup under the word being typed
  mirror.textContent = editor.value.slice(0, start);
  const marker = document.createElement('span'); marker.textContent = '\u200b'; mirror.appendChild(marker);
  const lh = parseFloat(getComputedStyle(editor).lineHeight) || 26;
  const x = marker.offsetLeft, y = marker.offsetTop - editor.scrollTop;          // relative to the text area
  popup.style.left = Math.max(4, Math.min(x, wrap.clientWidth - popup.offsetWidth - 8)) + 'px';
  const top = wrap.getBoundingClientRect().top + y;                              // y on screen
  const below = innerHeight - (top + lh) - 8, above = top - 8, h = popup.offsetHeight;
  popup.style.top = ((h > below && above > below) ? y - h - 4 : y + lh + 4) + 'px';   // flip up if no room
}

function renderPopup(data, word, trigger) {
  const typed = word.text.toLowerCase(), seen = new Set([typed]);
  const uniq = list => list.filter(x => !seen.has(x.word) && seen.add(x.word));
  let groups;
  if (trigger === 'click') {                       // clicked a misspelled word: fixes first
    groups = [['Did you mean?', uniq(data.corrections), 'fix'], ['Autocomplete', uniq(data.completions), 'comp']];
  } else {                                         // typing: completions first; fixes only if nothing completes
    const comps = uniq(data.completions);
    groups = [['Autocomplete', comps, 'comp'], ['Did you mean?', comps.length ? [] : uniq(data.corrections), 'fix']];
  }
  popup.replaceChildren(); let n = 0;
  groups.forEach(([title, list, kind]) => {
    if (!list.length) return;
    const h = document.createElement('div'); h.className = 'ac-group'; h.textContent = title; popup.appendChild(h);
    list.forEach(it => {
      const row = document.createElement('div'); row.className = 'ac-item'; row.setAttribute('role', 'option');
      row.dataset.word = it.word; const idx = n++;
      const w = document.createElement('span'); w.className = 'ac-word'; w.textContent = it.word;
      const meta = document.createElement('small');
      meta.textContent = kind === 'comp' ? (it.source === 'library' ? 'english' : 'dictionary') : `${it.source} · dist ${it.distance}`;
      row.append(w, meta);
      row.addEventListener('mousedown', e => { e.preventDefault(); choose(it.word); });  // keeps focus in the text area
      row.addEventListener('mouseenter', () => highlight(idx));
      popup.appendChild(row);
    });
  });
  if (!n) { hidePopup(); return; }
  popup.hidden = false; placePopup(word.start); highlight(-1);
}

async function showPopup(trigger) {
  const word = wordAt(editor.selectionStart);
  if (!word) { hidePopup(); return; }
  const mine = ++seq;
  try {
    const res = await fetch(`/api/suggest?q=${encodeURIComponent(word.text)}`);
    const data = await res.json();
    if (mine !== seq || document.activeElement !== editor) return;       // stale answer
    if (trigger === 'click' && data.valid) { hidePopup(); return; }      // only help on misspelled words
    renderPopup(data, word, trigger);
  } catch { hidePopup(); }
}

function choose(replacement) {                           // put the chosen word into the text area
  const w = wordAt(editor.selectionStart); if (!w) return;
  const text = editor.value, atEnd = w.end === text.length;
  const out = matchCase(w.text, replacement) + (atEnd ? ' ' : '');
  editor.value = text.slice(0, w.start) + out + text.slice(w.end);
  const pos = w.start + out.length;
  editor.focus(); editor.setSelectionRange(pos, pos);
  justTyped = false; hidePopup(); paint(); checkWords();
}

/* ---------- events ---------- */
editor.addEventListener('input', () => {
  justTyped = true; paint();
  clearTimeout(checkTimer); checkTimer = setTimeout(checkWords, 250);
  clearTimeout(popupTimer); popupTimer = setTimeout(() => showPopup('input'), 120);
});
editor.addEventListener('click', () => { justTyped = false; paint(); showPopup('click'); });
editor.addEventListener('scroll', () => { backdrop.scrollTop = editor.scrollTop; hidePopup(); });
editor.addEventListener('blur', () => { justTyped = false; setTimeout(hidePopup, 120); paint(); });
editor.addEventListener('keydown', e => {
  if (['ArrowLeft', 'ArrowRight', 'Home', 'End'].includes(e.key)) { justTyped = false; hidePopup(); return; }
  if (popup.hidden) return;
  const r = rows();
  if (e.key === 'ArrowDown') { e.preventDefault(); highlight((active + 1) % r.length); }
  else if (e.key === 'ArrowUp') { e.preventDefault(); highlight((active - 1 + r.length) % r.length); }
  else if ((e.key === 'Enter' || e.key === 'Tab') && active >= 0) { e.preventDefault(); choose(r[active].dataset.word); }
  else if (e.key === 'Escape') { hidePopup(); }
});
editor.addEventListener('keyup', e => { if (['ArrowLeft', 'ArrowRight', 'Home', 'End'].includes(e.key)) paint(); });

document.getElementById('clearButton').addEventListener('click', () => {
  editor.value = ''; checkResults.replaceChildren(); hidePopup(); paint(); editor.focus();
});
document.getElementById('learnButton').addEventListener('click', async () => {
  const text = editor.value.trim(); if (!text) return;
  try {
    const res = await fetch('/api/learn', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ text }) });
    const data = await res.json();
    known.clear(); await checkWords();
    statusEl.textContent += ` · ${data.message}`;
  } catch { statusEl.textContent = 'Could not connect to the Python server.'; }
});

/* ---------- "Check spelling" button: every word + clickable fixes ---------- */
const checkResults = document.getElementById('checkResults');
const escapeRegex = s => s.replace(/[.*+?^${}()|[\]\\]/g, '\\$&');

function applyFix(bad, good) {                           // replace every whole-word occurrence
  const re = new RegExp(`(?<!${WORD_CHAR})${escapeRegex(bad)}(?!${WORD_CHAR})`, 'giu');
  editor.value = editor.value.replace(re, m => matchCase(m, good));
  paint(); checkWords(); runCheck();
}

let checkRun = 0;
async function runCheck() {
  const text = editor.value.trim(), mine = ++checkRun;        // a newer click cancels older ones
  checkResults.replaceChildren();
  if (!text) { checkResults.textContent = 'Please type some text first.'; return; }
  try {
    const res = await fetch('/api/check', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ text }) });
    const data = await res.json();
    if (mine !== checkRun) return;
    checkResults.replaceChildren();
    const seen = new Set();
    const wrong = data.results.filter(r => !r.valid && !seen.has(r.word) && seen.add(r.word));   // each wrong word once
    if (!wrong.length) { checkResults.textContent = '✓ No spelling mistakes found.'; return; }
    wrong.forEach(item => {
      const chip = document.createElement('span'); chip.className = 'word-chip bad';
      const b = document.createElement('strong'); b.textContent = item.word; chip.append(b, ' → ');
      if (!item.corrections.length) chip.append('no suggestion');
      item.corrections.forEach(c => {
        const btn = document.createElement('button'); btn.type = 'button'; btn.className = 'fix-btn';
        btn.textContent = c.word; btn.title = `${c.source} · distance ${c.distance}`;
        btn.addEventListener('click', () => applyFix(item.word, c.word));
        chip.appendChild(btn);
      });
      checkResults.appendChild(chip);
    });
  } catch { checkResults.textContent = 'Could not connect to the Python server.'; }
}
document.getElementById('checkButton').addEventListener('click', runCheck);


paint();
