 'use strict';
const test=require('node:test');
const assert=require('node:assert/strict');
const fs=require('node:fs');
const vm=require('node:vm');
// Reuse the repository fake DOM without registering its existing suite twice.
const support=vm.createContext({require:name=>name==='node:test'?()=>{}:require(name),__dirname,console,setTimeout,clearTimeout,setImmediate,structuredClone,URL,FormData});
vm.runInContext(fs.readFileSync(__dirname+'/test-frontend.cjs','utf8'),support);
const {harness,viewerHarness,descendants,uploadText,doc,deferred}=support;
const turn=()=>new Promise(resolve=>setImmediate(resolve));
function report(text){return {context:{source_revision:1},items:[{id:'item',label:text,text,status:'unreviewed',source_ids:[],assessments:[]}]};}
function fixture(){return {...doc('A','saved'),profile:'employment',files:[{id:'f',parsed:true}],spans:[{id:'s',file_id:'f',page:1}],analysis:{source_revision:1},clause_audit:report('PRIMARY'),clause_audit_variants:{qwen:report('QWEN'),qwen_quality:report('QUALITY')}};}
function panel(h){h.run("globalThis.qualityPanel=fakeNode('div');renderClauseAudit(qualityPanel)");return h.run('qualityPanel');}
function selector(p){return descendants(p,n=>n.tagName==='SELECT'&&n['aria-label']==='Версия отчёта ТК РФ')[0];}
test('report choice class is local, primary by default and scoped to document/source',()=>{
 const h=harness(),requests=[];h.setDoc(fixture());h.setApi(async(...args)=>{requests.push(args);});
 let p=panel(h);assert.ok(selector(p));assert.match(uploadText(p),/PRIMARY/);
 for(const [value,text] of [['qwen','QWEN'],['qwen_quality','QUALITY'],['primary','PRIMARY']]){selector(p).onchange({target:{value}});p=panel(h);assert.match(uploadText(p),new RegExp(text));assert.equal(selector(p).value,value);}
 selector(p).onchange({target:{value:'qwen_quality'}});h.setDoc({...fixture(),status:'analyzing'});p=panel(h);assert.equal(selector(p).value,'qwen_quality');
 h.setDoc({...fixture(),source_revision:2});assert.equal(selector(panel(h)).value,'primary');
 h.setDoc({...fixture(),id:'B'});assert.equal(selector(panel(h)).value,'primary');assert.equal(requests.length,0);assert.equal(h.run('state.current.clause_audit.items[0].text'),'PRIMARY');
});

function action(p){return descendants(p,n=>n.tagName==='BUTTON'&&uploadText(n).includes('Проверить с обоснованием'))[0];}
test('quality launch class disables reasoning, saves notes first and preserves report ownership with one strict POST',async()=>{
 const h=harness(),save=deferred(),start=deferred(),requests=[];h.setDoc(fixture());
 selector(panel(h)).onchange({target:{value:'qwen'}});
 const reports=h.run('JSON.stringify([state.current.clause_audit,state.current.clause_audit_variants])');
 h.run("drafts.set(textDraft('notes'),'latest note',{schedule:false})");
 h.setApi((url,options)=>{requests.push({url,options});return options.method==='PATCH'?save.promise:start.promise;});
 const control=action(panel(h));assert.ok(control);const first=control.onclick(),second=control.onclick();await turn();assert.equal(control.disabled,true);assert.equal(requests.length,1);assert.equal(requests[0].options.method,'PATCH');
 save.resolve({...fixture(),notes:'latest note',edit_tokens:{...doc('A').edit_tokens,notes:'n1'}});await turn();
 const posts=requests.filter(r=>r.options.method==='POST');assert.equal(posts.length,1);assert.equal(posts[0].url,'/api/documents/A/clause-audit');assert.deepEqual(JSON.parse(JSON.stringify(posts[0].options.body)),{quality_profile:'grounded-v1',quality_variant:'standard',reasoning:false,resume_previous:true});
 start.resolve({...fixture(),notes:'latest note',status:'queued'});await Promise.all([first,second]);assert.equal(h.run('state.current.notes'),'latest note');assert.equal(h.run('state.current.clause_audit.items[0].text'),'PRIMARY');assert.equal(h.run('JSON.stringify([state.current.clause_audit,state.current.clause_audit_variants])'),reports);assert.equal(selector(panel(h)).value,'qwen');
});
test('failed note flush retains draft and sends zero quality POSTs',async()=>{
 const h=harness(),requests=[];h.setDoc(fixture());h.run("drafts.set(textDraft('notes'),'UNSAVED',{schedule:false})");
 h.setApi(async(url,options)=>{requests.push({url,options});throw new Error('save failed');});
 const control=action(panel(h));await control.onclick();assert.equal(requests.filter(r=>r.options.method==='POST').length,0);assert.equal(h.run("textDraft('notes').value"),'UNSAVED');assert.equal(h.run("textDraft('notes').dirty"),true);assert.equal(control.disabled,false);
});
test('quality action rejects busy or stale sources and failed POST keeps notes and choice',async()=>{
 for(const change of [{status:'analyzing'},{profile:'services'},{analysis:{source_revision:0}},{clause_audit:{...report('OLD'),stale:true}},{files:[{id:'f',parsed:false}]}]){const h=harness(),requests=[];h.setDoc({...fixture(),...change});h.setApi(async(...args)=>requests.push(args));const control=action(panel(h));assert.ok(!control||control.disabled);if(control)await control.onclick();assert.equal(requests.length,0);}
 const h=harness(),messages=[];h.setDoc(fixture());let p=panel(h);selector(p).onchange({target:{value:'qwen'}});h.c.messages=messages;h.run('toast=message=>messages.push(message)');h.setApi(async()=>{throw Object.assign(new Error('RAW_INTERNAL_POLICY'),{status:409});});await action(panel(h)).onclick();p=panel(h);assert.equal(selector(p).value,'qwen');assert.equal(h.run('state.current.notes'),'saved');assert.equal(action(p).disabled,false);assert.match(messages.at(-1),/[А-Яа-я]/);assert.ok(!messages.at(-1).includes('RAW_INTERNAL_POLICY'));
});

test('quality evidence class separates model conclusion and missing facts, renders all records literally and keeps source navigation',()=>{
 const h=viewerHarness([{id:'f',name:'Contract.pdf',pages:1,parsed:true}]);const d=fixture();d.files=[{id:'f',name:'Contract.pdf',pages:1,parsed:true}];d.spans=[{id:'s',file_id:'f',file_name:'Contract.pdf',page:1,text:'source'}];
 const records=['model_checked','budget_exhausted','prompt_budget_exhausted','unknown'].map((verification_status,index)=>({quality:{verification_status,application:'<script>application'+index+'</script>',fact_explanation:'fact '+index,policy:'DO_NOT_SHOW_POLICY'},provenance:{fact_pack_hash:'DO_NOT_SHOW_HASH'}}));
 d.clause_audit_variants.qwen_quality.items=[{id:'i',label:'CLAUSE',text:'clause',status:'needs_documents',has_possible_conflict:true,model_assessment_status:'possible_conflict',completeness:{needs_documents:true,needs_source_confirmation:true},document_dependencies:['Missing annex'],source_ids:['s'],quality_records:records,assessments:[]}];h.setDoc(d);
 let p=panel(h);selector(p).onchange({target:{value:'qwen_quality'}});p=panel(h);const text=uploadText(p);
 for(const expected of ['Вывод модели','Что требует уточнения','Проверка обоснования моделью','Обоснование проверено моделью','<script>application0</script>','<script>application3</script>','Missing annex'])assert.ok(text.includes(expected),expected);
 assert.match(text,/Лимит проверки обоснования достигнут/);assert.match(text,/Не хватило места для проверки обоснования/);assert.match(text,/Проверка обоснования не завершена/);assert.ok(!text.includes('DO_NOT_SHOW'));assert.equal(descendants(p,n=>n.tagName==='SCRIPT').length,0);
 const chip=descendants(p,n=>n.tagName==='BUTTON'&&uploadText(n).includes('стр. 1'))[0];assert.ok(chip);chip.onclick();assert.equal(h.run('state.fileId'),'f');assert.equal(h.run('state.page'),1);assert.deepEqual(Array.from(h.run('state.sourceIds')),['s']);
 selector(p).onchange({target:{value:'primary'}});assert.ok(!uploadText(panel(h)).includes('Проверка обоснования моделью'));
});
test('assessment-attached quality records render while unknown typed values never become object text',()=>{
 const h=harness(),d=fixture();d.clause_audit_variants.qwen_quality.items[0].assessments=[{status:'unreviewed',explanation:'legacy',quality_record:{quality:{verification_status:'unsupported',application:{unsafe:'HIDDEN'},fact_explanation:'FACT'}}}];h.setDoc(d);let p=panel(h);selector(p).onchange({target:{value:'qwen_quality'}});const text=uploadText(panel(h));assert.match(text,/FACT/);assert.match(text,/Обоснование не подтверждено моделью/);assert.ok(!text.includes('[object Object]'));assert.ok(!text.includes('HIDDEN'));
});

test('same-document report refresh preserves selected version and restores selector focus',()=>{
 const h=harness();h.setDoc(fixture());
 const src=fs.readFileSync(__dirname+'/../app/static/app.js','utf8');h.run(src.slice(src.indexOf('function renderInspector('),src.indexOf('function viewerPageCount(')));
 const byId=h.c.document.getElementById;h.c.document.getElementById=id=>byId(id)||descendants(h.elements.get('inspector'),n=>n.id===id)[0]||null;
 h.run("state.tab='tk';renderInspector()");let select=selector(h.elements.get('inspector'));select.focus();select.onchange({target:{value:'qwen_quality'}});
 select=selector(h.elements.get('inspector'));assert.equal(h.c.document.activeElement,select);assert.equal(select.value,'qwen_quality');
 h.setDoc({...fixture(),status:'analyzing'});h.run('renderInspector()');select=selector(h.elements.get('inspector'));assert.equal(select.value,'qwen_quality');assert.equal(h.c.document.activeElement,select);
});

test('quality completeness uses typed flags and bounded reasons without trusting enum property names',()=>{
 const h=harness(),d=fixture();d.clause_audit_variants.qwen_quality.items[0]={...d.clause_audit_variants.qwen_quality.items[0],model_assessment_status:'__proto__',completeness:{assessment_complete:false,missing_attachment:true,document_dependencies:['ANNEX_REQUIRED'],source_reasons:['SOURCE_UNCLEAR',{},'x'.repeat(2401)]},quality_records:[{quality:{verification_status:'__proto__',application:'safe'}}]};h.setDoc(d);let p=panel(h);selector(p).onchange({target:{value:'qwen_quality'}});const text=uploadText(panel(h));for(const expected of ['Нужно приложение','Проверка пункта не завершена','ANNEX_REQUIRED','SOURCE_UNCLEAR','Проверка обоснования не завершена'])assert.ok(text.includes(expected),expected);assert.ok(!text.includes('[object Object]'));assert.ok(!text.includes('x'.repeat(2401)));
});


test('literal TK locator preserves 600-item source order and dual-needs queues',()=>{
 const h=harness(),d=fixture();d.clause_audit.items=Array.from({length:600},(_,i)=>({id:'i'+i,label:'Пункт '+(i%3),text:i===180||i===420?'UNIQUE_PHRASE':'ordinary',status:'needs_documents',completeness:{needs_documents:true,needs_source_confirmation:true,assessment_complete:false},source_ids:[]}));h.setDoc(d);let p=panel(h);const search=descendants(p,n=>n.id==='audit-item-search')[0];search.oninput({target:{value:'unique_phrase'}});p=panel(h);assert.deepEqual(Array.from(descendants(p,n=>n.dataset?.auditItem),n=>n.dataset.auditItem),['i180','i420']);
 for(const value of ['needs_documents','needs_source_confirmation','unreviewed']){descendants(p,n=>n.id==='audit-item-filter')[0].onchange({target:{value}});p=panel(h);assert.equal(descendants(p,n=>n.dataset?.auditItem).length,2);}assert.match(uploadText(p),/Очереди могут пересекаться/);
});
test('report reading class restores variant search filter disclosures and rejects changed report identity',()=>{
 const h=harness();h.setDoc(fixture());let p=panel(h);descendants(p,n=>n.id==='audit-item-search')[0].oninput({target:{value:'PRIMARY'}});descendants(p,n=>n.id==='audit-item-filter')[0].onchange({target:{value:'unreviewed'}});p=panel(h);selector(p).onchange({target:{value:'qwen_quality'}});p=panel(h);descendants(p,n=>n.id==='audit-item-search')[0].oninput({target:{value:'QUALITY'}});selector(panel(h)).onchange({target:{value:'primary'}});p=panel(h);assert.equal(descendants(p,n=>n.id==='audit-item-search')[0].value,'PRIMARY');assert.equal(descendants(p,n=>n.id==='audit-item-filter')[0].value,'unreviewed');
 h.setDoc({...fixture(),notes:'notes-only'});assert.equal(descendants(panel(h),n=>n.id==='audit-item-search')[0].value,'PRIMARY');h.setDoc({...fixture(),source_revision:2});assert.equal(descendants(panel(h),n=>n.id==='audit-item-search')[0].value,'');
});
test('resume eligibility only starts after explicit check and sends server descriptor unchanged',async()=>{
 const h=harness(),requests=[],descriptor={resume_previous:true,quality_profile:'legacy',reasoning:true,expected_report_identity:'a'.repeat(64)};h.setDoc(fixture());h.run("globalThis.resume=fakeNode('div');flushBeforeAction=async()=>true");h.setApi(async(url,options={})=>{requests.push({url,options});return options.method==='POST'?{...fixture(),status:'queued'}:{allowed:true,connectivity:'not_checked',held_as_of:'2026-10-27',saved_report_identity:'a'.repeat(64),resume_request:descriptor};});await h.run('checkAuditResume(resume)');assert.equal(requests.length,1);assert.match(uploadText(h.run('resume')),/Соединение с моделью не проверялось/);const proceed=descendants(h.run('resume'),n=>n.tagName==='BUTTON')[0];await proceed.onclick();assert.equal(requests.length,2);assert.deepEqual(JSON.parse(JSON.stringify(requests[1].options.body)),descriptor);
});
