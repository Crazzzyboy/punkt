'use strict';
const test = require('node:test');
const assert = require('node:assert/strict');
const {PunktDrafts} = require('../app/static/drafts.js');

function deferred() {
  let resolve, reject;
  const promise = new Promise((yes, no) => { resolve=yes; reject=no; });
  return {promise, resolve, reject};
}
const turn = () => new Promise(resolve => setImmediate(resolve));
const edit = (drafts, entry, value) => drafts.set(entry, value, {schedule:false});

test('an edit made while the previous save is in flight becomes the final saved value', async () => {
  const gates = {first:deferred(), latest:deferred()}, writes=[];
  let server='initial';
  const drafts=new PunktDrafts();
  const entry=drafts.ensure('doc-a','notes',server,async value=>{
    writes.push(value);await gates[value].promise;server=value;
  });
  edit(drafts,entry,'first');const saving=drafts.flushEntry(entry);await turn();
  edit(drafts,entry,'latest');
  gates.first.resolve();await turn();
  assert.deepEqual(writes,['first','latest']);
  assert.equal(entry.value,'latest');
  assert.equal(drafts.hasUnsaved('doc-a'),true);
  gates.latest.resolve();await saving;
  assert.equal(server,'latest');assert.equal(entry.value,'latest');
  assert.equal(entry.state,'saved');assert.equal(drafts.hasUnsaved(),false);
});

test('failed in-flight save preserves the newest edit for a successful retry', async () => {
  const failed=deferred(), retry=deferred(), writes=[];
  let server='initial';
  const drafts=new PunktDrafts();
  const entry=drafts.ensure('doc-a','notes',server,async value=>{
    writes.push(value);await (value==='first'?failed.promise:retry.promise);server=value;
  });
  edit(drafts,entry,'first');const saving=drafts.flushEntry(entry);
  const failure=assert.rejects(saving,/offline/);
  await turn();edit(drafts,entry,'latest');failed.reject(new Error('offline'));await failure;
  assert.equal(entry.value,'latest');assert.equal(entry.state,'error');
  assert.equal(drafts.hasUnsaved(),true);assert.equal(server,'initial');
  const retried=drafts.flushEntry(entry);await turn();
  assert.deepEqual(writes,['first','latest']);
  retry.resolve();await retried;
  assert.equal(server,'latest');assert.equal(entry.state,'saved');assert.equal(entry.error,null);
});

test('draft fields are isolated by document and a scoped flush saves only that document', async () => {
  const server={a:'A',b:'B'}, drafts=new PunktDrafts();
  const a=drafts.ensure('a','notes',server.a,async value=>{server.a=value;});
  const b=drafts.ensure('b','notes',server.b,async value=>{server.b=value;});
  edit(drafts,a,'A changed');edit(drafts,b,'B changed');
  await drafts.flush('a');
  assert.deepEqual(server,{a:'A changed',b:'B'});
  assert.equal(drafts.hasUnsaved('a'),false);assert.equal(drafts.hasUnsaved('b'),true);
  assert.equal(drafts.ensure('b','notes','stale response').value,'B changed');
  await drafts.flush('b');assert.deepEqual(server,{a:'A changed',b:'B changed'});
});

test('flush resolves only after every dirty field has finished saving', async () => {
  const notes=deferred(), questions=deferred(), drafts=new PunktDrafts();
  const a=drafts.ensure('doc','notes','',async()=>notes.promise);
  const b=drafts.ensure('doc','questions',[],async()=>questions.promise);
  edit(drafts,a,'Keep this note');edit(drafts,b,['Keep this question']);
  let settled=false;const saving=drafts.flush('doc').then(()=>{settled=true;});
  await turn();notes.resolve();await turn();
  assert.equal(settled,false);assert.equal(drafts.hasUnsaved('doc'),true);
  questions.resolve();await saving;
  assert.equal(settled,true);assert.equal(drafts.hasUnsaved('doc'),false);
});

test('reverting to the old value while a different write is pending is never labelled saved', async () => {
  const changed=deferred(), reverted=deferred(), writes=[], statuses=[];
  let server='original';
  const drafts=new PunktDrafts({onChange:e=>statuses.push(e.state)});
  const entry=drafts.ensure('doc','notes',server,async value=>{
    writes.push(value);await (value==='temporary'?changed.promise:reverted.promise);server=value;
  });
  edit(drafts,entry,'temporary');const saving=drafts.flushEntry(entry);await turn();
  edit(drafts,entry,'original');
  assert.equal(drafts.hasUnsaved('doc'),true);
  assert.notEqual(entry.state,'saved');
  changed.resolve();await turn();
  assert.equal(server,'temporary');assert.equal(entry.value,'original');
  assert.equal(drafts.hasUnsaved('doc'),true);
  assert.deepEqual(writes,['temporary','original']);
  assert.equal(statuses.includes('saved'),false);
  reverted.resolve();await saving;
  assert.equal(server,'original');assert.equal(entry.state,'saved');
  assert.equal(drafts.hasUnsaved('doc'),false);
});

test('a synchronous save error releases the pending promise and remains retryable', async () => {
  let fail=true, server='initial';
  const drafts=new PunktDrafts();
  const entry=drafts.ensure('doc','notes',server,value=>{
    if(fail)throw new Error('validation failed');server=value;
  });
  edit(drafts,entry,'latest');
  await assert.rejects(drafts.flushEntry(entry),/validation failed/);
  assert.equal(entry.pending,null);assert.equal(entry.value,'latest');
  assert.equal(entry.state,'error');assert.equal(drafts.hasUnsaved(),true);
  fail=false;await drafts.flushEntry(entry);
  assert.equal(server,'latest');assert.equal(entry.state,'saved');
  assert.equal(drafts.hasUnsaved(),false);
});

test('multiple simultaneous flush callers do not duplicate writes or miss the next edit', async () => {
  const first=deferred(), latest=deferred(), writes=[];
  const drafts=new PunktDrafts();
  const entry=drafts.ensure('doc','notes','',async value=>{
    writes.push(value);await (value==='first'?first.promise:latest.promise);
  });
  edit(drafts,entry,'first');
  const a=drafts.flushEntry(entry),b=drafts.flushEntry(entry);await turn();
  edit(drafts,entry,'latest');first.resolve();await turn();
  assert.deepEqual(writes,['first','latest']);
  latest.resolve();await Promise.all([a,b]);
  assert.deepEqual(writes,['first','latest']);assert.equal(drafts.hasUnsaved(),false);
});

test('editing a structured chat draft cannot mutate a snapshot already being saved', async () => {
  const gate=deferred(), snapshots=[];
  const drafts=new PunktDrafts();
  const entry=drafts.ensure('doc','chat',{question:'',selection:null},async value=>{
    snapshots.push(value);if(snapshots.length===1)await gate.promise;
  });
  const first={question:'About this clause',selection:{source_ids:['s1'],text:'quoted phrase'}};
  edit(drafts,entry,first);const saving=drafts.flushEntry(entry);await turn();
  first.question='outside mutation';first.selection.source_ids.push('foreign');
  edit(drafts,entry,{...entry.value,question:'Clarification'});
  assert.equal(snapshots[0].question,'About this clause');
  assert.deepEqual(snapshots[0].selection.source_ids,['s1']);
  gate.resolve();await saving;
  assert.equal(snapshots[1].question,'Clarification');
  assert.deepEqual(snapshots[1].selection.source_ids,['s1']);
  assert.equal(drafts.hasUnsaved(),false);
});

test('flush drains edits to a previously saved field while another field is still pending', async () => {
  const questionsGate=deferred(), latestGate=deferred(), writes=[];
  const drafts=new PunktDrafts();
  const notes=drafts.ensure('doc','notes','',async value=>{writes.push(value);if(value==='latest')await latestGate.promise;});
  const questions=drafts.ensure('doc','questions','',async()=>questionsGate.promise);
  edit(drafts,notes,'first');edit(drafts,questions,'question');
  let resolved=false;const flushing=drafts.flush('doc').then(()=>{resolved=true;});
  await turn();edit(drafts,notes,'latest');questionsGate.resolve();await turn();
  assert.equal(resolved,false);assert.deepEqual(writes,['first','latest']);
  latestGate.resolve();await flushing;assert.equal(drafts.hasPendingSaves('doc'),false);
});

test('flush includes a new autosaved field but ignores explicitly unsaved prepared questions', async () => {
  const gate=deferred(),saved=[];const drafts=new PunktDrafts();
  const first=drafts.ensure('doc','notes','',async()=>gate.promise);
  edit(drafts,first,'note');const flushing=drafts.flush('doc');await turn();
  const later=drafts.ensure('doc','chat','',async value=>saved.push(value));edit(drafts,later,'question');
  const prepared=drafts.ensure('doc','question-help:risk','');edit(drafts,prepared,'manual question');
  gate.resolve();await flushing;assert.deepEqual(saved,['question']);
  assert.equal(drafts.hasPendingSaves('doc'),false);assert.equal(drafts.hasUnsaved('doc'),true);
});

test('fresh server values reconcile clean drafts and tokens while dirty and pending text is preserved', async () => {
  const gate=deferred(),drafts=new PunktDrafts();
  const entry=drafts.ensure('doc','notes','old',async()=>gate.promise);entry.editToken='old-token';
  assert.equal(drafts.reconcile('doc','notes','server','server-token'),true);
  assert.equal(entry.value,'server');assert.equal(entry.editToken,'server-token');
  edit(drafts,entry,'local');assert.equal(drafts.reconcile('doc','notes','remote','remote-token'),false);
  assert.equal(entry.value,'local');assert.equal(entry.editToken,'server-token');
  const saving=drafts.flushEntry(entry);await turn();
  assert.equal(drafts.reconcile('doc','notes','another','another-token'),false);
  gate.resolve();await saving;assert.equal(entry.value,'local');
});

test('explicit conflict resolution can adopt the saved version without an outgoing overwrite', () => {
  const drafts=new PunktDrafts(),entry=drafts.ensure('doc','notes','old',async()=>{throw new Error('must not write');});
  edit(drafts,entry,'local');entry.error=Object.assign(new Error('conflict'),{code:'edit_conflict'});entry.state='error';
  drafts.acceptServer(entry,'remote','remote-token');
  assert.equal(entry.value,'remote');assert.equal(entry.editToken,'remote-token');
  assert.equal(entry.dirty,false);assert.equal(entry.state,'saved');assert.equal(entry.error,null);
});
test('editing back to an old baseline does not hide an unresolved remote conflict',async()=>{
  const drafts=new PunktDrafts();
  const conflict=Object.assign(new Error('changed elsewhere'),{code:'edit_conflict'});
  const entry=drafts.ensure('A','notes','old',async()=>{throw conflict;});
  drafts.set(entry,'local',{schedule:false});
  await assert.rejects(drafts.flushEntry(entry),/changed elsewhere/);
  drafts.set(entry,'old');
  assert.equal(entry.dirty,true);assert.equal(entry.state,'error');
  assert.equal(entry.error,conflict);assert.equal(entry.timer,null);
});

for(const outcome of ['resolve','reject'])test(`discarded document ignores stale save ${outcome}, retry and conflict acceptance`,async()=>{
 const gate=deferred(),writes=[],changes=[],drafts=new PunktDrafts({onChange:e=>changes.push(e.key+':'+e.state)});
 const entry=drafts.ensure('deleted','notes','',async value=>{writes.push(value);return gate.promise}),other=drafts.ensure('neighbor','notes','');
 edit(drafts,entry,'First');const saving=drafts.flushEntry(entry);await turn();edit(drafts,entry,'Later');edit(drafts,other,'Neighbor');drafts.discard('deleted');const before=changes.length;
 if(outcome==='resolve')gate.resolve();else gate.reject(Error('Document gone'));await saving;
 edit(drafts,entry,'Late write');await drafts.flushEntry(entry);drafts.acceptServer(entry,'Late server','token');
 assert.deepEqual(writes,['First']);assert.equal(drafts.entries.has(entry.key),false);assert.equal(changes.length,before);assert.equal(drafts.hasUnsaved('deleted'),false);assert.equal(drafts.hasUnsaved('neighbor'),true);
});

for(const field of ['notes','chat'])test(`discarded document refuses recreated ${field} from stale server data`,()=>{
 const drafts=new PunktDrafts();drafts.ensure('deleted',field,'Private');drafts.discard('deleted');assert.throws(()=>drafts.ensure('deleted',field,'Private stale response'),/удалён/);assert.equal(drafts.entries.size,0);assert.equal(drafts.ensure('neighbor',field,'Neighbor').value,'Neighbor');
});
