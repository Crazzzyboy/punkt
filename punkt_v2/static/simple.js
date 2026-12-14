'use strict';
// Простой интерфейс Пункта v2: один экран, ходит в тот же API, что и отключённый расширенный режим (app/static).
// Адреса: /api/health (режим и CSRF-токен), /api/documents (список, загрузка, удаление),
// /api/documents/{id} (разбор и история вопросов; PATCH: сторона, тип, заметки), /ask, /analyse, /cancel,
// /export (view=brief: «Мой итог»), /findings/{id} (решение и заметка по замечанию), /files/{id}/pages/{n}.png.

const ACTIVE = new Set(['queued', 'parsing', 'analyzing', 'cancelling']);
const READY = new Set(['ready', 'partial']);
const SUFFIXES = ['.pdf', '.docx', '.doc', '.odt', '.rtf', '.pages', '.txt', '.png', '.jpg', '.jpeg', '.tif', '.tiff'];
const RECENT_SHOWN = 6;
const LONG_QUOTE = 280;
// Ограничения ответа из punkt_v2/qa_graph.py: по ним видно, что модель не нашла ответа или не ответила.
const NOT_FOUND_MARK = 'Модель не нашла ответа';
const PARTIAL_MARK = 'Модель отметила недостаточность';
const MODEL_FAILED_MARK = 'Ответ модели не получен';
const HINTS = {
  employment: ['Какая зарплата?', 'Какой испытательный срок?', 'Сколько дней отпуска?',
               'Как уволиться по своему желанию?', 'Положено ли ДМС?'],
  other: ['Сколько стоит и когда платить?', 'Какой срок договора?', 'Как расторгнуть договор?',
          'Какие штрафы и неустойки?', 'Что будет при просрочке?'],
};

const $ = id => document.getElementById(id);
const state = { health: null, csrf: '', doc: null, view: 0, asking: null, showAll: false, confirmDelete: null,
                // Заметки, которые сервер ещё не принял: ключ → { docId, text, target }; сохраняемые сейчас.
                drafts: new Map(), saving: new Map(),
                autoSide: null, switching: false, attentionStale: false };

// --- Утилиты ---------------------------------------------------------------

function h(tag, attrs = {}, ...children) {
  const el = document.createElement(tag);
  for (const [key, value] of Object.entries(attrs)) {
    if (value == null || value === false) continue;
    if (key === 'class') el.className = value;
    else if (key.startsWith('on')) el.addEventListener(key.slice(2), value);
    else if (key in el && key !== 'list') el[key] = value;
    else el.setAttribute(key, value === true ? '' : value);
  }
  for (const child of children.flat()) if (child != null && child !== false) el.append(child);
  return el;
}

function plural(n, one, few, many) {
  const m10 = n % 10, m100 = n % 100;
  const word = m10 === 1 && m100 !== 11 ? one : m10 >= 2 && m10 <= 4 && (m100 < 12 || m100 > 14) ? few : many;
  return `${n} ${word}`;
}

function when(iso) {
  const date = new Date(iso);
  if (Number.isNaN(date.getTime())) return '';
  return new Intl.DateTimeFormat('ru-RU', { day: 'numeric', month: 'long', hour: '2-digit', minute: '2-digit' })
    .format(date);
}

function where(clause, page) {
  return [clause ? `п. ${clause}` : '', page ? `стр. ${page}` : ''].filter(Boolean).join(', ');
}

function errorText(body, status) {
  const detail = body && body.detail;
  if (typeof detail === 'string') return detail;
  if (detail && typeof detail.message === 'string') return detail.message;
  if (status === 413) return 'Файл слишком большой.';
  return 'Сервер Пункта не ответил. Проверьте, что окно запуска не закрыто, и попробуйте ещё раз.';
}

class ApiError extends Error {
  constructor(message, status, code) { super(message); this.status = status; this.code = code; }
}

async function loadHealth() {
  const response = await fetch('/api/health', { cache: 'no-store' });
  state.health = await response.json();
  state.csrf = state.health.csrf_token || '';
  renderMode();
}

async function api(path, { method = 'GET', json, form } = {}, retried = false) {
  const headers = {};
  let body;
  if (method !== 'GET') headers['x-csrf-token'] = state.csrf;
  if (json !== undefined) { headers['content-type'] = 'application/json'; body = JSON.stringify(json); }
  if (form) body = form;
  let response;
  try {
    response = await fetch(path, { method, headers, body, cache: 'no-store' });
  } catch {
    throw new ApiError(errorText(null, 0), 0, 'network');
  }
  const data = await response.json().catch(() => null);
  if (response.ok) return data;
  const code = data && data.detail && data.detail.code || data && data.code;
  if (response.status === 403 && code === 'csrf' && !retried) {
    // Сервер перезапускали: берём новый токен и повторяем один раз.
    await loadHealth();
    return api(path, { method, json, form }, true);
  }
  throw new ApiError(errorText(data, response.status), response.status, code);
}

// --- Режим работы ------------------------------------------------------------

function renderMode() {
  const health = state.health, el = $('mode');
  if (!health) { el.textContent = 'Сервер не отвечает'; return; }
  const live = health.mode === 'llm' && health.model_available;
  el.classList.toggle('live', live);
  el.textContent = live
    ? (health.local_only ? `С моделью ${health.model}, всё на компьютере` : `С моделью ${health.model} (облако)`)
    : 'Без модели, всё на компьютере';
  el.title = live ? (health.local_only ? '' : health.cloud_any_document
      ? 'Договор отправляется в облачную модель целиком.'
      : 'В облачную модель уходят только открытые договоры и разрешённые владельцем.') : health.mode === 'llm'
    ? 'Модель не запущена. Пункт показывает подходящие места из договора без пересказа.'
    : 'Пункт показывает подходящие места из договора без пересказа.';
}

// --- Маршрут: #d=<id> открывает договор, пусто: главная ------------------------

function route(initial = false) {
  const match = location.hash.match(/^#d=([a-f0-9]{32})$/);
  state.view += 1;
  // Окно места и объявление «Ответ готов.» относятся к прошлому договору: при переходе
  // (в том числе кнопкой «Назад» браузера, когда окно открыто) их не оставляем.
  if ($('viewer').open) $('viewer').close();
  $('answer-live').textContent = '';
  if (match) openDocument(match[1], initial);
  else showHome(initial);
}

// --- Главная -----------------------------------------------------------------

function showHome(initial) {
  state.doc = null;
  $('doc').hidden = true;
  $('home').hidden = false;
  document.title = 'Пункт';
  if (!initial) $('home-title').focus();
  loadRecent();
}

async function loadRecent() {
  const view = state.view;
  let documents;
  try {
    documents = (await api('/api/documents')).documents || [];
  } catch (error) {
    if (view === state.view) setUploadStatus(error.message, true);
    return;
  }
  if (view !== state.view) return;
  documents.sort((a, b) => String(b.created_at).localeCompare(String(a.created_at)));
  renderRecent(documents);
}

function recentState(doc) {
  if (ACTIVE.has(doc.status)) return 'Разбирается…';
  if (doc.status === 'error') return 'Не удалось разобрать';
  if (doc.status === 'cancelled') return 'Разбор остановлен';
  return '';
}

function renderRecent(documents) {
  const list = $('recent-list'), more = $('recent-more');
  $('recent').hidden = documents.length === 0;
  const shown = state.showAll ? documents : documents.slice(0, RECENT_SHOWN);
  list.replaceChildren(...shown.map(doc => recentItem(doc, documents)));
  more.hidden = documents.length <= RECENT_SHOWN;
  more.textContent = state.showAll ? 'Показать меньше' : `Показать все (${documents.length})`;
  more.onclick = () => { state.showAll = !state.showAll; renderRecent(documents); };
}

function recentItem(doc, documents) {
  const note = recentState(doc);
  const title = h('a', { href: `#d=${doc.id}` }, doc.title || 'Договор', note ? h('span', { class: 'recent-state' }, note) : null);
  const item = h('li', {}, title, h('span', { class: 'recent-date' }, when(doc.created_at)));
  if (state.confirmDelete === doc.id) {
    const message = h('span', { role: 'status' });
    const yes = h('button', { type: 'button', class: 'link danger', onclick: async () => {
      yes.disabled = true;
      try {
        await api(`/api/documents/${doc.id}`, { method: 'DELETE' });
        state.confirmDelete = null;
        loadRecent();
      } catch (error) {
        yes.disabled = false;
        message.textContent = error.status === 409 ? 'Договор ещё разбирается. Удалите его после разбора.' : error.message;
      }
    } }, 'Да, удалить');
    const no = h('button', { type: 'button', class: 'link quiet', onclick: () => {
      state.confirmDelete = null; renderRecent(documents);
      $('recent-list').querySelector(`[data-delete="${doc.id}"]`)?.focus();
    } }, 'Отмена');
    item.append(h('span'), h('div', { class: 'recent-confirm' },
      h('span', {}, `Удалить «${doc.title || 'договор'}» вместе с вопросами?`), yes, no, message));
    queueMicrotask(() => yes.focus());
  } else {
    item.append(h('button', { type: 'button', class: 'link quiet', 'data-delete': doc.id,
      'aria-label': `Удалить «${doc.title || 'договор'}»`,
      onclick: () => { state.confirmDelete = doc.id; renderRecent(documents); } }, 'Удалить'));
  }
  return item;
}

// --- Загрузка ----------------------------------------------------------------

function setUploadStatus(text, error = false) {
  const el = $('upload-status');
  el.textContent = text;
  el.classList.toggle('error', error);
}

function checkFiles(files) {
  const maxMb = state.health?.limits?.max_file_mb, maxFiles = state.health?.limits?.max_files;
  if (maxFiles && files.length > maxFiles) return `Можно загрузить не больше ${plural(maxFiles, 'файла', 'файлов', 'файлов')} за раз.`;
  for (const file of files) {
    const name = file.name.toLowerCase();
    if (!SUFFIXES.some(suffix => name.endsWith(suffix))) return `Файл «${file.name}» Пункт не читает. Подойдут PDF, DOCX, скан или фото, Pages, ODT, RTF, DOC, TXT.`;
    if (maxMb && file.size > maxMb * 1024 * 1024) return `Файл «${file.name}» больше ${maxMb} МБ. Сожмите его или разделите на части.`;
    if (file.size === 0) return `Файл «${file.name}» пустой.`;
  }
  return '';
}

async function upload(fileList) {
  const files = [...fileList];
  if (!files.length) return;
  const problem = checkFiles(files);
  if (problem) { setUploadStatus(problem, true); return; }
  const form = new FormData();
  for (const file of files) form.append('files', file, file.name);
  form.append('profile', 'auto');
  form.append('party', 'neutral');
  const drop = $('drop');
  drop.classList.add('busy');
  $('pick').disabled = true;
  setUploadStatus(files.length === 1 ? `Загружаем «${files[0].name}»…` : `Загружаем ${plural(files.length, 'файл', 'файла', 'файлов')}…`);
  try {
    const doc = await api('/api/documents', { method: 'POST', form });
    setUploadStatus('');
    setAutoSide(doc.id, true);
    location.hash = `#d=${doc.id}`;
  } catch (error) {
    setUploadStatus(error.message, true);
  } finally {
    drop.classList.remove('busy');
    $('pick').disabled = false;
    $('file').value = '';
  }
}

function setupUpload() {
  const drop = $('drop'), input = $('file');
  $('pick').addEventListener('click', () => input.click());
  input.addEventListener('change', () => upload(input.files));
  // Файл, брошенный мимо зоны, браузер открыл бы вместо Пункта: гасим это на всей странице.
  for (const type of ['dragover', 'drop']) window.addEventListener(type, event => event.preventDefault());
  drop.addEventListener('dragenter', () => drop.classList.add('over'));
  drop.addEventListener('dragover', event => { event.preventDefault(); drop.classList.add('over'); });
  drop.addEventListener('dragleave', event => { if (!drop.contains(event.relatedTarget)) drop.classList.remove('over'); });
  drop.addEventListener('drop', event => {
    event.preventDefault();
    drop.classList.remove('over');
    if (!$('home').hidden) upload(event.dataTransfer.files);
  });
}

// --- Открытый договор --------------------------------------------------------

async function openDocument(id, initial) {
  const view = state.view;
  $('home').hidden = true;
  $('doc').hidden = false;
  if (state.doc?.id !== id) {
    state.doc = null;
    $('doc-title').textContent = 'Открываем договор…';
    for (const name of ['doc-meta', 'progress', 'answers', 'ask-error', 'summary-body', 'attention-body', 'ocr-review-slot',
                        'context-error', 'downloads-error']) $(name).replaceChildren();
    $('question').value = '';
    $('notes').value = '';
    $('notes-box').open = false;
  }
  if (!initial) $('doc-title').focus();
  let doc;
  try {
    doc = await api(`/api/documents/${id}`);
  } catch (error) {
    if (view !== state.view) return;
    $('doc-title').textContent = error.status === 404 ? 'Договор не найден' : 'Договор не открылся';
    $('progress').replaceChildren(h('p', {}, error.status === 404 ? 'Возможно, его удалили. Вернитесь к списку и выберите другой.' : error.message));
    for (const name of ['downloads', 'downloads-note', 'context', 'ocr', 'summary', 'attention', 'notes-box', 'ask']) $(name).hidden = true;
    return;
  }
  if (view !== state.view) return;
  const switched = await autoSide(doc);
  if (view !== state.view) return;
  state.doc = switched || doc;
  doc = state.doc;
  if (doc.notes) $('notes-box').open = true;
  renderDocument();
  if (ACTIVE.has(doc.status)) setTimeout(() => poll(view), 900);
  else if (fieldsPending(doc)) setTimeout(() => pollFields(view), FIELDS_POLL_MS);
}

async function poll(view) {
  if (view !== state.view || !state.doc) return;
  try {
    let doc = await api(`/api/documents/${state.doc.id}`);
    if (view !== state.view) return;
    const switched = await autoSide(doc);
    if (view !== state.view) return;
    state.doc = doc = switched || doc;
    renderDocument();
    if (switched) $('answer-live').textContent = 'Тип договора определён, выбрана сторона. Разбираем для неё.';
    if (!ACTIVE.has(doc.status)) {
      $('answer-live').textContent = READY.has(doc.status) ? 'Договор разобран. Можно задавать вопросы.' : 'Разбор не удался.';
      if (fieldsPending(doc)) setTimeout(() => pollFields(view), FIELDS_POLL_MS);
      return;
    }
  } catch { /* сеть моргнула: попробуем ещё раз */ }
  setTimeout(() => poll(view), 900);
}

// Договор уже разобран, модель уточняет условия (минуты на ноутбуке): опрашиваем реже и обновляем
// только «Главное в договоре», чтобы не мешать вопросу, который человек в это время пишет или задаёт.
const FIELDS_POLL_MS = 3000;

async function pollFields(view) {
  if (view !== state.view || !state.doc) return;
  try {
    const doc = await api(`/api/documents/${state.doc.id}`);
    if (view !== state.view || doc.id !== state.doc.id) return;
    if (ACTIVE.has(doc.status)) { state.doc = doc; renderDocument(); setTimeout(() => poll(view), 900); return; }
    Object.assign(state.doc, { fields: doc.fields, brief: doc.brief, analysis: doc.analysis, findings: doc.findings,
                               spans: doc.spans, status: doc.status });
    const ready = READY.has(doc.status) && doc.spans.length > 0;
    renderSummary(state.doc, ready);
    renderAttention(state.doc, ready);
    if (!fieldsPending(doc)) {
      $('answer-live').textContent = 'Условия и замечания обновлены.';
      return;
    }
  } catch { /* сеть моргнула: попробуем ещё раз */ }
  setTimeout(() => pollFields(view), FIELDS_POLL_MS);
}

function renderDocument() {
  const doc = state.doc;
  const ready = READY.has(doc.status) && doc.spans.length > 0;
  document.title = `${doc.title} · Пункт`;
  $('doc-title').textContent = doc.title || 'Договор';
  const pages = doc.files.reduce((sum, f) => sum + (f.pages || 0), 0);
  $('doc-meta').textContent = [
    doc.files.length > 1 ? plural(doc.files.length, 'файл', 'файла', 'файлов') : '',
    pages ? plural(pages, 'страница', 'страницы', 'страниц') : '',
  ].filter(Boolean).join(', ');
  // «Мой итог» (view=brief) и полный отчёт: пока идёт разбор, сервер выгрузку не даёт.
  $('downloads').hidden = $('downloads-note').hidden = !ready;
  $('download-brief').href = `/api/documents/${doc.id}/export?view=brief&format=docx`;
  $('download-full').href = `/api/documents/${doc.id}/export?format=docx`;
  renderContext(doc);
  renderProgress(doc);
  renderOcr(doc);
  renderSummary(doc, ready);
  renderAttention(doc, ready);
  renderNotes(doc, ready);
  renderAsk(doc, ready);
  renderAnswers(doc);
}

function renderProgress(doc) {
  const box = $('progress');
  if (ACTIVE.has(doc.status)) {
    const { done = 0, total = 1 } = doc.progress || {};
    const known = total > 1;
    const share = known ? Math.min(100, Math.round(done / total * 100)) : 0;
    const label = doc.status === 'queued' ? 'Договор в очереди на разбор' : doc.status === 'cancelling' ? 'Останавливаем разбор' : 'Разбираем договор';
    // Остановить разбор (POST /cancel): долгий скан или не тот файл.
    const stop = doc.status === 'cancelling' ? null : h('button', { type: 'button', class: 'link', 'data-key': 'stop',
      onclick: () => cancelAnalysis(doc.id) }, 'Остановить разбор');
    keepFocus(box, () => box.replaceChildren(
      h('p', { class: 'progress-label' }, label),
      h('p', { class: 'progress-note' }, [doc.stage, known ? `${done} из ${total}` : ''].filter(Boolean).join(': ')),
      h('div', { class: `bar${known ? '' : ' indeterminate'}`, role: 'progressbar', 'aria-label': 'Ход разбора',
                 'aria-valuemin': 0, 'aria-valuemax': 100, 'aria-valuenow': known ? share : null },
        h('span', { style: `width:${share}%` })),
      h('p', { class: 'progress-note' }, 'Обычно это занимает от 5 до 20 секунд, сканы дольше. ', stop)));
    return;
  }
  if (doc.status === 'error' || doc.status === 'cancelled') {
    const retry = h('button', { type: 'button', class: 'button', onclick: async () => {
      retry.disabled = true;
      try { await api(`/api/documents/${doc.id}/analyse`, { method: 'POST' }); route(); }
      catch (error) { retry.disabled = false; box.append(h('p', { class: 'problem' }, error.message)); }
    } }, 'Повторить разбор');
    box.replaceChildren(
      h('p', { class: 'problem' }, doc.status === 'cancelled' ? 'Разбор остановлен' : 'Не удалось разобрать договор'),
      doc.stage ? h('p', {}, doc.stage) : null,
      retry, ' ', h('a', { class: 'button', href: '#' }, 'Загрузить другой файл'));
    return;
  }
  box.replaceChildren();
}

// Скан: одна строка-предупреждение. Кнопка «Я проверил распознанный текст» появляется, если есть
// фрагменты с неуверенным распознаванием (quality=needs_review) и человек их ещё не подтвердил.
// Подтверждение идёт в POST /api/documents/{id}/ocr-review (маршрут задачи #36); пока его нет, сервер
// отвечает 501 и мы пишем, что подтверждение появится позже.
function renderOcr(doc) {
  const scanned = doc.files.some(f => (f.ocr_pages || []).length > 0);
  $('ocr').hidden = !scanned || !READY.has(doc.status);
  if ($('ocr').hidden) return;
  const doubtful = doc.spans.filter(s => s.quality === 'needs_review' && !s.text_reviewed);
  $('ocr-text').textContent = doubtful.length
    ? `Текст распознан со скана. Неуверенно распознано фрагментов: ${doubtful.length}. Сверьте цифры, даты и суммы с оригиналом.`
    : 'Текст распознан со скана. Сверьте цифры, даты и суммы в цитатах с оригиналом.';
  const slot = $('ocr-review-slot');
  if (!doubtful.length) { slot.replaceChildren(); return; }
  const note = h('span', { class: 'ocr-note', role: 'status' });
  const confirm = h('button', { type: 'button', class: 'button', onclick: () => confirmOcr(doc, confirm, note) },
    'Я проверил распознанный текст');
  const original = doc.files.find(f => (f.ocr_pages || []).length);
  slot.replaceChildren(confirm,
    original ? h('a', { href: `/api/documents/${doc.id}/files/${original.id}/original`, download: '' }, 'Скачать оригинал') : null,
    note);
}

async function confirmOcr(doc, button, note) {
  button.disabled = true;
  try {
    state.doc = await api(`/api/documents/${doc.id}/ocr-review`, { method: 'POST', json: { source_revision: doc.source_revision } });
    renderDocument();
    $('answer-live').textContent = 'Распознанный текст подтверждён.';
  } catch (error) {
    button.disabled = false;
    note.textContent = error.status === 501 ? 'Подтверждение текста появится в следующем обновлении.' : error.message;
  }
}

// Условие, проверенное моделью (doc.fields[].fill, punkt_v2/fields.py:to_document_fields): подпись для людей.
const FILL_LABELS = {
  present: 'Найдено', blank: 'В шаблоне не заполнено', absent: 'В договоре нет',
  conflict: 'Есть противоречие', unclear: 'Неясно',
};

// Как показать одно условие сводки. brief: строка brief.highlights, source: то же условие в doc.fields
// (там отметки модели), spans: фрагменты по id. Возвращает подпись статуса, текст, кто нашёл и пояснение.
function termView(brief, source, spans) {
  const fill = source?.fill;
  const text = brief.excerpt || brief.value;
  if (!fill) {
    // Модель условие не проверяла: как раньше, плюс пометка «нашли правила», если модель уточняла другие.
    return { status: brief.detail && brief.status !== 'found' ? brief.detail : '', text: text || 'Не найдено в тексте',
             quiet: !text, by: source?.found_by === 'rules' ? 'нашли правила' : '', note: '' };
  }
  if (fill === 'unclear') {
    return { status: FILL_LABELS.unclear, text: text || 'Не найдено в тексте', quiet: !text, by: 'нашли правила',
             note: 'Модель не подтвердила это условие, ниже то, что нашли правила. Проверьте по тексту договора.' };
  }
  if (fill === 'blank') {
    // Сам пункт с пропуском показывает, что именно не заполнено.
    const gap = (brief.source_ids || []).map(id => spans.get(id)).find(Boolean);
    return { status: FILL_LABELS.blank, text: gap ? gap.text : text, quiet: false, by: 'нашла модель', note: source.note || '' };
  }
  if (fill === 'absent') {
    return { status: FILL_LABELS.absent, text: 'В тексте договора такого условия не нашлось.', quiet: true,
             by: 'проверила модель', note: source.note || '' };
  }
  return { status: FILL_LABELS[fill] || '', text, quiet: false, by: 'нашла модель', note: source.note || '' };
}

// Строка над условиями о шаге модели (analysis.fields_model из punkt_v2/jobs.py). Пусто: говорить нечего.
function fieldsNote(analysis) {
  const step = analysis?.fields_model;
  if (!step) return '';
  if (step.state === 'pending') return 'Модель уточняет условия. Пока показано то, что нашли правила.';
  if (step.state === 'skipped') return 'Этот договор не отправляется в облачную модель: условия нашли правила.';
  if (step.state === 'failed' || step.state === 'interrupted') return 'Модель не смогла уточнить условия: показано то, что нашли правила.';
  if (step.reason === 'timeout') return 'Модель не успела проверить все условия: часть показана по правилам.';
  return '';
}

// Идёт ли ещё шаг модели после разбора: условия (fields_model) или риски (risks_model).
function fieldsPending(doc) {
  const analysis = doc?.analysis || {};
  return analysis.fields_model?.state === 'pending' || analysis.risks_model?.state === 'pending';
}

const SEVERITY_LABELS = { high: 'Важно', medium: 'Стоит уточнить', low: 'Мелочь' };

// Как показать одно замечание (doc.findings, punkt_v2/risks.py:to_document_findings). Модель: почему важно,
// вопрос контрагенту, правовая опора из кода. Правила: как раньше; «нашли правила», если модель тоже проверяла.
function findingView(finding) {
  if (finding.found_by === 'model') {
    return { status: SEVERITY_LABELS[finding.severity] || '', why: finding.explanation || '',
             question: finding.action || '', basis: finding.legal_basis || '', by: 'нашла модель' };
  }
  return { status: '', why: finding.explanation || '', question: '', basis: '',
           by: finding.found_by === 'rules' ? 'нашли правила' : '' };
}

// Строка над замечаниями о шаге рисков (analysis.risks_model из punkt_v2/jobs.py). Пусто: говорить нечего.
function risksNote(analysis) {
  const step = analysis?.risks_model;
  if (!step) return '';
  if (step.state === 'pending') return 'Модель проверяет риски по списку тем. Пока показаны замечания правил.';
  if (step.state === 'skipped' && step.reason === 'cloud_not_allowed') return 'Этот договор не отправляется в облачную модель: замечания нашли правила.';
  if (step.state === 'skipped') return '';
  if (step.state === 'failed' || step.state === 'interrupted') return 'Модель не смогла проверить риски: показаны замечания правил.';
  if (step.reason === 'timeout') return 'Модель не успела проверить все темы рисков.';
  if (!step.risk_count) return `Модель проверила ${plural(step.topics || 0, 'тему', 'темы', 'тем')} рисков и не нашла замечаний.`;
  return '';
}

// Главное в договоре: ключевые условия (сначала правила, затем модель). Свёрнуто по умолчанию.
function renderSummary(doc, ready) {
  const highlights = ready ? (doc.brief?.highlights || []) : [];
  $('summary').hidden = !highlights.length;
  if ($('summary').hidden) return;
  const spans = new Map(doc.spans.map(s => [s.id, s]));
  const fields = new Map((doc.fields || []).map(f => [f.key, f]));
  const body = $('summary-body');
  const note = fieldsNote(doc.analysis);
  keepFocus(body, () => body.replaceChildren(
    note ? h('p', { class: 'term-note', role: 'status' }, note) : null,
    h('dl', { class: 'terms' }, highlights.map(field => {
      const view = termView(field, fields.get(field.key), spans);
      return h('div', { class: 'term' },
        h('dt', {}, field.label, view.status ? h('span', { class: 'term-status' }, view.status) : null),
        h('dd', {}, view.quiet ? h('span', { class: 'term-ref' }, view.text) : clampable(view.text, 'term-text'),
          refLine(view.quiet ? [] : field.source_ids, view.by, spans, `term:${field.key}`),
          view.note ? h('p', { class: 'term-note' }, view.note) : null));
    }))));
}

// Строка «п. 4.3, стр. 2 · нашла модель» и кнопка «Показать в договоре». key: для возврата фокуса.
function refLine(ids, by, spans, key) {
  const found = (ids || []).map(id => spans.get(id)).filter(Boolean);
  const line = [[...new Set(found.map(s => where(s.clause, s.page)).filter(Boolean))].slice(0, 2).join('; '), by]
    .filter(Boolean).join(' · ');
  if (!line && !found.length) return null;
  return h('div', { class: 'term-ref' }, line, found.length ? showButton(found.map(s => s.id), key) : null);
}

function showButton(ids, key) {
  return h('button', { type: 'button', class: 'link show', 'data-key': `show:${key}`,
                       onclick: () => showSource(ids) }, 'Показать в договоре');
}

// Замечание правил, которое модель подтвердила своим (superseded_by), второй раз не показываем
// (и в «Моём итоге» его нет, app/brief.py).
function visibleFindings(doc) {
  return (doc.findings || []).filter(f => !f.superseded_by);
}

// На что обратить внимание: замечания с вопросом контрагенту и вашим решением.
function renderAttention(doc, ready) {
  const findings = ready ? visibleFindings(doc) : [];
  const note = ready ? risksNote(doc.analysis) : '';
  $('attention').hidden = !findings.length && !note;
  if ($('attention').hidden) return;
  const body = $('attention-body');
  // Человек пишет заметку: не перерисовываем под ним, догоним, когда он выйдет из поля.
  if (document.activeElement?.tagName === 'TEXTAREA' && body.contains(document.activeElement)) {
    state.attentionStale = true;
    return;
  }
  state.attentionStale = false;
  const decided = findings.filter(f => f.status && f.status !== 'open').length;
  $('attention-title').textContent = findings.length
    ? `На что обратить внимание: ${plural(findings.length, 'замечание', 'замечания', 'замечаний')}`
      + (decided ? `, решение есть по ${decided}` : '')
    : 'На что обратить внимание';
  const spans = new Map(doc.spans.map(s => [s.id, s]));
  keepFocus(body, () => body.replaceChildren(
    note ? h('p', { class: 'term-note', role: 'status' }, note) : null,
    h('div', { class: 'terms' }, findings.map(finding => findingCard(doc, finding, spans)))));
}

function findingCard(doc, finding, spans) {
  const view = findingView(finding);
  return h('article', { class: 'finding' },
    h('h3', { class: 'finding-title' }, finding.title, view.status ? h('span', { class: 'term-status' }, view.status) : null),
    view.why ? h('p', {}, view.why) : null,
    view.question ? h('p', { class: 'finding-ask' }, h('span', { class: 'finding-ask-label' }, 'Спросите контрагента: '), view.question) : null,
    refLine(finding.source_ids, view.by, spans, `finding:${finding.id}`),
    view.basis ? h('p', { class: 'term-note' }, 'Что говорит закон: ', view.basis) : null,
    decisionBlock(doc, finding));
}

// Переносы строк из PDF и DOCX внутри предложения убираем; новая строка остаётся перед номером пункта и пунктом списка.
function tidy(text) {
  return String(text).replace(/[ \t]*\n(?!\s*(?:\d+\.\d+(?:\.\d+)*\.?\s|\d+[.)]\s|[-–•]))[ \t]*/g, ' ');
}

function clampable(raw, className) {
  const text = tidy(raw);
  const para = h('p', { class: className }, text);
  if (text.length <= LONG_QUOTE) return para;
  para.classList.add('clamped');
  const toggle = h('button', { type: 'button', class: 'link', 'aria-expanded': 'false', onclick: () => {
    const open = para.classList.toggle('clamped') === false;
    toggle.setAttribute('aria-expanded', String(open));
    toggle.textContent = open ? 'Свернуть' : 'Показать полностью';
  } }, 'Показать полностью');
  return h('div', {}, para, toggle);
}

// --- Вопрос и ответы ---------------------------------------------------------

function renderAsk(doc, ready) {
  $('ask').hidden = !ready;
  if (!ready) return;
  const busy = state.asking === doc.id;
  $('question').disabled = busy;
  $('ask-button').disabled = busy;
  const hints = HINTS[doc.profile === 'employment' ? 'employment' : 'other'];
  $('hints').replaceChildren(...hints.map(text =>
    h('button', { type: 'button', class: 'hint', disabled: busy, onclick: () => { $('question').value = text; ask(); } }, text)));
}

async function ask() {
  const doc = state.doc, input = $('question');
  const question = input.value.trim();
  $('ask-error').textContent = '';
  if (!doc || state.asking) return;
  if (question.length < 2) { $('ask-error').textContent = 'Напишите вопрос, хотя бы пару слов.'; input.focus(); return; }
  state.asking = doc.id;
  renderAsk(doc, true);
  renderAnswers(doc, question);
  $('answer-live').textContent = 'Ищем ответ в договоре.';
  try {
    const answer = await api(`/api/documents/${doc.id}/ask`, { method: 'POST', json: { question } });
    if (state.doc?.id === doc.id) {
      state.doc.messages = [...(state.doc.messages || []), answer];
      input.value = '';
      $('answer-live').textContent = 'Ответ готов.';
    }
  } catch (error) {
    if (state.doc?.id === doc.id) $('ask-error').textContent = error.message;
  } finally {
    state.asking = null;
    if (state.doc?.id === doc.id) {
      renderAsk(state.doc, true);
      renderAnswers(state.doc);
      input.focus();
    }
  }
}

function renderAnswers(doc, pending) {
  const box = $('answers');
  const items = [...(doc.messages || [])].reverse().map(answerItem);
  if (pending) items.unshift(h('article', { class: 'answer pending', 'aria-busy': 'true' },
    h('h3', {}, pending), h('p', { class: 'verdict' }, 'Ищем ответ в договоре…')));
  box.replaceChildren(...items);
}

function answerItem(message) {
  const limits = message.limitations || [];
  const has = mark => limits.some(text => text.includes(mark));
  const notFound = has(NOT_FOUND_MARK);
  const multiFile = (state.doc?.files || []).length > 1;
  const article = h('article', { class: 'answer' }, h('h3', {}, message.question || 'Вопрос'));
  if (notFound) {
    article.append(h('p', { class: 'verdict none' }, 'В договоре этого нет.'),
      h('p', { class: 'verdict-note' }, 'Модель не нашла ответа. Ниже ближайшие места, проверьте их сами.'));
  } else if (message.mode === 'llm') {
    article.append(h('p', { class: 'answer-text' }, message.answer || ''));
    if (has(PARTIAL_MARK)) article.append(h('p', { class: 'answer-note' }, 'Ответ неполный: проверьте цитаты ниже.'));
  } else {
    article.append(h('p', { class: 'verdict' }, 'Подходящие места в договоре'));
    if (has(MODEL_FAILED_MARK) && state.health?.model_available)
      article.append(h('p', { class: 'answer-note' }, 'Модель не дала проверенного ответа, поэтому показаны сами места из договора.'));
  }
  const citations = message.citations || [];
  if (citations.length) {
    article.append(h('ul', { class: 'quotes' }, citations.map(c =>
      h('li', { class: 'quote' },
        h('div', { class: 'quote-where' },
          c.clause ? h('span', { class: 'quote-clause' }, `п. ${c.clause}`) : null,
          c.page ? h('span', { class: 'quote-page' }, `стр. ${c.page}`) : null,
          multiFile && c.file_name ? h('span', { class: 'quote-file' }, c.file_name) : null),
        h('div', { class: 'quote-body' }, clampable(c.text || '', 'quote-text'),
          state.doc?.spans.some(s => s.id === c.source_id) ? showButton([c.source_id], `answer:${message.id}:${c.source_id}`) : null)))));
  } else if (!notFound) {
    article.append(h('p', { class: 'answer-note' }, 'Подходящих мест в договоре не нашлось. Попробуйте спросить другими словами.'));
  }
  return article;
}

// --- Чью сторону читаем и тип договора ------------------------------------------------
// Стороны по типу договора (app/config.py: PROFILES, PARTIES). Первая сторона: выбор по умолчанию.
// От стороны зависят замечания и вопрос контрагенту (punkt_v2/risks.py, PARTY_LABELS).
const SIDES = {
  employment: [['employee', 'Работник'], ['employer', 'Работодатель']],
  services: [['client', 'Заказчик'], ['provider', 'Исполнитель']],
  supply: [['buyer', 'Покупатель'], ['seller', 'Продавец']],
  lease: [['tenant', 'Арендатор'], ['landlord', 'Арендодатель']],
};
const BOTH_SIDES = ['neutral', 'Обе стороны'];
const PARTY_NAMES = Object.fromEntries([...Object.values(SIDES).flat(), BOTH_SIDES]);
const PROFILE_NAMES = { employment: 'Трудовой договор', services: 'Услуги или подряд', supply: 'Поставка или купля-продажа',
                        lease: 'Аренда', other: 'Другой договор' };
const AUTO_SIDE_KEY = 'punkt.autoSide';

// Кнопки «Я читаю как» для типа договора; сторона из другого типа (выбрана в /classic) тоже видна.
function sidesFor(profile, current) {
  const sides = SIDES[profile] ? [...SIDES[profile], BOTH_SIDES] : [BOTH_SIDES];
  return current && !sides.some(([value]) => value === current) && PARTY_NAMES[current]
    ? [[current, PARTY_NAMES[current]], ...sides] : sides;
}

function defaultParty(profile) {
  return SIDES[profile]?.[0][0] || 'neutral';
}

// Договор загружен здесь со стороной «обе», тип ещё не известен. Когда разбор определит тип, сторону
// выберем сами (работник, заказчик…), один раз. Список в localStorage: переживает перезагрузку страницы.
function autoSideIds() {
  try { return new Set(JSON.parse(localStorage.getItem(AUTO_SIDE_KEY) || '[]')); } catch { return new Set(); }
}

function setAutoSide(id, on) {
  const ids = autoSideIds();
  if (on) ids.add(id); else ids.delete(id);
  try { localStorage.setItem(AUTO_SIDE_KEY, JSON.stringify([...ids].slice(-50))); } catch { /* без памяти: сторона останется «обе» */ }
}

// Какую сторону поставить договору сам Пункт: только после разбора, только если человек её не выбирал.
function autoParty(doc, wanted) {
  if (!wanted || !READY.has(doc.status) || doc.party !== 'neutral') return '';
  const party = defaultParty(doc.profile);
  return party === 'neutral' ? '' : party;
}

async function autoSide(doc) {
  const wanted = autoSideIds().has(doc.id);
  if (!wanted || ACTIVE.has(doc.status)) return null;
  setAutoSide(doc.id, false);
  const party = autoParty(doc, wanted);
  if (!party) return null;
  try {
    const updated = await api(`/api/documents/${doc.id}`, { method: 'PATCH', json: contextBody(doc, { party }) });
    state.autoSide = doc.id;
    return updated;
  } catch {
    return null;  // сторону уже поменяли в другом окне: остаётся та, что есть
  }
}

// Тело PATCH для смены стороны или типа: только изменённые поля и их токены, как в /classic.
// Новый тип без своей стороны у человека: сторона по умолчанию для этого типа. Ничего не меняется: null.
function contextBody(doc, patch) {
  const next = { ...patch };
  if (next.profile && !next.party) {
    next.party = SIDES[next.profile]?.some(([value]) => value === doc.party) ? doc.party : defaultParty(next.profile);
  }
  const changed = Object.keys(next).filter(key => next[key] !== doc[key]);
  if (!changed.length) return null;
  const body = Object.fromEntries(changed.map(key => [key, next[key]]));
  const tokens = changed.map(key => [key, doc.edit_tokens?.[key]]);
  if (tokens.every(([, token]) => token)) body.expected = Object.fromEntries(tokens);
  return body;
}

function renderContext(doc) {
  const box = $('context');
  box.hidden = doc.profile === 'auto' || !(READY.has(doc.status) || ACTIVE.has(doc.status));
  if (box.hidden) return;
  const busy = ACTIVE.has(doc.status) || state.switching;
  const sides = sidesFor(doc.profile, doc.party);
  // Кнопки не отключаем (disabled снимает фокус с клавиатуры): aria-disabled и проверка в changeContext.
  const options = $('side-options');
  keepFocus(options, () => options.replaceChildren(...sides.map(([value, label]) => h('button', {
    type: 'button', class: 'choice', 'data-key': `side:${value}`, 'aria-pressed': String(doc.party === value),
    'aria-disabled': busy ? 'true' : null, onclick: () => changeContext({ party: value }) }, label))));
  $('sides-label').parentElement.hidden = sides.length < 2;
  const name = (PARTY_NAMES[doc.party] || '').toLowerCase();
  const work = (doc.messages || []).length || visibleFindings(doc).some(f => f.status && f.status !== 'open');
  $('context-note').textContent = [
    state.autoSide === doc.id && name ? `Пункт выбрал сторону по типу договора: ${name}. Если вы на другой стороне, нажмите её.`
      : sides.length > 1 ? 'Замечания и вопросы контрагенту подобраны для выбранной стороны.'
      : 'Для этого типа договора замечания общие, без выбора стороны.',
    work ? 'Если сменить сторону или тип, договор разберётся заново: ответы на вопросы и решения по замечаниям сбросятся, заметки останутся.' : '',
  ].filter(Boolean).join(' ');
  $('type-summary').textContent = `Тип договора: ${(PROFILE_NAMES[doc.profile] || PROFILE_NAMES.other).toLowerCase()}. Изменить`;
  const select = $('profile');
  if (document.activeElement !== select) {
    select.replaceChildren(...Object.entries(PROFILE_NAMES).map(([value, label]) =>
      h('option', { value, selected: value === doc.profile }, label)));
  }
  $('profile-apply').setAttribute('aria-disabled', String(busy));
}

// Смена стороны или типа: PATCH с токенами; сервер сам ставит разбор заново (punkt_v2/api.py: patch_document).
async function changeContext(patch) {
  const doc = state.doc;
  if (!doc || state.switching) return;
  if (ACTIVE.has(doc.status)) { $('context-error').textContent = 'Дождитесь окончания разбора.'; return; }
  const body = contextBody(doc, patch);
  if (!body) return;
  state.switching = true;
  $('context-error').textContent = '';
  renderContext(doc);
  await flushDrafts();  // заметки сначала: после разбора старые токены замечаний не подойдут
  try {
    const updated = await api(`/api/documents/${doc.id}`, { method: 'PATCH', json: body });
    if (state.doc?.id !== doc.id) return;
    state.autoSide = null;
    state.doc = updated;
    state.view += 1;  // прежний опрос больше не нужен: новый разбор опрашиваем заново
    const view = state.view;
    $('answer-live').textContent = 'Разбираем договор заново.';
    setTimeout(() => poll(view), 900);
  } catch (error) {
    if (state.doc?.id === doc.id) $('context-error').textContent = failText(error);
  } finally {
    state.switching = false;
    if (state.doc?.id === doc.id) renderDocument();
  }
}

// --- Решения по замечаниям и заметки ----------------------------------------------------
// Подписи те же, что в «Моём итоге» (app/brief.py: FINDING_STATUS). Повторное нажатие снимает решение.
const DECISIONS = [['discuss', 'Спрошу контрагента'], ['accepted', 'Согласен'], ['resolved', 'Не важно']];

function decisionBlock(doc, finding) {
  const key = `${doc.id}|finding|${finding.id}`;
  const draft = state.drafts.get(key);
  const text = draft ? draft.text : finding.note || '';
  const target = () => ({ path: `/api/documents/${doc.id}/findings/${encodeURIComponent(finding.id)}`, field: 'note',
                          token: finding.edit_tokens?.note });
  return h('div', { class: 'decision' },
    h('div', { class: 'choices', role: 'group', 'aria-label': `Ваше решение: ${finding.title}` },
      h('span', { class: 'choices-label', 'aria-hidden': 'true' }, 'Ваше решение:'),
      DECISIONS.map(([value, label]) => h('button', {
        type: 'button', class: 'choice', 'data-key': `${finding.id}:${value}`, 'aria-pressed': String(finding.status === value),
        onclick: () => decide(doc.id, finding.id, finding.status === value ? 'open' : value) }, label))),
    h('details', { class: 'note', open: Boolean(text) },
      h('summary', {}, 'Заметка'),
      noteEditor(key, `note-${finding.id}`, `Заметка к замечанию «${finding.title}»`, text, target)),
    h('p', { class: 'save-state', 'data-save-state': key, role: 'status' }));
}

async function decide(docId, findingId, status) {
  const finding = state.doc?.id === docId && state.doc.findings.find(f => f.id === findingId);
  if (!finding || ACTIVE.has(state.doc.status)) return;
  const key = `${docId}|finding|${findingId}`;
  setSaveState(key, 'Сохраняем…');
  try {
    const token = finding.edit_tokens?.status;
    const updated = await api(`/api/documents/${docId}/findings/${encodeURIComponent(findingId)}`,
      { method: 'PATCH', json: { status, ...(token ? { expected: { status: token } } : {}) } });
    applyFinding(docId, updated);
    setSaveState(key, status === 'open' ? 'Решение снято.' : 'Сохранено, попадёт в «Мой итог».');
  } catch (error) {
    setSaveState(key, failText(error), true);
  }
}

// Ответ сервера по замечанию: новое решение, заметка и токены. Перерисовываем замечания с тем же фокусом.
function applyFinding(docId, updated) {
  if (state.doc?.id !== docId) return;
  const finding = state.doc.findings.find(f => f.id === updated.id);
  if (!finding) return;
  Object.assign(finding, { status: updated.status, note: updated.note, edit_tokens: updated.edit_tokens });
  renderAttention(state.doc, true);
  if (READY.has(state.doc.status)) renderContext(state.doc);
}

function noteEditor(key, id, label, text, target) {
  const area = h('textarea', { id, rows: 3, maxLength: 6000, value: text,
    oninput: () => editDraft(key, area.value, target), onchange: () => saveDraft(key).catch(() => {}),
    onblur: () => { if (state.attentionStale) setTimeout(() => renderAttention(state.doc, true)); } });
  return h('div', { class: 'note-body' },
    h('label', { for: id, class: 'visually-hidden' }, label), area,
    h('button', { type: 'button', class: 'button small', onclick: () => saveDraft(key).catch(() => {}) }, 'Сохранить заметку'));
}

// Черновик живёт, пока сервер его не принял. target(): адрес, поле и токен той версии, которую человек видел.
function editDraft(key, text, target) {
  const prior = state.drafts.get(key);
  state.drafts.set(key, { docId: state.doc.id, text, target: prior?.target || target() });
  setSaveState(key, '');
}

function saveDraft(key) {
  if (state.saving.has(key)) return state.saving.get(key);
  const draft = state.drafts.get(key);
  if (!draft) return Promise.resolve();
  const { path, field, token } = draft.target, sent = draft.text;
  setSaveState(key, 'Сохраняем…');
  const promise = (async () => {
    try {
      const result = await api(path, { method: 'PATCH', json: { [field]: sent, ...(token ? { expected: { [field]: token } } : {}) } });
      const now = state.drafts.get(key);
      // Пока сохраняли, человек дописал: черновик остаётся, но уже с новым токеном.
      if (now && now.text === sent) state.drafts.delete(key);
      else if (now) now.target = { ...now.target, token: result.edit_tokens?.[field] };
      if (state.doc?.id === draft.docId) {
        if (field === 'notes') Object.assign(state.doc, { notes: result.notes, edit_tokens: result.edit_tokens });
        else {
          const finding = state.doc.findings.find(f => f.id === result.id);
          if (finding) Object.assign(finding, { note: result.note, edit_tokens: result.edit_tokens });
        }
      }
      setSaveState(key, 'Сохранено.');
    } catch (error) {
      setSaveState(key, failText(error), true);
      throw error;
    } finally {
      state.saving.delete(key);
    }
  })();
  state.saving.set(key, promise);
  return promise;
}

// Перед скачиванием итога, сменой стороны и уходом: отправить все черновики (дважды: вдруг дописали).
async function flushDrafts() {
  for (let round = 0; round < 2 && state.drafts.size; round += 1) {
    await Promise.allSettled([...state.saving.values()]);
    await Promise.allSettled([...state.drafts.keys()].map(saveDraft));
  }
}

function setSaveState(key, text, error = false) {
  for (const el of document.querySelectorAll('[data-save-state]')) {
    if (el.dataset.saveState !== key) continue;
    el.textContent = text;
    el.classList.toggle('error', error);
  }
}

function failText(error) {
  return error.code === 'edit_conflict'
    ? 'Договор изменили в другом окне или разобрали заново. Обновите страницу, ваш текст останется здесь.'
    : error.message;
}

function renderNotes(doc, ready) {
  $('notes-box').hidden = !ready;
  if (!ready) return;
  const key = `${doc.id}|notes`, area = $('notes');
  area.dataset.key = key;
  $('notes-box').querySelector('[data-save-state]').dataset.saveState = key;
  if (document.activeElement !== area) area.value = state.drafts.get(key)?.text ?? doc.notes ?? '';
}

// --- Место в договоре -------------------------------------------------------------------
// Полный текст пункта и картинка страницы (GET …/files/{file}/pages/{page}.png) с рамкой
// вокруг фрагмента по bbox, как в /classic. Нет картинки (не готова, формат без страниц): только текст.
function showSource(ids) {
  const doc = state.doc;
  const spans = (ids || []).map(id => doc?.spans.find(s => s.id === id)).filter(Boolean);
  if (!spans.length) return;
  renderSource(spans, 0);
  if (!$('viewer').open) $('viewer').showModal();  // Esc закрывает, фокус вернётся на кнопку
  $('viewer-close').focus();
}

function renderSource(spans, index) {
  const doc = state.doc, span = spans[index];
  const file = doc.files.find(f => f.id === span.file_id);
  $('viewer-title').textContent = where(span.clause, span.page) || 'Место в договоре';
  $('viewer-file').textContent = doc.files.length > 1 && file ? file.name : '';
  const places = $('viewer-places');
  keepFocus(places, () => places.replaceChildren(...(spans.length > 1 ? spans.map((s, i) => h('button', {
    type: 'button', class: 'choice', 'data-key': `place:${i}`, 'aria-pressed': String(i === index),
    onclick: () => renderSource(spans, i) }, where(s.clause, s.page) || `Место ${i + 1}`)) : [])));
  $('viewer-text').textContent = tidy(span.text);
  const note = $('viewer-note'), page = $('viewer-page'), original = $('viewer-original');
  note.textContent = '';
  page.replaceChildren();
  original.hidden = !file;
  if (file) original.href = `/api/documents/${doc.id}/files/${file.id}/original`;
  if (!file || !(span.page >= 1 && span.page <= (file.pages || 0))) {
    note.textContent = 'Картинки страницы нет, выше полный текст пункта.';
    return;
  }
  const img = h('img', { src: `/api/documents/${doc.id}/files/${file.id}/pages/${span.page}.png`,
                         alt: `Страница ${span.page} договора` });
  const sheet = h('div', { class: 'sheet' }, img);
  for (const s of spans) {
    const style = s.file_id === file.id && s.page === span.page ? boxStyle(s.bbox) : '';
    if (style) sheet.append(h('span', { class: `mark${s === span ? ' active' : ''}`, 'aria-hidden': 'true', style }));
  }
  img.addEventListener('error', () => { sheet.remove(); note.textContent = 'Картинка страницы не загрузилась, выше полный текст пункта.'; });
  // На узком экране страница шире окна (simple.css): прокручиваем к началу рамки и вбок.
  img.addEventListener('load', () => sheet.querySelector('.mark.active')?.scrollIntoView({ block: 'center', inline: 'start' }));
  page.append(h('p', { class: 'viewer-caption' },
    `Страница ${span.page}${file.pages > 1 ? ` из ${file.pages}` : ''}. Место выделено рамкой.`),
    h('div', { class: 'sheet-scroll' }, sheet));
}

// Рамка фрагмента: bbox [x0, y0, x1, y1] в долях страницы → CSS. Нет или кривой bbox: пустая строка.
function boxStyle(bbox) {
  if (!Array.isArray(bbox) || bbox.length !== 4) return '';
  const [x0, y0, x1, y1] = bbox.map(v => Math.max(0, Math.min(1, Number(v))));
  if (![x0, y0, x1, y1].every(Number.isFinite) || x1 <= x0 || y1 <= y0) return '';
  const pct = v => `${+(v * 100).toFixed(3)}%`;
  return `left:${pct(x0)};top:${pct(y0)};width:${pct(x1 - x0)};height:${pct(y1 - y0)}`;
}

// --- Остановить разбор, общие мелочи ------------------------------------------------------

async function cancelAnalysis(id) {
  try {
    const doc = await api(`/api/documents/${id}/cancel`, { method: 'POST' });
    if (state.doc?.id === id && doc) { state.doc = doc; renderDocument(); }
  } catch (error) {
    if (state.doc?.id === id) $('progress').append(h('p', { class: 'problem' }, error.message));
  }
}

// Перерисовка не должна сбивать фокус с клавиатуры: возвращаем его на элемент с тем же data-key.
function keepFocus(container, render) {
  const active = document.activeElement;
  const key = active && container.contains(active) ? active.dataset?.key : null;
  render();
  if (key) [...container.querySelectorAll('[data-key]')].find(el => el.dataset.key === key)?.focus();
}

function setupDocumentTools() {
  $('profile-apply').addEventListener('click', () => changeContext({ profile: $('profile').value }));
  const notes = $('notes');
  const target = () => ({ path: `/api/documents/${state.doc.id}`, field: 'notes', token: state.doc.edit_tokens?.notes });
  notes.addEventListener('input', () => editDraft(notes.dataset.key, notes.value, target));
  notes.addEventListener('change', () => saveDraft(notes.dataset.key).catch(() => {}));
  $('notes-save').addEventListener('click', () => saveDraft(notes.dataset.key).catch(() => {}));
  // Скачать итог: сначала отправить несохранённые заметки, иначе их не будет в файле.
  for (const id of ['download-brief', 'download-full']) {
    $(id).addEventListener('click', async event => {
      if (!state.drafts.size) return;  // сохранять нечего: обычная ссылка
      event.preventDefault();
      const href = event.currentTarget.href;
      await flushDrafts();
      if ([...state.drafts.values()].some(d => d.docId === state.doc?.id)) {
        $('downloads-error').textContent = 'Заметка не сохранилась, поэтому итог не скачан. Сохраните заметку и попробуйте ещё раз.';
        return;
      }
      $('downloads-error').textContent = '';
      const link = h('a', { href, download: '' });
      document.body.append(link);
      link.click();
      link.remove();
    });
  }
  $('viewer-close').addEventListener('click', () => $('viewer').close());
  // Щелчок по затемнению вокруг окна тоже закрывает его.
  $('viewer').addEventListener('click', event => { if (event.target === $('viewer')) $('viewer').close(); });
  window.addEventListener('beforeunload', event => {
    if (state.drafts.size) { flushDrafts(); event.preventDefault(); event.returnValue = ''; }
  });
}

// --- Запуск ------------------------------------------------------------------

document.addEventListener('DOMContentLoaded', async () => {
  setupUpload();
  setupDocumentTools();
  $('ask').addEventListener('submit', event => { event.preventDefault(); ask(); });
  // Уходим к другому договору: несохранённые заметки отправляем (у черновика свой адрес и токен).
  window.addEventListener('hashchange', () => { flushDrafts(); route(); });
  try { await loadHealth(); } catch { renderMode(); }
  route(true);
});
