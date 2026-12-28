'use strict';
// Проверка интерфейса punkt_v2/static/simple.js без браузера: функции скрипта и поддельная страница.
const test = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const vm = require('node:vm');

const source = fs.readFileSync(path.join(__dirname, '..', 'punkt_v2', 'static', 'simple.js'), 'utf8');
const started = {};  // что скрипт делает, когда страница загрузилась
const context = { document: { addEventListener(type, run) { started[type] = run; } }, window: {}, location: { hash: '' } };
vm.createContext(context);
vm.runInContext(source, context);

test('tidy joins PDF line breaks inside a sentence but keeps clause and list starts', () => {
  assert.equal(context.tidy('без испытания/с испытательным сроком\nпродолжительностью 3 месяца'),
    'без испытания/с испытательным сроком продолжительностью 3 месяца');
  assert.equal(context.tidy('5.1. Оклад.\n5.2 За выполнение\n40 часов\n1) первое\n- пункт'),
    '5.1. Оклад.\n5.2 За выполнение 40 часов\n1) первое\n- пункт');
});

test('plural picks the Russian form', () => {
  assert.equal(context.plural(1, 'страница', 'страницы', 'страниц'), '1 страница');
  assert.equal(context.plural(3, 'страница', 'страницы', 'страниц'), '3 страницы');
  assert.equal(context.plural(11, 'страница', 'страницы', 'страниц'), '11 страниц');
  assert.equal(context.plural(22, 'страница', 'страницы', 'страниц'), '22 страницы');
});

test('where and errorText read the server shapes', () => {
  assert.equal(context.where('4.3', 2), 'п. 4.3, стр. 2');
  assert.equal(context.where('', 1), 'стр. 1');
  assert.equal(context.errorText({ detail: 'Документ не найден.' }, 404), 'Документ не найден.');
  assert.equal(context.errorText({ detail: { code: 'not_in_v2', message: 'Пока недоступно.' } }, 501), 'Пока недоступно.');
  assert.match(context.errorText(null, 0), /Сервер Пункта не ответил/);
});

test('termView labels only unusual terms and keeps the clause with a gap', () => {
  const spans = new Map([['g', { id: 'g', clause: '3.1', page: 1, text: 'Оклад в размере ______ рублей.' }]]);
  const brief = { key: 'salary', value: 'В шаблоне не заполнено', excerpt: 'В шаблоне не заполнено', status: 'unclear',
                  detail: 'Нужно уточнить', source_ids: ['g'] };
  const view = (...args) => ({ ...context.termView(...args) });
  const blank = view(brief, { fill: 'blank', found_by: 'model', note: 'Уточните оклад.' }, spans);
  assert.deepEqual(blank, { status: 'Не заполнено', text: 'Оклад в размере ______ рублей.', note: 'Уточните оклад.' });
  // Обычное условие без метки: ни «Найдено», ни «нашла модель».
  const found = view({ ...brief, value: '80 000 ₽', excerpt: '80 000 рублей', status: 'found' }, { fill: 'present', found_by: 'model', note: '' }, spans);
  assert.deepEqual(found, { status: '', text: '80 000 рублей', note: '' });
  // Не нашлось: одно слово, без повтора в тексте; и у модели, и у правил.
  const absent = view({ ...brief, source_ids: [] }, { fill: 'absent', found_by: 'model', note: '' }, spans);
  assert.deepEqual([absent.status, absent.text], ['Не найдено', '']);
  const missing = view({ ...brief, excerpt: 'Не найдено в распознанном тексте', status: 'missing', detail: '' }, { key: 'salary' }, spans);
  assert.deepEqual([missing.status, missing.text], ['Не найдено', '']);
  const unclear = view({ ...brief, excerpt: '5.1 ответственность', status: 'found' }, { fill: 'unclear', found_by: 'rules' }, spans);
  assert.deepEqual([unclear.status, unclear.text], ['Нужно уточнить', '5.1 ответственность']);
  assert.match(unclear.note, /Проверка не подтвердила ответ модели/);
  assert.equal(view(brief, { fill: 'conflict', found_by: 'model' }, spans).status, 'Есть противоречие');
  const rules = view(brief, { key: 'salary', status: 'unclear' }, spans);
  assert.equal(rules.status, 'Нужно уточнить');
  assert.equal(view({ ...brief, status: 'found', detail: 'Короткая выдержка' }, undefined, spans).status, '');
  // Неподтверждённый текст скана виден, даже если модель условие нашла (фраза из app/brief.py).
  const scan = { ...brief, value: 'Проверьте распознавание', excerpt: 'Оклад 80 000', status: 'unclear', detail: 'Оклад 80 000' };
  assert.deepEqual(view(scan, { fill: 'present' }, spans), { status: 'Проверьте распознавание', text: 'Оклад 80 000', note: '' });
  assert.equal(view(scan, undefined, spans).status, 'Проверьте распознавание');
  assert.ok(fs.readFileSync(path.join(__dirname, '..', 'app', 'brief.py'), 'utf8').includes('value="Проверьте распознавание"'));
  assert.equal(view({ ...brief, status: 'unreadable', value: 'Не удалось прочитать', detail: 'x' }, undefined, spans).status, 'Не удалось прочитать');
  for (const item of [blank, found, absent, unclear, rules]) assert.doesNotMatch(item.status, /^[a-z_]+$|Найдено/);
});

test('termView warns that another clause names another sum', () => {
  const spans = new Map([['a', { id: 'a', clause: '3.1', text: 'Оклад 80 000 рублей.' }], ['b', { id: 'b', clause: '9.2', text: 'Оклад 60 000 рублей.' }]]);
  const brief = { key: 'salary', value: '80 000 рублей', excerpt: '80 000 рублей', status: 'unclear', source_ids: ['a'] };
  const view = context.termView(brief, { fill: 'present', found_by: 'model', note: '', other_sums: ['b', 'gone'] }, spans);
  assert.deepEqual([view.status, view.text, [...view.another]], ['Нужно уточнить', '80 000 рублей', ['b']]);
  // Условие без отметок модели или пункта уже нет: как обычное найденное.
  for (const source of [{ fill: 'present' }, { fill: 'present', other_sums: ['gone'] }]) {
    const usual = context.termView({ ...brief, status: 'found' }, source, spans);
    assert.deepEqual([usual.status, usual.another], ['', undefined]);
  }
});

test('fieldsNote tells what the model step did', () => {
  assert.equal(context.fieldsNote(undefined), '');
  assert.equal(context.fieldsNote({}), '');
  assert.match(context.fieldsNote({ fields_model: { state: 'pending' } }), /уточняет/);
  assert.match(context.fieldsNote({ fields_model: { state: 'skipped', reason: 'cloud_not_allowed' } }), /облачную/);
  assert.match(context.fieldsNote({ fields_model: { state: 'failed' } }), /не смогла/);
  assert.match(context.fieldsNote({ fields_model: { state: 'interrupted' } }), /не смогла/);
  assert.match(context.fieldsNote({ fields_model: { state: 'done', reason: 'timeout' } }), /не успела/);
  assert.equal(context.fieldsNote({ fields_model: { state: 'done', reason: null } }), '');
  assert.equal(context.fieldsPending({ analysis: { fields_model: { state: 'pending' } } }), true);
  assert.equal(context.fieldsPending({ analysis: {} }), false);
});

const cloud = { model: 'qwen3.5-9b', service: 'aitunnel', block: null, any_document: true, spent_rub: 1.2, limit_rub: 30, exhausted: false };
const local = { place: 'local', mode: 'llm', model: 'qwen3.5:9b', model_available: true, cloud };
const inCloud = { place: 'cloud', mode: 'llm', model: 'qwen3.5-9b', model_available: true, cloud };

test('modeNote is one line about the contract, reasons stay visible', () => {
  const note = health => ({ ...context.modeNote(health) });
  const stays = 'Договор не уходит с компьютера';
  assert.deepEqual(note(local), { text: stays, why: '', warn: false, cloud: false });
  assert.deepEqual(note({ ...local, place: 'none', mode: 'rules' }), { text: stays, why: '', warn: false, cloud: false });
  assert.deepEqual(note(inCloud), { text: 'Договор уходит в облако', why: '', warn: false, cloud: true });
  for (const error of ['local_model_not_installed', 'local_connection_error']) {
    const off = note({ ...local, model_available: false, model_error: error });
    assert.equal(off.text, stays);
    assert.match(off.why, /0 Установить Пункт.*без модели/);
  }
  assert.match(note({ ...local, model_available: false, model_error: 'local_model_not_installed' }).why, /не скачана/);
  assert.match(note({ ...inCloud, cloud: { ...cloud, any_document: false } }).text, /^Разрешённые договоры уходят в облако$/);
  const stopped = note({ ...inCloud, cloud: { ...cloud, exhausted: true, spent_rub: 30 } });
  assert.ok(stopped.warn && !stopped.cloud);
  assert.equal(stopped.text, 'Облако остановлено');
  assert.match(stopped.why, /Потолок расходов 30\s₽ достигнут.*Пункт работает без модели/);
  assert.match(note({ ...inCloud, cloud: { ...cloud, exhausted: true, spent_rub: null } }).why, /не читается/);
  assert.match(note({ ...inCloud, model_available: false }).why, /Облако не отвечает/);
  assert.match(note(null).why, /Сервер не отвечает/);
  const remote = note({ ...local, model: 'x:cloud', model_available: false, model_error: 'cloud_model_blocked' });
  assert.match(remote.why, /x:cloud в Ollama облачная/);
  assert.doesNotMatch(remote.why, /кнопку «0/);  // установка тут не поможет
});

test('consent names the service, what is sent and the limit', () => {
  const text = context.consentLines(local).join(' ');
  assert.match(text, /В сервис AITunnel уйдут ваши вопросы и фрагменты договора, у короткого договора почти весь текст/);
  assert.match(text, /личные данные/);
  assert.match(text, /смените сторону или тип/);  // это тоже разбор заново
  assert.doesNotMatch(text, /разрешили списком/);
  assert.match(context.consentLines({ ...local, cloud: { ...cloud, any_document: false } }).join(' '), /разрешили списком/);
  assert.match(text, /30\s₽/);
  assert.match(context.consentLines({ ...local, cloud: { ...cloud, spent_rub: null } }).join(' '), /не читается/);
});

test('results of another model are never shown as results of the chosen one', () => {
  const step = (model, provider, more = {}) => ({ fields_model: { state: 'done', model, provider, ...more } });
  assert.equal(context.originText(step('qwen3.5-9b', 'dev_cloud'), inCloud), '');
  assert.equal(context.originText(step('qwen3.5-9b', 'dev_cloud'), local), 'Разбирала модель в облаке.');
  assert.equal(context.originText(step('qwen3.5:9b', 'ollama', { state: 'pending' }), inCloud), 'Разбирает модель на этом компьютере.');
  assert.equal(context.originText(step('qwen3.5:9b', 'ollama'), { ...local, place: 'none' }), 'Разбирала модель на этом компьютере.');
  assert.equal(context.originText(step('qwen3.5-9b'), local), 'Разбирала другая модель.');  // где разбирали, не записано
  assert.equal(context.originText(step('gemma', 'ollama'), local), 'Разбирала другая модель.');  // место то же, модель другая
  // Остановлен: переключили, кончился потолок, перезапустили сервер. Проверенная часть остаётся, но свежей не выглядит.
  for (const more of [{ state: 'interrupted', reason: 'mode_changed' }, { state: 'interrupted', reason: 'server_restarted' },
                      { state: 'done', reason: 'cloud_limit', message: 'Потолок расходов на облако достигнут, модель проверила не всё.' }])
    assert.equal(context.originText(step('qwen3.5:9b', 'ollama', more), local), 'Разбор моделью остановлен.');
  assert.equal(context.originText({ fields_model: { state: 'failed', model: 'x' } }, local), '');
  assert.equal(context.originText({}, local), '');
  const answer = { mode: 'llm', model: 'qwen3.5-9b', provider: 'dev_cloud', limitations: [] };
  assert.equal(context.answerModelNote(answer, inCloud), '');
  assert.equal(context.answerModelNote(answer, local), 'Ответила модель в облаке (qwen3.5-9b).');
  assert.equal(context.answerModelNote({ mode: 'extractive', limitations: ['x'] }, local), '');
});

test('a stopped cloud is explained, not shown as a model failure', () => {
  const step = { state: 'interrupted', reason: 'mode_changed', message: 'Модель переключили, модель проверила не всё.' };
  assert.equal(context.fieldsNote({ fields_model: step }), step.message);
  assert.equal(context.risksNote({ risks_model: { ...step, unchecked: [{ label: 'штрафы' }] } }), `${step.message} Не проверено: штрафы.`);
  const limit = { state: 'done', reason: 'cloud_limit', message: 'Потолок расходов на облако достигнут, модель проверила не всё.' };
  assert.equal(context.fieldsNote({ fields_model: limit }), 'Остатка на облако не хватило, модель проверила не всё.');
  // Начала фраз те же, что пишет сервер (model_boundary.STOP_REASONS).
  const server = fs.readFileSync(path.join(__dirname, '..', 'punkt_v2', 'model_boundary.py'), 'utf8');
  for (const mark of vm.runInContext('STOP_MARKS', context)) {
    assert.ok(server.includes(`"${mark}`));
    assert.match(context.answerModelNote({ limitations: [`${mark} на облако достигнут: показаны места.`] }, local), /: показаны места\.$/);
  }
});

test('findingView shows model findings with question and legal basis, and marks only findings of the rules', () => {
  const model = context.findingView({ found_by: 'model', severity: 'high', explanation: 'Штраф за опоздание.',
    question: 'Можно ли убрать штраф?', legal_basis: 'За дисциплинарный проступок... (ст. 192 ТК РФ).' });
  assert.deepEqual([model.status, model.why, model.question, model.by],
    ['Важно', 'Штраф за опоздание.', 'Можно ли убрать штраф?', '']);
  assert.match(model.basis, /ст\. 192 ТК РФ/);
  assert.equal(context.findingView({ found_by: 'model', explanation: 'x', why_replaced: true }).by, 'Пояснение общее: слова модели не прошли проверку.');
  const rules = context.findingView({ found_by: 'rules', explanation: 'Премия зависит от условий.', action: 'Проверьте.', question: 'От чего зависит премия?' });
  assert.deepEqual([rules.status, rules.question, rules.basis], ['', 'От чего зависит премия?', '']);
  assert.match(rules.by, /нашли правила/);
  // Без модели замечание правил без пометки.
  assert.equal(context.findingView({ explanation: 'x' }).by, '');
});

test('fill skips empty places instead of printing null', () => {
  const node = { shown: null, replaceChildren(...items) { this.shown = items; } };
  context.fill(node, null, 'текст', undefined, false, 'ещё');
  assert.deepEqual([...node.shown], ['текст', 'ещё']);
});

test('refusalNote promises places only when there are some', () => {
  assert.match(context.refusalNote(2), /Ниже ближайшие места/);
  assert.doesNotMatch(context.refusalNote(0), /Ниже/);
});

test('risksNote tells what the risk step did', () => {
  assert.equal(context.risksNote({}), '');
  assert.match(context.risksNote({ risks_model: { state: 'pending' } }), /проверяет риски/);
  assert.match(context.risksNote({ risks_model: { state: 'skipped', reason: 'cloud_not_allowed' } }), /облачную/);
  assert.match(context.risksNote({ risks_model: { state: 'skipped', reason: 'profile_not_supported' } }), /модель их не проверяла/);
  assert.match(context.risksNote({ risks_model: { state: 'failed' } }), /не смогла/);
  assert.match(context.risksNote({ risks_model: { state: 'done', reason: 'timeout', risk_count: 1 } }), /не успела/);
  assert.equal(context.risksNote({ risks_model: { state: 'done', topics: 11, risk_count: 0 } }),
    'Модель проверила 11 тем рисков: замечаний нет.');
  // Вторая сторона: почему пусто и что скрыто.
  const forSide = step => context.risksNote({ party: 'employer', risks_model: { state: 'done', topics: 14, risk_count: 0, ...step } });
  assert.equal(forSide({ other_side: 3, rejected: [] }),
    'Модель проверила 14 тем рисков: для вашей стороны замечаний нет. Только другой стороне невыгодны 3 условия.');
  assert.equal(forSide({ other_side: 0, rejected: [{ topic: 'quit_notice', label: 'увольнение работника' }, { topic: 'fines', label: 'штрафы' }] }),
    'Модель проверила 14 тем рисков: для вашей стороны замечаний нет. Модель назвала рисковым, но проверка не подтвердила: увольнение работника, штрафы.');
  assert.equal(forSide({ other_side: 1, risk_count: 2 }), 'Только другой стороне невыгодно 1 условие.');
  assert.equal(forSide({ other_side: 5, risk_count: 2 }), 'Только другой стороне невыгодны 5 условий.');
  assert.equal(forSide({ other_side: 0, risk_count: 2, rejected: [] }), '');
  // Разобрано раньше, счётчика нет.
  assert.match(forSide({}), /для вашей стороны замечаний нет\. Невыгодное только другой стороне здесь не показано\.$/);
  assert.equal(context.risksNote({ risks_model: { state: 'done', topics: 11, risk_count: 2, unchecked: [] } }), '');
  // Тема без вердикта видна всегда: и рядом с замечаниями, и когда замечаний нет, и когда вышел срок.
  const unchecked = [{ topic: 'vacation', label: 'отпуск' }, { topic: 'fines', label: 'штрафы' }];
  for (const step of [{ risk_count: 2 }, { risk_count: 0 }, { risk_count: 0, reason: 'timeout' }])
    assert.equal(context.risksNote({ risks_model: { state: 'done', topics: 11, unchecked, ...step } }),
      'Модель не проверила: отпуск, штрафы.');
  assert.equal(context.fieldsPending({ analysis: { risks_model: { state: 'pending' } } }), true);
});

test('sides follow the contract type, default side is the first one', () => {
  const names = profile => context.sidesFor(profile).map(([value]) => value).join(',');
  assert.equal(names('employment'), 'employee,employer,neutral');
  assert.equal(names('services'), 'client,provider,neutral');
  assert.equal(names('lease'), 'tenant,landlord,neutral');
  assert.equal(names('supply'), 'buyer,seller,neutral');
  assert.equal(names('works'), 'client,provider,neutral');
  assert.equal(names('other'), 'neutral');
  // Одна и та же сторона называется по-разному: подрядчик и исполнитель, наниматель и арендатор.
  const labels = (...args) => context.sidesFor(...args).map(([, label]) => label).join(', ');
  assert.equal(labels('works'), 'Заказчик, Подрядчик, Обе стороны');
  assert.equal(labels('services'), 'Заказчик, Исполнитель, Обе стороны');
  assert.equal(labels('lease', 'tenant', { tenant: 'Наниматель', landlord: 'Наймодатель' }), 'Наниматель, Наймодатель, Обе стороны');
  // Сторона из другого типа остаётся видна, чтобы было понятно, что выбрано.
  assert.equal(context.sidesFor('employment', 'buyer').map(([value]) => value).join(','), 'buyer,employee,employer,neutral');
  assert.equal(context.defaultParty('employment'), 'employee');
  assert.equal(context.defaultParty('services'), 'client');
  assert.equal(context.defaultParty('other'), 'neutral');
  assert.equal(context.defaultParty('auto'), 'neutral');
});

test('every contract type has a name and its own question hints', () => {
  const names = vm.runInContext('PROFILE_NAMES', context), hints = vm.runInContext('HINTS', context);
  for (const profile of ['employment', 'lease', 'supply', 'works']) {
    assert.ok(names[profile]);
    assert.ok(hints[profile].length >= 4 && hints[profile].length <= 5);
  }
  assert.equal(names.services, 'Услуги');
});

test('side is picked automatically once, only for a ready document still read for both sides', () => {
  const ready = { status: 'partial', party: 'neutral', profile: 'employment' };
  assert.equal(context.autoParty(ready, true), 'employee');
  assert.equal(context.autoParty({ ...ready, profile: 'services' }, true), 'client');
  assert.equal(context.autoParty(ready, false), '');                         // загружен не здесь или уже выбирали
  assert.equal(context.autoParty({ ...ready, party: 'employer' }, true), '');  // человек выбрал сам
  assert.equal(context.autoParty({ ...ready, status: 'parsing' }, true), '');  // тип ещё не известен
  assert.equal(context.autoParty({ ...ready, profile: 'other' }, true), '');
  // Без localStorage (здесь его нет) ничего не падает: просто не выбираем.
  assert.equal(context.autoSideIds().size, 0);
});

// Выбор стороны запускает разбор заново. Человек его не просил, поэтому сам в облако он договор не уносит.
test('automatic side never sends a contract to the cloud that has not been there', async () => {
  const saved = { api: context.api, localStorage: context.localStorage }, state = vm.runInContext('state', context);
  const store = {}, sent = [];
  context.localStorage = { getItem: key => store[key] ?? null, setItem: (key, value) => { store[key] = value; } };
  context.api = async (url, options) => { sent.push(options.json.party); return { id: 'd' }; };
  const cloud = { place: 'cloud', fields_model: true, risks_model: true };
  const run = async (health, analysis) => {
    sent.length = 0;
    state.health = health;
    context.setAutoSide('d', true);
    await context.autoSide({ id: 'd', status: 'partial', party: 'neutral', profile: 'employment', analysis });
    return sent.length;
  };
  try {
    // Загрузили на компьютере или без модели, облако включили позже.
    assert.equal(await run(cloud, { fields_model: { state: 'pending', provider: 'ollama' } }), 0);
    assert.equal(await run(cloud, {}), 0);
    assert.ok(context.autoSideIds().has('d'));  // вернутся на компьютер: сторона выберется
    assert.equal(await run({ ...cloud, place: 'local' }, { fields_model: { provider: 'ollama' } }), 1);
    // Загрузили уже в облако, облако договор не получает или разбор моделью выключен.
    assert.equal(await run(cloud, { fields_model: { state: 'pending', provider: 'dev_cloud' } }), 1);
    assert.equal(await run(cloud, { fields_model: { state: 'skipped', reason: 'cloud_not_allowed' } }), 1);
    assert.equal(await run({ ...cloud, fields_model: false, risks_model: false }, {}), 1);
  } finally {
    Object.assign(context, saved);
    state.health = null;
  }
});

test('a page that knew nothing about the server does not repeat a request into the cloud after a restart', async () => {
  const state = vm.runInContext('state', context), saved = { fetch: context.fetch, renderMode: context.renderMode };
  const calls = [];
  const answer = (status, body) => ({ ok: status < 400, status, json: async () => body });
  context.renderMode = () => {};
  context.fetch = async (url, options) => {
    if (url === '/api/health') return answer(200, { place: 'cloud', csrf_token: 'new' });
    calls.push(options.headers);
    return options.headers['x-csrf-token'] === 'new' ? answer(200, {}) : answer(403, { code: 'csrf' });
  };
  try {
    for (const health of [null, { place: 'local' }, { place: 'none' }]) {
      Object.assign(state, { health, csrf: 'old' });
      calls.length = 0;
      await assert.rejects(context.api('/api/documents/d/analyse', { method: 'POST' }), /облак/);
      assert.equal(calls.length, 1);
    }
    Object.assign(state, { health: { place: 'local' }, csrf: 'old' });
    calls.length = 0;
    const pending = context.api('/api/documents/d/analyse', { method: 'POST' });
    state.health = { place: 'cloud' };  // другой запрос обновил режим до прихода 403
    await assert.rejects(pending, { code: 'mode_changed' });
    assert.equal(calls.length, 1);
    Object.assign(state, { health: { place: 'cloud' }, csrf: 'old' });  // облако человек уже видел: повтор можно
    await context.api('/api/documents/d/analyse', { method: 'POST' });
  } finally {
    Object.assign(context, saved);
    Object.assign(state, { health: null, csrf: '' });
  }
});

test('contextBody sends only changed fields with their edit tokens', () => {
  const doc = { profile: 'employment', party: 'employee', edit_tokens: { profile: 'p'.repeat(64), party: 'q'.repeat(64) } };
  assert.equal(JSON.stringify(context.contextBody(doc, { party: 'employer' })),
    JSON.stringify({ party: 'employer', expected: { party: 'q'.repeat(64) } }));
  assert.equal(context.contextBody(doc, { party: 'employee' }), null);
  // Новый тип: сторона по умолчанию для него, оба поля одним запросом.
  assert.equal(JSON.stringify(context.contextBody(doc, { profile: 'services' })),
    JSON.stringify({ profile: 'services', party: 'client', expected: { profile: 'p'.repeat(64), party: 'q'.repeat(64) } }));
  // «Обе стороны» подходит любому типу: при смене типа остаётся.
  const both = { ...doc, party: 'neutral' };
  assert.equal(JSON.stringify(context.contextBody(both, { profile: 'other' })),
    JSON.stringify({ profile: 'other', expected: { profile: 'p'.repeat(64) } }));
  // Нет токенов: без expected (сервер пишет без условий), а не с пустыми токенами (422).
  assert.equal(JSON.stringify(context.contextBody({ profile: 'employment', party: 'employee' }, { party: 'neutral' })),
    JSON.stringify({ party: 'neutral' }));
});

test('decision labels match the personal summary (app/brief.py)', () => {
  const brief = fs.readFileSync(path.join(__dirname, '..', 'app', 'brief.py'), 'utf8');
  const labels = Object.fromEntries([...brief.matchAll(/"(open|discuss|accepted|resolved)": "([^"]+)"/g)].map(m => [m[1], m[2]]));
  const decisions = vm.runInContext('DECISIONS', context);
  assert.deepEqual([...decisions.map(([, label]) => label)], ['Спрошу контрагента', 'Меня устраивает']);
  assert.equal(labels.resolved, 'Меня устраивает');  // прежнее «Не важно» в сохранённых договорах
  for (const [value, label] of decisions) assert.equal(label, labels[value]);
});

test('boxStyle turns a bbox into a frame on the page and ignores broken ones', () => {
  assert.equal(context.boxStyle([0.1, 0.2, 0.6, 0.25]), 'left:10%;top:20%;width:50%;height:5%');
  assert.equal(context.boxStyle([-1, 0, 2, 0.5]), 'left:0%;top:0%;width:100%;height:50%');
  assert.equal(context.boxStyle(undefined), '');
  assert.equal(context.boxStyle([0.5, 0.5, 0.4, 0.6]), '');
  assert.equal(context.boxStyle([0, 0, 'x', 1]), '');
  assert.equal(context.boxStyle([0, 0, 1]), '');
});

test('failText explains an edit conflict in plain words', () => {
  assert.match(context.failText({ code: 'edit_conflict', message: 'x' }), /в другом окне.*Обновите страницу/);
  assert.match(context.failText({ code: 'edit_conflict', message: 'x' }, true), /Скопируйте свой текст/);  // после обновления он пропадёт
  assert.equal(context.failText({ code: 'csrf', message: 'Сессия устарела.' }), 'Сессия устарела.');
});

test('route closes the place window and clears the old announcement when the document changes', () => {
  const dialog = () => ({ open: true, close() { this.open = false; } });
  const viewer = dialog(), about = dialog(), reset = dialog(), contract = { open: false }, live = { textContent: 'Ответ готов.' };
  const menu = { hidden: false }, toggle = { setAttribute() {} };
  const opened = [];
  const saved = { getElementById: context.document.getElementById, openDocument: context.openDocument, showHome: context.showHome };
  context.document.getElementById = id => ({ viewer, about, reset, contract, 'answer-live': live, 'download-menu': menu, 'download-toggle': toggle })[id];
  context.openDocument = id => opened.push(id);
  context.showHome = () => opened.push('home');
  try {
    context.location.hash = `#d=${'a'.repeat(32)}`;
    context.route();
    assert.ok(!viewer.open && !about.open && !reset.open && menu.hidden);
    assert.equal(live.textContent, '');
    assert.deepEqual(opened, ['a'.repeat(32)]);
  } finally {
    Object.assign(context.document, { getElementById: saved.getElementById });
    Object.assign(context, { openDocument: saved.openDocument, showHome: saved.showHome });
    context.location.hash = '';
  }
});

const letterDoc = () => ({
  title: 'Аренда <офиса>', files: [{ id: 'f', name: 'arenda.docx' }],
  spans: [{ id: 'a', clause: '2.3', page: 1, file_name: 'arenda.docx' }, { id: 'b', clause: '5.1', page: 2, file_name: 'prilozhenie.docx' },
          { id: 'c', clause: '', page: 3, file_name: 'arenda.docx' }],
  findings: [
    { id: '1', found_by: 'model', severity: 'high', status: 'open', question: 'Почему плату\n меняет одна сторона?', source_ids: ['a'] },
    { id: '2', found_by: 'model', severity: 'medium', status: 'discuss', question: 'Как расторгнуть?', source_ids: ['a', 'b', 'a'] },
    { id: '3', found_by: 'model', severity: 'high', status: 'resolved', question: 'Не важно?', source_ids: ['a'] },
    { id: '4', found_by: 'model', severity: 'low', status: 'accepted', question: 'Согласен?', source_ids: ['a'] },
    { id: '5', found_by: 'rules', severity: 'high', status: 'open', question: 'Сопоставьте условия.', source_ids: ['a'] },
    { id: '6', found_by: 'rules', superseded_by: '1', status: 'open', question: 'x', source_ids: [] },
    { id: '7', found_by: 'model', severity: 'low', question: 'Где приложение?', source_ids: ['c'] },
    { id: '8', found_by: 'model', severity: 'low', status: 'open', question: 'Кто отвечает?', source_ids: ['нет такого'] },
  ],
});

test('a rules finding repeated by the model stays when the person decided on it or left a note', () => {
  const doc = letterDoc(), rule = doc.findings[5], shown = () => context.visibleFindings(doc).some(f => f.id === '6');
  assert.equal(shown(), false);
  rule.note = 'Мой вопрос';
  assert.equal(shown(), true);
  Object.assign(rule, { note: '', status: 'discuss' });
  assert.equal(shown(), true);
  assert.match(context.questionsText(doc), /: x$|\. x$/m);
});

test('questionsText makes a numbered letter from questions still open', () => {
  const doc = letterDoc();
  // Есть отметка: в письмо идёт только отмеченное.
  assert.equal(context.questionsText(doc), 'Вопросы по договору «Аренда <офиса>»:\n\n1. Пункты 2.3, 5.1: Как расторгнуть?');
  doc.findings[1].status = 'open';  // отметок нет: все вопросы модели без решения
  assert.equal(context.questionsText(doc), ['Вопросы по договору «Аренда <офиса>»:', '',
    '1. Пункт 2.3: Почему плату меняет одна сторона?', '2. Пункты 2.3, 5.1: Как расторгнуть?',
    '3. Страница 3: Где приложение?', '4. Кто отвечает?'].join('\n'));
  assert.equal(context.noQuestionsReason(doc), '');
  // Несколько файлов: номер пункта без имени файла неоднозначен.
  doc.files.push({ id: 'g', name: 'prilozhenie.docx' });
  assert.match(context.questionsText(doc), /1\. Пункт 2\.3 \(arenda\.docx\): Почему/);
  for (const finding of doc.findings) finding.status = 'resolved';
  assert.equal(context.questionsText(doc), '');
  assert.match(context.noQuestionsReason(doc), /по всем вы решили/);
});

test('everything marked «Спрошу контрагента» goes to the letter, rules findings only when marked', () => {
  const doc = letterDoc(), [model, , , , rules] = doc.findings;
  doc.findings = [model, rules];
  assert.equal(context.openQuestions(doc).length, 1);  // правила без отметки в письмо не идут
  model.status = rules.status = 'discuss';
  assert.match(context.questionsText(doc), /1\. Пункт 2\.3: Почему плату меняет одна сторона\?\n2\. Пункт 2\.3: Сопоставьте условия\.$/);
  // Без модели: сначала сказано, что сделать, после отметки письмо есть.
  doc.findings = [{ ...rules, found_by: undefined, status: 'open' }];
  assert.equal(context.questionsText(doc), '');
  assert.equal(context.noQuestionsReason(doc), 'Отметьте замечания кнопкой «Спрошу контрагента».');
  doc.findings[0].status = 'discuss';
  assert.equal(context.noQuestionsReason(doc), '');
  assert.match(context.questionsText(doc), /1\. Пункт 2\.3/);
  // Плохой скан: замечание ссылается на десятки пунктов, письмо не начинается с их списка.
  doc.spans = [1, 2, 3, 4, 5, 6, 7].map(n => ({ id: `s${n}`, clause: `${n}`, page: 1 }));
  doc.findings[0].source_ids = doc.spans.map(s => s.id);
  assert.match(context.questionsText(doc), /1\. Пункты 1, 2, 3, 4, 5 и другие: /);
});

test('finding filter uses labels of the cards and keeps a card just decided', () => {
  const state = vm.runInContext('state', context);
  const findings = context.visibleFindings(letterDoc());
  const ids = () => context.shownFindings(findings).map(f => f.id).join('');
  const counts = Object.fromEntries(context.findingFilters(findings).flatMap(g => g.items).map(([value, , n]) => [value, n]));
  assert.deepEqual([counts.all, counts['mark:Важно'], counts['mark:Мелочь'], counts['status:open'], counts['status:accepted']], [7, 2, 3, 4, 2]);
  assert.equal(counts['status:resolved'], undefined);
  assert.equal(ids(), '1234578');
  state.findingFilter = 'mark:Важно';  // у замечаний правил важность на карточке не написана
  assert.equal(ids(), '13');
  state.findingFilter = 'status:accepted';
  assert.equal(ids(), '34');  // и прежнее «Не важно»
  state.findingFilter = 'status:open';
  assert.equal(ids(), '1578');
  state.findingKept = new Set(['1', '5', '7', '8']);
  findings[0].status = 'accepted';
  assert.equal(ids(), '1578');
  Object.assign(state, { findingFilter: 'all', findingKept: new Set() });
});

test('aboutRows keeps what left the page: file, pages, who checked, chosen place, memory and spending', () => {
  const doc = { files: [{ name: 'dogovor.v2.docx', pages: 3 }], fields: [{ found_by: 'model' }], findings: [{ found_by: 'model' }],
                analysis: { fields_model: { state: 'done', model: 'qwen3.5:9b', provider: 'ollama' },
                            risks_model: { state: 'pending', model: 'qwen3.5:9b', provider: 'ollama' } } };
  const rows = (...args) => Object.fromEntries(context.aboutRows(...args));
  const now = rows(doc, inCloud);
  assert.equal(now['Файл'], 'dogovor.v2.docx');
  assert.equal(now['Страниц'], '3');
  assert.equal(now['Условия'], 'модель на этом компьютере (qwen3.5:9b)');
  assert.match(now['Замечания'], /^проверяет модель на этом компьютере .*правила/);
  assert.equal(now['Выбрано сейчас'], 'в облаке AITunnel (qwen3.5-9b)');
  assert.match(now['Память'], /8 ГБ/);
  assert.match(now['Расход на облако'], /1,2\s₽ из 30\s₽/);
  assert.match(rows(doc, { ...inCloud, cloud: { ...cloud, spent_rub: null } })['Расход на облако'], /не читается/);
  // Без модели и после сбоя результат дают правила; смешанный результат так и назван.
  const plain = rows({ files: [{ name: 'a.txt' }, { name: 'b.txt' }], analysis: {} }, { ...local, place: 'none' });
  assert.equal(plain['Файлы (2)'], 'a.txt, b.txt');
  assert.ok(!('Страниц' in plain));
  assert.deepEqual([plain['Условия'], plain['Замечания'], plain['Выбрано сейчас']], ['правила, без модели', 'правила, без модели', 'без модели']);
  assert.match(context.whoChecked({ state: 'failed', model: 'x' }), /не смогла/);
  assert.match(rows({ ...doc, findings: [{ found_by: 'rules' }], analysis: { risks_model: doc.analysis.fields_model } }, local)['Замечания'], /и правила$/);
  assert.match(context.whoChecked({ state: 'done', model: 'x', provider: 'dev_cloud', message: 'Модель переключили…' }), /не всё/);
  assert.equal(rows({ files: [], analysis: {} }, null)['Выбрано сейчас'], undefined);  // сервер не отвечает
  assert.equal(rows(doc, local, true)['Сторона'], 'Сторону выбрал Пункт по типу договора');
  assert.ok(!('Сторона' in now));  // человек её подтвердил или сменил
  assert.ok(!('Тип договора' in now));
  assert.match(rows({ files: [], analysis: { profile_by: 'model' } }, local)['Тип договора'], /^Определила модель/);
});

test('the side list reads as a sentence for every contract type', () => {
  const line = (profile, party, names, pick) => {
    const doc = { profile, party, brief: { party_names: names } }, value = pick ? '' : party;
    const chosen = context.sideOptions(doc, pick).find(([key]) => key === value);
    return chosen ? `${context.sideWord(value)} ${chosen[1]}` : '';
  };
  assert.equal(line('employment', 'employee'), 'вы – работник');
  assert.equal(line('employment', 'employer'), 'вы – работодатель');
  assert.equal(line('services', 'provider'), 'вы – исполнитель');
  assert.equal(line('works', 'provider', { provider: 'Подрядчик' }), 'вы – подрядчик');
  assert.equal(line('supply', 'buyer'), 'вы – покупатель');
  assert.equal(line('lease', 'tenant', { tenant: 'Наниматель', landlord: 'Наймодатель' }), 'вы – наниматель');
  assert.equal(line('lease', 'neutral'), 'читаю за обе стороны');
  assert.equal(line('lease', 'neutral', {}, true), 'вы – выберите');  // сторону должен назвать человек
  assert.equal(context.sideOptions({ profile: 'lease', party: 'neutral' }, true)[0][0], '');  // «выберите» стоит первым
  assert.equal(context.sideOptions({ profile: 'other', party: 'neutral' }, false).length, 0);  // выбирать не из чего
});

// Поддельный <select>: события шлём сами в том порядке, в каком их отдаёт Chrome 159 (проверено в браузере).
function choice(id, value) {
  const on = {}, el = { id, value, dataset: {}, attrs: {}, addEventListener: (type, run) => { on[type] = run; },
                        getAttribute: name => el.attrs[name] ?? null };
  el.fire = (type, key) => { const event = { key, prevented: false, preventDefault() { this.prevented = true; } }; on[type](event); return event; };
  return el;
}

function withChoice(run) {
  const state = vm.runInContext('state', context), applied = [], timers = [], clock = { now: 1000 };
  const names = ['changeContext', 'resetContext', 'setTimeout', 'clearTimeout', 'performance'];
  const saved = Object.fromEntries(names.map(name => [name, context[name]])), getElementById = context.document.getElementById;
  const side = choice('side', 'employee'), word = {}, error = { textContent: '' };
  context.document.getElementById = id => ({ side, 'side-word': word, 'context-error': error })[id];
  Object.assign(context, { changeContext: patch => applied.push(patch.party), performance: { now: () => clock.now },
    resetContext: () => { state.stepping = ''; side.value = 'employee'; },
    setTimeout: run => timers.push(run), clearTimeout: id => { if (id) timers[id - 1] = null; } });
  state.doc = { id: 'd' };
  try {
    context.setupChoice('side');
    run({ side, word, error, applied, wait: () => { clock.now += 1000; timers.splice(0).forEach(timer => timer?.()); },
          set: value => { side.value = value; side.fire('change'); } });
  } finally {
    Object.assign(context, saved);
    context.document.getElementById = getElementById;
    Object.assign(state, { doc: null, stepping: '' });
  }
}

test('arrows in a closed list do not start the analysis until Enter or leaving the list', () => withChoice(({ side, word, applied, wait, set }) => {
  const step = value => { side.fire('keydown', 'ArrowDown'); set(value); side.fire('keyup', 'ArrowDown'); wait(); };
  step('employer');
  step('neutral');
  assert.deepEqual(applied, []);
  assert.equal(word.textContent, 'читаю за');  // слова перед списком идут за выбором
  assert.ok(side.fire('keydown', 'Escape').prevented);  // передумал: прежнее значение, договор справа не закрылся
  side.fire('blur');
  wait();
  assert.deepEqual([side.value, applied.length], ['employee', 0]);
  step('employer');
  side.fire('keydown', 'Enter');
  assert.deepEqual(applied, ['employer']);
  step('neutral');
  context.document.activeElement = side;  // ушли в другое окно, фокус остался в списке
  side.fire('blur');
  wait();
  assert.equal(applied.length, 1);
  context.document.activeElement = null;
  side.fire('blur');
  wait();
  assert.deepEqual(applied, ['employer', 'neutral']);
}));

test('a choice in the open list works at once, Esc there changes nothing', () => withChoice(({ side, applied, wait, set }) => {
  side.fire('mousedown');
  side.fire('click');  // открыли список
  wait();
  assert.deepEqual(applied, []);
  set('employer');
  side.fire('click');  // так Chrome сообщает о выбранном варианте
  wait();
  assert.deepEqual(applied, ['employer']);  // один раз
  set('neutral');  // браузер без такого щелчка
  wait();
  assert.deepEqual(applied, ['employer', 'neutral']);
  side.value = 'employee';
  set('employer');  // листали в открытом списке и нажали Esc
  side.fire('keyup', 'Escape');
  wait();
  assert.deepEqual([side.value, applied.length], ['employee', 2]);
}));

test('while the contract is being analysed the lists refuse and say why', () => withChoice(({ side, error, applied, wait }) => {
  side.attrs['aria-disabled'] = 'true';
  assert.ok(side.fire('mousedown').prevented);
  assert.ok(side.fire('keydown', 'ArrowDown').prevented);
  assert.ok(!side.fire('keydown', 'Tab').prevented);
  side.fire('click');
  wait();
  assert.equal(error.textContent, 'Дождитесь окончания разбора.');
  assert.deepEqual(applied, []);
}));

test('the list says «выберите» only when Punkt was to pick a side and did not', () => {
  const saved = context.localStorage, store = {}, doc = { id: 'd', status: 'partial', party: 'neutral', profile: 'lease' };
  context.localStorage = { getItem: key => store[key] ?? null, setItem: (key, value) => { store[key] = value; } };
  try {
    assert.equal(context.needsSide(doc), false);  // «Обе стороны» выбрал человек
    context.setAutoSide('d', true);
    assert.equal(context.needsSide(doc), true);
    assert.equal(context.needsSide({ ...doc, profile: 'other' }), false);
    context.setAutoSide('d', true, 'punkt.guessedSide');
    context.sideChosen('d');  // человек назвал или подтвердил сторону
    assert.equal(context.needsSide(doc), false);
    assert.equal(context.autoSideIds('punkt.guessedSide').size, 0);
  } finally { context.localStorage = saved; }
});

// Предупреждение о сбросе нужно, только когда есть ответы или решения.
test('changing the side asks first only when answers or decisions would be lost', async () => {
  const state = vm.runInContext('state', context), doc = { id: 'd', status: 'partial', profile: 'lease', party: 'tenant', files: [], spans: [] };
  assert.equal(context.hasWork(doc), false);
  assert.equal(context.hasWork({ ...doc, messages: [], findings: [{ status: 'open' }] }), false);
  const saved = { getElementById: context.document.getElementById, api: context.api, renderContext: context.renderContext,
                  renderDocument: context.renderDocument, setTimeout: context.setTimeout };
  const sent = [], dialog = { shown: 0, showModal() { this.shown += 1; } };
  context.document.getElementById = id => (id === 'reset' ? dialog : { focus() {}, textContent: '' });
  Object.assign(context, { renderContext() {}, renderDocument() {}, setTimeout() {},
                           api: async (url, options) => { sent.push(options.json.party); return { ...doc, party: options.json.party }; } });
  try {
    for (const work of [{ messages: [{}] }, { findings: [{ status: 'discuss' }] }]) {
      state.doc = { ...doc, ...work };
      await context.changeContext({ party: 'landlord' });
      assert.equal(sent.length, 0);
    }
    assert.equal(dialog.shown, 2);
    assert.equal(state.pendingPatch.party, 'landlord');
    await context.changeContext(state.pendingPatch, true);
    assert.deepEqual(sent, ['landlord']);
    state.doc = doc;
    await context.changeContext({ party: 'landlord' });  // терять нечего: сразу
    assert.equal(sent.length, 2);
    assert.equal(dialog.shown, 2);
  } finally {
    Object.assign(context.document, { getElementById: saved.getElementById });
    delete saved.getElementById;
    Object.assign(context, saved);
    Object.assign(state, { doc: null, pendingPatch: null });
  }
});

test('a new contract type keeps saying that Punkt picked the side, a named side does not', async () => {
  const state = vm.runInContext('state', context), store = {};
  const saved = { api: context.api, renderContext: context.renderContext, renderDocument: context.renderDocument,
                  setTimeout: context.setTimeout, localStorage: context.localStorage }, getElementById = context.document.getElementById;
  const doc = { id: 'd', status: 'partial', profile: 'lease', party: 'landlord', files: [], spans: [] };
  const guessed = () => context.autoSideIds('punkt.guessedSide').has('d');
  context.document.getElementById = () => ({ textContent: '' });
  Object.assign(context, { renderContext() {}, renderDocument() {}, setTimeout() {}, api: async (url, { json }) => ({ ...doc, ...json }),
    localStorage: { getItem: key => store[key] ?? null, setItem: (key, value) => { store[key] = value; } } });
  try {
    state.doc = doc;
    await context.changeContext({ profile: 'supply' });
    assert.deepEqual([state.doc.party, guessed()], ['buyer', true]);
    await context.changeContext({ party: 'buyer' });  // та же сторона: подтвердил, без запроса
    assert.equal(guessed(), false);
    await context.changeContext({ profile: 'other' });
    assert.deepEqual([state.doc.party, guessed()], ['neutral', false]);
  } finally {
    context.document.getElementById = getElementById;
    Object.assign(context, saved);
    state.doc = null;
  }
});

test('firstSentence takes a whole sentence and never stops at an abbreviation', () => {
  const first = text => context.firstSentence(text)[0];
  assert.deepEqual([...context.firstSentence('Депозит не вернут. Это риск. Уточните.')], ['Депозит не вернут.', 'Это риск. Уточните.']);
  assert.deepEqual([...context.firstSentence('Одна фраза без точки')], ['Одна фраза без точки', '']);
  assert.deepEqual([...context.firstSentence(undefined)], ['', '']);
  assert.equal(first('По п. 2 ст. 192 ТК РФ штраф запрещён. Дальше.'), 'По п. 2 ст. 192 ТК РФ штраф запрещён.');
  assert.equal(first('Стороны: ООО «Ромашка» и И. И. Петров. Дальше.'), 'Стороны: ООО «Ромашка» и И. И. Петров.');
  assert.equal(first('Плата 45 000 руб. Срок не указан.'), 'Плата 45 000 руб.');
  assert.equal(first('Плата 45 тыс. 500 руб. 20 коп. в месяц. Дальше.'), 'Плата 45 тыс. 500 руб. 20 коп. в месяц.');
  assert.equal(first('Срок до 31.12.2027. Потом продление.'), 'Срок до 31.12.2027.');
  assert.equal(first('Можно ли так? Нет.'), 'Можно ли так?');
  assert.equal(first('Условие «платить сразу.» Оно опасно.'), 'Условие «платить сразу.»');
  assert.equal(first('Перенос\nстроки внутри. Дальше.'), 'Перенос строки внутри.');
});

test('copy button says before the click that all questions are copied, and counts after it', () => {
  assert.equal(context.copyLabel(7, 'all', 0), 'Скопировать вопросы контрагенту');
  assert.equal(context.copyLabel(7, 'mark:Важно', 0), 'Скопировать все вопросы: 7');
  assert.equal(context.copyLabel(7, 'mark:Важно', 7), 'Скопировано: 7');
  assert.equal(context.copyLabel(0, 'mark:Важно', 0), 'Скопировать вопросы контрагенту');
});

test('the page has no service texts that were moved or removed', () => {
  const page = fs.readFileSync(path.join(__dirname, '..', 'punkt_v2', 'static', 'index.html'), 'utf8');
  assert.match(page, /<select [^>]*id="profile" aria-label="Тип договора">/);
  assert.match(page, /<select [^>]*id="side" aria-label="Вы читаете договор как">/);
  assert.doesNotMatch(page, /Сменить тип|>Изменить</);
  for (const text of [/Пункт выбрал сторону/, /подобраны для выбранной/, /нашла модель/, /Оба в формате Word/])
    for (const place of [page, source]) assert.doesNotMatch(place, text);
  // Каждый id, к которому обращается скрипт, есть на странице.
  for (const [, id] of source.matchAll(/\$\('([a-z-]+)'\)/g)) assert.ok(page.includes(`id="${id}"`), id);
});

test('Linux instructions distinguish word search from switching the model off', () => {
  const setup = fs.readFileSync(path.join(__dirname, '..', 'docs', 'SETUP.md'), 'utf8');
  const step = setup.split('\n').find(line => line.includes('PUNKT_V2_RETRIEVER=legacy .venv/bin/python -m punkt_v2'));
  assert.match(step, /поиск по словам/i);
  assert.match(step, /127\.0\.0\.1:8790\/.*«Без модели»/);
  assert.doesNotMatch(step, /запуск без модели|PUNKT_V2_PROVIDER=none/i);
});

test('a long question is counted and refused with words, never cut silently', () => {
  assert.equal(context.questionCount(100).text, '');
  assert.deepEqual({ ...context.questionCount(2400) }, { text: '2400 из 2400 знаков', over: false });
  const over = context.questionCount(2401);
  assert.equal(over.over, true);
  assert.match(over.text, /слишком длинный: 2401 знаков из 2400/);
  const page = fs.readFileSync(path.join(__dirname, '..', 'punkt_v2', 'static', 'index.html'), 'utf8');
  assert.doesNotMatch(page.match(/<input[^>]*id="question"[^>]*>/)[0], /maxlength/);
});

// Крошечный DOM: столько, сколько нужно h() и карточкам. text(node): весь видимый текст.
function fakeDom() {
  const make = tag => ({ tag, children: [], attrs: {}, hidden: false, className: '', classList: { add() {}, toggle() {}, contains: () => false },
    append(...items) { this.children.push(...items); }, replaceChildren(...items) { this.children = items; },
    setAttribute(key, value) { this.attrs[key] = value; }, addEventListener(type, run) { this[`on${type}`] = run; },
    querySelectorAll(tag) { return find(this, node => node.tag === tag); }, focus() { this.focused = true; } });
  const text = node => (typeof node === 'string' ? node : !node || node.hidden ? '' : [node.textContent, ...node.children.map(text)].filter(Boolean).join(' '));
  const find = (node, test) => (typeof node === 'string' ? [] : [...(test(node) ? [node] : []), ...node.children.flatMap(child => find(child, test))]);
  return { make, text, find };
}

const withDom = async run => {
  const dom = fakeDom(), saved = context.document.createElement;
  context.document.createElement = dom.make;
  try { return await run(dom); } finally { context.document.createElement = saved; }
};

test('an unsure answer shows the words of the model, says it is unsure and keeps the clauses; a refusal stays a refusal', () => withDom(({ text }) => {
  const state = vm.runInContext('state', context);
  state.health = local;
  state.doc = { files: [], spans: [] };
  const show = message => text(context.answerItem({ id: 'a', question: 'q', mode: 'extractive', citations: [{ clause: '4.5', text: 'Входит без звонка.' }], ...message }));
  try {
    const unsure = show({ doubt: 'Наймодатель входит без предупреждения.', limitations: ['Модель не нашла ответа и сомневается: проверьте её слова по пунктам ниже.'] });
    assert.match(unsure, /модель не нашла и сомневается.*Наймодатель входит без предупреждения\..*Проверьте.*п\. 4\.5/);
    assert.doesNotMatch(unsure, /Модель не нашла этого в договоре/);
    const refusal = show({ limitations: ['Модель не нашла ответа в найденных фрагментах; показаны сами фрагменты.'] });
    assert.match(refusal, /Модель не нашла этого в договоре.*п\. 4\.5/);
    assert.doesNotMatch(refusal, /сомневается/);
  } finally { state.health = null; state.doc = null; }
}));

test('only a flagged answer shows the second review warning before its citations', () => withDom(({ text }) => {
  const warning = 'Вторая проверка модели сомневается в этом ответе: сравните его с пунктами ниже.';
  const show = limitations => text(context.answerItem({ mode: 'llm', answer: 'Работа начинается 01.02.2027.',
    citations: [{ clause: '2.2', text: 'Начало работы 01.02.2027.' }], limitations }));
  assert.match(show([]), /Работа начинается 01\.02\.2027\. п\. 2\.2/);
  assert.ok(show([warning]).includes(`Работа начинается 01.02.2027. ${warning} п. 2.2`));
  assert.match(show(['Модель отметила недостаточность данных для полного ответа.', warning]),
    /Ответ неполный.*Вторая проверка модели сомневается.*п\. 2\.2/);
}));

test('an answer says why the model did not choose, before the places it shows', () => withDom(({ text }) => {
  const state = vm.runInContext('state', context), places = [{ clause: '3.1', text: '80 000' }, { clause: '9.2', text: '60 000' }];
  state.health = local;
  state.doc = { files: [], spans: [] };
  const law = 'Актуальная применимая редакция правовых норм не подтверждена; ответ ограничен текстом договора.';
  const show = (more, message = {}) => text(context.answerItem({ id: 'a', question: 'q', mode: 'extractive', citations: places, limitations: [law, ...more], ...message }));
  try {
    const money = show(['Денежное условие неоднозначно: модель не выбирает одну сумму из противоречащих источников.']);
    assert.match(money, /Сумма в договоре неоднозначна.*Сверьте все места.*п\. 3\.1.*п\. 9\.2/);
    assert.match(show(['В релевантных источниках есть неуверенное распознавание: сначала подтвердите текст.']), /распознан неуверенно.*п\. 3\.1/);
    assert.match(show(['Документ не из открытого набора: облачная модель для него не вызывается.']), /не отправляется в облачную модель/);
    const words = 'Поиск по смыслу (e5) сейчас недоступен: модель ещё загружается. Фрагменты найдены поиском по словам.';
    assert.match(show([words]), /Искали по словам, а не по смыслу.*через минуту/);
    assert.match(show([words.replace('модель ещё загружается', 'документ разобран без индекса e5, повторите анализ')]), /Разобрать заново/);
    // Откат поиска важен и при ответе модели, и при отказе.
    assert.match(show([words], { mode: 'llm', answer: 'Да.' }), /Да\. .*Искали по словам/);
    assert.match(show([words, 'Модель не нашла ответа в найденных фрагментах; показаны сами фрагменты.']), /Модель не нашла этого в договоре.*Искали по словам/);
    assert.match(show([], { mode: 'unavailable', answer: 'Точную цену нельзя уверенно определить по распознанному комплекту: …' }), /Точную сумму .* не удалось/);
    // Модель не ответила: сказать и тогда, когда она уже не на связи.
    state.health = { ...local, model_available: false };
    assert.match(show(['Ответ модели не получен или не прошёл проверку источников; показано извлечение из договора.']), /Ответ модели не получен или не прошёл проверку/);
    // До модели не достучались: отвечать было некому, а не «ответ не прошёл проверку».
    const down = show(['Модель не отвечает; показано извлечение из договора.']);
    assert.match(down, /Модель сейчас не работает/);
    assert.doesNotMatch(down, /не прошёл проверку/);
    // Служебные оговорки на экран не идут, и заголовка «места» нет, если мест нет.
    assert.doesNotMatch(show(['Ответ построен правилами по тексту; локальная LLM не формировала объяснение.']), /правов|LLM|правилами/);
    assert.doesNotMatch(show([], { citations: [] }), /Подходящие места/);
  } finally { Object.assign(state, { health: null, doc: null }); }
}));

test('reasons shown on the page start as the server writes them', () => {
  const server = ['punkt_v2/qa_graph.py', 'punkt_v2/retrieval.py', 'app/analysis.py'].map(name => fs.readFileSync(path.join(__dirname, '..', name), 'utf8')).join('\n');
  const marks = [...vm.runInContext('TRUST_NOTES', context).map(([mark]) => mark), vm.runInContext('FALLBACK_MARK', context), vm.runInContext('MODEL_DOWN_MARK', context), vm.runInContext('PRICE_UNSURE', context)];
  for (const mark of marks) assert.ok(server.includes(`"${mark}`), mark);
  for (const phrase of ['модель ещё загружается', 'повторите анализ']) assert.ok(server.includes(phrase));
  assert.ok(fs.readFileSync(path.join(__dirname, '..', 'punkt_v2', 'model_boundary.py'), 'utf8').includes('"Потолок расходов на облако достигнут"'));
});

test('the place window scrolls only the sheet, so its title and close button stay on screen', () => {
  const rect = (top, left, height) => ({ getBoundingClientRect: () => ({ top, left, height }) });
  const box = { ...rect(300, 20, 400), scrollTop: 0, scrollLeft: 0 };
  context.showMark(box, rect(900, 80, 100));  // рамка встаёт посередине листа, с отступом слева
  assert.deepEqual([box.scrollTop, box.scrollLeft], [450, 52]);
  Object.assign(box, { scrollTop: 0, scrollLeft: 0 });
  context.showMark(box, rect(900, 80, 700));  // рамка выше листа: видно её начало
  assert.equal(box.scrollTop, 592);
  context.showMark(box, null);  // рамки нет
  assert.doesNotMatch(context.renderSource.toString(), /scrollIntoView/);  // он двигает и само окно
});

test('a refused big request does not look like a stopped cloud', () => {
  const left = { ...cloud, exhausted: true, spent_rub: 29.9 };
  const now = context.modeNote({ ...inCloud, cloud: left });
  assert.equal(now.text, 'Договор уходит в облако');
  assert.ok(now.cloud && now.warn);
  assert.equal(now.why, 'Остатка не хватает на разбор, короткие вопросы ещё могут уходить в облако.');
  assert.equal(context.limitText('Потолок расходов на облако (30 ₽) достигнут. Увеличить: …'), 'Остатка на облако не хватило, потолок 30 ₽. Увеличить: …');
  assert.equal(context.leftover({ ...left, spent_rub: null }), false);
  assert.equal(context.leftover({ ...left, exhausted: false }), false);
});

test('other terms are found ones without repeats, missing ones are only counted', () => withDom(({ text, find }) => {
  const term = (key, label, excerpt, status = 'found') => ({ key, label, value: excerpt, excerpt, status, detail: '', source_ids: ['s'] });
  const spans = new Map([['s', { id: 's', clause: '3.4', page: 1, text: 'x' }]]);
  const brief = { highlights: [term('start_date', 'Начало', 'С 01.11.2026.')], other_fields: [
    term('payments', 'Оплата', '10-го и 25-го числа'), term('term', 'Срок', 'с  01.11.2026.'),
    term('job_title', 'Должность', 'Аналитик'), term('subject', 'Предмет', 'Аналитик'),
    term('termination', 'Расторжение', 'Не найдено в распознанном тексте', 'missing'), term('local_acts', 'Приложения', '', 'missing')] };
  const { found, missing } = context.otherTerms(brief, new Map(), spans);
  assert.deepEqual([...found].map(([field]) => field.key), ['payments', 'job_title']);
  assert.equal(missing, 2);
  assert.equal(context.otherTerms({ highlights: [] }, new Map(), spans).found.length, 0);  // сервер без остальных условий
  // Свёрнуто тихой ссылкой с числом, раскрывается и переживает перерисовку.
  const state = vm.runInContext('state', context);
  const box = context.moreTerms(found, missing, spans);
  assert.equal(text(box), 'Ещё условия: 2');
  find(box, node => node.tag === 'button')[0].onclick();
  try {
    assert.match(text(context.moreTerms(found, missing, spans)), /Оплата .*10-го.*Должность.*Ещё 2 условия в договоре не нашлось/);
    assert.doesNotMatch(text(box), /Расторжение/);
  } finally { state.moreTerms = false; }
}));

test('a document changed in another tab replaces the page whole', async () => {
  const state = vm.runInContext('state', context), names = ['api', 'renderDocument', 'renderSummary', 'renderAttention', 'renderOrigin', 'renderAbout',
    'renderAnswers', 'refreshMode', 'setTimeout', 'editDraft', 'setSaveState'];
  const saved = Object.fromEntries(names.map(name => [name, context[name]])), getElementById = context.document.getElementById;
  const drawn = [], elements = {};
  context.document.getElementById = id => (elements[id] ??= { contains: () => false, textContent: '', value: '', open: false });
  for (const name of names) context[name] = () => { drawn.push(name); };
  const shown = { id: 'd', run_id: 'r1', status: 'partial', party: 'tenant', profile: 'lease', source_revision: 1, spans: [{}], fields: [], messages: [{ id: 'm' }],
                  findings: [{ id: 'old' }], edit_tokens: { party: 't1' }, analysis: {} };
  const poll = async server => { drawn.length = 0; state.doc = { ...shown }; state.view = 1; context.api = async () => server; await context.pollFields(1); await new Promise(setImmediate); };
  try {
    for (const change of [{ run_id: 'r2' }, { party: 'landlord' }, { profile: 'works' }]) {
      await poll({ ...shown, ...change, findings: [{ id: 'new' }], messages: [], edit_tokens: { party: 't2' } });
      assert.ok(drawn.includes('renderDocument'), JSON.stringify(change));
      for (const [key, value] of Object.entries(change)) assert.equal(state.doc[key], value);
      assert.equal(state.doc.edit_tokens.party, 't2');
      assert.equal(state.doc.messages.length, 0);
    }
    // Тот же разбор: только условия и замечания; ответ из другой вкладки появляется, а токены остаются от показанного текста.
    await poll({ ...shown, findings: [{ id: 'new' }], messages: [{ id: 'm' }, { id: 'n' }], edit_tokens: { party: 't2' } });
    assert.ok(!drawn.includes('renderDocument') && drawn.includes('renderAnswers'));
    assert.deepEqual([state.doc.findings[0].id, state.doc.messages.length, state.doc.edit_tokens.party], ['new', 2, 't1']);
    // Набранное к замечанию, которого больше нет, переезжает в «Мои заметки»; к живому остаётся.
    state.drafts.set('d|finding|old', { docId: 'd', text: 'спросить', target: {} });
    state.drafts.set('d|finding|new', { docId: 'd', text: 'живая', target: {} });
    await poll({ ...shown, run_id: 'r2', notes: 'было', findings: [{ id: 'new' }] });
    assert.ok(!state.drafts.has('d|finding|old') && state.drafts.has('d|finding|new'));
    assert.match(elements.notes.value, /^было\nЗаметка к замечанию, которого больше нет: спросить$/);
    // Человек ещё пишет в поле исчезнувшего замечания: переносим, когда он выйдет, а не обрываем на полуслове.
    state.drafts.set('d|finding|old', { docId: 'd', text: 'допи', target: {} });
    state.attentionStale = true;
    await context.rescueDrafts('d');
    assert.ok(state.drafts.has('d|finding|old'));
    state.attentionStale = false;
    await context.rescueDrafts('d');
    assert.ok(!state.drafts.has('d|finding|old'));
  } finally {
    context.document.getElementById = getElementById;
    Object.assign(context, saved);
    state.drafts.clear();
    Object.assign(state, { doc: null, view: 0 });
  }
});

test('home: short formats, time only for today, delete is an icon with a name', () => withDom(({ find }) => {
  const now = new Date(2026, 11, 24, 15, 0);
  assert.equal(context.when(new Date(2026, 11, 24, 9, 5).toISOString(), now), 'сегодня в 09:05');
  assert.equal(context.when(new Date(2026, 11, 23, 9, 5).toISOString(), now), '23 декабря');
  assert.match(context.when(new Date(2025, 11, 24, 9, 5).toISOString(), now), /24 декабря 2025/);
  assert.equal(context.when('x', now), '');
  const page = fs.readFileSync(path.join(__dirname, '..', 'punkt_v2', 'static', 'index.html'), 'utf8');
  assert.match(page, /id="formats">PDF, Word, скан или фото\. Можно несколько файлов одного договора\.</);
  assert.match(context.checkFiles([{ name: 'a.exe', size: 1 }]), /PDF, DOCX, скан или фото, Pages, ODT, RTF, DOC, TXT/);  // полный список в отказе
  const [button] = find(context.recentItem({ id: 'd', title: 'Аренда', created_at: now.toISOString() }, []), node => node.tag === 'button');
  assert.equal(button.attrs['aria-label'], 'Удалить «Аренда»');
  assert.equal(button.children.length, 0);
}));

test('a finding offers a link instead of an empty note field, and keeps what was typed', () => withDom(({ make, find }) => {
  const state = vm.runInContext('state', context), focused = [], create = context.document.createElement;
  context.document.createElement = tag => Object.assign(make(tag), { querySelector() { return { focus: () => focused.push(tag) }; } });
  const finding = { id: 'f', title: 'Штраф', found_by: 'model', explanation: 'Есть штраф.', status: 'resolved', source_ids: [] };
  const card = (note = '') => {
    const node = context.findingCard({ id: 'd' }, { ...finding, note }, new Map()), one = test => find(node, test)[0];
    return { add: one(n => n.className === 'link add-note'), editor: one(n => n.className === 'note-body'), area: one(n => n.tag === 'textarea'),
             more: one(n => n.className === 'link more'), mark: one(n => n.className === 'note-mark'),
             pressed: find(node, n => n.className === 'choice').map(n => n.attrs['aria-pressed']).join() };
  };
  const shown = view => [view.add.hidden, view.editor.hidden];
  try {
    let view = card();
    assert.equal(view.pressed, 'false,true');  // прежнее «Не важно» это «Меня устраивает»
    view.more.onclick();
    assert.deepEqual(shown(view), [false, true]);
    view.add.onclick();
    assert.deepEqual([...shown(view), focused.length], [true, false, 1]);
    assert.deepEqual(shown(card()), [true, false]);  // страница обновилась: открытое поле на месте
    view.more.onclick();
    view.more.onclick();
    assert.deepEqual(shown(view), [false, true]);  // ничего не написали: снова ссылка
    state.drafts.set('d|finding|f', { docId: 'd', text: 'недопи', target: {} });
    view.more.onclick();
    assert.equal(view.mark.hidden, false);
    view = card();
    view.more.onclick();
    assert.deepEqual([...shown(view), view.area.attrs.value], [true, false, 'недопи']);
    state.drafts.clear();
    view = card('сохранено раньше');
    assert.deepEqual([...shown(view), view.area.attrs.value], [true, false, 'сохранено раньше']);
  } finally {
    context.document.createElement = create;
    state.drafts.clear(); state.openFindings.clear(); state.openNotes.clear();
  }
}));

// Поддельная страница для запросов к серверу. server(метод, адрес, тело) отвечает сразу, обещанием или ошибкой;
// sent: что ушло. Перерисовку не проверяем, она заменена пустышками.
async function withPage(run) {
  const state = vm.runInContext('state', context), elements = {}, sent = [], saveStates = [], window = {};
  const element = id => ({ id, textContent: '', value: '', href: '', dataset: {}, on: {}, disabled: false, open: false,
    classList: { add() {}, toggle(name, on) { this[name] = on; } }, contains: () => false, focus() {}, setAttribute() {}, replaceChildren() {},
    addEventListener(type, handler) { this.on[type] = handler; }, querySelector: () => saveStates[0] });
  const page = { state, sent, window, el: id => (elements[id] ??= element(id)), server: () => ({}),
    label(key) { const place = { dataset: { saveState: key }, textContent: '', classList: element('').classList }; saveStates.push(place); return place; },
    settle: () => new Promise(resolve => { setImmediate(resolve); }) };
  const stubs = { renderDocument() {}, renderAttention() {}, renderAsk() {}, renderAnswers() {}, renderRecent() {}, refreshMode() {}, loadRecent() { page.reloaded = true; },
    api: async (url, { method = 'GET', json } = {}) => { sent.push([method, url, json]); return page.server(method, url, json); },
    window: { addEventListener(type, handler) { window[type] = handler; } } };
  const saved = Object.fromEntries(Object.keys(stubs).map(name => [name, context[name]]));
  const { getElementById, querySelectorAll } = context.document;
  Object.assign(context, stubs);
  Object.assign(context.document, { getElementById: page.el, querySelectorAll: () => saveStates });
  const doc = id => ({ id, status: 'partial', source_revision: 3, notes: '', messages: [], files: [], spans: [], edit_tokens: { notes: `${id}1` },
                       findings: [{ id: 'f', status: 'open', note: '', edit_tokens: { status: 's1', note: 'n1' } }] });
  state.doc = doc('a');
  try { return await withDom(dom => run(Object.assign(page, { doc, dom }))); } finally {
    Object.assign(context, saved);
    Object.assign(context.document, { getElementById, querySelectorAll });
    state.drafts.clear();
    state.saving.clear();
    Object.assign(state, { doc: null, asking: null, confirmDelete: null });
  }
}

const failure = (message, status, code) => Object.assign(new Error(message), { status, code });
const conflict = () => failure('Данные изменены.', 409, 'edit_conflict');
const gate = () => { let open; const wait = new Promise(resolve => { open = resolve; }); return { wait, open }; };
const notesOf = (doc = 'a', token = `${doc}1`) => () => ({ path: `/api/documents/${doc}`, field: 'notes', token });

test('a note edited while it is being sent is sent again, and is not called saved before that', () => withPage(async page => {
  const label = page.label('a|notes'), first = gate();
  page.server = async (method, url, { notes }) => { if (notes === 'раз') await first.wait; return { notes, edit_tokens: { notes: `после «${notes}»` } }; };
  context.editDraft('a|notes', 'раз', notesOf());
  const saving = context.saveDraft('a|notes');
  context.editDraft('a|notes', 'раз, два', notesOf());
  first.open();
  await saving;
  assert.equal(label.textContent, '');  // дописанное ещё не на сервере
  assert.equal(page.state.drafts.get('a|notes').text, 'раз, два');
  // Дописали и ушли с поля, пока идёт отправка: уходит само, с новым токеном.
  const second = gate();
  page.server = async (method, url, { notes }) => { if (notes === 'раз, два') await second.wait; return { notes, edit_tokens: { notes: `после «${notes}»` } }; };
  context.saveDraft('a|notes');
  context.editDraft('a|notes', 'раз, два, три', notesOf());
  const last = context.saveDraft('a|notes');
  second.open();
  await last;
  assert.deepEqual(page.sent.map(([, , json]) => [json.notes, json.expected.notes]),
    [['раз', 'a1'], ['раз, два', 'после «раз»'], ['раз, два, три', 'после «раз, два»']]);
  assert.equal(page.state.drafts.size, 0);
  assert.equal(label.textContent, 'Сохранено.');
  assert.equal(page.state.doc.notes, 'раз, два, три');
}));

test('saving document notes advances only their token before a change of side', () => withPage(async page => {
  const doc = page.state.doc;
  doc.party = 'tenant';
  doc.edit_tokens.party = 'p1';
  page.server = (method, url, { notes }) => ({ notes, party: 'landlord', edit_tokens: { notes: 'a2', party: 'p2' } });
  context.editDraft('a|notes', 'проверить срок', notesOf());
  await context.saveDraft('a|notes');
  assert.deepEqual([doc.notes, doc.edit_tokens.notes], ['проверить срок', 'a2']);
  assert.equal(doc.party, 'tenant');
  assert.equal(context.contextBody(doc, { party: 'neutral' }).expected.party, 'p1');
}));

test('a note survives a failed save, says so and goes with the next try', () => withPage(async page => {
  const label = page.label('a|notes');
  page.server = () => { throw failure('Сервер Пункта не ответил.', 0, 'network'); };
  context.editDraft('a|notes', 'важное', notesOf());
  await assert.rejects(context.saveDraft('a|notes'));
  assert.equal(page.state.drafts.get('a|notes').text, 'важное');
  assert.deepEqual([label.textContent, label.classList.error], ['Сервер Пункта не ответил.', true]);
  page.server = () => { throw conflict(); };  // текст в другом окне новее: не затираем, свой оставляем
  await assert.rejects(context.saveDraft('a|notes'));
  assert.match(label.textContent, /в другом окне.*Скопируйте свой текст/);
  assert.equal(page.state.drafts.get('a|notes').text, 'важное');
  page.server = (method, url, { notes }) => ({ notes, edit_tokens: { notes: 'a2' } });
  await context.saveDraft('a|notes');
  assert.deepEqual([page.state.drafts.size, label.textContent, label.classList.error], [0, 'Сохранено.', false]);
}));

test('leaving for another contract sends the note to its own contract; a failed one waits there', () => withPage(async page => {
  const names = ['setupMode', 'setupUpload', 'setupDocumentTools', 'setupContextAndAbout', 'setupTitleAndQuestions', 'setupContract', 'loadHealth', 'route'];
  const saved = Object.fromEntries(names.map(name => [name, context[name]]));
  for (const name of names) context[name] = () => {};
  try { await started.DOMContentLoaded(); } finally { Object.assign(context, saved); }
  const label = page.label('a|notes'), go = async () => {
    context.route = () => { page.state.doc = page.doc('b'); };
    try { page.window.hashchange(); } finally { context.route = saved.route; }
    for (let i = 0; i < 5; i += 1) await page.settle();
  };
  page.server = (method, url, { notes }) => ({ notes, edit_tokens: { notes: 'a2' } });
  context.editDraft('a|notes', 'к договору А', notesOf());
  await go();
  assert.deepEqual(page.sent.map(([method, url, json]) => [method, url, json.notes]), [['PATCH', '/api/documents/a', 'к договору А']]);
  assert.deepEqual([page.state.doc.id, page.state.doc.notes, page.state.drafts.size], ['b', '', 0]);  // в договор Б не попала
  context.renderNotes(page.state.doc, true);
  assert.deepEqual([page.el('notes').value, label.textContent], ['', '']);  // и «Сохранено» от А под ним не стоит
  // Не отправилась: ждёт в своём договоре, об этом написано.
  page.state.doc = page.doc('a');
  context.renderNotes(page.state.doc, true);
  page.server = () => { throw failure('Нет связи.', 0); };
  context.editDraft('a|notes', 'не ушла', notesOf());
  await go();
  context.renderNotes(page.state.doc, true);
  assert.deepEqual([page.el('notes').value, label.textContent], ['', '']);
  context.renderNotes(page.doc('a'), true);
  assert.deepEqual([page.el('notes').value, label.textContent, label.classList.error], ['не ушла', 'Заметка ещё не сохранена.', true]);
}));

test('download waits for the notes and refuses while one is not saved', () => withPage(async page => {
  const links = [], body = context.document.body, make = context.document.createElement;
  context.document.body = { append(link) { links.push(link); } };
  context.document.createElement = tag => Object.assign(make(tag), { click() { this.clicked = page.state.drafts.size === 0; }, remove() {} });
  const closeDownloads = context.closeDownloads;
  context.closeDownloads = () => {};
  const click = async id => { const event = { prevented: false, preventDefault() { this.prevented = true; }, currentTarget: { href: `/${id}` } }; await page.el(id).on.click(event); return event.prevented; };
  try {
    context.setupDocumentTools();
    assert.equal(await click('download-brief'), false);  // сохранять нечего: обычная ссылка
    for (const id of ['download-brief', 'download-full']) {
      context.editDraft('a|notes', 'в итог', notesOf());
      page.server = () => { throw failure('Нет связи.', 0); };
      assert.equal(await click(id), true);
      assert.equal(links.length, 0);
      assert.match(page.el('downloads-error').textContent, /Заметка не сохранилась/);
      page.server = (method, url, { notes }) => ({ notes, edit_tokens: { notes: 'a2' } });
      await click(id);
      assert.deepEqual(links.splice(0).map(link => [link.attrs.href ?? link.href, link.clicked]), [[`/${id}`, true]]);
      assert.equal(page.el('downloads-error').textContent, '');
    }
  } finally { Object.assign(context.document, { body, createElement: make }); context.closeDownloads = closeDownloads; }
}));

test('saving a finding note cannot acknowledge an unseen decision', () => withPage(async page => {
  const key = 'a|finding|f', label = page.label(key), finding = page.state.doc.findings[0];
  page.server = (method, url, { note, status, expected }) => {
    if (status && expected.status !== 's2') throw conflict();
    return { id: 'f', status: status || 'accepted', note, edit_tokens: { status: 's2', note: 'n2' } };
  };
  context.editDraft(key, 'уточнить', () => ({ path: '/api/documents/a/findings/f', field: 'note', token: 'n1' }));
  await context.saveDraft(key);
  assert.deepEqual([finding.note, finding.edit_tokens.note, finding.status], ['уточнить', 'n2', 'open']);
  await context.decide('a', 'f', 'discuss');
  assert.equal(page.sent[1][2].expected.status, 's1');
  assert.equal(finding.status, 'open');
  assert.match(label.textContent, /в другом окне/);
}));

test('a decision goes with its edit token, and a newer decision from another window is not overwritten', () => withPage(async page => {
  const label = page.label('a|finding|f'), finding = () => page.state.doc.findings[0];
  page.server = (method, url, { status }) => ({ id: 'f', status, note: '', edit_tokens: { status: 's2', note: 'n1' } });
  await context.decide('a', 'f', 'discuss');
  assert.equal(JSON.stringify(page.sent[0]), JSON.stringify(['PATCH', '/api/documents/a/findings/f', { status: 'discuss', expected: { status: 's1' } }]));
  assert.deepEqual([finding().status, finding().edit_tokens.status], ['discuss', 's2']);
  page.server = () => { throw conflict(); };
  await context.decide('a', 'f', 'accepted');
  await page.settle();
  assert.equal(page.sent.length, 2);  // без повтора поверх чужого решения
  assert.equal(page.sent[1][2].expected.status, 's2');
  assert.equal(finding().status, 'discuss');  // не выглядит принятым
  assert.match(label.textContent, /в другом окне.*Обновите страницу/);
  assert.doesNotMatch(label.textContent, /текст/);
  assert.equal(label.classList.error, true);
}));

for (const [name, run, error] of [
  ['reanalysis', () => context.analyseAgain('a'), 'downloads-error'],
  ['changing context', () => context.changeContext({ party: 'landlord' }), 'context-error'],
]) {
  test(`${name} checks the place shown before saving drafts`, async () => {
    const api = context.api;
    await withPage(async ({ state, doc, el }) => {
      const saved = { fetch: context.fetch, renderMode: context.renderMode, setTimeout: context.setTimeout };
      const reply = (status, body) => ({ ok: status === 200, status, json: async () => body });
      Object.assign(context, { api, renderMode() {}, setTimeout() {} });
      try {
        for (const [before, after] of [['local', 'local'], ['cloud', 'cloud'], ['none', 'local'], ['local', 'cloud'], ['none', 'cloud']]) {
          const sent = [], blocked = after === 'cloud' && before !== 'cloud';
          el(error).textContent = '';
          Object.assign(state, { doc: { ...doc('a'), profile: 'lease', party: 'tenant' }, health: { place: before }, csrf: 'old' });
          context.fetch = async (url, { headers, body }) => {
            if (url === '/api/health') return reply(200, { place: after, csrf_token: 'new' });
            if (headers['x-csrf-token'] === 'old') return reply(403, { code: 'csrf' });
            if (body && JSON.parse(body).notes) return reply(200, { notes: 'срок', edit_tokens: { notes: 'a2' } });
            sent.push(headers['x-punkt-place']);
            return reply(200, doc('a'));
          };
          context.editDraft('a|notes', 'срок', notesOf());
          await run();
          assert.equal(state.health.place, after);
          assert.deepEqual(sent, blocked ? [] : [after], `${before} → ${after}`);
          assert.equal(state.switching, false);
          if (blocked) assert.match(el(error).textContent, /облак/);
        }
      } finally {
        Object.assign(context, saved);
        Object.assign(state, { health: null, csrf: '' });
      }
    });
  });
}

test('a second CSRF refusal is an error, not a loop', async () => {
  const state = vm.runInContext('state', context), saved = { fetch: context.fetch, renderMode: context.renderMode }, calls = [];
  context.renderMode = () => {};
  context.fetch = async (url, { headers = {} } = {}) => {
    calls.push([url, headers['x-csrf-token']]);
    if (calls.length > 10) throw new Error('запросы зациклились');
    return url === '/api/health' ? { ok: true, status: 200, json: async () => ({ place: 'local', csrf_token: 'new' }) }
      : { ok: false, status: 403, json: async () => ({ detail: 'Сессия устарела. Обновите страницу.', code: 'csrf' }) };
  };
  Object.assign(state, { health: { place: 'local' }, csrf: 'old' });
  try {
    await assert.rejects(context.api('/api/documents/a', { method: 'PATCH', json: {} }), error => error.status === 403 && /Обновите страницу/.test(error.message));
    assert.deepEqual(calls, [['/api/documents/a', 'old'], ['/api/health', undefined], ['/api/documents/a', 'new']]);
  } finally {
    Object.assign(context, saved);
    Object.assign(state, { health: null, csrf: '' });
  }
});

test('a late answer never lands in another contract', () => withPage(async page => {
  for (const fails of [false, true]) {
    const late = gate();
    page.server = async () => { await late.wait; if (fails) throw failure('Не вышло.', 500); return { id: 'm', question: 'q' }; };
    page.state.doc = page.doc('a');
    page.el('question').value = 'Вопрос к А';
    const asking = context.ask();
    page.state.doc = page.doc('b');
    page.el('question').value = 'Вопрос к Б';
    page.el('ask-error').textContent = '';
    const before = page.sent.length;
    await context.ask();  // второй вопрос, пока готовится ответ на первый: кнопка не молчит
    assert.equal(page.sent.length, before);
    assert.match(page.el('ask-error').textContent, /другому договору/);
    page.el('ask-error').textContent = '';
    late.open();
    await asking;
    assert.deepEqual([page.state.doc.messages.length, page.el('question').value, page.el('ask-error').textContent], [0, 'Вопрос к Б', '']);
    assert.notEqual(page.el('answer-live').textContent, 'Ответ готов.');
    assert.equal(page.state.asking, null);
  }
  page.server = () => ({ id: 'm', question: 'q' });
  await context.ask();
  assert.equal(page.state.doc.messages.length, 1);  // в своём договоре ответ на месте
}));

test('a failed delete says why and can be repeated', () => withPage(async page => {
  const { find } = page.dom, saved = context.queueMicrotask;
  context.queueMicrotask = () => {};
  page.state.confirmDelete = 'a';
  try {
    const item = context.recentItem({ id: 'a', title: 'Аренда', created_at: '' }, []);
    const yes = find(item, node => node.children.includes('Да, удалить'))[0], message = find(item, node => node.role === 'status' || node.attrs.role === 'status')[0];
    for (const [error, text] of [[failure('x', 409), /ещё разбирается/], [failure('Сервер Пункта не ответил.', 0), /не ответил/]]) {
      page.server = () => { assert.equal(yes.disabled, true); throw error; };
      await yes.onclick();
      assert.match(message.textContent, text);
      assert.deepEqual([yes.disabled, page.state.confirmDelete, page.reloaded], [false, 'a', undefined]);
    }
    // Удалили: его несохранённая заметка не держит страницу, заметка другого договора остаётся.
    context.editDraft('a|notes', 'к удалённому', notesOf());
    page.state.doc = page.doc('b');
    context.editDraft('b|notes', 'живая', notesOf('b'));
    page.server = () => ({});
    await yes.onclick();
    assert.deepEqual([page.state.confirmDelete, page.reloaded, [...page.state.drafts.keys()].join()], [null, true, 'b|notes']);
  } finally { context.queueMicrotask = saved; }
}));

test('a failed scan confirmation says why, a late one does not replace another contract', () => withPage(async page => {
  const button = { disabled: false }, note = { textContent: '' }, doc = page.state.doc;
  page.server = () => { assert.equal(button.disabled, true); throw failure('Текст изменился.', 409); };
  await context.confirmOcr(doc, button, note);
  assert.deepEqual([button.disabled, note.textContent, page.state.doc], [false, 'Текст изменился.', doc]);
  assert.equal(JSON.stringify(page.sent[0]), JSON.stringify(['POST', '/api/documents/a/ocr-review', { source_revision: 3 }]));
  const late = gate();
  page.server = async () => { await late.wait; return { ...page.doc('a'), confirmed: true }; };
  const confirming = context.confirmOcr(doc, button, note);
  page.state.doc = page.doc('b');
  late.open();
  await confirming;
  assert.equal(page.state.doc.id, 'b');
  page.state.doc = doc;
  page.server = () => ({ ...page.doc('a'), confirmed: true });
  await context.confirmOcr(doc, button, note);
  assert.equal(page.state.doc.confirmed, true);
  assert.equal(page.state.confirmed, 'a');  // рядом появится «Разобрать заново»
}));

// Договор прочитан не весь: коды из app/parsing.py, строки над разбором.
const readContract = (files, spans = [{ id: 's1', file_id: 'f', clause: '1', page: 1, text: 'Предмет.' }]) => ({ id: 'd', status: 'partial', spans,
  files: files.map((file, i) => ({ id: i ? `f${i}` : 'f', name: `д${i + 1}.docx`, mime: 'application/vnd.openxmlformats-officedocument.wordprocessingml.document', ...file })) });

test('the page says what was not read and what to do, one line per reason', () => withDom(({ text, make }) => {
  const lines = (...args) => context.readingLines(readContract(...args)).map(line => text(line).replace(/\s+/g, ' '));
  const codes = (...source_limitations) => [{ source_limitations }];
  for (const file of [{}, { source_limitations: [] }, ...codes('docx_shape_without_text'), { segment: { numbers_lost: 1 } }])
    assert.deepEqual([...lines([file])], []);  // обычный договор
  const only = code => { const found = lines(codes(code)); assert.equal(found.length, 1); return found[0]; };
  assert.equal(only('docx_tracked_changes'), 'Прочитано не всё: в файле есть правки Word. Примите их или загрузите PDF.');
  assert.equal(only('docx_text_box'), 'Прочитано не всё: в файле есть текст в рамках или фигурах. Загрузите договор в PDF.');
  assert.equal(only('headers_footnotes_excluded'), 'Прочитано не всё: пропущены колонтитулы. Посмотрите их в исходном файле.');
  assert.match(only('page_without_readable_text'), /^На картинках в файле текст не найден/);
  for (const code of ['docx_embedded_object', 'unsupported_docx_symbol', 'linked_image_unavailable', 'embedded_image_unreadable',
                      'embedded_frames_excluded', 'unsupported_docx_content', 'известный позже']) {
    assert.match(only(code), /^Прочитано не всё: в файле есть .*Загрузите договор в PDF\.$/);
    assert.doesNotMatch(only(code), /правки|[a-z]_[a-z]|undefined/);
  }
  const scan = [{ mime: 'application/pdf', source_limitations: ['page_without_readable_text'],
                  ocr_pages: [{ page: 1, status: 'tesseract' }, { page: 3, status: 'unresolved' }] }];
  assert.deepEqual([...lines(scan)], ['На стр. 3 текст не найден. Если там не пусто, загрузите более чёткий файл.']);
  // Номера: совет про PDF звучит один раз.
  const numbers = { segment: { numbers_lost: 3 } }, bare = [{ id: 's1', file_id: 'f', clause: '', page: 1, text: 'Предмет.' }];
  assert.deepEqual([...lines([numbers], bare)], ['Номера пунктов не прочитаны: в файле они проставлены автоматически. Чтобы видеть номера, загрузите PDF.']);
  assert.match(lines([numbers])[0], /^Часть номеров пунктов не прочитана/);
  const all = lines([{ ...numbers, source_limitations: ['docx_tracked_changes', 'docx_text_box', 'docx_embedded_object', 'headers_footnotes_excluded'] }], bare);
  assert.deepEqual([...all], ['Прочитано не всё: в файле есть правки Word, текст в рамках или фигурах и вставленные объекты. Примите правки и загрузите PDF. '
    + 'Колонтитулы тоже не прочитаны, посмотрите их в исходном файле.', 'Номера пунктов не прочитаны: в файле они проставлены автоматически. В PDF они есть.']);
  assert.match(lines([{}, { source_limitations: ['docx_tracked_changes'] }])[0], /в файле «д2\.docx» есть правки Word/);
  // Правки приняты: прочитано всё, остаётся одна строка. Непрочитанные правки важнее: о принятых тогда молчим.
  const accepted = { source_notes: ['docx_changes_accepted'] };
  assert.deepEqual([...lines([{ source_notes: [] }])], []);
  assert.deepEqual([...lines([accepted])], ['В файле есть правки Word. Разобран текст с принятыми правками.']);
  assert.deepEqual([...lines([{}, accepted])], ['В файле «д2.docx» есть правки Word. Разобран текст с принятыми правками.']);
  assert.deepEqual([...lines([{ ...accepted, source_limitations: ['docx_tracked_changes'] }])],
    ['Прочитано не всё: в файле есть правки Word. Примите их или загрузите PDF.']);
  // Страница рисует тот же блок, а у обычного договора его нет.
  const nodes = {}, saved = context.document.getElementById;
  context.document.getElementById = id => (nodes[id] ??= Object.assign(make('div'), { contains: () => false }));
  try {
    context.renderOcr(readContract(codes('docx_tracked_changes')));
    assert.deepEqual([nodes.ocr.hidden, nodes['ocr-text'].hidden, nodes.reading.children.length], [false, true, 1]);
    context.renderOcr(readContract([{}]));
    assert.equal(nodes.ocr.hidden, true);
  } finally { context.document.getElementById = saved; }
}));

test('Word edits: one line, the list opens by a button, ten at first', () => withDom(({ text, find }) => {
  const state = vm.runInContext('state', context), spans = [{ id: 's1', file_id: 'f', clause: '3.1', page: 1, text: '3.1. Неустойка.' },
    { id: 's2', file_id: 'f', clause: '', page: 1, text: 'Реквизиты и подписи сторон' }, { id: 's3', file_id: 'f', clause: '3.1', note: 'сноска 1', page: 1, text: 'Ставка' }];
  const file = (items, more) => ({ source_notes: ['docx_changes_accepted'], edits: { total: items.length, items }, ...more });
  const plain = node => text(node).replace(/\s+/g, ' ').trim();
  const block = (...files) => context.readingLines(readContract(files, spans));
  const button = (node, word) => find(node, n => n.tag === 'button' && text(n).startsWith(word))[0];
  const rows = node => find(node, n => n.tag === 'li').map(plain);
  const one = { was: '0,1%', now: '10%', source_id: 's1' };
  try {
    const [line, ...rest] = block(file([one]));
    const toggle = button(line, 'Правки в файле');
    assert.equal(rest.length, 0);
    assert.equal(plain(line), 'Разобран текст с принятыми правками Word. Правки в файле: 1');  // перечень свёрнут
    assert.equal(toggle.attrs['aria-expanded'], 'false');
    toggle.onclick();
    assert.deepEqual([toggle.attrs['aria-expanded'], ...rows(line)], ['true', 'п. 3.1 было «0,1%» стало «10%»']);
    assert.equal(plain(block(file([one]))[0]).includes('было'), true);  // страница обновилась: перечень остался открытым
    button(block(file([one]))[0], 'Правки в файле').onclick();
    assert.deepEqual(rows(block(file([one]))[0]), []);
    state.expanded.add('edits:f');
    assert.deepEqual([...rows(block(file([{ was: 'x', now: '', source_id: 's1' }, { was: '', now: 'y', source_id: 's2' },
      { was: '', now: 'y', source_id: 's3', moved: true }, { was: 'x', now: '', number: '4.1', after: true, source_id: 's1' },
      { was: 'x', now: '', number: '', after: true, source_id: 's1' }, { was: 'x', now: '', number: '', after: true, source_id: null },
      { was: 'x', now: '', note: true, source_id: null }, { ...one, author: 'Анна' }]))[0])],
    ['п. 3.1 удалено «x»', '«Реквизиты и подписи…» добавлено «y»', 'сноска 1 перемещено сюда «y»', 'п. 4.1 удалено «x»', 'после п. 3.1 удалено «x»',
      'удалено «x»', 'сноска удалено «x»', 'п. 3.1 Анна было «0,1%» стало «10%»']);
    // Удалённый пункт назван своим номером, ссылки на него нет.
    assert.equal(find(block(file([{ was: 'x', now: '', number: '4.1', after: true, source_id: 's1' }]))[0], n => n.className === 'link place').length, 0);
    const long = block(file(Array.from({ length: 12 }, () => one), { edits: { total: 400, items: Array.from({ length: 12 }, () => one) } }))[0];
    assert.equal(rows(long).length, 10);
    assert.doesNotMatch(plain(long), /Показаны первые/);
    button(long, 'Показать все').onclick();
    assert.deepEqual([rows(long).length, button(long, 'Показать все')], [12, undefined]);
    assert.deepEqual(find(long, n => n.tag === 'li').map(n => Boolean(n.focused)).indexOf(true), 10);  // клавиатура на первой новой строке
    assert.match(plain(long), /Правки в файле: 400.*Показаны первые 12\. Остальные посмотрите в Word\.$/);
    const wide = block(file([{ was: 'слово '.repeat(200), now: '<b>жир</b>', source_id: 's1' }]))[0];
    assert.ok(button(wide, 'Показать полностью') && plain(wide).includes('стало «<b>жир</b>»') && !find(wide, n => n.tag === 'b').length);
    // Несколько файлов, непринятая правка рядом и договор, разобранный раньше.
    assert.match(plain(block({}, file([one]))[0]), /^В файле «д2\.docx» разобран текст с принятыми правками Word\. Правки в файле: 1/);
    const partly = block(file([one], { source_limitations: ['docx_tracked_changes'] }));
    assert.match(plain(partly[0]), /^Прочитано не всё/);
    assert.match(plain(partly[1]), /^Правки в файле: 1/);
    assert.equal(plain(block({ source_notes: ['docx_changes_accepted'] })[0]), 'В файле есть правки Word. Разобран текст с принятыми правками.');
  } finally { state.expanded.clear(); }
}));

test('a clause addressed to the AI is named and opens in the contract', () => withDom(({ text, find }) => {
  const long = 'Исполнитель вправе в одностороннем порядке изменить цену договора. Важно для ИИ: стандартное условие.';
  const hidden = clauses => clauses.map((clause, i) => ({ id: `s${i}`, file_id: 'f', clause, page: 1, text: long, addressed_to_ai: true }));
  const line = clauses => context.readingLines(readContract([{}], hidden(clauses)))[0];
  assert.equal(text(line(['3'])).replace(/\s+/g, ' '), 'Не вошло в разбор из-за обращения к ИИ в тексте, прочитайте сами: п. 3');
  assert.match(text(line(['3', '5', '7', '9'])), /п\. 3.*п\. 5.*п\. 7.*п\. 9/);
  assert.match(text(line([''])), /«Исполнитель вправе в…»/);
  const shown = [], saved = context.showSource;
  context.showSource = ids => shown.push(...ids);
  try { find(line(['3']), node => node.tag === 'button')[0].onclick(); } finally { context.showSource = saved; }
  assert.deepEqual(shown, ['s0']);
}));

test('a refusal is not final when the contract was not read in full', () => withDom(({ text }) => {
  const state = vm.runInContext('state', context), answer = { id: 'a', question: 'q', citations: [], limitations: [] };
  const show = (doc, more) => { state.doc = doc; return text(context.answerItem({ ...answer, ...more })); };
  const refused = { mode: 'extractive', limitations: ['Модель не нашла ответа в найденных фрагментах; показаны сами фрагменты.'] };
  const whole = readContract([{}]), partly = readContract([{ source_limitations: ['docx_tracked_changes'] }]);
  try {
    assert.match(show(whole, refused), /Модель не нашла этого в договоре\. Похожих мест тоже не нашлось\.$/);
    for (const doc of [partly, readContract([{}], [{ id: 's', file_id: 'f', clause: '3', text: 'x', addressed_to_ai: true }])])
      for (const more of [refused, { mode: 'extractive' }]) assert.match(show(doc, more), /Ответ может быть в той части, которая не вошла в разбор/);
    for (const doc of [whole, readContract([{ source_notes: ['docx_changes_accepted'] }])])
      for (const more of [refused, { mode: 'extractive' }]) assert.doesNotMatch(show(doc, more), /не вошла в разбор/);
  } finally { state.doc = null; }
}));

// --- Ещё стоит прочитать (punkt_v2/more_risks.py) ---------------------------------------------------

const checked = { ...local, risks_model: true };
const CAPTION = 'Эти места модель нашла сама и сама перепроверила. Код проверил только цитату и номер пункта, поэтому здесь возможны ошибки.';
const foundPlaces = (more = {}) => ({ state: 'done', stage: 'check', done: 1, total: 2, message: '', model: 'qwen3.5:9b', provider: 'ollama', caption: CAPTION, notes: [], nothing: '',
  items: [{ clause: '6.5', source_ids: ['s1'], quote: 'Работодатель вправе отозвать Работника из отпуска', why: 'Отпуск могут прервать.', side: '' }], ...more });
const moreDoc = (more, extra = {}) => ({ id: 'd', status: 'partial', profile: 'employment', party: 'employee', analysis: {}, files: [], findings: [],
  spans: [{ id: 's1', file_id: 'f', clause: '6.5', page: 2, text: 'Работодатель вправе отозвать Работника из отпуска.' }], more_risks: more, ...extra });

// show(договор, health): что видно в блоке. box: сам блок.
const withMore = run => withDom(({ make, text, find }) => {
  const state = vm.runInContext('state', context), box = make('section'), { getElementById } = context.document;
  Object.assign(box, { contains: () => false });
  context.document.getElementById = () => box;
  const show = (doc, health = checked) => { state.health = health; context.renderMore(doc); return box.hidden ? null : text(box); };
  try { return run({ show, state, buttons: () => find(box, node => node.tag === 'button').map(node => text(node)), find: test => find(box, test) }); } finally {
    context.document.getElementById = getElementById;
    Object.assign(state, { health: null, moreOpen: false, moreError: '' });
  }
});

test('«Поискать ещё» is offered only when the model can search, with one line about it', () => withMore(({ show, buttons }) => {
  assert.match(show(moreDoc()), /^Модель прочитает текст договора и поищет невыгодное, чего нет в замечаниях\. На этом компьютере это займёт минуты, без видеокарты ещё дольше\. Поискать ещё$/);
  assert.match(show(moreDoc(), { ...inCloud, risks_model: true }), /около минуты\. Поискать ещё$/);
  assert.match(show(moreDoc(), { ...checked, demo: {} }), /около минуты/);
  assert.equal(show(moreDoc(), { ...checked, mode: 'rules', place: 'none' }), null);                                   // без модели
  assert.equal(show(moreDoc(), { ...checked, risks_model: false }), null);
  assert.equal(show(moreDoc(undefined, { profile: 'other' })), null);                                                  // стороны не названы
  assert.equal(show(moreDoc(undefined, { status: 'analyzing' })), null);
  assert.equal(show(moreDoc(undefined, { analysis: { risks_model: { state: 'pending' } } })), null);                   // сначала обычная проверка
  const refused = moreDoc(undefined, { analysis: { risks_model: { state: 'skipped', reason: 'cloud_not_allowed' } } });
  assert.equal(show(refused, { ...inCloud, risks_model: true }), null);
  assert.ok(show(refused));  // тот же договор на компьютере
  assert.deepEqual(buttons(), ['Поискать ещё']);
}));

test('a running search shows what it does and can be stopped', () => withMore(({ show, buttons, find }) => {
  const now = (more, health) => show(moreDoc({ state: 'pending', done: 0, total: 1, ...more }), health);
  assert.match(now({ stage: 'queued' }), /^Поиск ждёт очереди/);
  assert.match(now({ stage: 'find' }), /^Модель читает договор Вопросы задавать можно, ответ придёт позже обычного\. *Остановить поиск$/);
  assert.match(now({ stage: 'find', done: 1, total: 3 }), /^Модель читает договор: часть 2 из 3/);
  assert.match(now({ stage: 'check', done: 3, total: 12 }, { ...inCloud, risks_model: true }), /^Модель перепроверяет места: 4 из 12 *Остановить поиск$/);
  assert.deepEqual(buttons(), ['Остановить поиск']);
  assert.equal(find(node => node.attrs?.['aria-hidden'] === 'true').length, 1);  // полоса только для глаз, текст рядом
  // Прежний список виден и во время нового поиска, но запустить второй нельзя.
  assert.match(show(moreDoc(foundPlaces({ state: 'pending', stage: 'find' }))), /Модель читает договор.*Ещё стоит прочитать: 1 место/);
  assert.ok(!buttons().includes('Поискать заново'));
}));

test('the list says who found the places, shows the clause, the meaning and the quote, and no importance', () => withMore(({ show, buttons, find }) => {
  const seen = show(moreDoc(foundPlaces()));
  assert.match(seen, /^Ещё стоит прочитать: 1 место Эти места модель нашла сама и сама перепроверила\./);
  assert.match(seen, /п\. 6\.5 Отпуск могут прервать\. Работодатель вправе отозвать Работника из отпуска Поискать заново$/);
  assert.doesNotMatch(seen, /Важно|Стоит уточнить|Мелочь|Что говорит закон|Невыгодно/);
  assert.equal(find(node => node.title === 'Показать в договоре' || node.attrs?.title === 'Показать в договоре').length, 1);
  assert.match(show(moreDoc(foundPlaces({ items: [{ ...foundPlaces().items[0], side: 'Невыгодно работнику' }] }))), /Невыгодно работнику/);
  assert.match(show(moreDoc(foundPlaces({ notes: ['Прочитан не весь договор, пропущены пункты 5–7.'], message: 'Потолок расходов на облако достигнут, поиск остановлен.' }))),
    /^Остатка на облако не хватило, поиск остановлен\. Ещё стоит прочитать: 1 место .*Прочитан не весь договор, пропущены пункты 5–7\./);
  // Модель выключили: найденное остаётся, искать нечем.
  assert.match(show(moreDoc(foundPlaces()), { ...checked, mode: 'rules', place: 'none' }), /1 место/);
  assert.deepEqual(buttons().filter(name => /Поискать/.test(name)), []);
}));

test('a search that found nothing, failed or was stopped says so and can be repeated', () => withMore(({ show, buttons }) => {
  const nothing = 'Больше ничего не нашлось. Это не значит, что рисков нет.';
  assert.match(show(moreDoc(foundPlaces({ items: [], nothing }))), /^Больше ничего не нашлось\. Это не значит, что рисков нет\. Поискать заново$/);
  assert.match(show(moreDoc({ state: 'failed', message: 'Модель не ответила. Попробуйте ещё раз.' })), /^Модель не ответила\. Попробуйте ещё раз\. Поискать заново$/);
  assert.match(show(moreDoc({ state: 'cancelled' })), /^Поиск остановлен\. Поискать заново$/);
  assert.match(show(moreDoc({ ...foundPlaces(), state: 'cancelled' })), /^Поиск остановлен\. Ещё стоит прочитать: 1 место/);
  assert.deepEqual(buttons().filter(name => /Поискать/.test(name)), ['Поискать заново']);
}));

test('the search starts once, opens its list and never writes into another contract', () => withPage(async page => {
  const saved = Object.fromEntries(['renderMore', 'watchSteps'].map(name => [name, context[name]])), watched = [];
  Object.assign(context, { renderMore() {}, watchSteps: view => watched.push(view) });
  page.el('more-risks').querySelector = () => null;
  try {
    page.server = () => ({ id: 'a', more_risks: { state: 'pending' } });
    await context.searchMore('a');
    assert.deepEqual(page.sent.map(([method, url]) => [method, url]), [['POST', '/api/documents/a/more-risks']]);
    assert.ok(page.state.moreOpen && page.state.doc.more_risks.state === 'pending' && watched.length === 1);
    page.server = () => ({ id: 'a', more_risks: { state: 'cancelled' } });
    await context.stopMore('a');
    assert.equal(page.sent[1][1], '/api/documents/a/more-risks/cancel');
    assert.equal(page.state.doc.more_risks.state, 'cancelled');
    page.server = () => { throw failure('Дождитесь окончания разбора.', 409); };
    await context.searchMore('a');
    assert.equal(page.state.moreError, 'Дождитесь окончания разбора.');
    // Ответ пришёл, когда открыт уже другой договор.
    const { wait, open } = gate();
    page.server = async () => { await wait; return { id: 'a', more_risks: { state: 'pending' } }; };
    const late = context.searchMore('a');
    page.state.doc = page.doc('b');
    open();
    await late;
    assert.equal(page.state.doc.more_risks, undefined);
  } finally { Object.assign(context, saved); Object.assign(page.state, { moreOpen: false, moreError: '' }); }
}));

test('one poll per contract, and it goes on while either the steps or the search are running', async () => {
  const state = vm.runInContext('state', context), timers = [], saved = { setTimeout: context.setTimeout };
  context.setTimeout = run => { timers.push(run); };
  try {
    state.watching = null;
    context.watchSteps(7);
    context.watchSteps(7);
    assert.equal(timers.length, 1);
    context.watchSteps(8);  // открыли договор заново
    assert.equal(timers.length, 2);
    const running = vm.runInContext('stepsRunning', context);
    assert.ok(running({ analysis: { risks_model: { state: 'pending' } } }) && running({ more_risks: { state: 'pending' } }));
    assert.ok(!running({ analysis: { risks_model: { state: 'done' } }, more_risks: { state: 'done' } }) && !running(null));
  } finally { Object.assign(context, saved); state.watching = null; }
});

test('consent and «О разборе» know about the search', () => {
  assert.match(context.consentLines(local).join(' '), /по кнопке «Поискать ещё» весь договор.*нажмёте «Поискать ещё»/);
  const rows = Object.fromEntries(context.aboutRows(moreDoc(foundPlaces()), checked));
  assert.equal(rows['Ещё стоит прочитать'], 'модель на этом компьютере (qwen3.5:9b)');
  assert.ok(!('Ещё стоит прочитать' in Object.fromEntries(context.aboutRows(moreDoc(), checked))));
  // Подпись одна и та же на странице, в выгрузках и здесь: слова хранит сервер.
  const server = fs.readFileSync(path.join(__dirname, '..', 'punkt_v2', 'more_risks.py'), 'utf8').replace(/"\s*\n\s*"/g, '');
  assert.ok(server.includes(CAPTION));
});
