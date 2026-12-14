'use strict';
// Проверка чистых функций простого интерфейса punkt_v2/static/simple.js (без браузера).
const test = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const vm = require('node:vm');

const source = fs.readFileSync(path.join(__dirname, '..', 'punkt_v2', 'static', 'simple.js'), 'utf8');
const context = { document: { addEventListener() {} }, window: {}, location: { hash: '' } };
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

test('termView labels model statuses for people and marks who found the term', () => {
  const spans = new Map([['g', { id: 'g', clause: '3.1', page: 1, text: 'Оклад в размере ______ рублей.' }]]);
  const brief = { key: 'salary', value: 'В шаблоне не заполнено', excerpt: 'В шаблоне не заполнено', status: 'unclear',
                  detail: 'Нужно уточнить', source_ids: ['g'] };
  const blank = context.termView(brief, { fill: 'blank', found_by: 'model', note: 'Уточните оклад.' }, spans);
  assert.equal(blank.status, 'В шаблоне не заполнено');
  assert.equal(blank.text, 'Оклад в размере ______ рублей.');  // сам пункт с пропуском
  assert.equal(blank.by, 'нашла модель');
  assert.equal(blank.note, 'Уточните оклад.');
  const found = context.termView({ ...brief, value: '80 000 ₽', excerpt: '80 000 рублей', status: 'found' },
    { fill: 'present', found_by: 'model', note: '' }, spans);
  assert.deepEqual([found.status, found.text, found.by], ['Найдено', '80 000 рублей', 'нашла модель']);
  const absent = context.termView({ ...brief, source_ids: [] }, { fill: 'absent', found_by: 'model', note: '' }, spans);
  assert.equal(absent.status, 'В договоре нет');
  assert.equal(absent.quiet, true);
  assert.equal(absent.by, 'проверила модель');
  const unclear = context.termView({ ...brief, excerpt: '5.1 ответственность', status: 'found' },
    { fill: 'unclear', found_by: 'rules' }, spans);
  assert.deepEqual([unclear.status, unclear.by], ['Неясно', 'нашли правила']);
  assert.match(unclear.note, /Модель не подтвердила/);
  assert.equal(context.termView(brief, { fill: 'conflict', found_by: 'model' }, spans).status, 'Есть противоречие');
  // Без модели: как раньше, ни кодов, ни пометки.
  const rules = context.termView(brief, { key: 'salary', status: 'unclear' }, spans);
  assert.deepEqual([rules.status, rules.by], ['Нужно уточнить', '']);
  assert.equal(context.termView({ ...brief, status: 'found', detail: 'Короткая выдержка' }, undefined, spans).status, '');
  // Ни одна подпись не код статуса.
  for (const view of [blank, found, absent, unclear, rules]) assert.doesNotMatch(view.status, /^[a-z_]+$/);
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

test('findingView shows model findings with question, legal basis and who found them', () => {
  const model = context.findingView({ found_by: 'model', severity: 'high', explanation: 'Штраф за опоздание.',
    action: 'Можно ли убрать штраф?', legal_basis: 'За дисциплинарный проступок... (ст. 192 ТК РФ).' });
  assert.deepEqual([model.status, model.why, model.question, model.by],
    ['Важно', 'Штраф за опоздание.', 'Можно ли убрать штраф?', 'нашла модель']);
  assert.match(model.basis, /ст\. 192 ТК РФ/);
  const rules = context.findingView({ found_by: 'rules', explanation: 'Премия зависит от условий.', action: 'x' });
  assert.deepEqual([rules.status, rules.question, rules.basis, rules.by], ['', '', '', 'нашли правила']);
  // Без модели замечание правил выглядит как раньше: без пометки.
  assert.equal(context.findingView({ explanation: 'x' }).by, '');
});

test('risksNote tells what the risk step did', () => {
  assert.equal(context.risksNote({}), '');
  assert.match(context.risksNote({ risks_model: { state: 'pending' } }), /проверяет риски/);
  assert.match(context.risksNote({ risks_model: { state: 'skipped', reason: 'cloud_not_allowed' } }), /облачную/);
  assert.equal(context.risksNote({ risks_model: { state: 'skipped', reason: 'profile_not_supported' } }), '');
  assert.match(context.risksNote({ risks_model: { state: 'failed' } }), /не смогла/);
  assert.match(context.risksNote({ risks_model: { state: 'done', reason: 'timeout', risk_count: 1 } }), /не успела/);
  assert.equal(context.risksNote({ risks_model: { state: 'done', topics: 11, risk_count: 0 } }),
    'Модель проверила 11 тем рисков и не нашла замечаний.');
  assert.equal(context.risksNote({ risks_model: { state: 'done', topics: 11, risk_count: 2 } }), '');
  assert.equal(context.fieldsPending({ analysis: { risks_model: { state: 'pending' } } }), true);
});

test('sides follow the contract type, default side is the first one', () => {
  const names = profile => context.sidesFor(profile).map(([value]) => value).join(',');
  assert.equal(names('employment'), 'employee,employer,neutral');
  assert.equal(names('services'), 'client,provider,neutral');
  assert.equal(names('other'), 'neutral');
  // Сторона из другого типа (выбрана в /classic) остаётся видна, чтобы было понятно, что выбрано.
  assert.equal(context.sidesFor('employment', 'buyer').map(([value]) => value).join(','), 'buyer,employee,employer,neutral');
  assert.equal(context.defaultParty('employment'), 'employee');
  assert.equal(context.defaultParty('services'), 'client');
  assert.equal(context.defaultParty('other'), 'neutral');
  assert.equal(context.defaultParty('auto'), 'neutral');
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
  assert.equal(decisions.length, 3);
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
  assert.match(context.failText({ code: 'edit_conflict', message: 'x' }), /в другом окне/);
  assert.equal(context.failText({ code: 'csrf', message: 'Сессия устарела.' }), 'Сессия устарела.');
});

test('route closes the place window and clears the old announcement when the document changes', () => {
  const viewer = { open: true, close() { this.open = false; } }, live = { textContent: 'Ответ готов.' };
  const opened = [];
  const saved = { getElementById: context.document.getElementById, openDocument: context.openDocument, showHome: context.showHome };
  context.document.getElementById = id => ({ viewer, 'answer-live': live })[id];
  context.openDocument = id => opened.push(id);
  context.showHome = () => opened.push('home');
  try {
    context.location.hash = `#d=${'a'.repeat(32)}`;
    context.route();
    assert.equal(viewer.open, false);
    assert.equal(live.textContent, '');
    assert.deepEqual(opened, ['a'.repeat(32)]);
  } finally {
    Object.assign(context.document, { getElementById: saved.getElementById });
    Object.assign(context, { openDocument: saved.openDocument, showHome: saved.showHome });
    context.location.hash = '';
  }
});
