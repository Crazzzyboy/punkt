'use strict';
const test=require('node:test');
const assert=require('node:assert/strict');
const fs=require('node:fs');
const path=require('node:path');
const vm=require('node:vm');

function actualUploadNoteHarness(){
  const h=viewerHarness([]);collectUploads(h);
  const actualCapture=fs.readFileSync(path.join(root,'app/static/ux.js'),'utf8').split('\n').find(line=>line.startsWith('function captureDrafts('));
  h.c.makeUploadNode=(tag,attrs={},children)=>{const element=h.element(tag,attrs,children);if(attrs.id)h.elements.set(attrs.id,element);return element;};
  h.c.requestAnimationFrame=()=>{};h.c.CSS={escape:value=>value};
  h.run(actualCapture+";node=(tag,attrs={},...children)=>makeUploadNode(tag,attrs,children);renderDocument=originalRenderDocument;renderInspector=originalRenderInspector");
  return h;
}

for(const save of ['success','failure'])test(`lost upload ACK retry adopts expectations before real current-S DOM capture with notes save ${save}`,async()=>{
  const h=actualUploadNoteHarness(),posts=[],patches=[];h.c.fixtures=[new File(['Contract A'],'A.txt')];let committed=false;h.setApi(async(url,options={})=>{
    if(options.method==='POST'){posts.push(options.body);if(!committed){committed=true;throw Error('ACK lost after S committed');}return doc('S');}
    if(options.method==='PATCH'){patches.push({url,body:options.body});if(save==='failure')throw Error('Notes unavailable');return {...doc('S',options.body.notes),edit_tokens:{...doc('S').edit_tokens,notes:'n1'}};}
    if(url==='/api/documents/S')return doc('S');return {documents:[doc('S')]};
  });
  h.run('uploadQuickFiles(fixtures)');descendants(h.run('uploadWindow.body'),n=>n.id==='upload-expectations')[0].value='Preserve original expectations';await h.run('uploadWindow.actions.at(-1).onclick()');h.run('closeModal()');await h.run('selectDocument("S")');h.run('setTab("notes")');assert.equal(h.elements.get('document-notes').value,'');assert.equal(h.run("textDraft('notes').revision"),0);
  h.run('quickUpload()');await h.run('uploadWindow.actions.at(-1).onclick()');assert.equal(posts.length,2);assert.equal(posts[0].get('operation_id'),posts[1].get('operation_id'));assert.equal(patches.length,1);assert.equal(patches[0].body.notes,'Preserve original expectations');assert.equal(h.run("textDraft('notes').value"),'Preserve original expectations');assert.equal(h.elements.get('document-notes').value,'Preserve original expectations');assert.equal(h.run('hasUnsentUploadExpectations()'),false);assert.equal(h.run("textDraft('notes').dirty"),save==='failure');let warned=false;h.c.unload={preventDefault(){warned=true}};h.run('protectDraftUnload(unload)');assert.equal(warned,save==='failure');assert.equal(h.run("textDraft('notes').value"),'Preserve original expectations');h.run("drafts.discard('S')");
});

test('post-adoption presentation failure keeps a recoverable expectation copy after actual stale DOM capture',async()=>{
  const h=actualUploadNoteHarness();h.c.fixtures=[new File(['Contract A'],'A.txt')];let committed=false;h.setApi(async(url,options={})=>{if(options.method==='POST'){if(!committed){committed=true;throw Error('ACK lost');}return doc('S');}if(url==='/api/documents/S')return doc('S');return {documents:[doc('S')]};});h.run('uploadQuickFiles(fixtures)');descendants(h.run('uploadWindow.body'),n=>n.id==='upload-expectations')[0].value='Recover this authored text';await h.run('uploadWindow.actions.at(-1).onclick()');h.run('closeModal()');await h.run('selectDocument("S")');h.run('setTab("notes");quickUpload();renderDocument=()=>{throw Error("presentation failed before note DOM replacement")}');await h.run('uploadWindow.actions.at(-1).onclick()');h.run('captureDrafts()');assert.equal(h.run('hasUnsentUploadExpectations()'),true);let warned=false;h.c.unload={preventDefault(){warned=true}};h.run('protectDraftUnload(unload)');assert.equal(warned,true);h.run('closeModal();quickUpload()');assert.equal(descendants(h.run('uploadWindow.body'),n=>n.id==='upload-expectations')[0].value,'Recover this authored text');h.run("drafts.discard('S')");
});

for(const newer of ['New authored S notes',''])test(`lost ACK retry with real note input preserves a newer authored value ${JSON.stringify(newer)}`,async()=>{
  const h=actualUploadNoteHarness(),patches=[];h.c.fixtures=[new File(['Contract A'],'A.txt')];let committed=false;h.setApi(async(url,options={})=>{if(options.method==='POST'){if(!committed){committed=true;throw Error('ACK lost');}return doc('S');}if(options.method==='PATCH'){patches.push(options.body);return doc('S',options.body.notes);}if(url==='/api/documents/S')return doc('S');return {documents:[doc('S')]};});h.run('uploadQuickFiles(fixtures)');descendants(h.run('uploadWindow.body'),n=>n.id==='upload-expectations')[0].value='Older upload expectations';await h.run('uploadWindow.actions.at(-1).onclick()');h.run('closeModal()');await h.run('selectDocument("S")');h.run('setTab("notes")');const input=h.elements.get('document-notes');if(!newer){input.value='An intentional edit';input.oninput({target:input});}input.value=newer;input.oninput({target:input});h.run('quickUpload()');await h.run('uploadWindow.actions.at(-1).onclick()');assert.equal(h.run("textDraft('notes').value"),newer);assert.equal(h.elements.get('document-notes').value,newer);assert.equal(patches.length,0);assert.equal(h.run('hasUnsentUploadExpectations()'),true);let warned=false;h.c.unload={preventDefault(){warned=true}};h.run('protectDraftUnload(unload)');assert.equal(warned,true);assert.equal(h.run("textDraft('notes').value"),newer);h.run("drafts.discard('S')");
});

test('lost ACK expectation retry captures a newer visible note before deciding whether adoption is safe',async()=>{
  const h=actualUploadNoteHarness(),patches=[];h.c.fixtures=[new File(['Contract A'],'A.txt')];let committed=false;h.setApi(async(url,options={})=>{if(options.method==='POST'){if(!committed){committed=true;throw Error('ACK lost');}return doc('S');}if(options.method==='PATCH'){patches.push(options.body);return doc('S',options.body.notes);}if(url==='/api/documents/S')return doc('S');return {documents:[doc('S')]};});h.run('uploadQuickFiles(fixtures)');descendants(h.run('uploadWindow.body'),n=>n.id==='upload-expectations')[0].value='Older expectations';await h.run('uploadWindow.actions.at(-1).onclick()');h.run('closeModal()');await h.run('selectDocument("S")');h.run('setTab("notes")');h.elements.get('document-notes').value='Visible newer note awaiting capture';h.run('quickUpload()');await h.run('uploadWindow.actions.at(-1).onclick()');assert.equal(h.run("textDraft('notes').value"),'Visible newer note awaiting capture');assert.equal(h.elements.get('document-notes').value,'Visible newer note awaiting capture');assert.equal(patches.length,0);assert.equal(h.run('hasUnsentUploadExpectations()'),true);h.run("drafts.discard('S')");
});

for(const code of ['invalid_pdf','invalid_docx','invalid_or_encrypted_pdf','invalid_text','pixel_limit','text_limit','encrypted_pdf','too_many_pages','file_too_large','unsupported_format','invalid_image_format','unsafe_archive','file_missing','no_text','empty_text'])test(`failed ${code} recovery collects a complete new version of the same contract`,async()=>{
  const h=harness(),requests=[];collectUploads(h);const original={...doc('A','Original notes'),status:'error',error_code:code,files:[{id:'old',name:'original.txt'},{id:'broken',name:'broken.pdf'}]};h.setDoc(original);h.elements.set('progress-region',h.element('div',{id:'progress-region'}));
  h.run('renderProgress()');const recovery=descendants(h.elements.get('progress-region'),n=>n.tagName==='BUTTON'&&/исправленный комплект/.test(uploadText(n)))[0];assert.ok(recovery);
  recovery.onclick();assert.match(h.run('uploadWindow.title'),/Новая версия/);assert.match(uploadText(h.run('uploadWindow.body')),/полный новый комплект/);assert.equal(descendants(h.run('uploadWindow.body'),n=>n.class==='upload-file').length,0);
  const input=descendants(h.run('uploadWindow.body'),n=>n.type==='file')[0];input.onchange({target:{files:[new File(['Complete corrected contract'],'corrected.txt')]}});
  h.setApi(async(url,options={})=>{if(options.method==='POST'){requests.push(options.body);return {...doc('A-v2'),version:2,parent_id:'A'};}return {documents:[original,doc('A-v2')]};});
  await h.run('uploadWindow.actions.at(-1).onclick()');assert.equal(requests.length,1);assert.equal(requests[0].get('parent_id'),'A');assert.equal(requests[0].get('document_id'),null);assert.deepEqual(requests[0].getAll('files').map(f=>f.name),['corrected.txt']);assert.equal(original.notes,'Original notes');assert.deepEqual(original.files.map(f=>f.name),['original.txt','broken.pdf']);
});

for(const code of ['parse_timeout','parser_failed','ocr_timeout','ocr_failed','font_missing'])test(`technical ${code} recovery retains analysis retry without creating a new contract version`,async()=>{
  const h=harness(),requests=[];collectUploads(h);h.setDoc({...doc('A','Preserve notes'),status:'error',error_code:code});h.elements.set('progress-region',h.element('div',{id:'progress-region'}));h.run('renderProgress()');const buttons=descendants(h.elements.get('progress-region'),n=>n.tagName==='BUTTON');assert.equal(buttons.some(n=>/исправленный комплект/.test(uploadText(n))),false);const retry=buttons.find(n=>uploadText(n).trim()==='Повторить анализ');assert.ok(retry);h.setApi(async(url,options={})=>{requests.push({url,method:options.method});return {...doc('A','Preserve notes'),status:'queued'};});await retry.onclick();assert.deepEqual(requests,[{url:'/api/documents/A/analyse',method:'POST'}]);assert.equal(h.elements.get('modal').open,false);assert.equal(h.run('state.current.id'),'A');assert.equal(h.run('state.current.notes'),'Preserve notes');
});

test('OCR-unavailable recovery still opens OCR help and does not offer a replacement version',()=>{
  const h=harness(),topics=[];collectUploads(h);h.setDoc({...doc('A'),status:'error',error_code:'ocr_unavailable'});h.elements.set('progress-region',h.element('div',{id:'progress-region'}));h.c.ocrHelpTopics=topics;h.run('openHelp=topic=>ocrHelpTopics.push(topic);renderProgress()');const buttons=descendants(h.elements.get('progress-region'),n=>n.tagName==='BUTTON');assert.equal(buttons.some(n=>/исправленный комплект/.test(uploadText(n))),false);const enable=buttons.find(n=>uploadText(n).trim()==='Включить распознавание');assert.ok(enable);enable.onclick();assert.deepEqual(topics,['ocr']);assert.ok(buttons.some(n=>uploadText(n).trim()==='Повторить анализ'));
});

test('composite PDF parsing failure preserves its uncertain cause instead of asserting encryption',()=>{
  const h=harness();h.setDoc({...doc('A'),status:'error',error_code:'invalid_or_encrypted_pdf',stage:'PDF повреждён или защищён паролем. Загрузите доступную копию'});h.elements.set('progress-region',h.element('div',{id:'progress-region'}));h.run('renderProgress()');const content=descendants(h.elements.get('progress-region'),n=>n.class==='progress-content')[0];assert.equal(descendants(content,n=>n.tagName==='STRONG')[0].textContent,'Не удалось завершить разбор');assert.match(uploadText(content),/повреждён или защищён паролем/);assert.ok(descendants(h.elements.get('progress-region'),n=>n.tagName==='BUTTON'&&/исправленный комплект/.test(uploadText(n))).length);
});

for(const reopen of ['openUpload()','quickUpload()'])test(`unfinished NEW collector resumes text files and settings after close via ${reopen}`,()=>{
  const h=harness();collectUploads(h);let picker=0;const quick=h.element('input');quick.click=()=>picker++;h.elements.set('quick-upload-input',quick);h.c.fixtures=[new File(['Contract A'],'A.txt')];h.run('uploadQuickFiles(fixtures)');const body=h.run('uploadWindow.body');
  const notes=descendants(body,n=>n.id==='upload-expectations')[0],profile=descendants(body,n=>n.id==='upload-profile')[0],party=descendants(body,n=>n.id==='upload-party')[0];notes.value='Important expectations for A';profile.value='employment';profile.onchange();party.value='employee';party.onchange();h.run('closeModal()');h.run(reopen);
  assert.equal(h.elements.get('modal').open,true);assert.equal(h.run('uploadWindow.body'),body);assert.equal(notes.value,'Important expectations for A');assert.equal(profile.value,'employment');assert.equal(party.value,'employee');assert.equal(descendants(body,n=>n.class==='upload-file').length,1);assert.equal(picker,0);
});

test('closed NEW upload expectations participate in unload protection without becoming document notes',()=>{
  const h=harness();collectUploads(h);h.run('openUpload()');const notes=descendants(h.run('uploadWindow.body'),n=>n.id==='upload-expectations')[0];notes.value='Unsaved expectations';h.run('closeModal()');let warned=false;h.c.unload={preventDefault(){warned=true}};h.run('protectDraftUnload(unload)');assert.equal(warned,true);assert.equal(h.c.unload.returnValue,'');assert.equal(h.run('drafts.entries.size'),0);
});

for(const outcome of ['resume','discard','close'])test(`different incoming files require explicit ${outcome} of prior upload expectations`,()=>{
  const h=harness();collectUploads(h);h.c.first=[new File(['A'],'A.txt')];h.c.second=[new File(['B'],'B.txt')];h.run('uploadQuickFiles(first)');const original=h.run('uploadWindow.body'),notes=descendants(original,n=>n.id==='upload-expectations')[0];notes.value='Expectations for A';h.run('closeModal();uploadQuickFiles(second)');
  assert.match(h.run('uploadWindow.title'),/Какой комплект/);assert.equal(descendants(h.run('uploadWindow.body'),n=>n.id==='upload-expectations').length,0);assert.equal(notes.value,'Expectations for A');
  if(outcome==='resume')h.run('uploadWindow.actions[0].onclick()');else if(outcome==='discard')h.run('uploadWindow.actions[1].onclick()');else h.run('closeModal();quickUpload()');
  const body=h.run('uploadWindow.body'),current=descendants(body,n=>n.id==='upload-expectations')[0];assert.ok(current);assert.equal(current.value,outcome==='discard'?'':'Expectations for A');assert.equal(body===original,outcome!=='discard');assert.deepEqual(descendants(body,n=>n.class==='upload-file').map(uploadText).map(text=>text.includes('A.txt')?'A':'B'),[outcome==='discard'?'B':'A']);
});

for(const question of ['', '   '])test(`empty upload expectations do not add a confirmation or unload warning ${JSON.stringify(question)}`,()=>{
  const h=harness();collectUploads(h);h.c.first=[new File(['A'],'A.txt')];h.c.second=[new File(['B'],'B.txt')];h.run('uploadQuickFiles(first)');descendants(h.run('uploadWindow.body'),n=>n.id==='upload-expectations')[0].value=question;h.run('closeModal();uploadQuickFiles(second)');assert.match(h.run('uploadWindow.title'),/Файлы одного договора/);let warned=false;h.c.unload={preventDefault(){warned=true}};h.run('protectDraftUnload(unload)');assert.equal(warned,false);assert.equal(descendants(h.run('uploadWindow.body'),n=>n.id==='upload-expectations')[0].value,'');
});

test('failed NEW upload retry after reopening retains operation identity and transfers expectations once',async()=>{
  const h=harness(),posts=[],patches=[];collectUploads(h);h.c.fixtures=[new File(['A'],'A.txt')];let offline=true;h.setApi(async(url,options={})=>{if(options.method==='POST'){posts.push(options.body);if(offline)throw Error('offline');return doc('S');}if(options.method==='PATCH'){patches.push(options.body);return {...doc('S',options.body.notes),edit_tokens:{...doc('S').edit_tokens,notes:'n1'}};}return {documents:[doc('S')]};});
  h.run('uploadQuickFiles(fixtures)');const notes=descendants(h.run('uploadWindow.body'),n=>n.id==='upload-expectations')[0];notes.value='Keep expectations';await h.run('uploadWindow.actions.at(-1).onclick()');h.run('closeModal();quickUpload()');offline=false;await h.run('uploadWindow.actions.at(-1).onclick()');assert.equal(posts.length,2);assert.equal(posts[0].get('operation_id'),posts[1].get('operation_id'));assert.equal(posts[0].getAll('files')[0],posts[1].getAll('files')[0]);assert.equal(patches.length,1);assert.equal(patches[0].notes,'Keep expectations');assert.equal(h.run('hasUnsentUploadExpectations()'),false);let warned=false;h.c.unload={preventDefault(){warned=true}};h.run('protectDraftUnload(unload)');assert.equal(warned,false);
});

test('notes-save failure retires upload expectations only after the created document draft owns them',async()=>{
  const h=harness();collectUploads(h);h.run('setTab=tab=>{state.tab=tab}');h.c.fixtures=[new File(['A'],'A.txt')];h.setApi(async(url,options={})=>{if(options.method==='POST')return doc('S');if(options.method==='PATCH')throw Error('notes offline');return {documents:[doc('S')]};});h.run('uploadQuickFiles(fixtures)');descendants(h.run('uploadWindow.body'),n=>n.id==='upload-expectations')[0].value='Retained in document draft';await h.run('uploadWindow.actions.at(-1).onclick()');assert.equal(h.run('hasUnsentUploadExpectations()'),false);assert.equal(h.run("drafts.entries.get('S:notes').value"),'Retained in document draft');assert.equal(h.run("drafts.entries.get('S:notes').dirty"),true);let warned=false;h.c.unload={preventDefault(){warned=true}};h.run('protectDraftUnload(unload)');assert.equal(warned,true);
});

test('confirmed upload with failed expectation handoff retries the handoff without another file POST',async()=>{
  const h=harness(),posts=[];collectUploads(h);h.c.fixtures=[new File(['A'],'A.txt')];h.run('globalThis.acceptUploadNormally=acceptCreatedDocument;globalThis.failUploadHandoff=true;acceptCreatedDocument=(...args)=>{if(failUploadHandoff)throw Error("handoff unavailable");return acceptUploadNormally(...args)}');h.setApi(async(url,options={})=>{if(options.method==='POST'){posts.push(options.body);return doc('S');}if(options.method==='PATCH')return {...doc('S',options.body.notes),edit_tokens:{...doc('S').edit_tokens,notes:'n1'}};return {documents:[doc('S')]};});h.run('uploadQuickFiles(fixtures)');descendants(h.run('uploadWindow.body'),n=>n.id==='upload-expectations')[0].value='Not transferred yet';await h.run('uploadWindow.actions.at(-1).onclick()');assert.equal(posts.length,1);assert.equal(h.run('hasUnsentUploadExpectations()'),true);h.run('closeModal();quickUpload()');assert.equal(h.run('uploadWindow.actions.at(-1).disabled'),false);h.run('failUploadHandoff=false');await h.run('uploadWindow.actions.at(-1).onclick()');assert.equal(posts.length,1);assert.equal(h.run('hasUnsentUploadExpectations()'),false);assert.equal(h.run("drafts.entries.get('S:notes').value"),'Not transferred yet');
});

test('a stale upload discard control cannot replace an unrelated newer modal',()=>{
  const h=harness();collectUploads(h);h.run('openUpload()');const body=h.run('uploadWindow.body');descendants(body,n=>n.id==='upload-expectations')[0].value='Keep A expectations';const stale=h.run('uploadWindow.actions[1]');h.run("globalThis.newerDialog=fakeNode('div');modal('Настройки','Dirty unrelated settings',newerDialog,[])");stale.onclick();assert.equal(h.run('uploadWindow.body'),h.run('newerDialog'));assert.equal(h.run('uploadWindow.title'),'Настройки');h.run('closeModal();quickUpload()');assert.equal(h.run('uploadWindow.body'),body);
});

test('a stale incoming-file decision cannot replace an unrelated newer modal',()=>{
  const h=harness();collectUploads(h);h.c.first=[new File(['A'],'A.txt')];h.c.second=[new File(['B'],'B.txt')];h.run('uploadQuickFiles(first)');const body=h.run('uploadWindow.body');descendants(body,n=>n.id==='upload-expectations')[0].value='Keep A expectations';h.run('uploadQuickFiles(second)');const stale=h.run('uploadWindow.actions[1]');h.run("globalThis.newerDialog=fakeNode('div');modal('Настройки','Dirty unrelated settings',newerDialog,[])");stale.onclick();assert.equal(h.run('uploadWindow.body'),h.run('newerDialog'));h.run('closeModal();quickUpload()');assert.equal(h.run('uploadWindow.body'),body);
});

for(const outcome of ['cancel','discard'])test(`explicit upload discard ${outcome} preserves neighboring drafts and unload ownership`,()=>{
  const h=harness();collectUploads(h);h.setDoc(doc('B'));h.run("globalThis.neighbor=textDraft('notes');drafts.set(neighbor,'B note',{schedule:false});openUpload()");const body=h.run('uploadWindow.body');descendants(body,n=>n.id==='upload-expectations')[0].value='A expectations';h.run('uploadWindow.actions[1].onclick()');assert.match(h.run('uploadWindow.title'),/Сбросить/);h.run(`uploadWindow.actions[${outcome==='cancel'?0:1}].onclick()`);assert.equal(h.run('hasUnsentUploadExpectations()'),outcome==='cancel');assert.equal(h.run('neighbor.value'),'B note');assert.equal(h.run('neighbor.dirty'),true);assert.equal(h.run('uploadWindow.body')===body,outcome==='cancel');h.run("drafts.discard('B')");let warned=false;h.c.unload={preventDefault(){warned=true}};h.run('protectDraftUnload(unload)');assert.equal(warned,outcome==='cancel');
});

test('version submission does not clear an unrelated unfinished NEW collector',async()=>{
  const h=harness();collectUploads(h);h.c.first=[new File(['New contract'],'new.txt')];h.c.corrected=[new File(['Corrected complete version'],'complete.txt')];h.run('uploadQuickFiles(first)');const unfinished=h.run('uploadWindow.body');descendants(unfinished,n=>n.id==='upload-expectations')[0].value='New contract expectations';h.run('closeModal()');h.setDoc(doc('A'));h.run("openUpload('version',corrected)");h.setApi(async(url,options={})=>options.method==='POST'?{...doc('A-v2'),parent_id:'A'}:{documents:[doc('A'),doc('A-v2')]});await h.run('uploadWindow.actions.at(-1).onclick()');assert.equal(h.run('hasUnsentUploadExpectations()'),true);h.run('quickUpload()');assert.equal(h.run('uploadWindow.body'),unfinished);assert.equal(descendants(unfinished,n=>n.id==='upload-expectations')[0].value,'New contract expectations');
});

test('late NEW upload expectations belong to the created contract without overwriting newer B notes',async()=>{
  const h=harness(),post=deferred(),patches=[];collectUploads(h);h.c.fixtures=[new File(['A'],'A.txt')];h.setApi(async(url,options={})=>{if(options.method==='POST')return post.promise;if(options.method==='PATCH'){patches.push({url,body:options.body});return {...doc('S',options.body.notes),edit_tokens:{...doc('S').edit_tokens,notes:'n1'}};}return {documents:[doc('S'),doc('B')]};});h.run('uploadQuickFiles(fixtures)');descendants(h.run('uploadWindow.body'),n=>n.id==='upload-expectations')[0].value='A expectations';const uploading=h.run('uploadWindow.actions.at(-1).onclick()');h.setDoc(doc('B'));h.run("state.selectSequence++;state.selectionAttempt++;closeModal();globalThis.neighbor=textDraft('notes');drafts.set(neighbor,'B newer note',{schedule:false})");post.resolve(doc('S'));await uploading;assert.equal(h.run('state.current.id'),'B');assert.equal(h.run('neighbor.value'),'B newer note');assert.equal(h.run('neighbor.dirty'),true);assert.equal(h.run("drafts.entries.get('S:notes').value"),'A expectations');assert.equal(patches.length,1);assert.equal(patches[0].url,'/api/documents/S');assert.equal(patches[0].body.notes,'A expectations');assert.equal(h.run('hasUnsentUploadExpectations()'),false);h.run("drafts.discard('B')");
});

test('detached failed-file recovery cannot target a newer selected contract',()=>{
  const h=harness();collectUploads(h);h.setDoc({...doc('A'),status:'error',error_code:'invalid_pdf'});h.elements.set('progress-region',h.element('div',{id:'progress-region'}));h.run('renderProgress()');const stale=descendants(h.elements.get('progress-region'),n=>n.tagName==='BUTTON'&&/исправленный комплект/.test(uploadText(n)))[0];h.setDoc(doc('B'));stale.onclick();assert.equal(h.elements.get('modal').open,false);assert.equal(h.run('state.current.id'),'B');
});

test('expectation handoff recovery notice retires when its exact collector transfers',async()=>{
  const h=harness();collectUploads(h);h.c.fixtures=[new File(['A'],'A.txt')];h.run('globalThis.noticeRemoved=0;toast=(message)=>message.startsWith("Ожидания ещё")?{remove(){noticeRemoved++}}:null;globalThis.acceptUploadNormally=acceptCreatedDocument;globalThis.failUploadHandoff=true;acceptCreatedDocument=(...args)=>{if(failUploadHandoff)throw Error("handoff unavailable");return acceptUploadNormally(...args)}');h.setApi(async(url,options={})=>options.method==='POST'?doc('S'):options.method==='PATCH'?{...doc('S',options.body.notes),edit_tokens:{...doc('S').edit_tokens,notes:'n1'}}:{documents:[doc('S')]});h.run('uploadQuickFiles(fixtures)');descendants(h.run('uploadWindow.body'),n=>n.id==='upload-expectations')[0].value='A expectations';await h.run('uploadWindow.actions.at(-1).onclick()');h.run('closeModal();quickUpload();failUploadHandoff=false');await h.run('uploadWindow.actions.at(-1).onclick()');assert.equal(h.run('noticeRemoved'),1);assert.equal(h.run('hasUnsentUploadExpectations()'),false);
});

for(const next of ['Newer S notes',''])test(`old expectation handoff preserves a newer authored created-document note ${JSON.stringify(next)}`,async()=>{
  const h=harness(),patches=[];collectUploads(h);h.c.fixtures=[new File(['A'],'A.txt')];h.c.newerNote=next;h.run('globalThis.acceptUploadNormally=acceptCreatedDocument;globalThis.failUploadHandoff=true;acceptCreatedDocument=(...args)=>{if(failUploadHandoff)throw Error("handoff unavailable");return acceptUploadNormally(...args)}');h.setApi(async(url,options={})=>{if(options.method==='POST')return doc('S');if(options.method==='PATCH'){patches.push(options.body);return {...doc('S',options.body.notes),edit_tokens:{...doc('S').edit_tokens,notes:'n1'}};}return {documents:[doc('S')]};});h.run('uploadQuickFiles(fixtures)');descendants(h.run('uploadWindow.body'),n=>n.id==='upload-expectations')[0].value='Older A expectations';await h.run('uploadWindow.actions.at(-1).onclick()');h.setDoc(doc('S'));h.run("globalThis.newerEntry=textDraft('notes');drafts.set(newerEntry,newerNote,{schedule:false});closeModal();quickUpload();failUploadHandoff=false");await h.run('uploadWindow.actions.at(-1).onclick()');assert.equal(h.run('newerEntry.value'),next);assert.equal(patches.length,0);assert.equal(h.run('hasUnsentUploadExpectations()'),true);assert.equal(h.run('uploadWindow.actions.some(action=>action.textContent.includes("Открыть заметки"))'),true);h.run("drafts.discard('S')");
});

test('TK scope lists selected articles and distinguishes planned passes from final assessment',()=>{
  const h=harness();h.setDoc(doc('scope'));
  h.c.scopes=[{chunk_id:'a',selected_articles:['80','87'],method:'full_article_passes_then_selected_paragraph_synthesis',state:'planned',passes_completed:1,passes_planned:2}];
  h.run("state.current.clause_audit={items:[{id:'scope-item',label:'Пункт1',text:'Условие',status:'unreviewed',assessments:[],evidence_scope:scopes,errors:['invalid_evidence_pass']}]};globalThis.auditPanel=fakeNode('div');renderClauseAudit(auditPanel)");
  assert.match(uploadText(h.run('auditPanel')),/Выбранные статьи: 80, 87/);
  assert.match(uploadText(h.run('auditPanel')),/1 из 2/);
  assert.match(uploadText(h.run('auditPanel')),/Совместная оценка не завершена/);
  assert.match(uploadText(h.run('auditPanel')),/Предварительный отбор/);
  assert.equal(descendants(h.run('auditPanel'),n=>String(n.class||'').includes('audit-assessment')).length,0);
});
const root=path.resolve(__dirname,'..');
const turn=()=>new Promise(resolve=>setImmediate(resolve));
function deferred(){let resolve,reject;const promise=new Promise((yes,no)=>{resolve=yes;reject=no;});return {promise,resolve,reject};}
function doc(id,notes=''){return {id,title:id,notes,questions:[],chat_draft:{},source_revision:1,status:'ready',files:[],spans:[],findings:[],suggestions:[],edit_tokens:{notes:'n0',questions:'q0',chat_draft:'c0',title:'t0',profile:'p0',party:'side0'}};}
function harness(initialStorage=null){
  const elements=new Map(),dom={activeElement:null};
  function detach(element){if(element&&typeof element==='object'){element.isConnected=false;element.children?.forEach(detach);}}
  function element(tag='div',attrs={},children=[]){
    const result={tagName:tag.toUpperCase(),dataset:{},style:{},hidden:false,open:false,isConnected:true,children:[],events:{},classList:{add(){},remove(){},toggle(){}},setAttribute(){},removeAttribute(){},focus(){if(this.isConnected&&!this.disabled)dom.activeElement=this;},select(){},scrollIntoView(){},contains(target){return descendants(this,n=>n===target).length>0;},querySelector(selector){return descendants(this,n=>n!==this&&selector.startsWith('.')&&String(n.class||'').split(' ').includes(selector.slice(1)))[0]||null;},querySelectorAll(){return [];},
      append(...items){for(const item of items.flat(Infinity)){if(item&&typeof item==='object'){item.parentElement=this;item.isConnected=true;}this.children.push(item);}},
      replaceChildren(...items){if(dom.activeElement!==this&&this.contains(dom.activeElement))dom.activeElement=null;this.children.forEach(detach);this.children=[];this.append(...items);},
      addEventListener(type,fn){this.events[type]=fn;},
      close(){this.open=false;},showModal(){this.open=true;},remove(){if(this.contains(dom.activeElement))dom.activeElement=null;detach(this);if(this.parentElement){const siblings=this.parentElement.children;const index=siblings.indexOf(this);if(index>=0)siblings.splice(index,1);this.parentElement=null;}}};
    let disabled=false;
    Object.defineProperty(result,'disabled',{get(){return disabled;},set(value){disabled=Boolean(value);if(disabled&&dom.activeElement===result)dom.activeElement=null;},configurable:true});
    Object.defineProperty(result,'textContent',{get(){return this.children.map(n=>typeof n==='string'?n:n?.textContent||'').join('');},set(value){this.replaceChildren(String(value));},configurable:true});
    Object.assign(result,attrs);result.append(...children);return result;
  }
  for(const id of ['workspace','welcome','selection-tools','sidebar','modal','modal-content','analysis-tabs','inspector','toast-region','sr-announcement'])elements.set(id,element('div',{id}));
  const c=vm.createContext({console,setTimeout,clearTimeout,structuredClone,URL,FormData,Map,Set,localStorage:initialStorage||{getItem(){return null;},setItem(){},removeItem(){}},document:Object.assign(dom,{getElementById:id=>elements.get(id)||null,querySelectorAll(){return [];}}),window:{},fakeNode:element});
  for(const name of ['drafts.js','ux.js','app.js']){
    let src=fs.readFileSync(path.join(root,'app/static',name),'utf8');
    src=src.replace('bindEvents();bindUxEvents();renderWelcome();boot();','');
    vm.runInContext(src,c,{filename:name});
  }
  vm.runInContext("globalThis.originalCaptureDrafts=captureDrafts;globalThis.originalRenderSidebar=renderSidebar;globalThis.originalToast=toast;globalThis.originalRenderDocument=renderDocument;globalThis.originalReconcileDocumentDrafts=reconcileDocumentDrafts;globalThis.originalRememberDocumentTokens=rememberDocumentTokens;globalThis.originalApi=api;globalThis.originalSchedulePoll=schedulePoll;globalThis.originalPersistView=persistView;globalThis.originalRenderInspector=renderInspector;node=(tag,attrs={},...children)=>fakeNode(tag,attrs,children);icon=()=>null;captureDrafts=()=>{};renderDocument=()=>{$('workspace').hidden=false;$('workspace').inert=false;$('welcome').hidden=true;};renderSidebar=()=>{};persistView=()=>{};schedulePoll=()=>{};announce=()=>{};toast=()=>{};renderWelcome=()=>{};renderInspector=()=>{};",c);
  function run(source){return vm.runInContext(source,c);}
  function setDoc(value){c.fixture=value;run('state.current=fixture;rememberDocumentTokens(fixture);');}
  function setApi(fn){c.mockApi=fn;run('api=mockApi;');}
  return {c,elements,run,setDoc,setApi,element};
}

test('responder mode class uses neutral pending copy and preserves extractive chat controls',()=>{
  for(const health of [{mode:'rules',model_available:false},{mode:'auto',model_available:false},{mode:'auto',model_available:true,model:'Synthetic local 27B'}])for(const phase of ['processing','pending']){
    const h=harness(),requests=[];h.c.healthFixture=health;h.setDoc({...doc('A'),status:phase==='processing'?'analyzing':'ready',spans:[{id:'s',file_id:'f',page:1,text:'Synthetic contract'}]});
    h.setApi(url=>{requests.push(url);throw new Error('Rendering must not submit a request');});
    h.run(`state.health=healthFixture;state.chatProvider='qwen';state.asking=${phase==='pending'};state.pendingQuestion='Synthetic pending question';globalThis.honestyPanel=fakeNode('div');renderChat(honestyPanel)`);
    const panel=h.run('honestyPanel'),text=uploadText(panel),provider=descendants(panel,n=>n.id==='chat-provider')[0],input=descendants(panel,n=>n.id==='chat-input')[0];
    assert.equal(provider['aria-label'],'Способ ответа');assert.equal(input.disabled,false);assert.equal(requests.length,0);
    assert.match(text,phase==='processing'?/Документ обрабатывается\. Вопрос можно написать сейчас/:/Ищем источники и готовим ответ/);
    assert.doesNotMatch(text,/Qwen (обрабатывает|готовит)/);
    assert.ok(text.includes(h.run('currentResponderLabel()')));
    if(health.mode==='rules')assert.match(text,/Базовый режим · поиск по тексту/);
    if(!health.model_available)assert.match(text,/подходящие цитаты/);
    assert.equal(h.run("state.chatProvider"),'qwen');
  }
});

function responderContextHarness(health,report){
  const h=harness(),requests=[];h.setDoc({...doc('A'),sol_report:report});h.c.healthFixture=health;
  for(const id of ['document-title','document-full-title','document-breadcrumb','document-meta','profile-select','party-select','context-value','add-files','export-document','personal-summary','context-hint'])h.elements.set(id,h.element('div',{id}));
  h.setApi(url=>{requests.push(url);throw new Error('Rendering must not submit a request');});
  h.run("state.health=healthFixture;renderProgress=()=>{};renderTabs=()=>{};renderViewer=()=>{};syncWorkspaceLayout=()=>{};captureReportReading=()=>{};captureWorkspaceScroll=()=>{};restoreWorkspaceScroll=()=>{};originalRenderDocument({preserveInspector:true})");
  return {h,requests,text:uploadText(h.elements.get('context-hint'))};
}

test('responder context class keeps current mode separate from stored Sol report presence',()=>{
  for(const health of [{mode:'rules',model_available:false},{mode:'auto',model_available:false},{mode:'auto',model_available:true,model:'Synthetic local 27B'}])for(const saved of ['none','fresh','stale']){
    const report=saved==='none'?null:{fresh:saved==='fresh',report_sha256:'a'.repeat(64)};
    const {h,requests,text}=responderContextHarness(health,report);
    assert.match(text,/Режим приложения:/);assert.ok(text.includes(h.run('currentResponderLabel()')));
    if(saved==='none')assert.doesNotMatch(text,/Отчёт Sol/);else assert.match(text,/Отчёт Sol сохранён/);
    assert.doesNotMatch(text,/Qwen локально|Sol через OpenAI/);assert.equal(requests.length,0);
    assert.equal(h.elements.get('document-title').textContent,'A');
  }
  const demo=responderContextHarness({preview:true,mode:'rules',model_available:false},{fresh:true,report_sha256:'a'.repeat(64)});
  assert.match(demo.text,/Демонстрационная среда/);assert.equal(demo.requests.length,0);
});

test('saved Sol report class stays readable without implying a live responder or sending automatically',async()=>{
  const h=harness(),requests=[],gate=deferred();h.setDoc({...solDocument(),status:'ready'});
  h.setApi((url,options)=>{requests.push({url,options});return gate.promise;});
  h.run("state.health={mode:'rules',model_available:false};state.chatProvider='sol';state.tab='chat';globalThis.offlineSolPanel=fakeNode('div');renderChat(offlineSolPanel)");
  const savedText=uploadText(h.run('offlineSolPanel'));
  assert.match(savedText,/Сохранённый отчёт можно читать без подключения к Sol\. Доступность Sol проверяется при отправке вопроса\./);
  assert.match(savedText,/OpenAI, внешний сервис/);assert.match(savedText,/полный отчёт.*подготовленный текст исходников/);assert.equal(requests.length,0);
  h.elements.set('sol-chat-input',h.element('textarea',{value:'Synthetic explicit Sol question'}));
  const pending=h.run('submitSolQuestion()');assert.equal(requests.length,1);assert.equal(requests[0].url,'/api/documents/A/sol-ask');assert.equal(requests[0].options.method,'POST');
  h.run("globalThis.awaitingSolPanel=fakeNode('div');renderSolChat(awaitingSolPanel)");
  const waiting=h.run('awaitingSolPanel');assert.match(uploadText(waiting),/Ожидаем ответ на запрос Sol/);assert.doesNotMatch(uploadText(waiting),/Sol готовит ответ/);
  const send=descendants(waiting,n=>n.tagName==='BUTTON'&&uploadText(n).trim()==='Ожидаем ответ…')[0];assert.ok(send);assert.equal(send.disabled,true);assert.equal(requests.length,1);
  gate.reject(Object.assign(new Error('Synthetic Sol unavailable'),{status:503}));await pending;
  h.run("globalThis.unavailableSolPanel=fakeNode('div');renderSolChat(unavailableSolPanel)");
  assert.match(uploadText(h.run('unavailableSolPanel')),/Synthetic Sol unavailable/);assert.equal(h.run('solDraft().question'),'Synthetic explicit Sol question');
  assert.equal(h.run('solDraft().requestId'),requests[0].options.body.client_request_id);assert.equal(h.run('state.chatProvider'),'sol');assert.equal(h.run('state.current.sol_report.fresh'),true);
  assert.equal(descendants(h.run('unavailableSolPanel'),n=>n.id==='sol-chat-input')[0].disabled,false);assert.equal(requests.length,1);
});

test('native Sol report shows separate coverage, limitations and page sources',()=>{
  const h=harness();h.setDoc({...doc('A'),files:[{id:'file-a',name:'Synthetic.pdf',pages:2}],sol_report:{fresh:true,model:'gpt-6.1-sol',report_sha256:'a'.repeat(64),snapshot_date:'26 октября 2026 года',documents:[{code:'F01',file_id:'file-a',pages:2,covered_pages:[1,2]}],executive_summary:['Synthetic summary'],limitations:['Synthetic limitation'],findings:[{id:'R01',title:'Synthetic issue',status:'clear_conflict',priority:'Высокая',conclusion:'Synthetic conclusion',sources:[{file:'F01',file_id:'file-a',page:2,quote:'Synthetic quote'}]}]}});
  h.run("globalThis.solPanel=fakeNode('div');renderSolReport(solPanel)");
  const text=uploadText(h.run('solPanel'));assert.match(text,/1 файл/);assert.match(text,/2 стр/);assert.match(text,/R01/);assert.match(text,/Synthetic limitation/);
  const discuss=descendants(h.run('solPanel'),n=>n.tagName==='BUTTON'&&uploadText(n).trim()==='Обсудить с Sol');assert.equal(discuss.length,2);
  h.run("renderViewer=()=>{};showWorkspacePane=()=>{};openSolSource({file_id:'file-a',page:2})");assert.equal(h.run('state.fileId'),'file-a');assert.equal(h.run('state.page'),2);assert.equal(h.run('state.viewerMode'),'original');
});

function solDocument(id='A'){return {...doc(id),status:'analyzing',sol_report:{fresh:true,report_sha256:'a'.repeat(64),documents:[],findings:[{id:'R01',title:'Synthetic finding'}]},sol_messages:[]};}

test('Sol chat remains usable during Qwen work and keeps its own draft and history',async()=>{
  const h=harness(),gate=deferred(),requests=[];h.setDoc({...solDocument(),messages:[{id:'qwen'}]});
  h.run("state.chatProvider='sol';state.solFindingId='R01';state.tab='chat';globalThis.solChat=fakeNode('div');renderChat(solChat)");
  const textarea=descendants(h.run('solChat'),n=>n.id==='sol-chat-input')[0];assert.equal(textarea.disabled,false);assert.match(uploadText(h.run('solChat')),/GPT-6.1 Sol/);assert.match(uploadText(h.run('solChat')),/R01/);
  h.elements.set('sol-chat-input',h.element('textarea',{value:'Synthetic question'}));
  h.setApi((url,options)=>{requests.push({url,body:options.body});return gate.promise;});
  const pending=h.run('submitSolQuestion()');assert.equal(h.run("pendingSolRequests.has('A')"),true);assert.equal(requests[0].url,'/api/documents/A/sol-ask');assert.equal(requests[0].body.finding_id,'R01');
  gate.resolve({id:'sol-answer',answer:'Synthetic answer',model:'gpt-6.1-sol',provider:'openai',citations:[]});await pending;
  assert.equal(h.run('state.current.messages[0].id'),'qwen');assert.equal(h.run('state.current.sol_messages[0].id'),'sol-answer');assert.equal(h.run('solDraft().question'),'');assert.equal(h.run('state.current.status'),'analyzing');
});

test('Sol failed request retains its draft and reuses request identity on explicit retry',async()=>{
  const h=harness(),requests=[];h.setDoc(solDocument());h.run("state.chatProvider='sol';state.tab='chat'");h.elements.set('sol-chat-input',h.element('textarea',{value:'Synthetic retry question'}));
  h.setApi(async(url,options)=>{requests.push(options.body);throw new Error('Sol unavailable');});
  await h.run('submitSolQuestion()');assert.equal(h.run('solDraft().question'),'Synthetic retry question');assert.equal(h.run('state.current.sol_messages.length'),0);
  await h.run('submitSolQuestion()');assert.equal(requests.length,2);assert.equal(requests[0].client_request_id,requests[1].client_request_id);
});

test('late Sol answer does not replace a newer document and stale report disables chat',async()=>{
  const h=harness(),gate=deferred();h.setDoc(solDocument());h.run("state.chatProvider='sol';state.tab='chat'");h.elements.set('sol-chat-input',h.element('textarea',{value:'Synthetic question'}));h.setApi(()=>gate.promise);
  const pending=h.run('submitSolQuestion()');h.setDoc(solDocument('B'));gate.resolve({id:'sol-a',answer:'Answer for A'});await pending;
  assert.equal(h.run('state.current.id'),'B');assert.equal(h.run('state.current.sol_messages.length'),0);
  h.run("state.current.sol_report.fresh=false;globalThis.staleChat=fakeNode('div');renderSolChat(staleChat)");
  assert.equal(descendants(h.run('staleChat'),n=>n.id==='sol-chat-input')[0].disabled,true);assert.match(uploadText(h.run('staleChat')),/Источники изменились/);
});

test('Sol draft and restored provider/finding context survive reload independently of Qwen draft',async()=>{
  const h=harness(),storage=new Map();h.c.localStorage={getItem:key=>storage.get(key)||null,setItem:(key,value)=>storage.set(key,value)};h.setDoc(solDocument());
  h.setApi(async(url,options)=>({...doc('A'),chat_draft:options.body.chat_draft}));h.run("state.chatProvider='sol';state.solFindingId='R01';saveSolDraft({question:'Persistent Sol draft'});solDrafts.clear();state.tab='chat';originalPersistView();");
  assert.equal(h.run('solDraft().question'),'Persistent Sol draft');assert.equal(h.run('chatDraft().value.question'),'');
  h.setApi(async()=>solDocument());await h.run("selectDocument('A',{restore:true})");
  assert.equal(h.run('state.chatProvider'),'sol');assert.equal(h.run('state.solFindingId'),'R01');assert.equal(h.run('state.tab'),'chat');
});

for(const status of ['parsing','analyzing'])test(`Qwen ${status} permits cursor and saved draft while send remains disabled`,async()=>{
  const h=harness(),requests=[];h.setDoc({...doc('A'),status,spans:[{id:'s',file_id:'f',page:1,text:'Synthetic text'}]});
  h.setApi(async(url,options)=>{requests.push(options.body);return {...doc('A'),status,chat_draft:options.body.chat_draft};});
  h.run("globalThis.busyChat=fakeNode('div');renderChat(busyChat)");
  const input=descendants(h.run('busyChat'),n=>n.id==='chat-input')[0],send=descendants(h.run('busyChat'),n=>n.tagName==='BUTTON'&&uploadText(n).trim()==='Спросить')[0];
  assert.equal(input.disabled,false);input.focus();assert.equal(h.c.document.activeElement,input);assert.equal(send.disabled,true);
  input.oninput({target:{value:'Draft composed while Qwen works'}});await h.run('drafts.flushEntry(chatDraft())');
  assert.equal(h.run('chatDraft().value.question'),'Draft composed while Qwen works');assert.equal(requests[0].chat_draft.question,'Draft composed while Qwen works');
});

test('Qwen answer completion preserves a newer question typed during inference',async()=>{
  const h=harness(),gate=deferred();h.setDoc({...doc('A'),spans:[{id:'s',file_id:'f',page:1,text:'Synthetic text'}]});
  h.run("showChatResult=()=>{};state.tab='chat';globalThis.entry=chatDraft();drafts.set(entry,{question:'Initial question',selection:null,source_revision:1},{schedule:false})");
  h.elements.set('chat-input',h.element('textarea',{value:'Initial question'}));
  h.setApi(async(url,options)=>url.endsWith('/ask')?gate.promise:{...doc('A'),chat_draft:options.body.chat_draft});
  const pending=h.run('submitQuestion()');await turn();
  h.run("globalThis.pendingQwenChat=fakeNode('div');renderChat(pendingQwenChat)");assert.equal(descendants(h.run('pendingQwenChat'),n=>n.id==='chat-input')[0].disabled,false);
  h.run("drafts.set(entry,{question:'Next question typed now',selection:null,source_revision:1},{schedule:false})");
  gate.resolve({id:'qwen-answer',answer:'Synthetic answer'});await pending;
  assert.equal(h.run('entry.value.question'),'Next question typed now');assert.equal(h.run('state.current.messages[0].id'),'qwen-answer');
  await h.run('drafts.flushEntry(entry)');
});

for(const edit of ['next question','same question','focused unchanged question','foreign document'])test(`Qwen completion preserves composer focus and caret for ${edit}`,async()=>{
  const h=harness(),gate=deferred(),frames=[],scrolled=[];h.setDoc({...doc('A'),spans:[{id:'s',file_id:'f',page:1,text:'Synthetic text'}]});
  h.c.testElements=h.elements;h.c.requestAnimationFrame=fn=>frames.push(fn);h.c.CSS={escape:value=>value};
  h.c.makeChatNode=(tag,attrs={},children)=>{
    const el=h.element(tag,attrs,children);if(attrs.id)h.elements.set(attrs.id,el);
    el.closest=selector=>selector.includes('.chat-compose')&&el.id==='chat-input'?el:selector==='#chat-pending'&&el.id==='chat-pending'?el:null;
    el.setSelectionRange=(start,end)=>{el.selectionStart=start;el.selectionEnd=end;};
    el.scrollIntoView=()=>scrolled.push(el);
    return el;
  };
  h.run("node=(tag,attrs={},...children)=>makeChatNode(tag,attrs,children);renderInspector=originalRenderInspector;state.tab='chat';globalThis.entry=chatDraft();drafts.set(entry,{question:'Initial question',selection:null,source_revision:1},{schedule:false});renderInspector()");
  h.elements.get('inspector').querySelector=selector=>descendants(h.elements.get('inspector'),el=>selector.includes('data-answer-id')&&el.dataset?.answerId==='qwen-answer')[0]||null;
  h.setApi(async(url,options)=>url.endsWith('/ask')?gate.promise:{...doc('A'),chat_draft:options.body.chat_draft});
  h.elements.get('chat-input').focus();const pending=h.run('submitQuestion()');await turn();while(frames.length)frames.shift()();scrolled.length=0;
  if(edit==='foreign document'){h.setDoc({...doc('B'),spans:[{id:'other',file_id:'other',page:1,text:'Other'}]});h.run("state.selectSequence++;renderInspector();globalThis.entry=chatDraft()");}
  const text=['same question','focused unchanged question'].includes(edit)?'Initial question':'Next question';h.c.editedText=text;
  if(edit!=='focused unchanged question')h.run("drafts.set(entry,{question:editedText,selection:null,source_revision:1},{schedule:false})");
  h.run("$('chat-input').value=editedText;$('chat-input').focus();$('chat-input').selectionStart=2;$('chat-input').selectionEnd=5");
  gate.resolve({id:'qwen-answer',answer:'Synthetic answer'});await pending;while(frames.length)frames.shift()();
  const input=h.elements.get('chat-input');assert.equal(h.c.document.activeElement,input);assert.equal(input.selectionStart,2);assert.equal(input.selectionEnd,5);assert.equal(input.value,text);assert.equal(h.run('entry.value.question'),text);assert.equal(scrolled.length,0);
  assert.equal(h.run('state.current.id'),edit==='foreign document'?'B':'A');await h.run('drafts.flushEntry(entry)');
});

test('late mutation completions do not replace a newer document view',async()=>{
  for(const action of ['cancelAnalysis()','reanalyze()',"changeContext('party','employee')"]){
    const h=harness(),gate=deferred();h.setDoc({...doc('A'),party:'neutral'});h.setApi(()=>gate.promise);
    const pending=h.run(action);await turn();h.setDoc(doc('B'));h.run('state.selectSequence++;');
    gate.resolve({...doc('A'),status:'queued'});await pending;assert.equal(h.run('state.current.id'),'B',action);
  }
});

test('late selection failure does not hide a newer successful selection',async()=>{
  const h=harness(),a=deferred(),b=deferred();h.setApi(p=>p.endsWith('/A')?a.promise:b.promise);
  const first=h.run("selectDocument('A')"),second=h.run("selectDocument('B')");
  b.resolve(doc('B'));await second;a.reject(new Error('late A error'));await first;
  assert.equal(h.run('state.current.id'),'B');assert.equal(h.elements.get('workspace').hidden,false);
});

test('reselecting refreshes clean draft cache without overwriting a local conflict',async()=>{
  const h=harness();h.setDoc(doc('A','old'));h.run("globalThis.entry=textDraft('notes');");
  h.setDoc(doc('B'));h.setApi(async()=>({...doc('A','new server'),edit_tokens:{...doc('A').edit_tokens,notes:'n1'}}));
  await h.run("selectDocument('A')");
  assert.equal(h.run('entry.value'),'new server');assert.equal(h.run('entry.editToken'),'n1');
  h.run("drafts.set(entry,'new local',{schedule:false});");h.setDoc(doc('B'));
  h.setApi(async()=>({...doc('A','newer remote'),edit_tokens:{...doc('A').edit_tokens,notes:'n2'}}));
  await h.run("selectDocument('A')");
  assert.equal(h.run('entry.value'),'new local');assert.equal(h.run('entry.editToken'),'n1');
});

test('successive decisions use ordered requests and the last confirmed CAS token',async()=>{
  const h=harness(),first=deferred(),second=deferred(),requests=[];
  const d=doc('A');d.findings=[{id:'f',status:'open',note:'',edit_tokens:{status:'s0',note:'n0'}}];h.setDoc(d);
  h.setApi((url,options)=>{requests.push(structuredClone(options.body));return requests.length===1?first.promise:second.promise;});
  const a=h.run("updateFinding(state.current.findings[0],{status:'discuss'})"),b=h.run("updateFinding(state.current.findings[0],{status:'resolved'})");
  await turn();assert.equal(requests.length,1);assert.equal(requests[0].expected.status,'s0');
  first.resolve({id:'f',status:'discuss',note:'',edit_tokens:{status:'s1',note:'n0'}});await turn();
  assert.equal(requests.length,2);assert.equal(requests[1].expected.status,'s1');
  second.resolve({id:'f',status:'resolved',note:'',edit_tokens:{status:'s2',note:'n0'}});await Promise.all([a,b]);
  assert.equal(h.run('state.current.findings[0].status'),'resolved');
});

test('failed decision does not block a newer choice and navigation keeps the new document',async()=>{
  const h=harness(),first=deferred(),second=deferred(),requests=[];
  const d=doc('A');d.findings=[{id:'f',status:'open',edit_tokens:{status:'s0',note:'n0'}}];h.setDoc(d);
  h.setApi((url,options)=>{requests.push(options.body);return requests.length===1?first.promise:second.promise;});
  const a=h.run("updateFinding(state.current.findings[0],{status:'discuss'})"),b=h.run("updateFinding(state.current.findings[0],{status:'resolved'})");
  await turn();first.reject(new Error('offline'));await turn();
  assert.equal(requests[1].expected.status,'s0');h.setDoc(doc('B'));h.run('state.selectSequence++;');
  second.resolve({id:'f',status:'resolved',edit_tokens:{status:'s1',note:'n0'}});await Promise.all([a,b]);
  assert.equal(h.run('state.current.id'),'B');
});

test('draft conflicts preserve local text and its old CAS base even after a newer GET',async()=>{
  const h=harness(),requests=[];h.setDoc(doc('A','old'));
  h.run("globalThis.entry=textDraft('notes');drafts.set(entry,'local',{schedule:false});");
  h.setApi(async(url,options)=>{requests.push(options.body);throw Object.assign(new Error('changed elsewhere'),{code:'edit_conflict'});});
  await assert.rejects(h.run('drafts.flushEntry(entry)'),/changed elsewhere/);
  h.c.remote={...doc('A','remote'),edit_tokens:{...doc('A').edit_tokens,notes:'n1'}};
  h.run('reconcileDocumentDrafts(remote);');
  assert.equal(h.run('entry.value'),'local');assert.equal(h.run('entry.editToken'),'n0');
  assert.equal(h.run('entry.state'),'error');assert.equal(requests[0].expected.notes,'n0');
});

test('explicit keep-local resolution uses fresh CAS and still rejects a second concurrent change',async()=>{
  const h=harness(),requests=[];h.setDoc(doc('A','old'));
  h.run("globalThis.entry=textDraft('notes');drafts.set(entry,'local',{schedule:false});entry.editToken='n1';");
  h.setApi(async(url,options)=>{
    requests.push(options.body);
    if(requests.length===1)throw Object.assign(new Error('changed again'),{code:'edit_conflict'});
    return {...doc('A','local'),edit_tokens:{...doc('A').edit_tokens,notes:'n3'}};
  });
  await assert.rejects(h.run('drafts.flushEntry(entry)'),/changed again/);
  assert.equal(h.run('entry.value'),'local');assert.equal(h.run('entry.dirty'),true);
  h.run("entry.editToken='n2';");await h.run('drafts.flushEntry(entry)');
  assert.equal(requests[0].expected.notes,'n1');assert.equal(requests[1].expected.notes,'n2');
  assert.equal(h.run('entry.editToken'),'n3');assert.equal(h.run('entry.dirty'),false);
});

test('brief save barrier includes a note edited during a pending review write',async()=>{
  const h=harness(),review=deferred(),save=deferred(),requests=[];h.setDoc(doc('A'));
  h.setApi((url,options)=>{requests.push({url,body:options.body});return url.includes('findings')?review.promise:save.promise;});
  h.run("reviewTokens.set('/api/documents/A/findings/f',{status:'s0'});globalThis.entry=textDraft('notes');");
  const write=h.run("reviewWrite('A','/api/documents/A/findings/f',{method:'PATCH',body:{status:'resolved'}})");
  let complete=false;const barrier=h.run('flushBeforeAction()').then(result=>{complete=result;});
  await turn();h.run("drafts.set(entry,'latest',{schedule:false});");
  review.resolve({id:'f',status:'resolved',edit_tokens:{status:'s1'}});await write;await turn();
  assert.equal(complete,false);assert.equal(requests.at(-1).body.notes,'latest');
  save.resolve({...doc('A','latest'),edit_tokens:{...doc('A').edit_tokens,notes:'n1'}});
  await barrier;assert.equal(complete,true);assert.equal(h.run("drafts.hasPendingSaves('A')"),false);
});

test('risk grounds resolve from the stored legal snapshot instead of the current installed pack',()=>{
  const h=harness();const d=doc('A');d.legal_snapshot={version:'old',norms:[{id:'norm',text:'USED IN ANALYSIS'}]};
  h.setDoc(d);h.run("state.legal={version:'new',norms:[{id:'norm',text:'INSTALLED LATER'}]};globalThis.chosen=[];normCard=n=>{chosen.push(n.text);return node('div',{},n.text)};appendRiskMicroactions=()=>{};draftStatus=()=>null;");
  h.run("findingCard({id:'f',title:'risk',source_ids:[],legal_refs:['norm'],edit_tokens:{note:'n0'}})");
  assert.equal(h.run('chosen[0]'),'USED IN ANALYSIS');
  h.run("state.current.legal_snapshot=null;chosen=[];findingCard({id:'f',title:'risk',source_ids:[],legal_refs:['norm'],edit_tokens:{note:'n0'}})");
  assert.equal(h.run('chosen.length'),0);
});

test('closing settings while a health request is pending does not reopen the dialog',async()=>{
  const h=harness(),gate=deferred();h.setApi(()=>gate.promise);
  h.run("globalThis.settingsRenderCount=0;renderSettings=()=>{settingsRenderCount++;};renderHealth=()=>{};");
  const pending=h.run('openSettings()');h.elements.get('modal').open=false;
  gate.resolve({});await pending;assert.equal(h.run('settingsRenderCount'),0);
});

test('a newly generated suggestion carries its CAS tokens into the first user decision',async()=>{
  const h=harness(),requests=[];const d=doc('A');
  d.findings=[{id:'f',title:'Risk'}];h.setDoc(d);
  h.run('setTab=tab=>{state.tab=tab;};');
  h.setApi(async(url,options)=>{
    requests.push({url,body:options.body});
    return {id:'e',finding_id:'f',status:options.method==='POST'?'proposed':'accepted',proposed:'Text',edit_tokens:{status:'s1',custom_text:'c1'}};
  });
  await h.run('prepareEdit(state.current.findings[0])');
  await h.run("changeEdit(state.current.suggestions[0],{status:'accepted'})");
  assert.equal(requests.length,2);assert.equal(requests[1].body.expected.status,'s1');
});

test('invalid saved settings show a repair banner while preserving editable values',()=>{
  const h=harness();
  h.run("state.settings={base_url:'http://127.0.0.1:11434/v1',provider:'ollama',model:'local',timeout:120,mode:'auto',settings_error:'Путь /v1 не поддерживается'};renderSettings();");
  const elements=[];function walk(n){if(n&&typeof n==='object'){elements.push(n);n.children?.forEach(walk);}}walk(h.elements.get('modal-content'));
  assert.equal(elements.find(n=>n.id==='settings-url').value,'http://127.0.0.1:11434/v1');
  assert.ok(elements.some(n=>n.children?.some(text=>typeof text==='string'&&text.includes('Сохранённые настройки требуют исправления'))));
});

test('health status directs invalid settings to repair and preserves valid basic and model states',()=>{
  const h=harness();
  for(const id of ['health-orb','health-title','health-subtitle','privacy-caption'])h.elements.set(id,h.element('div',{id}));
  const cases=[
    [{status:'degraded',mode:'rules',model_available:false,model_check:'invalid_settings',model_error:'Invalid provider'},'error','Проверьте настройки'],
    [{status:'degraded',mode:'auto',model_available:false,model_check:'invalid_settings',model_error:'Invalid URL'},'error','Проверьте настройки'],
    [{status:'ok',mode:'rules',model_available:false,model_check:'disabled',model_error:null},'good','Базовый разбор'],
    [{status:'degraded',mode:'auto',model_available:false,model_check:'performed',model_error:'Model unavailable'},'warning','Базовый разбор'],
    [{status:'ok',mode:'llm',model_available:true,model_check:'performed',model:'local'},'good','Модель подключена'],
    [null,'error','Приложение недоступно'],
  ];
  for(const [health,tone,title] of cases){
    h.c.healthFixture=health;h.run('state.health=healthFixture;renderHealth();');
    assert.equal(h.elements.get('health-orb').className,`status-orb ${tone}`);
    assert.equal(h.elements.get('health-title').textContent,title);
  }
});

test('edit changes mark all added and removed text without asserting semantic approval',()=>{
  const h=harness();h.c.edit={status:'custom',custom_text:'New duty <script>literal</script>',change_review:{basis:'server_diff',status:'unverified',segments:[{kind:'removed',text:'Old duty'},{kind:'added',text:'New duty <script>literal</script>'}],notice:'Meaning requires review'}};
  const result=h.run('renderEditChanges(edit)'),elements=[];
  function walk(n){if(n&&typeof n==='object'){elements.push(n);n.children?.forEach(walk);}}walk(result);
  assert.ok(elements.some(n=>n.tagName==='DEL'&&n.children.includes('Old duty')));
  assert.ok(elements.some(n=>n.tagName==='INS'&&n.children.includes('New duty <script>literal</script>')));
  assert.ok(elements.some(n=>n.children?.includes('Meaning requires review')));
  assert.ok(elements.every(n=>n.tagName!=='SCRIPT'));
  h.c.edit.proposed='';h.c.edit.status='proposed';assert.equal(h.run('renderEditChanges(edit)'),null);
});

test('historical answers show their own legal pack, independent of the current pack',()=>{
  const h=harness(),d=doc('A');d.legal_snapshot={version:'new',norms:[{id:'n',text:'NEW NORM'}]};
  d.review_history=[{reason:'law changed',legal_snapshot:{version:'old',norms:[{id:'n',text:'OLD NORM'}]},messages:[{question:'Old Q',answer:'Old A',legal_refs:['n']}]}];
  h.setDoc(d);h.run("globalThis.seen=[];normCard=n=>{seen.push(n.text);return node('div',{},n.text)};globalThis.historyView=node('div');renderReviewHistory(historyView);");
  assert.deepEqual(Array.from(h.run('seen')),['OLD NORM']);
  const texts=[];function walk(n){if(typeof n==='string')texts.push(n);else if(n&&typeof n==='object')n.children?.forEach(walk);}walk(h.run('historyView'));
  assert.ok(texts.includes('Old Q')&&texts.includes('Old A'));
});



test('confirmed upload survives failed list refresh and retry never repeats its POST',async()=>{
  const h=harness(),created=doc('uploaded'),calls=[];
  h.elements.set('new-document',h.element('button'));
  h.c.uploadFixture=new File(['Синтетический договор'],'test.txt',{type:'text/plain'});
  h.run("state.csrf='test';globalThis.problem=false;showUploadProblem=()=>{problem=true;};globalThis.notice=null;showConnectionNotice=(message,retry,kind)=>{notice={message,retry,kind};};clearConnectionNotice=()=>{};");
  let offline=true;
  h.setApi(async(url,options={})=>{
    calls.push({url,method:options.method||'GET'});
    if(options.method==='POST')return created;
    if(offline)throw new Error('synthetic list failure');
    return {documents:[created]};
  });
  collectUploads(h);
  await h.run('uploadQuickFiles([uploadFixture])');
  assert.equal(calls.length,0);
  await h.run('uploadWindow.actions.at(-1).onclick()');
  assert.equal(h.run('state.current.id'),'uploaded');assert.equal(h.run('problem'),false);
  assert.equal(h.run('notice.kind'),'list');assert.equal(h.run('state.uploading'),false);
  assert.equal(calls.filter(c=>c.method==='POST').length,1);
  offline=false;await h.run('notice.retry()');
  assert.equal(calls.filter(c=>c.method==='POST').length,1);
  assert.equal(h.run('state.documents.length'),1);
});

test('initial upload note survives a failed save and retries with its original CAS token',async()=>{
  const h=harness(),created=doc('new-with-note'),calls=[];
  h.c.createdFixture=created;
  h.run('setTab=tab=>{state.tab=tab;};');
  let offline=true;
  h.setApi(async(url,options={})=>{
    if(options.method==='PATCH'){
      calls.push(structuredClone(options.body));
      if(offline)throw new Error('synthetic notes failure');
      return {...created,notes:options.body.notes,edit_tokens:{...created.edit_tokens,notes:'n1'}};
    }
    return {documents:[created]};
  });
  await h.run("acceptCreatedDocument(createdFixture,{notes:'Важна удалённая работа'})");
  assert.equal(h.run('state.current.id'),'new-with-note');assert.equal(h.run('state.tab'),'notes');
  assert.equal(h.run("textDraft('notes').value"),'Важна удалённая работа');
  assert.equal(h.run("textDraft('notes').state"),'error');assert.equal(h.run("textDraft('notes').dirty"),true);
  offline=false;await h.run("drafts.flushEntry(textDraft('notes'))");
  assert.equal(h.run('state.current.notes'),'Важна удалённая работа');
  assert.equal(h.run("textDraft('notes').state"),'saved');assert.equal(h.run("textDraft('notes').editToken"),'n1');
  assert.deepEqual(calls.map(c=>c.expected.notes),['n0','n0']);
});


function collectUploads(h){
  h.run("state.csrf='test';modal=(title,description,body,actions)=>{globalThis.uploadWindow={title,description,body,actions};$('modal').open=true;};activeModal=body=>$('modal').open&&uploadWindow.body===body;setSidebarOpen=()=>{};");
}
function descendants(element,predicate){
  const found=[];function walk(n){if(n&&typeof n==='object'){if(predicate(n))found.push(n);n.children?.forEach(walk);}}walk(element);return found;
}
function uploadText(element){return (element?.children||[]).map(n=>typeof n==='string'?n:uploadText(n)).join(' ');}

test('overview field presentation class emphasizes found amounts and keeps missing status only once',()=>{
  const h=harness();h.setDoc({...doc('A'),spans:[{id:'s',file_id:'f',page:1,text:'120000 рублей до удержания НДФЛ'}]});
  for(const key of ['salary','price']){
    h.c.field={key,label:'Сумма',status:'missing',value:'Не найдено в тексте',source_ids:[]};
    const missing=h.run('compactSummaryField(field)');
    assert.ok(!String(missing.class).split(' ').includes('primary-field'));
    assert.equal(uploadText(missing).split('Не найдено в тексте').length-1,1);
    h.c.field={key,label:'Сумма',status:'found',value:'120000 рублей',detail:'до удержания НДФЛ',source_ids:['s'],excerpt:'120000 рублей до удержания НДФЛ'};
    const found=h.run('compactSummaryField(field)');assert.ok(String(found.class).split(' ').includes('primary-field'));
    assert.match(uploadText(found),/120000 рублей.*до удержания НДФЛ.*стр\. 1/);assert.equal(found.disabled,false);
    h.run('openSources=ids=>{globalThis.fieldSources=ids}');found.onclick();assert.deepEqual(Array.from(h.run('fieldSources')),['s']);
    h.c.field={key,label:'Сумма',status:'unclear',value:'Размер зависит от приложения',detail:'Нужно приложение',source_ids:[]};
    const uncertain=h.run('compactSummaryField(field)');assert.match(uploadText(uncertain),/Размер зависит от приложения.*Нужно приложение.*Нужно уточнить/);
  }
});

test('overview report cards separate names states coverage and keep the selected audit route',()=>{
  const h=harness();h.setDoc({...doc('A'),analysis:{mode:'rules'},sol_report:{fresh:false,findings:[{id:'R1'},{id:'R2'}]},clause_audit:{counts:{conflicts:3,processed:4,substantive:8,unreviewed:4},items:[]}});
  h.run("globalThis.overviewReports=fakeNode('div');setTab=id=>{state.tab=id};renderAvailability(overviewReports)");
  const cards=descendants(h.run('overviewReports'),n=>n.tagName==='BUTTON'&&String(n.class||'').includes('report-status-card'));
  assert.equal(cards.length,3);
  for(const card of cards){assert.equal(descendants(card,n=>n.tagName==='STRONG').length,1);assert.ok(descendants(card,n=>n.tagName==='SMALL').length);}
  assert.match(uploadText(cards[0]),/Sol.*[Ии]сторический.*2 замечания/);
  assert.match(uploadText(cards[2]),/ТК РФ.*Основной отчёт.*3 возможных противоречий.*4\/8.*не проверено: 4/);
  cards[2].onclick();assert.equal(h.run('state.tab'),'tk');assert.equal(h.run('auditFilter'),'conflicts');
});

test('saved analysis mode class uses legacy method and rules fallback without guessing local inference',()=>{
  for(const [analysis,label] of [[undefined,'Базовый разбор'],[null,'Базовый разбор'],[{method:'rules'},'Базовый разбор'],[{mode:'rules'},'Базовый разбор'],[{mode:'llm'},'Локальный разбор'],[{method:'hybrid'},'Локальный разбор'],[{mode:'local_llm'},'Локальный разбор'],[{mode:'unknown'},'Базовые замечания'],[{mode:'unknown',method:'llm'},'Базовые замечания']]){
    const h=harness();h.setDoc({...doc('A'),analysis,findings:[{id:'B1'}],sol_report:{fresh:false,findings:[{id:'S1'},{id:'S2'}]},clause_audit:{items:[],counts:{conflicts:3,processed:4,substantive:8,unreviewed:4}}});
    h.run("setTab=id=>{state.tab=id};globalThis.modeCards=fakeNode('div');renderAvailability(modeCards)");
    const cards=descendants(h.run('modeCards'),n=>n.tagName==='BUTTON'&&String(n.class||'').includes('report-status-card'));assert.equal(cards.length,3);
    assert.equal(uploadText(descendants(cards[1],n=>n.tagName==='STRONG')[0]),label);assert.match(uploadText(cards[1]),/1 базовое замечание/);
    assert.match(uploadText(cards[0]),/Sol.*Исторический отчёт.*2 замечания/);assert.match(uploadText(cards[2]),/3 возможных противоречий.*4\/8.*не проверено: 4/);
    for(const [index,tab] of [[0,'sol'],[1,'risks'],[2,'tk']]){cards[index].onclick();assert.equal(h.run('state.tab'),tab);}
  }
});

test('overview labels its base findings subset without implying Sol and TK findings are included',()=>{
  const h=harness();h.setDoc({...doc('A'),fields:[{key:'salary',label:'Оклад',status:'found',value:'120000'}],findings:[{id:'B1',title:'Базовое замечание',status:'open'}],sol_report:{fresh:true,findings:[{id:'S1'},{id:'S2'}]},clause_audit:{items:[],counts:{conflicts:3}}});
  h.run("globalThis.overviewScope=fakeNode('div');setTab=id=>{state.tab=id};renderSummary(overviewScope)");
  const count=descendants(h.run('overviewScope'),n=>n.class==='summary-review-count')[0];assert.match(uploadText(count),/1 базовое замечание/);
  const action=descendants(h.run('overviewScope'),n=>n.tagName==='BUTTON'&&uploadText(n).includes('Все базовые замечания'))[0];assert.ok(action);action.onclick();assert.equal(h.run('state.tab'),'risks');
  assert.ok(!descendants(h.run('overviewScope'),n=>n.tagName==='BUTTON'&&/^\s*Все замечания/.test(uploadText(n))).length);
});

for(const kind of ['tk','sol'])test(`report search recovery class resets only the active ${kind} report after a retained unmatched query`,()=>{
  const h=harness(),d={...doc('A'),profile:'employment',analysis:{source_revision:1},clause_audit:{items:[{id:'T1',label:'Пункт 1',text:'Учебное условие',status:'unreviewed',source_ids:[],assessments:[]}]},sol_report:{fresh:true,report_sha256:'a'.repeat(64),documents:[],findings:[{id:'S1',title:'Учебное замечание',status:'clear_conflict'}]}};
  h.setDoc(d);h.run("state.reportViews={neighbor:{search:'Соседний поиск',filter:'needs_documents',innerTop:87}};globalThis.recoveryPanel=fakeNode('div');");
  const render=()=>h.run(`recoveryPanel=fakeNode('div');${kind==='tk'?'renderClauseAudit':'renderSolReport'}(recoveryPanel)`);
  render();let p=h.run('recoveryPanel');
  const search=descendants(p,n=>n.id===(kind==='tk'?'audit-item-search':'sol-finding-search'))[0];search.oninput({target:{value:'НЕТ_ТАКОГО_ТЕКСТА'}});
  const filter=descendants(p,n=>n.id===(kind==='tk'?'audit-item-filter':'sol-finding-filter'))[0];filter.onchange({target:{value:kind==='tk'?'conflicts':'needs_documents'}});
  render();p=h.run('recoveryPanel');assert.match(uploadText(p),/НЕТ_ТАКОГО_ТЕКСТА/);
  const reset=descendants(p,n=>n.tagName==='BUTTON'&&uploadText(n).trim()==='Сбросить поиск и фильтр')[0];assert.ok(reset);
  const neighbor=h.run('JSON.stringify(state.reportViews.neighbor)');reset.onclick();render();p=h.run('recoveryPanel');
  assert.equal(descendants(p,n=>n.id===(kind==='tk'?'audit-item-search':'sol-finding-search'))[0].value,'');
  assert.equal(descendants(p,n=>n.id===(kind==='tk'?'audit-item-filter':'sol-finding-filter'))[0].value,'all');
  assert.equal(h.run('JSON.stringify(state.reportViews.neighbor)'),neighbor);
  assert.ok(descendants(p,n=>kind==='tk'?n.dataset?.auditItem==='T1':n.dataset?.solFindingId==='S1').length);
  h.setDoc({...d,id:'B'});const before=h.run('JSON.stringify([state.current,state.reportViews,state.solReview])');reset.onclick();assert.equal(h.run('JSON.stringify([state.current,state.reportViews,state.solReview])'),before);
});

for(const kind of ['tk','sol'])test(`report search recovery class explains an actually empty ${kind} report without implying legal approval`,()=>{
  const h=harness();h.setDoc({...doc('empty'),profile:'employment',clause_audit:{items:[]},sol_report:{fresh:true,report_sha256:'a'.repeat(64),documents:[],findings:[]}});
  h.run(`globalThis.emptyReport=fakeNode('div');${kind==='tk'?'renderClauseAudit':'renderSolReport'}(emptyReport)`);
  const p=h.run('emptyReport');assert.match(uploadText(p),kind==='tk'?/В отчёте пока нет пунктов/:/В отчёте нет замечаний/);
  assert.doesNotMatch(uploadText(p),/Выберите другой фильтр|По этому фильтру замечаний нет/);
  assert.equal(descendants(p,n=>n.tagName==='BUTTON'&&uploadText(n).trim()==='Сбросить поиск и фильтр').length,0);
});

for(const kind of ['tk','sol'])test(`report search recovery class rejects a stale ${kind} reset after source revision changes without touching newer navigation`,()=>{
  const h=harness(),d={...doc('A'),profile:'employment',clause_audit:{items:[{id:'T1',label:'Пункт',text:'Условие',status:'unreviewed'}]},sol_report:{fresh:true,report_sha256:'a'.repeat(64),documents:[],findings:[{id:'S1',title:'Замечание',status:'clear_conflict'}]}};
  h.setDoc(d);h.run(`globalThis.staleRecovery=fakeNode('div');${kind==='tk'?'renderClauseAudit':'renderSolReport'}(staleRecovery)`);
  descendants(h.run('staleRecovery'),n=>n.id===(kind==='tk'?'audit-item-search':'sol-finding-search'))[0].oninput({target:{value:'Нет совпадений'}});
  h.run(`staleRecovery=fakeNode('div');${kind==='tk'?'renderClauseAudit':'renderSolReport'}(staleRecovery)`);
  const reset=descendants(h.run('staleRecovery'),n=>n.tagName==='BUTTON'&&uploadText(n).trim()==='Сбросить поиск и фильтр')[0];assert.ok(reset);
  for(const change of [{source_revision:2},{source_revision:2,clause_audit:undefined,sol_report:undefined}]){
    h.setDoc({...d,...change});const snapshot=h.run('JSON.stringify([auditReportChoice,auditFilter,state.reportViews,state.solReview])');reset.onclick();
    assert.equal(h.run('JSON.stringify([auditReportChoice,auditFilter,state.reportViews,state.solReview])'),snapshot);
  }
});

for(const kind of ['tk','sol'])test(`report search recovery class rerenders ${kind} results and returns focus to its current search control`,()=>{
  const h=harness();h.setDoc({...doc('A'),profile:'employment',clause_audit:{items:[{id:'T1',label:'Пункт',text:'Условие',status:'unreviewed'}]},sol_report:{fresh:true,report_sha256:'a'.repeat(64),documents:[],findings:[{id:'S1',title:'Замечание',status:'clear_conflict'}]}});
  const byId=h.c.document.getElementById;h.c.document.getElementById=id=>byId(id)||descendants(h.elements.get('inspector'),n=>n.id===id)[0]||null;
  h.run(`renderInspector=originalRenderInspector;state.tab='${kind}';renderInspector()`);
  const searchId=kind==='tk'?'audit-item-search':'sol-finding-search';h.c.document.getElementById(searchId).oninput({target:{value:'Нет совпадений'}});
  const reset=descendants(h.elements.get('inspector'),n=>n.tagName==='BUTTON'&&uploadText(n).trim()==='Сбросить поиск и фильтр')[0];assert.ok(reset);reset.focus();reset.onclick();
  assert.equal(h.c.document.activeElement,h.c.document.getElementById(searchId));assert.equal(h.c.document.activeElement.value,'');
  assert.ok(descendants(h.elements.get('inspector'),n=>kind==='tk'?n.dataset?.auditItem==='T1':n.dataset?.solFindingId==='S1').length);
});

for(const provider of ['qwen','sol'])test(`chat validity class synchronizes ${provider} send with trimmed input and explains rejected Enter without a request`,async()=>{
  const h=harness(),requests=[];h.setDoc({...solDocument(),status:'ready',spans:[{id:'s',file_id:'f',page:1,text:'Учебный текст'}]});
  h.run(`state.chatProvider='${provider}';state.tab='chat';globalThis.validityPanel=fakeNode('div');renderChat(validityPanel)`);
  const p=h.run('validityPanel'),input=descendants(p,n=>n.id===(provider==='sol'?'sol-chat-input':'chat-input'))[0],send=descendants(p,n=>n.tagName==='BUTTON'&&uploadText(n).trim()===(provider==='sol'?'Спросить Sol':'Спросить'))[0];
  const validationId=provider==='sol'?'sol-question-validation':'chat-question-validation',feedback=descendants(p,n=>n.id===validationId)[0];
  assert.ok(feedback);assert.equal(feedback.role,'status');h.elements.set(input.id,input);h.elements.set(validationId,feedback);assert.equal(send.disabled,true);
  h.setApi(async(...args)=>{requests.push(args);return {}});
  for(const value of ['', '  ', '?']){
    input.value=value;input.selectionStart=value.length;input.selectionEnd=value.length;input.oninput({target:input});assert.equal(send.disabled,true);
    input.focus();input.onkeydown({key:'Enter',shiftKey:false,preventDefault(){}});await turn();assert.match(feedback.textContent,/не менее двух символов/);
    assert.equal(input.value,value);assert.equal(h.c.document.activeElement,input);assert.equal(input.selectionStart,value.length);
  }
  assert.equal(requests.length,0);
  input.value='  Вопрос по договору  ';input.oninput({target:input});assert.equal(send.disabled,false);assert.equal(feedback.textContent,'');
  assert.equal(h.run(provider==='sol'?'solDraft().question':'chatDraft().value.question'),'  Вопрос по договору  ');
  input.value='?';input.oninput({target:input});assert.equal(send.disabled,true);assert.equal(requests.length,0);
  if(provider==='qwen')h.run("drafts.discard('A')");
});

test('chat validity class keeps the existing retry identity when an invalid question is explicitly retried as new',async()=>{
  for(const question of [' ', '?']){
    const h=harness();h.setDoc({...doc('A'),spans:[{id:'s',file_id:'f',page:1,text:'Учебный текст'}]});h.c.invalidQuestion=question;
    h.run("state.tab='chat';drafts.set(chatDraft(),{question:invalidQuestion,selection:null,source_revision:1,client_request_id:'original-retry-id'},{schedule:false});chatRequestErrors.set('A','Контекст изменился');chatRequestErrorCodes.set('A','question_context_changed');globalThis.retryPanel=fakeNode('div');renderChat(retryPanel)");
    const p=h.run('retryPanel'),input=descendants(p,n=>n.id==='chat-input')[0],retry=descendants(p,n=>n.id==='chat-send-as-new')[0];h.elements.set(input.id,input);
    assert.equal(retry.disabled,true);let requests=0;h.setApi(async()=>{requests++;return {}});await retry.onclick();
    assert.equal(h.run('chatDraft().value.client_request_id'),'original-retry-id');assert.equal(h.run('chatDraft().value.question'),question);assert.equal(requests,0);h.run("drafts.discard('A')");
  }
});

for(const provider of ['qwen','sol'])test(`invalid ${provider} question reveals its feedback in the real scroll owner without changing composer or draft`,async()=>{
  for(const [height,feedbackTop,caret] of [[450,provider==='qwen'?517:500,0],[844,350,1],[800,350,0]]){
    const h=harness();h.setDoc({...solDocument(),status:'ready',spans:[{id:'s',file_id:'f',page:1,text:'Учебный текст'}]});
    h.run(`state.chatProvider='${provider}';state.tab='chat';${provider==='sol'?"saveSolDraft({question:'я',requestId:'sol-retry-id',signature:'saved-signature'})":"drafts.set(chatDraft(),{question:'я',selection:null,source_revision:1,client_request_id:'local-retry-id'},{schedule:false})"};globalThis.feedbackPanel=fakeNode('div');renderChat(feedbackPanel)`);
    const p=h.run('feedbackPanel'),input=descendants(p,n=>n.id===(provider==='sol'?'sol-chat-input':'chat-input'))[0],feedback=descendants(p,n=>n.id===(provider==='sol'?'sol-question-validation':'chat-question-validation'))[0];
    h.elements.set(input.id,input);h.elements.set(feedback.id,feedback);
    const owner=h.elements.get('inspector'),clip=h.element('div',{scrollTop:37,clientTop:0,clientHeight:height,scrollHeight:height+600});
    owner.append(p);clip.append(owner);Object.assign(owner,{scrollTop:0,scrollLeft:23,clientTop:0,clientHeight:height,scrollHeight:height+600});
    owner.getBoundingClientRect=()=>({top:0,bottom:height});clip.getBoundingClientRect=()=>({top:0,bottom:height});
    feedback.getBoundingClientRect=()=>({top:feedbackTop-owner.scrollTop,bottom:feedbackTop+46-owner.scrollTop});
    h.c.window.innerHeight=height;h.c.getComputedStyle=el=>({overflowY:el===owner?'auto':el===clip?'hidden':'visible'});
    input.focus();input.selectionStart=caret;input.selectionEnd=caret;
    const before=h.run(provider==='sol'?'JSON.stringify(solDraft())':'JSON.stringify(chatDraft().value)');let requests=0;h.setApi(async()=>{requests++;return {}});
    input.onkeydown({key:'Enter',shiftKey:false,preventDefault(){}});await turn();
    const rect=feedback.getBoundingClientRect();assert.equal(feedback.hidden,false);assert.match(feedback.textContent,/не менее двух символов/);
    assert.ok(rect.top>=0&&rect.bottom<=height,`feedback ${rect.top}..${rect.bottom} must fit ${height}px viewport`);
    if(feedbackTop+46<=height)assert.equal(owner.scrollTop,0,'already visible feedback must not move the reader');
    assert.equal(clip.scrollTop,37,'hidden ancestor must not become a scroll owner');assert.equal(owner.scrollLeft,23);
    assert.equal(h.c.document.activeElement,input);assert.equal(input.value,'я');assert.equal(input.selectionStart,caret);assert.equal(input.selectionEnd,caret);
    assert.equal(h.run(provider==='sol'?'JSON.stringify(solDraft())':'JSON.stringify(chatDraft().value)'),before);assert.equal(requests,0);
    if(provider==='qwen')h.run("drafts.discard('A')");
  }
});

test('picker and drop collect a contract before one confirmed batch upload',async()=>{
  for(const entry of ['uploadQuickFiles(fixtures)','quickUpload(fixtures)']){
    const h=harness(),calls=[];collectUploads(h);
    h.c.fixtures=[new File(['contract'],'contract.txt'),new File(['appendix'],'appendix.txt')];
    h.setApi(async(url,options={})=>{calls.push({url,options});return options.method==='POST'?doc('bundle'):{documents:[]};});
    await h.run(entry);assert.equal(calls.length,0,entry);
    assert.equal(descendants(h.run('uploadWindow.body'),n=>n.class==='upload-file').length,2);
    const input=descendants(h.run('uploadWindow.body'),n=>n.type==='file')[0];
    input.onchange({target:{files:[new File(['photo'],'photo.txt')]}});
    descendants(h.run('uploadWindow.body'),n=>n['aria-label']==='Убрать appendix.txt')[0].onclick();
    await h.run('uploadWindow.actions.at(-1).onclick()');
    const posts=calls.filter(c=>c.options.method==='POST');assert.equal(posts.length,1);
    assert.deepEqual(posts[0].options.body.getAll('files').map(f=>f.name),['contract.txt','photo.txt']);
    assert.equal(posts[0].options.body.get('document_id'),null);
  }
});


test('failed attachment retains every selected file including matching metadata for retry',async()=>{
  const h=harness(),calls=[];collectUploads(h);h.setDoc({...doc('existing'),files:[{id:'old',name:'old.txt'}]});
  h.c.fixtures=[new File(['first'],'same.txt',{lastModified:7}),new File(['other'],'same.txt',{lastModified:7})];
  let offline=true;
  h.setApi(async(url,options={})=>{if(options.method==='POST'){calls.push(options.body);if(offline)throw new Error('offline');return {...doc('existing'),files:[{id:'old'},{id:'one'},{id:'two'}]};}return {documents:[]};});
  h.run("openUpload('attachment',[fixtures[0]])");
  const input=descendants(h.run('uploadWindow.body'),n=>n.type==='file')[0];input.onchange({target:{files:[h.c.fixtures[1]]}});
  assert.match(h.run('uploadWindow.title'),/Добавить файлы/);
  const summary=descendants(h.run('uploadWindow.body'),n=>n.class==='upload-summary')[0];assert.match(summary.textContent,/В договоре: 1 · добавляем: 2/);
  await h.run('uploadWindow.actions.at(-1).onclick()');
  assert.equal(h.run('state.uploading'),false);assert.equal(h.run('uploadWindow.actions.at(-1).disabled'),false);
  assert.equal(descendants(h.run('uploadWindow.body'),n=>n.class==='upload-file').length,2);
  assert.match(uploadText(h.run('uploadWindow.body')),/проверьте список договоров/);
  offline=false;await h.run('uploadWindow.actions.at(-1).onclick()');
  assert.equal(h.run('state.current.id'),'existing');assert.equal(calls.length,2);
  for(const form of calls){assert.equal(form.get('document_id'),'existing');assert.equal(form.get('parent_id'),null);assert.equal(form.getAll('files').length,2);assert.deepEqual(await Promise.all(form.getAll('files').map(f=>f.text())),['first','other']);}
});

test('collector enforces contract count and upload bytes before POST',async()=>{
  for(const scenario of [
    {existing:11,files:[{name:'a.txt',size:10},{name:'b.txt',size:10}],message:/до 12 файлов/},
    {existing:0,files:[{name:'a.txt',size:26*1024*1024}],message:/больше 25/},
    {existing:1,files:[1,2,3,4].map(n=>({name:`${n}.txt`,size:21*1024*1024})),message:/80 МБ за одну загрузку/}
  ]){
    const h=harness();collectUploads(h);h.setDoc({...doc('existing'),files:Array.from({length:scenario.existing},(_,id)=>({id}))});h.c.fixtures=scenario.files;
    const calls=[];h.setApi(async(...args)=>calls.push(args));h.run("openUpload('attachment',fixtures)");
    await h.run('uploadWindow.actions.at(-1).onclick()');assert.equal(calls.length,0);
    assert.match(descendants(h.run('uploadWindow.body'),n=>n.class==='modal-error')[0].textContent,scenario.message);
  }
  const h=harness();h.run('state.health={limits:{max_request_mb:80}}');
  h.c.fixtures=[{name:'new.txt',size:1024}];assert.equal(h.run('uploadValidation(fixtures,{existingCount:11})'),null);
});

test('late confirmed collection preserves the newer document view',async()=>{
  const h=harness(),gate=deferred();collectUploads(h);h.setDoc(doc('A'));h.c.fixtures=[new File(['bundle'],'bundle.txt')];
  h.setApi(async(url,options={})=>options.method==='POST'?gate.promise:{documents:[]});
  h.run('uploadQuickFiles(fixtures)');const pending=h.run('uploadWindow.actions.at(-1).onclick()');
  h.setDoc(doc('B'));h.run('state.selectSequence++;closeModal()');gate.resolve(doc('created'));await pending;
  assert.equal(h.run('state.current.id'),'B');assert.equal(h.run('state.uploading'),false);
});


test('changing the selected contract files clears errors from the previous selection',async()=>{
  const h=harness(),posts=[];collectUploads(h);
  h.c.fixtures=[new File(['bad'],'invalid.exe')];
  h.setApi(async(url,options={})=>{if(options.method==='POST'){posts.push(options.body);return doc('recovered');}return {documents:[]};});
  h.run('uploadQuickFiles(fixtures)');
  await h.run('uploadWindow.actions.at(-1).onclick()');
  assert.equal(posts.length,0);
  assert.match(descendants(h.run('uploadWindow.body'),n=>n.class==='modal-error')[0].textContent,/invalid.exe/);
  descendants(h.run('uploadWindow.body'),n=>n['aria-label']==='Убрать invalid.exe')[0].onclick();
  const input=descendants(h.run('uploadWindow.body'),n=>n.type==='file')[0];
  input.onchange({target:{files:[new File(['valid'],'recovery.txt')]}});
  assert.equal(descendants(h.run('uploadWindow.body'),n=>n.class==='modal-error').length,0);
  assert.equal(posts.length,0);
  await h.run('uploadWindow.actions.at(-1).onclick()');
  assert.equal(posts.length,1);assert.equal(posts[0].getAll('files')[0].name,'recovery.txt');
});


function viewerHarness(files){
  const h=harness();
  for(const [,id] of fs.readFileSync(path.join(root,'app/static/index.html'),'utf8').matchAll(/\bid="([^"]+)"/g))if(!h.elements.has(id))h.elements.set(id,h.element('div',{id}));
  h.c.document.addEventListener=()=>{};h.c.window.addEventListener=()=>{};
  h.run('bindEvents();persistView=originalPersistView;globalThis.originalShowWorkspacePane=showWorkspacePane;showWorkspacePane=()=>{};');
  const spans=files.flatMap(file=>Array.from({length:Math.max(0,Number(file.pages)||0)},(_,i)=>({id:`${file.id}-${i+1}`,file_id:file.id,file_name:file.name,page:i+1,text:`${file.id} page ${i+1}`})));
  h.setDoc({...doc('bundle'),files,spans});h.run('renderViewer()');
  return h;
}
function viewerFile(id,pages,name=`${id}.pdf`){return {id,name,pages,parsed:true,mime:'application/pdf'};}
function clickViewer(h,id){h.elements.get(id).events.click();}

test('page buttons traverse every contract page across files in ingest order',()=>{
  for(const files of [
    Array.from({length:6},(_,i)=>viewerFile(`photo-${i+1}`,1,'same.jpg')),
    [viewerFile('pdf',4)],
    [viewerFile('pdf',2),viewerFile('annex',2),viewerFile('photo',1)]
  ]){
    const h=viewerHarness(files),expected=files.flatMap(f=>Array.from({length:f.pages},(_,i)=>[f.id,i+1]));
    for(let i=0;i<expected.length;i++){
      assert.equal(h.elements.get('page-counter').textContent,`${i+1} / ${expected.length}`);
      assert.deepEqual([h.run('state.fileId'),h.run('state.page')],expected[i]);
      assert.equal(h.elements.get('previous-page').disabled,i===0);
      assert.equal(h.elements.get('next-page').disabled,i===expected.length-1);
      const paper=descendants(h.elements.get('page-view'),n=>n.class==='document-readable')[0];
      assert.deepEqual([paper.dataset.fileId,paper.dataset.page],expected[i]);
      if(i<expected.length-1)clickViewer(h,'next-page');
    }
    for(let i=expected.length-2;i>=0;i--){clickViewer(h,'previous-page');assert.deepEqual([h.run('state.fileId'),h.run('state.page')],expected[i]);}
  }
});


test('file picker, citation, original mode and reload preserve local file-page identity',async()=>{
  const h=viewerHarness([viewerFile('first',2,'same.pdf'),viewerFile('second',3,'same.pdf')]);
  h.elements.get('viewer-file').events.change({target:{value:'second'}});
  assert.equal(h.elements.get('page-counter').textContent,'3 / 5');assert.equal(h.run('state.page'),1);
  h.run("openSources(['second-2'],{scroll:false})");
  assert.deepEqual([h.run('state.fileId'),h.run('state.page')],['second',2]);
  assert.equal(h.elements.get('page-counter').textContent,'4 / 5');
  assert.match(h.elements.get('viewer-page-location').textContent,/страница 2 из 3/);
  h.run("setViewerMode('original')");
  assert.equal(descendants(h.elements.get('page-view'),n=>n.tagName==='IMG')[0].src,'/api/documents/bundle/files/second/pages/2.png');
  assert.equal(h.elements.get('download-original').href,'/api/documents/bundle/files/second/original');
  h.c.reloadFixture=h.run('state.current');
  await h.run("selectDocument('bundle',{document:reloadFixture,restore:true});renderViewer()");
  assert.deepEqual([h.run('state.fileId'),h.run('state.page'),h.run('state.viewerMode')],['second',2,'original']);
  assert.equal(h.elements.get('page-counter').textContent,'4 / 5');
  const expanded={...h.c.reloadFixture,files:[...h.c.reloadFixture.files,viewerFile('appended',1)]};h.setDoc(expanded);h.run('renderViewer()');
  assert.deepEqual([h.run('state.fileId'),h.run('state.page')],['second',2]);assert.equal(h.elements.get('page-counter').textContent,'4 / 6');
  h.setDoc({...expanded,files:[expanded.files[0],viewerFile('second',1),expanded.files[2]]});h.run('renderViewer()');
  assert.deepEqual([h.run('state.fileId'),h.run('state.page')],['second',1]);assert.equal(h.elements.get('page-counter').textContent,'3 / 4');
});

test('unknown and unavailable files are selectable without inventing document pages',()=>{
  const files=[viewerFile('pending',0),viewerFile('first',2),viewerFile('unknown',undefined),viewerFile('last',1),viewerFile('failed',0)];
  const h=viewerHarness(files);
  assert.equal(h.elements.get('page-counter').textContent,'— / 3');
  assert.equal(h.elements.get('previous-page').disabled,true);assert.equal(h.elements.get('next-page').disabled,false);
  assert.equal(descendants(h.elements.get('page-view'),n=>n.class==='document-readable').length,0);
  clickViewer(h,'next-page');assert.deepEqual([h.run('state.fileId'),h.run('state.page')],['first',1]);
  clickViewer(h,'next-page');clickViewer(h,'next-page');assert.deepEqual([h.run('state.fileId'),h.run('state.page')],['last',1]);assert.equal(h.elements.get('page-counter').textContent,'3 / 3');
  h.elements.get('viewer-file').events.change({target:{value:'unknown'}});
  assert.equal(h.elements.get('page-counter').textContent,'— / 3');assert.match(h.elements.get('viewer-page-location').textContent,/страницы пока недоступны/);
  clickViewer(h,'previous-page');assert.deepEqual([h.run('state.fileId'),h.run('state.page')],['first',2]);
  h.elements.get('viewer-file').events.change({target:{value:'failed'}});assert.equal(h.elements.get('next-page').disabled,true);clickViewer(h,'previous-page');assert.deepEqual([h.run('state.fileId'),h.run('state.page')],['last',1]);
  for(const empty of [[],[viewerFile('pending',0)]]){const h=viewerHarness(empty);assert.equal(h.elements.get('page-counter').textContent,'—');assert.equal(h.elements.get('previous-page').disabled,true);assert.equal(h.elements.get('next-page').disabled,true);clickViewer(h,'next-page');assert.equal(h.run('state.page'),1);}
});


test('accepting appended files keeps the currently viewed file and local page',async()=>{
  const h=viewerHarness([viewerFile('first',2),viewerFile('second',3)]);
  h.run("openSources(['second-2'],{scroll:false});drafts.set(textDraft('notes'),'unsaved local notes',{schedule:false});drafts.set(textDraft('questions'),'pending question',{schedule:false});");
  h.c.appended={...h.run('state.current'),source_revision:2,files:[...h.run('state.current.files'),viewerFile('appendix',1)]};
  h.setApi(async()=>({documents:[h.c.appended]}));h.run('renderDocument=()=>renderViewer();');
  await h.run('acceptCreatedDocument(appended)');
  assert.deepEqual([h.run('state.fileId'),h.run('state.page')],['second',2]);
  assert.equal(h.elements.get('page-counter').textContent,'4 / 6');
  assert.equal(h.run("textDraft('notes').value"),'unsaved local notes');assert.equal(h.run("textDraft('questions').value"),'pending question');
  assert.equal(h.run("textDraft('notes').dirty&&textDraft('questions').dirty"),true);
});


test('a file that gains known pages refreshes the formerly unavailable viewer',()=>{
  const h=viewerHarness([viewerFile('pending',0)]);
  assert.equal(descendants(h.elements.get('page-view'),n=>n.class==='viewer-empty').length,1);
  h.setDoc({...doc('bundle'),files:[viewerFile('pending',1)]});h.run('renderViewer()');
  assert.equal(h.elements.get('page-counter').textContent,'1 / 1');
  assert.equal(descendants(h.elements.get('page-view'),n=>n.class==='document-readable').length,1);
  assert.equal(descendants(h.elements.get('page-view'),n=>n.class==='reading-text').length,0);
});


test('manual page navigation clears prior source context only when a destination exists',()=>{
  const files=[viewerFile('contract',3),viewerFile('appendix',1)];
  for(const [sourceId,control,target] of [
    ['contract-1','next-page',['contract',2]],
    ['contract-3','next-page',['appendix',1]],
    ['contract-2','previous-page',['contract',1]],
    ['appendix-1','previous-page',['contract',3]]
  ]){
    const h=viewerHarness(files);h.c.chosenSource=sourceId;h.run('openSources([chosenSource],{scroll:false})');
    assert.equal(descendants(h.elements.get('source-panel'),n=>n.class==='source-text').length,1);
    clickViewer(h,control);
    assert.deepEqual([h.run('state.fileId'),h.run('state.page')],target);
    assert.deepEqual(Array.from(h.run('state.sourceIds')),[]);
    assert.equal(descendants(h.elements.get('source-panel'),n=>n.class==='source-text').length,0);
    assert.equal(descendants(h.elements.get('source-panel'),n=>n.class==='source-placeholder').length,1);
  }
  for(const [sourceId,control,target] of [['contract-1','previous-page',['contract',1]],['appendix-1','next-page',['appendix',1]]]){
    const h=viewerHarness(files);h.c.chosenSource=sourceId;h.run('openSources([chosenSource],{scroll:false})');clickViewer(h,control);
    assert.deepEqual([h.run('state.fileId'),h.run('state.page')],target);
    assert.deepEqual(Array.from(h.run('state.sourceIds')),[sourceId]);
    assert.equal(descendants(h.elements.get('source-panel'),n=>n.class==='source-text').length,1);
  }
});


test('visible reanalysis waits for drafts and prevents duplicate requests from every entrypoint',async()=>{
  const h=viewerHarness([]),save=deferred(),analysis=deferred(),requests=[];
  const header=h.elements.get('reanalyze-document');assert.ok(header,'Document header exposes reanalysis');assert.equal(typeof header.events.click,'function');
  header.dataset.reanalyze='true';
  h.c.document.querySelectorAll=selector=>selector==='[data-reanalyze]'?[...new Set([...h.elements.values()].flatMap(element=>descendants(element,n=>n.dataset?.reanalyze!==undefined)))]:[];
  h.setDoc({...doc('A','old'),questions:['keep question']});
  h.run("drafts.set(textDraft('notes'),'latest note',{schedule:false});");
  h.setApi((url,options={})=>{requests.push({url,options});return options.method==='PATCH'?save.promise:analysis.promise;});
  const first=header.events.click();await turn();assert.equal(header.disabled,true);
  const second=header.events.click();
  h.run('openDocumentMenu()');
  const menu=descendants(h.elements.get('modal-content'),node=>node.tagName==='BUTTON'&&uploadText(node).includes('Повторить анализ'))[0];assert.equal(menu.disabled,true);menu.onclick();
  h.run("state.current.status='error';renderProgress()");
  const recovery=descendants(h.elements.get('progress-region'),node=>node.tagName==='BUTTON'&&uploadText(node).includes('Повторить анализ'))[0];assert.equal(recovery.disabled,true);const third=recovery.onclick();await turn();
  assert.equal(requests.filter(request=>request.options.method==='POST').length,0);
  save.resolve({...doc('A','latest note'),questions:['keep question'],edit_tokens:{...doc('A').edit_tokens,notes:'n1'}});await turn();
  assert.equal(requests.filter(request=>request.options.method==='POST').length,1);
  assert.equal(requests.at(-1).url,'/api/documents/A/analyse');
  analysis.resolve({...doc('A','latest note'),questions:['keep question'],status:'queued'});await Promise.all([first,second,third]);
  assert.equal(h.run('state.current.id'),'A');assert.equal(h.run('state.current.notes'),'latest note');assert.deepEqual(Array.from(h.run('state.current.questions')),['keep question']);
  assert.equal(header.disabled,true);
});


test('reanalysis rejects busy and simultaneous requests before sending another POST',async()=>{
  for(const status of ['queued','parsing','analyzing']){
    const h=harness(),requests=[];h.setDoc({...doc('A'),status});h.setApi(async(...request)=>{requests.push(request);return doc('A');});
    await h.run('reanalyze()');assert.equal(requests.length,0,status);
  }
  const h=harness(),gate=deferred(),requests=[];h.setDoc(doc('A'));h.setApi((...request)=>{requests.push(request);return gate.promise;});
  const first=h.run('reanalyze()'),second=h.run('reanalyze()');await turn();assert.equal(requests.length,1);
  gate.resolve({...doc('A'),status:'queued'});await Promise.all([first,second]);
});

test('failed note flush keeps local work and reanalysis becomes retryable',async()=>{
  const h=viewerHarness([]),requests=[];h.setDoc(doc('A','saved'));
  const header=h.elements.get('reanalyze-document');header.dataset.reanalyze='true';h.c.document.querySelectorAll=selector=>selector==='[data-reanalyze]'?[header]:[];
  h.run("drafts.set(textDraft('notes'),'unsaved note',{schedule:false});");
  h.setApi(async(url,options)=>{requests.push({url,options});throw new Error('note save failed');});
  await header.events.click();
  assert.equal(requests.length,1);assert.equal(requests[0].options.method,'PATCH');assert.equal(header.disabled,false);
  assert.equal(h.run('state.current.notes'),'saved');assert.equal(h.run("textDraft('notes').value"),'unsaved note');assert.equal(h.run("textDraft('notes').dirty"),true);
  h.setApi(async(url,options)=>{requests.push({url,options});return {...doc('A','unsaved note'),status:options.method==='POST'?'queued':'ready'};});
  await header.events.click();assert.equal(requests.filter(request=>request.options.method==='POST').length,1);assert.equal(h.run('state.current.notes'),'unsaved note');
});

test('failed reanalysis POST preserves the document and enables an explicit retry',async()=>{
  const h=viewerHarness([]),requests=[],messages=[];h.setDoc({...doc('A','keep note'),questions:['keep question']});
  const header=h.elements.get('reanalyze-document');header.dataset.reanalyze='true';h.c.document.querySelectorAll=selector=>selector==='[data-reanalyze]'?[header]:[];h.c.showMessage=message=>messages.push(message);h.run('toast=showMessage;');
  let offline=true;h.setApi(async(url,options)=>{requests.push({url,options});if(offline)throw new Error('analysis offline');return {...doc('A','keep note'),questions:['keep question'],status:'queued'};});
  await header.events.click();assert.equal(header.disabled,false);assert.equal(h.run('state.current.id'),'A');assert.equal(h.run('state.current.notes'),'keep note');assert.deepEqual(Array.from(h.run('state.current.questions')),['keep question']);assert.ok(messages.includes('analysis offline'));
  offline=false;await header.events.click();assert.equal(requests.length,2);assert.equal(h.run('state.current.status'),'queued');assert.equal(header.disabled,true);
});


test('source chips distinguish bundle files by their current names and preserve source order and navigation',()=>{
  const h=viewerHarness([viewerFile('a',2,'Договор.pdf'),viewerFile('b',2,'Приложение.pdf')]);
  h.run("state.current.spans.forEach(s=>{s.file_name='Устаревшее имя.pdf';});globalThis.chips=sourceChips(['b-2','a-1'])");
  const chips=descendants(h.run('chips'),n=>n.tagName==='BUTTON');
  assert.deepEqual(chips.map(n=>n.textContent),['Приложение.pdf · стр. 2','Договор.pdf · стр. 1']);
  for(const [i,fileId,page] of [[0,'b',2],[1,'a',1]]){
    assert.equal(chips[i]['aria-label'],chips[i].textContent);assert.equal(chips[i].title,chips[i].textContent);
    chips[i].onclick();assert.equal(h.run('state.fileId'),fileId);assert.equal(h.run('state.page'),page);
    assert.deepEqual(Array.from(h.run('state.sourceIds')),['b-2','a-1']);assert.equal(h.run('state.activeSourceId'),`${fileId}-${page}`);
  }
});

test('source chips keep one-file text compact and expose full clause and page context accessibly',()=>{
  const h=viewerHarness([viewerFile('a',1,'Договор.pdf')]);
  h.run("state.current.spans[0].clause='7.3';state.current.spans[0].geometry='page';globalThis.chips=sourceChips(['a-1'])");
  const chip=descendants(h.run('chips'),n=>n.tagName==='BUTTON')[0];
  assert.equal(chip.textContent,'п. 7.3 · стр. 1 · привязка к странице');
  assert.equal(chip['aria-label'],'Договор.pdf · п. 7.3 · стр. 1 · привязка к странице');assert.equal(chip.title,chip['aria-label']);
});

test('source chips disambiguate duplicate names by stable file ordinal without merging paragraph identities',()=>{
  const h=viewerHarness([viewerFile('a',1,'same.pdf'),viewerFile('b',1,'same.pdf')]);
  h.run("state.current.spans.push({...state.current.spans[0],id:'a-paragraph-2'});globalThis.chips=sourceChips(['b-1','a-paragraph-2','a-1','a-1','missing'])");
  const chips=descendants(h.run('chips'),n=>n.tagName==='BUTTON');
  assert.deepEqual(chips.map(n=>n.textContent),['same.pdf · Файл 2 · стр. 1','same.pdf · Файл 1 · стр. 1 · фрагмент 2','same.pdf · Файл 1 · стр. 1 · фрагмент 1']);
  for(const [i,id] of [[0,'b-1'],[1,'a-paragraph-2'],[2,'a-1']]){chips[i].onclick();assert.deepEqual(Array.from(h.run('state.sourceIds')),['b-1','a-paragraph-2','a-1']);assert.equal(h.run('state.activeSourceId'),id);}
});

test('source chips use span filename fallback and stable ordinals for files without any filename',()=>{
  const h=viewerHarness([viewerFile('a',1,''),viewerFile('b',1,''),viewerFile('c',1,'')]);
  h.run("state.current.spans[0].file_name='Из фрагмента.pdf';state.current.spans[1].file_name=null;delete state.current.spans[2].file_name;globalThis.chips=sourceChips(['c-1','a-1','b-1'])");
  const chips=descendants(h.run('chips'),n=>n.tagName==='BUTTON');
  assert.deepEqual(chips.map(n=>n.textContent),['Файл 3 · стр. 1','Из фрагмента.pdf · стр. 1','Файл 2 · стр. 1']);
  assert.ok(chips.every(n=>n['aria-label']===n.textContent&&n.title===n.textContent));
});

test('source chips do not invent file identities for unknown files or missing sources',()=>{
  const h=viewerHarness([viewerFile('a',1),viewerFile('b',1)]);
  h.run("state.current.spans.push({id:'unknown-named',file_id:'outside',file_name:'Внешний.pdf',page:3},{id:'unknown-unnamed',file_id:'outside-2',page:4});globalThis.chips=sourceChips(['missing','unknown-named','unknown-unnamed'])");
  const chips=descendants(h.run('chips'),n=>n.tagName==='BUTTON');
  assert.deepEqual(chips.map(n=>n.textContent),['Внешний.pdf · стр. 3','стр. 4']);
  assert.ok(chips.every(n=>n['aria-label']===n.textContent&&n.title===n.textContent));
});

test('source chips number colliding PDF paragraphs by document order across requested order and subsets',()=>{
  const h=viewerHarness([viewerFile('a',1,'Договор.pdf'),viewerFile('b',1,'Приложение.pdf')]);
  h.run("state.current.spans.push({...state.current.spans[0],id:'a-second'},{...state.current.spans[0],id:'a-third'})");
  for(const ids of [['a-third','a-1','a-third','missing'],['a-1','a-third'],['a-second','a-third']]){
    h.c.requestedIds=ids;const chips=descendants(h.run('sourceChips(requestedIds)'),n=>n.tagName==='BUTTON');
    const expected=[...new Set(ids)].filter(id=>id!=='missing');assert.equal(chips.length,expected.length);
    for(let i=0;i<chips.length;i++){
      const ordinal={'a-1':1,'a-second':2,'a-third':3}[expected[i]],label=`Договор.pdf · стр. 1 · фрагмент ${ordinal}`;
      assert.equal(chips[i].textContent,label);assert.equal(chips[i]['aria-label'],label);assert.equal(chips[i].title,label);
      chips[i].onclick();assert.deepEqual(Array.from(h.run('state.sourceIds')),expected);assert.equal(h.run('state.activeSourceId'),expected[i]);
    }
  }
});

test('source chips keep one-file Vision paragraph labels compact with stable fragment context',()=>{
  const h=viewerHarness([viewerFile('scan',2,'Скан.pdf')]);
  h.run("state.current.spans=state.current.spans.filter(s=>s.page===2);state.current.spans[0].geometry='page';state.current.spans.push({...state.current.spans[0],id:'scan-second'});globalThis.chips=sourceChips(['scan-second','scan-2'])");
  const chips=descendants(h.run('chips'),n=>n.tagName==='BUTTON');
  for(const [i,ordinal,id] of [[0,2,'scan-second'],[1,1,'scan-2']]){
    const location=`стр. 2 · привязка к странице · фрагмент ${ordinal}`;
    assert.equal(chips[i].textContent,location);assert.equal(chips[i]['aria-label'],`Скан.pdf · ${location}`);assert.equal(chips[i].title,chips[i]['aria-label']);
    chips[i].onclick();assert.deepEqual(Array.from(h.run('state.sourceIds')),['scan-second','scan-2']);assert.equal(h.run('state.activeSourceId'),id);assert.equal(h.run('state.page'),2);
  }
});

test('source chips add no fragment ordinal for distinct clauses or pages, repeated IDs or unknown files',()=>{
  const h=viewerHarness([viewerFile('a',2,'Договор.pdf')]);
  h.run("state.current.spans[0].clause='1';state.current.spans.push({...state.current.spans[0],id:'a-clause-2',clause:'2'},{id:'unknown-first',file_id:'outside',file_name:'Внешний.pdf',page:1},{id:'unknown-second',file_id:'outside',file_name:'Внешний.pdf',page:1})");
  for(const ids of [['a-1','a-clause-2','a-2'],['a-1','a-1'],['unknown-first','unknown-second']]){
    h.c.requestedIds=ids;const chips=descendants(h.run('sourceChips(requestedIds)'),n=>n.tagName==='BUTTON');
    assert.equal(chips.length,new Set(ids).size);assert.ok(chips.every(n=>!n.textContent.includes('фрагмент')&&!n['aria-label'].includes('фрагмент')));
  }
});

test('source chips render HTML-like long filenames as literal wrapping text',()=>{
  const name='<img src=x onerror=alert(1)>'+('ДлинноеИмя'.repeat(30))+'.pdf';
  const h=viewerHarness([viewerFile('a',1,name),viewerFile('b',1)]);
  h.run("globalThis.chips=sourceChips(['a-1'])");
  const chip=descendants(h.run('chips'),n=>n.tagName==='BUTTON')[0],label=descendants(chip,n=>n.class==='source-chip-label')[0];
  assert.ok(label);assert.equal(label.textContent,`${name} · стр. 1`);assert.equal(chip['aria-label'],label.textContent);assert.equal(chip.title,label.textContent);
  assert.equal(descendants(chip,n=>['IMG','SCRIPT'].includes(n.tagName)).length,0);
});


test('vision OCR sources expose page-only geometry without invented overlays',()=>{
  const h=viewerHarness([viewerFile('scan',1,'scan.jpg')]);
  h.c.visionSource={id:'vision-source',file_id:'scan',file_name:'scan.jpg',page:1,text:'1. Оклад 120 000 рублей',original_text:'1. Оклад 120 000 рублей',bbox:null,geometry:'page',method:'vision_ocr',quality:'normal',revision:1};
  h.run("state.current.spans=[visionSource];openSources(['vision-source'],{scroll:false});setViewerMode('original')");
  assert.match(h.run('sourceLabel(visionSource)'),/привязка к странице/i);
  assert.equal(descendants(h.elements.get('page-view'),n=>String(n.class||'').split(' ').includes('source-box')).length,0);
  assert.equal(descendants(h.elements.get('page-view'),n=>n.tagName==='IMG')[0].src,'/api/documents/bundle/files/scan/pages/1.png');
});


test('OCR setting visibly offers quality and speed and persists the selected engine',async()=>{
  const h=viewerHarness([]),requests=[];collectUploads(h);
  h.c.settingsFixture={provider:'openai',base_url:'http://127.0.0.1:8089/v1',model:'qwen-local',timeout:120,mode:'auto',ocr_engine:'tesseract'};
  h.c.healthFixture={mode:'auto',model_available:true,ocr:{available:true,languages:['rus','eng']},ocr_engine:'tesseract',ocr_tesseract_available:true};
  h.run('state.settings=settingsFixture;state.health=healthFixture;renderSettings()');
  const body=h.run('uploadWindow.body'),choice=descendants(body,n=>n.id==='settings-ocr-engine')[0];assert.ok(choice);
  assert.match(uploadText(choice),/Tesseract.*быстро/);assert.match(uploadText(choice),/Локальная модель.*медленнее/);
  choice.value='vision';descendants(body,n=>n.id==='settings-provider')[0].value='openai';descendants(body,n=>n.id==='settings-mode')[0].value='auto';
  h.setApi(async(url,options={})=>{if(options.method==='PATCH'){requests.push(options.body);return {...h.c.settingsFixture,...options.body};}return h.c.healthFixture;});
  await h.run('uploadWindow.actions.at(-1).onclick()');assert.equal(requests.length,1);assert.equal(requests[0].ocr_engine,'vision');
});


test('mixed OCR files and retained previous text have honest engine labels',()=>{
  const h=viewerHarness([viewerFile('mixed',2)]);
  h.c.mixedFile={...h.run('state.current.files[0]'),ocr_pages:[{page:1,engine:'vision',status:'success'},{page:2,engine:'tesseract',status:'fallback'}]};
  h.run('state.current.files=[mixedFile];globalThis.filesPanel=fileList()');
  assert.match(uploadText(h.run('filesPanel')),/локальная модель.*Tesseract/i);
  assert.match(h.run('ocrPageLabel(mixedFile,2)'),/Tesseract.*модель не использована/);
  h.run("mixedFile.ocr_last_attempt=[{page:1,status:'unresolved'}]");
  assert.match(h.run('ocrPageLabel(mixedFile,1)'),/предыдущий текст/i);
  h.run('filesPanel=fileList()');assert.match(uploadText(h.run('filesPanel')),/предыдущий текст/i);
});


test('manual file protection and failed updates never hide actual page OCR engines',()=>{
  const h=viewerHarness([]);
  h.c.manualMixed={ocr_manual_retained:true,ocr_pages:[{page:1,engine:'vision',status:'success'},{page:2,engine:'tesseract',status:'fallback'}]};
  assert.match(h.run('ocrPageLabel(manualMixed,1)'),/локальной моделью.*ручными исправлениями/);
  assert.match(h.run('ocrPageLabel(manualMixed,2)'),/Tesseract.*модель не использована.*ручными исправлениями/);
  assert.match(h.run('ocrFileLabel(manualMixed)'),/локальная модель.*Tesseract.*ручными исправлениями/i);
  h.run('manualMixed.ocr_last_attempt=[{page:2,status:"unresolved"}]');
  assert.match(h.run('ocrPageLabel(manualMixed,2)'),/Tesseract.*предыдущий текст/);
});


test('TK report lists every item, keeps partial risks visible and opens precise source page',()=>{
  const h=viewerHarness([viewerFile('first',1),viewerFile('annex',2)]);
  h.c.auditFixture={counts:{total:3,substantive:2,processed:1,unreviewed:1,conflicts:1,needs_documents:0},coverage:{all_chunks_reviewed:false},snapshot:{edition_date:'2026-09-01',assessment_date:'2026-10-22',currentness:'source_reported'},limitations:['Не исчерпывает весь ТК РФ'],items:[{id:'header',kind:'heading',label:'ОПЛАТА ТРУДА',text:'ОПЛАТА ТРУДА',status:'structural',source_ids:[]},{id:'partial',label:'Пункт7.3',text:'Полный исходный пункт',status:'unreviewed',has_possible_conflict:true,source_ids:['annex-page2'],assessments:[{status:'possible_conflict',explanation:'Возможен конфликт, нужна проверка исключений.',contract_quote:'Штраф удерживается',evidence:[{article:'137',title:'Ограничение удержаний',quote:'Удержания производятся только в случаях',url:'https://example.test/137'}]}]},{id:'checked',label:'Пункт8',text:'Условие',status:'no_conflict_found_in_reviewed_norms',source_ids:[],assessments:[]}]};
  h.run("state.current.spans=[{id:'annex-page2',file_id:'annex',file_name:'annex.pdf',page:2,text:'Штраф удерживается'}];state.current.clause_audit=auditFixture;globalThis.auditPanel=fakeNode('div');renderClauseAudit(auditPanel)");
  assert.equal(descendants(h.run('auditPanel'),n=>n.dataset?.auditItem).length,3);
  assert.match(uploadText(h.run('auditPanel')),/2026-09-01/);assert.match(uploadText(h.run('auditPanel')),/Источник сообщает редакцию/);
  const filter=descendants(h.run('auditPanel'),n=>n.tagName==='SELECT')[0];filter.onchange({target:{value:'conflicts'}});
  h.run("auditPanel=fakeNode('div');renderClauseAudit(auditPanel)");
  assert.equal(descendants(h.run('auditPanel'),n=>n.dataset?.auditItem).length,1);
  const chip=descendants(h.run('auditPanel'),n=>n.tagName==='BUTTON'&&String(n.class||'').includes('source-chip'))[0];chip.onclick();
  assert.equal(h.run('state.fileId'),'annex');assert.equal(h.run('state.page'),2);
});

test('TK initial, active and stale reports never claim completed checks',()=>{
  const h=viewerHarness([]);
  for(const [report,status,expected] of [[null,'ready',/Пункты ещё не проверены/],[null,'analyzing',/Проверка выполняется/],[{stale:true,counts:{},items:[]},'ready',/Предыдущая проверка устарела/]]){
    h.c.report=report;h.c.auditStatus=status;h.run("state.current.clause_audit=report;state.current.status=auditStatus;globalThis.auditPanel=fakeNode('div');renderClauseAudit(auditPanel)");assert.match(uploadText(h.run('auditPanel')),expected);
  }
});


test('summary exposes possible TK conflicts and opens their filter without hiding partial checks',()=>{
  const h=viewerHarness([]);h.run("state.current.clause_audit={counts:{conflicts:3,processed:42,substantive:48,unreviewed:6}};globalThis.summaryPanel=fakeNode('div');setTab=id=>{state.tab=id;};renderSummary(summaryPanel)");
  const link=descendants(h.run('summaryPanel'),n=>n.tagName==='BUTTON'&&String(n.class||'').includes('audit-summary-link'))[0];
  assert.match(uploadText(link),/3 возможных противоречий.*42\/48.*не проверено: 6/);
  link.onclick();assert.equal(h.run('state.tab'),'tk');assert.equal(h.run('auditFilter'),'conflicts');
});


test('compact document actions jump preserves source, viewer position and dirty drafts',()=>{
  const h=viewerHarness([viewerFile('scan',2)]),scrolls=[],focuses=[];
  const control=h.elements.get('show-document-actions');assert.ok(control,'Native action button is present in the pane switch');
  let compact=true;h.c.window.matchMedia=()=>({matches:compact});
  h.elements.get('context-toggle').focus=options=>focuses.push(options);h.c.requestAnimationFrame=fn=>fn();h.run('showWorkspacePane=originalShowWorkspacePane');
  const viewer=h.elements.get('viewer-scroll');viewer.scrollTop=237;viewer.scrollLeft=19;
  h.run("bindSimpleNavigation();navigationState.pane='analysis';syncWorkspaceLayout();state.fileId='scan';state.page=2;state.zoom=1.5;state.sourceIds=['scan-2'];drafts.set(textDraft('notes'),'unsaved note',{schedule:false});");
  assert.equal(control.hidden,true);
  h.run("navigationState.pane='document';syncWorkspaceLayout()");assert.equal(control.hidden,false);
  control.events.click();assert.equal(scrolls.length,0,'main header scrolling is replaced by sidebar reveal');assert.equal(focuses[0].preventScroll,true);assert.equal(h.run('navigationState.sidebarOpen'),true);
  assert.equal(h.run('navigationState.pane'),'analysis');assert.equal(h.run('state.fileId'),'scan');assert.equal(h.run('state.page'),2);assert.equal(h.run('state.zoom'),1.5);assert.deepEqual(Array.from(h.run('state.sourceIds')),['scan-2']);
  assert.equal(viewer.scrollTop,237);assert.equal(viewer.scrollLeft,19);assert.equal(h.run("textDraft('notes').value"),'unsaved note');assert.equal(h.run("textDraft('notes').dirty"),true);
  compact=false;h.run('syncWorkspaceLayout()');assert.equal(control.hidden,true);control.events.click();assert.equal(scrolls.length,0);
  compact=true;h.run("navigationState.pane='analysis';syncWorkspaceLayout()");control.events.click();assert.equal(scrolls.length,0);
});


test('known source and document requirements without assessments remain in incomplete filter',()=>{
  const h=viewerHarness([]);h.c.requirements=[{id:'tail',label:'Пункт2',text:'Работодатель не',status:'needs_source_confirmation',assessment_complete:false,source_ids:[],assessments:[]},{id:'act',label:'Пункт1',text:'Нужен акт',status:'needs_documents',assessment_complete:false,source_ids:[],assessments:[]}];
  h.run("state.current.clause_audit={counts:{unreviewed:2},items:requirements};auditFilter='unreviewed';globalThis.auditPanel=fakeNode('div');renderClauseAudit(auditPanel)");
  assert.equal(descendants(h.run('auditPanel'),n=>n.dataset?.auditItem).length,2);
  h.run("auditFilter='needs_source_confirmation';auditPanel=fakeNode('div');renderClauseAudit(auditPanel)");assert.equal(descendants(h.run('auditPanel'),n=>n.dataset?.auditItem).length,1);
});

test('explicit action focus and jump supersede pending pane and source scroll without clearing selection',()=>{
  const h=viewerHarness([viewerFile('scan',2)]),frames=[],timers=[],scrolls=[],focuses=[];
  h.c.window.matchMedia=()=>({matches:true});h.c.requestAnimationFrame=fn=>frames.push(fn);h.c.setTimeout=fn=>{timers.push(fn);return timers.length;};
  h.elements.get('workspace-switch').scrollIntoView=()=>scrolls.push('pane');h.elements.get('document-title').scrollIntoView=()=>scrolls.push('header');h.elements.get('context-toggle').focus=()=>focuses.push('actions');h.elements.get('viewer-mode-text').focus=()=>focuses.push('viewer');
  h.elements.get('page-view').querySelector=()=>({scrollIntoView:()=>scrolls.push('source')});h.elements.get('viewer-scroll').scrollTop=93;h.elements.get('viewer-scroll').scrollLeft=60;
  h.run("showWorkspacePane=originalShowWorkspacePane;bindSimpleNavigation();openSources(['scan-2']);showWorkspacePane('document',{focus:true})");
  const actions=h.elements.get('show-document-actions');actions.events.focus();
  while(frames.length)frames.shift()();assert.deepEqual(focuses,[]);assert.deepEqual(scrolls,[]);
  actions.events.click();while(timers.length)timers.shift()();
  assert.deepEqual(scrolls,[]);assert.deepEqual(focuses,['actions']);assert.equal(h.run('navigationState.sidebarOpen'),true);assert.equal(h.run('navigationState.pane'),'analysis');assert.deepEqual(Array.from(h.run('state.sourceIds')),['scan-2']);assert.equal(h.run('state.page'),2);assert.equal(h.elements.get('viewer-scroll').scrollTop,93);assert.equal(h.elements.get('viewer-scroll').scrollLeft,60);
  // A later quote selection owns the next scroll, even when selecting the same source.
  h.run("openSources(['scan-1']);openSources(['scan-1'])");while(frames.length)frames.shift()();while(timers.length)timers.shift()();
  assert.equal(scrolls.filter(value=>value==='source').length,1);assert.equal(scrolls.filter(value=>value==='pane').length,0,'source opening never scrolls navigation in hidden sidebar');assert.equal(h.run('state.page'),1);
});


test('cancel request and cancelling state disable duplicate stop and reanalysis until terminal polling',async()=>{
  const h=viewerHarness([viewerFile('f',1)]),gate=deferred(),requests=[],timers=[];
  h.setDoc({...doc('A','KEEP_NOTE'),status:'analyzing',questions:['KEEP_QUESTION'],clause_audit:{old:true}});
  h.run("drafts.set(textDraft('notes'),'DIRTY_NOTE',{schedule:false});");
  h.setApi((url,options={})=>{requests.push({url,options});return gate.promise;});
  h.c.setTimeout=fn=>{timers.push(fn);return timers.length;};h.run('schedulePoll=()=>{globalThis.pollRequested=true;};renderProgress()');
  const stop=descendants(h.elements.get('progress-region'),n=>n.tagName==='BUTTON'&&uploadText(n).trim()==='Остановить')[0];
  const first=stop.onclick();await turn();const second=h.run('cancelAnalysis()');
  assert.equal(requests.length,1);assert.equal(descendants(h.elements.get('progress-region'),n=>n.tagName==='BUTTON')[0].disabled,true);
  gate.resolve({...doc('A','KEEP_NOTE'),status:'cancelling',stage:'Останавливаем обработку; ожидаем завершения текущего запроса.',questions:['KEEP_QUESTION'],clause_audit:{old:true}});await Promise.all([first,second]);
  h.run('renderProgress()');assert.equal(h.run('reanalysisBusy()'),true);assert.equal(h.run('PROCESSING.has(state.current.status)'),true);assert.equal(h.run('pollRequested'),true);
  assert.match(uploadText(h.elements.get('progress-region')),/Останавливаем/);assert.doesNotMatch(uploadText(h.elements.get('progress-region')),/Обработка остановлена/);assert.equal(descendants(h.elements.get('progress-region'),n=>n.tagName==='BUTTON')[0].disabled,true);
  await h.run('reanalyze()');await h.run('cancelAnalysis()');assert.equal(requests.length,1);assert.equal(h.run("textDraft('notes').value"),'DIRTY_NOTE');assert.equal(h.run("textDraft('notes').dirty"),true);
  h.run("state.current.status='cancelled';renderProgress()");assert.equal(h.run('reanalysisBusy()'),false);assert.match(uploadText(h.elements.get('progress-region')),/Обработка остановлена/);
});

test('cancelling continues polling until terminal status and never enables actions early',async()=>{
  const h=viewerHarness([]),timers=[];h.setDoc({...doc('A'),status:'cancelling'});
  h.c.setTimeout=fn=>{timers.push(fn);return timers.length;};h.c.clearTimeout=()=>{};h.run('schedulePoll=originalSchedulePoll;');
  h.setApi(async()=>({data:{...doc('A'),status:'cancelling'},etag:null,notModified:false}));h.run('schedulePoll()');assert.equal(timers.length,1);
  await timers.shift()();assert.equal(timers.length,1);assert.equal(h.run('reanalysisBusy()'),true);
  h.setApi(async path=>path==='/api/documents'?{documents:[]}:{data:{...doc('A'),status:'cancelled'},etag:null,notModified:false});await timers.shift()();assert.equal(timers.length,0);assert.equal(h.run('reanalysisBusy()'),false);
});


test('TK norm source keeps official URL and offers only frozen HTTPS secondary publisher',()=>{
  const h=harness();h.setDoc(doc('publisher'));
  const secondary='https://publisher.example/saved-edition';
  for(const url of [secondary,null,'http://publisher.example/code','javascript:alert(1)','https://user:pass@publisher.example/code']){
    h.c.secondary=url;
    h.run("state.current.clause_audit={snapshot:{crosscheck:{url:secondary}},items:[{id:'i',label:'Пункт1',text:'Условие',status:'possible_conflict',assessments:[{status:'possible_conflict',explanation:'Оценка',contract_quote:'Условие',evidence:[{article:'137',title:'Удержания',quote:'Точная норма',url:'http://official.example/137'}]}]}]};globalThis.publisherPanel=fakeNode('div');renderClauseAudit(publisherPanel)");
    const links=descendants(h.run('publisherPanel'),n=>n.tagName==='A');
    assert.ok(links.some(n=>n.href==='http://official.example/137'));
    const backup=links.filter(n=>uploadText(n).includes('Другой издатель'));
    assert.equal(backup.length,url===secondary?1:0);
    if(url===secondary){assert.equal(backup[0].href,secondary);assert.match(uploadText(h.run('publisherPanel')),/В оглавлении выберите статью 137/);assert.match(uploadText(h.run('publisherPanel')),/не удостоверяет актуальность/);}
  }
});


test('TK condition candidates mark cited cards and keep separate full quotes without claiming applicability',()=>{
  const h=harness();h.setDoc(doc('conditions'));
  const shared={article:'80',paragraph_id:'P1',title:'Уведомление',quote:'Правило и условие в одном абзаце.',url:'https://example.test/80',sha256:'hash80'};
  const separate={article:'138',paragraph_id:'P2',title:'Удержания',quote:'Полный текст отдельного условия.',url:'https://example.test/138',sha256:'hash138'};
  h.c.conditionAssessment={status:'possible_conflict',explanation:'Конкретное пояснение',contract_quote:'Условие договора',evidence:[shared],exception_evidence:[{...shared,is_candidate:true,applicability:'not_established'}, {...separate,is_candidate:true,applicability:'not_established'}],exception_search_complete:false};
  h.run("state.current.clause_audit={items:[{id:'i',label:'Пункт1',text:'Условие договора',status:'possible_conflict',assessments:[conditionAssessment]}]};globalThis.conditionPanel=fakeNode('div');renderClauseAudit(conditionPanel)");
  const panel=h.run('conditionPanel'),quotes=descendants(panel,n=>n.tagName==='BLOCKQUOTE');
  assert.equal(quotes.filter(n=>uploadText(n).trim()===shared.quote).length,1);
  assert.equal(quotes.filter(n=>uploadText(n).trim()===separate.quote).length,1);
  assert.match(uploadText(panel),/Условия и возможные исключения/);
  assert.match(uploadText(panel),/не является исчерпывающим/);
  assert.ok(descendants(panel,n=>n.tagName==='DETAILS').some(n=>uploadText(n).includes(separate.quote)));
  assert.ok(descendants(panel,n=>n.tagName==='A').some(n=>n.href===separate.url));
  h.run("delete conditionAssessment.exception_evidence;delete conditionAssessment.exception_search_complete;conditionPanel=fakeNode('div');renderClauseAudit(conditionPanel)");
  assert.match(uploadText(h.run('conditionPanel')),/не является исчерпывающим/);
});


test('archived TK assessments show canonical condition candidates with their own snapshot and legacy notice',()=>{
  const h=harness(),d=doc('archive');
  const same={article:'99',paragraph_id:'P12',title:'Прежние пределы',quote:'Сохранённое правило и исключение.',url:'https://old.example/99',sha256:'old99'};
  const separate={article:'138',paragraph_id:'P2',title:'Прежние удержания',quote:'Сохранённое отдельное условие.',url:'https://old.example/138',sha256:'old138'};
  const assessment={status:'possible_conflict',explanation:'Прежняя оценка',contract_quote:'Прежнее условие',evidence:[same],exception_evidence:[{...same,is_candidate:true},{...separate,is_candidate:true}],exception_search_complete:false};
  d.clause_audit={snapshot:{edition_date:'2026-09-01',crosscheck:{url:'https://current.example/code'}}};
  d.review_history=[{at:'2026-10-01',reason:'Текст изменён',clause_audit:{snapshot:{edition_date:'2025-09-01',assessment_date:'2026-10-01',crosscheck:{url:'https://old-publisher.example/code'}},items:[{label:'Прежний пункт',text:'Прежний текст',status:'possible_conflict',assessments:[assessment]}]}}];
  h.setDoc(d);h.run("globalThis.archivedPanel=fakeNode('div');renderReviewHistory(archivedPanel)");
  const panel=h.run('archivedPanel'),text=uploadText(panel),quotes=descendants(panel,n=>n.tagName==='BLOCKQUOTE');
  assert.match(text,/не является исчерпывающим/);
  assert.equal(quotes.filter(n=>uploadText(n).trim()===same.quote).length,1);
  assert.equal(quotes.filter(n=>uploadText(n).trim()===separate.quote).length,1);
  assert.match(text,/Редакция: 2025-09-01/);assert.doesNotMatch(text,/2026-09-01/);
  const links=descendants(panel,n=>n.tagName==='A');
  assert.ok(links.some(n=>n.href===separate.url));assert.ok(links.some(n=>n.href==='https://old-publisher.example/code'));
  assert.equal(links.some(n=>String(n.href).includes('current.example')),false);
  delete assessment.exception_evidence;delete assessment.exception_search_complete;
  h.setDoc(d);h.run("archivedPanel=fakeNode('div');renderReviewHistory(archivedPanel)");
  assert.match(uploadText(h.run('archivedPanel')),/не является исчерпывающим/);
});


function progressHarness(){
  const h=harness();
  for(const id of ['progress-region','reanalyze-document','document-title','document-notes'])h.elements.set(id,h.element(id==='document-notes'?'textarea':id==='reanalyze-document'?'button':'div',{id}));
  h.run("globalThis.clockNow=Date.parse('2026-10-23T00:00:01Z');Date.now=()=>clockNow;");
  h.setDoc({...doc('job'),run_id:'runA',status:'analyzing',stage:'Проверяем нормы',processing_started_at:'2026-10-23T00:00:00Z',progress:{done:3,total:42}});
  return h;
}
function progressStop(h){return descendants(h.elements.get('progress-region'),n=>n.tagName==='BUTTON'&&/Остановить|Останавливаем/.test(uploadText(n)))[0];}

test('progress timer and semantic polls keep the actual connected Stop control focused',()=>{
  const h=progressHarness();h.run("state.fileId='B';state.page=2;state.viewerMode='text';state.sourceIds=['source'];renderProgress()");
  const stop=progressStop(h);stop.focus();assert.equal(h.c.document.activeElement,stop);
  h.run('clockNow+=1200;renderProgress()');
  assert.equal(progressStop(h),stop);assert.equal(stop.isConnected,true);assert.equal(h.c.document.activeElement,stop);
  assert.match(uploadText(h.elements.get('progress-region')),/прошло 0:02/);
  h.run("state.current={...state.current,stage:'Проверяем следующий пакет',progress:{done:4,total:42}};renderProgress()");
  assert.equal(progressStop(h),stop);assert.equal(h.c.document.activeElement,stop);
  assert.match(uploadText(h.elements.get('progress-region')),/Успешно завершено шагов на этом этапе: 4 из 42/);
  assert.equal(h.run('state.fileId'),'B');assert.equal(h.run('state.page'),2);assert.equal(h.run('state.viewerMode'),'text');
});

test('cancelling hands focused Stop to a local status without stealing unrelated focus',()=>{
  const h=progressHarness();h.run('renderProgress()');const stop=progressStop(h);stop.focus();
  h.run("state.current={...state.current,status:'cancelling',stage:'Ожидаем текущий запрос'};renderProgress()");
  const status=h.c.document.activeElement;assert.ok(status);assert.equal(status.isConnected,true);assert.equal(stop.disabled,true);
  assert.ok(h.elements.get('progress-region').contains(status));assert.match(status.textContent,/Останавливаем|Ожидаем/);
  h.run('clockNow+=1200;renderProgress()');assert.equal(h.c.document.activeElement,status);
  const notes=h.elements.get('document-notes');notes.focus();h.run('clockNow+=1200;renderProgress()');assert.equal(h.c.document.activeElement,notes);
});

for(const status of ['partial','error','cancelled','ready'])test(`terminal ${status} hands only same-job region focus to an eligible action`,()=>{
  const h=progressHarness();h.run('renderProgress()');progressStop(h).focus();h.c.terminal=status;
  h.run("state.current={...state.current,status:terminal,analysis:{source_reading_complete:true,mode:'hybrid'}};renderProgress()");
  const focused=h.c.document.activeElement;assert.ok(focused);assert.equal(focused.isConnected,true);assert.equal(focused.disabled,false);
  assert.equal(focused.tagName,'BUTTON');
  if(status==='ready')assert.equal(focused,h.elements.get('reanalyze-document'));else assert.ok(h.elements.get('progress-region').contains(focused));
  const notes=h.elements.get('document-notes');notes.focus();h.run("state.current={...state.current,stage:'Обновлённое описание'};renderProgress()");assert.equal(h.c.document.activeElement,notes);
});

for(const change of ['document','run','selection'])test(`progress ${change} identity change never restores prior-job focus`,()=>{
  const h=progressHarness();h.run('renderProgress()');const old=progressStop(h);old.focus();
  if(change==='document')h.run("state.current={...state.current,id:'other'}");
  else if(change==='run')h.run("state.current={...state.current,run_id:'runB'}");
  else h.run('state.selectSequence++');
  h.run('renderProgress()');assert.equal(old.isConnected,false);assert.notEqual(h.c.document.activeElement,progressStop(h));
  h.run("state.current={...state.current,status:'partial'};renderProgress()");assert.equal(h.c.document.activeElement,null);
});


for(const kind of ['notes','source'])test(`progress semantic and terminal updates do not steal ${kind} focus`,()=>{
  const h=progressHarness();h.run('renderProgress()');
  const outside=kind==='notes'?h.elements.get('document-notes'):h.element('button',{id:'source-control'});outside.focus();
  h.run("clockNow+=1200;state.current={...state.current,progress:{done:4,total:42}};renderProgress()");assert.equal(h.c.document.activeElement,outside);
  h.run("state.current={...state.current,status:'cancelling'};renderProgress()");assert.equal(h.c.document.activeElement,outside);
  h.run("state.current={...state.current,status:'partial'};renderProgress()");assert.equal(h.c.document.activeElement,outside);
});

test('pending Stop request focuses status and a failed request keeps the existing job controls retryable',async()=>{
  const h=progressHarness(),request=deferred();h.setApi(()=>request.promise);h.run('renderProgress()');const stop=progressStop(h);stop.focus();
  const pending=h.run('cancelAnalysis()');assert.equal(stop.disabled,true);const status=h.c.document.activeElement;assert.ok(status);assert.notEqual(status,stop);assert.match(status.textContent,/Останавливаем/);
  request.reject(new Error('temporary failure'));await pending;
  assert.equal(progressStop(h),stop);assert.equal(stop.disabled,false);assert.equal(status.isConnected,true);assert.equal(h.c.document.activeElement,status);
  assert.equal(h.run('state.current.status'),'analyzing');
});


test('model timeout form accepts long local inference waits without changing the default',async()=>{
  for(const timeout of [1200,1800]){
    const h=viewerHarness([]),requests=[];collectUploads(h);
    h.run("state.settings={provider:'openai',base_url:'http://127.0.0.1:8089/v1',model:'synthetic-model',timeout:120,mode:'rules',ocr_engine:'tesseract'};state.health={mode:'rules',model_available:false};renderSettings()");
    const body=h.run('uploadWindow.body'),input=descendants(body,n=>n.id==='settings-timeout')[0];
    assert.equal(input.min,10);assert.equal(input.max,1800);assert.equal(input.value,120);
    assert.match(uploadText(body),/медленной локальной модели.*30 минут/);
    input.value=String(timeout);
    for(const [id,value] of [['settings-provider','openai'],['settings-mode','rules'],['settings-ocr-engine','tesseract']])descendants(body,n=>n.id===id)[0].value=value;
    h.setApi(async(url,options={})=>{if(options.method==='PATCH'){requests.push(options.body);return {...h.run('state.settings'),...options.body};}return {mode:'rules',model_available:false};});
    await h.run('uploadWindow.actions.at(-1).onclick()');
    assert.equal(requests.length,1);assert.equal(requests[0].timeout,timeout);assert.equal(h.run('state.settings.timeout'),timeout);
  }
});

test('model timeout form rejects invalid waits before saving',async()=>{
  for(const timeout of ['1801','-1','1200.5','']){
    const h=viewerHarness([]),requests=[];collectUploads(h);
    h.run("state.settings={provider:'openai',base_url:'http://127.0.0.1:8089/v1',model:'synthetic-model',timeout:120,mode:'rules',ocr_engine:'tesseract'};state.health={mode:'rules',model_available:false};renderSettings()");
    const body=h.run('uploadWindow.body');descendants(body,n=>n.id==='settings-timeout')[0].value=timeout;
    for(const [id,value] of [['settings-provider','openai'],['settings-mode','rules'],['settings-ocr-engine','tesseract']])descendants(body,n=>n.id===id)[0].value=value;
    h.setApi(async(url,options={})=>{requests.push({url,options});return {};});
    await h.run('uploadWindow.actions.at(-1).onclick()');
    assert.equal(requests.length,0);assert.equal(h.run('state.settings.timeout'),120);
    assert.match(uploadText(body),/целое число от 10 до 1800 секунд/);
  }
});


function conditionalPollHarness(){
  const h=harness(),timers=new Map();let nextTimer=0;
  h.elements.set('progress-region',h.element('div',{id:'progress-region'}));
  h.c.setTimeout=(fn,delay)=>{const id=++nextTimer;timers.set(id,{fn,delay});return id;};h.c.clearTimeout=id=>timers.delete(id);
  h.c.pollEffects={render:0,tokens:0,reconcile:0,announce:0,clear:0,notice:0,sidebar:0};
  h.run("schedulePoll=originalSchedulePoll;renderDocument=()=>pollEffects.render++;rememberDocumentTokens=()=>pollEffects.tokens++;reconcileDocumentDrafts=()=>{pollEffects.reconcile++;return false;};announce=()=>pollEffects.announce++;clearConnectionNotice=()=>pollEffects.clear++;showConnectionNotice=(message,retry)=>{pollEffects.notice++;globalThis.pollRetry=retry;};renderSidebar=()=>pollEffects.sidebar++;");
  h.setDoc({...doc('A'),status:'analyzing',run_id:'run-a'});h.c.pollEffects.tokens=0;
  async function fire(){const [id,timer]=timers.entries().next().value||[];assert.ok(timer,'scheduled poll');timers.delete(id);return timer.fn();}
  return {...h,timers,fire};
}

for(const variant of ['sol','primary','qwen','qwen_quality'])for(const update of ['replacement','source revision','notes','progress'])test(`focused ${variant} report poll class handles ${update} with real draft reconciliation`,async()=>{
  const tab=variant==='sol'?'sol':'tk';
  const h=conditionalPollHarness(),p=h.elements.get('inspector'),w=h.elements.get('workspace');w.append(p);
  const report=label=>({items:[{id:label,label:'Clause',text:label,status:'needs_documents'}]});
  const old={...doc('A'),status:'analyzing',run_id:'run-a',sol_report:{fresh:true,report_sha256:'a'.repeat(64),findings:[{id:'OLD',title:'OLD REPORT',status:'conditional_risk'}]},...(variant==='primary'?{clause_audit:report('OLD REPORT')}:{clause_audit_variants:{[variant]:report('OLD REPORT')}})};
  h.setDoc(old);h.c.reportTab=tab;
  h.c.reportNode=(tag,attrs={},children)=>{const n=h.element(tag,attrs,children);if(attrs.id)h.elements.set(attrs.id,n);if(n.tagName==='INPUT')n.setSelectionRange=function(start,end){this.selectionStart=start;this.selectionEnd=end;};return n;};
  h.run("node=(tag,attrs={},...children)=>reportNode(tag,attrs,children);reconcileDocumentDrafts=originalReconcileDocumentDrafts;rememberDocumentTokens=originalRememberDocumentTokens;rememberDocumentTokens(state.current);textDraft('notes');textDraft('questions');chatDraft();state.tab=reportTab;renderInspector=originalRenderInspector;renderInspector();renderDocument=options=>{globalThis.pollPreserved=options.preserveInspector;if(!options.preserveInspector)renderInspector();};");
  const inputId=tab==='sol'?'sol-finding-search':'audit-item-search',input=h.elements.get(inputId);
  input.oninput({target:{value:'REPORT'}});const search=h.elements.get(inputId);search.selectionStart=1;search.selectionEnd=4;search.focus();
  const identity=p.dataset.reportReadingIdentity;h.c.oldIdentity=identity;
  h.run("reportViews()[oldIdentity].anchor='OLD';reportViews()[oldIdentity].expanded=['OLD'];reportViews()[oldIdentity].filter='needs_documents';");
  p.scrollTop=125;w.scrollTop=250;
  let next={...old};
  if(update==='replacement')next=tab==='sol'?{...old,sol_report:{...old.sol_report,report_sha256:'b'.repeat(64),findings:[{id:'NEW',title:'NEW REPORT',status:'conditional_risk'}]}}:{...old,...(variant==='primary'?{clause_audit:report('NEW REPORT')}:{clause_audit_variants:{[variant]:report('NEW REPORT')}})};
  else if(update==='source revision')next={...old,source_revision:2,sol_report:{...old.sol_report,findings:[{id:'NEW',title:'NEW REPORT',status:'conditional_risk'}]},...(variant==='primary'?{clause_audit:report('NEW REPORT')}:{clause_audit_variants:{[variant]:report('NEW REPORT')}})};
  else if(update==='notes')next={...old,notes:'Updated saved notes',edit_tokens:{...old.edit_tokens,notes:'n1'}};
  else next={...old,analysis:{progress:2}};
  h.setApi(async()=>({data:next,etag:'updated',notModified:false}));h.run('schedulePoll()');await h.fire();
  const replaced=['replacement','source revision'].includes(update),current=h.elements.get(inputId);
  assert.equal(h.run('state.current'),next);assert.equal(h.run('pollPreserved'),!replaced);
  assert.equal(h.c.document.activeElement,current);assert.equal(current.selectionStart,1);assert.equal(current.selectionEnd,4);
  if(replaced){
    assert.notEqual(p.dataset.reportReadingIdentity,identity);assert.notEqual(current,search);assert.equal(current.value,'');
    assert.match(uploadText(p),/NEW REPORT/);assert.doesNotMatch(uploadText(p),/OLD REPORT/);
    assert.equal(h.run('reportViews()[$("inspector").dataset.reportReadingIdentity].anchor')??null,null);
    assert.equal(h.run('reportViews()[$("inspector").dataset.reportReadingIdentity].filter'),'all');
    assert.equal(p.scrollTop,0);assert.equal(w.scrollTop,0);
    if(tab==='sol')assert.equal(h.run('state.solReview.selected'),'NEW');
    else assert.deepEqual(Array.from(h.run('reportViews()[$("inspector").dataset.reportReadingIdentity].expanded')),[]);
  }else{
    assert.equal(current,search);assert.equal(current.value,'REPORT');assert.equal(p.dataset.reportReadingIdentity,identity);
    assert.equal(p.scrollTop,125);assert.equal(w.scrollTop,250);assert.equal(h.run('reportViews()[oldIdentity].anchor'),'OLD');
    if(update==='notes')assert.equal(h.run("textDraft('notes').value"),'Updated saved notes');
  }
});

for(const tab of ['notes','chat'])test(`semantic poll keeps focused dirty ${tab} input and caret`,async()=>{
  const h=conditionalPollHarness();h.run("reconcileDocumentDrafts=originalReconcileDocumentDrafts;rememberDocumentTokens=originalRememberDocumentTokens;rememberDocumentTokens(state.current);textDraft('notes');textDraft('questions');chatDraft();");h.c.inputTab=tab;
  h.run("state.tab=inputTab;globalThis.entry=inputTab==='chat'?chatDraft():textDraft('notes');drafts.set(entry,inputTab==='chat'?{...entry.value,question:'DIRTY TYPING'}:'DIRTY TYPING',{schedule:false});renderDocument=options=>{globalThis.pollPreserved=options.preserveInspector;if(!options.preserveInspector)$('inspector').replaceChildren();};");
  const input=h.element('textarea',{value:'DIRTY TYPING',selectionStart:2,selectionEnd:6});h.elements.get('inspector').append(input);h.elements.get('workspace').append(h.elements.get('inspector'));input.focus();
  h.setApi(async()=>({data:{...doc('A'),status:'analyzing',run_id:'run-a',analysis:{progress:3}},etag:'progress',notModified:false}));h.run('schedulePoll()');await h.fire();
  assert.equal(h.run('pollPreserved'),true);assert.equal(h.c.document.activeElement,input);assert.equal(input.isConnected,true);assert.equal(input.value,'DIRTY TYPING');assert.equal(input.selectionStart,2);assert.equal(input.selectionEnd,6);assert.equal(h.run('entry.dirty'),true);assert.equal(h.run("state.tab==='chat'?entry.value.question:entry.value"),'DIRTY TYPING');
});

test('running partial summaries show successive published fields and findings through document polls',async()=>{
  for(const status of ['parsing','analyzing']){
    const h=conditionalPollHarness(),responses=[];
    h.run("globalThis.summaryPanel=fakeNode('div');renderDocument=()=>{summaryPanel.replaceChildren();renderSummary(summaryPanel);};openSources=ids=>{globalThis.openedSources=ids;};");
    for(const [index,value] of ['Синтетическое условие А','Синтетическое условие Б'].entries()){
      const field={key:'synthetic',label:'Учебное условие',status:'found',value,source_ids:['synthetic-source']};
      responses.push({data:{...doc('A'),status,run_id:'run-a',spans:[{id:'synthetic-source',file_id:'synthetic-file',page:1,text:'Учебный источник'}],fields:[field],brief:{highlights:[field]},findings:[{id:'synthetic-finding',title:`Учебное замечание ${index+1}`,action:'Сверьте учебное условие',status:'open',severity:'medium'}],analysis:{summary_partial:true,general_analysis_complete:index===1,legal_review_pending:true,summary_updated_at:`2026-10-26T10:0${index}:00Z`,summary_windows_done:index+1,summary_windows_total:3}},etag:`"partial-${index}"`,notModified:false});
    }
    responses.push({data:{...responses[1].data,status:'ready',analysis:{mode:'rules'}},etag:'"finished"',notModified:false});
    h.setApi(async path=>path==='/api/documents'?{documents:[]}:responses.shift());h.run('schedulePoll()');
    await h.fire();
    let panel=h.run('summaryPanel'),text=uploadText(panel);
    assert.match(text,/Предварительная сводка/);assert.match(text,/по мере проверки фрагментов/);
    assert.match(text,/Синтетическое условие А/);assert.match(text,/Учебное замечание 1/);
    assert.equal(descendants(panel,n=>n.class==='badge warning'&&uploadText(n)==='Предварительная сводка').length,1);
    assert.equal(descendants(panel,n=>n.tagName==='TIME')[0].datetime,'2026-10-26T10:00:00Z');
    await h.fire();panel=h.run('summaryPanel');text=uploadText(panel);
    assert.match(text,/Синтетическое условие Б/);assert.match(text,/Учебное замечание 2/);assert.doesNotMatch(text,/Синтетическое условие А|Учебное замечание 1/);
    assert.match(text,/Общая часть готова; проверка по ТК продолжается/);assert.match(text,/2 из 3/);
    assert.equal(descendants(panel,n=>n.tagName==='TIME')[0].datetime,'2026-10-26T10:01:00Z');
    const fieldButton=descendants(panel,n=>n.tagName==='BUTTON'&&uploadText(n).includes('Синтетическое условие Б'))[0];
    assert.ok(fieldButton);fieldButton.onclick();assert.deepEqual(Array.from(h.run('openedSources')),['synthetic-source']);
    h.run('summaryPanel.replaceChildren();renderSummary(summaryPanel)');
    assert.equal(descendants(h.run('summaryPanel'),n=>n.tagName==='TIME')[0].datetime,'2026-10-26T10:01:00Z');
    await h.fire();text=uploadText(h.run('summaryPanel'));
    assert.doesNotMatch(text,/Предварительная сводка|проверка по ТК продолжается|Сводка обновлена/);
    assert.match(text,/Синтетическое условие Б/);assert.equal(h.timers.size,0);
  }
});

test('stopped partial summaries retain unfinished warnings without live promises or green completion',()=>{
  for(const status of ['error','cancelled','cancelling','partial']){
    const h=harness();h.setDoc({...doc('stopped'),status,fields:[{key:'synthetic',label:'Учебное условие',status:'found',value:'Сохранённое учебное значение'}],findings:[{id:'synthetic',title:'Учебное замечание',status:'resolved'}],analysis:{summary_partial:true,general_analysis_complete:true,legal_review_pending:true,summary_updated_at:'2026-10-26T10:01:00Z'}});
    h.run("globalThis.summaryPanel=fakeNode('div');renderSummary(summaryPanel)");
    const panel=h.run('summaryPanel'),text=uploadText(panel);
    assert.match(text,/Предварительная сводка/);assert.match(text,/Разбор не завершён/);assert.match(text,/Сохранённое учебное значение/);
    assert.doesNotMatch(text,/проверка по ТК продолжается|обновляется по мере|По всем замечаниям записаны ваши решения/);
    assert.equal(descendants(panel,n=>n.class==='summary-reviewed').length,0);
    assert.equal(descendants(panel,n=>n.tagName==='TIME')[0].datetime,'2026-10-26T10:01:00Z');
  }
});

test('saved reports without partial metadata keep their normal summary and decisions',()=>{
  for(const analysis of [undefined,{mode:'rules',summary_partial:false}]){
    const h=harness();h.setDoc({...doc('saved'),analysis,fields:[{key:'synthetic',label:'Учебное условие',status:'found',value:'Готовое учебное значение'}],findings:[{id:'synthetic',title:'Учебное замечание',status:'resolved'}]});
    h.run("globalThis.summaryPanel=fakeNode('div');renderSummary(summaryPanel)");
    const text=uploadText(h.run('summaryPanel'));
    assert.match(text,/Главное за минуту/);assert.match(text,/Готовое учебное значение/);assert.match(text,/По всем базовым замечаниям записаны ваши решения/);
    assert.doesNotMatch(text,/Предварительная сводка|Разбор не завершён|Сводка обновлена/);
  }
});

test('api conditional metadata handles 304 before JSON parsing and keeps ordinary calls unchanged',async()=>{
  const h=harness(),requests=[];let parsed=0;
  h.c.fetch=async(path,options)=>{requests.push(options);return {status:304,ok:false,headers:{get:key=>key==='etag'?'"same"':'application/json'},json:async()=>{parsed++;throw new Error('304 must not parse');}};};
  h.run('api=originalApi');
  const result=await h.run(`api('/api/documents/A',{documentPoll:{etag:'"prior"'}})`);
  assert.equal(result.notModified,true);assert.equal(result.etag,'"same"');assert.equal(parsed,0);
  assert.equal(requests[0].headers['If-None-Match'],'"prior"');
  await assert.rejects(h.run("api('/api/documents/A')"));assert.equal(requests[1].headers['If-None-Match'],undefined);
  h.c.fetch=async()=>({status:200,ok:true,headers:{get:key=>key==='content-type'?'application/json':null},json:async()=>({plain:true})});
  assert.equal((await h.run("api('/ordinary')")).plain,true);
  const untagged=await h.run("api('/api/documents/A',{documentPoll:{}})");assert.equal(untagged.data.plain,true);assert.equal(untagged.etag,null);
});

test('unchanged poll preserves document drafts focus and DOM while recovering connection and rescheduling',async()=>{
  const h=conditionalPollHarness(),calls=[];const stop=h.element('button',{type:'button'});stop.focus();
  h.c.stopFixture=stop;h.run("state.current.notes='LOCAL DRAFT';globalThis.previousPollDocument=state.current;");
  h.setApi(async(path,options)=>{calls.push(options);return calls.length===1?{data:{...doc('A','SERVER'),status:'analyzing',run_id:'run-a'},etag:'"accepted"',notModified:false}:{notModified:true,etag:'"accepted"'};});
  h.run('schedulePoll()');await h.fire();h.c.pollEffects.render=0;h.c.pollEffects.tokens=0;h.c.pollEffects.reconcile=0;h.run("state.current.notes='DIRTY DRAFT';globalThis.previousPollDocument=state.current;");
  await h.fire();
  assert.equal(h.run('state.current===previousPollDocument'),true);assert.equal(h.run('state.current.notes'),'DIRTY DRAFT');assert.equal(h.c.document.activeElement,stop);
  assert.equal(h.c.pollEffects.render,0);assert.equal(h.c.pollEffects.tokens,0);assert.equal(h.c.pollEffects.reconcile,0);assert.equal(h.c.pollEffects.announce,0);
  assert.equal(calls[1].documentPoll.etag,'"accepted"');assert.equal(h.timers.size,1);assert.ok(h.c.pollEffects.clear>=2);
});

for(const response of ['200','304','error'])test(`stale ${response} from A-B-A selection cannot mutate state tag notices or timers`,async()=>{
  const h=conditionalPollHarness(),gate=deferred();h.setApi(()=>gate.promise);h.run('schedulePoll()');const pending=h.fire();
  h.setDoc({...doc('B'),status:'analyzing',run_id:'run-b'});h.run('state.selectSequence++;schedulePoll()');
  h.setDoc({...doc('A','NEW_A'),status:'analyzing',run_id:'run-a'});h.run('state.selectSequence++;schedulePoll()');const timer=h.run('state.poll');
  if(response==='error')gate.reject(new Error('OLD_ERROR'));else gate.resolve(response==='304'?{notModified:true,etag:'"old"'}:{data:{...doc('A','OLD_A'),status:'partial',run_id:'run-a'},etag:'"old"',notModified:false});
  await pending;assert.equal(h.run('state.current.notes'),'NEW_A');assert.equal(h.run('state.poll'),timer);assert.equal(h.timers.size,1);
  assert.equal(h.c.pollEffects.render,0);assert.equal(h.c.pollEffects.clear,0);assert.equal(h.c.pollEffects.notice,0);assert.equal(h.c.pollEffects.announce,0);assert.equal(h.run('documentPolling.etag'),null);
});

for(const response of ['200','304','error'])test(`stale ${response} from old run cannot replace current run or its timer`,async()=>{
  const h=conditionalPollHarness(),gate=deferred();h.setApi(()=>gate.promise);h.run('schedulePoll()');const pending=h.fire();
  h.setDoc({...doc('A','NEW_RUN'),status:'analyzing',run_id:'run-b'});h.run('schedulePoll()');const timer=h.run('state.poll');
  if(response==='error')gate.reject(new Error('OLD_ERROR'));else gate.resolve(response==='304'?{notModified:true,etag:'"old"'}:{data:{...doc('A','OLD_RUN'),status:'partial',run_id:'run-a'},etag:'"old"',notModified:false});
  await pending;assert.equal(h.run('state.current.run_id'),'run-b');assert.equal(h.run('state.current.notes'),'NEW_RUN');assert.equal(h.run('state.poll'),timer);assert.equal(h.timers.size,1);assert.equal(h.c.pollEffects.notice,0);assert.equal(h.c.pollEffects.render,0);assert.equal(h.run('documentPolling.etag'),null);
});

test('current 200 can advance external run and untagged fallback clears the next validator',async()=>{
  const h=conditionalPollHarness(),seen=[];let count=0;
  h.setApi(async(path,options)=>{seen.push(options);return {data:{...doc('A'),status:'analyzing',run_id:'run-b'},etag:++count===1?'"new-run"':null,notModified:false};});
  h.run('schedulePoll()');await h.fire();assert.equal(h.run('state.current.run_id'),'run-b');await h.fire();await h.fire();
  assert.equal(seen[1].documentPoll.etag,'"new-run"');assert.equal(seen[2].documentPoll.etag,null);assert.equal(h.c.pollEffects.render,3);
});

test('error retry lease cannot reschedule after navigation while current 304 recovers normally',async()=>{
  const h=conditionalPollHarness();let count=0;
  h.setApi(async()=>{if(++count===1)throw new Error('temporary');return {notModified:true,etag:'"known"'};});
  h.run('schedulePoll()');await h.fire();const retry=h.c.pollRetry;assert.equal(h.c.pollEffects.notice,1);
  retry();await h.fire();assert.equal(h.c.pollEffects.clear,1);assert.equal(h.timers.size,1);
  h.setDoc({...doc('B'),status:'analyzing',run_id:'run-b'});h.run('state.selectSequence++;schedulePoll()');const timer=h.run('state.poll');retry();assert.equal(h.run('state.poll'),timer);assert.equal(h.timers.size,1);
});

test('late terminal list refresh cannot steal a newer poll or announce the prior document',async()=>{
  const h=conditionalPollHarness(),list=deferred();h.setApi(async path=>path==='/api/documents'?list.promise:{data:{...doc('A'),status:'partial',run_id:'run-a'},etag:'"terminal"',notModified:false});
  h.run('schedulePoll()');const pending=h.fire();await turn();
  h.setDoc({...doc('B'),status:'analyzing',run_id:'run-b'});h.run('state.selectSequence++;schedulePoll()');const timer=h.run('state.poll');
  list.resolve({documents:[doc('OLD_LIST')]});await pending;
  assert.equal(h.run('state.current.id'),'B');assert.equal(h.run('state.poll'),timer);assert.equal(h.timers.size,1);assert.equal(h.c.pollEffects.sidebar,0);assert.equal(h.c.pollEffects.announce,0);
});


test('terminal list failure retry remains usable only while the accepted terminal owner is current',async()=>{
  const h=conditionalPollHarness();let listCalls=0;
  h.setApi(async path=>{if(path==='/api/documents'){if(++listCalls===1)throw new Error('list unavailable');return {documents:[doc('LIST')]};}return {data:{...doc('A'),status:'partial',run_id:'run-a'},etag:'"terminal"',notModified:false};});
  h.run('schedulePoll()');await h.fire();assert.equal(h.timers.size,0);assert.equal(h.c.pollEffects.announce,1);const retry=h.c.pollRetry;
  await retry();assert.equal(listCalls,2);assert.equal(h.c.pollEffects.sidebar,1);assert.equal(h.run('state.documents[0].id'),'LIST');
  h.setDoc({...doc('B'),status:'analyzing',run_id:'run-b'});h.run('state.selectSequence++;schedulePoll()');const timer=h.run('state.poll');await retry();assert.equal(listCalls,2);assert.equal(h.run('state.poll'),timer);
});


for(const response of ['200','304','error'])test(`same-run cancellation supersedes an old ${response} poll lease`,async()=>{
  const h=conditionalPollHarness(),gate=deferred();h.setApi(()=>gate.promise);h.run('schedulePoll()');const pending=h.fire();
  h.setDoc({...doc('A'),status:'cancelling',run_id:'run-a'});h.run('schedulePoll()');const timer=h.run('state.poll');
  if(response==='error')gate.reject(new Error('OLD_ERROR'));else gate.resolve(response==='304'?{notModified:true,etag:'"old"'}:{data:{...doc('A'),status:'analyzing',run_id:'run-a'},etag:'"old"',notModified:false});
  await pending;assert.equal(h.run('state.current.status'),'cancelling');assert.equal(h.run('state.poll'),timer);assert.equal(h.timers.size,1);assert.equal(h.run('documentPolling.etag'),null);assert.equal(h.c.pollEffects.notice,0);assert.equal(h.c.pollEffects.render,0);
});


for(const adoption of ['refreshAfterConflict','saveDocumentText'])for(const [timing,response] of [['before timer','unrequested payload'],['in flight','200'],['in flight','304'],['in flight','error']])test(`non-poll ${adoption} new run ${timing} re-arms once and ignores old ${response}`,async()=>{
  const h=conditionalPollHarness(),gate=deferred(),seen=[];let pollCalls=0;
  h.setApi(async(path,options)=>{
    if(options?.documentPoll){seen.push(options.documentPoll.etag);if(++pollCalls===1&&timing==='in flight')return gate.promise;return {data:{...doc('A','FRESH'),status:'analyzing',run_id:'run-b'},etag:'"fresh"',notModified:false};}
    return {...doc('A','ADOPTED'),status:'analyzing',run_id:'run-b'};
  });
  h.run("reviewTokens.set('/api/documents/A',{notes:'n0'});schedulePoll()");
  const pending=timing==='in flight'?h.fire():null;if(pending)await turn();
  if(adoption==='refreshAfterConflict')await h.run("refreshAfterConflict('A',state.selectSequence)");
  else{h.c.adoptionButton=h.element('button');await h.run("saveDocumentText({notes:'ADOPTED'},adoptionButton)");}
  assert.equal(h.run('state.current.run_id'),'run-b');h.c.pollEffects.render=0;h.c.pollEffects.tokens=0;h.c.pollEffects.reconcile=0;
  if(pending){
    if(response==='error')gate.reject(new Error('OLD_RUN_ERROR'));else gate.resolve(response==='304'?{notModified:true,etag:'"old"'}:{data:{...doc('A','OLD'),status:'partial',run_id:'run-a'},etag:'"old"',notModified:false});
    await pending;
  }else await h.fire();
  assert.equal(h.timers.size,1);assert.equal(h.run('state.current.notes'),'ADOPTED');assert.equal(h.run('documentPolling.etag'),null);
  assert.equal(h.c.pollEffects.render,0);assert.equal(h.c.pollEffects.tokens,0);assert.equal(h.c.pollEffects.reconcile,0);assert.equal(h.c.pollEffects.notice,0);assert.equal(h.c.pollEffects.announce,0);
  await h.fire();assert.equal(h.run('state.current.notes'),'FRESH');assert.equal(h.timers.size,1);assert.equal(seen.at(-1),null);
});

for(const outsider of ['new generation','new selection','different document','terminal'])test(`old run callback never re-arms or steals timer for ${outsider}`,async()=>{
  const h=conditionalPollHarness(),gate=deferred();h.setApi(()=>gate.promise);h.run('schedulePoll()');const pending=h.fire();
  h.setDoc({...doc(outsider==='different document'?'B':'A','OUTSIDER'),status:outsider==='terminal'?'partial':'analyzing',run_id:'run-b'});
  if(outsider==='new selection'||outsider==='different document')h.run('state.selectSequence++;schedulePoll()');
  else if(outsider==='new generation')h.run('schedulePoll()');
  const before=h.run('state.poll'),count=h.timers.size;
  gate.resolve({notModified:true,etag:'"old"'});await pending;
  assert.equal(h.timers.size,count);assert.equal(h.run('state.poll'),before);assert.equal(h.run('state.current.notes'),'OUTSIDER');assert.equal(h.run('documentPolling.etag'),null);
});


for(const retry of ['timer','button'])test(`delayed error ${retry} re-arms a non-poll adopted run without applying old error`,async()=>{
  const h=conditionalPollHarness();let polls=0;
  h.setApi(async(path,options)=>{if(!options?.documentPoll)return {...doc('A','ADOPTED'),status:'analyzing',run_id:'run-b'};if(++polls===1)throw new Error('temporary');return {data:{...doc('A','FRESH'),status:'analyzing',run_id:'run-b'},etag:'"fresh"',notModified:false};});
  h.run('schedulePoll()');await h.fire();const oldRetry=h.c.pollRetry;
  await h.run("refreshAfterConflict('A',state.selectSequence)");h.c.pollEffects.render=0;
  if(retry==='button')oldRetry();else await h.fire();
  assert.equal(h.timers.size,1);assert.equal(h.run('state.current.notes'),'ADOPTED');const timer=h.run('state.poll');oldRetry();assert.equal(h.run('state.poll'),timer);
  await h.fire();assert.equal(polls,2);assert.equal(h.run('state.current.notes'),'FRESH');assert.equal(h.timers.size,1);
});

for(const outcome of ['success','error'])test(`delayed terminal-list ${outcome} re-arms adopted active run without prior announcement`,async()=>{
  const h=conditionalPollHarness(),list=deferred();let calls=0;
  h.setApi(async(path,options)=>{if(path==='/api/documents')return list.promise;if(!options?.documentPoll)return {...doc('A','ADOPTED'),status:'analyzing',run_id:'run-b'};return {data:{...doc('A'),status:++calls===1?'partial':'analyzing',run_id:calls===1?'run-a':'run-b'},etag:'"owned"',notModified:false};});
  h.run('schedulePoll()');const pending=h.fire();await turn();await h.run("refreshAfterConflict('A',state.selectSequence)");h.c.pollEffects.render=0;
  if(outcome==='error')list.reject(new Error('old list error'));else list.resolve({documents:[doc('OLD_LIST')]});await pending;
  assert.equal(h.timers.size,1);assert.equal(h.run('state.current.notes'),'ADOPTED');assert.equal(h.c.pollEffects.announce,0);assert.equal(h.c.pollEffects.sidebar,0);assert.equal(h.c.pollEffects.notice,0);assert.equal(h.run('documentPolling.etag'),null);
  await h.fire();assert.equal(h.run('state.current.run_id'),'run-b');assert.equal(h.timers.size,1);
});


function conditionalProgressHarness(seconds){
  const h=conditionalPollHarness();
  for(const id of ['progress-region','document-notes','viewer-scroll'])h.elements.set(id,h.element(id==='document-notes'?'textarea':'div',{id}));
  h.c.initialClock=seconds*1000;
  h.run("globalThis.clockBase=Date.parse('2026-10-23T00:00:00Z');globalThis.clockNow=clockBase+initialClock;Date.now=()=>clockNow;state.current.processing_started_at='2026-10-23T00:00:00Z';state.current.stage='Проверяем нормы';state.current.progress={done:3,total:42};state.fileId='B';state.page=2;state.zoom=1.5;state.viewerMode='text';state.sourceIds=['source'];globalThis.conditionalProgressDocument=state.current;renderProgress();");
  return h;
}

for(const seconds of [10,59])for(const focused of ['stop','notes'])test(`current 304 advances elapsed clock from ${seconds}s while preserving ${focused} focus and all document DOM`,async()=>{
  const h=conditionalProgressHarness(seconds),stop=progressStop(h),notes=h.elements.get('document-notes'),inspectorChild=h.element('div'),viewerChild=h.element('div');
  h.elements.get('inspector').append(inspectorChild);h.elements.get('viewer-scroll').append(viewerChild);notes.value='DIRTY DRAFT';notes.selectionStart=2;notes.selectionEnd=7;
  (focused==='stop'?stop:notes).focus();h.setApi(async()=>({notModified:true,etag:'"same"'}));h.run('schedulePoll()');
  for(const delta of [3,6]){
    h.c.clockDelta=delta;h.run('clockNow=clockBase+initialClock+clockDelta*1000');await h.fire();
    const elapsed=seconds+delta,expected=`прошло ${Math.floor(elapsed/60)}:${String(elapsed%60).padStart(2,'0')}`;
    assert.ok(uploadText(h.elements.get('progress-region')).includes(expected),expected);
    assert.equal(progressStop(h),stop);assert.equal(stop.isConnected,true);assert.equal(h.c.document.activeElement,focused==='stop'?stop:notes);
    assert.equal(h.run('state.current===conditionalProgressDocument'),true);assert.equal(h.elements.get('inspector').children[0],inspectorChild);assert.equal(h.elements.get('viewer-scroll').children[0],viewerChild);
    assert.equal(notes.value,'DIRTY DRAFT');assert.equal(notes.selectionStart,2);assert.equal(notes.selectionEnd,7);assert.equal(h.c.pollEffects.render,0);assert.equal(h.c.pollEffects.tokens,0);assert.equal(h.c.pollEffects.reconcile,0);assert.equal(h.timers.size,1);
    assert.equal(h.run('state.fileId'),'B');assert.equal(h.run('state.page'),2);assert.equal(h.run('state.zoom'),1.5);assert.equal(h.run('state.sourceIds[0]'),'source');
  }
});

test('stale foreign 304 never refreshes the current progress clock or focused Stop',async()=>{
  const h=conditionalProgressHarness(10),gate=deferred();h.setApi(()=>gate.promise);h.run('schedulePoll()');const pending=h.fire();
  h.setDoc({...doc('B'),status:'analyzing',run_id:'run-b',processing_started_at:'2026-10-23T00:00:00Z'});h.run('state.selectSequence++;renderProgress();schedulePoll()');const stop=progressStop(h);stop.focus();const text=uploadText(h.elements.get('progress-region')),timer=h.run('state.poll');
  h.run('clockNow+=3000');gate.resolve({notModified:true,etag:'"old"'});await pending;
  assert.equal(uploadText(h.elements.get('progress-region')),text);assert.equal(progressStop(h),stop);assert.equal(h.c.document.activeElement,stop);assert.equal(h.run('state.poll'),timer);assert.equal(h.timers.size,1);
});


test('source context explicitly chooses Qwen and preserves Sol scoped drafts',async()=>{
 const h=harness();h.setDoc({...solDocument(),spans:[{id:'s1',file_id:'f',page:1,text:'Synthetic source'}]});
 h.setApi(async(url,options)=>({...doc('A'),chat_draft:options.body.chat_draft}));h.run("state.chatProvider='sol';state.solFindingId='R01';saveSolDraft({question:'Sol A'});state.solFindingId=null;saveSolDraft({question:'Sol report'});state.solFindingId='R01';setTab=()=>{};chatDraft().save=async()=>{};");await h.run("useSourceContext(['s1'],'Synthetic source')");
 assert.equal(h.run('state.chatProvider'),'qwen');assert.equal(h.run('solDraft().question'),'Sol A');
 h.run('state.solFindingId=null');assert.equal(h.run('solDraft().question'),'Sol report');
});
test('all legacy views map to four task routes',()=>{
 const h=harness();for(const [tab,route] of [['summary','overview'],['tk','issues'],['sol','issues'],['risks','issues'],['edits','issues'],['notes','documents'],['chat','discussion']])assert.equal(h.run(`workspaceRoute('${tab}')`),route);
});

for(const fault of ['storage','cas'])test(`Qwen context switch keeps prior text and scope on ${fault} failure`,async()=>{
 const h=harness();h.setDoc({...doc('archive'),spans:[{id:'a',file_id:'f',page:1,text:'A'},{id:'b',file_id:'f',page:1,text:'B'}]});
 h.setApi(async(url,options)=>({...doc('archive'),chat_draft:options.body.chat_draft}));h.run("drafts.set(chatDraft(),{question:'Keep A',selection:{source_ids:['a'],text:'A'},source_revision:1},{schedule:false});setTab=()=>{};chatDraft().save=async()=>{}");
 if(fault==='storage')h.c.localStorage={getItem(){return null},setItem(){throw Error('quota')}};
 else h.setApi(async()=>{throw Error('CAS conflict')});
 assert.equal(await h.run("useSourceContext(['b'],'B')"),false);
 assert.equal(h.run('chatDraft().value.question'),'Keep A');assert.equal(h.run('chatDraft().value.selection.source_ids[0]'),'a');
});
test('Qwen inactive archives restore A B A through the canonical server draft',async()=>{
 const h=harness(),store=new Map();h.c.localStorage={getItem:k=>store.get(k)||null,setItem:(k,v)=>store.set(k,v),removeItem:k=>store.delete(k)};
 h.setDoc({...doc('archive'),spans:[{id:'a',file_id:'f',page:1,text:'A'},{id:'b',file_id:'f',page:1,text:'B'}]});
 h.setApi(async(url,options)=>({...doc('archive'),chat_draft:options.body.chat_draft}));h.run("setTab=()=>{};chatDraft().save=async()=>{};drafts.set(chatDraft(),{question:'Question A',selection:{source_ids:['a'],text:'A'},source_revision:1},{schedule:false})");
 assert.equal(await h.run("useSourceContext(['b'],'B')"),true);
 h.run("drafts.set(chatDraft(),{...chatDraft().value,question:'Question B'},{schedule:false})");
 assert.equal(await h.run("useSourceContext(['a'],'A')"),true);assert.equal(h.run('chatDraft().value.question'),'Question A');
 assert.equal(await h.run("useSourceContext(['b'],'B')"),true);assert.equal(h.run('chatDraft().value.question'),'Question B');
});

test('Qwen archive target CAS conflict restores prior text after old draft is saved',async()=>{
 const h=harness(),store=new Map();let writes=0;h.c.localStorage={getItem:k=>store.get(k)||null,setItem:(k,v)=>store.set(k,v),removeItem:k=>store.delete(k)};
 h.setDoc({...doc('archive'),spans:[{id:'a',file_id:'f',page:1,text:'A'},{id:'b',file_id:'f',page:1,text:'B'}]});
 h.setApi(async(url,options)=>{if(++writes===2){const e=Error('Remote draft changed');e.code='edit_conflict';throw e;}return {...doc('archive'),chat_draft:options.body.chat_draft};});
 h.run("setTab=()=>{};drafts.set(chatDraft(),{question:'Keep original A',selection:{source_ids:['a'],text:'A'},source_revision:1},{schedule:false})");
 assert.equal(await h.run("useSourceContext(['b'],'B')"),false);assert.equal(writes,2);assert.equal(h.run('chatDraft().value.question'),'Keep original A');assert.equal(h.run('chatDraft().value.selection.source_ids[0]'),'a');
});
test('Qwen archive transition refuses a document revision changed during old save',async()=>{
 const h=harness(),gate=deferred();h.setDoc({...doc('rev'),spans:[{id:'a',file_id:'f',page:1,text:'A'}]});h.setApi(()=>gate.promise);
 h.run("drafts.set(chatDraft(),{question:'Keep revision one',selection:null,source_revision:1},{schedule:false})");const pending=h.run("useSourceContext(['a'],'A')");await turn();h.run('state.current={...state.current,source_revision:2}');gate.resolve({...doc('rev'),chat_draft:{question:'Keep revision one',selection:null,source_revision:1}});
 assert.equal(await pending,false);assert.equal(h.run('chatDraft().value.question'),'Keep revision one');assert.equal(h.run('chatDraft().value.selection'),null);
});
test('Sol legacy report draft remains available without being assigned to a finding',()=>{
 const h=harness(),store=new Map();h.c.localStorage={getItem:k=>store.get(k)||null,setItem:(k,v)=>store.set(k,v)};h.setDoc(solDocument());
 store.set('punkt.sol-draft.v1:A:'+ 'a'.repeat(64),JSON.stringify({question:'Legacy report text'}));
 h.run("state.solFindingId='R01'");assert.equal(h.run('solDraft().question'),'');h.run('state.solFindingId=null');assert.equal(h.run('solDraft().question'),'Legacy report text');assert.equal(store.has('punkt.sol-draft.v1:A:'+'a'.repeat(64)),true);
});
test('Sol storage failure retains scoped text and exposes retry in composer',()=>{
 const h=harness();h.setDoc(solDocument());h.c.localStorage={getItem(){return null},setItem(){throw Error('Quota')}};
 h.run("saveSolDraft({question:'Retained text'});globalThis.panel=fakeNode('div');renderSolChat(panel)");assert.equal(h.run('solDraft().question'),'Retained text');assert.match(uploadText(h.run('panel')),/Не сохранено в браузере/);assert.ok(descendants(h.run('panel'),n=>n.tagName==='BUTTON'&&uploadText(n).trim()==='Сохранить черновик').length);
});
test('Sol selected finding 198 and material qualifier survive rerender and source revision resets identity',()=>{
 const h=harness();h.setDoc({...solDocument(),sol_report:{fresh:true,report_sha256:'a'.repeat(64),findings:Array.from({length:200},(_,i)=>({id:'R'+(i+1),title:'Condition '+(i+1),status:'conditional_risk',conclusion:'Conclusion',decision_changing_facts:'Complete material qualifier '+(i+1)}))}});
 h.run("globalThis.panel=fakeNode('div');renderSolReport(panel);state.solReview.selected='R198';state.solReview.search='198';renderSolReport(panel)");assert.match(uploadText(h.run('panel')),/Complete material qualifier 198/);assert.equal(h.run('state.solReview.selected'),'R198');
 h.run("state.current.source_revision=2;globalThis.newPanel=fakeNode('div');renderSolReport(newPanel)");assert.equal(h.run('state.solReview.selected'),'R1');assert.equal(h.run('state.solReview.search'),'');
});

test('Qwen context transition rejects edits made while old save is pending',async()=>{
 const h=harness(),gate=deferred(),store=new Map();let calls=0;h.c.localStorage={getItem:k=>store.get(k)||null,setItem:(k,v)=>store.set(k,v),removeItem:k=>store.delete(k)};h.setDoc({...doc('race'),spans:[{id:'a',file_id:'f',page:1,text:'A'},{id:'b',file_id:'f',page:1,text:'B'}]});
 h.setApi(async(url,options)=>{if(++calls===1)await gate.promise;return {...doc('race'),chat_draft:options.body.chat_draft};});
 h.run("setTab=()=>{};drafts.set(chatDraft(),{question:'Original A',selection:{source_ids:['a'],text:'A'},source_revision:1},{schedule:false})");const pending=h.run("useSourceContext(['b'],'B')");await turn();h.run("drafts.set(chatDraft(),{...chatDraft().value,question:'Original A plus suggestion'},{schedule:false})");gate.resolve();assert.equal(await pending,false);assert.equal(h.run('chatDraft().value.question'),'Original A plus suggestion');assert.equal(h.run('chatDraft().value.selection.source_ids[0]'),'a');
});
test('Qwen fragment A general A restores both inactive drafts',async()=>{
 const h=harness(),store=new Map();h.c.localStorage={getItem:k=>store.get(k)||null,setItem:(k,v)=>store.set(k,v),removeItem:k=>store.delete(k)};h.setDoc({...doc('general'),spans:[{id:'a',file_id:'f',page:1,text:'A'}]});h.setApi(async(url,options)=>({...doc('general'),chat_draft:options.body.chat_draft}));
 h.run("setTab=()=>{};drafts.set(chatDraft(),{question:'Whole document question',selection:null,source_revision:1},{schedule:false})");assert.equal(await h.run("useSourceContext(['a'],'A')"),true);h.run("drafts.set(chatDraft(),{...chatDraft().value,question:'Source A question'},{schedule:false})");assert.equal(await h.run('clearQwenContext()'),true);assert.equal(h.run('chatDraft().value.question'),'Whole document question');assert.equal(await h.run("useSourceContext(['a'],'A')"),true);assert.equal(h.run('chatDraft().value.question'),'Source A question');
});

test('source peek returns keyboard focus to task navigation opener',()=>{
 const h=harness();h.setDoc(doc('peek'));const workspace=h.elements.get('workspace'),analysis=h.element('section',{id:'analysis-pane'}),pane=h.element('section',{id:'document-pane'}),opener=h.element('button',{id:'source-peek-toggle'}),close=h.element('button',{id:'close-source-peek'});
 h.elements.set('analysis-pane',analysis);h.elements.set('document-pane',pane);h.elements.set('source-peek-toggle',opener);h.elements.set('close-source-peek',close);workspace.append(opener,analysis,pane);pane.append(close);opener.focus();h.run("showWorkspacePane('document',{focus:true})");close.focus();h.run("showWorkspacePane('analysis',{focus:true})");assert.equal(h.c.document.activeElement,opener);
});
test('empty fields retain OCR actions and actual fields precede Sol previews',()=>{
 const h=harness();h.setDoc({...solDocument(),analysis:{source_reading_complete:true},spans:[{id:'s',file_id:'f',page:1,quality:'needs_review',text:'Synthetic OCR'}],fields:[]});h.run("globalThis.panel=fakeNode('div');renderSummary(panel)");assert.match(uploadText(h.run('panel')),/Проверка распознавания/);assert.ok(descendants(h.run('panel'),n=>n.tagName==='BUTTON'&&uploadText(n).includes('Проверить')).length);
 h.run("state.current.fields=[{key:'salary',label:'Оклад',status:'found',value:'120000',source_ids:['s']}];state.current.sol_report.findings[0].conclusion='LONG SOL PREVIEW';globalThis.withFields=fakeNode('div');renderSummary(withFields)");assert.match(uploadText(h.run('withFields')),/120000/);assert.equal(uploadText(h.run('withFields')).includes('LONG SOL PREVIEW'),false);
});

test('Qwen transition lock survives chat rerender during a failing target save',async()=>{
 const h=harness(),gate=deferred(),store=new Map();let calls=0;h.c.localStorage={getItem:k=>store.get(k)||null,setItem:(k,v)=>store.set(k,v),removeItem:k=>store.delete(k)};h.setDoc({...doc('remount'),spans:[{id:'a',file_id:'f',page:1,text:'A'},{id:'b',file_id:'f',page:1,text:'B'}]});
 h.c.makeNode=(tag,attrs={},children)=>{const el=h.element(tag,attrs,children);if(attrs.id)h.elements.set(attrs.id,el);return el;};h.run("node=(tag,attrs={},...children)=>makeNode(tag,attrs,children);state.tab='chat';state.chatProvider='qwen';renderInspector=originalRenderInspector;drafts.set(chatDraft(),{question:'Original A',selection:{source_ids:['a'],text:'A'},source_revision:1},{schedule:false});renderInspector()");
 h.setApi(async(url,options)=>{if(++calls===2)return gate.promise;return {...doc('remount'),chat_draft:options.body.chat_draft};});const pending=h.run("useSourceContext(['b'],'B')");await turn();h.run('renderInspector()');const chip=descendants(h.elements.get('inspector'),n=>n.class==='question-chip')[0];assert.equal(chip.disabled,true);chip.onclick();gate.reject(Error('target save failed'));assert.equal(await pending,false);assert.equal(h.run('chatDraft().value.question'),'Original A');assert.equal(h.run('chatDraft().value.selection.source_ids[0]'),'a');
});

test('both source entrypoints request initial focus in the compact document pane',()=>{
 const h=harness();h.setDoc({...solDocument(),files:[{id:'f',pages:1}],spans:[{id:'s',file_id:'f',page:1,text:'Source'}]});
 h.run("showWorkspacePane=(pane,options)=>{globalThis.opened={pane,options}};renderViewer=()=>{};openSolSource({file_id:'f',page:1})");assert.equal(h.run('opened.options?.focus'),true);
 h.run("openSources(['s'],{scroll:false})");assert.equal(h.run('opened.options?.focus'),true);
});

test('Sol index snapshots native scroll before a queued scroll event and finding remount',()=>{
 const h=harness();h.setDoc({...solDocument(),sol_report:{fresh:true,report_sha256:'a'.repeat(64),findings:Array.from({length:200},(_,i)=>({id:'R'+String(i+1).padStart(3,'0'),title:'Condition '+(i+1),status:'conditional_risk',conclusion:'Conclusion'}))}});
 h.run("state.tab='sol';renderInspector=originalRenderInspector;renderInspector();globalThis.oldIndex=$('inspector').querySelector('.sol-finding-index');oldIndex.scrollTop=1234");
 const selected=descendants(h.run('oldIndex'),n=>n.tagName==='BUTTON'&&uploadText(n).includes('R198'))[0];selected.onclick();assert.equal(h.run("$('inspector').querySelector('.sol-finding-index').scrollTop"),1234);assert.equal(h.run('state.solReview.selected'),'R198');
});

for(const fixture of [{tab:'notes',compact:false,pane:'analysis',visible:true},{tab:'notes',compact:true,pane:'analysis',visible:false},{tab:'notes',compact:true,pane:'document',visible:true},{tab:'summary',compact:false,pane:'analysis',visible:false},{tab:'sol',compact:false,pane:'analysis',visible:false},{tab:'summary',compact:false,pane:'document',visible:true}])test(`viewer visibility class agrees for ${fixture.tab} compact=${fixture.compact} pane=${fixture.pane}`,()=>{
 const h=harness();h.setDoc(doc('visibility'));const classes=new Set(),attrs=new Map();h.elements.get('workspace').classList.toggle=(name,value)=>value?classes.add(name):classes.delete(name);h.elements.set('document-pane',h.element('section'));h.elements.set('analysis-pane',h.element('section'));h.elements.set('source-peek-toggle',h.element('button',{setAttribute:(k,v)=>attrs.set(k,v)}));h.c.fixtureView=fixture;
 h.run("state.tab=fixtureView.tab;navigationState.pane=fixtureView.pane;window.matchMedia=()=>({matches:fixtureView.compact});syncWorkspaceLayout()");assert.equal(classes.has('source-visible'),fixture.visible);assert.equal(h.elements.get('document-pane').hidden,!fixture.visible);assert.equal(attrs.get('aria-expanded'),String(fixture.visible));assert.equal(h.elements.get('source-peek-toggle').hidden,!fixture.compact&&fixture.tab==='notes');
});

test('outer workspace reading position is scoped by document revision and view',()=>{
 const h=harness();h.setDoc(doc('outer'));h.c.getComputedStyle=()=>({overflowY:'auto'});const w=h.elements.get('workspace');w.scrollTop=0;
 h.run("restoreWorkspaceScroll()");w.scrollTop=120;h.run("captureWorkspaceScroll();state.tab='sol';restoreWorkspaceScroll()");assert.equal(w.scrollTop,0);w.scrollTop=55;h.run("captureWorkspaceScroll();state.tab='summary';restoreWorkspaceScroll()");assert.equal(w.scrollTop,120);
 h.run("state.current={...state.current,source_revision:2};restoreWorkspaceScroll()");assert.equal(w.scrollTop,0);assert.equal(h.run('Object.keys(state.workspaceReading.tabs).length'),0);h.setDoc(doc('different'));h.run('restoreWorkspaceScroll()');assert.equal(w.scrollTop,0);
});
test('source close restores outer and inner scroll without focus movement on background remount',()=>{
 const h=harness();h.setDoc(doc('outer-source'));h.c.getComputedStyle=()=>({overflowY:'auto'});h.elements.set('document-pane',h.element('section'));h.elements.set('analysis-pane',h.element('section'));const w=h.elements.get('workspace');h.run('restoreWorkspaceScroll()');w.scrollTop=97;h.elements.get('inspector').scrollTop=41;
 h.run("showWorkspacePane('document')");w.scrollTop=250;h.elements.get('inspector').scrollTop=0;h.run("showWorkspacePane('analysis',{focus:false})");assert.equal(w.scrollTop,97);assert.equal(h.elements.get('inspector').scrollTop,41);assert.equal(h.c.document.activeElement,null);
});

test('explicit reveal scrolls actual owners and never hidden clippers',()=>{
 const h=harness(),hidden={mode:'hidden',scrollTop:11,scrollHeight:800,clientHeight:200,clientTop:0,parentElement:null,getBoundingClientRect:()=>({top:0})},owner={mode:'auto',scrollTop:0,scrollHeight:600,clientHeight:200,clientTop:0,parentElement:hidden,getBoundingClientRect:()=>({top:0})};h.c.window.innerHeight=450;h.c.getComputedStyle=el=>({overflowY:el.mode});h.c.target={parentElement:owner,getBoundingClientRect:()=>({top:300-owner.scrollTop,bottom:350-owner.scrollTop})};h.run('revealInScrollOwners(target)');assert.equal(owner.scrollTop,150);assert.equal(hidden.scrollTop,11);h.c.hiddenClip=hidden;h.run('scrollToPosition(hiddenClip,300)');assert.equal(hidden.scrollTop,11);
});


test('first Issues chooses current results and preserves explicit available history',()=>{
 const h=harness();h.setDoc({...doc('A'),sol_report:{fresh:false},clause_audit:{stale:true},findings:[{id:'b'}],analysis:{source_revision:1}});h.run("setTab=id=>{state.tab=id};setWorkspaceRoute('issues')");assert.equal(h.run('state.tab'),'risks');
 h.run("state.lastIssueTab='sol';setWorkspaceRoute('issues')");assert.equal(h.run('state.tab'),'sol');
 h.run("state.lastIssueTab=null;state.current.sol_report.fresh=true;setWorkspaceRoute('issues')");assert.equal(h.run('state.tab'),'sol');
});
test('source group navigation retains all members and clears only transient selection',()=>{
 const h=harness();h.setDoc({...doc('A'),spans:['a','b','c'].map((id,i)=>({id,file_id:'f',page:i+1,text:id}))});h.run("showWorkspacePane=()=>{};renderViewer=()=>{};state.selection={text:'transient'};drafts.set(chatDraft(),{question:'canonical',selection:null,source_revision:1},{schedule:false});openSources(['a','b','c'],{activeSourceId:'b',scroll:false})");assert.equal(h.run('state.activeSourceId'),'b');assert.equal(h.run('JSON.stringify(state.sourceIds)'),JSON.stringify(['a','b','c']));assert.equal(h.run('state.page'),2);assert.equal(h.run('state.selection'),null);assert.equal(h.run('chatDraft().value.question'),'canonical');
});
test('TK needs classes overlap independently from conflict and incomplete',()=>{
 const h=harness();h.setDoc(doc('A'));h.c.item={status:'needs_documents',has_possible_conflict:true,completeness:{needs_documents:true,needs_source_confirmation:true,assessment_complete:false}};for(const filter of ['needs_documents','needs_source_confirmation','conflicts','unreviewed'])assert.equal(h.run(`auditItemMatches(item,'${filter}')`),true,filter);
});
test('readable no-bbox source exposes direct OCR correction',()=>{
 const h=harness();h.setDoc({...doc('A'),spans:[{id:'s',file_id:'f',page:1,text:'Readable',geometry:'page'}]});h.run("globalThis.page=renderReadablePage({id:'f',name:'scan'},1)");assert.ok(descendants(h.run('page'),n=>n.tagName==='BUTTON'&&uploadText(n).includes('Уточнить текст')).length);
});


test('local page boundary class reaches 47 of 60 and rejects fractional or outside pages',()=>{
 const h=viewerHarness([viewerFile('a',60),viewerFile('b',2)]);assert.equal(h.run('goToLocalPage(47)'),true);assert.equal(h.run('state.page'),47);
 for(const value of [0,61,1.5,'bad']){h.c.pageValue=value;assert.equal(h.run('goToLocalPage(pageValue)'),false);assert.equal(h.run('state.page'),47);}
 h.run('goToLocalPage(60);moveViewerPage(1)');assert.equal(h.run('state.fileId'),'b');assert.equal(h.run('state.page'),1);
});
test('Sol literal search includes visible details, source quotes and norm labels',()=>{
 const h=harness();const d=solDocument();d.sol_report.findings[0].reasoning='REASON_NEEDLE';d.sol_report.findings[0].sources=[{quote:'QUOTE_NEEDLE'}];d.sol_report.findings[0].norms=[{title:'NORM_NEEDLE'}];h.setDoc(d);
 for(const search of ['reason_needle','quote_needle','norm_needle']){h.c.search=search;h.run("state.solReview={identity:JSON.stringify([state.current.id,state.current.source_revision,state.current.sol_report.report_sha256]),selected:'R01',filter:'all',search};globalThis.panel=fakeNode('div');renderSolReport(panel)");assert.ok(!uploadText(h.run('panel')).includes('По этому фильтру замечаний нет'),search);}
});
test('connection notice retains focused retry nodes for one document run and transfers only owned focus',()=>{
 const h=harness();h.elements.set('connection-region',h.element());h.elements.set('route-overview',h.element('button'));h.setDoc({...doc('A'),run_id:'r1'});let retries=0;h.c.retry=()=>retries++;
 h.run("showConnectionNotice('offline',retry,'processing')");const first=h.elements.get('connection-region').children[1];first.focus();h.run("showConnectionNotice('offline again',retry,'processing')");assert.equal(h.elements.get('connection-region').children[1],first);assert.equal(h.c.document.activeElement,first);first.onclick();assert.equal(retries,1);h.run("clearConnectionNotice('processing')");assert.equal(h.c.document.activeElement,h.elements.get('inspector'));
 const input=h.element('textarea');input.focus();h.run("showConnectionNotice('offline',retry,'processing');clearConnectionNotice('processing')");assert.equal(h.c.document.activeElement,input);
});
test('Qwen request identity is CAS-saved before dispatch and retained on ambiguous retry',async()=>{
 const h=harness(),requests=[];h.setDoc({...doc('A'),spans:[{id:'s'}]});h.elements.set('chat-input',h.element('textarea',{value:'Retry question'}));h.run("showChatResult=()=>{}");
 h.setApi(async(url,options)=>{requests.push({url,body:structuredClone(options.body)});if(options.method==='PATCH')return {...doc('A'),chat_draft:options.body.chat_draft};throw Error('lost response');});
 await h.run('submitQuestion()');const identity=h.run('chatDraft().value.client_request_id');assert.match(identity,/^[A-Za-z0-9_-]{8,100}$/);assert.equal(requests[0].body.chat_draft.client_request_id,identity);assert.equal(requests[1].body.client_request_id,identity);
 await h.run('submitQuestion()');assert.equal(requests.at(-1).body.client_request_id,identity);h.run("editChatQuestion(chatDraft(),'Changed question')");assert.equal(h.run('chatDraft().value.client_request_id'),undefined);
});
test('Sol pending request preserves submitted report revision and finding across focus changes',async()=>{
 const h=harness(),gate=deferred();h.setDoc(solDocument());h.run("state.chatProvider='sol';state.solFindingId='R01'");h.elements.set('sol-chat-input',h.element('textarea',{value:'Original question'}));h.setApi(()=>gate.promise);const pending=h.run('submitSolQuestion()');h.run("state.solFindingId='R02';saveSolDraft({question:'Next focus draft'});globalThis.panel=fakeNode('div');renderSolChat(panel)");const text=uploadText(h.run('panel'));assert.match(text,/Original question/);assert.match(text,/R01/);assert.match(text,/Один Sol-запрос/);gate.resolve({id:'done'});await pending;assert.equal(h.run('solDraft().question'),'Next focus draft');
});


test('known context conflict keeps retry identity until explicit new same-text question',async()=>{
 const h=harness(),ids=[];h.setDoc({...doc('A'),spans:[{id:'s'}]});h.elements.set('chat-input',h.element('textarea',{value:'Identical question'}));h.run("showChatResult=()=>{}");h.setApi(async(url,options)=>{if(options.method==='PATCH')return {...doc('A'),chat_draft:options.body.chat_draft};ids.push(options.body.client_request_id);throw Object.assign(Error('context changed'),{code:'question_context_changed',status:409});});
 await h.run('submitQuestion()');await h.run('submitQuestion()');assert.equal(ids[0],ids[1]);h.run("globalThis.panel=fakeNode('div');renderChat(panel)");assert.equal(descendants(h.run('panel'),n=>n.id==='chat-send-as-new').length,1);await h.run('sendQuestionAsNew()');assert.notEqual(ids[2],ids[0]);assert.equal(h.run('chatDraft().value.question'),'Identical question');
 h.run("drafts.set(chatDraft(),{...chatDraft().value,selection:{source_ids:['s'],text:'old'},source_revision:0},{schedule:false})");await h.run('sendQuestionAsNew()');assert.equal(ids.length,3);
});


test('Sol page navigation clears group active source and transient selection without editing canonical draft',()=>{
 const h=viewerHarness([viewerFile('a',2,'same.pdf'),viewerFile('b',2,'same.pdf')]);h.run("state.current.sol_report={fresh:true};drafts.set(chatDraft(),{question:'CANONICAL',selection:null,source_revision:1},{schedule:false});openSources(['a-1','b-1'],{activeSourceId:'a-1',scroll:false});state.selection={text:'TRANSIENT'};openSolSource({file_id:'b',page:2})");assert.equal(h.run('state.fileId'),'b');assert.equal(h.run('state.page'),2);assert.equal(h.run('state.activeSourceId'),null);assert.equal(h.run('state.selection'),null);assert.deepEqual(Array.from(h.run('state.sourceIds')),[]);assert.ok(!uploadText(h.elements.get('source-panel')).includes('selected-source-text'));assert.equal(h.run('chatDraft().value.question'),'CANONICAL');
});
test('every source panel group chip disambiguates duplicate filename page and fragment',()=>{
 const h=viewerHarness([viewerFile('a',1,'same.pdf'),viewerFile('b',1,'same.pdf')]);h.run("state.current.spans.push({...state.current.spans[0],id:'a-second'});openSources(['a-1','b-1','a-second'],{activeSourceId:'b-1',scroll:false})");const chips=descendants(h.elements.get('source-panel'),n=>n.tagName==='BUTTON'&&String(n.class||'').includes('source-chip'));assert.deepEqual(chips.map(n=>n.textContent),['same.pdf · Файл 1 · стр. 1 · фрагмент 1','same.pdf · Файл 2 · стр. 1','same.pdf · Файл 1 · стр. 1 · фрагмент 2']);
});


test('answer citation class opens full collision-aware group with clicked source active',()=>{
 const h=viewerHarness([viewerFile('a',1,'same.pdf'),viewerFile('b',1,'same.pdf')]);h.run("state.current.spans.push({...state.current.spans[0],id:'a-second'});drafts.set(chatDraft(),{question:'CANONICAL',selection:null,source_revision:1},{schedule:false});globalThis.card=answerCard({id:'answer',citations:['a-1','b-1','a-second'].map(source_id=>({source_id,text:'quote'}))})");const chips=descendants(h.run('card'),n=>n.tagName==='BUTTON'&&String(n.class||'').includes('source-chip'));assert.deepEqual(chips.map(n=>n.textContent),['same.pdf · Файл 1 · стр. 1 · фрагмент 1','same.pdf · Файл 2 · стр. 1','same.pdf · Файл 1 · стр. 1 · фрагмент 2']);chips[1].onclick();assert.deepEqual(Array.from(h.run('state.sourceIds')),['a-1','b-1','a-second']);assert.equal(h.run('state.activeSourceId'),'b-1');assert.equal(h.run('chatDraft().value.question'),'CANONICAL');
});
test('Sol visible priority is included in literal human search',()=>{
 const h=harness();const d=solDocument();d.sol_report.findings[0].priority='PRIORITY_UNIQUE';h.setDoc(d);h.run("state.solReview={identity:JSON.stringify([state.current.id,state.current.source_revision,state.current.sol_report.report_sha256]),filter:'all',search:'priority_unique'};globalThis.panel=fakeNode('div');renderSolReport(panel)");assert.equal(descendants(h.run('panel'),n=>n.dataset?.solFindingId==='R01').length,1);
});
test('TK availability finds real variants and labels the report opened when primary is absent or stale',()=>{
 for(const primary of [undefined,{stale:true,counts:{processed:7}}]){const h=harness();h.setDoc({...doc('A'),clause_audit:primary,clause_audit_variants:{qwen:{items:[{id:'current',text:'CURRENT'}],counts:{processed:3,substantive:4}}}});h.run("globalThis.panel=fakeNode('div');renderAvailability(panel)");const card=descendants(h.run('panel'),n=>n.tagName==='BUTTON'&&String(n.class||'').includes('audit-summary-link'))[0];assert.match(uploadText(card),/Qwen.*3\/4/);assert.ok(!uploadText(card).includes('нет проверки'));h.run('setTab=id=>{state.tab=id}');card.onclick();assert.equal(h.run('auditReportChoice.value'),'qwen');assert.equal(h.run('selectedAudit(state.current).items[0].id'),'current');}
});


test('report pixel fallback resets unknown variants and replacements but preserves notes-only identity',()=>{
 const h=harness();h.setDoc({...doc('A'),clause_audit:{items:[{id:'primary',text:'Primary'}]},clause_audit_variants:{qwen:{items:[{id:'qwen',text:'Variant'}]}}});const p=h.elements.get('inspector'),w=h.elements.get('workspace');p.scrollTop=0;w.scrollTop=0;p.getBoundingClientRect=w.getBoundingClientRect=()=>({top:0});p.clientHeight=w.clientHeight=100;p.scrollHeight=w.scrollHeight=5000;h.c.getComputedStyle=()=>({overflowY:'auto'});h.run("state.tab='tk';renderInspector=originalRenderInspector;renderInspector();restoreWorkspaceScroll()");p.scrollTop=456;w.scrollTop=1234;h.run('captureReportReading();captureWorkspaceScroll();renderInspector()');assert.equal(p.scrollTop,456);assert.equal(w.scrollTop,1234);
 const choice=descendants(p,n=>n.id==='audit-report-version')[0];choice.onchange({target:{value:'qwen'}});assert.equal(p.scrollTop,0);assert.equal(w.scrollTop,0);
 p.scrollTop=111;w.scrollTop=777;h.run("captureReportReading();captureWorkspaceScroll();state.current.notes='notes only';renderInspector()");assert.equal(p.scrollTop,111);assert.equal(w.scrollTop,777);
 h.run("state.current.clause_audit_variants.qwen={items:[{id:'replacement',text:'New report'}]};renderInspector()");assert.equal(p.scrollTop,0);assert.equal(w.scrollTop,0);
});
test('Sol translated visible status participates in literal search',()=>{
 const h=harness();h.setDoc(solDocument());h.run("state.current.sol_report.findings[0].status='conditional_risk'");const label=h.run('SOL_STATUS[state.current.sol_report.findings[0].status]');h.c.label=label;h.run("state.solReview={identity:JSON.stringify([state.current.id,state.current.source_revision,state.current.sol_report.report_sha256]),filter:'all',search:label};globalThis.panel=fakeNode('div');renderSolReport(panel)");assert.equal(descendants(h.run('panel'),n=>n.dataset?.solFindingId==='R01').length,1);
});


for(const width of [390,800])test(`top modal Tab class owns heading entry and first-last boundaries at ${width}`,()=>{
 const h=harness();h.c.window.innerWidth=width;const modal=h.elements.get('modal'),heading=h.element('h2',{id:'modal-title',tabIndex:-1}),first=h.element('button',{tabIndex:0}),middle=h.element('textarea',{tabIndex:0}),last=h.element('button',{tabIndex:0}),hidden=h.element('button',{tabIndex:0,getClientRects:()=>[]}),disabled=h.element('button',{tabIndex:0,disabled:true}),negative=h.element('button',{tabIndex:-1});modal.append(heading,first,middle,last,hidden,disabled,negative);modal.querySelectorAll=()=>[heading,first,middle,last,hidden,disabled,negative];h.run("document.addEventListener=()=>{};window.addEventListener=()=>{};syncWorkspaceLayout=()=>{};setSidebarOpen=()=>{};bindSimpleNavigation()");modal.open=true;
 const key=(shiftKey,start,expected)=>{start.focus();let prevented=false;modal.events.keydown?.({key:'Tab',shiftKey,preventDefault(){prevented=true;}});assert.equal(prevented,true);assert.equal(h.c.document.activeElement,expected);};
 key(true,heading,last);key(false,heading,first);key(true,h.element('input',{tabIndex:0}),last);key(false,h.element('input',{tabIndex:0}),first);key(true,first,last);key(false,last,first);
 middle.focus();let prevented=false;modal.events.keydown?.({key:'Tab',shiftKey:false,preventDefault(){prevented=true;}});assert.equal(prevented,false);assert.equal(h.c.document.activeElement,middle);
});
test('top modal closed and empty classes preserve editor caret and native Escape',()=>{
 const h=harness(),modal=h.elements.get('modal'),input=h.element('textarea',{selectionStart:2,selectionEnd:5}),heading=h.element('h2',{tabIndex:-1});modal.append(heading);modal.querySelectorAll=()=>[];h.run("document.addEventListener=()=>{};window.addEventListener=()=>{};syncWorkspaceLayout=()=>{};setSidebarOpen=()=>{};bindSimpleNavigation()");input.focus();let prevented=false;modal.events.keydown?.({key:'Tab',shiftKey:true,preventDefault(){prevented=true;}});assert.equal(prevented,false);assert.equal(h.c.document.activeElement,input);assert.equal(input.selectionStart,2);assert.equal(input.selectionEnd,5);
 modal.open=true;heading.focus();modal.events.keydown?.({key:'Tab',shiftKey:true,preventDefault(){prevented=true;}});assert.equal(prevented,true);assert.equal(h.c.document.activeElement,heading);prevented=false;modal.events.keydown?.({key:'Escape',preventDefault(){prevented=true;}});assert.equal(prevented,false);assert.equal(modal.open,true);
});


function routeReadingHarness(kind,member){
 const h=harness(),p=h.elements.get('inspector'),w=h.elements.get('workspace');let inner=0,route='issues';p.clientHeight=295;p.scrollHeight=member==='clamp'?475:939;Object.defineProperty(p,'scrollTop',{get:()=>inner,set:value=>{inner=Math.max(0,Math.min(Number(value)||0,p.scrollHeight-p.clientHeight));},configurable:true});w.scrollTop=0;w.clientHeight=450;w.scrollHeight=1000;p.getBoundingClientRect=w.getBoundingClientRect=()=>({top:0});h.c.getComputedStyle=()=>({overflowY:'auto'});h.c.CSS={escape:value=>value};
 h.c.fakeNode=(tag,attrs,children)=>{const n=h.element(tag,attrs,children);if(attrs?.dataset?.solFindingId||attrs?.dataset?.auditItem)n.getBoundingClientRect=()=>({top:400+(member==='reflow'&&route==='documents'?43:0)-p.scrollTop,bottom:450+(member==='reflow'&&route==='documents'?43:0)-p.scrollTop});return n;};
 const originalQuery=p.querySelector;p.querySelectorAll=selector=>selector.includes('data-sol-finding-id')||selector.includes('data-audit-item')?descendants(p,n=>n.dataset?.solFindingId||n.dataset?.auditItem):[];p.querySelector=selector=>selector.includes('data-sol-finding-id')||selector.includes('data-audit-item')?descendants(p,n=>n.dataset?.solFindingId||n.dataset?.auditItem)[0]||null:originalQuery.call(p,selector);
 h.setDoc({...doc('route-reading'),sol_report:{fresh:true,report_sha256:'a'.repeat(64),documents:[],findings:[{id:'R036',title:'Synthetic'}]},clause_audit:{items:[{id:'tk-item',label:'TK',text:'Source',status:'unreviewed'}]}});h.c.updateReadingLayout=()=>{route=h.run('workspaceRoute()');p.clientHeight=route==='documents'?338:295;p.scrollTop=p.scrollTop;};h.run(`state.tab='${kind}';state.lastIssueTab='${kind}';renderTabs=updateReadingLayout;showWorkspacePane=()=>{};renderInspector=originalRenderInspector;renderInspector();restoreWorkspaceScroll()`);p.scrollTop=180;w.scrollTop=120;h.run('captureWorkspaceScroll();persistView()');return {h,p,w};
}
for(const kind of ['sol','tk'])for(const member of ['reflow','clamp'])test(`pre-layout reading snapshot preserves ${kind} across Documents ${member}`,()=>{
 const {h,p,w}=routeReadingHarness(kind,member);h.run("setWorkspaceRoute('documents');setWorkspaceRoute('issues')");assert.equal(p.scrollTop,180);assert.equal(w.scrollTop,120);
});
test('pre-layout reading snapshots isolate Sol and TK positions through mutual switches',()=>{
 const {h,p,w}=routeReadingHarness('sol','reflow');h.run("setTab('tk')");assert.equal(p.scrollTop,0);assert.equal(w.scrollTop,0);p.scrollTop=90;w.scrollTop=70;h.run("setTab('sol')");assert.equal(p.scrollTop,180);assert.equal(w.scrollTop,120);h.run("setTab('tk')");assert.equal(p.scrollTop,90);assert.equal(w.scrollTop,70);
});

for(const open of [true,false])test(`header disclosure ${open?'open':'closed'} exposes only requested metadata`,()=>{
 const h=harness(),panel=h.element('div'),toggle=h.element('button');let expanded;
 toggle.setAttribute=(name,value)=>{if(name==='aria-expanded')expanded=value;};h.elements.set('context-bar',panel);h.elements.set('context-toggle',toggle);
 h.run(`setContextOpen(${open})`);assert.equal(panel.hidden,!open);assert.equal(expanded,String(open));
});
test('closed header control never receives ready completion focus',()=>{
 const h=progressHarness();h.run('renderProgress()');progressStop(h).focus();
 h.elements.get('reanalyze-document').closest=()=>({hidden:true});
 h.run("state.current.status='ready';renderProgress()");assert.equal(h.c.document.activeElement,h.elements.get('inspector'));
});
test('header Escape closes details and returns focus without consuming modal or source Escape',()=>{
 const h=harness(),panel=h.element('div',{hidden:false}),toggle=h.element('button');let expanded='true';
 toggle.getAttribute=()=>expanded;toggle.setAttribute=(k,v)=>{if(k==='aria-expanded')expanded=v;};h.elements.set('context-bar',panel);h.elements.set('context-toggle',toggle);
 h.run("navigationState.pane='analysis'");let prevented=0;h.c.escapeEvent={key:'Escape',target:toggle,preventDefault(){prevented++;}};
 h.elements.get('modal').open=true;h.run('closeContextOnEscape(escapeEvent)');assert.equal(panel.hidden,false);assert.equal(prevented,0);
 h.elements.get('modal').open=false;h.run("navigationState.pane='document';closeContextOnEscape(escapeEvent)");assert.equal(panel.hidden,false);assert.equal(prevented,0);
 h.run("navigationState.pane='analysis';closeContextOnEscape(escapeEvent)");assert.equal(panel.hidden,true);assert.equal(prevented,1);assert.equal(h.c.document.activeElement,toggle);
});

test('same-document full poll render keeps header disclosure and editor caret; switching closes it',async()=>{
 const h=harness();h.setDoc(doc('A'));
 for(const id of ['document-title','document-full-title','document-breadcrumb','document-meta','profile-select','party-select','context-value','add-files','export-document','personal-summary','context-hint','context-bar','context-toggle'])h.elements.set(id,h.element('div',{id}));
 const editor=h.element('textarea',{value:'Retained draft',selectionStart:2,selectionEnd:6});editor.focus();h.c.document.title='';
 h.run("renderProgress=()=>{};renderTabs=()=>{};renderViewer=()=>{};syncWorkspaceLayout=()=>{};captureReportReading=()=>{};captureWorkspaceScroll=()=>{};restoreWorkspaceScroll=()=>{};renderDocument=originalRenderDocument;setContextOpen(true);renderDocument({preserveInspector:true})");
 assert.equal(h.elements.get('context-bar').hidden,false);assert.equal(h.c.document.activeElement,editor);assert.equal(editor.selectionStart,2);assert.equal(editor.selectionEnd,6);
 h.setApi(async()=>doc('B'));await h.run("selectDocument('B')");assert.equal(h.elements.get('context-bar').hidden,true);assert.equal(h.run('state.current.id'),'B');
});
test('active progress disclosure remains the same open node during semantic polling',()=>{
 const h=progressHarness();h.run('renderProgress()');const details=descendants(h.elements.get('progress-region'),n=>n.tagName==='DETAILS')[0];details.open=true;
 h.run("state.current.stage='Next synthetic stage';state.current.progress={done:4,total:42};renderProgress()");
 assert.equal(descendants(h.elements.get('progress-region'),n=>n.tagName==='DETAILS')[0],details);assert.equal(details.open,true);assert.match(uploadText(details),/4 из 42/);
});

for(const kind of ['chat textarea','Sol search'])test(`header Escape ignores outside ${kind} ownership and preserves caret`,()=>{
 const h=harness(),panel=h.element('div',{hidden:false}),toggle=h.element('button'),outside=h.element('input',{value:'Retained text',selectionStart:2,selectionEnd:5});
 toggle.getAttribute=()=> 'true';h.elements.set('context-bar',panel);h.elements.set('context-toggle',toggle);outside.focus();h.run("navigationState.pane='analysis'");let prevented=0;h.c.escapeEvent={key:'Escape',target:outside,preventDefault(){prevented++;}};
 h.run('closeContextOnEscape(escapeEvent)');assert.equal(prevented,0);assert.equal(panel.hidden,false);assert.equal(h.c.document.activeElement,outside);assert.equal(outside.selectionStart,2);assert.equal(outside.selectionEnd,5);
});
for(const legacy of [true,false])test(`header ${legacy?'legacy nested':'new external'} opener remains reachable after closing`,()=>{
 const h=harness(),panel=h.element('div'),toggle=h.element('button');if(legacy)panel.append(toggle);h.elements.set('context-bar',panel);h.elements.set('context-toggle',toggle);
 h.run('setContextOpen(false)');assert.equal(panel.hidden,!legacy);assert.equal(toggle.hidden,false);
});
test('new script renders legacy HTML without the new full-title node',()=>{
 const h=harness();h.setDoc(doc('legacy'));
 for(const id of ['document-title','document-breadcrumb','document-meta','profile-select','party-select','context-value','add-files','export-document','personal-summary','context-hint'])h.elements.set(id,h.element('div',{id}));
 h.run("renderProgress=()=>{};renderTabs=()=>{};renderViewer=()=>{};syncWorkspaceLayout=()=>{};captureReportReading=()=>{};captureWorkspaceScroll=()=>{};restoreWorkspaceScroll=()=>{};originalRenderDocument({preserveInspector:true})");assert.equal(h.elements.get('document-title').textContent,'legacy');assert.equal(h.c.document.title,'legacy · Пункт');
});
test('Escape from a disclosed header control closes its owning panel',()=>{
 const h=harness(),panel=h.element('div',{hidden:false}),toggle=h.element('button'),control=h.element('select');panel.append(control);toggle.getAttribute=()=> 'true';h.elements.set('context-bar',panel);h.elements.set('context-toggle',toggle);control.focus();h.run("navigationState.pane='analysis'");let prevented=0;h.c.escapeEvent={key:'Escape',target:control,preventDefault(){prevented++;}};h.run('closeContextOnEscape(escapeEvent)');assert.equal(prevented,1);assert.equal(panel.hidden,true);assert.equal(h.c.document.activeElement,toggle);
});


test('sidebar owns workspace navigation and context outside main for all routes',()=>{
 const html=fs.readFileSync(path.join(root,'app/static/index.html'),'utf8');
 const sidebar=html.slice(html.indexOf('<aside'),html.indexOf('</aside>'));
 for(const id of ['document-title','context-bar','progress-region','task-tabs','analysis-tabs','workspace-switch'])assert.ok(sidebar.includes(`id="${id}"`),`${id} must belong to sidebar`);
 assert.match(sidebar,/<section[^>]+id="document-library"[^>]+aria-labelledby="library-title"/);
});
for(const compact of [false,true])test(`navigation focus uses visible main when sidebar unavailable compact=${compact}`,()=>{
 const h=harness(),sidebar=h.elements.get('sidebar'),route=h.element('button',{id:'route-overview'});sidebar.append(route);h.elements.set('route-overview',route);sidebar.inert=true;route.closest=()=>sidebar.inert?sidebar:null;
 h.c.window.matchMedia=()=>({matches:compact});h.run('focusWorkspaceContent()');assert.equal(h.c.document.activeElement,h.elements.get('inspector'));
});
test('drawer Escape gives inner About first refusal and respects already handled events',()=>{
 const h=harness(),panel=h.element('div',{hidden:false}),toggle=h.element('button');let expanded='true';toggle.getAttribute=()=>expanded;toggle.setAttribute=(k,v)=>{if(k==='aria-expanded')expanded=v;};h.elements.set('context-bar',panel);h.elements.set('context-toggle',toggle);h.run("navigationState.sidebarOpen=true;navigationState.pane='analysis'");
 let closes=0;h.c.onClose=()=>closes++;h.run('setSidebarOpen=onClose');const event={key:'Escape',target:toggle,defaultPrevented:false,preventDefault(){this.defaultPrevented=true;}};h.c.escape=event;h.run('handleSidebarEscape(escape)');assert.equal(panel.hidden,true);assert.equal(closes,0);assert.equal(h.c.document.activeElement,toggle);h.run('handleSidebarEscape(escape)');assert.equal(closes,0);
 event.defaultPrevented=false;h.run('handleSidebarEscape(escape)');assert.equal(closes,1);
});
test('sidebar Tab trap includes select textarea summary and explicit tabindex controls',()=>{
 const h=harness(),sidebar=h.elements.get('sidebar'),first=h.element('summary',{tabIndex:0}),last=h.element('select',{tabIndex:0}),disabled=h.element('textarea',{disabled:true,tabIndex:0});let selector='';sidebar.querySelectorAll=s=>{selector=s;return [first,disabled,last];};h.run("document.addEventListener=()=>{};window.addEventListener=()=>{};syncWorkspaceLayout=()=>{};setSidebarOpen=()=>{};bindSimpleNavigation();navigationState.sidebarOpen=true");last.focus();let prevented=false;sidebar.events.keydown({key:'Tab',shiftKey:false,preventDefault(){prevented=true;}});assert.equal(prevented,true);assert.equal(h.c.document.activeElement,first);for(const name of ['select','textarea','summary','[tabindex]'])assert.ok(selector.includes(name));
});

for(const id of ['A','B'])test(`same-document sidebar refresh preserves disclosure scroll and focus for ${id}`,()=>{
 const h=harness(),panel=h.element('section',{dataset:{documentId:id}}),library=h.element('details',{open:true}),sidebar=h.elements.get('sidebar'),editor=h.element('select');h.elements.set('sidebar-workspace',panel);h.elements.set('document-library',library);const body=h.element('div',{id:'sidebar-body',scrollTop:173});h.elements.set('sidebar-body',body);sidebar.append(body);body.append(editor);editor.focus();h.setDoc(doc(id));h.run('sidebarView.library=true;syncSidebarContext()');assert.equal(library.open,true);assert.equal(body.scrollTop,173);assert.equal(h.c.document.activeElement,editor);h.run('state.current=null;syncSidebarContext()');assert.equal(panel.hidden,true);assert.equal(panel.inert,true);assert.equal(library.open,true);
});


for(const [status,stage,title] of [
 ['queued','Ожидает свободного обработчика','В очереди'],
 ['parsing','Читаем страницу 2','Читаем документ'],
 ['analyzing','Проверяем условия и источники','Анализируем'],
 ['cancelling','Ожидаем завершения этапа','Останавливаем'],
])test(`processing truth class exposes ${status} stage elapsed and next action outside disclosure`,()=>{
 const h=progressHarness();h.c.nextStatus=status;h.c.nextStage=stage;
 h.run('state.health={mode:"rules",model_available:false};state.current.status=nextStatus;state.current.stage=nextStage;renderProgress()');
 const region=h.elements.get('progress-region');
 function visibleText(n){if(typeof n==='string')return n;if(!n||n.hidden||n.tagName==='DETAILS'&&!n.open)return '';return (n.children||[]).map(visibleText).join(' ');}
 const text=visibleText(region);assert.match(text,new RegExp(title));assert.ok(text.includes(stage));assert.match(text,/прошло 0:01/);assert.match(text,/Базовый режим/);assert.match(text,/Можно|Дождитесь/);assert.doesNotMatch(uploadText(region),/Qwen|ETA|проверено норм/i);
});

function reportTabsHarness(tab='issues'){
 const h=harness();h.setDoc(doc('tabs'));const byId=h.c.document.getElementById;
 h.c.document.getElementById=id=>byId(id)||descendants(h.elements.get('analysis-tabs'),n=>n.id===id)[0]||null;
 h.c.initialTab=tab;h.run('state.tab=initialTab;showWorkspacePane=()=>{};revealInScrollOwners=()=>{};renderTabs()');return h;
}
for(const initial of ['issues','tk','sol'])test(`report chooser preserves current entry and leaves native keyboard semantics from ${initial}`,()=>{
 const h=reportTabsHarness(initial),container=h.elements.get('analysis-tabs'),select=descendants(container,n=>n.id==='report-section')[0];assert.equal(select.tagName,'SELECT');assert.equal(select.disabled,false);assert.equal(h.run('state.tab'),initial);const selected=descendants(select,n=>n.tagName==='OPTION'&&n.selected);assert.equal(selected.length,1);assert.equal(selected[0].value,initial);assert.equal(select.onkeydown,undefined);assert.equal(h.c.document.activeElement,null);
});
for(const expected of ['tk','sol','risks','edits'])test(`native report chooser opens the requested ${expected} section`,()=>{
 const h=reportTabsHarness(),select=descendants(h.elements.get('analysis-tabs'),n=>n.id==='report-section')[0];select.onchange({target:{value:expected}});assert.equal(h.run('state.tab'),expected);assert.equal(h.c.document.activeElement,h.elements.get('inspector'));const active=descendants(h.elements.get('analysis-tabs'),n=>n.tagName==='OPTION'&&n.selected);assert.equal(active[0].value,expected);
});
test('report chooser groups reports separately from personal work and obeys context lock',()=>{
 const h=reportTabsHarness(),select=descendants(h.elements.get('analysis-tabs'),n=>n.id==='report-section')[0],groups=descendants(select,n=>n.tagName==='OPTGROUP');assert.deepEqual(groups.map(n=>n.label),['Отчёты','Моя работа']);assert.deepEqual(groups[0].children.map(n=>n.value),['tk','sol','risks']);assert.deepEqual(groups[1].children.map(n=>n.value),['edits']);h.run('qwenContextLocked=()=>true;renderTabs()');assert.equal(descendants(h.elements.get('analysis-tabs'),n=>n.id==='report-section')[0].disabled,true);
});

function toastClockHarness(){
 const h=harness(),timers=new Map();let now=0,id=0;
 h.c.setTimeout=(fn,delay)=>{timers.set(++id,{fn,at:now+delay});return id;};h.c.clearTimeout=id=>timers.delete(id);
 h.advance=ms=>{now+=ms;for(const [id,timer] of [...timers])if(timer.at<=now){timers.delete(id);timer.fn();}};
 h.timers=timers;h.run('toast=originalToast');return h;
}
for(const kind of ['undo','action'])test(`interactive toast lifetime class keeps focused ${kind} after 8 and 16 seconds`,async()=>{
 const h=toastClockHarness(),origin=h.element('button');origin.focus();h.c.kind=kind;h.c.calls=0;
 const item=h.run('toast("Synthetic",kind==="undo"?{undo:async()=>{calls++;}}:{action:{label:"Retry",run:async()=>{calls++;}}})');
 const control=item.children.find(n=>n?.tagName==='BUTTON');control.focus();h.advance(8000);assert.equal(control.isConnected,true);assert.equal(h.c.document.activeElement,control);h.advance(8000);assert.equal(control.isConnected,true);assert.equal(h.c.document.activeElement,control);
 await control.onclick();assert.equal(h.c.calls,1);assert.equal(item.isConnected,false);assert.equal(h.c.document.activeElement,origin);assert.equal(h.timers.size,0);
});
test('toast lifetime class expires unused info but preserves hovered and focused controls',()=>{
 const h=toastClockHarness(),origin=h.element('button');origin.focus();
 const info=h.run('toast("Info")');h.advance(8000);assert.equal(info.isConnected,false);assert.equal(h.c.document.activeElement,origin);
 const hovered=h.run('toast("Hover")');hovered.matches=selector=>selector===':hover';h.advance(8000);assert.equal(hovered.isConnected,true);
 const focused=h.run('toast("Focus")'),close=focused.children.at(-1);close.focus();h.advance(8000);assert.equal(close.isConnected,true);assert.equal(h.c.document.activeElement,close);close.onclick();assert.equal(h.c.document.activeElement,origin);assert.equal(h.timers.size,0);
});
test('interactive toast retry class retains focus and prevents duplicate pending actions',async()=>{
 const h=toastClockHarness(),pending=deferred();h.c.pending=pending.promise;h.c.calls=0;
 const item=h.run('toast("Retry",{action:{label:"Retry",run:async()=>{calls++;await pending;return false;}}})'),control=item.children.find(n=>n?.tagName==='BUTTON');control.focus();
 const first=control.onclick(),second=control.onclick();assert.equal(h.c.calls,1);assert.equal(h.c.document.activeElement,control);pending.resolve();await Promise.all([first,second]);assert.equal(item.isConnected,true);assert.equal(h.c.document.activeElement,control);
});

test('toast dismissal returns focus to workspace when created without a focused control',()=>{
 const h=toastClockHarness(),body=h.element('body');h.c.document.body=body;body.focus();
 const item=h.run('toast("Undo",{undo:async()=>{}})'),close=item.children.at(-1);close.focus();close.onclick();assert.equal(h.c.document.activeElement,h.elements.get('inspector'));
});
test('failed interactive toast action keeps control focus and does not steal focus on creation',async()=>{
 const h=toastClockHarness(),origin=h.element('button');origin.focus();
 const item=h.run('toast("Retry",{action:{label:"Retry",run:async()=>{throw new Error("Failed");}}})');assert.equal(h.c.document.activeElement,origin);
 const control=item.children.find(n=>n?.tagName==='BUTTON');control.focus();await control.onclick();assert.equal(item.isConnected,true);assert.equal(h.c.document.activeElement,control);assert.equal(h.elements.get('toast-region').children.length,2);
});


function draftStorage(store=new Map()){
 return {store,get length(){return store.size},key:i=>[...store.keys()][i],getItem:k=>store.get(k)||null,setItem:(k,v)=>store.set(k,v),removeItem:k=>store.delete(k)};
}
function deletionHarness(h){
 h.run("globalThis.notifications=[];toast=(message,options={})=>{const item=fakeNode('div');item.dismiss=()=>item.remove();notifications.push({message,options,item});return item};modal=(title,description,body,actions)=>{globalThis.deleteBody=body;globalThis.deleteAction=actions.at(-1);$('modal').open=true};refreshDocuments=async()=>{};");
}
for(const id of ['A','B'])test(`document draft deletion class cleans all namespaces only for ${id}`,async()=>{
 const h=harness(),storage=draftStorage();h.c.localStorage=storage;h.setDoc(solDocument(id));deletionHarness(h);
 const other=id==='A'?'B':'A';
 for(const prefix of ['punkt.sol-draft.v1:','punkt.sol-draft.v2:','punkt.qwen-inactive.v1:'])for(const owner of [id,other,id+'-suffix'])storage.setItem(prefix+owner+':context','Synthetic private draft');
 h.c.other=other;h.run("saveSolDraft({question:'Target in memory'});solRequestErrors.set(solDraftKey(),'old failure');solStorageErrors.add(solDraftKey());solDrafts.set('punkt.sol-draft.v2:'+other+':inactive',{question:'Neighbor memory'});solStorageErrors.add('punkt.sol-draft.v2:'+other+':inactive');solRequestErrors.set('punkt.sol-draft.v2:'+other+':inactive','neighbor failure');savedView={documentId:other};localStorage.setItem(STORAGE_KEY,JSON.stringify(savedView));drafts.set(textDraft('notes'),'target',{schedule:false})");
 h.setApi(async()=>({}));h.run('openDelete()');await h.run('deleteAction.onclick()');
 assert.equal([...storage.store.keys()].some(k=>k.includes(':'+id+':')),false);assert.equal([...storage.store.keys()].some(k=>k.includes(':'+other+':')),true);assert.equal([...storage.store.keys()].some(k=>k.includes(':'+id+'-suffix:')),true);
 assert.equal(h.run('solDrafts.size'),1);assert.equal(h.run("solDrafts.get('punkt.sol-draft.v2:'+other+':inactive').question"),'Neighbor memory');assert.equal(h.run('solRequestErrors.size'),1);assert.equal(h.run('solStorageErrors.size'),1);assert.equal(JSON.parse(storage.getItem('punkt.view.v1')).documentId,other);assert.equal(h.run('drafts.entries.size'),0);
});
for(const fault of ['enumeration','removal'])test(`committed deletion reports recoverable browser cleanup on ${fault} failure`,async()=>{
 const h=harness(),storage=draftStorage();let broken=true;h.c.localStorage=storage;h.setDoc(solDocument());deletionHarness(h);storage.setItem('punkt.sol-draft.v2:A:inactive','target');storage.setItem('punkt.sol-draft.v2:B:inactive','neighbor');
 if(fault==='enumeration')Object.defineProperty(storage,'length',{get(){if(broken)throw Error('Storage blocked');return storage.store.size}});
 else storage.removeItem=k=>{if(broken)throw Error('Storage blocked');storage.store.delete(k)};
 h.setApi(async()=>({}));h.run('openDelete()');await h.run('deleteAction.onclick()');
 assert.equal(h.run('state.current'),null);assert.equal(storage.store.get('punkt.sol-draft.v2:A:inactive'),'target');
 const pending=h.run('notifications').find(n=>n.options.action);assert.ok(pending);assert.match(pending.message,/Документ удалён/);assert.equal(pending.options.persistent,true);
 broken=false;assert.notEqual(await pending.options.action.run(),false);assert.equal(storage.store.has('punkt.sol-draft.v2:A:inactive'),false);assert.equal(storage.store.get('punkt.sol-draft.v2:B:inactive'),'neighbor');
});
for(const id of ['A','B'])test(`rejected server deletion keeps browser and memory drafts for ${id}`,async()=>{
 const h=harness(),storage=draftStorage();h.c.localStorage=storage;h.setDoc(solDocument(id));deletionHarness(h);h.run("saveSolDraft({question:'Keep'});drafts.set(textDraft('notes'),'Keep note',{schedule:false})");h.setApi(async()=>{throw Error('Server rejected')});h.run('openDelete()');await h.run('deleteAction.onclick()');
 assert.equal(h.run('state.current.id'),id);assert.equal(h.run('solDrafts.size'),1);assert.equal(h.run('drafts.hasUnsaved()'),true);assert.equal(storage.store.size,1);
});
for(const provider of ['sol','qwen'])test(`late ${provider} completion cannot resurrect deleted document drafts`,async()=>{
 const h=harness(),storage=draftStorage(),gate=deferred();h.c.localStorage=storage;h.setDoc({...solDocument(),status:'ready',spans:[{id:'s',file_id:'f',page:1,text:'Synthetic'}]});deletionHarness(h);
 h.run(`state.chatProvider='${provider}';state.tab='chat';showChatResult=()=>{}`);h.elements.set(provider==='sol'?'sol-chat-input':'chat-input',h.element('textarea',{value:'Synthetic question'}));
 h.setApi(async(url,options)=>options.method==='DELETE'?{}:url.endsWith('/ask')||url.endsWith('/sol-ask')?gate.promise:{...doc('A'),chat_draft:options.body.chat_draft});
 const request=h.run(provider==='sol'?'submitSolQuestion()':'submitQuestion()');await turn();h.run('openDelete()');await h.run('deleteAction.onclick()');const writes=[];storage.setItem=(k,v)=>writes.push(k);
 gate.resolve({id:'late',answer:'Synthetic answer'});await request;
 assert.deepEqual(writes,[]);assert.equal(h.run('drafts.entries.size'),0);assert.equal(h.run('solDrafts.size'),0);assert.equal(h.run('drafts.hasUnsaved()'),false);
});
for(const context of [null,'R01'])test(`Sol failed persistence protects inactive ${context||'report'} draft and successful retry releases unload`,()=>{
 const h=harness(),storage=draftStorage();let broken=true;storage.setItem=(k,v)=>{if(broken)throw Error('quota');storage.store.set(k,v)};h.c.localStorage=storage;h.setDoc(solDocument());h.c.context=context;
 h.run("state.solFindingId=context;saveSolDraft({question:'Unsaved Sol'});globalThis.failedKey=solDraftKey();state.solFindingId='other';state.chatProvider='qwen'");
 let prevented=false;h.c.unload={preventDefault(){prevented=true}};h.run('protectDraftUnload(unload)');assert.equal(prevented,true);assert.equal(h.c.unload.returnValue,'');
 broken=false;h.run('saveSolDraft(solDrafts.get(failedKey),failedKey)');prevented=false;h.run('protectDraftUnload(unload)');assert.equal(prevented,false);
 broken=true;h.run("saveSolDraft({question:''},failedKey)");h.run('protectDraftUnload(unload)');assert.equal(prevented,false);
});
for(const sourceId of ['a','b'])test(`Qwen archived retry identity survives context roundtrip for ${sourceId}`,async()=>{
 const h=harness(),storage=draftStorage();h.c.localStorage=storage;h.setDoc({...doc('retry'),spans:['a','b','c'].map(id=>({id,file_id:'f',page:1,text:id}))});h.c.sourceId=sourceId;
 h.setApi(async(url,options)=>({...doc('retry'),chat_draft:options.body.chat_draft}));h.run("setTab=()=>{};chatDraft().save=async()=>{};drafts.set(chatDraft(),{question:'Retry original',selection:{source_ids:[sourceId],text:sourceId},source_revision:1,client_request_id:'lost-ack-'+sourceId},{schedule:false})");
 assert.equal(await h.run("useSourceContext(['c'],'c')"),true);assert.equal(h.run('chatDraft().value.client_request_id'),undefined);
 assert.equal(await h.run('useSourceContext([sourceId],sourceId)'),true);assert.equal(h.run('chatDraft().value.client_request_id'),'lost-ack-'+sourceId);
 h.run("editChatQuestion(chatDraft(),'Edited question')");assert.equal(h.run('chatDraft().value.client_request_id'),undefined);
});
for(const field of ['notes','finding:synthetic'])test(`offscreen ${field} autosave failure is visible once and retry preserves current document`,async()=>{
 const h=harness();h.setDoc(doc('A'));deletionHarness(h);let fail=true;h.c.saveField=async()=>{if(fail)throw Error('offline')};h.c.field=field;
 h.run("globalThis.hiddenEntry=drafts.ensure('A',field,'',saveField);hiddenEntry.editToken='same-cas';drafts.set(hiddenEntry,'Keep dirty',{schedule:false})");h.setDoc(doc('B'));
 await assert.rejects(h.run('drafts.flushEntry(hiddenEntry)'),/offline/);h.run('refreshDraftStatus(hiddenEntry)');
 const notices=h.run('notifications');assert.equal(notices.length,1);assert.equal(notices[0].options.persistent,true);assert.ok(notices[0].options.action);assert.equal(h.run('hiddenEntry.value'),'Keep dirty');assert.equal(h.run('hiddenEntry.editToken'),'same-cas');
 fail=false;await notices[0].options.action.run();assert.equal(h.run('state.current.id'),'B');assert.equal(h.run('hiddenEntry.dirty'),false);assert.equal(notices[0].item.isConnected,false);
});

for(const sourceId of ['a','b'])test(`Qwen lost acknowledgment ${sourceId} roundtrip retries same operation and edited text starts a new one`,async()=>{
 const h=harness(),storage=draftStorage(),requests=[];h.c.localStorage=storage;h.setDoc({...doc('retry-send'),spans:['a','b','c'].map(id=>({id,file_id:'f',page:1,text:id}))});h.c.sourceId=sourceId;
 h.setApi(async(url,options)=>{if(url.endsWith('/ask')){requests.push(options.body);throw Error('Lost acknowledgment')}return {...doc('retry-send'),chat_draft:options.body.chat_draft}});
 h.run("setTab=()=>{};showChatResult=()=>{};drafts.set(chatDraft(),{question:'Retry original',selection:{source_ids:[sourceId],text:sourceId},source_revision:1},{schedule:false})");h.elements.set('chat-input',h.element('textarea',{value:'Retry original'}));
 await h.run('submitQuestion()');await h.run("useSourceContext(['c'],'c')");await h.run('useSourceContext([sourceId],sourceId)');await h.run('submitQuestion()');
 assert.equal(requests.length,2);assert.equal(requests[0].client_request_id,requests[1].client_request_id);
 h.run("editChatQuestion(chatDraft(),'New question')");h.elements.get('chat-input').value='New question';await h.run('submitQuestion()');assert.equal(requests.length,3);assert.notEqual(requests[2].client_request_id,requests[0].client_request_id);
});
for(const mismatch of ['source_revision','selection'])test(`Qwen archive rejects request identity with mismatched ${mismatch}`,async()=>{
 const h=harness(),storage=draftStorage();h.c.localStorage=storage;h.setDoc({...doc('retry-mismatch'),spans:['a','b'].map(id=>({id,file_id:'f',page:1,text:id}))});h.c.mismatch=mismatch;
 h.setApi(async(url,options)=>({...doc('retry-mismatch'),chat_draft:options.body.chat_draft}));
 h.run("setTab=()=>{};globalThis.target={question:'',selection:{source_ids:['b'],text:'b'},source_revision:1};globalThis.wrong={question:'Old question',selection:{source_ids:['b'],text:'b'},source_revision:1,client_request_id:'wrong-id'};if(mismatch==='source_revision')wrong.source_revision=2;else wrong.selection.text='Different quotation';localStorage.setItem(qwenContextKey(target),JSON.stringify(wrong))");
 assert.equal(await h.run("useSourceContext(['b'],'b')"),true);assert.equal(h.run('chatDraft().value.client_request_id'),undefined);assert.notEqual(h.run('chatDraft().value.question'),'Old question');
});
for(const provider of ['sol','qwen'])test(`late rejected ${provider} request cannot restore deleted errors`,async()=>{
 const h=harness(),storage=draftStorage(),gate=deferred();h.c.localStorage=storage;h.setDoc({...solDocument(),status:'ready',spans:[{id:'s',file_id:'f',page:1,text:'Synthetic'}]});deletionHarness(h);
 h.run(`state.chatProvider='${provider}';state.tab='chat';showChatResult=()=>{}`);h.elements.set(provider==='sol'?'sol-chat-input':'chat-input',h.element('textarea',{value:'Synthetic question'}));
 h.setApi(async(url,options)=>options.method==='DELETE'?{}:url.endsWith('/ask')||url.endsWith('/sol-ask')?gate.promise:{...doc('A'),chat_draft:options.body.chat_draft});
 const request=h.run(provider==='sol'?'submitSolQuestion()':'submitQuestion()');await turn();h.run('openDelete()');await h.run('deleteAction.onclick()');const count=h.run('notifications.length');gate.reject(Error('Late failure'));await request;
 assert.equal(h.run('solRequestErrors.size'),0);assert.equal(h.run('chatRequestErrors.size'),0);assert.equal(h.run('notifications.length'),count);
});

test('deletion while Qwen draft preflight is saving prevents subsequent question submission',async()=>{
 const h=harness(),gate=deferred(),requests=[];h.c.localStorage=draftStorage();h.setDoc({...doc('A'),spans:[{id:'s',file_id:'f',page:1,text:'Synthetic'}]});deletionHarness(h);h.run('showChatResult=()=>{}');h.elements.set('chat-input',h.element('textarea',{value:'Synthetic question'}));
 h.setApi(async(url,options)=>{requests.push(url);if(options.method==='DELETE')return {};if(url.endsWith('/ask'))return {id:'unexpected',answer:'Unexpected'};return gate.promise});
 const request=h.run('submitQuestion()');await turn();h.run('openDelete()');await h.run('deleteAction.onclick()');gate.resolve({...doc('A'),chat_draft:{question:'Synthetic question'}});await request;
 assert.equal(requests.some(url=>url.endsWith('/ask')),false);assert.equal(h.run('drafts.entries.size'),0);
});

for(const outcome of ['false','throw'])test(`document deletion includes optional reading cleanup ${outcome} failure and scoped retry`,async()=>{
 const h=harness(),storage=draftStorage(),reading=new Map([['A','Target reading'],['B','Neighbor reading']]);h.c.localStorage=storage;h.setDoc(solDocument());deletionHarness(h);let fail=true;const calls=[];
 h.c.readingCleanup=id=>{calls.push(id);if(fail){if(outcome==='throw')throw Error('Reading storage blocked');return false;}reading.delete(id);return true;};h.run('globalThis.forgetDocumentReading=readingCleanup');
 h.setApi(async()=>({}));h.run('openDelete()');await h.run('deleteAction.onclick()');
 assert.deepEqual(calls,['A']);assert.equal(reading.get('A'),'Target reading');assert.equal(reading.get('B'),'Neighbor reading');
 const pending=h.run('notifications').find(n=>n.options.action);assert.ok(pending);assert.match(pending.message,/Документ удалён/);assert.equal(pending.options.persistent,true);
 fail=false;assert.equal(await pending.options.action.run(),true);assert.deepEqual(calls,['A','A']);assert.equal(reading.has('A'),false);assert.equal(reading.get('B'),'Neighbor reading');
});
for(const id of ['A','B'])test(`document deletion invokes available reading cleanup only for ${id}`,async()=>{
 const h=harness(),storage=draftStorage(),calls=[];h.c.localStorage=storage;h.setDoc(solDocument(id));deletionHarness(h);h.c.readingCleanup=owner=>{calls.push(owner);return true;};h.run('globalThis.forgetDocumentReading=readingCleanup');
 h.setApi(async()=>({}));h.run('openDelete()');await h.run('deleteAction.onclick()');assert.deepEqual(calls,[id]);assert.equal(h.run('notifications').some(n=>n.options.action),false);
});

for(const ordering of ['delete-first','selection-first'])test(`deleted document selection response cannot restore private notes after ${ordering} request ordering`,async()=>{
 const h=harness(),deleting=deferred(),reading=deferred();h.c.localStorage=draftStorage();h.setDoc(doc('A','Synthetic private notes'));deletionHarness(h);h.setApi((url,options)=>options?.method==='DELETE'?deleting.promise:reading.promise);h.run('openDelete()');
 let remove,select;if(ordering==='delete-first'){remove=h.run('deleteAction.onclick()');h.run("$('modal').open=false");select=h.run("selectDocument('A')");}else{h.run("$('modal').open=false");select=h.run("selectDocument('A')");remove=h.run('deleteAction.onclick()');}
 deleting.resolve({});await remove;reading.resolve(doc('A','Synthetic private notes'));await select;
 assert.equal(h.run('state.current'),null);assert.equal(h.run('drafts.entries.size'),0);assert.equal(h.elements.get('workspace').hidden,true);assert.equal(h.elements.get('workspace').inert,false);assert.equal(h.elements.get('welcome').hidden,false);
});
for(const timing of ['before-delete-ack','after-delete-ack'])test(`neighbor selection remains valid ${timing} while deleting another document`,async()=>{
 const h=harness(),deleting=deferred(),reading=deferred();h.c.localStorage=draftStorage();h.setDoc(doc('A','Private A'));deletionHarness(h);h.setApi((url,options)=>options?.method==='DELETE'?deleting.promise:reading.promise);h.run('openDelete()');const remove=h.run('deleteAction.onclick()');h.run("$('modal').open=false");const select=h.run("selectDocument('B')");
 if(timing==='before-delete-ack'){reading.resolve(doc('B','Neighbor notes'));await select;deleting.resolve({});await remove;}else{deleting.resolve({});await remove;reading.resolve(doc('B','Neighbor notes'));await select;}
 assert.equal(h.run('state.current.id'),'B');assert.equal(h.run("textDraft('notes').value"),'Neighbor notes');assert.equal(h.run('drafts.entries.size'),1);
});
test('selecting an already deleted ID leaves the current neighbor and its draft untouched',async()=>{
 const h=harness();h.c.localStorage=draftStorage();h.setDoc(doc('A'));deletionHarness(h);h.setApi(async()=>({}));h.run('openDelete()');await h.run('deleteAction.onclick()');h.setDoc(doc('B','Neighbor'));h.run("drafts.set(textDraft('notes'),'Keep B',{schedule:false})");let reads=0;h.setApi(async()=>{reads++;return doc('A','Deleted notes')});await h.run("selectDocument('A')");assert.equal(h.run('state.current.id'),'B');assert.equal(h.run("textDraft('notes').value"),'Keep B');assert.equal(reads,0);
});
for(const namespace of ['punkt.sol-draft.v1:','punkt.sol-draft.v2:'])test(`stale Sol reader cannot rehydrate deleted ${namespace} text after partial cleanup`,async()=>{
 const h=harness(),storage=draftStorage();h.c.localStorage=storage;h.setDoc(solDocument());deletionHarness(h);const key=namespace==='punkt.sol-draft.v1:'?namespace+'A:'+'a'.repeat(64):h.run('solDraftKey()');storage.setItem(key,JSON.stringify({question:'Private residual text'}));storage.removeItem=()=>{throw Error('Storage blocked')};h.setApi(async()=>({}));h.run('openDelete()');await h.run('deleteAction.onclick()');h.setDoc(solDocument());assert.equal(h.run('solDraft().question'),'');assert.equal(h.run('solDrafts.size'),0);
});

for(const kind of ['json','form'])test(`explicit CSRF recovery retains ${kind} body identity and retries once`,async()=>{
 const h=harness(),calls=[];h.run("state.csrf='old'");const form=new FormData();form.append('operation_id','stable');const body=kind==='form'?form:{value:'draft',expected_token:'CAS',request_id:'same'};h.c.inputBody=body;
 h.c.fetch=async(url,options)=>{calls.push({url,options});if(url==='/api/health')return {ok:true,status:200,headers:{get:()=> 'application/json'},json:async()=>({csrf_token:'new'})};return calls.filter(c=>c.url!=='/api/health').length===1?{ok:false,status:403,headers:{get:()=> 'application/json'},json:async()=>({detail:'expired',code:'csrf'})}:{ok:true,status:200,headers:{get:()=> 'application/json'},json:async()=>({ok:true})};};
 await h.run("originalApi('/api/test',{method:'PATCH',body:inputBody})");assert.equal(calls.length,3);assert.equal(calls[0].options.body,calls[2].options.body);assert.equal(calls[2].options.headers['X-CSRF-Token'],'new');assert.equal(h.run('state.csrf'),'new');
});

function apiResponse(status,data,{invalid=false,type='application/json'}={}){return {ok:status>=200&&status<300,status,headers:{get:()=>type},json:async()=>{if(invalid)throw new Error('invalid json');return data;}};}
for(const member of ['network','invalid-json','unknown-response','500','abort','ordinary403','origin','invalid_host','409','GET','external'])test(`CSRF refusal class ${member} never retries or changes input`,async()=>{
 const h=harness(),calls=[],body={notes:'DIRTY',expected:{notes:'CAS'},client_request_id:'same'},signal=new AbortController().signal;h.c.inputBody=body;h.c.inputSignal=signal;h.run("state.csrf='old'");
 h.c.fetch=async(url,options)=>{calls.push({url,options});if(member==='network')throw new Error('offline');if(member==='abort')throw Object.assign(new Error('abort'),{name:'AbortError'});if(member==='invalid-json')return apiResponse(403,null,{invalid:true});if(member==='unknown-response')return apiResponse(403,null,{type:'text/html'});if(['origin','invalid_host'].includes(member))return apiResponse(403,{detail:{message:'rejected',code:member}});if(member==='ordinary403')return apiResponse(403,{detail:'forbidden'});if(member==='500'||member==='409')return apiResponse(Number(member),{code:'csrf'});return apiResponse(403,{code:'csrf'});};
 await assert.rejects(h.run(`originalApi('${member==='external'?'http://external.invalid/api/test':'/api/test'}',{method:'${member==='GET'?'GET':'PATCH'}',body:inputBody,signal:inputSignal})`));assert.equal(calls.length,1);assert.equal(h.run('state.csrf'),'old');assert.equal(body.notes,'DIRTY');assert.equal(calls[0].options.signal,signal);
});
for(const member of ['empty','same','invalid-json','network','403'])test(`CSRF failed handshake ${member} leaves original mutation un-retried`,async()=>{
 const h=harness(),calls=[];h.run("state.csrf='old'");h.c.fetch=async(url,options)=>{calls.push({url,options});if(url!=='/api/health')return apiResponse(403,{detail:{code:'csrf',message:'expired'}});if(member==='network')throw new Error('offline');if(member==='403')return apiResponse(403,{csrf_token:'new'});return apiResponse(200,{csrf_token:member==='empty'?' ':member==='same'?'old':'new'},{invalid:member==='invalid-json'});};
 await assert.rejects(h.run("originalApi('/api/test',{method:'POST',body:{text:'dirty'}})"),error=>error.code==='csrf');assert.equal(calls.length,2);assert.equal(calls.filter(c=>c.url==='/api/test').length,1);
});
test('second explicit CSRF failure surfaces after a single retry',async()=>{
 const h=harness(),calls=[];h.run("state.csrf='old'");h.c.fetch=async(url,options)=>{calls.push({url,options});return url==='/api/health'?apiResponse(200,{csrf_token:'new'}):apiResponse(403,{detail:{code:'csrf',message:'expired'}});};await assert.rejects(h.run("originalApi('/api/test',{method:'PATCH',body:{text:'dirty'}})"),error=>error.code==='csrf');assert.equal(calls.length,3);
});
test('concurrent CSRF failures share one health handshake and preserve each body and CAS',async()=>{
 const h=harness(),gate=deferred(),calls=[];h.run("state.csrf='old'");h.c.fetch=async(url,options)=>{calls.push({url,options});if(url==='/api/health'){await gate.promise;return apiResponse(200,{csrf_token:'new'});}return options.headers['X-CSRF-Token']==='old'?apiResponse(403,{code:'csrf'}):apiResponse(200,{ok:true});};
 const a=h.run("originalApi('/api/a',{method:'PATCH',body:{notes:'A',expected:{notes:'CAS-A'}}})"),b=h.run("originalApi('/api/b',{method:'PATCH',body:{notes:'B',expected:{notes:'CAS-B'}}})");await turn();assert.equal(calls.filter(c=>c.url==='/api/health').length,1);gate.resolve();await Promise.all([a,b]);for(const url of ['/api/a','/api/b']){const pair=calls.filter(c=>c.url===url);assert.equal(pair.length,2);assert.equal(pair[0].options.body,pair[1].options.body);assert.equal(pair[0].options.headers['X-CSRF-Token'],'old');assert.equal(pair[1].options.headers['X-CSRF-Token'],'new');}
});
for(const member of ['network','malformed','malformed-shaped','closed-recovery'])test(`upload immutable intent keeps operation identity across ${member}`,async()=>{
 const h=harness(),calls=[];collectUploads(h);h.c.fixtures=[new File(['first'],'same.txt',{lastModified:7}),new File(['other'],'same.txt',{lastModified:7})];h.c.crypto=undefined;
 h.setApi(async(url,options={})=>{if(options.method==='POST'){calls.push(options.body);if(member==='closed-recovery'&&calls.length===1)h.elements.get('modal').open=false;if(member==='malformed')return {unexpected:true};if(member==='malformed-shaped')return {id:'looks-valid',files:[]};throw new Error('offline');}return {documents:[]};});h.run('uploadQuickFiles(fixtures)');await h.run('uploadWindow.actions.at(-1).onclick()');
 if(member==='closed-recovery'){const recovery=descendants(h.elements.get('toast-region'),n=>n.tagName==='BUTTON'&&uploadText(n).includes('Вернуться'))[0];recovery.onclick();}
 await h.run('uploadWindow.actions.at(-1).onclick()');assert.equal(calls.length,2);assert.match(calls[0].get('operation_id'),/^[A-Za-z0-9_-]{1,100}$/);assert.equal(calls[0].get('operation_id'),calls[1].get('operation_id'));for(let i=0;i<2;i++){assert.equal(calls[0].getAll('files')[i],calls[1].getAll('files')[i]);}assert.equal(descendants(h.run('uploadWindow.body'),n=>n.class==='upload-file').length,2);
});
for(const member of ['add','remove','reselect','profile','party'])test(`upload new intent ${member} gets a new operation identity`,async()=>{
 const h=harness(),calls=[];collectUploads(h);h.c.fixtures=[new File(['first'],'a.txt'),new File(['second'],'b.txt')];h.setApi(async(url,options={})=>{if(options.method==='POST'){calls.push(options.body);throw new Error('offline');}return {documents:[]};});h.run('uploadQuickFiles(fixtures)');await h.run('uploadWindow.actions.at(-1).onclick()');
 const body=h.run('uploadWindow.body'),input=descendants(body,n=>n.type==='file')[0];if(member==='add')input.onchange({target:{files:[new File(['third'],'c.txt')]}});if(member==='remove'||member==='reselect'){descendants(body,n=>n['aria-label']==='Убрать a.txt')[0].onclick();if(member==='reselect')input.onchange({target:{files:[new File(['first'],'a.txt')]}});}if(member==='profile'||member==='party'){const field=descendants(body,n=>n.id===`upload-${member}`)[0];field.value=member==='profile'?'employment':'employee';field.onchange();}
 await h.run('uploadWindow.actions.at(-1).onclick()');assert.equal(calls.length,2);assert.notEqual(calls[0].get('operation_id'),calls[1].get('operation_id'));
});

test('aborted mutation does not retry after a shared successful CSRF handshake',async()=>{
 const h=harness(),gate=deferred(),calls=[],controller=new AbortController();h.c.abortSignal=controller.signal;h.run("state.csrf='old'");h.c.fetch=async(url,options)=>{calls.push({url,options});if(url==='/api/health'){await gate.promise;return apiResponse(200,{csrf_token:'new'});}return apiResponse(403,{code:'csrf'});};const pending=h.run("originalApi('/api/test',{method:'PATCH',body:{notes:'dirty'},signal:abortSignal})");await turn();controller.abort();gate.resolve();await assert.rejects(pending,error=>error.code==='csrf');assert.equal(calls.filter(c=>c.url==='/api/test').length,1);
});


for(const owner of ['main','modal'])test(`image retry belongs to its ${owner} image and preserves OCR draft`,()=>{
 const h=harness();h.setDoc({...doc('A'),files:[{id:'f',name:'scan.pdf',pages:1}],spans:[]});
 h.run("globalThis.renderCount=0;renderViewer=()=>renderCount++;globalThis.wrap=pageImage(state.current.files[0],1,{interactive:"+(owner==='main')+"});globalThis.ocrDraft=fakeNode('textarea',{value:'Unsaved OCR text',selectionStart:2,selectionEnd:5});ocrDraft.focus()");
 const wrap=h.run('wrap'),img=descendants(wrap,n=>n.tagName==='IMG')[0];img.events.error();
 const retry=descendants(wrap,n=>n.tagName==='BUTTON'&&uploadText(n).trim()==='Повторить')[0];assert.ok(retry);retry.onclick();
 assert.equal(h.run('renderCount'),0);assert.equal(h.run('ocrDraft.value'),'Unsaved OCR text');assert.equal(h.run('ocrDraft.selectionStart'),2);assert.equal(h.run('ocrDraft.selectionEnd'),5);
 assert.equal(descendants(wrap,n=>n.tagName==='IMG').length,1);assert.equal(img.hidden,false);
});

test('OCR queue exposes all four uncertain fragments and excludes confirmed text only',()=>{
 const h=harness();h.setDoc({...doc('A'),spans:Array.from({length:4},(_,i)=>({id:'s'+i,file_id:'f',page:i+1,text:'Synthetic OCR',quality:'needs_review'}))});
 h.run("globalThis.ocrQueue=fakeNode('div');renderOcrReview(ocrQueue)");assert.equal(descendants(h.run('ocrQueue'),n=>n.tagName==='BUTTON').length,4);
 h.run("state.current.spans.slice(0,3).forEach(s=>s.text_reviewed=true);ocrQueue.replaceChildren();renderOcrReview(ocrQueue)");assert.equal(descendants(h.run('ocrQueue'),n=>n.tagName==='BUTTON').length,1);assert.match(uploadText(h.run('ocrQueue')),/4/);
});

for(const tab of ['tk','chat'])test(`per-document reading class restores A-B-A ${tab} state`,async()=>{
 const h=harness(),storage=new Map();h.c.localStorage={getItem:k=>storage.get(k)||null,setItem:(k,v)=>storage.set(k,v)};
 const a={...solDocument('A'),files:[{id:'f',name:'scan.pdf',pages:5,sha256:'a'.repeat(64)}],spans:[{id:'s',file_id:'f',page:4,text:'PRIVATE_SOURCE_TEXT'}]},b=doc('B');h.setDoc(a);
 h.c.targetTab=tab;h.run("state.tab=targetTab;state.chatProvider='sol';state.solFindingId='R01';state.fileId='f';state.page=4;state.zoom=1.5;state.viewerMode='original';state.sourceIds=['s'];state.activeSourceId='s';state.readingPositions={tk:240,chat:120};$('inspector').scrollTop=targetTab==='tk'?240:120;persistView=originalPersistView;originalPersistView()");
 await h.run("selectDocument('B',{document:"+JSON.stringify(b)+"})");
 await h.run("selectDocument('A',{document:"+JSON.stringify(a)+"})");
 assert.equal(h.run('state.tab'),tab);assert.equal(h.run('state.page'),4);assert.equal(h.run('state.fileId'),'f');assert.equal(h.run('state.zoom'),1.5);assert.equal(h.run('state.chatProvider'),'sol');assert.equal(h.run('state.sourceIds[0]'),'s');assert.equal(h.run('state.readingPositions[targetTab]'),tab==='tk'?240:120);
 assert.ok(![...storage.values()].join('').includes('PRIVATE_SOURCE_TEXT'));
 await h.run("selectDocument('B',{document:"+JSON.stringify(b)+"})");
 await h.run("selectDocument('A',{document:"+JSON.stringify({...a,source_revision:2,sol_report:{...a.sol_report,report_sha256:'b'.repeat(64)}})+"})");
 assert.equal(h.run('state.sourceIds.length'),0);assert.equal(h.run('state.solFindingId'),null);assert.equal(h.run('Object.keys(state.readingPositions).length'),0);assert.equal(h.run('state.page'),4);
 await h.run("selectDocument('B',{document:"+JSON.stringify(b)+"})");await h.run("selectDocument('A',{document:"+JSON.stringify({...a,files:[{...a.files[0],sha256:'b'.repeat(64)}]})+"})");assert.equal(h.run('state.page'),1);
});


for(const changed of [false,true])test(`OCR review save sends ${changed?'correction':'unchanged confirmation'} with CAS`,async()=>{
 const h=harness(),requests=[];h.setDoc({...doc('A'),files:[{id:'f',name:'scan.pdf',pages:1}],spans:[{id:'s',file_id:'f',page:1,text:'Correct OCR text',revision:3,quality:'needs_review'}]});
 h.run("modal=(title,description,body,actions)=>{globalThis.ocrWindow={body,actions};$('modal').open=true;};activeModal=body=>$('modal').open&&ocrWindow.body===body;flushBeforeAction=async()=>true;globalThis.errorCount=0;modalError=()=>errorCount++;openOcr(state.current.spans[0])");
 const win=h.run('ocrWindow'),input=descendants(win.body,n=>n.tagName==='TEXTAREA')[0];input.value=changed?'Corrected text':'Correct OCR text';
 h.setApi(async(url,options)=>{requests.push({url,...options});return {...doc('A'),spans:[]};});
 await win.actions[1].onclick();assert.equal(requests.length,1);assert.equal(requests[0].url,'/api/documents/A/spans/s'+(changed?'':'/confirm'));assert.equal(requests[0].method,changed?'PATCH':'POST');assert.equal(requests[0].body.expected_revision,3);assert.equal(requests[0].body.source_revision,changed?undefined:1);assert.equal(h.run('errorCount'),0);
});

// Версия 2: текст скана можно подтвердить целиком или по фрагменту; исправить текст пока нельзя.
for(const engine of ['v2',undefined])test(`OCR confirmation for engine ${engine}: whole-document button and read-only span check`,async()=>{
 const v2=engine==='v2',h=harness(),requests=[];
 h.setDoc({...doc('A'),source_revision:4,files:[{id:'f',name:'scan.pdf',pages:1}],spans:[{id:'s',file_id:'f',page:1,text:'Оклад 9О 000 рублей',revision:2,quality:'needs_review'},{id:'t',file_id:'f',page:1,text:'Проверено',revision:1,quality:'needs_review',text_reviewed:true}]});
 h.run(`state.health=${JSON.stringify({engine,mode:'rules'})};modal=(title,description,body,actions)=>{globalThis.ocrWindow={title,body,actions};$('modal').open=true;};activeModal=body=>$('modal').open&&ocrWindow.body===body;flushBeforeAction=async()=>true;globalThis.errorCount=0;modalError=()=>errorCount++;renderDocument=()=>{};globalThis.panel=fakeNode('div');renderOcrReview(panel)`);
 const buttons=descendants(h.run('panel'),n=>n.tagName==='BUTTON'),all=buttons.find(n=>uploadText(n).trim()==='Я проверил распознанный текст');
 assert.equal(Boolean(all),v2);assert.equal(buttons.filter(n=>/Проверить Фрагмент|Проверить стр|Проверить/.test(uploadText(n))&&n!==all).length,1);
 globalThis.firstSpan=h.run('state.current.spans[0]');h.c.firstSpan=firstSpan;h.setApi(async(url,options)=>{requests.push({url,...options});return {...doc('A'),source_revision:4,files:[{id:'f',name:'scan.pdf',pages:1}],spans:[]};});
 if(v2){all.onclick();const win=h.run('ocrWindow');assert.match(win.title,/Подтвердить распознанный текст/);assert.match(uploadText(win.body),/1/);
  await win.actions[1].onclick();assert.deepEqual(requests.map(r=>[r.url,r.method,r.body.source_revision]),[['/api/documents/A/ocr-review','POST',4]]);assert.equal(h.run('errorCount'),0);}
 requests.length=0;h.run('openOcr(firstSpan)');const win=h.run('ocrWindow'),input=descendants(win.body,n=>n.tagName==='TEXTAREA')[0];
 assert.equal(Boolean(input.readOnly),v2);await win.actions[1].onclick();assert.equal(requests[0].url,'/api/documents/A/spans/s/confirm');assert.equal(requests[0].method,'POST');
});

test('failed OCR confirmation keeps edited modal and caret intact',async()=>{
 const h=harness();h.setDoc({...doc('A'),files:[{id:'f',name:'scan.pdf',pages:1}],spans:[{id:'s',file_id:'f',page:1,text:'Correct OCR text',revision:3,quality:'needs_review'}]});
 h.run("modal=(title,description,body,actions)=>{globalThis.ocrWindow={body,actions};$('modal').open=true;};activeModal=body=>$('modal').open&&ocrWindow.body===body;flushBeforeAction=async()=>true;modalError=()=>{};openOcr(state.current.spans[0])");
 const win=h.run('ocrWindow'),input=descendants(win.body,n=>n.tagName==='TEXTAREA')[0];input.selectionStart=2;input.selectionEnd=5;input.focus();h.setApi(async()=>{throw new Error('edit conflict');});await win.actions[1].onclick();
 assert.equal(h.elements.get('modal').open,true);assert.equal(input.value,'Correct OCR text');assert.equal(input.selectionStart,2);assert.equal(input.selectionEnd,5);assert.equal(win.actions[1].disabled,false);
});

test('reading history is bounded and Home clears boot target while retaining per-document place',async()=>{
 const h=harness(),storage=new Map();h.c.localStorage={getItem:k=>storage.get(k)||null,setItem:(k,v)=>storage.set(k,v),removeItem:k=>storage.delete(k)};
 h.run('persistView=originalPersistView');for(let i=0;i<20;i++){h.setDoc(doc('D'+i));h.run("state.tab='notes';originalPersistView()");}
 assert.equal(h.run('documentReadingViews.size'),12);assert.equal(JSON.parse(storage.get('punkt.reading.v1')).length,12);assert.ok(storage.get('punkt.reading.v1').length<=100000);
 h.c.window.scrollTo=()=>{};h.run("showHome()");assert.equal(storage.has('punkt.view.v1'),false);assert.equal(h.run('state.current'),null);
 await h.run("selectDocument('D19',{document:"+JSON.stringify(doc('D19'))+"})");assert.equal(h.run('state.tab'),'notes');
});


for(const target of ['A','B'])test(`forgetDocumentReading clears only ${target} and exposes persistence failure`,()=>{
 const h=harness(),storage=new Map();h.c.localStorage={getItem:k=>storage.get(k)||null,setItem:(k,v)=>storage.set(k,v),removeItem:k=>storage.delete(k)};
 for(const id of ['A','B']){h.setDoc(doc(id));h.run('originalPersistView()');}
 h.c.target=target;assert.equal(h.run('forgetDocumentReading(target)'),true);
 assert.equal(h.run('documentReadingViews.has(target)'),false);assert.deepEqual(JSON.parse(storage.get('punkt.reading.v1')).map(v=>v.documentId),[target==='A'?'B':'A']);
 assert.equal(storage.has('punkt.view.v1'),target==='A');if(target==='A')assert.equal(JSON.parse(storage.get('punkt.view.v1')).documentId,'B');
 h.setDoc(doc(target));h.run('originalPersistView()');h.c.localStorage.setItem=()=>{throw new Error('quota');};
 assert.equal(h.run('forgetDocumentReading(target)'),false);assert.equal(h.run('documentReadingViews.has(target)'),false);assert.equal(h.run('savedView.documentId'),undefined);
});


test('reading state reload restores bounded search and report identity, then rejects replacement report context',async()=>{
 const storage=new Map(),local={getItem:k=>storage.get(k)||null,setItem:(k,v)=>storage.set(k,v),removeItem:k=>storage.delete(k)},h=harness(local),a=solDocument('A');h.setDoc(a);
 h.run("state.tab='sol';state.solFindingId='R01';state.solReview={identity:solReadingIdentity(state.current),selected:'R01',filter:'conditional_risk',search:'198',scroll:77};originalPersistView()");
 const reloaded=harness(local);reloaded.setApi(async()=>a);await reloaded.run("selectDocument('A',{restore:true})");assert.equal(reloaded.run('state.tab'),'sol');assert.equal(reloaded.run('state.solReview.search'),'198');assert.equal(reloaded.run('state.solReview.filter'),'conditional_risk');assert.equal(reloaded.run('state.solReview.scroll'),77);
 await reloaded.run("selectDocument('A',{document:"+JSON.stringify({...a,sol_report:{...a.sol_report,report_sha256:'b'.repeat(64)}})+"})");assert.equal(reloaded.run('state.solReview'),null);assert.equal(reloaded.run('state.solFindingId'),null);
});

test('failed OCR modal image retries locally without replacing textarea or its selection',()=>{
 const h=harness();h.setDoc({...doc('A'),files:[{id:'f',name:'scan.pdf',pages:1}],spans:[{id:'s',file_id:'f',page:1,text:'OCR text',revision:1}]});h.run("globalThis.mainRenders=0;renderViewer=()=>mainRenders++;modal=(title,description,body)=>{globalThis.ocrBody=body;};openOcr(state.current.spans[0])");
 const body=h.run('ocrBody'),input=descendants(body,n=>n.tagName==='TEXTAREA')[0],img=descendants(body,n=>n.tagName==='IMG')[0];input.value='Unsaved corrected text';input.selectionStart=3;input.selectionEnd=7;input.focus();img.events.error();const retry=descendants(body,n=>n.tagName==='BUTTON'&&uploadText(n).trim()==='Повторить')[0];retry.onclick();img.events.load();
 assert.equal(descendants(body,n=>n.tagName==='TEXTAREA')[0],input);assert.equal(input.value,'Unsaved corrected text');assert.equal(input.selectionStart,3);assert.equal(input.selectionEnd,7);assert.equal(h.c.document.activeElement,input);assert.equal(h.run('mainRenders'),0);assert.equal(img.hidden,false);
});


for(const owner of ['main','modal'])for(const ownsFocus of [true,false])test(`image retry focus class: ${owner}, retry owns focus ${ownsFocus}`,()=>{
 const h=harness();h.setDoc({...doc('A'),files:[{id:'f',name:'scan.pdf',pages:1}],spans:[{id:'s',file_id:'f',page:1,text:'OCR text',revision:1}]});
 h.run("globalThis.mainRenders=0;renderViewer=()=>mainRenders++;modal=(title,description,body)=>{globalThis.ocrBody=body;};");
 let body,input;
 if(owner==='modal'){h.run('openOcr(state.current.spans[0])');body=h.run('ocrBody');input=descendants(body,n=>n.tagName==='TEXTAREA')[0];}
 else{body=h.run('pageImage(state.current.files[0],1)');input=h.element('textarea');}
 input.value='Unsaved corrected text';input.selectionStart=3;input.selectionEnd=7;const img=descendants(body,n=>n.tagName==='IMG')[0],wrap=img.parentElement;img.events.error();
 const retry=descendants(body,n=>n.tagName==='BUTTON'&&uploadText(n).trim()==='Повторить')[0],focuses=[];const focus=wrap.focus;wrap.focus=function(options){focuses.push(options);focus.call(this);};
 (ownsFocus?retry:input).focus();retry.onclick();
 assert.equal(h.c.document.activeElement,ownsFocus?wrap:input);assert.equal(h.c.document.activeElement.isConnected,true);assert.equal(focuses.length,ownsFocus?1:0);if(ownsFocus)assert.equal(focuses[0].preventScroll,true);
 // A later image completion cannot take focus back from someone typing.
 input.focus();img.events.load();assert.equal(h.c.document.activeElement,input);assert.equal(input.value,'Unsaved corrected text');assert.equal(input.selectionStart,3);assert.equal(input.selectionEnd,7);assert.equal(h.run('mainRenders'),0);assert.equal(img.hidden,false);
});


for(const trigger of ['retry','background'])for(const ownsFocus of [true,false])test(`draft toast dismissal class restores only owned focus for ${trigger} save (${ownsFocus})`,async()=>{
 const h=toastClockHarness(),origin=h.element('button'),elsewhere=h.element('textarea');origin.focus();let saves=0;
 h.c.saveNoticeDraft=async()=>{if(++saves===1)throw Error('Synthetic offline');};
 h.run("globalThis.noticeEntry=drafts.ensure('focus-draft','notes','',saveNoticeDraft);drafts.set(noticeEntry,'Keep this draft',{schedule:false})");
 await assert.rejects(h.run('drafts.flushEntry(noticeEntry)'),/Synthetic offline/);
 const region=h.elements.get('toast-region'),item=region.children[0],retry=item.children.find(n=>n?.tagName==='BUTTON');assert.ok(retry);
 (ownsFocus?retry:elsewhere).focus();
 if(trigger==='retry')await retry.onclick();else await h.run('drafts.flushEntry(noticeEntry)');
 assert.equal(h.run('noticeEntry.dirty'),false);assert.equal(saves,2);assert.equal(item.isConnected,false);
 assert.equal(h.c.document.activeElement,ownsFocus?origin:elsewhere);assert.equal(h.c.document.activeElement.isConnected,true);
 assert.equal(region.children.length,0);assert.equal(h.run('draftErrorNotices.size'),0);
});


test('draft toast dismissal class keeps one real retry in flight through callback dismissal',async()=>{
 const h=toastClockHarness(),origin=h.element('button'),gate=deferred();origin.focus();let saves=0;
 h.c.saveNoticeDraft=async()=>{if(++saves===1)throw Error('Synthetic offline');await gate.promise;};
 h.run("globalThis.noticeEntry=drafts.ensure('focus-once','notes','',saveNoticeDraft);drafts.set(noticeEntry,'Keep this draft',{schedule:false})");
 await assert.rejects(h.run('drafts.flushEntry(noticeEntry)'),/Synthetic offline/);
 const item=h.elements.get('toast-region').children[0],retry=item.children.find(n=>n?.tagName==='BUTTON');retry.focus();
 const first=retry.onclick(),second=retry.onclick();await turn();assert.equal(saves,2);assert.equal(item.isConnected,true);assert.equal(h.c.document.activeElement,retry);
 gate.resolve();await Promise.all([first,second]);assert.equal(saves,2);assert.equal(item.isConnected,false);assert.equal(h.c.document.activeElement,origin);
 assert.equal(h.run('noticeEntry.dirty'),false);assert.equal(h.run('draftErrorNotices.size'),0);
});

test('draft toast dismissal class restores workspace when its prior control was removed',async()=>{
 const h=toastClockHarness(),origin=h.element('button');origin.focus();let saves=0;
 h.c.saveNoticeDraft=async()=>{if(++saves===1)throw Error('Synthetic offline');};
 h.run("globalThis.noticeEntry=drafts.ensure('focus-fallback','notes','',saveNoticeDraft);drafts.set(noticeEntry,'Keep this draft',{schedule:false})");
 await assert.rejects(h.run('drafts.flushEntry(noticeEntry)'),/Synthetic offline/);
 const item=h.elements.get('toast-region').children[0],retry=item.children.find(n=>n?.tagName==='BUTTON');retry.focus();origin.remove();
 await h.run('drafts.flushEntry(noticeEntry)');assert.equal(item.isConnected,false);assert.equal(h.c.document.activeElement,h.elements.get('inspector'));assert.equal(h.c.document.activeElement.isConnected,true);
});

for(const revision of [1,2])test(`delete acknowledgment closes reselected same document revision ${revision} by identity`,async()=>{
 const h=harness(),deleting=deferred();h.c.localStorage=draftStorage();h.setDoc(doc('A','Private original'));deletionHarness(h);h.setApi(async(url,options)=>options?.method==='DELETE'?deleting.promise:{...doc('A','Private reselected'),source_revision:revision});h.run('openDelete()');const remove=h.run('deleteAction.onclick()');h.run("$('modal').open=false");await h.run("selectDocument('A')");assert.equal(h.run('state.current.id'),'A');deleting.resolve({});await remove;
 assert.equal(h.run('state.current'),null);assert.equal(h.elements.get('workspace').hidden,true);assert.equal(h.run('drafts.entries.size'),0);assert.equal(h.run('state.documents.some(d=>d.id===\"A\")'),false);await h.run("selectDocument('B',{document:{...fixture,id:'B'}})");assert.equal(h.run('state.current.id'),'B');
});
for(const open of [false,true])test(`late created document response open=${open} is discarded before adoption or recovery`,async()=>{
 const h=harness();h.c.localStorage=draftStorage();h.setDoc(doc('A'));deletionHarness(h);h.setApi(async()=>({}));h.run('openDelete()');await h.run('deleteAction.onclick()');h.setDoc(doc('B','Neighbor'));h.c.created={...doc('A','Private late upload'),title:'Private title'};const notices=h.run('notifications.length');h.run('globalThis.modalCalls=0;modal=()=>{modalCalls++}');h.c.shouldOpen=open;
 assert.equal(await h.run("acceptCreatedDocument(created,{notes:'Private expectations',open:shouldOpen})"),false);h.run("showCreatedRecovery(created,Error('late recovery'))");
 assert.equal(h.run('state.current.id'),'B');assert.equal(h.run('state.documents.some(d=>d.id===\"A\")'),false);assert.equal(h.run("[...reviewTokens.keys()].some(k=>k==='/api/documents/A'||k.startsWith('/api/documents/A/'))"),false);assert.equal(h.run('drafts.entries.size'),0);assert.equal(h.run('notifications.length'),notices);assert.equal(h.run('modalCalls'),0);
});
for(const variant of ['refresh','poll'])test(`late ${variant} document list cannot relist tombstoned documents`,async()=>{
 const h=harness(),gate=deferred();h.c.localStorage=draftStorage();h.setDoc(doc('A'));h.run('globalThis.actualRefreshDocuments=refreshDocuments');deletionHarness(h);h.run("cleanupDocumentDrafts('A');state.current=null");h.setDoc(doc('B'));h.setApi(()=>gate.promise);if(variant==='poll')h.run('continueDocumentPoll=()=>true');const request=h.run(variant==='refresh'?'actualRefreshDocuments()':'refreshPolledList({})');gate.resolve({documents:[doc('A','Private late list'),doc('B','Neighbor')]});await request;
 assert.deepEqual(Array.from(h.run('state.documents.map(d=>d.id)')),['B']);assert.equal(h.run('state.current.id'),'B');
});
for(const field of ['notes','questions'])test(`late conflict recovery ${field} cannot reveal a deleted document snapshot`,async()=>{
 const h=harness(),gate=deferred();h.c.localStorage=draftStorage();h.setDoc(doc('A'));h.c.field=field;h.run("globalThis.recoverEntry=drafts.ensure('A',field,'Local');modal=(title,description,body)=>{globalThis.recoverBody=body;$('modal').open=true}");h.setApi(()=>gate.promise);const recover=h.run('resolveDraftConflict(recoverEntry)');h.run("cleanupDocumentDrafts('A')");gate.resolve({...doc('A','Private deleted notes'),questions:['Private deleted questions']});await recover;assert.doesNotMatch(uploadText(h.run('recoverBody')),/Private deleted/);
});
for(const revision of [1,2])test(`late document write revision ${revision} cannot restore deleted review tokens`,async()=>{
 const h=harness(),gate=deferred();h.c.localStorage=draftStorage();h.setDoc(doc('A'));h.setApi(()=>gate.promise);const write=h.run("reviewWrite('A','/api/documents/A',{method:'PATCH',body:{notes:'Private'}}).catch(()=>null)");await turn();h.run("cleanupDocumentDrafts('A')");gate.resolve({...doc('A'),source_revision:revision,edit_tokens:{notes:'late-private-token'}});await write;assert.equal(h.run("reviewTokens.has('/api/documents/A')"),false);
});

for(const operation of ['reanalyze','cancelAnalysis'])test(`late ${operation} response does not announce a deleted document operation`,async()=>{
 const h=harness(),gate=deferred();h.c.localStorage=draftStorage();h.setDoc({...doc('A'),status:operation==='cancelAnalysis'?'analyzing':'ready'});deletionHarness(h);h.run('flushBeforeAction=async()=>true;renderProgress=()=>{}');h.setApi((url,options)=>options?.method==='DELETE'?Promise.resolve({}):gate.promise);const request=h.run(operation+'()');await turn();h.run('openDelete()');await h.run('deleteAction.onclick()');const notices=h.run('notifications.length');gate.resolve({...doc('A','Private operation response'),status:'cancelled'});await request;assert.equal(h.run('state.current'),null);assert.equal(h.run('notifications.length'),notices);
});
for(const open of [false,true])test(`neighbor created document open=${open} still adopts after another document deletion`,async()=>{
 const h=harness();h.c.localStorage=draftStorage();h.setDoc(doc('A'));deletionHarness(h);h.setApi(async()=>({}));h.run('openDelete()');await h.run('deleteAction.onclick()');h.c.created=doc('B','Neighbor');h.c.shouldOpen=open;assert.equal(await h.run('acceptCreatedDocument(created,{open:shouldOpen})'),true);assert.equal(h.run('state.documents[0].id'),'B');assert.equal(h.run("reviewTokens.has('/api/documents/B')"),true);assert.equal(h.run('state.current?.id'),open?'B':undefined);
});


for(const ownsFocus of [true,false])test(`deleted draft toast cleanup class preserves owned focus ${ownsFocus} and current neighbor`,async()=>{
 const h=toastClockHarness(),origin=h.element('button'),elsewhere=h.element('textarea');h.c.localStorage=draftStorage();h.setDoc(doc('neighbor','Keep neighbor'));origin.focus();
 h.c.saveDeletedNotice=async()=>{throw Error('Synthetic offline')};h.run("globalThis.deletedNoticeEntry=drafts.ensure('deleted-focus','notes','',saveDeletedNotice);drafts.set(deletedNoticeEntry,'Target dirty text',{schedule:false})");
 await assert.rejects(h.run('drafts.flushEntry(deletedNoticeEntry)'),/Synthetic offline/);
 const item=h.elements.get('toast-region').children[0],retry=item.children.find(n=>n?.tagName==='BUTTON');(ownsFocus?retry:elsewhere).focus();
 const cleanup=h.run("cleanupDocumentDrafts('deleted-focus')");assert.equal(cleanup.status,'deleted');assert.equal(item.isConnected,false);assert.equal(h.c.document.activeElement,ownsFocus?origin:elsewhere);assert.equal(h.c.document.activeElement.isConnected,true);
 assert.equal(h.run('state.current.id'),'neighbor');assert.equal(h.run('draftErrorNotices.size'),0);assert.equal(h.run('deletedNoticeEntry.discarded'),true);
});


for(const target of ['A','B'])test(`reading cleanup retries failed last-view removal after memory clear for ${target}`,()=>{
 const storage=new Map(),local={getItem:k=>storage.get(k)||null,setItem:(k,v)=>storage.set(k,v),removeItem:k=>storage.delete(k)},h=harness(local);h.setDoc(doc(target));h.run('originalPersistView()');
 let failures=2,removals=0;local.removeItem=key=>{if(key==='punkt.view.v1'){removals++;if(failures-->0)throw new Error('remove denied');}storage.delete(key);};h.c.target=target;
 assert.equal(h.run('forgetDocumentReading(target)'),false);assert.equal(h.run('savedView.documentId'),undefined);assert.equal(h.run('documentReadingViews.has(target)'),false);assert.equal(h.run('pendingReadingCleanup.has(target)'),true);assert.equal(storage.has('punkt.view.v1'),true);
 assert.equal(h.run('forgetDocumentReading(target)'),false);assert.equal(removals,2);assert.equal(storage.has('punkt.view.v1'),true);
 assert.equal(h.run('forgetDocumentReading(target)'),true);assert.equal(removals,3);assert.equal(storage.has('punkt.view.v1'),false);assert.equal(h.run('pendingReadingCleanup.has(target)'),false);
});

for(const target of ['A','B'])for(const fault of ['read','parse'])test(`reading cleanup keeps ${target} pending through ${fault} failure and preserves newer neighbor`,()=>{
 const neighbor=target==='A'?'B':'A',storage=new Map(),local={getItem:k=>storage.get(k)||null,setItem:(k,v)=>storage.set(k,v),removeItem:k=>storage.delete(k)},h=harness(local);h.setDoc(doc(target));h.run('originalPersistView()');h.c.target=target;
 local.removeItem=()=>{throw new Error('remove denied');};assert.equal(h.run('forgetDocumentReading(target)'),false);assert.equal(h.run('savedView.documentId'),undefined);
 if(fault==='read')local.getItem=key=>{if(key==='punkt.view.v1')throw new Error('read denied');return storage.get(key)||null;};else storage.set('punkt.view.v1','{broken JSON');
 assert.equal(h.run('forgetDocumentReading(target)'),false);assert.equal(h.run('forgetDocumentReading(target)'),false);assert.equal(h.run('pendingReadingCleanup.has(target)'),true);
 // Disk may be updated by a neighboring document or another window while cleanup waits.
 storage.set('punkt.view.v1',JSON.stringify({documentId:neighbor,tab:'notes'}));local.getItem=k=>storage.get(k)||null;let removals=0;local.removeItem=k=>{removals++;storage.delete(k);};
 assert.equal(h.run('forgetDocumentReading(target)'),true);assert.equal(JSON.parse(storage.get('punkt.view.v1')).documentId,neighbor);assert.equal(removals,0);assert.equal(h.run('documentReadingViews.has(target)'),false);assert.equal(h.run('pendingReadingCleanup.has(target)'),false);
});


for(const target of ['A','B'])for(const fault of ['remove','read','parse'])for(const newerNeighbor of [false,true])test(`combined reading cleanup caller retries ${target} ${fault} failure with newer neighbor ${newerNeighbor}`,()=>{
 const neighbor=target==='A'?'B':'A',storage=draftStorage(),h=harness(storage);h.c.target=target;h.c.neighbor=neighbor;h.setDoc(doc(target));h.run('originalPersistView()');h.setDoc(doc(neighbor));
 const remove=storage.removeItem,get=storage.getItem;let denied=true;
 storage.removeItem=key=>{if(key==='punkt.view.v1'&&denied)throw Error('Synthetic removal denied');return remove(key)};
 const first=h.run('cleanupDocumentDrafts(target)');assert.equal(first.status,'deleted_cleanup_pending');assert.equal(h.run('savedView.documentId'),undefined);assert.equal(storage.store.has('punkt.view.v1'),true);assert.equal(h.run('pendingReadingCleanup.has(target)'),true);
 if(fault==='read')storage.getItem=key=>{if(key==='punkt.view.v1')throw Error('Synthetic read denied');return get(key)};else if(fault==='parse')storage.store.set('punkt.view.v1','{broken JSON');
 assert.equal(h.run('cleanupDocumentDrafts(target).status'),'deleted_cleanup_pending');assert.equal(h.run('pendingReadingCleanup.has(target)'),true);
 denied=false;storage.getItem=get;
 if(newerNeighbor)h.run('originalPersistView()');else storage.store.set('punkt.view.v1',JSON.stringify({documentId:target,tab:'notes'}));
 assert.equal(h.run('cleanupDocumentDrafts(target).status'),'deleted');assert.equal(h.run('pendingReadingCleanup.has(target)'),false);assert.equal(h.run('documentReadingViews.has(target)'),false);assert.equal(h.run('state.current.id'),neighbor);
 if(newerNeighbor){assert.equal(JSON.parse(storage.store.get('punkt.view.v1')).documentId,neighbor);assert.equal(h.run('savedView.documentId'),neighbor);}else assert.equal(storage.store.has('punkt.view.v1'),false);
 assert.equal(h.run('cleanupDocumentDrafts(target).status'),'deleted');assert.equal(h.run('state.current.id'),neighbor);
});

function twoWindowDraftFixture(){
 const a=harness(),b=harness(),storage=draftStorage();a.c.localStorage=b.c.localStorage=storage;for(const h of [a,b]){h.setDoc(solDocument());deletionHarness(h);h.run("state.chatProvider='sol';state.tab='chat'");}return {a,b,storage};
}
for(const delivery of ['before-event','storage-event'])test(`actual two-window deletion fences stale Sol and view ${delivery}`,async()=>{
 const {a,b,storage}=twoWindowDraftFixture();b.run("globalThis.oldPanel=fakeNode('div');renderSolChat(oldPanel)");const input=descendants(b.run('oldPanel'),n=>n.id==='sol-chat-input')[0];input.value='Private second window';input.selectionStart=2;input.selectionEnd=2;input.oninput({target:input});b.run('originalPersistView()');const neighbor='punkt.sol-draft.v2:B:inactive';storage.setItem(neighbor,'Neighbor');
 a.setApi(async()=>({}));a.run('openDelete()');await a.run('deleteAction.onclick()');if(delivery==='storage-event')b.run("receiveDocumentDeletion({key:'punkt.deleted.v1:A',newValue:'1'})");input.onselect({target:input});b.run('originalPersistView()');assert.equal(b.run('state.current'),null);assert.equal(b.run('solDrafts.size'),0);assert.equal([...storage.store.keys()].some(k=>k.startsWith('punkt.sol-draft.v2:A:')),false);assert.equal(storage.getItem(neighbor),'Neighbor');assert.equal(storage.getItem('punkt.view.v1'),null);
});
for(const field of ['notes','chat'])test(`crosswindow deletion fences existing manager ${field} before event`,async()=>{
 const {a,b}=twoWindowDraftFixture();b.c.field=field;b.run("globalThis.staleEntry=drafts.ensure('A',field,'',async()=>{globalThis.leakedWrite=true});drafts.set(staleEntry,'Private',{schedule:false})");a.setApi(async()=>({}));a.run('openDelete()');await a.run('deleteAction.onclick()');b.run("drafts.set(staleEntry,'Private late',{schedule:false})");await b.run('drafts.flushEntry(staleEntry)');assert.equal(b.run('globalThis.leakedWrite'),undefined);assert.equal(b.run('drafts.entries.size'),0);
});
for(const fault of ['marker','cleanup'])test(`crosswindow ${fault} failure remains partial and retries marker publication`,async()=>{
 const {a,storage}=twoWindowDraftFixture();const set=storage.setItem,remove=storage.removeItem;let broken=true;storage.setItem=(k,v)=>{if(broken&&fault==='marker'&&k.startsWith('punkt.deleted.v1:'))throw Error('marker blocked');return set(k,v)};storage.removeItem=k=>{if(broken&&fault==='cleanup')throw Error('cleanup blocked');return remove(k)};storage.setItem('punkt.sol-draft.v2:A:inactive','Private');a.setApi(async()=>({}));a.run('openDelete()');await a.run('deleteAction.onclick()');const notice=a.run('notifications').find(n=>n.options.action);assert.ok(notice);broken=false;assert.equal(await notice.options.action.run(),true);assert.equal(storage.getItem('punkt.deleted.v1:A'),'1');assert.equal(storage.getItem('punkt.sol-draft.v2:A:inactive'),null);
});
for(const status of [404,409,0])test(`document GET ${status} only authoritative missing document invalidates current view`,async()=>{
 const h=harness();h.c.localStorage=draftStorage();h.setDoc(doc('A','Private'));h.c.fetch=async()=>{if(!status)throw Error('offline');return {ok:false,status,headers:{get:()=> 'application/json'},json:async()=>({detail:'Synthetic error'})}};await assert.rejects(h.run("originalApi('/api/documents/A')"));assert.equal(h.run('state.current?.id'),status===404?undefined:'A');assert.equal(h.run("deletedDraftDocuments.has('A')"),status===404);
});
test('crosswindow marker for A preserves active neighbor B and storage-event deletion is idempotent',()=>{
 const {b,storage}=twoWindowDraftFixture();b.setDoc(doc('B','Neighbor'));b.run("drafts.set(textDraft('notes'),'Keep B',{schedule:false})");storage.setItem('punkt.deleted.v1:A','1');b.run("receiveDocumentDeletion({key:'punkt.deleted.v1:A',newValue:'1'});receiveDocumentDeletion({key:'punkt.deleted.v1:A',newValue:'1'})");assert.equal(b.run('state.current.id'),'B');assert.equal(b.run("textDraft('notes').value"),'Keep B');
});

for(const provider of ['sol','qwen'])test(`crosswindow ${provider} stale submit cannot start outbound work before event`,async()=>{
 const {a,b}=twoWindowDraftFixture();b.run(`state.chatProvider='${provider}'`);b.elements.set(provider==='sol'?'sol-chat-input':'chat-input',b.element('textarea',{value:'Private stale question'}));a.run("cleanupDocumentDrafts('A')");let writes=0;b.setApi(async()=>{writes++;return {}});await b.run(provider==='sol'?'submitSolQuestion()':'submitQuestion()');assert.equal(writes,0);assert.equal(b.run('state.current'),null);
});
test('crosswindow archive action and queued manager save reject deletion before event',async()=>{
 const {a,b,storage}=twoWindowDraftFixture();b.setDoc({...doc('A'),spans:[{id:'s',text:'Synthetic',file_id:'f',page:1}]});b.run("globalThis.outbound=0;globalThis.queued=drafts.ensure('A','notes','',async()=>{outbound++});drafts.set(queued,'Private',{schedule:false})");const saving=b.run('drafts.flushEntry(queued)');a.run("cleanupDocumentDrafts('A')");await saving;assert.equal(b.run('outbound'),0);assert.equal(await b.run("useSourceContext(['s'],'Synthetic')"),false);assert.equal([...storage.store.keys()].some(k=>k.startsWith('punkt.qwen-inactive.v1:A:')),false);
});


for(const target of ['A','B'])for(const cachedNeighbor of [false,true])for(const retry of [false,true])test(`reading index cleanup merges disk: ${target}, cached neighbor ${cachedNeighbor}, retry ${retry}`,()=>{
 const neighbor=target==='A'?'B':'A',storage=new Map(),local={getItem:k=>storage.get(k)||null,setItem:(k,v)=>storage.set(k,v),removeItem:k=>storage.delete(k)},h=harness(local);
 if(cachedNeighbor){h.setDoc(doc(neighbor));h.run('state.page=2;originalPersistView()');}h.setDoc(doc(target));h.run('originalPersistView()');h.c.target=target;
 if(retry){let blocked=true;local.setItem=(k,v)=>{if(k==='punkt.reading.v1'&&blocked){blocked=false;throw new Error('write denied');}storage.set(k,v);};assert.equal(h.run('forgetDocumentReading(target)'),false);}
 const currentNeighbor={documentId:neighbor,sourceRevision:1,page:7,custom:{preserve:'exact neighbor'}},added={documentId:'C',page:9,custom:['new window']},deleted={documentId:target,page:1};
 storage.set('punkt.reading.v1',JSON.stringify([deleted,currentNeighbor,added]));const last=JSON.stringify({documentId:neighbor,page:7,custom:'last view'});storage.set('punkt.view.v1',last);
 assert.equal(h.run('forgetDocumentReading(target)'),true);assert.deepEqual(JSON.parse(storage.get('punkt.reading.v1')),[currentNeighbor,added]);assert.equal(storage.get('punkt.view.v1'),last);
 // Another update after cleanup must also survive this window's later save.
 const nextNeighbor={...currentNeighbor,page:8},laterAdded={documentId:'E',page:10};storage.set('punkt.reading.v1',JSON.stringify([nextNeighbor,added,laterAdded]));
 h.setDoc(doc('D'));h.run('originalPersistView()');const after=JSON.parse(storage.get('punkt.reading.v1'));assert.deepEqual(after.filter(v=>v.documentId!=='D'),[nextNeighbor,added,laterAdded]);assert.equal(after.some(v=>v.documentId===target),false);
});

for(const target of ['A','B'])for(const fault of ['read','parse','write'])test(`reading index cleanup stays partial through repeated ${fault} failure for ${target}`,()=>{
 const storage=new Map(),local={getItem:k=>storage.get(k)||null,setItem:(k,v)=>storage.set(k,v),removeItem:k=>storage.delete(k)},h=harness(local);h.setDoc(doc(target));h.run('originalPersistView()');h.c.target=target;
 const records=[{documentId:target,page:1},{documentId:'C',page:7}],encoded=JSON.stringify(records);storage.set('punkt.reading.v1',fault==='parse'?'{broken':encoded);
 if(fault==='read')local.getItem=k=>{if(k==='punkt.reading.v1')throw new Error('read denied');return storage.get(k)||null;};
 if(fault==='write')local.setItem=(k,v)=>{if(k==='punkt.reading.v1')throw new Error('write denied');storage.set(k,v);};
 for(let i=0;i<2;i++){assert.equal(h.run('forgetDocumentReading(target)'),false);assert.equal(h.run('savedView.documentId'),undefined);assert.equal(h.run('documentReadingViews.has(target)'),false);assert.equal(h.run('pendingReadingCleanup.has(target)'),true);assert.equal(storage.get('punkt.reading.v1'),fault==='parse'?'{broken':encoded);}
 local.getItem=k=>storage.get(k)||null;local.setItem=(k,v)=>storage.set(k,v);storage.set('punkt.reading.v1',encoded);assert.equal(h.run('forgetDocumentReading(target)'),true);assert.deepEqual(JSON.parse(storage.get('punkt.reading.v1')),[records[1]]);assert.equal(h.run('pendingReadingCleanup.has(target)'),false);
});


for(const target of ['A','B'])for(const recovery of ['persist','cleanup'])test(`pending reading deletion fences ${target} through neighbor ${recovery}`,()=>{
 const neighbor=target==='A'?'B':'A',storage=new Map(),local={getItem:k=>storage.get(k)||null,setItem:(k,v)=>storage.set(k,v),removeItem:k=>storage.delete(k)},h=harness(local);
 h.setDoc(doc(neighbor));h.run('originalPersistView()');h.setDoc(doc(target));h.run('originalPersistView()');h.c.target=target;h.c.neighbor=neighbor;
 let blocked=true;local.setItem=(k,v)=>{if(k==='punkt.reading.v1'&&blocked)throw new Error('write denied');storage.set(k,v);};
 assert.equal(h.run('forgetDocumentReading(target)'),false);assert.equal(h.run('documentReadingViews.has(target)'),false);assert.equal(h.run('pendingReadingCleanup.has(target)'),true);
 blocked=false;if(recovery==='persist'){h.setDoc(doc(neighbor));h.run('originalPersistView()');}else h.run('forgetDocumentReading(neighbor)');
 assert.equal(h.run('documentReadingViews.has(target)'),false);assert.equal(JSON.parse(storage.get('punkt.reading.v1')).some(v=>v.documentId===target),false);
 assert.equal(h.run('forgetDocumentReading(target)'),true);assert.equal(h.run('pendingReadingCleanup.has(target)'),false);
});

test('multiple pending reading deletions stay fenced through repeated failure and later recovery',()=>{
 const storage=new Map(),local={getItem:k=>storage.get(k)||null,setItem:(k,v)=>storage.set(k,v),removeItem:k=>storage.delete(k)},h=harness(local);
 for(const id of ['A','B','C']){h.setDoc(doc(id));h.run('originalPersistView()');}
 let blocked=true;local.setItem=(k,v)=>{if(k==='punkt.reading.v1'&&blocked)throw new Error('write denied');storage.set(k,v);};
 for(let i=0;i<2;i++)for(const id of ['A','B']){h.c.target=id;assert.equal(h.run('forgetDocumentReading(target)'),false);}
 assert.equal(h.run("documentReadingViews.has('A')||documentReadingViews.has('B')"),false);
 // Even an explicit stale writer cannot put a locally pending target back.
 h.setDoc(doc('A'));h.run('originalPersistView()');assert.equal(h.run("documentReadingViews.has('A')"),false);
 blocked=false;h.setDoc(doc('C'));h.run('originalPersistView()');assert.deepEqual(JSON.parse(storage.get('punkt.reading.v1')).map(v=>v.documentId),['C']);
 for(const id of ['A','B']){h.c.target=id;assert.equal(h.run('forgetDocumentReading(target)'),true);}
 h.setDoc(doc('D'));h.run('originalPersistView()');assert.deepEqual(JSON.parse(storage.get('punkt.reading.v1')).map(v=>v.documentId),['C','D']);
});


for(const target of ['A','B'])test(`combined deletion cold bootstrap imports neighbors without side effects for ${target}`,async()=>{
 const neighbor=target==='A'?'B':'A',storage=draftStorage(),kept=[{documentId:neighbor,sourceRevision:1,tab:'notes',page:7,custom:{exact:'neighbor'}},{documentId:'C',page:9,custom:['other window']}];
 storage.setItem('punkt.deleted.v1:'+target,'1');storage.setItem('punkt.reading.v1',JSON.stringify([{documentId:target,page:1},...kept]));storage.setItem('punkt.view.v1',JSON.stringify(kept[0]));let writes=0;const set=storage.setItem;storage.setItem=(k,v)=>{writes++;return set(k,v)};
 const h=harness(storage);assert.equal(writes,0);assert.equal(h.run('state.current'),null);assert.deepEqual(Array.from(h.run('documentReadingViews.keys()')),[neighbor,'C']);assert.deepEqual(JSON.parse(h.run('JSON.stringify([...documentReadingViews.values()])')),kept);assert.equal(h.run('deletedDraftDocuments.size'),0);assert.equal(h.run('drafts.entries.size'),0);
 h.run('renderHealth=()=>{};window.scrollTo=()=>{}');const reads=[];h.setApi(async url=>{reads.push(url);if(url==='/api/health')return {mode:'rules',csrf_token:'synthetic'};if(url==='/api/documents')return {documents:[doc(target),doc(neighbor),doc('C')]};if(url==='/api/documents/'+neighbor)return doc(neighbor);return {}});await h.run('boot()');
 assert.equal(h.run('state.current.id'),neighbor);assert.equal(h.run('state.tab'),'notes');assert.equal(reads.includes('/api/documents/'+target),false);assert.deepEqual(JSON.parse(storage.getItem('punkt.reading.v1')),kept);
 h.c.target=target;await h.run('selectDocument(target,{document:{...state.current,id:target}})');assert.equal(h.run('state.current.id'),neighbor);assert.equal(h.run('documentReadingViews.has(target)'),false);
});

for(const target of ['A','B'])for(const recovery of ['persist','cleanup-other','cleanup-neighbor'])test(`combined two-window reading fence keeps current disk neighbors for ${target} ${recovery}`,async()=>{
 const neighbor=target==='A'?'B':'A',storage=draftStorage(),a=harness(storage),b=harness(storage);for(const h of [a,b]){h.setDoc(doc(neighbor));h.run('state.page=2;originalPersistView()');h.setDoc(doc(target));h.run('originalPersistView()');h.c.target=target;h.c.neighbor=neighbor;}
 const latest={documentId:neighbor,page:7,custom:{exact:'new neighbor'}},added={documentId:'C',page:9,custom:['fresh window']};storage.setItem('punkt.reading.v1',JSON.stringify([{documentId:target,page:1},latest,added]));let blocked=true;const set=storage.setItem;storage.setItem=(k,v)=>{if(k==='punkt.reading.v1'&&blocked)throw Error('Synthetic index denied');return set(k,v)};
 assert.equal(a.run('cleanupDocumentDrafts(target).status'),'deleted_cleanup_pending');assert.equal(storage.getItem('punkt.deleted.v1:'+target),'1');b.run('syncReadingViews(readStoredReadingViews())');assert.equal(b.run('documentReadingViews.has(target)'),false);assert.equal(b.run('deletedDraftDocuments.has(target)'),false);
 blocked=false;
 if(recovery==='persist'){b.setDoc(doc(neighbor));b.run('state.page=7;originalPersistView()');}else if(recovery==='cleanup-other')b.run("cleanupDocumentDrafts('other-target')");else b.run('cleanupDocumentDrafts(neighbor)');
 const after=JSON.parse(storage.getItem('punkt.reading.v1'));assert.equal(after.some(v=>v.documentId===target),false);assert.deepEqual(after.find(v=>v.documentId==='C'),added);if(recovery==='cleanup-other')assert.deepEqual(after.find(v=>v.documentId===neighbor),latest);if(recovery==='persist')assert.equal(after.find(v=>v.documentId===neighbor).page,7);if(recovery==='cleanup-neighbor')assert.equal(after.some(v=>v.documentId===neighbor),false);
 assert.equal(a.run('cleanupDocumentDrafts(target).status'),'deleted');assert.equal(a.run('pendingReadingCleanup.has(target)'),false);assert.deepEqual(JSON.parse(storage.getItem('punkt.reading.v1')).find(v=>v.documentId==='C'),added);await b.run('selectDocument(target,{document:{...fixture,id:target}})');assert.notEqual(b.run('state.current?.id'),target);
});

function mountDeletionPrivateView(h,id){
 h.setDoc(solDocument(id));h.run("state.chatProvider='sol';state.tab='chat';state.selection={document_id:state.current.id,text:'Private selected source'};state.activeSourceId='source';state.fileId='file';state.pendingQuestion='Private pending question';renderSolChat($('inspector'))");
 const input=descendants(h.elements.get('inspector'),n=>n.id==='sol-chat-input')[0];input.value='Private composer '+id;input.oninput({target:input});
 const surfaces=['page-view','source-panel','document-title','document-full-title','document-meta','context-value','viewer-file','viewer-page-location','viewer-notice','selection-caption'];
 for(const id of surfaces){const element=h.element('div',{},['Private attached '+id]);h.elements.set(id,element);}h.elements.set('download-original',h.element('a',{href:'/api/documents/'+id+'/files/private'}));return {input,surfaces};
}
for(const channel of ['local','remote','404'])for(const owner of ['target','neighbor'])test(`authoritative ${channel} deletion clears attached target UI and preserves ${owner} view`,async()=>{
 const h=harness(),gate=deferred();h.c.localStorage=draftStorage();mountDeletionPrivateView(h,'A');deletionHarness(h);let deleting;
 if(channel==='local'){h.setApi(()=>gate.promise);h.run('openDelete()');deleting=h.run('deleteAction.onclick()');}
 const view=owner==='neighbor'?mountDeletionPrivateView(h,'B'):{input:descendants(h.elements.get('inspector'),n=>n.id==='sol-chat-input')[0],surfaces:['page-view','source-panel','document-title','document-full-title','document-meta','context-value','viewer-file','viewer-page-location','viewer-notice','selection-caption']};
 if(channel==='local'){gate.resolve({});await deleting;}else if(channel==='remote'){h.run("receiveDocumentDeletion({key:'punkt.deleted.v1:A',newValue:'1'})");}else{h.c.fetch=async()=>({ok:false,status:404,headers:{get:()=> 'application/json'},json:async()=>({detail:'Missing'})});await assert.rejects(h.run("originalApi('/api/documents/A')"));}
 if(owner==='target'){assert.equal(h.run('state.current'),null);assert.equal(h.run('state.selection'),null);assert.equal(h.run('state.pendingQuestion'),'');assert.equal(view.input.isConnected,false);assert.equal(h.elements.get('inspector').children.length,0);for(const id of view.surfaces)assert.doesNotMatch(uploadText(h.elements.get(id)),/Private/);assert.equal(h.elements.get('workspace').hidden,true);}
 else{assert.equal(h.run('state.current.id'),'B');assert.equal(h.run('state.selection.text'),'Private selected source');assert.equal(view.input.isConnected,true);assert.equal(view.input.value,'Private composer B');for(const id of view.surfaces)assert.match(uploadText(h.elements.get(id)),/Private/);}
});
for(const id of ['A','B'])test(`rejected deletion retains attached private composer and source selection for ${id}`,async()=>{
 const h=harness();h.c.localStorage=draftStorage();const view=mountDeletionPrivateView(h,id);deletionHarness(h);h.setApi(async()=>{throw Error('Rejected')});h.run('openDelete()');await h.run('deleteAction.onclick()');assert.equal(h.run('state.current.id'),id);assert.equal(h.run('state.selection.text'),'Private selected source');assert.equal(view.input.isConnected,true);assert.equal(view.input.value,'Private composer '+id);for(const id of view.surfaces)assert.match(uploadText(h.elements.get(id)),/Private/);
});

for(const channel of ['local','remote'])for(const focusOwner of ['composer','external'])test(`${channel} active deletion restores only removed composer focus and preserves ${focusOwner} owner`,async()=>{
 const h=harness();h.c.localStorage=draftStorage();const view=mountDeletionPrivateView(h,'A');h.elements.get('workspace').append(h.elements.get('inspector'));const welcome=h.element('h1',{id:'welcome-title'}),external=h.element('button');h.elements.set('welcome-title',welcome);if(focusOwner==='composer')view.input.focus();else external.focus();deletionHarness(h);
 if(channel==='local'){h.setApi(async()=>({}));h.run('openDelete()');await h.run('deleteAction.onclick()');}else h.run("receiveDocumentDeletion({key:'punkt.deleted.v1:A',newValue:'1'})");assert.equal(h.c.document.activeElement,focusOwner==='composer'?welcome:external);
});

function renderDirtyGlobalSettings(h){h.run("state.settings={provider:'openai',model:'local',mode:'rules'};state.health={mode:'rules'};renderSettings()");const input=descendants(h.elements.get('modal-content'),n=>n.id==='settings-model')[0];input.value='Unsaved local model choice';input.focus();return input;}
for(const channel of ['remote','404'])test(`${channel} deletion preserves actual global settings dirty model and focus`,async()=>{
 const h=harness();h.c.localStorage=draftStorage();mountDeletionPrivateView(h,'A');const input=renderDirtyGlobalSettings(h);
 if(channel==='remote')h.run("receiveDocumentDeletion({key:'punkt.deleted.v1:A',newValue:'1'})");else{h.c.fetch=async()=>({ok:false,status:404,headers:{get:()=> 'application/json'},json:async()=>({detail:'Missing'})});await assert.rejects(h.run("originalApi('/api/documents/A')"));}
 assert.equal(h.run('state.current'),null);assert.equal(h.elements.get('modal').open,true);assert.equal(input.isConnected,true);assert.equal(input.value,'Unsaved local model choice');assert.equal(h.c.document.activeElement,input);
});
test('old deletion acknowledgment leaves newer actual global settings modal untouched',async()=>{
 const h=harness(),gate=deferred();h.c.localStorage=draftStorage();mountDeletionPrivateView(h,'A');h.run('refreshDocuments=async()=>{}');h.setApi(()=>gate.promise);h.run('openDelete()');const remove=descendants(h.elements.get('modal-content'),n=>n.tagName==='BUTTON'&&uploadText(n).trim()==='Удалить документ')[0];const deleting=remove.onclick();h.run('closeModal()');const input=renderDirtyGlobalSettings(h);gate.resolve({});await deleting;assert.equal(h.elements.get('modal').open,true);assert.equal(input.isConnected,true);assert.equal(h.c.document.activeElement,input);assert.equal(input.value,'Unsaved local model choice');
});
for(const kind of ['edit','ocr'])test(`deleted-document-owned actual ${kind} modal is identified and cleared`,()=>{
 const h=harness();h.c.localStorage=draftStorage();mountDeletionPrivateView(h,'A');if(kind==='edit')h.run("openCustomEdit({original:'Private edit original',proposed:'Private edit proposal'})");else{h.c.file=viewerFile('f',1);h.run("state.current.files=[file];openOcr({id:'s',file_id:'f',file_name:'Private file',page:1,text:'Private OCR text'})");}
 assert.equal(h.elements.get('modal').dataset.documentId,'A');h.run("receiveDocumentDeletion({key:'punkt.deleted.v1:A',newValue:'1'})");assert.equal(h.elements.get('modal').open,false);assert.equal(h.elements.get('modal-content').children.length,0);
});

test('actual Sol and TK report search events leave no active private searches after deletion',async()=>{
 const h=harness();h.c.localStorage=draftStorage();h.setDoc({...solDocument(),status:'ready',clause_audit:{items:[{id:'i',text:'Synthetic clause',assessments:[]}],counts:{total:1}}});deletionHarness(h);h.run("documentReadingViews.set('B',{documentId:'B',reportViews:{neighbor:{search:'Neighbor search'}}});globalThis.solPanel=fakeNode('div');renderSolReport(solPanel)");const sol=descendants(h.run('solPanel'),n=>n.id==='sol-finding-search')[0];sol.oninput({target:{value:'Private Sol search quote'}});h.run("globalThis.tkPanel=fakeNode('div');renderClauseAudit(tkPanel)");const tk=descendants(h.run('tkPanel'),n=>n.id==='audit-item-search')[0];tk.oninput({target:{value:'Private TK search quote'}});assert.match(JSON.stringify(h.run('state.reportViews')),/Private/);h.setApi(async()=>({}));h.run('openDelete()');await h.run('deleteAction.onclick()');assert.equal(h.run('state.solReview'),null);assert.doesNotMatch(JSON.stringify(h.run('state.reportViews')),/Private/);assert.equal(h.run("documentReadingViews.get('B').reportViews.neighbor.search"),'Neighbor search');
});
for(const snapshot of ['document-pane','sidebar','modal'])test(`actual ${snapshot} navigation snapshot releases deleted composer reference`,async()=>{
 const h=harness();h.c.localStorage=draftStorage();const view=mountDeletionPrivateView(h,'A');h.elements.get('workspace').append(h.elements.get('inspector'));h.c.document.body=h.element('body',{},[h.elements.get('workspace'),h.elements.get('modal')]);view.input.focus();if(snapshot==='document-pane')h.run("showWorkspacePane('document')");else if(snapshot==='sidebar'){h.c.window.matchMedia=()=>({matches:true});h.run('setSidebarOpen(true,{focus:false})');}else renderDirtyGlobalSettings(h);
 h.run("receiveDocumentDeletion({key:'punkt.deleted.v1:A',newValue:'1'})");assert.equal(h.run('navigationState.returnToAnalysis'),null);assert.equal(h.run('navigationState.sidebarReturn'),null);assert.equal(h.run('navigationState.modalReturn'),null);if(snapshot==='modal'){const input=descendants(h.elements.get('modal-content'),n=>n.id==='settings-model')[0];assert.equal(input.value,'Unsaved local model choice');assert.equal(h.c.document.activeElement,input);}
});
test('deletion preserves unrelated global modal return focus snapshot and neighbor report view',()=>{
 const h=harness();h.c.localStorage=draftStorage();mountDeletionPrivateView(h,'A');const external=h.element('input',{value:'Global settings text'});h.c.document.body=h.element('body',{},[h.elements.get('workspace'),external,h.elements.get('modal')]);external.focus();renderDirtyGlobalSettings(h);h.run("documentReadingViews.set('B',{documentId:'B',reportViews:{search:'Neighbor'}});receiveDocumentDeletion({key:'punkt.deleted.v1:A',newValue:'1'})");assert.equal(h.run('navigationState.modalReturn.element'),external);assert.equal(external.value,'Global settings text');assert.equal(h.run("documentReadingViews.get('B').reportViews.search"),'Neighbor');
});


test('reading neighbor cache class survives denied write cleanup and yields to current disk without stale serialization',()=>{
 const storage=draftStorage(),h=harness(storage);h.c.localStorage=storage;h.setDoc(doc('A'));h.run('originalPersistView()');let denied=true;const set=storage.setItem;storage.setItem=(key,value)=>{if(key==='punkt.reading.v1'&&denied)throw Error('Synthetic index write denied');return set(key,value)};
 h.setDoc(doc('B'));h.run('state.page=2;originalPersistView()');assert.equal(h.run("documentReadingViews.get('B').page"),2);assert.equal(JSON.parse(storage.getItem('punkt.reading.v1')).some(v=>v.documentId==='B'),false);
 h.run("documentReadingViews.set('P',{documentId:'P',page:3});pendingReadingCleanup.add('P');documentReadingViews.set('S',{documentId:'S',page:4})");storage.setItem('punkt.deleted.v1:S','1');denied=false;
 assert.equal(h.run("cleanupDocumentDrafts('A').status"),'deleted');assert.equal(h.run("documentReadingViews.get('B').page"),2);assert.equal(h.run("documentReadingViews.has('P')||documentReadingViews.has('S')"),false);assert.deepEqual(JSON.parse(storage.getItem('punkt.reading.v1')),[]);
 const latest={documentId:'B',page:7,custom:{exact:'current disk'}},other={documentId:'C',page:9};storage.setItem('punkt.reading.v1',JSON.stringify([latest,other,{documentId:'P',page:3},{documentId:'S',page:4}]));assert.equal(h.run("cleanupDocumentDrafts('A').status"),'deleted');assert.deepEqual(JSON.parse(h.run("JSON.stringify(documentReadingViews.get('B'))")),latest);assert.deepEqual(JSON.parse(storage.getItem('punkt.reading.v1')),[latest,other]);assert.equal(h.run("documentReadingViews.has('P')||documentReadingViews.has('S')"),false);
});

for(const status of ['partial','analyzing','error','cancelled'])test(`library presents a readable document state for ${status}`,()=>{
 const h=harness();for(const id of ['document-search','document-list','document-count'])h.elements.set(id,h.element('div',{id,value:''}));h.c.item={...doc('A'),status};h.run('state.documents=[item];originalRenderSidebar()');const row=h.elements.get('document-list').children[0];assert.ok(uploadText(row).includes(h.run('STATUS[item.status]')),`${status} must be readable without a colour dot`);
});
for(const id of ['A','B'])test(`library navigation separates its position from current contract ${id}`,()=>{
 const h=harness();h.setDoc(doc(id));for(const name of ['sidebar-body','document-library','sidebar-workspace','current-contract','library-back','document-search','document-switcher'])h.elements.set(name,h.element('div',{id:name,value:''}));h.elements.get('sidebar-workspace').dataset.documentId=id;const body=h.elements.get('sidebar-body');body.scrollTop=57;h.run('setLibraryOpen(true,{focus:false})');assert.equal(h.elements.get('sidebar-workspace').hidden,true);assert.equal(h.elements.get('document-library').hidden,false);body.scrollTop=173;h.elements.get('document-search').value='saved query';h.run('setLibraryOpen(false,{focus:false})');assert.equal(body.scrollTop,57);assert.equal(h.elements.get('sidebar-workspace').hidden,false);h.run('setLibraryOpen(true,{focus:false})');assert.equal(body.scrollTop,173);assert.equal(h.elements.get('document-search').value,'saved query');
});

for(const target of ['B','C'])test(`failed explicit selection ${target} preserves current contract view and draft`,async()=>{
 const h=harness();h.setDoc(doc('A','Working A'));h.run("state.tab='notes';state.fileId='file-A';state.page=3;drafts.set(textDraft('notes'),'Unsaved working A',{schedule:false})");h.elements.get('inspector').scrollTop=91;h.setApi(async()=>{throw Error('Synthetic network failure')});await h.run(`selectDocument('${target}')`);assert.equal(h.run('state.current.id'),'A');assert.equal(h.run('state.tab'),'notes');assert.equal(h.run('state.fileId'),'file-A');assert.equal(h.run('state.page'),3);assert.equal(h.elements.get('inspector').scrollTop,91);assert.equal(h.run("textDraft('notes').value"),'Unsaved working A');assert.equal(h.elements.get('workspace').inert,false);
});

test('source document actions return from library to current contract tools',()=>{
 const h=harness();h.setDoc(doc('A'));for(const id of ['sidebar-body','sidebar-workspace','document-library','current-contract','library-back','new-document','document-search','document-switcher','context-toggle'])h.elements.set(id,h.element('div',{id}));h.elements.get('sidebar-workspace').dataset.documentId='A';h.c.window.matchMedia=()=>({matches:true});h.run("navigationState.pane='document';showWorkspacePane=()=>{navigationState.pane='analysis'};setLibraryOpen(true,{focus:false});showDocumentActions()");assert.equal(h.elements.get('sidebar-workspace').hidden,false);assert.equal(h.elements.get('document-library').hidden,true);assert.equal(h.c.document.activeElement,h.elements.get('context-toggle'));assert.equal(h.run('navigationState.sidebarOpen'),true);
});

for(const kind of ['analysis','finding'])for(const destination of ['failed B','committed B','committed C'])test(`visible contract epoch preserves ${kind} completion across ${destination}`,async()=>{
 const h=harness(),mutation=deferred(),reading=deferred(),timers=new Map();let timer=0;h.c.setTimeout=(fn,ms)=>{timers.set(++timer,{fn,ms});return timer;};h.c.clearTimeout=id=>timers.delete(id);
 const finding={id:'f-A',status:'open',note:'',edit_tokens:{status:'s0',note:'n0'}};h.setDoc({...doc('A'),findings:[finding]});h.c.finding=finding;h.setApi((url,options)=>url==='/api/documents/B'?reading.promise:mutation.promise);h.run('schedulePoll=originalSchedulePoll');
 const pending=h.run(kind==='analysis'?'reanalyze()':"updateFinding(finding,{status:'accepted'})");await turn();const selection=h.run("selectDocument('B')");
 if(destination==='committed B'){reading.resolve(doc('B'));await selection;}else if(destination==='committed C'){h.c.nextDoc=doc('C');await h.run("selectDocument('C',{document:nextDoc})");}
 mutation.resolve(kind==='analysis'?{...doc('A'),status:'queued',run_id:'new-A-run',findings:[finding]}:{...finding,status:'accepted',edit_tokens:{status:'s1',note:'n0'}});await pending;
 if(destination==='failed B'){reading.reject(Error('Synthetic B network failure'));await selection;assert.equal(h.run('state.current.id'),'A');if(kind==='analysis'){assert.equal(h.run('state.current.status'),'queued');assert.equal(h.run('state.current.run_id'),'new-A-run');assert.ok(h.run('state.poll'));assert.ok(timers.size>0);}else assert.equal(h.run('state.current.findings[0].status'),'accepted');}
 else {if(destination==='committed C'){reading.reject(Error('Stale B failure'));await selection;}assert.equal(h.run('state.current.id'),destination==='committed B'?'B':'C');assert.equal(h.run('state.current.status'),'ready');assert.equal(h.run('state.current.findings.length'),0);}
});
test('accepted A refresh during pending B keeps library position focus and workspace inert',async()=>{
 const h=harness(),mutation=deferred(),reading=deferred();h.setDoc(doc('A'));
 for(const id of ['document-title','document-full-title','document-breadcrumb','document-meta','profile-select','party-select','context-value','add-files','export-document','personal-summary','context-hint','context-bar','context-toggle','sidebar-body','document-library','sidebar-workspace','document-search'])h.elements.set(id,h.element('div',{id,value:''}));h.elements.get('sidebar-workspace').dataset.documentId='A';h.elements.get('sidebar-body').scrollTop=173;h.elements.get('document-search').focus();
 h.run("renderProgress=()=>{};renderTabs=()=>{};renderViewer=()=>{};syncWorkspaceLayout=()=>{};captureReportReading=()=>{};captureWorkspaceScroll=()=>{};restoreWorkspaceScroll=()=>{};renderDocument=originalRenderDocument;sidebarView.library=true");h.setApi(url=>url==='/api/documents/B'?reading.promise:mutation.promise);const a=h.run('reanalyze()');await turn();const b=h.run("selectDocument('B')");mutation.resolve({...doc('A'),status:'queued',run_id:'new-A'});await a;assert.equal(h.elements.get('workspace').inert,true);assert.equal(h.elements.get('sidebar-body').scrollTop,173);assert.equal(h.c.document.activeElement,h.elements.get('document-search'));reading.reject(Error('B failed'));await b;assert.equal(h.run('state.current.run_id'),'new-A');assert.equal(h.elements.get('workspace').inert,false);
});
test('returning to scrolled library restores selected row focus without hiding search focus',async()=>{
 const h=harness();h.setDoc(doc('A'));for(const id of ['sidebar-body','sidebar-workspace','document-library','current-contract','library-back','new-document','document-search','document-switcher','document-item-B'])h.elements.set(id,h.element('div',{id,value:''}));for(const id of ['document-title','document-full-title','document-breadcrumb','document-meta','profile-select','party-select','context-value','add-files','export-document','personal-summary','context-hint','context-bar','context-toggle'])h.elements.set(id,h.element('div',{id}));h.run("renderProgress=()=>{};renderTabs=()=>{};renderViewer=()=>{};syncWorkspaceLayout=()=>{};captureReportReading=()=>{};captureWorkspaceScroll=()=>{};restoreWorkspaceScroll=()=>{};renderDocument=originalRenderDocument");const library=h.elements.get('document-library'),body=h.elements.get('sidebar-body'),row=h.elements.get('document-item-B'),search=h.elements.get('document-search');library.append(row);library.append(search);body.scrollTop=1209;body.getBoundingClientRect=()=>({top:144,bottom:696});row.getBoundingClientRect=()=>({top:400,bottom:470});search.getBoundingClientRect=()=>({top:-918,bottom:-888});h.elements.get('sidebar-workspace').dataset.documentId='A';h.run('sidebarView.library=true');search.value='saved query';row.focus();h.setApi(async()=>doc('B'));await h.run("selectDocument('B')");h.run('setLibraryOpen(true)');assert.equal(body.scrollTop,1209);assert.equal(search.value,'saved query');assert.equal(h.c.document.activeElement,row);
});

test('library restoration selects a visible neighbor instead of an offscreen stored control',()=>{
 const h=harness();h.setDoc(doc('B'));for(const id of ['sidebar-body','sidebar-workspace','document-library','document-search','document-item-B','document-item-C'])h.elements.set(id,h.element('div',{id,value:''}));const body=h.elements.get('sidebar-body'),search=h.elements.get('document-search'),current=h.elements.get('document-item-B'),neighbor=h.elements.get('document-item-C');h.elements.get('sidebar-workspace').dataset.documentId='B';body.getBoundingClientRect=()=>({top:144,bottom:696});search.getBoundingClientRect=()=>({top:-918,bottom:-888});current.getBoundingClientRect=()=>({top:800,bottom:870});neighbor.getBoundingClientRect=()=>({top:400,bottom:470});h.elements.get('document-library').querySelectorAll=()=>[search,current,neighbor];h.run("sidebarView.libraryTop=1209;sidebarView.libraryFocus={id:'document-search'};setLibraryOpen(true)");assert.equal(body.scrollTop,1209);assert.equal(h.c.document.activeElement,neighbor);
});

for(const creator of ['sample','upload'])for(const navigation of ['pending','failed','committed'])test(`late ${creator} creation preserves newer ${navigation} document selection intent`,async()=>{
 const h=harness(),creation=deferred(),reading=deferred(),notices=[],announcements=[];h.c.creationNotices=notices;h.c.creationAnnouncements=announcements;h.run("state.csrf='test';toast=(message,options)=>creationNotices.push({message,options});announce=message=>creationAnnouncements.push(message)");if(creator==='upload'){collectUploads(h);h.setDoc(doc('A'));h.c.fixtures=[new File(['Synthetic contract'],'synthetic.txt')];}
 h.setApi((url,options={})=>url==='/api/documents/B'?reading.promise:options.method==='POST'?creation.promise:Promise.resolve({documents:[doc('S'),doc('B')]}));
 let pending;if(creator==='sample')pending=h.run("loadSample('employment')");else{h.run('uploadQuickFiles(fixtures)');pending=h.run('uploadWindow.actions.at(-1).onclick()');}await turn();const selected=h.run("selectDocument('B')");
 if(navigation==='failed'){reading.reject(Error('B unavailable'));await selected;}else if(navigation==='committed'){reading.resolve(doc('B'));await selected;}
 creation.resolve(doc('S'));await pending;assert.notEqual(h.run('state.current?.id'),'S');assert.ok(h.run("state.documents.some(d=>d.id==='S')"));assert.ok(notices.some(item=>item.options?.action?.label==='Открыть загруженный договор'));if(creator==='sample')assert.equal(announcements.at(-1),'Учебный пример сохранён в библиотеке.');
 if(navigation==='pending'){reading.resolve(doc('B'));await selected;}if(navigation!=='failed')assert.equal(h.run('state.current.id'),'B');else assert.equal(h.run('state.current?.id'),creator==='upload'?'A':undefined);if(navigation==='failed'){h.setApi(async()=>doc('S'));await notices.find(item=>item.options?.action?.label==='Открыть загруженный договор').options.action.run();assert.equal(h.run('state.current.id'),'S');}
});
for(const order of ['older-first','newer-first'])test(`new upload supersedes older sample automatic navigation ${order}`,async()=>{
 const h=harness(),old=deferred(),fresh=deferred();collectUploads(h);h.run("state.csrf='test';$('modal').open=false");h.c.fixtures=[new File(['Newest contract'],'newest.txt')];h.setApi((url,options={})=>url.startsWith('/api/samples/')?old.promise:options.method==='POST'?fresh.promise:Promise.resolve({documents:[doc('S'),doc('N')]}));const sample=h.run("loadSample('employment')");h.run('uploadQuickFiles(fixtures)');const upload=h.run('uploadWindow.actions.at(-1).onclick()');await turn();
 if(order==='older-first'){old.resolve(doc('S'));await sample;assert.notEqual(h.run('state.current?.id'),'S');fresh.resolve(doc('N'));await upload;}else{fresh.resolve(doc('N'));await upload;old.resolve(doc('S'));await sample;}
 assert.equal(h.run('state.current.id'),'N');assert.ok(h.run("state.documents.some(d=>d.id==='S')"));assert.ok(h.run("state.documents.some(d=>d.id==='N')"));
});

test('sample creation announces opened only when the created document is actually selected',async()=>{
 const h=harness(),announcements=[];h.c.createdAnnouncements=announcements;h.run("state.csrf='test';announce=message=>createdAnnouncements.push(message)");h.setApi(async(url,options={})=>options.method==='POST'?doc('S'):{documents:[doc('S')]});await h.run("loadSample('employment')");assert.equal(h.run('state.current.id'),'S');assert.equal(announcements.at(-1),'Открыт учебный пример. Готовим сводку.');
});

function deferredComposerHarness(provider){
 const h=harness(),saved=[],frames=[];h.c.localStorage=draftStorage();const base={...solDocument('A'),status:'ready',profile:'employment',spans:[{id:'span-A',file_id:'file-A',page:1,text:'Synthetic contract source'}],files:[],messages:[],sol_messages:[]};h.setDoc(base);
 for(const id of ['document-title','document-full-title','document-breadcrumb','document-meta','profile-select','party-select','context-value','add-files','export-document','personal-summary','context-hint','context-bar','context-toggle','sidebar-body','document-library','sidebar-workspace','document-search'])h.elements.set(id,h.element('div',{id,value:''}));h.elements.get('sidebar-workspace').dataset.documentId='A';h.elements.get('workspace').append(h.elements.get('inspector'));
 const byId=h.c.document.getElementById;h.c.document.getElementById=id=>{const el=byId(id);return el?.isConnected===false?null:el;};h.c.CSS={escape:value=>value};h.c.requestAnimationFrame=fn=>frames.push(fn);h.c.makeComposerNode=(tag,attrs={},children)=>{const el=h.element(tag,attrs,children);if(attrs.id)h.elements.set(attrs.id,el);el.closest=selector=>{for(let p=el;p;p=p.parentElement){if(selector.includes('[hidden]')&&(p.hidden||p.inert))return p;if(selector==='#chat-pending'&&p.id==='chat-pending')return p;if(selector==='.chat-compose'&&String(p.class||'').split(' ').includes('chat-compose'))return p;}return null;};return el;};h.c.providerFixture=provider;
 h.run("node=(tag,attrs={},...children)=>makeComposerNode(tag,attrs,children);captureDrafts=originalCaptureDrafts;renderInspector=originalRenderInspector;renderDocument=originalRenderDocument;renderViewer=()=>{};renderProgress=()=>{};state.tab='chat';state.chatProvider=providerFixture;renderDocument()");
 h.answer=deferred();h.readB=deferred();h.saved=saved;h.base=base;h.setApi(async(url,options={})=>{if(url==='/api/documents/B')return h.readB.promise;if(url==='/api/documents/C')return doc('C');if(url.endsWith('/ask')||url.endsWith('/sol-ask'))return h.answer.promise;if(options.method==='PATCH'&&options.body?.chat_draft){saved.push(options.body.chat_draft.question);return {...base,chat_draft:options.body.chat_draft,edit_tokens:{...base.edit_tokens,chat_draft:'chat-'+saved.length}};}throw Error('Unexpected synthetic API '+url);});return h;
}
function composerInput(h,provider){return h.elements.get(provider==='sol'?'sol-chat-input':'chat-input');}
function composerQuestion(h,provider){return h.run(provider==='sol'?'solDraft().question':'chatDraft().value.question');}
for(const provider of ['qwen','sol'])test(`deferred ${provider} answered composer cannot recapture stale DOM on a newer selection`,async()=>{
 const h=deferredComposerHarness(provider),question='Answered synthetic question';let input=composerInput(h,provider);input.value=question;input.oninput({target:input});const submitted=h.run(provider==='sol'?'submitSolQuestion()':'submitQuestion()');await turn();h.elements.get('document-search').focus();const b=h.run("selectDocument('B')");h.answer.resolve({id:'answer-A',answer:'Synthetic answer',question,report_sha256:'a'.repeat(64),source_revision:1});await submitted;assert.equal(composerQuestion(h,provider),'');assert.equal(composerInput(h,provider).value,question,'deferred DOM intentionally still contains old text');await h.run("selectDocument('C')");await h.run('drafts.flush()');assert.equal(h.run('state.current.id'),'C');h.c.oldOwner=h.base;assert.equal(h.run(provider==='sol'?"solDrafts.get(solDraftKey(oldOwner)).question":"drafts.entries.get('A:chat').value.question"),'');if(provider==='qwen')assert.deepEqual(h.saved,[question,'']);h.readB.reject(Error('Stale B failure'));await b;
});
for(const provider of ['qwen','sol'])test(`deferred ${provider} answered composer renders fresh empty input after failed selection`,async()=>{
 const h=deferredComposerHarness(provider),input=composerInput(h,provider);input.value='Answered before failure';input.oninput({target:input});const submitted=h.run(provider==='sol'?'submitSolQuestion()':'submitQuestion()');await turn();h.elements.get('document-search').focus();const b=h.run("selectDocument('B')");h.answer.resolve({id:'answer-A',answer:'Synthetic answer'});await submitted;h.readB.reject(Error('B unavailable'));await b;assert.equal(h.run('state.current.id'),'A');assert.equal(composerQuestion(h,provider),'');assert.equal(composerInput(h,provider).value,'');h.run('captureDrafts()');assert.equal(composerQuestion(h,provider),'');composerInput(h,provider).value='New idle draft after failed navigation';h.run('captureDrafts()');assert.equal(composerQuestion(h,provider),'New idle draft after failed navigation');await h.run('drafts.flush()');
});
for(const provider of ['qwen','sol'])test(`initial ${provider} composer capture survives pending navigation without an answer`,async()=>{
 const h=deferredComposerHarness(provider),input=composerInput(h,provider);input.value='Unsent current draft';h.elements.get('document-search').focus();const b=h.run("selectDocument('B')");h.c.oldOwner=h.base;assert.equal(composerQuestion(h,provider),'Unsent current draft');await h.run("selectDocument('C')");await h.run('drafts.flush()');assert.equal(h.run(provider==='sol'?"solDrafts.get(solDraftKey(oldOwner)).question":"drafts.entries.get('A:chat').value.question"),'Unsent current draft');h.readB.reject(Error('Stale B'));await b;
});
for(const provider of ['qwen','sol'])test(`late ${provider} answer after successful selection leaves neighbor composer untouched`,async()=>{
 const h=deferredComposerHarness(provider),input=composerInput(h,provider);input.value='Old A question';input.oninput({target:input});const submitted=h.run(provider==='sol'?'submitSolQuestion()':'submitQuestion()');await turn();h.elements.get('document-search').focus();const b=h.run("selectDocument('B')");h.readB.resolve(doc('B'));await b;h.run("state.tab='chat';state.chatProvider='qwen';renderInspector()");const neighbor=composerInput(h,'qwen');neighbor.value='New B draft';neighbor.oninput({target:neighbor});h.answer.resolve({id:'answer-A',answer:'Synthetic answer'});await submitted;assert.equal(h.run('state.current.id'),'B');assert.equal(composerQuestion(h,'qwen'),'New B draft');assert.equal(composerInput(h,'qwen').value,'New B draft');assert.equal(h.run('state.current.messages?.length||0'),0);
});
test('new Qwen question edited before pending selection survives the older answer',async()=>{
 const h=deferredComposerHarness('qwen');let input=composerInput(h,'qwen');input.value='First sent question';input.oninput({target:input});const submitted=h.run('submitQuestion()');await turn();input=composerInput(h,'qwen');input.value='New question typed during answer';input.oninput({target:input});h.elements.get('document-search').focus();const b=h.run("selectDocument('B')");h.answer.resolve({id:'answer-A',answer:'First answer'});await submitted;assert.equal(composerQuestion(h,'qwen'),'New question typed during answer');h.readB.reject(Error('B unavailable'));await b;assert.equal(composerInput(h,'qwen').value,'New question typed during answer');
});

test('pending selection capture leaves dirty global Settings input and focus intact',async()=>{
 const h=deferredComposerHarness('qwen');const b=h.run("selectDocument('B')");const settings=renderDirtyGlobalSettings(h);settings.selectionStart=2;settings.selectionEnd=7;h.run('captureDrafts()');assert.equal(settings.value,'Unsaved local model choice');assert.equal(settings.selectionStart,2);assert.equal(settings.selectionEnd,7);assert.equal(h.c.document.activeElement,settings);h.readB.reject(Error('B unavailable'));await b;assert.equal(settings.value,'Unsaved local model choice');assert.equal(h.c.document.activeElement,settings);
});

for(const scenario of [
 {names:['scan.pdf','scan.pdf'],expected:['scan.pdf · Файл 1','scan.pdf · Файл 2']},
 {names:['Договор.docx','scan.pdf','scan.pdf'],expected:['Договор.docx','scan.pdf · Файл 2','scan.pdf · Файл 3']},
 {names:[' scan.pdf ','scan.pdf'],expected:['scan.pdf · Файл 1','scan.pdf · Файл 2']},
 {names:['<img src=x>.pdf','Приложение.pdf'],expected:['<img src=x>.pdf','Приложение.pdf']}
])test(`bundle file labels stay consistent across viewer list source and page for ${JSON.stringify(scenario.names)}`,()=>{
 const files=scenario.names.map((name,i)=>viewerFile(`file-${i+1}`,2,name)),h=viewerHarness(files);const original=JSON.stringify(h.run('state.current.files'));
 for(let pass=0;pass<2;pass++)for(let i=0;i<files.length;i++){
  h.c.targetFile=files[i];h.run('state.fileId=targetFile.id;state.page=2;renderViewer()');const options=h.elements.get('viewer-file').children;assert.deepEqual(options.map(n=>n.textContent),scenario.expected);assert.deepEqual(options.map(n=>n.value),files.map(f=>f.id));assert.ok(h.elements.get('viewer-page-location').textContent.startsWith(scenario.expected[i]+' · '));assert.equal(h.run('state.fileId'),files[i].id);assert.equal(h.run('state.page'),2);assert.ok(h.elements.get('download-original').href.endsWith(`/files/${files[i].id}/original`));
  h.run('globalThis.fileRows=fileList();globalThis.readable=renderReadablePage(targetFile,2);globalThis.originalPage=pageImage(targetFile,2);globalThis.labelChips=sourceChips([targetFile.id+"-2"])');const row=descendants(h.run('fileRows'),n=>n.class==='file-list-row')[i];assert.equal(descendants(row,n=>n.tagName==='STRONG')[0].textContent,scenario.expected[i]);assert.equal(descendants(row,n=>n.tagName==='BUTTON')[0]['aria-label'],'Открыть '+scenario.expected[i]);assert.equal(h.run('readable')['aria-label'],`Текст ${scenario.expected[i]}, страница 2`);assert.equal(descendants(h.run('readable'),n=>n.class==='reading-page-label')[0].textContent,`${scenario.expected[i]} · страница 2`);assert.equal(h.run('originalPage')['aria-label'],`${scenario.expected[i]}, страница 2`);assert.equal(descendants(h.run('originalPage'),n=>n.tagName==='IMG')[0].alt,`${scenario.expected[i]}, страница 2`);assert.ok(descendants(h.run('labelChips'),n=>n.tagName==='BUTTON')[0]['aria-label'].startsWith(scenario.expected[i]+' · '));const open=descendants(row,n=>n.tagName==='BUTTON')[0];open.onclick();assert.equal(h.run('state.fileId'),files[i].id);assert.equal(h.run('state.page'),1);const chip=descendants(h.run('labelChips'),n=>n.tagName==='BUTTON')[0];chip.onclick();assert.equal(h.run('state.fileId'),files[i].id);assert.equal(h.run('state.page'),2);assert.equal(h.run('state.activeSourceId'),files[i].id+'-2');assert.equal(descendants(h.elements.get('source-panel'),n=>n.class==='source-panel-location')[0].textContent,scenario.expected[i]+' · версия 1');
 }
 assert.equal(JSON.stringify(h.run('state.current.files')),original);
});
test('bundle label fallbacks use span names and keep unnamed global file ordinals',()=>{
 const h=viewerHarness([viewerFile('a',1,''),viewerFile('b',1,' '),viewerFile('c',1,'')]);h.run("state.current.spans[0].file_name=' fallback.pdf ';state.current.spans[1].file_name='fallback.pdf';state.current.spans[2].file_name=null;renderViewer();globalThis.rows=fileList()");assert.deepEqual(h.elements.get('viewer-file').children.map(n=>n.textContent),['fallback.pdf · Файл 1','fallback.pdf · Файл 2','Файл 3']);assert.deepEqual(descendants(h.run('rows'),n=>n.tagName==='STRONG').map(n=>n.textContent),['fallback.pdf · Файл 1','fallback.pdf · Файл 2','Файл 3']);
});

for(const mode of ['text','original'])test(`bundle labels refresh cached ${mode} page when a duplicate arrives before source changes`,()=>{
 const h=viewerHarness([viewerFile('a',1,'scan.pdf')]);h.c.labelMode=mode;h.run("state.viewerMode=labelMode;renderViewer();state.current.files.push({id:'b',name:'scan.pdf',pages:1,parsed:false});renderViewer()");assert.deepEqual(h.elements.get('viewer-file').children.map(n=>n.textContent),['scan.pdf · Файл 1','scan.pdf · Файл 2']);const page=h.elements.get('page-view').children[0];assert.equal(page['aria-label'],mode==='text'?'Текст scan.pdf · Файл 1, страница 1':'scan.pdf · Файл 1, страница 1');assert.equal(h.run('state.fileId'),'a');assert.equal(h.run('state.page'),1);assert.equal(h.run('state.current.source_revision'),1);
});

// Версия 2 (health.engine==='v2'): разделы без поддержки неактивны и подписаны «Скоро»; без engine интерфейс не меняется.
for(const engine of ['v2',undefined])test(`unfinished sections are ${engine==='v2'?'marked soon':'untouched'} for engine ${engine}`,async()=>{
  const v2=engine==='v2',h=harness(),requests=[];
  h.setDoc({...doc('A'),findings:[{id:'f1',title:'Finding',severity:'medium',category:'terms',source_ids:[],help:{}}]});h.setApi(async(url,options={})=>{requests.push(url);return doc('A');});
  h.run(`state.health=${JSON.stringify({engine,mode:'rules'})};globalThis.card=findingCard(state.current.findings[0]);`);
  const all=descendants(h.run('card'),()=>true),text=uploadText(h.run('card'));
  const select=all.find(n=>n.tagName==='SELECT'),proposeEdit=all.find(n=>n.tagName==='BUTTON'&&/правк/.test(uploadText(n))),note=all.find(n=>n.tagName==='TEXTAREA'&&n.placeholder);
  // Решения и заметка к замечанию в v2 работают (PATCH /findings/{id}); правки пока «Скоро».
  assert.equal(Boolean(select.disabled),false);assert.equal(Boolean(proposeEdit.disabled),v2);assert.equal(Boolean(note.disabled),false);assert.doesNotMatch(text,/Решения скоро/);
  assert.equal(/Скоро/.test(text),v2);
  assert.equal(h.run("soonTab('tk')&&soonTab('sol')&&soonTab('edits')"),v2);assert.equal(h.run("soonTab('risks')||soonTab('chat')||soonTab('summary')"),false);
  // setTab на неготовый раздел не открывает его и не ходит в сеть
  h.run("renderTabs=()=>{};renderInspector=()=>{};showWorkspacePane=()=>{};setTab('sol')");assert.equal(h.run('state.tab'),v2?'summary':'sol');
  // попытка отправить вопрос по выделению и правку: подсказка вместо запроса
  await h.run("prepareEdit(state.current.findings[0])");assert.equal(requests.filter(u=>/suggestions/.test(u)).length,v2?0:1);
  assert.equal(await h.run("useSourceContext(['s'],'text')"),false);assert.equal(requests.filter(u=>/ask|sol-ask/.test(u)).length,0);
});

test('v2 classic finding card saves decision and note through PATCH findings with CAS tokens',async()=>{
  const h=harness(),requests=[];
  const d=doc('A');d.findings=[{id:'f1',title:'Finding',severity:'medium',category:'terms',source_ids:[],status:'open',note:'',help:{},edit_tokens:{status:'s0',note:'n0'}}];h.setDoc(d);
  h.setApi(async(url,options={})=>{requests.push({url,method:options.method,body:structuredClone(options.body)});const f=h.run('state.current.findings[0]');return {...f,...options.body,expected:undefined,edit_tokens:{status:options.body.status?'s1':f.edit_tokens.status,note:options.body.note!==undefined?'n1':f.edit_tokens.note}};});
  h.run(`state.health={engine:'v2',mode:'rules'};rememberDocumentTokens(state.current);renderInspector=()=>{};globalThis.card=findingCard(state.current.findings[0]);`);
  const all=descendants(h.run('card'),()=>true),select=all.find(n=>n.tagName==='SELECT');
  assert.deepEqual(select.children.map(o=>o.textContent),['Ещё не решил','Спрошу контрагента','Согласен','Не важно']);
  await select.onchange({target:{value:'discuss'}});
  assert.deepEqual(requests[0],{url:'/api/documents/A/findings/f1',method:'PATCH',body:{status:'discuss',expected:{status:'s0'}}});
  assert.equal(h.run('state.current.findings[0].status'),'discuss');
  // после решения карточка перерисовывается (renderInspector): заметку пишем в новой
  const note=descendants(h.run('findingCard(state.current.findings[0])'),n=>n.tagName==='TEXTAREA'&&n.class==='finding-note')[0];
  note.oninput({target:{value:'Спросить про премию'}});await h.run("drafts.flushEntry(drafts.entries.get('A:finding:f1'))");
  assert.deepEqual(requests.at(-1),{url:'/api/documents/A/findings/f1',method:'PATCH',body:{note:'Спросить про премию',expected:{note:'n0'}}});
  assert.equal(h.run('state.current.findings[0].note'),'Спросить про премию');
});

test('v2 classic decision conflict (409) reloads the document instead of overwriting',async()=>{
  const h=harness(),urls=[];
  const d=doc('A');d.findings=[{id:'f1',title:'Finding',status:'open',note:'',edit_tokens:{status:'old',note:'n0'}}];h.setDoc(d);
  const fresh={...doc('A'),findings:[{id:'f1',title:'Finding',status:'accepted',note:'',edit_tokens:{status:'s9',note:'n0'}}]};
  h.setApi(async(url,options={})=>{urls.push(`${options.method||'GET'} ${url}`);if(options.method==='PATCH')throw Object.assign(new Error('Данные изменены в другом окне.'),{code:'edit_conflict'});return fresh;});
  h.run(`state.health={engine:'v2',mode:'rules'};rememberDocumentTokens(state.current);renderDocument=()=>{};renderInspector=()=>{};`);
  assert.equal(await h.run("updateFinding(state.current.findings[0],{status:'resolved'})"),null);
  assert.deepEqual(urls,['PATCH /api/documents/A/findings/f1','GET /api/documents/A']);
  assert.equal(h.run('state.current.findings[0].status'),'accepted');assert.equal(h.run("reviewTokens.get('/api/documents/A/findings/f1').status"),'s9');
});

test('501 not_in_v2 from the server is shown as the soon notice',async()=>{
  const h=harness();h.c.fetch=async()=>({ok:false,status:501,headers:{get:()=>'application/json'},json:async()=>({detail:{code:'not_in_v2',message:'В версии 2 этот раздел пока недоступен.'}})});
  h.c.fetchFixture=true;
  await assert.rejects(()=>h.run("(async()=>{const real=api;return real('/api/settings',{method:'GET'})})()"),/Скоро/);
});
