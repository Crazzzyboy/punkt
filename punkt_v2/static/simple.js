'use strict';
// Интерфейс Пункта: один экран, данные берёт у сервера punkt_v2/api.py.
// Адреса: /api/health (режим и CSRF-токен), /api/documents (список, загрузка, удаление),
// /api/documents/{id} (разбор и история вопросов; PATCH: сторона, тип, заметки), /ask, /analyse, /cancel,
// /export (view=brief: «Мой итог»), /findings/{id} (решение и заметка по замечанию), /files/{id}/pages/{n}.png,
// /more-risks («Поискать ещё») и /more-risks/cancel.

const ACTIVE = new Set(['queued', 'parsing', 'analyzing', 'cancelling']);
const READY = new Set(['ready', 'partial']);
const SUFFIXES = ['.pdf', '.docx', '.doc', '.odt', '.rtf', '.pages', '.txt', '.png', '.jpg', '.jpeg', '.tif', '.tiff'];
const RECENT_SHOWN = 6;
const LONG_QUOTE = 280;
// Ограничения ответа из punkt_v2/qa_graph.py: по ним видно, что модель не нашла ответа или не ответила.
const NOT_FOUND_MARK = 'Модель не нашла ответа';
const PARTIAL_MARK = 'Модель отметила недостаточность';
const MODEL_FAILED_MARK = 'Ответ модели не получен';
const MODEL_DOWN_MARK = 'Модель не отвечает';
const HINTS = {
  employment: ['Какая зарплата?', 'Какой испытательный срок?', 'Сколько дней отпуска?',
               'Как уволиться по своему желанию?', 'Положено ли ДМС?'],
  lease: ['Сколько платить и до какого числа?', 'Могут ли поднять плату без моего согласия?', 'Вернут ли депозит?',
          'Кто платит за ремонт?', 'Как съехать раньше срока?'],
  supply: ['Когда привезут товар?', 'Вернут ли предоплату, если товар не придёт?', 'Какая гарантия на товар?',
           'Сколько дней на проверку товара?', 'Какие штрафы за просрочку?'],
  works: ['Когда начнут и закончат работы?', 'Может ли вырасти смета?', 'Кто покупает материалы?',
          'Какая гарантия на работы?', 'Сколько дней на приёмку работ?'],
  other: ['Сколько стоит и когда платить?', 'Какой срок договора?', 'Как расторгнуть договор?',
          'Какие штрафы и неустойки?', 'Что будет при просрочке?'],
};

const $ = id => document.getElementById(id);
const state = { health: null, csrf: '', doc: null, view: 0, asking: null, showAll: false, confirmDelete: null,
                // Заметки, которые сервер ещё не принял: ключ → { docId, text, target }; сохраняемые сейчас.
                drafts: new Map(), saving: new Map(),
                switching: false, attentionStale: false,
                // Смена стороны или типа, которую надо подтвердить, и список, в котором клавишами листают варианты.
                pendingPatch: null, stepping: '',
                // Что человек раскрыл: замечания («Подробнее») и длинные тексты. Переживает перерисовку страницы.
                openFindings: new Set(), openNotes: new Set(), expanded: new Set(), moreTerms: false, copied: 0,
                // «Ещё стоит прочитать»: раскрыт ли список, ошибка запуска, какой опрос уже идёт.
                moreOpen: false, moreError: '', watching: null,
                // Отбор замечаний и карточки, которые он оставил на экране.
                findingFilter: 'all', findingKept: new Set() };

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

// replaceChildren печатает пустое место словом «null»: пропускаем его, как h().
function fill(node, ...children) {
  node.replaceChildren(...children.filter(child => child != null && child !== false));
}

function plural(n, one, few, many) {
  const m10 = n % 10, m100 = n % 100;
  const word = m10 === 1 && m100 !== 11 ? one : m10 >= 2 && m10 <= 4 && (m100 < 12 || m100 > 14) ? few : many;
  return `${n} ${word}`;
}

// Время нужно только у сегодняшних, год только у прошлогодних.
function when(iso, now = new Date()) {
  const date = new Date(iso);
  if (Number.isNaN(date.getTime())) return '';
  const text = options => new Intl.DateTimeFormat('ru-RU', options).format(date);
  if (date.toDateString() === now.toDateString()) return `сегодня в ${text({ hour: '2-digit', minute: '2-digit' })}`;
  return text({ day: 'numeric', month: 'long', ...(date.getFullYear() === now.getFullYear() ? {} : { year: 'numeric' }) });
}

function where(clause, page) {
  return [clause ? `п. ${clause}` : '', page ? `стр. ${page}` : ''].filter(Boolean).join(', ');
}

function errorText(body, status) {
  const detail = body && body.detail;
  if (typeof detail === 'string') return detail;
  if (detail && typeof detail.message === 'string') return detail.message;
  if (status === 413) return 'Файл слишком большой.';
  if (state.health?.demo) return 'Сервер демо не ответил. Обновите страницу или попробуйте позже.';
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

// Пока ждали сервер, могло включиться облако. Тогда нужен новый выбор человека.
function checkCloudChange(seen) {
  if (seen !== 'cloud' && state.health?.place === 'cloud')
    throw new ApiError('Сейчас включена модель в облаке. Проверьте переключатель вверху и повторите.', 409, 'mode_changed');
}

async function api(path, { method = 'GET', json, form } = {}, retried = false) {
  const headers = {};
  const seen = state.health?.place;
  let body;
  if (method !== 'GET') headers['x-csrf-token'] = state.csrf;
  if (method !== 'GET' && seen) headers['x-punkt-place'] = seen;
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
    checkCloudChange(seen);
    return api(path, { method, json, form }, true);
  }
  if (code === 'mode_changed') await refreshMode();  // переключили в другом окне: показать, что сейчас
  throw new ApiError(errorText(data, response.status), response.status, code);
}

// --- Режим работы ------------------------------------------------------------

// Переключатель «Без модели / На этом компьютере / В облаке». Выбор хранит сервер (punkt_v2/modes.py): страница только
// показывает его и просит сменить. Облако сервер включает лишь вместе с согласием из окна consent.

const CLOUD_NAMES = { aitunnel: 'AITunnel', neuraldeep: 'Neural Deep' };

function rubles(value) {
  return `${Number(value).toLocaleString('ru-RU', { maximumFractionDigits: 2 })}\u00a0₽`;
}

function spentText(cloud) {
  if (cloud.spent_rub == null) return 'Учёт расходов не читается, облако остановлено.';
  return `Потрачено примерно ${rubles(cloud.spent_rub)} из ${rubles(cloud.limit_rub)}.`;
}

// Облако отказало крупному запросу, но деньги ещё остались.
function leftover(cloud) {
  return Boolean(cloud?.exhausted && cloud.spent_rub != null && cloud.spent_rub < cloud.limit_rub);
}

// Сервер называет «потолок достигнут» и отказ крупному запросу, которому не хватило остатка. Эти слова верны в обоих случаях.
function limitText(text) {
  return text.replace(/Потолок расходов на облако( \([^)]*\))? достигнут/, (_, sum) => `Остатка на облако не хватило${sum ? `, потолок ${sum.slice(2, -1)}` : ''}`);
}

// Под переключателем: одна строка, уходит ли договор (cloud: уходит), и причина (why), если модель недоступна
// или облако остановлено. Остальное (расход, память, имя модели) в окне «О разборе».
const STAYS = 'Договор не уходит с компьютера';
function modeNote(health) {
  const note = (text, why = '', more = {}) => ({ text, why, warn: false, cloud: false, ...more });
  if (!health) return note('', 'Сервер не отвечает.', { warn: true });
  if (health.place === 'cloud') {
    const cloud = health.cloud;
    const text = cloud.any_document ? 'Договор уходит в облако' : 'Разрешённые договоры уходят в облако';
    // Не поместился крупный запрос, а деньги ещё есть: короткий вопрос облако примет (cloud_guard.py, Spending).
    if (leftover(cloud)) return note(text, 'Остатка не хватает на разбор, короткие вопросы ещё могут уходить в облако.', { cloud: true, warn: true });
    if (cloud.exhausted) return note('Облако остановлено', `${cloud.spent_rub == null ? 'Учёт расходов не читается.'
      : `Потолок расходов ${rubles(cloud.limit_rub)} достигнут, потрачено примерно ${rubles(cloud.spent_rub)}.`} Пункт работает без модели.`, { warn: true });
    return health.model_available ? note(text, '', { cloud: true })
      : note(text, 'Облако не отвечает. Пока Пункт работает без модели.', { cloud: true, warn: true });
  }
  if (health.place === 'none' || health.model_available) return note(STAYS);
  if (health.model_error === 'cloud_model_blocked')
    return note(STAYS, `Модель ${health.model} в Ollama облачная, Пункт её не вызывает и работает без модели.`, { warn: true });
  const why = health.model_error === 'local_model_not_installed' ? 'Модель не скачана' : 'Модель не отвечает';
  return note(STAYS, `${why}: нажмите кнопку «0 Установить Пункт». Пока без модели.`);
}

// Строка демо вместо переключателя: кто видит договоры и чем их разбирают. Модель задана при запуске сервера.
function demoNote(health) {
  const cloud = health.place === 'cloud';
  const reader = health.place === 'none' ? 'их обрабатывает сервер без модели'
    : cloud ? `их обрабатывает модель в облаке ${CLOUD_NAMES[health.cloud.service]}` : 'их обрабатывает модель на сервере';
  const trouble = cloud && leftover(health.cloud) ? ' Бюджета модели хватит только на короткие вопросы, новые договоры разбирают правила.'
    : cloud && health.cloud.exhausted ? ' Бюджет модели исчерпан: Пункт показывает места из договора без её ответов.'
    : health.place !== 'none' && !health.model_available ? ' Модель сейчас не отвечает, Пункт работает без неё.' : '';
  return `Учебное демо. Договоры видят все, у кого есть пароль, ${reader}. Загруженное стирается каждую ночь.${trouble}`;
}

function renderDemo(health) {
  $('demo-note').hidden = false;
  $('demo-note').textContent = demoNote(health);
  if (!health.demo.converts) $('formats').textContent = 'PDF, DOCX, TXT, скан или фото. Можно несколько файлов одного договора.';
}

function renderMode() {
  if (state.health?.demo) return renderDemo(state.health);
  const health = state.health, note = modeNote(health), block = health?.cloud?.block;
  $('mode-note').textContent = note.text;
  $('mode-note').classList.toggle('cloud', note.cloud);
  $('mode-why').textContent = note.why;
  $('mode-why').classList.toggle('warn', note.warn);
  for (const button of $('mode').querySelectorAll('[data-place]')) {
    const place = button.dataset.place;
    button.setAttribute('aria-pressed', String(health?.place === place));
    button.setAttribute('aria-disabled', String(!health || state.placing || (place === 'cloud' && health.place !== 'cloud' && !!block)));
  }
  // Облако недоступно (нет ключа, цены, кончился потолок): причина видна без наведения.
  $('mode-block').hidden = !block || health.place === 'cloud';
  $('mode-block').textContent = leftover(health?.cloud) ? limitText(block?.message || '') : block?.message || '';
}

// Пометки «кто проверял» зависят от выбранной модели.
function renderModelMarks() {
  if (!state.doc) return;
  renderOrigin(state.doc);
  renderAbout(state.doc);
  renderMore(state.doc);
  renderAnswers(state.doc, state.asking === state.doc.id ? $('question').value.trim() : undefined);
}

async function refreshMode() {
  try { await loadHealth(); } catch { return; }
  renderModelMarks();
}

async function setPlace(place, consent = false) {
  state.placing = true;
  renderMode();
  $('mode-note').textContent = { none: 'Выключаем модель…', local: 'Проверяем модель на компьютере…', cloud: 'Включаем облако…' }[place];
  $('mode-why').textContent = '';
  try {
    state.health = await api('/api/settings', { method: 'PATCH', json: { place, cloud_consent: consent } });
  } finally {
    state.placing = false;
    renderMode();
  }
  renderModelMarks();
}

function consentLines(health) {
  const cloud = health.cloud, service = CLOUD_NAMES[cloud.service];
  return [
    `В сервис ${service} уйдут ваши вопросы и фрагменты договора, у короткого договора почти весь текст, а по кнопке «Поискать ещё» весь договор. `
      + 'В них могут быть имена, адреса и другие личные данные. Вернуть отправленное нельзя.',
    cloud.any_document ? '' : 'Уйдут только открытые договоры и те, что вы разрешили списком.',
    'Уже открытый договор уйдёт, только когда вы зададите вопрос, нажмёте «Поискать ещё», смените сторону или тип или разберёте его заново.',
    `${spentText(cloud)} На этой сумме облако остановится само.`,
  ].filter(Boolean);
}

async function choosePlace(place) {
  if (!state.health || state.placing) return;
  if (place === 'cloud' && state.health.place !== 'cloud') {
    await refreshMode();  // ключ могли вписать, а потолок исчерпать, пока страница открыта
    if (state.health.cloud.block) return;  // причина уже написана под переключателем
    $('consent-text').replaceChildren(...consentLines(state.health).map(text => h('p', {}, text)));
    $('consent-error').textContent = '';
    $('consent').showModal();
    $('consent-no').focus();
    return;
  }
  try { await setPlace(place); } catch (error) {
    await refreshMode();
    $('mode-why').textContent = error.message;
    $('mode-why').classList.add('warn');
  }
}

async function acceptCloud() {
  const yes = $('consent-yes');
  yes.disabled = true;
  try {
    await setPlace('cloud', true);
    $('consent').close();
  } catch (error) { $('consent-error').textContent = error.message; } finally { yes.disabled = false; }
}

function setupMode() {
  for (const button of $('mode').querySelectorAll('[data-place]'))
    button.addEventListener('click', () => choosePlace(button.dataset.place));
  $('consent-no').addEventListener('click', () => $('consent').close());
  $('consent-yes').addEventListener('click', acceptCloud);
  // Вернулись на вкладку: в другой могли включить облако.
  document.addEventListener('visibilitychange', () => { if (!document.hidden && !state.placing) refreshMode(); });
}

const placeName = provider => provider === 'model_server' ? 'модель на сервере' : provider === 'dev_cloud' ? 'модель в облаке' : provider === 'ollama' ? 'модель на этом компьютере' : 'другая модель';

// Разбор остановлен или его делала не та модель, что выбрана сейчас: иначе результат примут за свежий.
// Пусто: говорить нечего. Имя модели и подробности в окне «О разборе».
function originText(analysis, health) {
  const steps = [analysis?.fields_model, analysis?.risks_model].filter(Boolean);
  if (steps.some(s => s.state === 'interrupted' || s.message)) return 'Разбор моделью остановлен.';
  const step = steps.find(s => s.model && ['pending', 'done'].includes(s.state));
  if (!step || !health || (health.place !== 'none' && step.model === health.model)) return '';
  const samePlace = { dev_cloud: 'cloud', ollama: 'local', model_server: 'local' }[step.provider] === health.place;
  return `${step.state === 'pending' ? 'Разбирает' : 'Разбирала'} ${samePlace ? 'другая модель' : placeName(step.provider)}.`;
}

function renderOrigin(doc) {
  const box = $('origin'), text = originText(doc.analysis, state.health);
  box.hidden = !READY.has(doc.status) || !text;
  if (box.hidden) return;
  keepFocus(box, () => fill(box, text, ' ', h('button', { type: 'button', class: 'link', 'data-key': 'again',
    onclick: () => analyseAgain(doc.id) }, 'Разобрать заново')));
}

// --- О разборе ---------------------------------------------------------------

// Кто проверил условия или замечания. rules: часть результата всё же от правил.
function whoChecked(step, rules) {
  const model = step?.model ? `${placeName(step.provider)} (${step.model})` : '';
  if (step?.state === 'pending') return `проверяет ${model}, пока показаны правила`;
  if (step?.state === 'done') return model + (step.message ? ', не всё' : '') + (rules ? ' и правила' : '');
  if (step?.state === 'failed') return 'правила, модель не смогла проверить';
  return 'правила, без модели';
}

// Строки окна «О разборе»: [название, значение].
function aboutRows(doc, health, guessed = false) {
  const steps = doc.analysis || {}, pages = doc.files.reduce((sum, f) => sum + (f.pages || 0), 0);
  const byRules = items => (items || []).some(item => item.found_by === 'rules');
  const places = { none: 'без модели', local: `${health?.demo ? 'на сервере' : 'на этом компьютере'} (${health?.model})`,
                   cloud: `в облаке ${CLOUD_NAMES[health?.cloud?.service]} (${health?.model})` };
  const cloud = health?.cloud;
  return [
    [doc.files.length > 1 ? `Файлы (${doc.files.length})` : 'Файл', doc.files.map(f => f.name).join(', ')],
    ['Страниц', pages ? String(pages) : ''],
    ['Тип договора', steps.profile_by === 'model' ? 'Определила модель, в названии его нет' : ''],
    ['Сторона', guessed ? 'Сторону выбрал Пункт по типу договора' : ''],
    ['Условия', whoChecked(steps.fields_model, byRules(doc.fields))],
    ['Замечания', whoChecked(steps.risks_model, byRules(visibleFindings(doc)))],
    ['Ещё стоит прочитать', doc.more_risks?.model ? `${placeName(doc.more_risks.provider)} (${doc.more_risks.model})` : ''],
    ['Выбрано сейчас', places[health?.place] || ''],
    ['Память', health?.demo ? '' : 'локальной модели нужно около 8 ГБ'],
    ['Расход на облако', !cloud ? '' : cloud.spent_rub == null ? 'учёт не читается'
      : `примерно ${rubles(cloud.spent_rub)} из ${rubles(cloud.limit_rub)}`],
  ].filter(([, value]) => value);
}

function renderAbout(doc, force = false) {
  if (!force && !$('about').open) return;
  if (!READY.has(doc.status)) { $('about').close(); return; }
  const guessed = autoSideIds(GUESSED_KEY).has(doc.id);
  $('about-list').replaceChildren(...aboutRows(doc, state.health, guessed).flatMap(([name, value]) => [h('dt', {}, name), h('dd', {}, value)]));
}

function openAbout() {
  renderAbout(state.doc, true);
  $('about').showModal();
  $('about-close').focus();
  refreshMode();  // в другом окне облако могли потратить ещё
}

// --- Скачать -----------------------------------------------------------------

function openDownloads() {
  const panel = $('download-menu');
  panel.hidden = false;
  panel.style.right = '';
  const left = panel.getBoundingClientRect().left;
  if (left < 16) panel.style.right = `${left - 16}px`;  // узкий экран: панель не уходит за левый край
  $('download-toggle').setAttribute('aria-expanded', 'true');
}

function closeDownloads(focus = true) {
  if ($('download-menu').hidden) return;
  $('download-menu').hidden = true;
  $('download-toggle').setAttribute('aria-expanded', 'false');
  if (focus) $('download-toggle').focus();
}

function setupContextAndAbout() {
  $('about-open').addEventListener('click', openAbout);
  $('about-close').addEventListener('click', () => $('about').close());
  $('about').addEventListener('click', event => { if (event.target === $('about')) $('about').close(); });
  $('about-again').addEventListener('click', () => { $('about').close(); analyseAgain(state.doc.id); });

  const menu = $('download');
  $('download-toggle').addEventListener('click', () => ($('download-menu').hidden ? openDownloads() : closeDownloads()));
  menu.addEventListener('keydown', event => {
    if (event.key !== 'Escape' || $('download-menu').hidden) return;
    event.preventDefault();  // договор справа остаётся открытым
    closeDownloads();
  });
  menu.addEventListener('focusout', event => { if (event.relatedTarget && !menu.contains(event.relatedTarget)) closeDownloads(false); });
  document.addEventListener('click', event => { if (!menu.contains(event.target)) closeDownloads(false); });

  setupChoice('profile');
  setupChoice('side');
  $('reset-no').addEventListener('click', () => $('reset').close());
  $('reset-yes').addEventListener('click', () => {
    const patch = state.pendingPatch;
    state.pendingPatch = null;
    $('reset').close();
    changeContext(patch, true);
  });
  $('reset').addEventListener('close', () => {  // передумали: в списке снова прежнее значение
    if (state.pendingPatch) resetContext();
    state.pendingPatch = null;
  });
}

async function analyseAgain(id) {
  try {
    const seen = state.health?.place;
    await flushDrafts();
    checkCloudChange(seen);
    const doc = await api(`/api/documents/${id}/analyse`, { method: 'POST' });
    if (state.doc?.id !== id) return;
    state.doc = doc;
    state.confirmed = null;
    state.view += 1;  // прежний опрос больше не нужен
    const view = state.view;
    $('downloads-error').textContent = '';
    $('answer-live').textContent = 'Разбираем договор заново.';
    renderDocument();
    if (!document.activeElement?.offsetParent) $('doc-title').focus();  // нажатая кнопка исчезла
    setTimeout(() => poll(view), 900);
  } catch (error) {
    if (state.doc?.id === id) $('downloads-error').textContent = error.message;
  }
}

// Почему шаг модели остановлен не сбоем (переключили, кончился потолок): текст пишет сервер (jobs.stop_note).
function stopNote(step) {
  const missed = (step?.unchecked || []).map(t => t.label).filter(Boolean);
  return step?.message ? limitText(step.message) + (missed.length ? ` Не проверено: ${missed.join(', ')}.` : '') : '';
}

// Под ответом: чья это модель, если сейчас выбрана другая, или почему ответа модели нет.
const STOP_MARKS = ['Модель переключили', 'Потолок расходов', 'Не удалось записать расход'];
function answerModelNote(message, health) {
  const stopped = (message.limitations || []).find(text => STOP_MARKS.some(mark => text.startsWith(mark)));
  if (stopped) return limitText(stopped);
  return message.mode === 'llm' && message.model && health && (health.place === 'none' || message.model !== health.model)
    ? `Ответила ${placeName(message.provider)} (${message.model}).` : '';
}

// --- Маршрут: #d=<id> открывает договор, пусто: главная ------------------------

function route(initial = false) {
  const match = location.hash.match(/^#d=([a-f0-9]{32})$/);
  state.view += 1;
  // Окно места и объявление «Ответ готов.» относятся к прошлому договору: при переходе
  // (в том числе кнопкой «Назад» браузера, когда окно открыто) их не оставляем.
  for (const name of ['viewer', 'about', 'reset']) if ($(name).open) $(name).close();
  closeDownloads(false);
  closeContract(false);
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

const TRASH = '<svg viewBox="0 0 24 24" width="18" height="18" aria-hidden="true" fill="none" stroke="currentColor" stroke-width="1.8" '
  + 'stroke-linecap="round" stroke-linejoin="round"><path d="M4 7h16M9 7V4h6v3M6 7l1 13h10l1-13M10 11v5M14 11v5"/></svg>';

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
        for (const [key, draft] of state.drafts) if (draft.docId === doc.id) state.drafts.delete(key);  // сохранять больше некуда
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
  } else if (!(state.health?.demo && doc.synthetic)) {  // учебные договоры демо не удаляют
    item.append(h('button', { type: 'button', class: 'icon-button', 'data-delete': doc.id, title: 'Удалить', innerHTML: TRASH,
      'aria-label': `Удалить «${doc.title || 'договор'}»`,
      onclick: () => { state.confirmDelete = doc.id; renderRecent(documents); } }));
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
    if (state.health?.demo && !state.health.demo.converts && /\.(doc|odt|rtf|pages)$/.test(name)) return `Файл «${file.name}» демо не читает. Сохраните его как DOCX или PDF.`;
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
    for (const name of ['progress', 'answers', 'ask-error', 'summary-body', 'attention-body', 'ocr-review-slot',
                        'context-error', 'downloads-error']) $(name).replaceChildren();
    $('question').value = '';
    $('notes').value = '';
    for (const name of ['summary', 'attention', 'notes-box']) $(name).open = false;
    state.stepping = '';
    state.openFindings.clear();
    state.openNotes.clear();
    state.expanded.clear();
    state.moreTerms = false;
    state.moreOpen = false;
    state.moreError = '';
    resetFindingTools();
  }
  closeRename(false);
  if (!initial) $('doc-title').focus();
  if (!state.doc) $('rename-open').hidden = true;
  let doc;
  try {
    doc = await api(`/api/documents/${id}`);
  } catch (error) {
    if (view !== state.view) return;
    $('doc-title').textContent = error.status === 404 ? 'Договор не найден' : 'Договор не открылся';
    $('progress').replaceChildren(h('p', {}, error.status === 404 ? 'Возможно, его удалили. Вернитесь к списку и выберите другой.' : error.message));
    for (const name of ['downloads', 'context', 'origin', 'ocr', 'summary', 'attention', 'more-risks', 'notes-box', 'ask']) $(name).hidden = true;
    return;
  }
  if (view !== state.view) return;
  const switched = await autoSide(doc);
  if (view !== state.view) return;
  state.doc = switched || doc;
  doc = state.doc;
  $('rename-open').hidden = false;
  if (doc.notes) $('notes-box').open = true;
  renderDocument();
  if (ACTIVE.has(doc.status)) setTimeout(() => poll(view), 900);
  else if (stepsRunning(doc)) watchSteps(view);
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
      if (stepsRunning(doc)) watchSteps(view);
      if (!fieldsPending(doc)) rescueDrafts(doc.id);
      return;
    }
  } catch { /* сеть моргнула: попробуем ещё раз */ }
  setTimeout(() => poll(view), 900);
}

// Договор уже разобран, модель уточняет условия (минуты на ноутбуке): опрашиваем реже и обновляем
// только условия и замечания, чтобы не мешать вопросу, который человек в это время пишет или задаёт.
// Другая вкладка сменила сторону или тип, запустила разбор заново: это уже другой договор на экране, берём его целиком.
const FIELDS_POLL_MS = 3000;

// Идёт ли в фоне работа модели: шаги после разбора или «Поискать ещё».
const moreRunning = doc => doc?.more_risks?.state === 'pending';
const stepsRunning = doc => fieldsPending(doc) || moreRunning(doc);

// Один опрос на открытый договор, сколько бы раз поиск ни запускали и ни останавливали.
function watchSteps(view) {
  if (state.watching === view) return;
  state.watching = view;
  setTimeout(() => pollFields(view), FIELDS_POLL_MS);
}

async function pollFields(view) {
  if (view !== state.view || !state.doc) return;
  try {
    const doc = await api(`/api/documents/${state.doc.id}`);
    if (view !== state.view || doc.id !== state.doc.id) return;
    const steps = fieldsPending(state.doc), more = moreRunning(state.doc);
    if (ACTIVE.has(doc.status) || anotherRun(state.doc, doc)) {
      replaceDocument(doc);
      state.watching = null;
      if (ACTIVE.has(doc.status)) setTimeout(() => poll(view), 900);
      else if (stepsRunning(doc)) watchSteps(view);
      if (!ACTIVE.has(doc.status) && !fieldsPending(doc)) rescueDrafts(doc.id);
      return;
    }
    // Вопрос задали в другой вкладке. Токены названия и заметок не берём: они от текста, который здесь не показан.
    if (!state.asking && (doc.messages || []).length > (state.doc.messages || []).length) {
      state.doc.messages = doc.messages;
      renderAnswers(state.doc);
    }
    Object.assign(state.doc, { fields: doc.fields, brief: doc.brief, analysis: doc.analysis, findings: doc.findings,
                               spans: doc.spans, status: doc.status, more_risks: doc.more_risks });
    const ready = READY.has(doc.status) && doc.spans.length > 0;
    renderSummary(state.doc, ready);
    renderAttention(state.doc, ready);
    renderMore(state.doc);
    if (steps && !fieldsPending(doc)) {
      $('answer-live').textContent = 'Условия и замечания обновлены.';
      rescueDrafts(doc.id);
    }
    if (more && !moreRunning(doc)) $('answer-live').textContent = 'Поиск закончен.';
    if (!stepsRunning(doc)) {
      state.watching = null;
      renderOrigin(state.doc);
      renderAbout(state.doc);
      refreshMode();  // расход на облако
      return;
    }
  } catch { /* сеть моргнула: попробуем ещё раз */ }
  setTimeout(() => pollFields(view), FIELDS_POLL_MS);
}

const anotherRun = (shown, doc) => ['run_id', 'party', 'profile', 'source_revision'].some(key => shown[key] !== doc[key]);

// Весь договор с сервера. Набранное не теряется: заметки живут в state.drafts, вопрос в своём поле, раскрытые
// карточки в state.openFindings. Курсор возвращаем в ту же заметку, если замечание осталось.
function replaceDocument(doc) {
  const active = document.activeElement, note = $('attention-body').contains(active) && active.tagName === 'TEXTAREA' ? active : null;
  const at = note && [note.id, note.selectionStart, note.selectionEnd];
  note?.blur();  // иначе renderAttention отложит перерисовку и оставит замечания прежней стороны
  state.doc = doc;
  renderDocument();
  const again = at && document.getElementById(at[0]);
  if (again) { again.focus(); again.setSelectionRange(at[1], at[2]); }
}

// Разбор закончен, а замечания, к которому человек писал заметку, больше нет: текст переносим в «Мои заметки».
async function rescueDrafts(id) {
  await Promise.allSettled([...state.saving.values()]);  // сохраняется прямо сейчас: дождёмся, приняли ли
  const doc = state.doc;
  if (doc?.id !== id || !READY.has(doc.status) || fieldsPending(doc)) return;
  if (state.attentionStale) return;  // человек ещё пишет в этом поле: перенесём, когда выйдет (noteEditor)
  const alive = new Set(visibleFindings(doc).map(f => `${doc.id}|finding|${f.id}`)), key = `${doc.id}|notes`, lost = [];
  for (const [name, draft] of state.drafts) {
    if (draft.docId !== id || name === key || alive.has(name)) continue;
    if (draft.text.trim()) lost.push(`Заметка к замечанию, которого больше нет: ${draft.text.trim()}`);
    state.drafts.delete(name);
  }
  if (!lost.length) return;
  const text = [state.drafts.get(key)?.text ?? doc.notes ?? '', ...lost].filter(Boolean).join('\n');
  editDraft(key, text, () => ({ path: `/api/documents/${doc.id}`, field: 'notes', token: doc.edit_tokens?.notes }));
  $('notes-box').open = true;
  $('notes').value = text;
  setSaveState(key, 'Сюда перенесена заметка к замечанию, которого больше нет.');
}

function renderDocument() {
  const doc = state.doc;
  const ready = READY.has(doc.status) && doc.spans.length > 0;
  renderTitle(doc);
  // «Мой итог» (view=brief) и полный отчёт: пока идёт разбор, сервер выгрузку не даёт.
  $('downloads').hidden = !ready;
  if (!ready) closeDownloads(false);
  $('download-brief').href = `/api/documents/${doc.id}/export?view=brief&format=docx`;
  $('download-full').href = `/api/documents/${doc.id}/export?format=docx`;
  renderContext(doc);
  renderOrigin(doc);
  renderAbout(doc);
  renderProgress(doc);
  renderOcr(doc);
  renderSummary(doc, ready);
  renderAttention(doc, ready);
  renderMore(doc);
  renderNotes(doc, ready);
  renderAsk(doc, ready);
  renderAnswers(doc);
  renderContract(doc);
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
    fill(box,
      h('p', { class: 'problem' }, doc.status === 'cancelled' ? 'Разбор остановлен' : 'Не удалось разобрать договор'),
      doc.stage ? h('p', {}, doc.stage) : null,
      retry, ' ', h('a', { class: 'button', href: '#' }, 'Загрузить другой файл'));
    return;
  }
  box.replaceChildren();
}

// Что в файле DOCX осталось непрочитанным: код из app/parsing.py → слова. Остальные коды (в том числе у договоров,
// разобранных раньше) называем общими словами.
const MISSED = {
  docx_tracked_changes: 'правки Word',
  docx_text_box: 'текст в рамках или фигурах',
  docx_embedded_object: 'вставленные объекты',
  unsupported_docx_symbol: 'особые символы',
  linked_image_unavailable: 'картинки, которые не открылись',
  embedded_image_unreadable: 'картинки, которые не открылись',
  embedded_frames_excluded: 'картинки из нескольких страниц',
};
const MISSED_OTHER = 'места, которые Пункт не читает';
const HEADERS = 'headers_footnotes_excluded', NO_TEXT = 'page_without_readable_text';

// Чего нет в разборе. lines: строки о файлах, hidden: пункты с обращением к ИИ, numbers: строки о номерах пунктов.
// edits: правки Word приняты, прочитано всё; у файла, разобранного раньше, списка правок нет.
function readingGaps(doc) {
  const lines = [], numbers = [], edits = [];
  let pdf = false;  // совет загрузить PDF уже дан
  for (const file of doc.files || []) {
    const several = doc.files.length > 1, codes = (file.source_limitations || []).filter(code => code !== 'docx_shape_without_text');
    const missed = [...new Set(Object.keys(MISSED).filter(code => codes.includes(code)).map(code => MISSED[code]))];
    if (codes.some(code => !(code in MISSED) && code !== HEADERS && code !== NO_TEXT)) missed.push(MISSED_OTHER);
    const text = [];
    if (missed.length) {
      const last = missed.length > 1 ? ` и ${missed.at(-1)}` : '', edits = missed.includes(MISSED.docx_tracked_changes);
      text.push(`в файле ${several ? `«${file.name}» ` : ''}есть ${(last ? missed.slice(0, -1) : missed).join(', ')}${last}.`,
        !edits ? 'Загрузите договор в PDF.' : last ? 'Примите правки и загрузите PDF.' : 'Примите их или загрузите PDF.');
      pdf = true;
    }
    if (codes.includes(HEADERS)) text.push(missed.length ? 'Колонтитулы тоже не прочитаны, посмотрите их в исходном файле.'
      : `${several ? `в файле «${file.name}» ` : ''}пропущены колонтитулы. Посмотрите их в исходном файле.`);
    if (text.length) lines.push(['Прочитано не всё: ', text.join(' ')]);
    if (file.source_notes?.includes('docx_changes_accepted')) {
      const inFile = several ? ` «${file.name}»` : '', listed = file.edits?.items.length;
      const text = codes.includes('docx_tracked_changes') ? ''
        : listed ? `${several ? `В файле${inFile} разобран` : 'Разобран'} текст с принятыми правками Word. `
          : `В файле${inFile} есть правки Word. Разобран текст с принятыми правками.`;
      if (text || listed) edits.push({ text, file });
    }
    if (codes.includes(NO_TEXT)) {
      const pages = (file.ocr_pages || []).filter(p => p.status === 'unresolved').map(p => p.page), inFile = several ? ` в файле «${file.name}»` : '';
      // У DOCX это картинка внутри файла, а страницы у его копии для чтения свои.
      lines.push(['', file.mime?.includes('wordprocessingml') || !pages.length ? `На картинках${inFile || ' в файле'} текст не найден. Посмотрите их сами.`
        : `На стр. ${pages.join(', ')}${inFile} текст не найден. Если там не пусто, загрузите более чёткий файл.`]);
    }
    if (file.segment?.numbers_lost > 1) {  // одна строка со своим номером ещё не нумерация договора
      const part = doc.spans.some(s => s.file_id === file.id && s.clause);
      numbers.push(`${part ? 'Часть номеров пунктов не прочитана' : 'Номера пунктов не прочитаны'}: `
        + `в файле ${several ? `«${file.name}» ` : ''}они проставлены автоматически. ${pdf ? 'В PDF они есть.' : 'Чтобы видеть номера, загрузите PDF.'}`);
      pdf = true;
    }
  }
  return { lines, hidden: doc.spans.filter(s => s.addressed_to_ai), numbers, edits };
}

// Место словами: номер пункта, а без номера начало абзаца.
const spanLabel = span => span.note || (span.clause ? `п. ${span.clause}` : `«${tidy(span.text).trim().split(/\s+/).slice(0, 3).join(' ')}…»`);

// Правки из режима исправлений Word (app/word_edits.py): строка «Правки в файле: N», под ней перечень «было / стало».
const EDITS_SHOWN = 10;
function editsLine({ text, file }, spans) {
  const { items = [], total } = file.edits || {}, key = `edits:${file.id}`, all = `${key}:all`;
  if (!items.length) return h('p', {}, text);
  const box = h('div', { class: 'edits', id: `edits-${file.id}` });
  const toggle = h('button', { type: 'button', class: 'link more', 'data-key': key, 'aria-controls': box.id, onclick: () => {
    if (state.expanded.has(key)) state.expanded.delete(key); else state.expanded.add(key);
    show();
  } }, `Правки в файле: ${total}`);
  const show = () => {
    const open = state.expanded.has(key), whole = items.length <= EDITS_SHOWN || state.expanded.has(all);
    toggle.setAttribute('aria-expanded', String(open));
    box.hidden = !open;
    fill(box, ...(open ? [
      h('ul', {}, (whole ? items : items.slice(0, EDITS_SHOWN)).map((edit, n) => editItem(edit, spans, `${key}:${n}`))),
      whole ? null : h('button', { type: 'button', class: 'link', 'data-key': all, onclick: () => {
        state.expanded.add(all);
        show();
        box.querySelectorAll('li')[EDITS_SHOWN]?.focus();  // кнопки больше нет: клавиатура продолжает с первой новой строки
      } }, 'Показать все'),
      whole && total > items.length ? h('p', {}, `Показаны первые ${items.length}. Остальные посмотрите в Word.`) : null,
    ] : []));
  };
  show();
  return h('div', { class: 'edits-line' }, h('p', {}, text, toggle), box);
}

function editItem(edit, spans, key) {
  const link = edit.source_id && placeLinks([edit.source_id], spans, key, { label: spanLabel });
  // Удалённого пункта в договоре нет: номер без ссылки, а без номера место рядом.
  const place = edit.after ? (edit.number ? [`п. ${edit.number}`] : link ? ['после ', link] : []) : [link];
  const line = (word, text, className) => clampable(`${word} «${text}»`, className, `${key}:${word}`);
  return h('li', { tabIndex: -1 },
    h('div', { class: 'edit-place' }, ...(place.some(Boolean) ? place : [edit.note ? 'сноска' : '']), edit.author ? h('span', { class: 'edit-author' }, edit.author) : null),
    h('div', {},
      edit.was ? line(edit.now ? 'было' : 'удалено', edit.was, 'edit-was') : null,
      edit.now ? line(edit.moved ? 'перемещено сюда' : edit.was ? 'стало' : 'добавлено', edit.now, 'edit-now') : null));
}

// Все причины одним блоком, над разбором.
function readingLines(doc) {
  const { lines, hidden, numbers, edits } = readingGaps(doc), spans = new Map(doc.spans.map(s => [s.id, s]));
  return [
    ...lines.map(([lead, text]) => h('p', {}, lead ? h('strong', {}, lead) : null, text)),
    hidden.length ? h('p', {}, h('strong', {}, 'Не вошло в разбор'), ' из-за обращения к ИИ в тексте, прочитайте сами: ',
      placeLinks(hidden.map(s => s.id), spans, 'hidden', { label: spanLabel, limit: Infinity })) : null,
    ...numbers.map(text => h('p', {}, text)),
    ...edits.map(item => editsLine(item, spans)),
  ].filter(Boolean);
}

// Ответа не нашлось, а разобрано не всё: отказ не окончательный.
function gapNote(doc) {
  const { lines, hidden } = doc ? readingGaps(doc) : { lines: [], hidden: [] };
  return lines.length || hidden.length ? ' Ответ может быть в той части, которая не вошла в разбор.' : '';
}

// Скан: одна строка-предупреждение. Кнопка «Я проверил распознанный текст» появляется, если есть
// фрагменты с неуверенным распознаванием (quality=needs_review) и человек их ещё не подтвердил.
// Подтверждение идёт в POST /api/documents/{id}/ocr-review.
function renderOcr(doc) {
  const doubtful = doc.spans.filter(s => s.quality === 'needs_review' && !s.text_reviewed);
  const scanned = doc.spans.some(s => s.quality === 'needs_review') || doc.files.some(f => (f.ocr_pages || []).some(p => p.status !== 'unresolved'));
  const reading = READY.has(doc.status) ? readingLines(doc) : [];
  $('ocr').hidden = !READY.has(doc.status) || !(scanned || reading.length);
  if ($('ocr').hidden) return;
  keepFocus($('reading'), () => fill($('reading'), ...reading));
  $('ocr-text').hidden = !scanned;
  $('ocr-text').textContent = doubtful.length
    ? (doubtful.length === doc.spans.length ? 'Модель не проверила договор. ' : `Модель пропустила фрагменты скана (${doubtful.length}). `)
      + 'Сверьте текст с оригиналом, подтвердите его и запустите разбор заново.'
    : 'Текст распознан со скана. Сверьте цифры, даты и суммы в цитатах с оригиналом.';
  const slot = $('ocr-review-slot');
  if (!doubtful.length) {
    // Подтвердили только что: ответы на вопросы текст уже учитывают, условия и замечания только после разбора.
    if (state.confirmed === doc.id) {
      fill(slot, h('button', { type: 'button', class: 'button', onclick: () => analyseAgain(doc.id) }, 'Разобрать заново'),
        h('span', { class: 'ocr-note' }, 'чтобы условия и замечания учли проверенный текст'));
    } else slot.replaceChildren();
    return;
  }
  const note = h('span', { class: 'ocr-note', role: 'status' });
  const confirm = h('button', { type: 'button', class: 'button', onclick: () => confirmOcr(doc, confirm, note) },
    'Я проверил распознанный текст');
  const original = doc.files.find(f => (f.ocr_pages || []).length);
  fill(slot, confirm,
    original ? h('a', { href: `/api/documents/${doc.id}/files/${original.id}/original`, download: '' }, 'Скачать оригинал') : null,
    note);
}

async function confirmOcr(doc, button, note) {
  button.disabled = true;
  try {
    const updated = await api(`/api/documents/${doc.id}/ocr-review`, { method: 'POST', json: { source_revision: doc.source_revision } });
    if (state.doc?.id !== doc.id) return;  // пока ждали, открыли другой договор
    state.doc = updated;
    state.confirmed = doc.id;
    renderDocument();
    $('answer-live').textContent = 'Распознанный текст подтверждён.';
  } catch (error) {
    button.disabled = false;
    note.textContent = error.message;
  }
}

// Необычное состояние условия, проверенного моделью (doc.fields[].fill, punkt_v2/fields.py:to_document_fields).
// Найденное обычным образом метки не получает.
const FILL_LABELS = { blank: 'Не заполнено', absent: 'Не найдено', conflict: 'Есть противоречие', unclear: 'Нужно уточнить' };
const NOT_CONFIRMED = 'Проверьте распознавание';  // app/brief.py: текст скана ещё не подтверждён

// Как показать одно условие сводки. brief: строка brief.highlights, source: то же условие в doc.fields
// (там отметки модели), spans: фрагменты по id. Возвращает метку, текст и пояснение.
function termView(brief, source, spans) {
  const fill = source?.fill, text = brief.excerpt || brief.value || '';
  const view = (status, shown = text, note = source?.note || '') => ({ status: shown ? status : status || 'Не найдено', text: shown, note });
  if (fill === 'absent' || (!fill && brief.status === 'missing')) return view('Не найдено', '');
  if (brief.value === NOT_CONFIRMED) return view(NOT_CONFIRMED);
  if (!fill) {
    if (['unreadable', 'unsupported', 'not_applicable'].includes(brief.status)) return view(brief.value);
    return view(brief.status === 'found' ? '' : brief.detail || '');
  }
  if (fill === 'unclear') return view(FILL_LABELS.unclear, text, 'Проверка не подтвердила ответ модели, посмотрите сам пункт.');
  if (fill === 'blank') {
    // Сам пункт с пропуском показывает, что именно не заполнено.
    const gap = (brief.source_ids || []).map(id => spans.get(id)).find(Boolean);
    return view(FILL_LABELS.blank, gap ? gap.text : '');
  }
  // Модель назвала одну сумму, а в другом пункте у того же условия стоит другая (punkt_v2/other_sums.py).
  const another = (source.other_sums || []).filter(id => spans.has(id));
  if (another.length) return { ...view(FILL_LABELS.unclear), another };
  return view(FILL_LABELS[fill] || '');
}

// Строка над условиями о шаге модели (analysis.fields_model из punkt_v2/jobs.py). Пусто: говорить нечего.
function fieldsNote(analysis) {
  const step = analysis?.fields_model;
  if (!step) return '';
  if (stopNote(step)) return stopNote(step);
  if (step.state === 'pending') return 'Модель уточняет условия. Пока показано то, что нашли правила.';
  if (step.reason === 'ocr_needs_review') return 'Модель не проверила условия. После подтверждения текста повторите разбор.';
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
// правовая опора из кода. Правила дают только пояснение; by говорит об этом, если модель тоже проверяла.
// Вопрос контрагенту (question) есть у любого замечания: его присылает сервер (punkt_v2/risks.py:counterparty_question).
function findingView(finding) {
  if (finding.found_by === 'model') {
    return { status: SEVERITY_LABELS[finding.severity] || '', why: finding.explanation || '',
             question: finding.question || '', basis: finding.legal_basis || '',
             by: finding.why_replaced ? 'Пояснение общее: слова модели не прошли проверку.' : '' };
  }
  return { status: '', why: finding.explanation || '', question: finding.question || '', basis: '',
           by: finding.found_by === 'rules' ? 'Это замечание нашли правила, а не модель.' : '' };
}

// Строка над замечаниями о шаге рисков (analysis.risks_model из punkt_v2/jobs.py). Пусто: говорить нечего.
function risksNote(analysis) {
  const step = analysis?.risks_model;
  if (!step) return '';
  if (stopNote(step)) return stopNote(step);
  if (step.state === 'pending') return 'Модель проверяет риски по списку тем. Пока показаны замечания правил.';
  if (step.state === 'skipped' && step.reason === 'cloud_not_allowed') return 'Этот договор не отправляется в облачную модель: замечания нашли правила.';
  if (step.reason === 'ocr_needs_review') return 'Модель не проверила риски. После подтверждения текста повторите разбор.';
  if (step.state === 'skipped' && step.reason === 'profile_not_supported') return 'Для такого типа договора у Пункта нет списка рисков, поэтому модель их не проверяла. Если замечания ниже есть, их нашли правила.';
  if (step.state === 'skipped') return '';
  if (step.state === 'failed' || step.state === 'interrupted') return 'Модель не смогла проверить риски: показаны замечания правил.';
  // Молчать нельзя: тишина выглядит как «рисков нет». Темы без вердикта (негодный ответ, вышел срок), условия,
  // невыгодные только другой стороне, и темы, где слова модели не подтвердились (jobs.side_summary).
  const labels = topics => (topics || []).map(t => t.label).filter(Boolean).join(', ');
  const missed = labels(step.unchecked), rejected = labels(step.rejected), sided = analysis.party && analysis.party !== 'neutral';
  const other = step.other_side || 0, word = other % 10 === 1 && other % 100 !== 11 ? 'невыгодно' : 'невыгодны';
  return [
    missed ? `Модель не проверила: ${missed}.` : step.reason === 'timeout' ? 'Модель не успела проверить все темы рисков.'
      : !step.risk_count ? `Модель проверила ${plural(step.topics || 0, 'тему', 'темы', 'тем')} рисков: ${sided ? 'для вашей стороны ' : ''}замечаний нет.` : '',
    other ? `Только другой стороне ${word} ${plural(other, 'условие', 'условия', 'условий')}.` : '',
    // Разобрано до этой правки: сколько условий скрыто, неизвестно, но что они скрываются, сказать надо.
    sided && !step.risk_count && step.other_side === undefined ? 'Невыгодное только другой стороне здесь не показано.' : '',
    rejected ? `Модель назвала рисковым, но проверка не подтвердила: ${rejected}.` : '',
  ].filter(Boolean).join(' ');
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
  const { found, missing } = otherTerms(doc.brief, fields, spans);
  keepFocus(body, () => fill(body,
    note ? h('p', { class: 'term-note', role: 'status' }, note) : null,
    termList(highlights.map(field => [field, termView(field, fields.get(field.key), spans)]), spans),
    found.length ? moreTerms(found, missing, spans) : null));
}

// Остальные условия (brief.other_fields): только найденные и без тех, что дословно повторяют уже показанное.
// missing: сколько из остальных в договоре не нашлось.
function otherTerms(brief, fields, spans) {
  const same = text => text.replace(/\s+/g, ' ').trim().toLowerCase();
  const view = field => termView(field, fields.get(field.key), spans);
  const seen = new Set((brief?.highlights || []).map(field => same(view(field).text)));
  const found = [];
  let missing = 0;
  for (const field of brief?.other_fields || []) {
    const shown = view(field), text = same(shown.text);
    if (!text) { missing += 1; continue; }
    if (seen.has(text)) continue;
    seen.add(text);
    found.push([field, shown]);
  }
  return { found, missing };
}

function termList(items, spans) {
  return h('dl', { class: 'terms' }, items.map(([field, view]) => h('div', { class: 'term' },
    h('dt', {}, field.label),
    h('dd', {}, view.status ? h('span', { class: 'term-status' }, view.status) : null,
      view.text ? clampable(view.text, 'term-text', `term:${field.key}`) : null,
      view.text ? placeLinks(field.source_ids, spans, `term:${field.key}`) : null,
      view.another ? otherSum(view.another, spans, `other:${field.key}`) : null,
      view.note ? h('p', { class: 'term-note' }, view.note) : null))));
}

// «В п. 9.2 указана другая сумма»: номер пункта ссылкой.
function otherSum(ids, spans, key) {
  const numbered = ids.some(id => spans.get(id).clause);
  return h('p', { class: 'term-note' }, numbered ? 'В ' : 'В другом месте договора указана другая сумма: ',
    placeLinks(ids, spans, key), numbered ? ' указана другая сумма.' : null);
}

function moreTerms(found, missing, spans) {
  const rest = h('div', { id: 'more-terms' }, termList(found, spans),
    missing ? h('p', { class: 'term-note' }, `Ещё ${plural(missing, 'условие', 'условия', 'условий')} в договоре не нашлось.`) : null);
  const toggle = h('button', { type: 'button', class: 'link quiet more', 'data-key': 'more-terms', 'aria-controls': rest.id,
    onclick: () => { state.moreTerms = !state.moreTerms; show(); } }, `Ещё условия: ${found.length}`);
  const show = () => { rest.hidden = !state.moreTerms; toggle.setAttribute('aria-expanded', String(state.moreTerms)); };
  show();
  return h('div', { class: 'more-terms' }, toggle, rest);
}

// Номера пунктов ссылками: нажатие показывает место в договоре. key: для возврата фокуса.
function placeLinks(ids, spans, key, { label: named, limit = 3 } = {}) {
  const found = (ids || []).map(id => spans.get(id)).filter(Boolean), places = new Map();
  found.forEach((span, index) => {
    const label = named ? named(span) : span.clause ? `п. ${span.clause}` : where('', span.page) || 'место в договоре';
    if (!places.has(`${span.file_id} ${label}`)) places.set(`${span.file_id} ${label}`, { span, index, label });
  });
  if (!places.size) return null;
  return h('span', { class: 'places' }, [...places.values()].slice(0, limit).map(({ span, index, label }) => h('button', {
    type: 'button', class: 'link place', title: 'Показать в договоре', 'data-key': `place:${key}:${index}`,
    'aria-label': `${named ? label : where(span.clause, span.page) || label}: показать в договоре`,
    onclick: () => showSource(found.map(s => s.id), index) }, label)));
}

function showButton(ids, key) {
  return h('button', { type: 'button', class: 'link show', 'data-key': `show:${key}`,
                       onclick: () => showSource(ids) }, 'Показать в договоре');
}

// Замечание правил, которое модель подтвердила своим (superseded_by), второй раз не показываем, если по нему
// нет решения или заметки. Так же в «Моём итоге» и отчёте (visible_findings, app/brief.py).
function visibleFindings(doc) {
  return (doc.findings || []).filter(f => !f.superseded_by || f.note || decision(f) !== 'open');
}

// На что обратить внимание: замечания с вопросом контрагенту и вашим решением.
function renderAttention(doc, ready) {
  const findings = ready ? visibleFindings(doc) : [];
  const note = ready ? risksNote(doc.analysis) : '';
  renderFindingTools(findings);
  $('attention').hidden = !findings.length && !note;
  if ($('attention').hidden) return;
  const body = $('attention-body');
  // Человек пишет заметку: не перерисовываем под ним, догоним, когда он выйдет из поля.
  if (document.activeElement?.tagName === 'TEXTAREA' && body.contains(document.activeElement)) {
    state.attentionStale = true;
    return;
  }
  state.attentionStale = false;
  const decided = findings.filter(f => decision(f) !== 'open').length;
  $('attention-title').textContent = findings.length
    ? `На что обратить внимание: ${plural(findings.length, 'замечание', 'замечания', 'замечаний')}`
      + (decided ? `, решение есть по ${decided}` : '')
    : 'На что обратить внимание';
  const spans = new Map(doc.spans.map(s => [s.id, s]));
  keepFocus(body, () => fill(body,
    note ? h('p', { class: 'term-note', role: 'status' }, note) : null,
    h('div', { class: 'terms' }, shownFindings(findings).map(finding => findingCard(doc, finding, spans)))));
}

// Сокращения, после которых точка не кончает фразу; SOFT: кончает, если дальше не число («10 000 руб. Сумма…»).
const ABBR = new Set(['ст', 'пп', 'чч', 'гл', 'разд', 'абз', 'см', 'напр', 'им', 'ул', 'рис', 'табл', 'прим', 'ред', 'тыс', 'млн', 'млрд', 'стр']);
const SOFT_ABBR = new Set(['руб', 'коп', 'др', 'пр']);

// Первая фраза целиком и остальное. Номера статей, инициалы и «т. д.» фразу не обрывают.
function firstSentence(raw) {
  const text = String(raw || '').replace(/\s+/g, ' ').trim();
  for (const match of text.matchAll(/[.!?…]+[»")]*\s(?=[«"(]*[А-ЯЁA-Z\d])/g)) {
    const word = (text.slice(0, match.index).match(/[а-яёa-z]+$/i)?.[0] || '').toLowerCase();
    const next = match.index + match[0].length;
    if (match[0].startsWith('.') && (word.length === 1 || ABBR.has(word) || (SOFT_ABBR.has(word) && /\d/.test(text[next])))) continue;
    if (!/[а-яёa-z]/i.test(text.slice(0, match.index))) continue;  // «1. Текст»
    return [text.slice(0, next).trim(), text.slice(next)];
  }
  return [text, ''];
}

const findingKey = (doc, finding) => `${doc.id}|finding|${finding.id}`;
const noteText = (doc, finding) => state.drafts.get(findingKey(doc, finding))?.text ?? finding.note ?? '';

// Сразу видно: название, важность, пункт, суть одной фразой и решение. Остальное под «Подробнее».
function findingCard(doc, finding, spans) {
  const view = findingView(finding), key = findingKey(doc, finding), [gist, rest] = firstSentence(view.why);
  const target = () => ({ path: `/api/documents/${doc.id}/findings/${encodeURIComponent(finding.id)}`, field: 'note',
                          token: finding.edit_tokens?.note });
  // Поле заметки открыто, если в нём есть текст (сохранённый или недописанный) или человек сам его открыл.
  const editor = noteEditor(key, `note-${finding.id}`, finding.title, noteText(doc, finding), target);
  const add = h('button', { type: 'button', class: 'link add-note', 'data-key': `add-note:${finding.id}`,
    onclick: () => { state.openNotes.add(finding.id); show(); editor.querySelector('textarea').focus(); } },
    'Добавить заметку', h('span', { class: 'visually-hidden' }, ` к замечанию «${finding.title}»`));
  const more = h('div', { class: 'finding-more', id: `more-${finding.id}` },
    rest ? h('p', {}, rest) : null,
    view.question ? h('p', {}, h('span', { class: 'finding-ask-label' }, 'Спросите контрагента: '), view.question) : null,
    view.basis ? h('p', {}, h('span', { class: 'finding-ask-label' }, 'Что говорит закон: '), view.basis) : null,
    view.by ? h('p', { class: 'term-note' }, view.by) : null,
    add, editor);
  const mark = h('span', { class: 'note-mark' }, 'есть заметка');
  const toggle = h('button', { type: 'button', class: 'link more', 'data-key': `more:${finding.id}`, 'aria-controls': more.id,
    onclick: () => {
      if (state.openFindings.has(finding.id)) state.openFindings.delete(finding.id); else state.openFindings.add(finding.id);
      show();
    } }, 'Подробнее', h('span', { class: 'visually-hidden' }, `: ${finding.title}`));
  const show = () => {
    const open = state.openFindings.has(finding.id);
    more.hidden = !open;
    toggle.setAttribute('aria-expanded', String(open));
    mark.hidden = open || !noteText(doc, finding).trim();
    if (!open) state.openNotes.delete(finding.id);  // открыли и ничего не написали: при новом открытии снова ссылка
    add.hidden = state.openNotes.has(finding.id) || state.drafts.has(key) || Boolean(noteText(doc, finding).trim());
    editor.hidden = !add.hidden;
  };
  show();
  return h('article', { class: 'finding' },
    h('div', { class: 'finding-head' }, h('h3', { class: 'finding-title' }, finding.title),
      view.status ? h('span', { class: 'term-status' }, view.status) : null,
      placeLinks(finding.source_ids, spans, `finding:${finding.id}`)),
    gist ? h('p', {}, gist) : null,
    h('div', { class: 'choices', role: 'group', 'aria-label': `Ваше решение: ${finding.title}` },
      DECISIONS.map(([value, label]) => h('button', {
        type: 'button', class: 'choice', 'data-key': `${finding.id}:${value}`, 'aria-pressed': String(decision(finding) === value),
        onclick: () => decide(doc.id, finding.id, decision(finding) === value ? 'open' : value) }, label)),
      toggle, mark),
    h('p', { class: 'save-state', 'data-save-state': key, role: 'status' }),
    more);
}

// --- Ещё стоит прочитать -------------------------------------------------------
// Невыгодное вне списка тем: модель ищет сама и сама перепроверяет, только по кнопке (punkt_v2/more_risks.py).
// Подпись, пробелы проверки и «ничего не нашлось» присылает сервер: в выгрузках те же слова.

// Искать можно, когда модель включена, обычная проверка закончена, а у типа договора есть две стороны.
function canSearchMore(doc, health) {
  const refused = health?.place === 'cloud' && doc.analysis?.risks_model?.reason === 'cloud_not_allowed';
  return Boolean(health?.mode === 'llm' && health.risks_model && SIDES[doc.profile] && !fieldsPending(doc) && !refused);
}

function moreOffer(health) {
  return `Модель прочитает текст договора и поищет невыгодное, чего нет в замечаниях. ${health?.place === 'local' && !health.demo
    ? 'На этом компьютере это займёт минуты, без видеокарты ещё дольше.' : 'Обычно это около минуты.'}`;
}

function moreStage(more) {
  if (more.stage === 'queued') return 'Поиск ждёт очереди';
  if (more.stage === 'check') return `Модель перепроверяет места: ${more.done + 1} из ${more.total}`;
  return `Модель читает договор${more.total > 1 ? `: часть ${Math.min(more.done + 1, more.total)} из ${more.total}` : ''}`;
}

function renderMore(doc) {
  const box = $('more-risks'), more = doc.more_risks, can = canSearchMore(doc, state.health);
  box.hidden = !READY.has(doc.status) || !doc.spans.length || !(more || can);
  if (box.hidden) return;
  const found = more?.caption ? foundMore(doc, more, can) : null;
  keepFocus(box, () => fill(box, moreRunning(doc) ? moreProgress(doc, more) : moreStart(doc, more, can, Boolean(found)), found));
}

function moreProgress(doc, more) {
  const known = more.stage === 'check';
  return h('div', { class: 'more-now', role: 'status' },
    h('p', { class: 'progress-label' }, moreStage(more)),
    h('div', { class: `bar${known ? '' : ' indeterminate'}`, 'aria-hidden': 'true' },
      h('span', { style: `width:${known ? Math.round(more.done / Math.max(1, more.total) * 100) : 0}%` })),
    h('p', { class: 'progress-note' }, state.health?.place === 'local' ? 'Вопросы задавать можно, ответ придёт позже обычного. ' : '',
      h('button', { type: 'button', class: 'link', 'data-key': 'more-stop', onclick: () => stopMore(doc.id) }, 'Остановить поиск')));
}

// Над списком: предложение поискать или чем кончился последний поиск. Всё прошло и список есть: говорить нечего.
function moreStart(doc, more, can, listed) {
  const ended = more?.state === 'cancelled' ? 'Поиск остановлен.' : limitText(more?.message || '');
  const text = [ended, listed ? '' : more?.nothing].filter(Boolean).join(' ') || (listed ? '' : moreOffer(state.health));
  const search = can && !listed ? h('button', { type: 'button', class: 'button', 'data-key': 'more-search', onclick: () => searchMore(doc.id) },
    more ? 'Поискать заново' : 'Поискать ещё') : null;
  if (!text && !state.moreError) return null;
  return h('div', { class: 'more-now' },
    h('div', { class: 'more-offer' }, h('div', {}, text ? h('p', {}, text) : null,
      listed ? null : (more?.notes || []).map(note => h('p', { class: 'term-note' }, note))), search),
    state.moreError ? h('p', { class: 'context-error', role: 'alert' }, state.moreError) : null);
}

// Места выбранной стороны. null: показывать нечего, об этом скажет moreStart.
function foundMore(doc, more, can) {
  if (!more.items.length) return null;
  const spans = new Map(doc.spans.map(s => [s.id, s]));
  return h('details', { open: state.moreOpen, ontoggle: event => { state.moreOpen = event.target.open; } },
    h('summary', { 'data-key': 'more-title' }, `Ещё стоит прочитать: ${plural(more.items.length, 'место', 'места', 'мест')}`),
    h('p', { class: 'term-note' }, more.caption),
    more.notes.map(note => h('p', { class: 'term-note' }, note)),
    h('div', { class: 'terms' }, more.items.map((item, index) => h('article', { class: 'finding' },
      h('div', { class: 'finding-head' }, placeLinks(item.source_ids, spans, `more:${index}`),
        item.side ? h('span', { class: 'term-status' }, item.side) : null),
      h('p', {}, item.why),
      clampable(item.quote, 'term-text', `more:${item.source_ids.join()}`)))),
    can && !moreRunning(doc) ? h('p', { class: 'more-again' }, h('button', { type: 'button', class: 'link quiet', 'data-key': 'more-search',
      onclick: () => searchMore(doc.id) }, 'Поискать заново')) : null);
}

async function searchMore(id) {
  state.moreError = '';
  try {
    const doc = await api(`/api/documents/${id}/more-risks`, { method: 'POST' });
    if (state.doc?.id !== id) return;
    state.doc.more_risks = doc.more_risks;
    state.moreOpen = true;  // человек ждёт итог: список откроется сам
    $('answer-live').textContent = 'Модель ищет, что ещё стоит прочитать.';
    watchSteps(state.view);
  } catch (error) {
    if (state.doc?.id !== id) return;
    state.moreError = error.message;
  }
  renderMore(state.doc);
}

async function stopMore(id) {
  try {
    const doc = await api(`/api/documents/${id}/more-risks/cancel`, { method: 'POST' });
    if (state.doc?.id !== id) return;
    state.doc.more_risks = doc.more_risks;
    $('answer-live').textContent = 'Поиск остановлен.';
  } catch (error) {
    if (state.doc?.id !== id) return;
    state.moreError = error.message;
  }
  renderMore(state.doc);
  $('more-risks').querySelector('[data-key="more-search"]')?.focus();  // кнопка «Остановить» исчезла
}

// Переносы строк из PDF и DOCX внутри предложения убираем; новая строка остаётся перед номером пункта и пунктом списка.
function tidy(text) {
  return String(text).replace(/[ \t]*\n(?!\s*(?:\d+\.\d+(?:\.\d+)*\.?\s|\d+[.)]\s|[-–•]))[ \t]*/g, ' ');
}

// key: раскрытое не сворачивается, когда страница обновилась данными с сервера.
function clampable(raw, className, key) {
  const text = tidy(raw);
  const para = h('p', { class: className }, text);
  if (text.length <= LONG_QUOTE) return para;
  const toggle = h('button', { type: 'button', class: 'link', 'data-key': `full:${key}`, onclick: () => {
    if (state.expanded.has(key)) state.expanded.delete(key); else state.expanded.add(key);
    show();
  } });
  const show = () => {
    const open = state.expanded.has(key);
    para.classList.toggle('clamped', !open);
    toggle.setAttribute('aria-expanded', String(open));
    toggle.textContent = open ? 'Свернуть' : 'Показать полностью';
  };
  show();
  return h('div', {}, para, toggle);
}

// --- Вопрос и ответы ---------------------------------------------------------

// Предел вопроса тот же, что на сервере (punkt_v2/api.py, Question). Поле не обрезает вставленный
// текст молча (без maxlength): у предела показываем счётчик, за пределом не отправляем.
const QUESTION_LIMIT = 2400;

function questionCount(length) {
  if (length <= QUESTION_LIMIT - 300) return { text: '', over: false };
  if (length <= QUESTION_LIMIT) return { text: `${length} из ${QUESTION_LIMIT} знаков`, over: false };
  return { text: `Вопрос слишком длинный: ${length} знаков из ${QUESTION_LIMIT}. Сократите его, и можно спрашивать.`, over: true };
}

function renderQuestionCount() {
  const { text, over } = questionCount($('question').value.trim().length), line = $('question-count');
  line.hidden = !text;
  line.textContent = text;
  line.classList.toggle('over', over);
  $('question').setAttribute('aria-invalid', String(over));
}

function renderAsk(doc, ready) {
  $('ask').hidden = !ready;
  if (!ready) return;
  renderQuestionCount();
  const busy = state.asking === doc.id;
  $('question').disabled = busy;
  $('ask-button').disabled = busy;
  const hints = HINTS[doc.profile] || HINTS.other;
  $('hints').replaceChildren(...hints.map(text =>
    h('button', { type: 'button', class: 'hint', disabled: busy, onclick: () => { $('question').value = text; ask(); } }, text)));
}

async function ask() {
  const doc = state.doc, input = $('question');
  const question = input.value.trim();
  $('ask-error').textContent = '';
  if (!doc || state.asking === doc.id) return;
  if (state.asking) { $('ask-error').textContent = 'Ещё готовится ответ по другому договору. Дождитесь его и спросите снова.'; return; }
  if (question.length < 2) { $('ask-error').textContent = 'Напишите вопрос, хотя бы пару слов.'; input.focus(); return; }
  if (questionCount(question.length).over) { renderQuestionCount(); input.focus(); return; }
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
    $('answer-live').textContent = '';
    if (state.doc?.id === doc.id) $('ask-error').textContent = error.message;
  } finally {
    state.asking = null;
    if (state.doc?.id === doc.id) {
      renderAsk(state.doc, true);
      renderAnswers(state.doc);
      input.focus();
    }
    refreshMode();  // расход на облако
  }
}

function renderAnswers(doc, pending) {
  const box = $('answers');
  const items = [...(doc.messages || [])].reverse().map(answerItem);
  if (pending) items.unshift(h('article', { class: 'answer pending', 'aria-busy': 'true' },
    h('h3', {}, pending), h('p', { class: 'verdict' }, 'Ищем ответ в договоре…')));
  box.replaceChildren(...items);
}

// Под отказом: есть ли ниже места, которые стоит проверить (голые заголовки сервер не присылает).
function refusalNote(places) {
  return places ? 'Ниже ближайшие места, проверьте их сами.' : 'Похожих мест тоже не нашлось.';
}

const LIMIT_DOUBT = 'Вторая проверка модели сомневается в этом ответе: сравните его с пунктами ниже.';
// Оговорки сервера, которые меняют доверие к ответу: начало фразы → что сказать человеку. Остальные служебные.
const TRUST_NOTES = [
  [LIMIT_DOUBT, LIMIT_DOUBT],
  ['Денежное условие неоднозначно', 'Сумма в договоре неоднозначна: возможно, в разных пунктах указано разное. Сверьте все места.'],
  ['В релевантных источниках есть неуверенное распознавание',
   'Текст распознан неуверенно, цифрам пока верить нельзя. Сверьте его со сканом и подтвердите, тогда сможет ответить и модель.'],
  ['Документ не из открытого набора', 'Этот договор не отправляется в облачную модель, поэтому её ответа нет.'],
];
const FALLBACK_MARK = 'Поиск по смыслу (e5) сейчас недоступен';
const PRICE_UNSURE = 'Точную цену нельзя уверенно определить';  // app/analysis.py: это сам текст ответа, оговорки нет

// Почему ответу нельзя верить как обычному. Пусто: говорить нечего.
function trustNote(message) {
  const limits = message.limitations || [];
  const notes = TRUST_NOTES.filter(([mark]) => limits.some(text => text.startsWith(mark))).map(([, text]) => text);
  if (!notes.length && (message.answer || '').startsWith(PRICE_UNSURE)) notes.push('Точную сумму по договору определить не удалось. Проверьте эти места и приложения.');
  const fallback = limits.find(text => text.startsWith(FALLBACK_MARK));
  if (fallback) notes.push('Искали по словам, а не по смыслу: нужное место могло не найтись.'
    + (fallback.includes('загружается') ? ' Спросите ещё раз через минуту.' : fallback.includes('повторите анализ') ? ' Поможет «Разобрать заново» в окне «О разборе».' : ''));
  return notes.join(' ');
}

function answerItem(message) {
  const limits = message.limitations || [];
  const has = mark => limits.some(text => text.includes(mark));
  const notFound = has(NOT_FOUND_MARK);
  const multiFile = (state.doc?.files || []).length > 1;
  const article = h('article', { class: 'answer' }, h('h3', {}, message.question || 'Вопрос'));
  if (notFound && message.doubt) {
    // Модель поставила «не нашла», но по пунктам всё же ответила: её слова видны, и видно, что она сомневается.
    article.append(h('p', { class: 'verdict' }, 'Прямого ответа модель не нашла и сомневается. Она пишет:'),
      h('p', { class: 'answer-text' }, message.doubt),
      h('p', { class: 'answer-note' }, 'Проверьте её слова по пунктам ниже: первыми стоят те, на которые она ссылается.'));
  } else if (notFound) {
    article.append(h('p', { class: 'verdict none' }, 'Модель не нашла этого в договоре.'),
      h('p', { class: 'verdict-note' }, refusalNote((message.citations || []).length) + gapNote(state.doc)));
  } else if (message.mode === 'llm') {
    article.append(h('p', { class: 'answer-text' }, message.answer || ''));
    if (has(PARTIAL_MARK)) article.append(h('p', { class: 'answer-note' }, 'Ответ неполный: проверьте цитаты ниже.'));
  } else {
    if ((message.citations || []).length) article.append(h('p', { class: 'verdict' }, 'Подходящие места в договоре'));
    if (has(MODEL_DOWN_MARK))
      article.append(h('p', { class: 'answer-note' }, 'Модель сейчас не работает, поэтому показаны сами места из договора.'));
    if (has(MODEL_FAILED_MARK))
      article.append(h('p', { class: 'answer-note' }, 'Ответ модели не получен или не прошёл проверку, поэтому показаны сами места из договора.'));
  }
  const trust = trustNote(message);
  if (trust) article.append(h('p', { class: 'answer-note trust' }, trust));
  const modelNote = answerModelNote(message, state.health);
  if (modelNote) article.append(h('p', { class: 'answer-note' }, modelNote));
  const citations = message.citations || [];
  if (citations.length) {
    article.append(h('ul', { class: 'quotes' }, citations.map(c =>
      h('li', { class: 'quote' },
        h('div', { class: 'quote-where' },
          c.clause ? h('span', { class: 'quote-clause' }, `п. ${c.clause}`) : null,
          c.page ? h('span', { class: 'quote-page' }, `стр. ${c.page}`) : null,
          multiFile && c.file_name ? h('span', { class: 'quote-file' }, c.file_name) : null),
        h('div', { class: 'quote-body' }, clampable(c.text || '', 'quote-text', `answer:${message.id}:${c.source_id}`),
          state.doc?.spans.some(s => s.id === c.source_id) ? showButton([c.source_id], `answer:${message.id}:${c.source_id}`) : null)))));
  } else if (!notFound) {
    article.append(h('p', { class: 'answer-note' }, 'Подходящих мест в договоре не нашлось. Попробуйте спросить другими словами.' + gapNote(state.doc)));
  }
  return article;
}

// --- Чью сторону читаем и тип договора ------------------------------------------------
// Стороны по типу договора (app/config.py: PROFILES, PARTIES). Первая сторона: выбор по умолчанию.
// От стороны зависят замечания и вопрос контрагенту (punkt_v2/risks.py, PARTY_LABELS).
const SIDES = {
  employment: [['employee', 'Работник'], ['employer', 'Работодатель']],
  services: [['client', 'Заказчик'], ['provider', 'Исполнитель']],
  supply: [['buyer', 'Покупатель'], ['seller', 'Поставщик']],
  works: [['client', 'Заказчик'], ['provider', 'Подрядчик']],
  lease: [['tenant', 'Арендатор'], ['landlord', 'Арендодатель']],
};
const BOTH_SIDES = ['neutral', 'Обе стороны'];
const PARTY_NAMES = Object.fromEntries([...Object.values(SIDES).flat(), BOTH_SIDES, ['provider', 'Исполнитель']]);
const PROFILE_NAMES = { employment: 'Трудовой договор', services: 'Услуги', supply: 'Поставка или купля-продажа',
                        lease: 'Аренда или наём', works: 'Подряд', other: 'Другой договор' };
const AUTO_SIDE_KEY = 'punkt.autoSide';
const GUESSED_KEY = 'punkt.guessedSide';  // сторону выбрал Пункт, человек её ещё не подтвердил

// Варианты стороны для типа договора; сторона из другого типа (сервер её допускает) тоже видна.
// names: как стороны называются в этом договоре (brief.party_names: у найма наниматель и наймодатель).
function sidesFor(profile, current, names = {}) {
  const sides = (SIDES[profile] ? [...SIDES[profile], BOTH_SIDES] : [BOTH_SIDES]).map(([value, label]) => [value, names[value] || label]);
  return current && !sides.some(([value]) => value === current) && PARTY_NAMES[current]
    ? [[current, PARTY_NAMES[current]], ...sides] : sides;
}

function defaultParty(profile) {
  return SIDES[profile]?.[0][0] || 'neutral';
}

// Договор загружен здесь со стороной «обе», тип ещё не известен. Когда разбор определит тип, сторону
// выберем сами (работник, заказчик…), один раз. Список в localStorage: переживает перезагрузку страницы.
function autoSideIds(key = AUTO_SIDE_KEY) {
  try { return new Set(JSON.parse(localStorage.getItem(key) || '[]')); } catch { return new Set(); }
}

function setAutoSide(id, on, key = AUTO_SIDE_KEY) {
  const ids = autoSideIds(key);
  if (on) ids.add(id); else ids.delete(id);
  try { localStorage.setItem(key, JSON.stringify([...ids].slice(-50))); } catch { /* без памяти: сторона останется «обе» */ }
}

// Какую сторону поставить договору сам Пункт: только после разбора, только если человек её не выбирал.
function autoParty(doc, wanted) {
  if (!wanted || !READY.has(doc.status) || doc.party !== 'neutral') return '';
  const party = defaultParty(doc.profile);
  return party === 'neutral' ? '' : party;
}

// Включено облако, а договор загрузили без него. Сохранённых ответов облака у него нет, поэтому новая сторона
// запустит разбор заново, и договор ушёл бы в облако без просьбы человека: сторону он выберет сам.
function newToCloud(doc, health) {
  if (health?.place !== 'cloud' || !(health.fields_model || health.risks_model)) return false;
  return ![doc.analysis?.fields_model, doc.analysis?.risks_model]
    .some(step => step?.provider === 'dev_cloud' || step?.reason === 'cloud_not_allowed');
}

async function autoSide(doc) {
  const wanted = autoSideIds().has(doc.id);
  if (!wanted || ACTIVE.has(doc.status) || newToCloud(doc, state.health)) return null;
  setAutoSide(doc.id, false);
  const party = autoParty(doc, wanted);
  if (!party) return null;
  try {
    const updated = await api(`/api/documents/${doc.id}`, { method: 'PATCH', json: contextBody(doc, { party }) });
    setAutoSide(doc.id, true, GUESSED_KEY);
    return updated;
  } catch {
    return null;  // сторону уже поменяли в другом окне: остаётся та, что есть
  }
}

// Тело PATCH для смены стороны или типа: только изменённые поля и их токены.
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

// Сторону Пункт сам не выбрал (договор ещё не был в облаке, newToCloud): её выбирает человек, в списке стоит «выберите».
function needsSide(doc) {
  return Boolean(autoParty(doc, autoSideIds().has(doc.id)));
}

// Слова перед списком стороны: «вы – наниматель», но «читаю за обе стороны».
function sideWord(party) {
  return party === 'neutral' ? 'читаю за' : 'вы –';
}

// Варианты списка стороны: [значение, слово]. Пусто: выбирать не из чего. pick: сторону ещё не назвали.
function sideOptions(doc, pick) {
  const sides = sidesFor(doc.profile, doc.party, doc.brief?.party_names).map(([value, label]) => [value, label.toLowerCase()]);
  return sides.length < 2 ? [] : pick ? [['', 'выберите'], ...sides] : sides;
}

// Человек сам назвал сторону или подтвердил выбранную.
function sideChosen(id) {
  setAutoSide(id, false);
  setAutoSide(id, false, GUESSED_KEY);
}

// Есть что терять при смене стороны или типа: сервер сбрасывает ответы и решения (app/review_history.py).
function hasWork(doc) {
  return (doc.messages || []).length > 0 || (doc.findings || []).some(f => f.status && f.status !== 'open');
}

const WAIT_TEXT = 'Дождитесь окончания разбора.';

function renderContext(doc) {
  const box = $('context');
  box.hidden = doc.profile === 'auto' || !(READY.has(doc.status) || ACTIVE.has(doc.status));
  if (box.hidden) return;
  const busy = ACTIVE.has(doc.status) || state.switching, pick = needsSide(doc);
  const sides = sideOptions(doc, pick), side = $('side');
  fillChoice($('profile'), doc, Object.entries(PROFILE_NAMES), PROFILE_NAMES[doc.profile] ? doc.profile : 'other', busy);
  fillChoice(side, doc, sides, pick ? '' : doc.party, busy);
  side.classList.toggle('pick', pick);
  $('side-part').hidden = $('side-dot').hidden = !sides.length;
  $('side-word').textContent = sideWord(side.value);
  if (!busy && $('context-error').textContent === WAIT_TEXT) $('context-error').textContent = '';
}

// Список не трогаем, пока в договоре то же самое: перерисовка закрыла бы его или сбила бы выбор.
// Не disabled, а aria-disabled: disabled снимает фокус с клавиатуры.
function fillChoice(select, doc, options, value, busy) {
  select.setAttribute('aria-disabled', String(busy));
  const shown = JSON.stringify([doc.id, value, options]);
  if (select.dataset.shown === shown) return;
  select.dataset.shown = shown;
  if (state.stepping === select.id) state.stepping = '';
  select.replaceChildren(...options.map(([key, label]) => h('option', { value: key, disabled: !key }, label)));
  select.value = value;
}

// Вернуть в списки то, что в договоре: передумали или сервер не принял.
function resetContext() {
  state.stepping = '';
  for (const id of ['profile', 'side']) delete $(id).dataset.shown;
  if (state.doc) renderContext(state.doc);
}

function applyChoice(select) {
  state.stepping = '';
  if (select.value) changeContext(select.id === 'side' ? { party: select.value } : { profile: select.value });
}

// Выбор в открытом списке (мышь, Enter, палец) разбираем сразу. В закрытом стрелки и буквы меняют значение на каждом
// шаге: такой выбор ждёт Enter или ухода с поля, Esc возвращает прежнее.
function setupChoice(id) {
  const select = $(id);
  let typedAt = 0;  // в закрытом списке значение меняется сразу за клавишей; выбор в открытом приходит позже
  let pressed = false, picked = 0;
  const waiting = () => select.getAttribute('aria-disabled') === 'true';
  const refuse = event => { event.preventDefault(); $('context-error').textContent = WAIT_TEXT; };
  const apply = () => { clearTimeout(picked); picked = 0; applyChoice(select); };
  const undo = () => { clearTimeout(picked); picked = 0; resetContext(); };
  select.addEventListener('mousedown', event => { typedAt = 0; pressed = true; if (waiting()) refuse(event); });
  select.addEventListener('keydown', event => {
    if (['Tab', 'Shift', 'Control', 'Alt', 'Meta'].includes(event.key) || event.ctrlKey || event.metaKey) return;
    if (waiting()) { refuse(event); return; }
    typedAt = event.key === 'Enter' ? 0 : performance.now();
    if (event.key === 'Enter' && (state.stepping === id || id === 'side')) { event.preventDefault(); apply(); }
    if (event.key === 'Escape' && state.stepping === id) { event.preventDefault(); undo(); }
  });
  select.addEventListener('change', () => {
    if (id === 'side') $('side-word').textContent = sideWord(select.value);
    if (typedAt && performance.now() - typedAt < 100) { state.stepping = id; return; }
    // Chrome отдаёт change и на Esc в открытом списке, если в нём листали: сразу за ним придёт отпущенная Esc.
    const doc = state.doc?.id;
    clearTimeout(picked);
    picked = setTimeout(() => { if (state.doc?.id === doc) apply(); }, 300);
  });
  select.addEventListener('keyup', event => { if (event.key === 'Escape' && picked) undo(); });
  // Щелчок без нажатия на само поле: так Chrome сообщает, что в открытом списке вариант выбран (в том числе прежний).
  select.addEventListener('click', () => { if (pressed) pressed = false; else if (!waiting()) apply(); });
  select.addEventListener('blur', () => {
    // Переключились в другое окно: фокус вернётся сюда же, выбор ещё не закончен.
    if (state.stepping !== id || document.activeElement === select) return;
    const doc = state.doc?.id;
    setTimeout(() => { if (state.stepping === id && state.doc?.id === doc) apply(); });  // сначала фокус встанет на новое место
  });
}

// Смена стороны или типа: PATCH с токенами; сервер сам ставит разбор заново (punkt_v2/api.py: patch_document).
// confirmed: человек уже согласился, что ответы и решения сбросятся.
async function changeContext(patch, confirmed = false) {
  const doc = state.doc;
  if (!doc || state.switching) return;
  if (ACTIVE.has(doc.status)) { resetContext(); $('context-error').textContent = WAIT_TEXT; return; }
  const body = contextBody(doc, patch);
  if (!body) {
    if (!patch.party) return;
    sideChosen(doc.id);  // назвали уже выбранную сторону: подтвердили её
    renderContext(doc);
    return;
  }
  if (!confirmed && hasWork(doc)) {
    state.pendingPatch = patch;
    $('reset').showModal();
    $('reset-no').focus();
    return;
  }
  state.switching = true;
  $('context-error').textContent = '';
  renderContext(doc);
  try {
    const seen = state.health?.place;
    await flushDrafts();  // заметки сначала: после разбора старые токены замечаний не подойдут
    checkCloudChange(seen);
    const updated = await api(`/api/documents/${doc.id}`, { method: 'PATCH', json: body });
    if (patch.party || body.party) sideChosen(doc.id);
    if (!patch.party && body.party && body.party !== 'neutral') setAutoSide(doc.id, true, GUESSED_KEY);  // сменили тип, сторону к нему подобрал Пункт
    if (state.doc?.id !== doc.id) return;
    state.doc = updated;
    state.view += 1;  // прежний опрос больше не нужен: новый разбор опрашиваем заново
    const view = state.view;
    $('answer-live').textContent = 'Разбираем договор заново.';
    setTimeout(() => poll(view), 900);
  } catch (error) {
    if (state.doc?.id === doc.id) { resetContext(); $('context-error').textContent = failText(error); }
  } finally {
    state.switching = false;
    if (state.doc?.id === doc.id) renderDocument();
  }
}

// --- Решения по замечаниям и заметки ----------------------------------------------------
// Подписи те же, что в «Моём итоге» (app/brief.py: FINDING_STATUS). Повторное нажатие снимает решение.
const DECISIONS = [['discuss', 'Спрошу контрагента'], ['accepted', 'Меня устраивает']];
// resolved: прежняя кнопка «Не важно», в сохранённых договорах значит то же, что «Меня устраивает».
const decision = finding => finding.status === 'resolved' ? 'accepted' : finding.status || 'open';

async function decide(docId, findingId, status) {
  const finding = state.doc?.id === docId && state.doc.findings.find(f => f.id === findingId);
  if (!finding || ACTIVE.has(state.doc.status)) return;
  const key = `${docId}|finding|${findingId}`;
  try {
    const token = finding.edit_tokens?.status;
    const updated = await api(`/api/documents/${docId}/findings/${encodeURIComponent(findingId)}`,
      { method: 'PATCH', json: { status, ...(token ? { expected: { status: token } } : {}) } });
    applyFinding(docId, updated);
    setSaveState(key, '');  // решение видно по самой кнопке, диктору говорим словами
    $('answer-live').textContent = status === 'open' ? 'Решение снято.' : 'Решение сохранено, попадёт в «Мой итог».';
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
}

function noteEditor(key, id, title, text, target) {
  const area = h('textarea', { id, rows: 2, maxLength: 6000, value: text,
    oninput: () => editDraft(key, area.value, target), onchange: () => saveDraft(key).catch(() => {}),
    onblur: () => { if (state.attentionStale) setTimeout(() => { renderAttention(state.doc, true); rescueDrafts(state.doc.id); }); } });
  return h('div', { class: 'note-body' },
    h('label', { for: id }, 'Заметка', h('span', { class: 'visually-hidden' }, ` к замечанию «${title}»`)), area,
    h('button', { type: 'button', class: 'button small', onclick: () => saveDraft(key).catch(() => {}) }, 'Сохранить заметку'));
}

// Черновик живёт, пока сервер его не принял. target(): адрес, поле и токен той версии, которую человек видел.
function editDraft(key, text, target) {
  const prior = state.drafts.get(key);
  state.drafts.set(key, { docId: state.doc.id, text, target: prior?.target || target() });
  setSaveState(key, '');
}

function saveDraft(key) {
  if (state.saving.has(key)) return state.saving.get(key).then(() => saveDraft(key));  // дописанное уйдёт следом, с новым токеном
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
        const item = field === 'notes' ? state.doc : state.doc.findings.find(f => f.id === result.id);
        if (item) {
          // Другие поля на экране прежние, оставляем их токены.
          item[field] = result[field];
          item.edit_tokens = { ...item.edit_tokens, [field]: result.edit_tokens?.[field] };
        }
      }
      setSaveState(key, state.drafts.has(key) ? '' : 'Сохранено.');
    } catch (error) {
      setSaveState(key, failText(error, true), true);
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

// typed: человек набрал текст, при обновлении страницы он пропадёт.
function failText(error, typed = false) {
  if (error.code !== 'edit_conflict') return error.message;
  return 'Договор изменили в другом окне или разобрали заново. '
    + (typed ? 'Скопируйте свой текст и обновите страницу: после обновления его здесь не будет.' : 'Обновите страницу, чтобы увидеть, что там сейчас.');
}

function renderNotes(doc, ready) {
  $('notes-box').hidden = !ready;
  if (!ready) return;
  const key = `${doc.id}|notes`, area = $('notes');
  area.dataset.key = key;
  const saved = $('notes-box').querySelector('[data-save-state]');
  if (saved.dataset.saveState !== key) {  // открыли другой договор: «Сохранено» и ошибка были про прежний
    saved.dataset.saveState = key;
    setSaveState(key, state.drafts.has(key) ? 'Заметка ещё не сохранена.' : '', state.drafts.has(key));
  }
  // Человек стоит в поле, но ничего не набрал: показываем текст с сервера, иначе он сохранил бы поверх него прежний.
  const text = state.drafts.get(key)?.text ?? doc.notes ?? '';
  if (area.value !== text && (document.activeElement !== area || !state.drafts.has(key))) area.value = text;
}

// --- Место в договоре -------------------------------------------------------------------
// Полный текст пункта и картинка страницы (GET …/files/{file}/pages/{page}.png) с рамкой
// вокруг фрагмента по bbox. Нет картинки (не готова, формат без страниц): только текст.
function showSource(ids, index = 0) {
  const doc = state.doc;
  const spans = (ids || []).map(id => doc?.spans.find(s => s.id === id)).filter(Boolean);
  if (!spans.length) return;
  if ($('contract').open) { showInContract(spans, spans[index]); return; }
  renderSource(spans, index);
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
  img.addEventListener('load', () => showMark(sheet.parentElement, sheet.querySelector('.mark.active')));
  page.append(h('p', { class: 'viewer-caption' },
    `Страница ${span.page}${file.pages > 1 ? ` из ${file.pages}` : ''}. Место выделено рамкой.`),
    h('div', { class: 'sheet-scroll' }, sheet));
}

// Прокрутить к рамке только лист: scrollIntoView двигал и само окно, и «Закрыть» уходила за край экрана.
function showMark(box, mark) {
  if (!box || !mark) return;
  const at = box.getBoundingClientRect(), to = mark.getBoundingClientRect();
  box.scrollTop += to.top - at.top - Math.max(8, (at.height - to.height) / 2);  // рамка выше листа: видно её начало
  box.scrollLeft += to.left - at.left - 8;
}

// Рамка фрагмента: bbox [x0, y0, x1, y1] в долях страницы → CSS. Нет или кривой bbox: пустая строка.
function boxStyle(bbox) {
  if (!Array.isArray(bbox) || bbox.length !== 4) return '';
  const [x0, y0, x1, y1] = bbox.map(v => Math.max(0, Math.min(1, Number(v))));
  if (![x0, y0, x1, y1].every(Number.isFinite) || x1 <= x0 || y1 <= y0) return '';
  const pct = v => `${+(v * 100).toFixed(3)}%`;
  return `left:${pct(x0)};top:${pct(y0)};width:${pct(x1 - x0)};height:${pct(y1 - y0)}`;
}

// --- Название договора ------------------------------------------------------------------
// PATCH title: только подпись в Пункте. Имя файла (doc.files[].name) не меняется, оно в «О разборе».

function renderTitle(doc) {
  document.title = `${doc.title} · Пункт`;
  $('doc-title').textContent = doc.title || 'Договор';
  $('doc-title').title = doc.files.length ? `Исходный файл: ${doc.files.map(f => f.name).join(', ')}` : '';
}

function openRename() {
  if (!state.doc) return;
  $('rename-input').value = state.doc.title || '';
  $('title-line').hidden = true;
  $('rename').hidden = false;
  $('rename-input').focus();
  $('rename-input').select();
}

function closeRename(focus = true) {
  $('rename').hidden = true;
  $('title-line').hidden = false;
  $('rename-error').textContent = '';
  if (focus) $('rename-open').focus();
}

async function saveRename() {
  const doc = state.doc, title = $('rename-input').value.trim().replace(/\s+/g, ' ');
  if (!doc || $('rename-save').disabled) return;
  if (!title) { $('rename-error').textContent = 'Введите название.'; $('rename-input').focus(); return; }
  if (title === doc.title) { closeRename(); return; }
  $('rename-save').disabled = true;
  try {
    const token = doc.edit_tokens?.title;
    const updated = await api(`/api/documents/${doc.id}`,
      { method: 'PATCH', json: { title, ...(token ? { expected: { title: token } } : {}) } });
    if (state.doc?.id !== doc.id) return;
    // Только название: остальное могло уйти вперёд, пока ждали ответ.
    state.doc.title = updated.title;
    state.doc.edit_tokens = { ...state.doc.edit_tokens, title: updated.edit_tokens?.title };
    closeRename();
    renderDocument();
    $('answer-live').textContent = 'Название сохранено.';
  } catch (error) {
    if (state.doc?.id === doc.id) $('rename-error').textContent = failText(error, true);
  } finally {
    $('rename-save').disabled = false;
  }
}

// --- Вопросы контрагенту и отбор замечаний -------------------------------------------------

// Вопросы для письма: только отмеченное «Спрошу контрагента», сколько отметок, столько и вопросов.
// Не отмечено ничего: все замечания модели без решения, замечания правил сами в письмо не попадают.
function openQuestions(doc) {
  const asked = visibleFindings(doc).filter(f => findingView(f).question), marked = asked.filter(f => decision(f) === 'discuss');
  return marked.length ? marked : asked.filter(f => decision(f) === 'open' && f.found_by === 'model');
}

function questionsText(doc) {
  const spans = new Map(doc.spans.map(s => [s.id, s]));
  const lines = openQuestions(doc).map((finding, i) => {
    const found = (finding.source_ids || []).map(id => spans.get(id)).filter(Boolean);
    const clauses = [...new Set(found.map(s => s.clause).filter(Boolean))];
    const pages = [...new Set(found.map(s => s.page).filter(Boolean))];
    const files = doc.files.length > 1 ? [...new Set(found.map(s => s.file_name).filter(Boolean))] : [];
    const place = clauses.length ? `${clauses.length > 1 ? 'Пункты' : 'Пункт'} ${clauses.slice(0, 5).join(', ')}${clauses.length > 5 ? ' и другие' : ''}`
      : pages.length ? `Страница ${pages.join(', ')}` : '';
    const address = [place, files.length ? `(${files.join(', ')})` : ''].filter(Boolean).join(' ');
    return `${i + 1}. ${address ? `${address}: ` : ''}${findingView(finding).question.replace(/\s+/g, ' ').trim()}`;
  });
  return lines.length ? `Вопросы по договору «${doc.title}»:\n\n${lines.join('\n')}` : '';
}

// Почему копировать нечего. Пусто: вопросы есть.
function noQuestionsReason(doc) {
  if (openQuestions(doc).length) return '';
  return visibleFindings(doc).some(f => decision(f) === 'open')
    ? 'Отметьте замечания кнопкой «Спрошу контрагента».'
    : 'Вопросов не осталось: по всем вы решили «Меня устраивает».';
}

// Отбор по тому, что уже написано на карточке: важность и ваше решение.
function findingFilters(findings) {
  const count = test => findings.filter(test).length;
  return [
    { group: '', items: [['all', 'все', findings.length]] },
    { group: 'Важность', items: Object.values(SEVERITY_LABELS).map(label =>
      [`mark:${label}`, label, count(f => findingView(f).status === label)]) },
    { group: 'Ваше решение', items: [['open', 'Без решения'], ...DECISIONS].map(([value, label]) =>
      [`status:${value}`, label, count(f => decision(f) === value)]) },
  ];
}

function matchesFilter(finding, filter) {
  if (filter.startsWith('mark:')) return findingView(finding).status === filter.slice(5);
  if (filter.startsWith('status:')) return decision(finding) === filter.slice(7);
  return true;
}

// Карточка, по которой только что решили, не исчезает из-под руки: отбор обновится, когда его выберут снова.
function shownFindings(findings) {
  return findings.filter(f => matchesFilter(f, state.findingFilter) || state.findingKept.has(f.id));
}

function resetFindingTools() {
  state.findingFilter = 'all';
  state.findingKept = new Set();
  $('finding-filter').replaceChildren();
  state.copied = 0;
  $('copy-state').textContent = '';
  $('copy-text').hidden = true;
}

function renderFindingTools(findings) {
  $('finding-tools').hidden = !findings.length;
  if (!findings.length) return;
  const reason = noQuestionsReason(state.doc), copy = $('copy-questions'), status = $('copy-state');
  copy.setAttribute('aria-disabled', String(Boolean(reason)));
  copy.textContent = copyLabel(openQuestions(state.doc).length, state.findingFilter, state.copied);
  if (reason) { status.textContent = reason; $('copy-text').hidden = true; }
  else if (status.textContent && status.dataset.count !== String(openQuestions(state.doc).length)) {
    status.textContent = '';  // текст ниже относится к прежнему набору вопросов
    $('copy-text').hidden = true;
  }
  $('finding-filter-box').hidden = findings.length < 2;
  const select = $('finding-filter');
  const groups = findingFilters(findings).map(({ group, items }) =>
    ({ group, items: items.filter(([value, , n]) => n || value === state.findingFilter) })).filter(g => g.items.length);
  const signature = JSON.stringify(groups);
  if (select.dataset.signature === signature && select.options.length) return;  // не закрываем раскрытый список
  select.dataset.signature = signature;
  select.replaceChildren(...groups.flatMap(({ group, items }) => {
    const options = items.map(([value, label, n]) => h('option', { value }, `${label} (${n})`));
    return group ? [h('optgroup', { label: group }, options)] : options;
  }));
  select.value = state.findingFilter;
}

function chooseFilter(value) {
  state.findingFilter = value;
  state.findingKept = new Set(visibleFindings(state.doc).filter(f => matchesFilter(f, value)).map(f => f.id));
  renderAttention(state.doc, true);
}

// Копируются все нерешённые вопросы, даже если на экране отобрана часть: тогда это написано на кнопке.
function copyLabel(count, filter, copied) {
  if (copied) return `Скопировано: ${copied}`;
  return filter === 'all' || !count ? 'Скопировать вопросы контрагенту' : `Скопировать все вопросы: ${count}`;
}

let copyTimer = 0;
async function copyQuestions() {
  const doc = state.doc, copy = $('copy-questions'), status = $('copy-state'), area = $('copy-text');
  const text = questionsText(doc);
  if (!text) return;  // причина уже написана рядом
  const n = openQuestions(doc).length;
  area.hidden = true;
  try {
    await navigator.clipboard.writeText(text);
    status.textContent = '';
    if (state.doc?.id !== doc.id) return;
    // Кнопка на две секунды говорит, что готово; ширину держим, чтобы ряд не прыгал.
    clearTimeout(copyTimer);
    if (!state.copied) copy.style.minWidth = `${copy.offsetWidth}px`;
    state.copied = n;
    renderFindingTools(visibleFindings(doc));
    $('answer-live').textContent = `Скопировано: ${plural(n, 'вопрос', 'вопроса', 'вопросов')}.`;
    copyTimer = setTimeout(() => {
      state.copied = 0;
      copy.style.minWidth = '';
      if (state.doc) renderFindingTools(READY.has(state.doc.status) ? visibleFindings(state.doc) : []);
    }, 2000);
  } catch {
    status.dataset.count = String(n);
    status.textContent = 'Браузер не дал доступ к буферу обмена. Текст ниже выделен, скопируйте его сами: Ctrl+C или ⌘C.';
    area.value = text;
    area.hidden = false;
    area.focus();
    area.select();
  }
}

// --- Договор рядом с разбором ---------------------------------------------------------------
// Один и тот же <dialog>: на широком экране панель (show), на узком окно на весь экран (showModal).
const WIDE = '(min-width: 900px)';

function openContract() {
  const panel = $('contract');
  if (panel.open || !state.doc) return;
  renderContract(state.doc, true);
  if (window.matchMedia(WIDE).matches) panel.show(); else panel.showModal();
  document.body.classList.add('with-contract');
  $('contract-toggle').setAttribute('aria-expanded', 'true');
  $('contract-toggle').textContent = 'Закрыть договор';
  $('contract-close').focus();
}

function closeContract(focus = true) {
  const panel = $('contract');
  if (!panel.open) return;
  panel.close();
  contractClosed(focus);
}

function contractClosed(focus) {
  document.body.classList.remove('with-contract');
  $('contract-toggle').setAttribute('aria-expanded', 'false');
  $('contract-toggle').textContent = 'Открыть договор';
  if (focus) $('contract-toggle').focus();
}

// Весь текст по порядку: файл (если их несколько), страница, пункты. Перерисовываем, только если текст другой.
function renderContract(doc, force = false) {
  const box = $('contract-text');
  if (!force && !$('contract').open) return;
  const key = `${doc.id}:${doc.source_revision}:${doc.spans.length}`;
  if (box.dataset.key === key) return;
  box.dataset.key = key;
  const parts = [];
  let file = '', page = '';
  for (const span of doc.spans) {
    if (doc.files.length > 1 && span.file_id !== file) {
      parts.push(h('h3', { class: 'contract-file' }, span.file_name || doc.files.find(f => f.id === span.file_id)?.name || 'Файл'));
      page = '';
    }
    file = span.file_id;
    if (span.page && span.page !== page) parts.push(h('p', { class: 'contract-page' }, `стр. ${span.page}`));
    page = span.page || page;
    parts.push(h('p', { class: 'contract-clause', 'data-span': span.id }, tidy(span.text)));
  }
  box.replaceChildren(...(parts.length ? parts : [h('p', {}, 'Текст появится после разбора.')]));
}

// target: место, к которому прокрутить; выделяем все.
function showInContract(spans, target = spans[0]) {
  const box = $('contract-text'), ids = new Set(spans.map(s => s.id));
  let first = null;
  for (const el of box.querySelectorAll('[data-span]')) {
    const active = ids.has(el.dataset.span);
    el.classList.toggle('active', active);
    if (el.dataset.span === target.id) first = el;
  }
  if (!first) return;
  box.scrollTop += first.getBoundingClientRect().top - box.getBoundingClientRect().top - box.clientHeight / 4;
  $('answer-live').textContent = `В договоре показано: ${where(target.clause, target.page) || 'нужное место'}.`;
}

function setupContract() {
  const panel = $('contract');
  $('contract-toggle').addEventListener('click', () => (panel.open ? closeContract() : openContract()));
  $('contract-close').addEventListener('click', () => closeContract());
  // Esc: на телефоне окно закрывает сам браузер (cancel), панель закрываем здесь. Окно поверх страницы закрывается первым.
  panel.addEventListener('cancel', event => { event.preventDefault(); closeContract(); });
  document.addEventListener('keydown', event => {
    if (event.key !== 'Escape' || event.defaultPrevented || !panel.open || document.querySelector('dialog:modal')) return;
    // Человек пишет вопрос или заметку: панель закрываем, курсор оставляем в поле.
    closeContract(!document.activeElement?.matches('input, textarea, select'));
  });
  // Повернули телефон или сузили окно: тот же договор на том же месте, но уже окном (или панелью).
  window.matchMedia(WIDE).addEventListener('change', event => {
    if (!panel.open) return;
    const top = $('contract-text').scrollTop;
    panel.close();
    if (event.matches) panel.show(); else panel.showModal();
    $('contract-text').scrollTop = top;
  });
}

function setupTitleAndQuestions() {
  $('rename-open').addEventListener('click', openRename);
  $('rename-cancel').addEventListener('click', () => closeRename());
  $('rename').addEventListener('submit', event => { event.preventDefault(); saveRename(); });
  $('rename').addEventListener('keydown', event => { if (event.key === 'Escape') { event.preventDefault(); closeRename(); } });
  $('copy-questions').addEventListener('click', copyQuestions);
  $('finding-filter').addEventListener('change', event => chooseFilter(event.target.value));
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
  const notes = $('notes');
  const target = () => ({ path: `/api/documents/${state.doc.id}`, field: 'notes', token: state.doc.edit_tokens?.notes });
  notes.addEventListener('input', () => editDraft(notes.dataset.key, notes.value, target));
  notes.addEventListener('change', () => saveDraft(notes.dataset.key).catch(() => {}));
  $('notes-save').addEventListener('click', () => saveDraft(notes.dataset.key).catch(() => {}));
  // Скачать итог: сначала отправить несохранённые заметки, иначе их не будет в файле.
  for (const id of ['download-brief', 'download-full']) {
    $(id).addEventListener('click', async event => {
      closeDownloads();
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
  setupMode();
  setupUpload();
  setupDocumentTools();
  setupContextAndAbout();
  setupTitleAndQuestions();
  setupContract();
  $('ask').addEventListener('submit', event => { event.preventDefault(); ask(); });
  $('question').addEventListener('input', renderQuestionCount);
  // Уходим к другому договору: несохранённые заметки отправляем (у черновика свой адрес и токен).
  window.addEventListener('hashchange', () => { flushDrafts(); route(); });
  try { await loadHealth(); } catch { renderMode(); }
  route(true);
});
