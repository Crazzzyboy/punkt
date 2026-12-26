'use strict';
// Страница демо на сервере: что она говорит о договорах и модели. Запуск: npm run test:ux.
const test = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const vm = require('node:vm');

const read = name => fs.readFileSync(path.join(__dirname, '..', 'punkt_v2', 'static', name), 'utf8');
const context = { document: { addEventListener() {} }, window: {}, location: { hash: '' } };
vm.createContext(context);
vm.runInContext(read('simple.js'), context);
const state = vm.runInContext('state', context);

const demo = { place: 'none', model: 'qwen3.5-9b', model_available: false, demo: { converts: false },
               cloud: { service: 'aitunnel', exhausted: false, spent_rub: 0, limit_rub: 20, any_document: true, block: null } };
const inCloud = { ...demo, place: 'cloud', model_available: true };
const onServer = { ...demo, place: 'local', model_available: true };

test('the demo line says who sees contracts and what reads them', () => {
  const start = 'Учебное демо. Договоры видят все, у кого есть пароль, ';
  assert.equal(context.demoNote(onServer), start + 'их обрабатывает модель на сервере. Загруженное стирается каждую ночь.');
  assert.equal(context.demoNote(inCloud), start + 'их обрабатывает модель в облаке AITunnel. Загруженное стирается каждую ночь.');
  assert.equal(context.demoNote(demo), start + 'их обрабатывает сервер без модели. Загруженное стирается каждую ночь.');
  assert.match(context.demoNote({ ...inCloud, cloud: { ...demo.cloud, exhausted: true, spent_rub: 20 } }), /Бюджет модели исчерпан/);
  assert.match(context.demoNote({ ...inCloud, cloud: { ...demo.cloud, exhausted: true, spent_rub: 19.8 } }), /только на короткие вопросы/);
  assert.match(context.demoNote({ ...onServer, model_available: false }), /Модель сейчас не отвечает/);
});

test('the demo page replaces the switch and never promises that a contract stays on the computer', () => {
  const nodes = {}, node = id => nodes[id] ??= { id, hidden: true, textContent: '' };
  context.document.getElementById = node;
  for (const health of [demo, inCloud, onServer]) {
    state.health = health;
    context.renderMode();
    assert.deepEqual(Object.keys(nodes).sort(), ['demo-note', 'formats']);  // переключатель не трогает
    assert.equal(nodes['demo-note'].hidden, false);
    const doc = { files: [{ name: 'a.pdf', pages: 1 }], findings: [], fields: [], analysis: {
      fields_model: { state: 'done', model: 'm', provider: 'model_server' } } };
    const shown = [nodes['demo-note'].textContent, nodes.formats.textContent, context.errorText(null, 0),
                   ...context.aboutRows(doc, health).flat()].join(' ');
    assert.doesNotMatch(shown, /компьютер|окно запуска|8 ГБ|undefined/);
    assert.match(shown, /модель на сервере \(m\)/);
  }
  assert.doesNotMatch(nodes.formats.textContent, /Word/);
  assert.match(context.checkFiles([{ name: 'Договор.DOC', size: 1 }]), /демо не читает.*DOCX или PDF/);
  assert.equal(context.checkFiles([{ name: 'Договор.docx', size: 1 }]), '');
  state.health = { ...demo, demo: { converts: true } };
  assert.equal(context.checkFiles([{ name: 'Договор.doc', size: 1 }]), '');
  state.health = null;
});

test('the switch is hidden by the page itself, before the server answers', () => {
  assert.match(read('simple.css'), /\.demo \.mode \{ display: none; \}/);
  assert.match(read('index.html'), /<body>/);  // «демо» в страницу вписывает сервер (api.py: index)
  assert.match(read('index.html'), /id="demo-note" role="status" hidden/);
});
