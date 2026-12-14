/* Пункт. No remote assets, no HTML rendering of document or model text. */
// ОТКЛЮЧЕНО 14.12.2026: это «Расширенный режим», сервер его больше не показывает (punkt_v2/api.py, маршрут classic).
// Код и тесты (scripts/test-frontend.cjs и др.) оставлены, чтобы режим можно было вернуть.
'use strict';

const $ = (id) => document.getElementById(id);
const SVG_NS = 'http://www.w3.org/2000/svg';
const ICONS = {
  'chevron-down':['M6 9l6 6 6-6'],
  'arrow-left':['M12 5l-7 7 7 7','M5 12h14'],
  plus:['M12 5v14','M5 12h14'], search:['M21 21l-4.4-4.4','M19 10.5a8.5 8.5 0 1 1-17 0 8.5 8.5 0 0 1 17 0'],
  file:['M14 2H6a2 2 0 0 0-2 2v16a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2V8z','M14 2v6h6','M8 13h8','M8 17h5'],
  upload:['M12 16V3','M7 8l5-5 5 5','M4 15v5a1 1 0 0 0 1 1h14a1 1 0 0 0 1-1v-5'],
  download:['M12 3v13','M7 11l5 5 5-5','M4 17v4h16v-4'],
  lock:['M5 10h14v11H5z','M8 10V7a4 4 0 0 1 8 0v3','M12 15v2'],
  settings:['M12 8a4 4 0 1 0 0 8 4 4 0 0 0 0-8','M12 2v3','M12 19v3','M2 12h3','M19 12h3','M5 5l2 2','M17 17l2 2','M5 19l2-2','M17 7l2-2'],
  menu:['M4 6h16','M4 12h16','M4 18h16'], close:['M6 6l12 12','M18 6L6 18'],
  'chevron-right':['M9 5l7 7-7 7'], 'chevron-left':['M15 5l-7 7 7 7'], 'arrow-right':['M4 12h16','M14 6l6 6-6 6'],
  edit:['M16 3l5 5-12 12-6 1 1-6z','M13 6l5 5'], paperclip:['M21 11l-8 8a6 6 0 0 1-8-8l9-9a4 4 0 0 1 6 6L10 18a2 2 0 0 1-3-3l9-9'],
  more:['M5 12h.01','M12 12h.01','M19 12h.01'], check:['M5 12l4 4L19 6'],
  shield:['M12 3l8 3v6c0 5-8 9-8 9S4 17 4 12V6z','M8 12l3 3 5-6'],
  spark:['M12 3l2.5 6.5L21 12l-6.5 2.5L12 21l-2.5-6.5L3 12l6.5-2.5z'],
  warning:['M12 3L2 21h20z','M12 9v5','M12 17h.01'], info:['M12 22a10 10 0 1 0 0-20 10 10 0 0 0 0 20','M12 11v6','M12 7h.01'],
  quote:['M4 5h6v7H5c0 4 2 6 4 7','M14 5h6v7h-5c0 4 2 6 4 7'],
  message:['M21 15a3 3 0 0 1-3 3H7l-5 4V5a3 3 0 0 1 3-3h13a3 3 0 0 1 3 3z','M6 8h11','M6 12h8'],
  list:['M8 6h13','M8 12h13','M8 18h13','M3 6h.01','M3 12h.01','M3 18h.01'],
  note:['M4 3h16v18H4z','M8 8h8','M8 12h8','M8 16h5'],
  external:['M15 3h6v6','M10 14L21 3','M18 13v8H3V6h8'],
  copy:['M8 8h12v13H8z','M16 8V3H3v13h5'],
  trash:['M3 6h18','M9 6V3h6v3','M5 6l1 15h12l1-15','M10 10v7','M14 10v7'],
  history:['M3 11a9 9 0 1 1 2 7','M3 3v8h8','M12 7v6l4 2'],
  repeat:['M20 7a8 8 0 0 0-14-3L3 7','M3 2v5h5','M4 17a8 8 0 0 0 14 3l3-3','M16 17h5v5'],
  eye:['M2 12s4-7 10-7 10 7 10 7-4 7-10 7-10-7-10-7','M15 12a3 3 0 1 1-6 0 3 3 0 0 1 6 0'],
  briefcase:['M3 7h18v14H3z','M8 7V3h8v4','M3 12h18','M10 12v3h4v-3'],
  scale:['M12 3v18','M4 21h16','M4 7h16','M5 7L1 15h8z','M19 7l-4 8h8z'],
  send:['M22 2L9 15','M22 2l-7 20-6-7-7-6z'],
  stop:['M5 5h14v14H5z'], monitor:['M3 3h18v14H3z','M12 17v4','M8 21h8'],
  layers:['M12 2L2 7l10 5 10-5z','M2 12l10 5 10-5','M2 17l10 5 10-5'],
  undo:['M3 9h11a7 7 0 0 1 0 14','M3 9l6-6','M3 9l6 6'],
  fit:['M3 5v14','M21 5v14','M9 8l-4 4 4 4','M15 8l4 4-4 4','M5 12h14'],
  link:['M10 13a5 5 0 0 0 7 0l4-4a5 5 0 0 0-7-7l-2 2','M14 11a5 5 0 0 0-7 0l-4 4a5 5 0 0 0 7 7l2-2'],
};
function icon(name) {
  const svg = document.createElementNS(SVG_NS, 'svg');
  svg.setAttribute('viewBox', '0 0 24 24'); svg.setAttribute('class', 'icon'); svg.setAttribute('aria-hidden', 'true');
  for (const d of (ICONS[name] || ICONS.file)) { const path = document.createElementNS(SVG_NS,'path'); path.setAttribute('d',d); svg.append(path); }
  return svg;
}
function node(tag, attrs = {}, ...children) {
  const n = document.createElement(tag);
  for (const [key,value] of Object.entries(attrs)) {
    if (value == null || value === false) continue;
    if (key === 'class') n.className = value;
    else if (key === 'text') n.textContent = String(value);
    else if (key === 'dataset') Object.assign(n.dataset,value);
    else if (key.startsWith('on') && typeof value === 'function') n.addEventListener(key.slice(2),value);
    else if (key in n && !key.startsWith('aria-') && key !== 'role') n[key] = value;
    else n.setAttribute(key, value === true ? '' : String(value));
  }
  for (const child of children.flat(Infinity)) if (child != null && child !== false) n.append(child instanceof Node ? child : document.createTextNode(String(child)));
  return n;
}
function button(label, click, cls='secondary', ico) {
  return node('button',{type:'button',class:`button ${cls}`,onclick:click},ico?icon(ico):null,label);
}
function badge(label, tone='') { return node('span',{class:`badge ${tone}`},label); }
function notice(text, tone='') { return node('div',{class:`inline-notice ${tone}`},icon(tone==='warning'?'warning':'info'),node('span',{},text)); }
function emptyPanel(title,text,ico='file') {return node('div',{class:'empty-panel'},icon(ico),node('h3',{},title),node('p',{},text));}
function option(value,label,selected) {return node('option',{value,selected:value===selected},label);}
function display(value) { if(value==null)return ''; if(typeof value==='string')return value; if(Array.isArray(value))return value.map(display).join('; '); if(typeof value==='object')return Object.entries(value).map(([k,v])=>`${k}: ${display(v)}`).join('; '); return String(value); }
function arr(value) { return Array.isArray(value)?value:[]; }
function dateLabel(value,withTime=false) { if(!value)return 'Дата не указана'; const d=new Date(value); if(Number.isNaN(d.getTime()))return String(value); return new Intl.DateTimeFormat('ru-RU',{day:'numeric',month:'short',...(withTime?{hour:'2-digit',minute:'2-digit'}:{})}).format(d); }
function sizeLabel(bytes) { return bytes>1024*1024?`${(bytes/1024/1024).toFixed(1)} МБ`:`${Math.max(1,Math.round(bytes/1024))} КБ`; }
function plural(n,forms) {const x=Math.abs(n)%100,y=x%10;return forms[(x>10&&x<20)?2:(y===1?0:(y>=2&&y<=4?1:2))];}

const PROFILES={auto:'Определить автоматически',employment:'Трудовой договор',services:'Услуги и подряд',supply:'Поставка / купля-продажа',lease:'Аренда',other:'Другой договор'};
const PARTIES={neutral:'Обе стороны',employee:'Работник',employer:'Работодатель',client:'Заказчик',provider:'Исполнитель',buyer:'Покупатель',seller:'Продавец',tenant:'Арендатор',landlord:'Арендодатель'};
const STATUS={queued:'В очереди',parsing:'Читаем документ',analyzing:'Анализируем',cancelling:'Останавливаем обработку',ready:'Разбор завершён',partial:'Разбор с ограничениями',error:'Ошибка обработки',cancelled:'Остановлен'};
const FIELD_STATUS={found:'Найдено',missing:'Не найдено в тексте',unclear:'Нужно уточнить',needs_attachment:'Нужно приложение',not_applicable:'Не применимо',unreadable:'Не удалось прочитать',conflict:'Есть противоречие',unsupported:'Не проверяется'};
const FINDING_STATUS={open:'Ещё не решил',discuss:'Спрошу контрагента',accepted:'Согласен',resolved:'Не важно'};
const CATEGORY={legal:'Правовой вопрос',commercial:'Условия для вас',ambiguity:'Неоднозначность',missing:'Недостаточно данных'};
const SEVERITY={high:'Высокий приоритет',medium:'Стоит обсудить',low:'Обратите внимание'};
const EDIT_STATUS={proposed:'Предложение',accepted:'Принято в рабочий вариант',rejected:'Отклонено',custom:'Ваша редакция'};
const PROCESSING=new Set(['queued','parsing','analyzing','cancelling']);
const MAX_LLM_TIMEOUT=1800;
const pendingCancellations=new Set();
const pendingReanalyses=new Set();
const state={csrf:'',health:null,legal:null,settings:null,documents:[],current:null,tab:'summary',sourceIds:[],fileId:null,page:1,zoom:1,viewerMode:'text',selection:null,uploading:false,filter:'all',poll:null,selectSequence:0,selectionAttempt:0,renderKey:'',asking:false,pendingQuestion:'',generatingEdit:null,connectionError:null,booting:false};
// Версия 2 (в /api/health поле engine:'v2'): разделов, которых там ещё нет, не прячем и не ломаем.
// Кнопка неактивна, рядом подпись «Скоро», во всплывающей подсказке причина.
const SOON_TEXT='Скоро: в версии 2 этот раздел ещё не готов.';
const SOON_TABS=new Set(['tk','sol','edits']);
function isV2(){return state.health?.engine==='v2';}
function soonTab(id){return isV2()&&SOON_TABS.has(id);}
function markSoon(el,{badge=true}={}){
  el.disabled=true;el.setAttribute('aria-disabled','true');el.setAttribute('title',SOON_TEXT);el.classList.add('is-soon');
  if(badge&&el.tagName==='BUTTON'&&!el.dataset.soon)el.append(node('span',{class:'soon-badge'},'Скоро'));
  el.dataset.soon='true';return el;
}
function soonIf(el,opts){return isV2()?markSoon(el,opts):el;}
const STORAGE_KEY='punkt.view.v1';
let savedView={};try{savedView=JSON.parse(localStorage.getItem(STORAGE_KEY)||'{}')||{};}catch{savedView={};}
const deletedDraftDocuments=new Set();
const DOCUMENT_DELETION_PREFIX='punkt.deleted.v1:';
function hasDocumentDeletionMarker(id){if(!id)return false;try{return localStorage.getItem(DOCUMENT_DELETION_PREFIX+encodeURIComponent(id))==='1';}catch{return false;}}
function knownDeletedDocument(id){return Boolean(id)&&(deletedDraftDocuments.has(id)||hasDocumentDeletionMarker(id));}
const READING_STORAGE_KEY='punkt.reading.v1';
const documentReadingViews=new Map();
const pendingReadingCleanup=new Set();
try{for(const v of readStoredReadingViews().slice(-12))documentReadingViews.set(v.documentId,v);}catch{/* Reading history is optional. */}
function persistentReadingView(value){
  const record=JSON.parse(JSON.stringify(value,(key,v)=>key==='search'&&typeof v==='string'?v.slice(0,200):v));
  record.reportViews=Object.fromEntries(Object.entries(record.reportViews||{}).slice(-8));
  for(const reading of Object.values(record.reportViews)){if(Array.isArray(reading.expanded))reading.expanded=reading.expanded.slice(0,200);if(Array.isArray(reading.disclosures))reading.disclosures=reading.disclosures.slice(0,200);}
  if(JSON.stringify(record).length>50000){record.reportViews={};record.workspaceReading=null;record.solReview=null;record.sourceIds=record.sourceIds.slice(0,100);}
  return record;
}
function readStoredReadingViews({includePending=false}={}){
  const raw=localStorage.getItem(READING_STORAGE_KEY),records=raw===null?[]:JSON.parse(raw);
  if(!Array.isArray(records)||records.some(v=>!v||Array.isArray(v)||typeof v.documentId!=='string'))throw new Error('Reading history identity is unknown.');
  return includePending?records:records.filter(record=>!pendingReadingCleanup.has(record.documentId)&&!knownDeletedDocument(record.documentId));
}
function syncReadingViews(records){
  const valid=record=>record&&typeof record.documentId==='string'&&!pendingReadingCleanup.has(record.documentId)&&!knownDeletedDocument(record.documentId);
  const merged=new Map([...documentReadingViews.values()].filter(valid).map(record=>[record.documentId,record]));
  for(const record of records.filter(valid))merged.set(record.documentId,record);
  documentReadingViews.clear();for(const record of [...merged.values()].slice(-12))documentReadingViews.set(record.documentId,record);
}
function storedReadingViews(records){const bounded=records.filter(record=>!pendingReadingCleanup.has(record.documentId)&&!knownDeletedDocument(record.documentId)).slice(-12);while(bounded.length>1&&JSON.stringify(bounded).length>100000)bounded.shift();return JSON.stringify(bounded);}
function rememberReadingView(v){
  if(pendingReadingCleanup.has(v.documentId)||knownDeletedDocument(v.documentId)){documentReadingViews.delete(v.documentId);throw new Error('Reading cleanup is still pending for this document.');}
  v.reportViews=Object.fromEntries(Object.entries(v.reportViews||{}).slice(-8));
  documentReadingViews.delete(v.documentId);documentReadingViews.set(v.documentId,structuredClone(v));
  while(documentReadingViews.size>12)documentReadingViews.delete(documentReadingViews.keys().next().value);
  // Merge this document into current storage; another window owns its own records.
  const records=readStoredReadingViews().filter(record=>record.documentId!==v.documentId);
  records.push(persistentReadingView(v));
  const encoded=storedReadingViews(records);syncReadingViews(JSON.parse(encoded));documentReadingViews.set(v.documentId,structuredClone(v));
  localStorage.setItem(READING_STORAGE_KEY,encoded);
}
function forgetDocumentReading(id){
  documentReadingViews.delete(id);pendingReadingCleanup.add(id);let cleaned=true;
  if(savedView.documentId===id)savedView={};
  try{
    const records=readStoredReadingViews({includePending:true}),remaining=records.filter(record=>!pendingReadingCleanup.has(record.documentId)&&!knownDeletedDocument(record.documentId));
    syncReadingViews(remaining);
    if(remaining.length!==records.length)localStorage.setItem(READING_STORAGE_KEY,JSON.stringify(remaining));
  }catch{cleaned=false;}
  try{
    const raw=localStorage.getItem(STORAGE_KEY);
    if(raw!==null){
      const stored=JSON.parse(raw);
      if(!stored||typeof stored.documentId!=='string')throw new Error('Reading view identity is unknown.');
      if(stored.documentId===id)localStorage.removeItem(STORAGE_KEY);
    }
  }catch{cleaned=false;}
  if(cleaned)pendingReadingCleanup.delete(id);
  return cleaned;
}

function captureDocumentReading(){
  if(!state.current)return;captureReportReading();captureWorkspaceScroll();
  state.readingPositions=state.readingPositions||{};state.readingPositions[state.tab]=$('inspector')?.scrollTop||0;persistView();
}

function persistView(){if(!state.current||isDeletedDocument(state.current.id))return;const v={documentId:state.current.id,sourceIds:state.sourceIds.slice(),activeSourceId:state.activeSourceId||null,fileId:state.fileId,fileSha256:arr(state.current.files).find(f=>f.id===state.fileId)?.sha256||null,page:state.page,tab:state.tab,zoom:state.zoom,viewerMode:state.viewerMode,chatProvider:state.chatProvider||'qwen',solFindingId:state.solFindingId||null,sourceRevision:state.current.source_revision,lastIssueTab:state.lastIssueTab||null,auditFilter:typeof auditFilter==='string'?auditFilter:'all',solReview:state.solReview||null,reportViews:state.reportViews||{},auditSavedChoice:{...auditReportChoice},filter:state.filter,readingPositions:state.readingPositions||{},workspaceReading:state.workspaceReading||null,pane:navigationState.pane,solReportSha256:state.current.sol_report?.report_sha256||null,viewerPosition:{top:$('viewer-scroll')?.scrollTop||0,left:$('viewer-scroll')?.scrollLeft||0}};try{rememberReadingView(v);localStorage.setItem(STORAGE_KEY,JSON.stringify(persistentReadingView(v)));savedView=v;}catch{if(!state.viewStorageError){state.viewStorageError=true;toast('Не удалось сохранить положение в браузере. Текущий текст остаётся в окне.',{error:true,persistent:true,action:{label:'Повторить сохранение',run:()=>{state.viewStorageError=false;persistView();return !state.viewStorageError;}}});}}}

let csrfRefresh=null;
function sameOriginRequest(path){
  try{const base=globalThis.location?.href||window.location?.href||'http://punkt.local/';return new URL(path,base).origin===new URL(base).origin;}catch{return false;}
}
async function refreshedCsrf(previous){
  if(state.csrf&&state.csrf!==previous)return state.csrf;
  if(!csrfRefresh){
    csrfRefresh=(async()=>{
      try{
        const response=await fetch('/api/health',{method:'GET',headers:{Accept:'application/json'},credentials:'same-origin',redirect:'error'});
        if(!response.ok||!(response.headers.get('content-type')||'').includes('application/json'))return null;
        const data=await response.json(),token=data?.csrf_token;
        if(typeof token!=='string'||!token.trim())return null;
        state.csrf=token;return token;
      }catch{return null;}
    })().finally(()=>{csrfRefresh=null;});
  }
  return csrfRefresh;
}
async function api(path,{method='GET',body,signal,documentPoll=null}={}) {
  const headers={Accept:'application/json'},mutation=!['GET','HEAD'].includes(method.toUpperCase());
  if(documentPoll?.etag)headers['If-None-Match']=documentPoll.etag;
  if(mutation)headers['X-CSRF-Token']=state.csrf;
  if(body!==undefined && !(body instanceof FormData)){headers['Content-Type']='application/json';body=JSON.stringify(body);}
  for(let attempt=0;attempt<2;attempt++){
    let response;
    try{response=await fetch(path,{method,headers:{...headers},body,signal,credentials:'same-origin',redirect:'error'});}catch(error){if(error.name==='AbortError')throw error;throw new Error('Нет соединения с локальным сервисом. Убедитесь, что приложение запущено, и повторите действие.');}
    if(documentPoll&&response.status===304)return {notModified:true,etag:response.headers.get('etag')};
    const type=response.headers.get('content-type')||'';let data;
    try{data=type.includes('application/json')?await response.json():null;}catch{throw new Error('Сервис вернул повреждённый ответ. Повторите действие.');}
    if(!response.ok){
      const detail=data?.detail,error=new Error(typeof detail==='string'?detail:detail?.message||`Не удалось выполнить действие (HTTP ${response.status}).`);
      error.code=detail?.code||data?.code;error.status=response.status;error.fields=detail?.fields;
      if(response.status===501&&error.code==='not_in_v2')error.message=SOON_TEXT;
      const missingDocument=method==='GET'&&response.status===404&&String(path).match(/^\/api\/documents\/([^/?]+)(?:\?.*)?$/);if(missingDocument)observeDocumentDeletion(decodeURIComponent(missingDocument[1]));
      if(attempt===0&&mutation&&sameOriginRequest(path)&&response.status===403&&error.code==='csrf'&&!signal?.aborted){
        const token=await refreshedCsrf(headers['X-CSRF-Token']);
        if(token&&token!==headers['X-CSRF-Token']&&!signal?.aborted){headers['X-CSRF-Token']=token;continue;}
      }
      throw error;
    }
    if(!data)throw new Error('Ответ сервиса не соответствует ожидаемому формату.');
    return documentPoll?{data,notModified:false,etag:response.headers.get('etag')}:data;
  }
}
function toast(message,{error=false,undo=null,action=null,persistent=false}={}) {
  const previous=document.activeElement;
  const item=node('div',{class:`toast ${error?'error':''}`,role:error?'alert':'status'},icon(error?'warning':'check'),node('span',{},message));
  let timer=null,busy=false;
  const dismiss=()=>{
    const ownedFocus=item.contains(document.activeElement);
    clearTimeout(timer);item.remove();
    if(ownedFocus)(canFocus(previous)&&!['BODY','HTML'].includes(previous.tagName)?previous:workspaceFocusTarget())?.focus({preventScroll:true});
  };
  item.dismiss=dismiss;
  const run=async(control,operation)=>{
    if(busy)return;busy=true;control.setAttribute('aria-busy','true');
    try{if(await operation()!==false)dismiss();}catch(e){toast(e.message,{error:true});}
    finally{busy=false;control.setAttribute('aria-busy','false');}
  };
  if(undo){const control=node('button',{type:'button',onclick:()=>run(control,undo)},'Отменить');item.append(control);}
  if(action){const control=node('button',{type:'button',onclick:()=>run(control,action.run)},action.label);item.append(control);}
  item.append(node('button',{type:'button',class:'toast-close','aria-label':'Закрыть уведомление',onclick:dismiss},'×'));
  $('toast-region').append(item);
  if(!persistent&&!undo&&!action)timer=setTimeout(()=>{timer=null;if(!item.contains(document.activeElement)&&!item.matches?.(':hover'))dismiss();},8000);
  return item;
}
function announce(text){$('sr-announcement').textContent=text;}
function closeModal(){if(navigationState.modalBack){const back=navigationState.modalBack;navigationState.modalBack=null;back();return;}if($('modal').open)$('modal').close();}
function modal(title,description,body,actions=[],{wide=false,documentId=null}={}) {
  const d=$('modal'),wasOpen=d.open,previous=focusedControl(d);navigationState.modalBack=null;d.dataset.documentId=documentId||'';
  if(!wasOpen){setSidebarOpen(false,{focus:false});navigationState.modalReturn=focusedControl(document.body);}
  d.classList.toggle('wide',wide);
  const heading=node('h2',{id:'modal-title',tabIndex:-1},title);
  const header=node('div',{class:'modal-header'},node('div',{},heading,description?node('p',{},description):null),node('button',{type:'button',class:'icon-button','aria-label':'Закрыть окно',onclick:closeModal},icon('close')));
  $('modal-content').replaceChildren(...[header,node('div',{class:'modal-body'},body),actions.length?node('div',{class:'modal-footer'},actions):null].filter(Boolean));
  d.setAttribute('aria-labelledby','modal-title');
  if(!wasOpen){d.showModal();heading.focus({preventScroll:true});}
  else if(!restoreControl(previous,d,heading))heading.focus({preventScroll:true});
  return d;
}
function modalError(container,error){let n=container.querySelector('.modal-error');if(!n){n=node('div',{class:'modal-error',role:'alert'});container.append(n);}n.textContent=error.message||String(error);}
function safeExternal(url){try{const u=new URL(url);return ['https:','http:'].includes(u.protocol)?u.href:null;}catch{return null;}}
function source(id){return arr(state.current?.spans).find(s=>s.id===id);}
function sourceLabel(s){return s?`${s.clause?`п. ${s.clause}`:`стр. ${s.page}`}${s.clause?` · стр. ${s.page}`:''}${s.geometry==='page'?' · привязка к странице':''}`:'Источник недоступен';}
function bundleFileLabel(fileId,fallbackName='',document=state.current){
  const files=arr(document?.files),spans=arr(document?.spans),filename=value=>typeof value==='string'?value.trim():'';
  const names=files.map(file=>filename(file.name)||filename(spans.find(span=>span.file_id===file.id&&filename(span.file_name))?.file_name));
  const index=files.findIndex(file=>file.id===fileId),name=filename(files[index]?.name)||filename(fallbackName)||names[index]||'';
  return index>=0&&(!name||names.some((other,i)=>i!==index&&other===name))?`${name?`${name} · `:''}Файл ${index+1}`:name;
}
function sourceChips(ids){
  const wrap=node('div',{class:'source-chips'}),files=arr(state.current?.files),spans=arr(state.current?.spans);
  const requested=[...new Set(arr(ids))],selected=requested.map(source).filter(Boolean);
  for(const id of requested){
    const s=source(id);if(!s)continue;
    const index=files.findIndex(f=>f.id===s.file_id),fileLabel=bundleFileLabel(s.file_id,s.file_name);
    const base=sourceLabel(s),collision=index>=0&&selected.some(other=>other.id!==s.id&&other.file_id===s.file_id&&sourceLabel(other)===base);
    const fragment=collision?spans.filter(other=>other.file_id===s.file_id&&sourceLabel(other)===base).findIndex(other=>other.id===s.id)+1:0;
    const location=`${base}${fragment?` · фрагмент ${fragment}`:''}`,fullLabel=[fileLabel,location].filter(Boolean).join(' · ');
    wrap.append(node('button',{type:'button',class:'source-chip','aria-pressed':state.sourceIds.includes(id)?String((state.activeSourceId||state.sourceIds[0])===id):null,title:fullLabel,'aria-label':fullLabel,onclick:()=>openSources(requested,{activeSourceId:id})},icon('quote'),node('span',{class:'source-chip-label'},files.length>1?fullLabel:location)));
  }
  return wrap;
}

function renderHealth(){
  const h=state.health,rules=h?.mode==='rules',available=Boolean(h?.model_available),invalid=h?.model_check==='invalid_settings'||Boolean(h?.settings_error);
  $('health-orb').className=`status-orb ${!h||invalid?'error':rules||available?'good':'warning'}`;
  $('health-title').textContent=!h?'Приложение недоступно':invalid?'Проверьте настройки':rules||!available?'Базовый разбор':'Модель подключена';
  $('health-subtitle').textContent=!h?'Откройте Пункт и повторите':invalid?'Сохранённые значения не подходят':rules?'Условия и поиск по тексту':available?(h.model||'Готова к работе'):'Можно начать без модели';
  $('privacy-caption').replaceChildren(icon(h?.preview?'info':'lock'),h?.preview?'Демо · только учебные файлы':h?'Файлы на устройстве запуска Пункта':'Проверяем подключение');
  $('privacy-caption').classList.toggle('preview',Boolean(h?.preview));
  if(isV2())for(const id of ['add-files','ask-selection'])if($(id))markSoon($(id));
}
function renderSidebar(){const q=$('document-search').value.toLocaleLowerCase('ru');const list=$('document-list'),previous=focusedControl(list);list.replaceChildren();const docs=state.documents.filter(d=>(d.title||'').toLocaleLowerCase('ru').includes(q));$('document-count').textContent=String(state.documents.length);
  if(!docs.length){list.append(node('p',{class:'sidebar-empty'},q?'Документы не найдены':state.connectionError?'Локальный сервис недоступен.':'Здесь появятся ваши договоры и история проверки.'));restoreSidebarFocus(previous,list);return;}
  for(const d of docs){const tone=['error','cancelled'].includes(d.status)?'error':['partial','queued','parsing','analyzing','cancelling'].includes(d.status)?'warning':'';
    const meta=[node('span',{class:`tiny-dot ${tone}`,'aria-hidden':'true'}),node('span',{class:'document-item-status'},STATUS[d.status]||'Состояние неизвестно'),node('span',{},d.synthetic?'Учебный пример':dateLabel(d.updated_at||d.created_at))];if(d.version>1)meta.push(node('span',{},`v${d.version}`));
    const item=node('button',{type:'button',id:`document-item-${d.id}`,class:`document-item ${state.current?.id===d.id?'active':''}`,'aria-current':state.current?.id===d.id?'page':null,title:d.title||'Без названия',onclick:()=>selectDocument(d.id)},icon('file'),node('span',{class:'document-item-info'},node('span',{class:'document-item-title'},d.title||'Без названия'),node('span',{class:'document-item-meta'},meta)));
    list.append(item);
  }
  restoreSidebarFocus(previous,list);
}
function restoreSidebarFocus(previous,list){
  if(!previous)return;
  const sameRow=previous.id?$(previous.id):null;
  if(sameRow&&list.contains(sameRow))restoreControl(previous,list,$('document-search'));
  else $('document-search')?.focus({preventScroll:true});
}
async function refreshDocuments(){const r=await api('/api/documents');state.documents=arr(r.documents).filter(d=>!isDeletedDocument(d.id));renderSidebar();}
function renderWelcome(){syncSidebarContext();const preview=Boolean(state.health?.preview);const w=$('welcome');w.replaceChildren();w.append(node('div',{class:'welcome-topline'},icon(preview?'info':'shield'),preview?'ДЕМОНСТРАЦИОННАЯ СРЕДА · ТОЛЬКО СИНТЕТИЧЕСКИЕ ФАЙЛЫ':'ВАШЕ ЛОКАЛЬНОЕ РАБОЧЕЕ ПРОСТРАНСТВО'),node('h1',{id:'welcome-title',tabIndex:-1},'Разберитесь в договоре.',node('br'),node('em',{},'До того, как подпишете.')),node('p',{class:'welcome-lead'},'Условия, важные замечания и ответы на вопросы — рядом с исходным текстом. Каждый вывод можно проверить.'));
  if(state.connectionError){const box=node('div',{class:'connection-error',role:'alert'},node('p',{},state.connectionError),button('Проверить соединение',boot,'secondary small','repeat'));w.append(box);}
  const drop=node('div',{class:'welcome-drop'},node('div',{class:'upload-symbol'},icon('upload')),node('h2',{},'Перетащите договор сюда'),node('p',{},'Выберите все файлы одного договора, проверьте комплект и начните разбор.'),button('Открыть договор',e=>{e.stopPropagation();quickUpload();},'primary','plus'),node('div',{class:'format-caption'},`PDF, DOCX, TXT и изображения · до ${state.health?.limits?.max_file_mb||25} МБ на файл${preview?' · только учебные данные':''}`));
  bindDrop(drop,files=>quickUpload(files));w.append(drop,node('div',{class:'welcome-configure'},button('Настроить разбор перед загрузкой',()=>openUpload(),'ghost small','settings')),node('div',{class:`welcome-privacy ${preview?'preview':''}`},icon(preview?'info':'lock'),preview?'Демонстрационный сервер. Не загружайте персональные и конфиденциальные данные.':state.health?'Файлы хранятся на устройстве запуска Пункта, в том числе при доступе по локальной сети. Sol получает подготовленный текст во внешнем OpenAI только по явному действию.':'Проверяем подключение к локальному сервису…'),node('div',{class:'section-label'},'СНАЧАЛА ПОПРОБОВАТЬ НА ПРИМЕРЕ'));
  const samples=node('div',{class:'sample-grid'});for(const s of [{id:'employment',name:'Трудовой договор',desc:'Оклад, премия, условия работы. Посмотрите, как устроен разбор.',ico:'briefcase',blue:false},{id:'services',name:'Договор услуг',desc:'Оплата, ответственность и расторжение. Разберите условия по пунктам.',ico:'file',blue:true}]){const b=node('button',{type:'button',class:'sample-card',onclick:()=>loadSample(s.id),disabled:!state.csrf},node('span',{class:`sample-icon ${s.blue?'blue':''}`},icon(s.ico)),node('span',{},node('h3',{},s.name),node('p',{},s.desc)),icon('arrow-right'));samples.append(b);}w.append(samples,node('p',{class:'welcome-demo-note'},'Синтетические учебные документы. Они проходят тот же анализ, что и ваши файлы.'));
  const steps=node('div',{class:'welcome-steps'});for(const [i,title,desc] of [[1,'Откройте договор','Соберите файлы одного договора и начните разбор.'],[2,'Проверьте важное','Откройте любой вывод прямо в исходном документе.'],[3,'Подготовьте решение','Соберите вопросы, предложите правки и сохраните отчёт.']])steps.append(node('div',{class:'welcome-step'},node('span',{class:'step-number'},i),node('div',{},node('h3',{},title),node('p',{},desc))));w.append(steps);
}
function bindDrop(target,onFiles){let depth=0;target.addEventListener('dragenter',e=>{e.preventDefault();depth++;target.classList.add('dragover');});target.addEventListener('dragover',e=>{e.preventDefault();e.dataTransfer.dropEffect='copy';});target.addEventListener('dragleave',()=>{depth--;if(depth<=0)target.classList.remove('dragover');});target.addEventListener('drop',e=>{e.preventDefault();depth=0;target.classList.remove('dragover');if(e.dataTransfer.files.length)onFiles([...e.dataTransfer.files]);});}
async function loadSample(kind){
  if(!state.csrf){toast('Откройте приложение и проверьте соединение.',{error:true});return;}
  const buttons=[...document.querySelectorAll('.sample-card')];buttons.forEach(b=>b.disabled=true);const owner=beginUpload();let created=null;
  try{created=await api(`/api/samples/${kind}`,{method:'POST'});if(await acceptCreatedDocument(created,{open:ownsUploadView(owner)})===false||isDeletedDocument(created.id))return;announce(state.current?.id===created.id?'Открыт учебный пример. Готовим сводку.':'Учебный пример сохранён в библиотеке.');}
  catch(e){if(created)showCreatedRecovery(created,e);else toast(e.message,{error:true});}
  finally{buttons.forEach(b=>b.disabled=false);}
}
async function boot(){if(state.booting)return;state.booting=true;try{state.health=await api('/api/health');state.csrf=state.health.csrf_token||'';state.connectionError=null;renderHealth();const r=await Promise.allSettled([refreshDocuments(),api('/api/legal'),api('/api/settings')]);if(r[1].status==='fulfilled')state.legal=r[1].value;if(r[2].status==='fulfilled')state.settings=r[2].value;if(r[0].status==='rejected')throw r[0].reason;renderWelcome();if(!state.current&&savedView.documentId&&state.documents.some(d=>d.id===savedView.documentId))await selectDocument(savedView.documentId,{restore:true});else if(state.current)renderDocument();}catch(e){state.connectionError=e.message;state.health=null;renderHealth();renderWelcome();renderSidebar();}finally{state.booting=false;}}
async function selectDocument(id,{document:existing=null,restore=false}={}){if(isDeletedDocument(id)){toast('Документ удалён.',{error:true});return;}captureDocumentReading();captureDrafts();if(state.current)drafts.flush(state.current.id).catch(e=>toast(e.message,{error:true}));const previousDocument=state.current,previousFocus=focusedControl($('workspace'));const attempt=++state.selectionAttempt;state.selectionRequest={id,attempt};clearTimeout(state.poll);documentPolling.generation++;documentPolling.owner=null;documentPolling.etag=null;$('workspace').inert=true;clearConnectionNotice('processing');
  try{const d=existing||await api(`/api/documents/${encodeURIComponent(id)}`);if(attempt!==state.selectionAttempt)return;if(isDeletedDocument(id)||isDeletedDocument(d.id))throw new Error('Документ удалён.');state.selectionRequest=null;state.selectionRenderPending=false;state.selectSequence++;if(sidebarView.library){sidebarView.libraryTop=$('sidebar-body')?.scrollTop||0;sidebarView.libraryFocus=focusedControl($('document-library'))||sidebarView.libraryFocus;}sidebarView.library=false;sidebarView.contractTop=0;if($('sidebar-body'))$('sidebar-body').scrollTop=0;state.selection=null;auditReportChoice.scope=null;auditReportChoice.value='primary';$('selection-tools').hidden=true;state.renderKey='';setSidebarOpen(false,{focus:false});const view=documentReadingViews.get(id)||(savedView.documentId===id?savedView:null);restore=Boolean(view);const compatible=restore&&view.sourceRevision===d.source_revision;const sameSol=compatible&&(!view.solReportSha256||view.solReportSha256===d.sol_report?.report_sha256);state.current=d;navigationState.pane=compatible&&view.pane==='document'?'document':'analysis';navigationState.returnToAnalysis=null;setContextOpen(false);rememberDocumentTokens(d);reconcileDocumentDrafts(d);state.tab=restore&&['summary','issues','tk','sol','risks','chat','edits','notes'].includes(view.tab)&&!soonTab(view.tab)?view.tab:'summary';state.chatProvider=restore&&view.chatProvider==='sol'&&!isV2()?'sol':'qwen';state.solFindingId=sameSol&&arr(d.sol_report?.findings).some(f=>f.id===view.solFindingId)?view.solFindingId:null;state.activeSourceId=compatible&&arr(d.spans).some(s=>s.id===view.activeSourceId)?view.activeSourceId:null;state.sourceIds=restore&&view.sourceRevision===d.source_revision?arr(view.sourceIds).filter(x=>arr(d.spans).some(s=>s.id===x)):[];state.fileId=restore&&arr(d.files).some(f=>f.id===view.fileId)?view.fileId:d.files?.[0]?.id||null;const compatibleFile=restore&&state.fileId===view.fileId&&(!view.fileSha256||view.fileSha256===arr(d.files).find(f=>f.id===state.fileId)?.sha256);state.page=compatibleFile?Math.min(viewerPageCount(arr(d.files).find(f=>f.id===state.fileId))||1,Math.max(1,Number(view.page)||1)):1;state.zoom=restore&&[1,1.25,1.5,2].includes(view.zoom)?view.zoom:1;state.viewerMode=restore&&view.viewerMode==='original'?'original':'text';state.lastIssueTab=restore&&['tk','sol','risks','edits'].includes(view.lastIssueTab)&&!soonTab(view.lastIssueTab)?view.lastIssueTab:null;state.reportViews=compatible?view.reportViews||{}:{};state.auditSavedChoice=restore&&view.sourceRevision===d.source_revision?view.auditSavedChoice||null:null;state.solReview=sameSol?view.solReview||null:null;state.filter=compatible?view.filter||'all':'all';state.workspaceReading=restore&&view.sourceRevision===d.source_revision?view.workspaceReading||null:null;state.readingPositions=restore&&view.sourceRevision===d.source_revision?view.readingPositions||{}:{};if(restore&&view.sourceRevision===d.source_revision&&typeof view.auditFilter==='string')auditFilter=view.auditFilter;if(!compatible)auditFilter='all';state.asking=pendingChatRequests.has(id);state.pendingQuestion=pendingChatRequests.get(id)?.question||'';state.pendingViewerPosition=compatibleFile?{fileId:state.fileId,page:state.page,top:view.viewerPosition?.top||0,left:view.viewerPosition?.left||0}:null;renderDocument();renderSidebar();schedulePoll();scrollToPosition($('inspector'),restore?state.readingPositions[state.tab]||0:0);restoreReportReading();if(compatibleFile){const scroller=$('viewer-scroll');if(scroller){scroller.scrollTop=view.viewerPosition?.top||0;scroller.scrollLeft=view.viewerPosition?.left||0;}}persistView();if(isCompactLayout())window.scrollTo({top:0,behavior:'instant'});if(state.tab==='chat')focusComposer();else workspaceFocusTarget()?.focus({preventScroll:true});announce(`Открыт документ: ${d.title}`);}catch(e){if(attempt!==state.selectionAttempt)return;state.selectionRequest=null;const refresh=state.selectionRenderPending;state.selectionRenderPending=false;toast(e.message,{error:true});$('workspace').inert=false;if(previousDocument&&state.current?.id===previousDocument.id&&!isDeletedDocument(previousDocument.id)){if(refresh)renderDocument();schedulePoll();restoreControl(previousFocus,$('workspace'));}else if(!state.current){$('workspace').hidden=true;$('welcome').hidden=false;renderWelcome();}}}
const documentPolling={generation:0,owner:null,etag:null};
function pollOwner(){return state.current?{id:state.current.id,sequence:state.selectSequence,run:state.current.run_id??null}:null;}
function samePollOwner(a,b){return Boolean(a&&b&&a.id===b.id&&a.sequence===b.sequence&&a.run===b.run);}
function ownsDocumentPoll(lease){return lease.generation===documentPolling.generation&&samePollOwner(lease,pollOwner());}
function continueDocumentPoll(lease){
  if(ownsDocumentPoll(lease))return true;
  const current=pollOwner();
  if(lease.generation===documentPolling.generation&&current&&current.id===lease.id&&current.sequence===lease.sequence&&current.run!==lease.run&&PROCESSING.has(state.current.status))schedulePoll();
  return false;
}
async function refreshPolledList(lease){
  try{
    const result=await api('/api/documents');if(!continueDocumentPoll(lease))return;
    state.documents=arr(result.documents).filter(d=>!isDeletedDocument(d.id));renderSidebar();clearConnectionNotice('list');
  }catch{
    if(continueDocumentPoll(lease))showConnectionNotice('Договор сохранён. Список документов пока не удалось обновить.',()=>{if(continueDocumentPoll(lease))return refreshPolledList(lease);},'list');
  }
}
function schedulePoll(){
  clearTimeout(state.poll);state.poll=null;
  const owner=pollOwner(),generation=++documentPolling.generation;
  if(!samePollOwner(documentPolling.owner,owner)){documentPolling.owner=owner;documentPolling.etag=null;}
  if(!owner||!PROCESSING.has(state.current.status))return;
  const lease={...owner,generation};
  state.poll=setTimeout(async()=>{
    if(!continueDocumentPoll(lease))return;
    state.poll=null;
    try{
      const result=await api(`/api/documents/${encodeURIComponent(lease.id)}`,{documentPoll:{etag:documentPolling.etag}});
      if(!continueDocumentPoll(lease))return;
      documentPolling.etag=result.etag||null;clearConnectionNotice('processing');
      if(result.notModified)renderProgress();
      else{
        const d=result.data;if(isDeletedDocument(d.id))return;const oldStatus=state.current.status;state.current=d;
        lease.run=d.run_id??null;documentPolling.owner=pollOwner();
        rememberDocumentTokens(d);const refreshed=reconcileDocumentDrafts(d);
        const active=document.activeElement,protect=active&&['TEXTAREA','INPUT'].includes(active.tagName)&&$('workspace').contains(active);
        const reportTab=state.tab==='sol'||state.tab==='tk',identity=state.tab==='sol'&&d.sol_report?solReadingIdentity(d):state.tab==='tk'&&selectedAudit(d)?auditReadingIdentity(d):null;
        const sameReport=Boolean(identity&&identity===$('inspector').dataset.reportReadingIdentity);
        renderDocument({preserveInspector:protect&&(reportTab?sameReport:!refreshed)});
        if(!PROCESSING.has(d.status)&&PROCESSING.has(oldStatus)){
          await refreshPolledList(lease);if(!continueDocumentPoll(lease))return;
          announce(STATUS[d.status]||'Обработка завершена');
        }
      }
      if(continueDocumentPoll(lease)&&PROCESSING.has(state.current.status))schedulePoll();
    }catch(e){
      if(!continueDocumentPoll(lease))return;
      showConnectionNotice('Не удалось обновить ход разбора. Файл остаётся в приложении. '+e.message,()=>{if(continueDocumentPoll(lease))schedulePoll();},'processing');
      state.poll=setTimeout(()=>{if(continueDocumentPoll(lease))schedulePoll();},5000);
    }
  },1000);
}

function hasPendingDocumentSelection(){return Boolean(state.selectionRequest&&state.selectionRequest.attempt===state.selectionAttempt);}
function selectionRenderingDeferred(){if(!hasPendingDocumentSelection())return false;state.selectionRenderPending=true;return true;}
function renderDocument({preserveInspector=false}={}){if(selectionRenderingDeferred())return;syncSidebarContext();const d=state.current;if(!d)return;captureReportReading();captureWorkspaceScroll();$('welcome').hidden=true;$('workspace').hidden=false;$('workspace').inert=false;document.title=`${d.title||'Договор'} · Пункт`;$('document-title').textContent=d.title||'Без названия';$('document-title').title=d.title||'Без названия';if($('document-context-summary'))$('document-context-summary').textContent=`v${d.version||1} · ${PARTIES[d.party]||PARTIES.neutral}`;if($('document-switcher'))$('document-switcher').setAttribute('aria-label',`Сменить договор: ${d.title||'Без названия'}`);const fullTitle=$('document-full-title');if(fullTitle)fullTitle.textContent=d.title||'Без названия';$('document-breadcrumb').hidden=!(state.health?.preview||d.synthetic);$('document-breadcrumb').textContent=state.health?.preview?'ДЕМОНСТРАЦИОННАЯ СРЕДА · ТОЛЬКО СИНТЕТИЧЕСКИЕ ФАЙЛЫ':d.synthetic?'СИНТЕТИЧЕСКИЙ УЧЕБНЫЙ ПРИМЕР':'РАБОЧЕЕ ПРОСТРАНСТВО';
  if($('document-state-summary'))$('document-state-summary').textContent=d.status==='partial'&&d.analysis?.source_reading_complete!==true?'Часть исходника не прочитана':d.status==='ready'?'Разбор завершён':STATUS[d.status]||'Состояние неизвестно';
  const meta=$('document-meta');meta.replaceChildren(node('span',{},`Версия ${d.version||1}`),node('span',{},`${arr(d.files).length} ${plural(arr(d.files).length,['файл','файла','файлов'])}`),node('span',{},`Обновлено ${dateLabel(d.updated_at||d.created_at,true)}`));if(d.synthetic)meta.append(badge('Учебные данные','info'));
  $('profile-select').value=d.profile||'auto';$('party-select').value=d.party||'neutral';$('context-value').textContent=`${PROFILES[d.profile]||'Тип договора'} · ${PARTIES[d.party]||'Моя сторона'}`;const busy=PROCESSING.has(d.status);$('profile-select').disabled=busy;$('party-select').disabled=busy;$('add-files').disabled=busy||isV2();$('export-document').disabled=busy||!arr(d.spans).length;$('personal-summary').disabled=busy||!arr(d.fields).length;refreshReanalysisControls();$('context-hint').replaceChildren(icon(state.health?.preview?'info':'lock'),state.health?.preview?'Демонстрационная среда':`Режим приложения: ${currentResponderLabel()}.${d.sol_report?' Отчёт Sol сохранён.':''}`);renderProgress();renderTabs();renderViewer();if(!preserveInspector)renderInspector({captureReading:false});syncWorkspaceLayout();restoreWorkspaceScroll();persistView();}
let progressView=null;
function renderProgress(){
  const d=state.current,region=$('progress-region');
  const identity=d?JSON.stringify([d.id,d.run_id||d.processing_started_at||null,state.selectSequence]):null;
  const sameJob=progressView?.identity===identity,focused=document.activeElement,ownedFocus=sameJob&&region.contains(focused);
  const updateText=(element,text)=>{if(element.textContent!==text)element.textContent=text;};
  if(d&&PROCESSING.has(d.status)){
    if(!sameJob||progressView.kind!=='active'){
      region.replaceChildren();
      const stage=node('strong',{tabIndex:-1,role:'status'}),copy=node('p'),elapsed=node('small',{'aria-live':'off'}),fill=node('div',{class:'progress-fill'});
      const track=node('div',{class:'progress-track',role:'progressbar','aria-valuemin':0},fill),label=node('span'),stop=button('',cancelAnalysis,'secondary small','stop');stop.append(label);
      const stageDetail=node('p',{class:'progress-stage-detail'}),counter=node('p',{class:'progress-counter'}),detailsLabel=node('summary',{},'Подробности обработки'),details=node('details',{class:'progress-details'},detailsLabel,counter,track);
      const box=node('div',{class:'progress-box'},node('span',{class:'spinner','aria-hidden':'true'}),node('div',{class:'progress-content'},stage,stageDetail,copy,elapsed,details),stop);region.append(box);
      progressView={identity,kind:'active',stage,copy,elapsed,fill,track,label,stop,stageDetail,counter,detailsLabel,box};
    }
    const view=progressView,wasStopFocused=focused===view.stop,wasDisabled=view.stop.disabled;
    const done=Number(d.progress?.done)||0,total=Number(d.progress?.total)||0,cancelling=d.status==='cancelling'||pendingCancellations.has(d.id);
    view.box.classList.toggle('has-ready-sol',Boolean(d.sol_report?.fresh));
    updateText(view.stage,cancelling?STATUS.cancelling:STATUS[d.status]);
    updateText(view.copy,cancelling?'Дождитесь завершения текущего этапа; новый отчёт не будет сохранён.':d.status==='queued'?'Можно читать доступные результаты или остановить ожидание.':d.status==='parsing'?'Можно дождаться чтения документа или остановить обработку.':d.sol_report?.fresh?'Sol уже доступен в замечаниях. Можно открыть его или остановить обработку.':'Можно читать доступные условия ниже или остановить обработку.');
    updateText(view.stageDetail,d.stage||STATUS[d.status]);
    updateText(view.counter,total>0?`Успешно завершено шагов на этом этапе: ${done} из ${total}. Это технические шаги, а не число юридических выводов.`:'Число технических шагов пока не определено.');
    updateText(view.detailsLabel,'Подробности обработки');
    const elapsed=Math.max(0,Math.floor((Date.now()-Date.parse(d.processing_started_at||d.updated_at))/1000));
    view.elapsed.hidden=!Number.isFinite(elapsed);
    if(!view.elapsed.hidden)updateText(view.elapsed,`${state.health?.mode==='rules'?'Базовый режим · обработка по правилам':'Локальная обработка'} · прошло ${Math.floor(elapsed/60)}:${String(elapsed%60).padStart(2,'0')}.`);
    view.track.hidden=total<=0;view.fill.style.width=`${Math.min(100,Math.max(0,total?done/total*100:0))}%`;
    view.track.setAttribute('aria-label',d.stage||'Обработка');view.track.setAttribute('aria-valuemax',String(total||1));view.track.setAttribute('aria-valuenow',String(Math.min(done,total)));
    updateText(view.label,cancelling?'Останавливаем…':'Остановить');view.stop.disabled=cancelling;view.stop.setAttribute('aria-busy',String(cancelling));
    if(ownedFocus&&wasStopFocused&&cancelling&&!wasDisabled)view.stage.focus({preventScroll:true});
    return;
  }
  const signature=JSON.stringify([identity,d?.status,d?.stage,d?.progress,d?.error_code,d?.analysis?.source_reading_complete,d?.analysis?.mode]);
  if(sameJob&&progressView?.signature===signature)return;
  region.replaceChildren();progressView={identity,kind:'terminal',signature};if(!d)return;
  let focusTarget=null;
  if(['error','cancelled'].includes(d.status)){
    const code=d.error_code,empty=['no_text','empty_text'].includes(code),ocr=code==='ocr_unavailable';
    const replaceFile=empty||['encrypted_pdf','too_many_pages','file_too_large','unsupported_format','invalid_pdf','invalid_or_encrypted_pdf','invalid_text','pixel_limit','text_limit','invalid_image_format','invalid_docx','unsafe_archive','file_missing'].includes(code);
    const title=d.status==='cancelled'?'Обработка остановлена':empty?'В файле не найден читаемый текст':ocr?'Для этого файла нужно распознавание':code==='encrypted_pdf'?'PDF закрыт паролем':'Не удалось завершить разбор';
    const explanation=empty?'Откройте исходный файл и проверьте, есть ли в нём текст. Выберите заполненный документ или более чёткий скан.':ocr?'Включите распознавание текста и повторите разбор. Текстовые PDF, DOCX и TXT можно открыть уже сейчас.':d.stage||'Можно запустить анализ повторно.';
    const actions=node('div',{class:'recovery-actions'});
    if(ocr){focusTarget=button('Включить распознавание',()=>openHelp('ocr'),'secondary small','info');actions.append(focusTarget);}
    const recovery=replaceFile?button('Загрузить исправленный комплект как новую версию',()=>{if(state.current?.id===d.id&&!isDeletedDocument(d.id))openUpload('version');},'secondary small','upload'):reanalysisButton('secondary small');actions.append(recovery);focusTarget=focusTarget||recovery;
    region.append(node('div',{class:`progress-box ${d.status==='error'?'error':'warning'}`},icon('warning'),node('div',{class:'progress-content'},node('strong',{},title),node('p',{},explanation)),actions));
  }else if(d.status==='partial'){
    const incomplete=d.analysis?.source_reading_complete!==true,basic=!['llm','hybrid','local_llm'].includes(analysisMode());
    focusTarget=button('О проверке',showCoverageDetails,'ghost small');
    region.append(node('div',{class:'progress-box warning'},icon('info'),node('div',{class:'progress-content'},node('strong',{},incomplete?'Часть исходника не прочитана':basic?'Базовый разбор готов':'Разбор готов с ограничениями'),node('p',{},incomplete?'Выводы относятся только к прочитанной части.':basic?'Условия и проверки по правилам.':'Проверьте, какие части и проверки не завершены.')),focusTarget));
  }else if(d.status==='ready')focusTarget=canFocus($('reanalyze-document'))?$('reanalyze-document'):workspaceFocusTarget();
  if(ownedFocus&&canFocus(focusTarget))focusTarget.focus({preventScroll:true});
}

async function cancelAnalysis(){
  const id=state.current?.id,sequence=state.selectSequence;
  if(!id||!PROCESSING.has(state.current.status)||state.current.status==='cancelling'||pendingCancellations.has(id))return;
  pendingCancellations.add(id);renderProgress();
  try{
    const d=await api(`/api/documents/${id}/cancel`,{method:'POST'});
    if(isDeletedDocument(id)||isDeletedDocument(d.id))return;if(sameDocumentView(id,sequence)){state.current=d;rememberDocumentTokens(d);reconcileDocumentDrafts(d);renderDocument();schedulePoll();}
    toast(d.status==='cancelling'?'Останавливаем обработку. Ожидаем завершения текущего запроса.':d.status==='cancelled'?'Обработка остановлена.':'Обработка уже завершилась.');
  }catch(e){toast(e.message,{error:true});}
  finally{pendingCancellations.delete(id);if(sameDocumentView(id,sequence))renderProgress();}
}
function reanalysisBusy(){return !state.current||PROCESSING.has(state.current.status)||pendingReanalyses.has(state.current.id);}
function refreshReanalysisControls(){for(const control of document.querySelectorAll('[data-reanalyze]')){control.disabled=reanalysisBusy();control.setAttribute('aria-busy',String(pendingReanalyses.has(state.current?.id)));}for(const control of document.querySelectorAll('[data-quality-audit]'))control.disabled=reanalysisBusy()||!qualityAuditSourceReady(state.current);}
function reanalysisButton(cls='secondary',close=false){const control=button('Повторить анализ',close?()=>{closeModal();reanalyze();}:reanalyze,cls,'repeat');control.dataset.reanalyze='true';control.disabled=reanalysisBusy();return control;}
function qualityAuditSourceReady(d){
  return Boolean(d&&d.profile==='employment'&&arr(d.spans).length&&arr(d.files).length&&arr(d.files).every(file=>file.parsed)&&!d.analysis?.stale&&d.analysis?.source_revision===d.source_revision&&d.clause_audit?.context?.source_revision===d.source_revision&&!d.clause_audit.stale);
}
function qualityAuditButton(){
  const control=button('Проверить с обоснованием',()=>startQualityAudit(control),'secondary','scale');control.dataset.qualityAudit='true';control.disabled=reanalysisBusy()||!qualityAuditSourceReady(state.current);return control;
}
async function startQualityAudit(control){
  const id=state.current?.id,sequence=state.selectSequence;if(reanalysisBusy()||!qualityAuditSourceReady(state.current))return;
  pendingReanalyses.add(id);if(control)control.disabled=true;refreshReanalysisControls();
  try{
    captureDrafts();if(!await flushBeforeAction()||!sameDocumentView(id,sequence)||PROCESSING.has(state.current.status)||!qualityAuditSourceReady(state.current))return;
    const d=await api(`/api/documents/${encodeURIComponent(id)}/clause-audit`,{method:'POST',body:{quality_profile:'grounded-v1',quality_variant:'standard',reasoning:false,resume_previous:true}});
    if(isDeletedDocument(id)||isDeletedDocument(d.id))return;if(sameDocumentView(id,sequence)){state.current=d;rememberDocumentTokens(d);reconcileDocumentDrafts(d);renderDocument();schedulePoll();}
    toast('Отдельная проверка Qwen с обоснованием поставлена в очередь.');
  }catch(e){toast(e.status===409?'Сейчас нельзя начать проверку. Дождитесь завершения обработки и проверьте текущую версию документа.':'Не удалось начать проверку с обоснованием. Сохранённые заметки и выбранный отчёт сохранены. Повторите действие.',{error:true});}
  finally{pendingReanalyses.delete(id);if(control)control.disabled=!sameDocumentView(id,sequence)||reanalysisBusy()||!qualityAuditSourceReady(state.current);refreshReanalysisControls();}
}
async function reanalyze(){
  const id=state.current?.id,sequence=state.selectSequence;if(reanalysisBusy())return;
  pendingReanalyses.add(id);refreshReanalysisControls();
  try{
    captureDrafts();if(!await flushBeforeAction()||!sameDocumentView(id,sequence)||PROCESSING.has(state.current.status))return;
    const d=await api(`/api/documents/${id}/analyse`,{method:'POST'});
    if(isDeletedDocument(id)||isDeletedDocument(d.id))return;if(sameDocumentView(id,sequence)){state.current=d;rememberDocumentTokens(d);reconcileDocumentDrafts(d);state.renderKey='';renderDocument();schedulePoll();}
    toast('Повторный анализ поставлен в очередь.');
  }catch(e){toast(e.message,{error:true});}
  finally{pendingReanalyses.delete(id);refreshReanalysisControls();}
}

function workspaceRoute(tab=state.tab){return tab==='summary'?'overview':tab==='chat'?'discussion':tab==='notes'?'documents':'issues';}
function firstIssueTab(){
  const d=state.current||{},available={sol:Boolean(d.sol_report),tk:Object.values(auditReports(d)).some(Boolean),risks:arr(d.findings).length>0,edits:arr(d.suggestions).length>0};
  if(available[state.lastIssueTab])return state.lastIssueTab;
  if(d.sol_report?.fresh)return 'sol';
  const currentAudit=Object.entries(auditReports(d)).find(([,a])=>a&&!a.stale);if(currentAudit){auditReportChoice.scope=JSON.stringify([d.id,d.source_revision]);auditReportChoice.value=currentAudit[0];state.auditSavedChoice={...auditReportChoice};return 'tk';}
  if(available.risks&&(!d.analysis?.source_revision||d.analysis.source_revision===d.source_revision))return 'risks';
  return 'issues';
}
function setWorkspaceRoute(route){if(qwenContextLocked())return;const target={overview:'summary',issues:firstIssueTab(),documents:'notes',discussion:'chat'}[route];if(target){setTab(target);if(route==='discussion')focusComposer();}}
function renderTabs(){
  const route=workspaceRoute(),primary=$('task-tabs');
  if(document.body?.dataset)document.body.dataset.workspaceRoute=route;
  if(primary){const previous=focusedControl(primary);primary.replaceChildren(...[['overview','Обзор'],['issues','Замечания'],['documents','Документы'],['discussion','Обсуждение']].map(([id,label])=>node('button',{type:'button',id:`route-${id}`,class:`task-tab ${route===id?'active':''}`,disabled:qwenContextLocked(),'aria-current':route===id?'page':null,onclick:()=>activateWorkspaceNavigation(()=>setWorkspaceRoute(id),{chooseIssue:id==='issues'})},label)));restoreControl(previous,primary);}
  const tools=$('sidebar-pane-tools');
  if(tools){const previous=focusedControl(tools);tools.replaceChildren(node('button',{type:'button',id:'source-peek-toggle',class:'button secondary small source-peek-toggle','aria-controls':'document-pane','aria-expanded':String(navigationState.pane==='document'),onclick:()=>{setSidebarOpen(false,{focus:false});showWorkspacePane(navigationState.pane==='document'?'analysis':'document',{focus:true});}},icon('file'),'Документ рядом'));restoreControl(previous,tools);}
  const container=$('analysis-tabs'),previous=focusedControl(container),locked=qwenContextLocked();container.hidden=route!=='issues';
  const names={tk:'ТК РФ',sol:'Sol',risks:'Базовые замечания',edits:'Мои правки'};
  const selector=node('select',{id:'report-section','aria-label':'Раздел замечаний',disabled:locked,onchange:event=>activateWorkspaceNavigation(()=>setTab(event.target.value))},node('option',{value:'issues',disabled:true,selected:state.tab==='issues'},'Выберите проверку'),node('optgroup',{label:'Отчёты'},...['tk','sol','risks'].map(id=>node('option',{value:id,selected:state.tab===id,disabled:soonTab(id),title:soonTab(id)?SOON_TEXT:null},names[id]+(soonTab(id)?' · скоро':'')))),node('optgroup',{label:'Моя работа'},node('option',{value:'edits',selected:state.tab==='edits',disabled:soonTab('edits'),title:soonTab('edits')?SOON_TEXT:null},names.edits+(soonTab('edits')?' · скоро':''))));
  container.replaceChildren(node('label',{class:'report-section-label',htmlFor:'report-section'},'Раздел замечаний'),selector);
  $('inspector').setAttribute('aria-labelledby',`route-${route}`);
  if(route==='issues')$('inspector').setAttribute('aria-label',names[state.tab]||'Выберите проверку');else $('inspector').removeAttribute('aria-label');
  restoreControl(previous,container);
}
function setTab(id,{capture=true}={}){
  if(soonTab(id)){toast(SOON_TEXT);renderTabs();return;}
  captureReportReading();captureWorkspaceScroll();if(capture)captureDrafts();state.readingPositions=state.readingPositions||{};state.readingPositions[state.tab]=$('inspector').scrollTop;
  state.tab=id;if(workspaceRoute()==='issues'&&id!=='issues')state.lastIssueTab=id;
  renderTabs();renderInspector({captureReading:false});scrollToPosition($('inspector'),state.readingPositions[id]||0);
  showWorkspacePane('analysis',{restore:false});restoreWorkspaceScroll();restoreReportReading();persistView();
}
function renderInspector({captureReading=true}={}){
  if(selectionRenderingDeferred())return;
  if(captureReading)captureReportReading();captureWorkspaceScroll();const p=$('inspector'),previous=focusedControl(p),index=p.querySelector('.sol-finding-index');if(index&&index.dataset.solReportIdentity===state.solReview?.identity)state.solReview.scroll=index.scrollTop;p.replaceChildren();delete p.dataset.reportReadingIdentity;delete p.dataset.reportReadingKind;if(!state.current)return;
  if(state.tab==='issues'){p.append(node('h2',{class:'inspector-title'},'Выберите проверку'),notice('Текущие результаты ещё не готовы. Исторические отчёты доступны отдельно с предупреждением.'));renderAvailability(p);}else if(state.tab==='summary')renderSummary(p);else if(state.tab==='tk')renderClauseAudit(p);else if(state.tab==='sol')renderSolReport(p);else if(state.tab==='risks')renderRisks(p);else if(state.tab==='chat')renderChat(p);else if(state.tab==='edits')renderEdits(p);else renderNotes(p);
  setupReportDisclosures(p);restoreControl(previous,p,p);restoreWorkspaceScroll();restoreReportReading();
}
function viewerPageCount(file){const pages=Number(file?.pages);return Number.isSafeInteger(pages)&&pages>0?pages:0;}
function viewerPagination(){
  const files=arr(state.current?.files),pages=files.flatMap(file=>Array.from({length:viewerPageCount(file)},(_,i)=>({fileId:file.id,localPage:i+1})));
  const index=pages.findIndex(page=>page.fileId===state.fileId&&page.localPage===state.page),fileIndex=files.findIndex(file=>file.id===state.fileId);
  const before=index>=0?pages[index-1]:pages.findLast(page=>files.findIndex(file=>file.id===page.fileId)<fileIndex);
  const after=index>=0?pages[index+1]:pages.find(page=>files.findIndex(file=>file.id===page.fileId)>fileIndex);
  return {pages,index,before,after};
}
function moveViewerPage(direction){
  const navigation=viewerPagination(),target=direction<0?navigation.before:navigation.after;if(!target)return;
  state.fileId=target.fileId;state.page=target.localPage;state.sourceIds=[];state.activeSourceId=null;clearTransientSelection();state.renderKey='';renderViewer();persistView();
}
function renderViewer(){refreshViewerMode();const d=state.current,files=arr(d.files);$('viewer-zoom').value=String(state.zoom);$('page-view').style.width=`${state.zoom*100}%`;$('page-view').style.maxWidth=state.zoom>1?'none':'950px';if(!files.some(f=>f.id===state.fileId)){state.fileId=files[0]?.id||null;state.page=1;state.sourceIds=[];state.activeSourceId=null;clearTransientSelection();}
  const select=$('viewer-file');select.replaceChildren(...files.map(f=>option(f.id,bundleFileLabel(f.id,f.name),state.fileId)));select.disabled=!files.length;
  const f=files.find(x=>x.id===state.fileId);const pages=viewerPageCount(f);state.page=Math.min(Math.max(1,Math.floor(Number(state.page))||1),Math.max(1,pages));const pageInput=$('viewer-page-input');if(pageInput){pageInput.value=String(state.page);pageInput.max=String(pages);pageInput.disabled=!pages;}const navigation=viewerPagination();$('page-counter').textContent=navigation.pages.length?`${navigation.index>=0?navigation.index+1:'—'} / ${navigation.pages.length}`:'—';$('previous-page').disabled=!navigation.before;$('next-page').disabled=!navigation.after;
  $('viewer-page-location').textContent=f?`${bundleFileLabel(f.id,f.name)} · ${pages?`страница ${state.page} из ${pages} в файле`:'страницы пока недоступны'}${ocrPageLabel(f,state.page)?` · ${ocrPageLabel(f,state.page)}`:''}`:'';
  const a=$('download-original');if(f){a.href=`/api/documents/${d.id}/files/${f.id}/original`;a.setAttribute('download','');a.removeAttribute('aria-disabled');}else{a.removeAttribute('href');a.setAttribute('aria-disabled','true');}
  const docx=f?.mime==='application/vnd.openxmlformats-officedocument.wordprocessingml.document'||/\.docx$/i.test(f?.name||'');const warnings=arr(f?.warnings);const vn=$('viewer-notice');vn.hidden=!docx&&!warnings.length;vn.textContent=docx?'DOCX показан как локальная копия для чтения. Нумерация её страниц может отличаться от Word.':warnings[0]||'';
  const key=[d.id,state.fileId,state.page,pages,state.viewerMode,bundleFileLabel(f?.id,f?.name),d.source_revision,arr(d.spans).length,...state.sourceIds].join('|');if(key===state.renderKey){renderSourcePanel();return;}state.renderKey=key;
  const pv=$('page-view');pv.replaceChildren();if(!f||!pages){pv.append(node('div',{class:'viewer-empty'},icon('file'),node('p',{},PROCESSING.has(d.status)?'Готовим страницы документа для просмотра.':'Страницы пока недоступны. Добавьте файл или повторите обработку.')));renderSourcePanel();return;}
  pv.append(state.viewerMode==='original'?pageImage(f,state.page):renderReadablePage(f,state.page));renderSourcePanel();}
function pageImage(f,page,{selected=state.sourceIds,interactive=true}={}){const owner={documentId:state.current.id,sequence:state.selectSequence,fileId:f.id,page:Number(page)},label=bundleFileLabel(f.id,f.name)||'Файл';const wrap=node('div',{class:'page-image-wrap',tabIndex:-1,role:'group','aria-label':`${label}, страница ${page}`});const img=node('img',{class:'page-image',src:`/api/documents/${state.current.id}/files/${f.id}/pages/${page}.png`,alt:`${label}, страница ${page}`,loading:'eager',draggable:false});
  let failure=null;img.addEventListener('load',()=>{failure?.remove();failure=null;img.hidden=false;const position=state.pendingViewerPosition;if(interactive&&position&&sameDocumentView(owner.documentId,owner.sequence)&&owner.fileId===state.fileId&&owner.page===state.page&&position.fileId===owner.fileId&&position.page===owner.page){const scroller=$('viewer-scroll');if(scroller){scroller.scrollTop=position.top;scroller.scrollLeft=position.left;}state.pendingViewerPosition=null;}});img.addEventListener('error',()=>{img.hidden=true;if(failure)return;const retry=button('Повторить',()=>{const ownsFocus=document.activeElement===retry;img.hidden=false;if(ownsFocus)wrap.focus({preventScroll:true});failure?.remove();failure=null;img.src=img.src;},'secondary small','repeat');failure=node('div',{class:'viewer-error'},node('p',{},'Не удалось загрузить страницу.'),retry);wrap.append(failure);});wrap.append(img);
  for(const s of arr(state.current.spans).filter(x=>x.file_id===f.id&&Number(x.page)===Number(page))){if(!Array.isArray(s.bbox)||s.bbox.length!==4||s.bbox.some(v=>!Number.isFinite(Number(v))))continue;const [x0,y0,x1,y1]=s.bbox.map(v=>Math.max(0,Math.min(1,Number(v))));if(x1<=x0||y1<=y0)continue;const box=node('button',{type:'button',class:`source-box ${selected.includes(s.id)?'selected':''}`,dataset:{sourceId:s.id},'aria-label':`Открыть текст: ${sourceLabel(s)}`,title:`${sourceLabel(s)} · нажмите, чтобы прочитать`,tabIndex:interactive?0:-1,onclick:interactive?()=>openSources([s.id],{scroll:false}):null});Object.assign(box.style,{left:`${x0*100}%`,top:`${y0*100}%`,width:`${(x1-x0)*100}%`,height:`${(y1-y0)*100}%`});wrap.append(box);}
  return wrap;
}
function clearTransientSelection(){state.selection=null;$('selection-tools').hidden=true;window.getSelection?.()?.removeAllRanges?.();}
function goToLocalPage(value){const f=arr(state.current?.files).find(f=>f.id===state.fileId),max=viewerPageCount(f),page=Number(value);if(!Number.isSafeInteger(page)||page<1||page>max){toast(`Введите целую страницу от 1 до ${max}.`,{error:true});return false;}state.page=page;state.sourceIds=[];state.activeSourceId=null;clearTransientSelection();state.renderKey='';renderViewer();persistView();return true;}
function openSources(ids,{scroll=true,activeSourceId=null}={}){const valid=[...new Set(arr(ids))].map(source).filter(Boolean);if(!valid.length){toast('Источник не найден в этой версии документа.',{error:true});return;}const active=valid.find(s=>s.id===activeSourceId)||valid[0];showWorkspacePane('document',{focus:true});state.sourceIds=valid.map(s=>s.id);state.activeSourceId=active.id;clearTransientSelection();state.fileId=active.file_id;state.page=Number(active.page)||1;state.renderKey='';renderViewer();persistView();announce(`Открыт источник: ${sourceLabel(active)}`);
  const documentId=state.current.id,sequence=state.selectSequence,selected=JSON.stringify(state.sourceIds),scrollIntent=navigationState.scrollIntent;
  if(scroll)setTimeout(()=>{
    if(scrollIntent!==navigationState.scrollIntent||!sameDocumentView(documentId,sequence)||JSON.stringify(state.sourceIds)!==selected||(isCompactLayout()&&navigationState.pane!=='document'))return;
    const box=[...$('page-view').querySelectorAll('.source-box, .reading-block')].find(el=>el.dataset.sourceId===(state.activeSourceId||state.sourceIds[0]))||$('page-view').querySelector('.source-box.selected, .reading-block.selected');
    if(box)box.scrollIntoView({block:'center',behavior:'instant'});
    if(isCompactLayout()&&$('main').contains($('workspace-switch')))$('workspace-switch').scrollIntoView({block:'start',behavior:'instant'});
  },80);
}
function renderSourcePanel(){const panel=$('source-panel');const s=source(state.activeSourceId)||source(state.sourceIds[0]);panel.replaceChildren();if(!s){panel.append(node('p',{class:'source-placeholder'},icon('eye'),'Выберите условие или цитату в разборе — здесь откроется исходный пункт.'));return;}
  panel.append(node('div',{class:'source-panel-header'},node('div',{},node('div',{class:'source-panel-title'},`ИСТОЧНИК · ${sourceLabel(s)}`),node('div',{class:'source-panel-location'},`${bundleFileLabel(s.file_id,s.file_name)} · версия ${state.current.version||1}`)),s.text_reviewed?badge('Текст проверен человеком','info'):s.quality==='needs_review'?badge('Проверьте текст','warning'):s.quality==='corrected'?badge('Текст уточнён','info'):null),node('div',{class:'source-text',id:'selected-source-text',dataset:{sourceId:s.id}},s.text));
  const actions=node('div',{class:'source-actions'},soonIf(button('Спросить о фрагменте',()=>askAboutSource(s),'ghost small','message')),isV2()&&s.quality==='needs_review'&&!s.text_reviewed?button('Проверить текст',()=>openOcr(s),'ghost small','eye'):soonIf(button('Уточнить текст',()=>openOcr(s),'ghost small','edit')),button('Копировать',()=>copyText(`${s.text}\n\n${s.file_name}, ${sourceLabel(s)}`),'ghost small','copy'));
  if(state.sourceIds.length>1)actions.append(sourceChips(state.sourceIds));panel.append(actions);
}
async function copyText(text){try{await navigator.clipboard.writeText(text);toast('Скопировано.');}catch{const ta=node('textarea',{value:text,readOnly:true,class:'sr-only'});document.body.append(ta);ta.select();const ok=document.execCommand('copy');ta.remove();toast(ok?'Скопировано.':'Не удалось скопировать. Выделите текст и скопируйте вручную.',{error:!ok});}}
function askAboutSource(s){
  const selected=state.selection;
  if(selected&&selected.document_id===state.current.id&&selected.source_revision===state.current.source_revision&&selected.source_ids.includes(s.id)){useSourceContext(selected.source_ids,selected.text);return;}
  useSourceContext([s.id],s.text);
}

function analysisMode(){const a=state.current.analysis||{};return a.mode||a.method||'rules';}
function modeLabel(){const m=analysisMode();return ['llm','hybrid','local_llm'].includes(m)?'Локальная модель и проверки по тексту':'Базовый разбор без модели';}
function renderAvailability(p){
 const d=state.current,r=d.sol_report,[variant,a]=preferredAuditEntry(d),c=a?.counts||{};
 const card=(name,status,coverage,open,cls='',available=true,soon=false)=>{const el=node('button',{type:'button',class:`button secondary report-status-card ${cls}`,onclick:open},node('strong',{},name),node('span',{},status),coverage?node('p',{},coverage):null,node('small',{class:'report-open'},soon&&isV2()?'Скоро':available?'Открыть отчёт →':'Открыть раздел →'));return soon&&isV2()?markSoon(el,{badge:false}):el;};
 const tk=card('ТК РФ',a?`${auditVersionLabel(variant)}${a.stale?' · прежняя проверка устарела':''}`:'Нет проверки',a?`${c.conflicts||0} возможных противоречий · ${c.processed||0}/${c.substantive||0} пунктов${c.unreviewed?` · не проверено: ${c.unreviewed}`:''}`:'Проверка пунктов по ТК РФ',()=>{auditFilter=a&&!a.stale&&c.conflicts?'conflicts':'all';if(a){auditReportChoice.scope=JSON.stringify([d.id,d.source_revision]);auditReportChoice.value=variant;state.auditSavedChoice={...auditReportChoice};auditReading(d,a).filter=auditFilter;}setTab('tk');},'audit-summary-link',Boolean(a),true);
 const solCount=arr(r?.findings).length,baseCount=arr(d.findings).length,mode=analysisMode(),baseLabel=['llm','hybrid','local_llm'].includes(mode)?'Локальный разбор':mode==='rules'?'Базовый разбор':'Базовые замечания';
 p.append(node('div',{class:'report-availability'},card('Sol',r?(r.fresh?'Готов':'Исторический отчёт'):'Нет отчёта',r?`${solCount} ${plural(solCount,['замечание','замечания','замечаний'])}`:'Отчёт по комплекту документов',()=>setTab('sol'),'',Boolean(r),true),card(baseLabel,PROCESSING.has(d.status)?'Проверка продолжается':STATUS[d.status]||d.status,`${baseCount} ${plural(baseCount,['базовое замечание','базовых замечания','базовых замечаний'])}`,()=>setTab('risks')),tk));
}
function renderSummary(p){
  const sol=state.current.sol_report,first=arr(sol?.findings)[0];
  if(!arr(state.current.fields).length&&sol?.fresh&&first)p.append(node('article',{class:'sol-finding-detail overview-sol-condition'},node('h3',{},first.title),node('p',{},first.conclusion||''),first.decision_changing_facts?node('p',{class:'sol-qualifier'},node('strong',{},'Что меняет вывод: '),display(first.decision_changing_facts)):null,button('Открыть замечание Sol',()=>{state.solReview={identity:JSON.stringify([state.current.id,state.current.source_revision,sol.report_sha256]),selected:first.id,filter:'all',search:'',scroll:0};setTab('sol');},'ghost small','arrow-right')));

  const d=state.current,fields=arr(d.fields),findings=arr(d.findings),brief=d.brief||{},analysis=d.analysis||{},partial=analysis.summary_partial===true;
  p.append(node('div',{class:'inspector-title-row'},node('h2',{class:'inspector-title'},'Главное за минуту'),badge(PROFILES[d.profile]||'Договор')),node('p',{class:'inspector-subtitle'},'Суммы, сроки и обязанности. Нажмите на значение — покажем исходный пункт.'));
  if(partial){
    const running=PROCESSING.has(d.status)&&d.status!=='cancelling';
    const message=running?(analysis.general_analysis_complete===true&&analysis.legal_review_pending===true?'Общая часть готова; проверка по ТК продолжается.':'Сводка обновляется по мере проверки фрагментов.'):'Разбор не завершён. Показана последняя предварительная сводка; часть условий и замечаний может отсутствовать.';
    const notice=node('div',{class:'coverage-summary warning summary-partial',role:'status'},badge('Предварительная сводка','warning'),node('p',{},message));
    const done=analysis.summary_windows_done,total=analysis.summary_windows_total;
    if(Number.isSafeInteger(done)&&Number.isSafeInteger(total)&&done>=0&&total>0&&done<=total)notice.append(node('p',{},`Для сводки проверено фрагментов: ${done} из ${total}.`));
    const published=analysis.summary_updated_at;
    if(published&&!Number.isNaN(new Date(published).getTime()))notice.append(node('p',{},'Сводка обновлена: ',node('time',{datetime:published},dateLabel(published,true))));
    p.append(notice);
  }

  
  if(!fields.length){renderAvailability(p);p.append(emptyPanel(PROCESSING.has(d.status)?'Готовим сводку':'Пока нет сводки',PROCESSING.has(d.status)?'Извлечём ключевые условия и покажем их здесь.':'Проверьте доступность текста и состояние обработки.','list'));renderCoverage(p);renderOcrReview(p);if(findings.length)p.append(button(`Базовые замечания · ${findings.length}`,()=>setTab('risks'),'secondary'));if(arr(d.files).length)p.append(fileList());return;}
  const highlights=arr(brief.highlights).length?brief.highlights:fields.filter(f=>f.status!=='not_applicable').slice(0,6);
  const grid=node('div',{class:'field-grid'});for(const field of highlights)grid.append(compactSummaryField(field));p.append(grid);renderAvailability(p);if(isV2())renderOcrReview(p);
  const reviewed=findings.filter(f=>f.status&&f.status!=='open').length;
  const found=fields.filter(f=>f.status==='found').length;
  p.append(node('div',{class:'summary-review-count'},`${found} ${plural(found,['условие найдено','условия найдено','условий найдено'])} · ${findings.length} ${plural(findings.length,['базовое замечание','базовых замечания','базовых замечаний'])} · ${reviewed} ${plural(reviewed,['решение по базовым замечаниям','решения по базовым замечаниям','решений по базовым замечаниям'])} записано`));
  const pending=findings.filter(f=>['open','discuss'].includes(f.status||'open'));
  if(pending.length){
    p.append(node('div',{class:'section-heading'},'Базовые замечания к обсуждению',button(`Все базовые замечания · ${findings.length}`,()=>setTab('risks'),'ghost small','arrow-right')));
    const ranked=[...pending].sort((a,b)=>({high:0,medium:1,low:2}[a.severity]??2)-({high:0,medium:1,low:2}[b.severity]??2));
    for(const f of ranked.slice(0,2))p.append(node('button',{type:'button',class:'summary-risk-preview',onclick:()=>{state.filter='all';setTab('risks');setTimeout(()=>{const card=document.querySelector(`[data-finding-id="${CSS.escape(f.id)}"]`);if(card){card.classList.add('focused');card.tabIndex=-1;card.focus({preventScroll:true});card.scrollIntoView({block:'start',behavior:'instant'});}},30);}},icon('warning'),node('span',{},node('strong',{},f.title),node('p',{},f.action||f.explanation)),icon('chevron-right')));
  }else if(findings.length&&!partial){
    p.append(node('div',{class:'summary-reviewed'},node('p',{},icon('check'),'По всем базовым замечаниям записаны ваши решения. Отчёты Sol и ТК РФ рассматриваются отдельно.'),button('Посмотреть решения',()=>{state.filter='all';setTab('risks');},'secondary small','list')));
  }
  const others=arr(brief.other_fields).length?brief.other_fields:fields.filter(f=>!highlights.some(x=>x.key===f.key)&&f.status!=='not_applicable');
  if(others.length){const list=node('div',{class:'details-content field-list'},others.map(fieldRow));p.append(node('details',{class:'details-block summary-extra'},node('summary',{},`Все условия · ещё ${others.length}`),list));}
  p.append(button('Собрать мой итог',openPersonalBrief,'primary','check'));
  renderCoverage(p);
  if(!isV2())renderOcrReview(p);
  if(arr(d.files).length)p.append(node('div',{class:'section-heading'},'Комплект документов',button('Добавить',()=>openUpload('attachment'),'ghost small','paperclip')),fileList());
}

function renderOcrReview(p){const d=state.current;const questionable=arr(d.spans).filter(s=>s.quality==='needs_review'&&!s.text_reviewed);if(questionable.length){p.append(node('div',{class:'section-heading'},'Проверка распознавания',badge(`${questionable.length} фрагментов`,'warning')));const one=span=>button(`Проверить ${sourceLabel(span)}`,()=>{openSources([span.id]);openOcr(span);},'secondary small','eye');if(!isV2()){for(const span of questionable)p.append(one(span));return;}p.append(notice('Часть текста распознана неуверенно. Пока вы его не подтвердите, модель не отвечает по этим фрагментам, а суммы из них не используются.','warning'),button('Я проверил распознанный текст',confirmAllOcr,'primary','check'),node('details',{class:'details-block'},node('summary',{},`Проверить по одному · ${questionable.length}`),node('div',{class:'details-content'},questionable.map(one))));}}
function confirmAllOcr(){const d=state.current;if(!d)return;const documentId=d.id,sequence=state.selectSequence,count=arr(d.spans).filter(s=>s.quality==='needs_review'&&!s.text_reviewed).length;const body=node('div',{},node('p',{},`Фрагментов с неуверенным распознаванием: ${count}. Подтверждайте, только если сверили их с оригиналом: цифры, даты, суммы и отрицания.`),notice('Текст не меняется. После подтверждения модель отвечает и по этим фрагментам. Если вы найдёте ошибку распознавания, не подтверждайте: исправление текста в версии 2 появится позже.','warning'));const save=button('Я проверил распознанный текст',async()=>{save.disabled=true;try{if(!sameDocumentView(documentId,sequence))throw new Error('Документ изменился. Откройте его заново.');const r=await api(`/api/documents/${encodeURIComponent(documentId)}/ocr-review`,{method:'POST',body:{source_revision:d.source_revision}});if(activeModal(body))closeModal();if(isDeletedDocument(documentId))return;if(sameDocumentView(documentId,sequence)){state.current=r;rememberDocumentTokens(r);reconcileDocumentDrafts(r);state.renderKey='';renderDocument();}toast('Распознанный текст подтверждён.');}catch(e){modalError(body,e);}finally{save.disabled=false;}},'primary','check');modal('Подтвердить распознанный текст?','Весь документ',body,[button('Отмена',closeModal,'secondary'),save],{documentId});}

function fieldCard(f){const ids=arr(f.source_ids).filter(id=>source(id));const found=f.status==='found';const big=found&&/(salary|price|cost|amount|оклад|сумма|цена)/i.test(`${f.key} ${f.label}`)&&display(f.value).length<40;const b=node('button',{type:'button',class:`field-card ${found?'':'missing'} ${big?'big':''}`,disabled:!ids.length,onclick:()=>openSources(ids)},node('span',{class:'field-label'},f.label||f.key),node('span',{class:'field-value'},display(f.value)||FIELD_STATUS[f.status]||'Нет значения'),node('span',{class:'field-source'},ids.length?icon('quote'):icon('info'),ids.length?sourceLabel(source(ids[0])):FIELD_STATUS[f.status]||'Без источника'));return b;}
function fieldRow(f){const ids=arr(f.source_ids).filter(id=>source(id));const value=node('span',{class:'field-value'},display(f.value)||FIELD_STATUS[f.status]||'Нет значения');return node('div',{class:'field-row'},node('span',{class:'field-label'},f.label||f.key),ids.length?node('button',{type:'button',onclick:()=>openSources(ids)},value,node('span',{class:'field-source'},icon('quote'),sourceLabel(source(ids[0])))):value);}
function ocrPageLabel(file,page){
  const record=arr(file.ocr_pages).find(record=>record.page===Number(page));
  const engine=record?.engine==='vision'?'Распознано локальной моделью':record?.engine==='tesseract'?(record.status==='fallback'?'Tesseract · модель не использована':'Распознано Tesseract'):record?'Страница не распознана':'';
  return [engine,ocrRetainedLabel(file)].filter(Boolean).join(' · ');
}
function ocrRetainedLabel(file){
  return [file.ocr_manual_retained?'файл с ручными исправлениями':'',file.ocr_last_attempt?'Обновить OCR не удалось · сохранён предыдущий текст':''].filter(Boolean).join(' · ');
}
function ocrFileLabel(file){
  const records=arr(file.ocr_pages),labels={vision:'локальная модель',tesseract:'Tesseract',unresolved:'непрочитанные страницы'};
  const engines=[...new Set(records.map(record=>labels[record.engine]).filter(Boolean))];
  const summary=engines.length?`Распознавание: ${engines.join(' + ')}${records.some(record=>record.status==='fallback')?' · есть страницы без модели':''}`:'';
  return [summary,ocrRetainedLabel(file)].filter(Boolean).join(' · ');
}
function fileList(){const list=node('div',{class:'files-list'});for(const f of arr(state.current.files))list.append(node('div',{class:'file-list-row'},icon('file'),node('span',{},node('strong',{},bundleFileLabel(f.id,f.name)),node('small',{},`${f.pages||0} ${plural(f.pages||0,['страница','страницы','страниц'])}${ocrFileLabel(f)?` · ${ocrFileLabel(f)}`:''}`)),node('button',{type:'button',class:'icon-button','aria-label':`Открыть ${bundleFileLabel(f.id,f.name)}`,onclick:()=>{showWorkspacePane('document',{focus:true});state.fileId=f.id;state.page=1;state.sourceIds=[];state.activeSourceId=null;clearTransientSelection();state.renderKey='';renderViewer();persistView();}},icon('eye'))));return list;}
function renderCoverage(p){const d=state.current,c=d.coverage||{},a=d.analysis||{},legal=d.legal_snapshot||null;const content=node('div',{class:'details-content'});content.append(node('p',{},node('strong',{},'Как выполнен анализ: '),modeLabel()+'.'));
  if(!['llm','hybrid','local_llm'].includes(analysisMode()))content.append(node('p',{},'Работают извлечение и заданные правила. Свободная интерпретация локальной моделью не подтверждена; ответы в базовом режиме основаны на поиске фрагментов.'));
  const limitations=[...arr(a.limitations),...arr(a.warnings),...arr(c.limitations),...arr(d.files).flatMap(f=>arr(f.warnings))];if(a.error)limitations.push(display(a.error));if(a.llm_error)limitations.push(display(a.llm_error));
  for(const error of arr(a.errors)){if(error.code==='llm_unavailable')limitations.push('Локальная модель недоступна. Проверьте подключение в настройках.');else if(error.code==='window_validation_or_inference_failed')limitations.push(`Часть документа ${error.window||''} не прошла семантическую проверку: ответ не получен или не подтверждён источниками.`);else limitations.push(display(error.detail||error.code||'Не завершён один из этапов анализа.'));}const supported=arr(c.legal_checks||c.supported_checks||c.checked_rules||c.supported||c.checks);const checkNames={conditional_bonus:'условность премии',missing_attachment:'ссылки на отсутствующие приложения',unilateral_change:'одностороннее изменение',unilateral_termination:'односторонний отказ',auto_renewal:'автопролонгация',asymmetric_penalty:'сравнение ставок неустойки',contradictory_amount:'противоречивые суммы',contradictory_dates:'противоречивые даты',ocr_review:'сомнительное распознавание',probation_review:'срок испытания',missing_key_term:'ключевые поля'};const unsupported=arr(c.unsupported_checks||c.not_checked||c.unsupported);if(supported.length)content.append(node('p',{},node('strong',{},'Покрытие: '),supported.map(v=>checkNames[v]||display(v)).join('; ')));if(unsupported.length)content.append(node('p',{},node('strong',{},'Не проверяется: '),unsupported.map(v=>checkNames[v]||display(v)).join('; ')));
  if(a.windows_total!=null)content.append(node('p',{},node('strong',{},'Семантическая проверка: '),`${a.windows_completed||0} из ${a.windows_total} частей документа. ${a.semantic_full_document?'Завершена для полного распознанного комплекта.':'Проверка полного комплекта локальной моделью не завершена.'}`));if(c.legal_status)content.append(node('p',{},node('strong',{},'Проверка по нормам: '),c.legal_status==='verified_snapshot'?'Использован проверенный снимок норм в заявленном профиле.':'Применимая актуальная редакция не подтверждена; правовой вывод ограничен.'));if(c.rules_checked!=null)content.append(node('p',{},`Выполнено правил: ${display(c.rules_checked)}.`));if(c.profile)content.append(node('p',{},`Профиль: ${PROFILES[c.profile]||display(c.profile)}.`));
  if(legal)content.append(node('p',{},node('strong',{},'Правовая база: '),`${legal.title||'Локальный набор норм'}; версия ${legal.version||'не указана'}. Получено: ${legal.retrieved_at||'дата не указана'}. Статус: ${legalReviewLabel(legal.review_status)}.`));else content.append(node('p',{},'Правовая база недоступна. Нельзя считать правовые основания проверенными.'));
  if(legal?.coverage)content.append(node('p',{},'Охват норм: ',arr(legal.coverage).map(display).join('; ')||display(legal.coverage)));
  if(limitations.length){content.append(node('strong',{},'Ограничения этого разбора:'));const ul=node('ul');for(const l of [...new Set(limitations.map(display))])ul.append(node('li',{},l));content.append(ul);}
  content.append(node('p',{},'Отсутствие замечаний означает только отсутствие срабатываний выполненных проверок. Не найденное в тексте условие и отсутствие права — разные вещи.'));
  const incomplete=a.source_reading_complete!==true;
  const overview=node('div',{class:`coverage-summary ${incomplete?'warning':''}`});
  if(incomplete)overview.append(node('p',{},node('strong',{},'Прочитан не весь исходный документ. '),'Выводы относятся только к доступному тексту. Проверьте пропуски в подробностях ниже.'));
  else if(['llm','hybrid','local_llm'].includes(analysisMode())&&!a.semantic_full_document)overview.append(node('p',{},node('strong',{},'Модель проверила не весь текст. '),'Сверьте непроверенные части самостоятельно.'));
  else overview.append(node('p',{},node('strong',{},modeLabel()+'. '),'Отсутствие замечаний не гарантирует, что договор безопасен.'));
  if(c.legal_status!=='verified_snapshot')overview.append(node('p',{},'Правовые ссылки справочные: актуальность и применимость норм требуют проверки.'));
  const details=node('details',{class:'details-block',id:'coverage-details'},node('summary',{},'Что проверено и какие есть ограничения'),content);p.append(overview,details);
}
function legalReviewLabel(value){return {reference_only:'Справочный набор, актуальность требует проверки',unverified:'Актуальность не подтверждена',needs_review:'Требуется проверка',verified:'Проверен в указанном объёме',reviewed:'Проверен в указанном объёме',manual_review_required:'Требуется ручная проверка',current_verified:'Актуальность проверена в указанном объёме',unavailable:'База недоступна'}[value]||value||'Проверка актуальности не указана';}

const AUDIT_STATUS={possible_conflict:'Возможное противоречие',no_conflict_found_in_reviewed_norms:'В проверенных нормах противоречие не найдено',needs_documents:'Нужны документы',needs_source_confirmation:'Нужно уточнить исходный текст',not_applicable:'Норма неприменима к этому условию',unreviewed:'Проверка не завершена',structural:'Заголовок · учтён в составе документа'};
const auditExpanded=new Set();
let auditFilter='all';
const auditReportChoice={scope:null,value:'primary'};
function reportFingerprint(report){const text=JSON.stringify(report)||'';let a=2166136261,b=5381;for(let i=0;i<text.length;i++){a=Math.imul(a^text.charCodeAt(i),16777619);b=Math.imul(b,33)^text.charCodeAt(i);}return `${(a>>>0).toString(16)}-${(b>>>0).toString(16)}-${text.length}`;}
function reportViews(){return state.reportViews||(state.reportViews={});}
function solReadingIdentity(d){return JSON.stringify([d.id,d.source_revision,d.sol_report?.report_sha256]);}
function auditReadingIdentity(d,a=selectedAudit(d)){return JSON.stringify([d.id,d.source_revision,auditReportChoice.value,reportFingerprint(a)]);}
function auditReading(d,a){const identity=auditReadingIdentity(d,a),views=reportViews();if(!views[identity])views[identity]={filter:state.activeAuditReadingIdentity&&state.activeAuditReadingIdentity!==identity?'all':auditFilter,search:'',expanded:[],anchor:null,offset:0};return views[identity];}
function auditItemMatches(item,filter){const complete=item.completeness||{},assessments=arr(item.assessments);if(filter==='all')return true;if(filter==='conflicts')return item.has_possible_conflict===true||item.status==='possible_conflict'||item.model_assessment_status==='possible_conflict';if(filter==='unreviewed')return item.status==='unreviewed'||item.assessment_complete===false||complete.assessment_complete===false;if(filter==='needs_documents')return item.status===filter||complete.needs_documents===true||complete.missing_attachment===true||item.missing_attachment===true||arr(item.document_dependencies).length>0||arr(complete.document_dependencies).length>0||assessments.some(a=>a.status===filter);if(filter==='needs_source_confirmation')return item.status===filter||item.has_source_uncertainty===true||complete.needs_source_confirmation===true||arr(complete.source_reasons).length>0||assessments.some(a=>a.status===filter);return false;}
function solSearchText(f){return [f.id,f.title,f.priority,SOL_STATUS[f.status]||f.status,f.conclusion,...['decision_changing_facts','reasoning','alternatives','source_confidence','wording_vs_compliance'].map(k=>display(f[k])),...arr(f.sources).map(s=>s.quote),...arr(f.norms).flatMap(n=>[n.title,n.edition,n.effective_date,n.effective_date_status,n.effective_date_basis])].filter(Boolean).join(' ').toLocaleLowerCase();}
function auditReports(d){const variants=d.clause_audit_variants;return {primary:d.clause_audit,...(variants&&typeof variants==='object'?Object.fromEntries(['qwen','qwen_quality'].filter(key=>variants[key]&&typeof variants[key]==='object'&&!Array.isArray(variants[key])).map(key=>[key,variants[key]])):{} )};}
function preferredAuditEntry(d){const entries=Object.entries(auditReports(d)).filter(([,report])=>report);return entries.find(([,report])=>!report.stale)||entries[0]||[null,null];}
function auditVersionLabel(value){return {primary:'Основной отчёт',qwen:'Qwen',qwen_quality:'Qwen с обоснованием'}[value]||'Отчёт';}
function selectedAudit(d){
  const scope=JSON.stringify([d.id,d.source_revision]),reports=auditReports(d);
  if(auditReportChoice.scope!==scope){auditReportChoice.scope=scope;auditReportChoice.value=state.auditSavedChoice?.scope===scope?state.auditSavedChoice.value:preferredAuditEntry(d)[0]||'primary';auditFilter='all';}
  if(!Object.hasOwn(reports,auditReportChoice.value)||!reports[auditReportChoice.value])auditReportChoice.value=preferredAuditEntry(d)[0]||'primary';
  return reports[auditReportChoice.value];
}
function auditVersionSelector(d){
  const reports=auditReports(d);if(!reports.qwen&&!reports.qwen_quality)return null;
  const select=node('select',{id:'audit-report-version',value:auditReportChoice.value,'aria-label':'Версия отчёта ТК РФ',onchange:e=>{
    if(!Object.hasOwn(reports,e.target.value))return;auditReportChoice.value=e.target.value;state.auditSavedChoice={...auditReportChoice};auditFilter='all';persistView();renderInspector();
  }});
  for(const [value,label] of [['primary','Основной отчёт'],['qwen','Qwen'],['qwen_quality','Qwen с обоснованием']])if(reports[value])select.append(option(value,label,auditReportChoice.value));
  return node('div',{class:'audit-report-controls'},node('label',{htmlFor:'audit-report-version'},'Версия отчёта'),select);
}

function auditScopeMessage(scope){const selected=`Выбранные статьи: ${arr(scope.selected_articles).join(', ')}. `;if(scope.method==='full_article_passes_then_selected_paragraph_synthesis')return selected+`Полные статьи: проходов ${scope.passes_completed||0} из ${scope.passes_planned||0}. `+(scope.state==='completed'?'Совместная оценка использует выбранные фрагменты правил и исключений.':'Совместная оценка не завершена.');return selected+(scope.state==='completed'?'Полные статьи переданы в совместный запрос; ответ проверен.':'Совместный запрос по полным статьям запланирован; проверяемый итог не получен.');}
function auditSecondaryURL(snapshot){const raw=snapshot?.crosscheck?.url;if(typeof raw!=='string'||/[\x00-\x1f\\]/.test(raw))return null;const safe=safeExternal(raw);if(!safe)return null;const url=new URL(safe);return url.protocol==='https:'&&!url.username&&!url.password?safe:null;}
function auditErrorMessage(code){return ({invalid_evidence_pass:'Предварительный отбор по полным статьям не прошёл проверку; итоговая оценка не выполнена.',incomplete_evidence_pass:'Не все полные статьи получили проверяемый предварительный отбор.',required_article_outside_scope:'Для оценки нужна статья вне найденного набора. Нужен дополнительный поиск норм.',evidence_pass_failed:'Ответ на предварительный отбор по статьям не получен или не прошёл проверку.',synthesis_exceeds_budget:'Совместная оценка всех выбранных правил и исключений не поместилась в запрос. Итог не получен.',invalid_synthesis:'Не получена проверяемая совместная оценка правил и исключений.',corpus_unavailable:'Снимок ТК РФ недоступен или неприменим. Проверьте редакцию, дату получения и причины ограничения источника.',model_unavailable:'Локальная модель не подключена. Проверка по нормам не выполнена.',no_citable_evidence:'Для этой части не найдены статьи, пригодные для цитирования. Нужен ручной поиск норм.',evidence_scope_exceeds_budget:'Полные тексты необходимых статей не поместились в запрос. Эта часть не проверена.',invalid_or_missing_assessment:'Не получена проверяемая оценка этой части. Повторите анализ или проверьте пункт вручную.',model_batch_failed:'Ответ модели не получен или не прошёл проверку. Можно повторить анализ.'})[code]||'Не все части получили проверяемый ответ. Нужна ручная проверка.';}

const AUDIT_EXCEPTION_NOTICE='Краткое объяснение может не перечислять все условия и исключения числовых пределов. Список выделенных фрагментов не является исчерпывающим; применимость требует отдельной проверки.';
function auditNormKey(norm){return typeof norm?.article==='string'&&typeof norm?.paragraph_id==='string'?`${norm.article}:${norm.paragraph_id}`:null;}
function auditNormCard(norm,s,candidate=false){
  const card=node('div',{class:'norm-card'},node('h4',{},(/^Статья\s/i.test(norm.title||'')?norm.title:`Статья ${norm.article} · ${norm.title||'ТК РФ'}`)));
  if(candidate)card.append(notice('Условия и возможные исключения · кандидат; применимость не установлена.','warning'));
  card.append(node('blockquote',{},norm.quote),node('small',{},`Редакция: ${s.edition_date||'не установлена'} · оценка на ${s.assessment_date||'не указана'}`));
  const url=safeExternal(norm.url);if(url)card.append(node('a',{href:url,target:'_blank',rel:'noopener noreferrer',referrerPolicy:'no-referrer'},'Опубликованный источник ↗'));
  const secondary=auditSecondaryURL(s);if(secondary)card.append(node('a',{href:secondary,target:'_blank',rel:'noopener noreferrer',referrerPolicy:'no-referrer'},'Другой издатель · источник сверки (HTTPS) ↗'),node('small',{},`В оглавлении выберите статью ${norm.article}. Неофициальная публикация; сверка текстов не удостоверяет актуальность.`));
  return card;
}

function auditAssessmentCard(assessment,s){
const candidates=arr(assessment.exception_evidence),candidateKeys=new Set(candidates.map(auditNormKey).filter(Boolean));
const review=node('section',{class:'audit-assessment'},node('strong',{},AUDIT_STATUS[assessment.status]||'Оценка модели'),node('p',{},assessment.explanation),notice(AUDIT_EXCEPTION_NOTICE,'warning'),node('small',{},'Оценка модели · цитаты не доказывают правовой вывод'),node('blockquote',{},assessment.contract_quote));
const citedKeys=new Set();
for(const norm of arr(assessment.evidence)){const key=auditNormKey(norm);if(key)citedKeys.add(key);review.append(auditNormCard(norm,s,Boolean(key&&candidateKeys.has(key))));}
const separate=candidates.filter(norm=>!citedKeys.has(auditNormKey(norm)));
if(separate.length){const conditions=node('div',{class:'details-content'});for(const norm of separate)conditions.append(auditNormCard(norm,s,true));review.append(node('details',{class:'details-block'},node('summary',{},`Условия и возможные исключения · ${separate.length}`),conditions));}
  return review;
}

const QUALITY_VERIFICATION={model_checked:'Обоснование проверено моделью',unsupported:'Обоснование не подтверждено моделью',failed:'Проверка обоснования не выполнена',budget_exhausted:'Лимит проверки обоснования достигнут',prompt_budget_exhausted:'Не хватило места для проверки обоснования',not_required:'Дополнительная проверка обоснования не требовалась'};
function shortQualityText(value){return typeof value==='string'&&value.trim()&&value.length<=2400?value:null;}
function qualityRecordCard(record){
  const quality=record?.quality;if(!quality||typeof quality!=='object'||Array.isArray(quality))return null;
  const card=node('section',{class:'audit-assessment'},node('strong',{},'Проверка обоснования моделью'),node('p',{},typeof quality.verification_status==='string'&&Object.hasOwn(QUALITY_VERIFICATION,quality.verification_status)?QUALITY_VERIFICATION[quality.verification_status]:'Проверка обоснования не завершена'));
  const application=shortQualityText(quality.application),facts=shortQualityText(quality.fact_explanation);
  if(application)card.append(node('p',{},node('strong',{},'Применение нормы: '),application));
  if(facts)card.append(node('p',{},node('strong',{},'Факты и обоснование: '),facts));
  return card;
}
function qualityItemDetails(item){
  const content=node('section',{class:'audit-quality-details'},node('p',{},node('strong',{},'Вывод модели: '),typeof item.model_assessment_status==='string'&&Object.hasOwn(AUDIT_STATUS,item.model_assessment_status)?AUDIT_STATUS[item.model_assessment_status]:'Проверка не завершена'));
  const completeness=item.completeness,missing=[];
  if(completeness?.needs_documents===true)missing.push('Нужны документы');
  if(completeness?.needs_source_confirmation===true)missing.push('Нужно уточнить исходный текст');
  if(completeness?.missing_attachment===true)missing.push('Нужно приложение');
  if(completeness?.assessment_complete===false)missing.push('Проверка пункта не завершена');
  for(const dependency of [...arr(completeness?.document_dependencies),...arr(item.document_dependencies),...arr(completeness?.source_reasons)]){const text=shortQualityText(dependency);if(text&&!missing.includes(text))missing.push(text);}
  content.append(node('strong',{},'Что требует уточнения'),node('p',{},missing.length?missing.join('; '):'Уточнения не указаны. Полноту проверки оценивайте отдельно от вывода модели.'));
  const records=arr(item.quality_records).length?item.quality_records:arr(item.assessments).map(assessment=>assessment.quality_record).filter(Boolean);
  for(const record of records){const card=qualityRecordCard(record);if(card)content.append(card);}
  return content;
}

function renderClauseAudit(p){
  const d=state.current,a=selectedAudit(d),c=a?.counts||{},busy=PROCESSING.has(d.status),reading=a?auditReading(d,a):null;if(reading){const identity=auditReadingIdentity(d,a);if(state.activeAuditReadingIdentity===identity&&auditFilter!==state.appliedAuditFilter)reading.filter=auditFilter;auditFilter=reading.filter;state.activeAuditReadingIdentity=identity;state.appliedAuditFilter=auditFilter;}
  p.append(node('h2',{class:'inspector-title'},'Каждый пункт · ТК РФ'),node('p',{class:'inspector-subtitle'},'Все предоставленные фрагменты, проверенные нормы и вопросы, которые остаются открытыми.'));
  if(a){p.dataset.reportReadingIdentity=auditReadingIdentity(d,a);p.dataset.reportReadingKind='audit';}const versions=auditVersionSelector(d);if(versions)p.append(versions);
  if(d.profile==='employment')p.append(node('div',{class:'audit-report-controls'},qualityAuditButton(),node('p',{class:'hint'},'Создаёт отдельный отчёт Qwen с проверкой обоснований.')));
  if(busy)p.append(notice(`${d.status==='cancelling'?'Ожидаем остановки.':'Проверка выполняется.'} ${d.stage||'Подготавливаем исходный текст.'} Предыдущие выводы пока не обновлены.`,'warning'));
  if(a?.stale)p.append(notice('Предыдущая проверка устарела: изменились текст или контекст. Нужен повторный анализ.','warning'));
  if(!a){p.append(emptyPanel(busy?'Проверка выполняется':'Пункты ещё не проверены',busy?'Ход проверки показан над рабочей областью. Можно остановить обработку.':'Нажмите «Повторить анализ», чтобы проверить пункты по сохранённому снимку ТК РФ.','scale'));if(!busy)p.append(reanalysisButton());return;}
  p.append(node('div',{class:'audit-counts'},node('strong',{},`${c.processed||0} из ${c.substantive||0} пунктов проверено`),node('span',{},`Всего фрагментов: ${c.total||0} · заголовков: ${c.structural||0}`),node('span',{},`Возможных противоречий: ${c.conflicts||0} · не проверено: ${c.unreviewed||0}`),node('span',{},`Нужны документы: ${arr(a.items).filter(i=>auditItemMatches(i,'needs_documents')).length} · уточнение текста: ${arr(a.items).filter(i=>auditItemMatches(i,'needs_source_confirmation')).length}. Очереди могут пересекаться`)));
  p.append(notice(a.coverage?.all_chunks_reviewed?'Все фрагменты рассмотрены в пределах найденных норм. Это не подтверждает соответствие всему ТК РФ.':'Проверка содержит ограничения. Прочитайте непроверенные части и найденные вопросы.','warning'));
  const s=a.snapshot||{};
  p.append(node('p',{class:'audit-edition'},`Источник сообщает редакцию ${s.edition_date||'не установлена'}. Дата оценки: ${s.assessment_date||'не указана'}. Актуальность официально не удостоверена.`));
  const limits=node('div',{class:'details-content'},node('p',{},`Редакция действует с ${s.effective_from||'не установлено'}. Следующая известная редакция — с ${s.effective_until_exclusive||'дата не установлена'}. До этой даты могли появиться новые изменения: свежесть источника проверяется отдельно.`),node('p',{},`Источник получен: ${s.source_checked_at||s.fetched_at||'не указано'}. Возраст снимка: ${s.source_age_days??'не установлен'} дн. Обновление требуется не реже чем раз в ${s.freshness_max_age_days||7} дней.`),node('p',{},`Статей в составе: ${s.article_count??'не указано'}; доступны для цитирования: ${s.citable_article_count??'не указано'}; исключено: ${s.excluded_article_count??'не указано'} (в том числе утративших силу: ${s.repealed_article_count??'не указано'}).`));
  for(const text of [...arr(a.limitations),...arr(a.legal_review_limitations).map(l=>l.message)])limits.append(node('p',{},text));
  if(arr(a.errors).length)limits.append(node('p',{},'Некоторые ответы модели не прошли проверку. Полнота проверки не подтверждена.'));
  p.append(node('details',{class:'details-block'},node('summary',{},'Источники, редакция и ограничения'),limits));
  const resume=node('div',{class:'resume-eligibility',id:'audit-resume-eligibility'},button('Проверить возможность продолжения',()=>checkAuditResume(resume),'secondary small','repeat'));p.append(resume);
  const filter=node('select',{id:'audit-item-filter','aria-label':'Фильтр пунктов ТК РФ',value:auditFilter,onchange:e=>{auditFilter=e.target.value;reading.filter=auditFilter;persistView();renderInspector();}});
  const locator=node('input',{id:'audit-item-search',type:'search',value:reading.search,'aria-label':'Найти номер пункта или текст договора',placeholder:'Номер пункта или точная фраза',oninput:e=>{reading.search=e.target.value;persistView();renderInspector();}});p.append(locator);
  for(const [value,label] of Object.entries({all:'Все фрагменты',conflicts:'Возможные противоречия',unreviewed:'Проверка не завершена',needs_documents:'Нужны документы',needs_source_confirmation:'Уточнить текст'}))filter.append(option(value,label,auditFilter));
  const visible=arr(a.items).filter(item=>auditItemMatches(item,auditFilter)&&`${item.label||''} ${item.text||''}`.toLocaleLowerCase().includes(reading.search.toLocaleLowerCase()));
  p.append(node('div',{class:'status-filter'},node('span',{},`${visible.length} из ${arr(a.items).length}`),filter));
  for(const item of visible){
    const key=`${d.id}:${d.source_revision}:${auditReportChoice.value}:${item.id}`,card=node('details',{class:'audit-item',dataset:{auditItem:item.id},open:reading.expanded.includes(item.id),ontoggle:e=>{if(e.target.open){auditExpanded.add(key);if(!reading.expanded.includes(item.id))reading.expanded.push(item.id);}else{auditExpanded.delete(key);reading.expanded=reading.expanded.filter(id=>id!==item.id);}persistView();}});
    card.append(node('summary',{},node('strong',{},item.label),node('span',{class:`audit-status ${item.has_possible_conflict?'audit-conflict':''}`},AUDIT_STATUS[item.status]||'Проверка не завершена'),item.has_possible_conflict&&item.status!=='possible_conflict'?badge('Есть возможное противоречие','warning'):null));
    const body=node('div',{class:'audit-item-body'},node('blockquote',{class:'audit-contract'},item.text),sourceChips(item.source_ids));
    if(auditReportChoice.value==='qwen_quality')body.append(qualityItemDetails(item));
    for(const dependency of arr(item.document_dependencies))body.append(notice(dependency,'warning'));
    for(const scope of arr(item.evidence_scope))body.append(node('p',{class:'audit-scope'},auditScopeMessage(scope)));
    for(const assessment of arr(item.assessments)){
      body.append(auditAssessmentCard(assessment,s));
    }
    for(const error of arr(item.errors))body.append(notice(auditErrorMessage(error),'warning'));
    card.append(body);p.append(card);
  }
  if(!visible.length){
    if(!arr(a.items).length)p.append(emptyPanel('В отчёте пока нет пунктов','Проверьте состояние обработки и объём сохранённой проверки.','list'));
    else{
      const identity=auditReadingIdentity(d,a),empty=emptyPanel('Нет совпадений','Поиск и выбранный фильтр скрывают пункты отчёта.','search');
      if(reading.search)empty.append(node('p',{},`Поиск: «${reading.search}»`));
      empty.append(button('Сбросить поиск и фильтр',()=>{
        if(state.current?.id!==d.id||auditReadingIdentity(state.current,auditReports(state.current)[auditReportChoice.value]||null)!==identity)return;
        reading.search='';reading.filter='all';auditFilter='all';reading.innerTop=0;reading.outerTop=0;reading.anchor=null;reading.offset=0;
        persistView();renderInspector({captureReading:false});const search=$('audit-item-search');if(search){revealInScrollOwners(search);search.focus({preventScroll:true});}
      },'secondary small','repeat'));p.append(empty);
    }
  }
}

const RESUME_REASONS={active:'Обработка уже выполняется.',no_compatible_work:'Совместимой незавершённой проверки нет.',source_changed:'Источники изменились.',profile_changed:'Тип договора изменился.',model_changed:'Настройки модели изменились.',corpus_changed:'Набор норм изменился.',date_incompatible:'Дата проверки несовместима.',invalid_saved_context:'Сохранённого контекста недостаточно для продолжения.'};
async function checkAuditResume(container){
  const id=state.current.id,sequence=state.selectSequence;container.replaceChildren(notice('Проверяем сохранённый контекст без обращения к модели…'));
  try{const result=await api(`/api/documents/${id}/clause-audit/resume-eligibility`);if(!sameDocumentView(id,sequence)||!container.isConnected)return;
    container.replaceChildren(notice(result.allowed?'Сохранённая проверка совместима. Соединение с моделью не проверялось.':RESUME_REASONS[result.reason]||'Продолжение недоступно: проверьте сохранённый контекст.'));
    if(result.held_as_of)container.append(node('p',{},`Дата сохранённой проверки: ${result.held_as_of}`));
    if(result.allowed&&result.resume_request)container.append(button('Продолжить сохранённую проверку',async()=>{
      if(!sameDocumentView(id,sequence)||reanalysisBusy())return;pendingReanalyses.add(id);const control=container.querySelector('.primary');if(control)control.disabled=true;
      try{captureDrafts();if(!await flushBeforeAction()||!sameDocumentView(id,sequence))return;const d=await api(`/api/documents/${id}/clause-audit`,{method:'POST',body:structuredClone(result.resume_request)});if(isDeletedDocument(id)||isDeletedDocument(d.id))return;if(sameDocumentView(id,sequence)){state.current=d;rememberDocumentTokens(d);reconcileDocumentDrafts(d);renderDocument();schedulePoll();}}
      catch(e){if(sameDocumentView(id,sequence)&&container.isConnected)container.replaceChildren(notice('Продолжение не запущено. Состояние могло измениться; проверьте совместимость ещё раз.','warning'),button('Проверить снова',()=>checkAuditResume(container),'secondary small'));}
      finally{pendingReanalyses.delete(id);if(control)control.disabled=reanalysisBusy();refreshReanalysisControls();}
    },'primary small','repeat'));
  }catch(e){if(sameDocumentView(id,sequence)&&container.isConnected)container.replaceChildren(notice('Не удалось проверить возможность продолжения. Сохранённый отчёт не изменён.','warning'),button('Повторить проверку',()=>checkAuditResume(container),'secondary small'));}
}

function renderRisks(p){const findings=arr(state.current.findings);p.append(node('div',{class:'inspector-title-row'},node('h2',{class:'inspector-title'},'Что важно обсудить'),badge(`${findings.length} замечаний`,findings.length?'warning':'')),node('p',{class:'inspector-subtitle'},'Приоритет относится к последствиям для выбранной стороны. У каждого замечания — источник и следующий шаг.'));
  if(!findings.length){p.append(emptyPanel(PROCESSING.has(state.current.status)?'Проверки ещё идут':'Замечаний по выполненным правилам нет',PROCESSING.has(state.current.status)?'Не делайте вывод о договоре до завершения анализа.':'Это не заключение о безопасности договора. Проверьте покрытие, качество распознавания и недостающие условия.','shield'));renderCoverage(p);return;}
  const select=node('select',{'aria-label':'Фильтр замечаний',onchange:e=>{state.filter=e.target.value;renderInspector();}});for(const [value,label] of Object.entries({all:'Все замечания',...FINDING_STATUS}))select.append(option(value,label,state.filter));const visible=findings.filter(f=>state.filter==='all'||(f.status||'open')===state.filter);p.append(node('div',{class:'status-filter'},node('span',{},`${visible.length} из ${findings.length}`),select));if(!visible.length)p.append(emptyPanel('В этой группе пока ничего нет','Измените фильтр или назначьте статус замечанию.','check'));for(const f of visible)p.append(findingCard(f));}
function findingCard(f){
  const card=node('article',{class:'finding-card',dataset:{findingId:f.id}});
  card.append(node('div',{class:'finding-top'},node('div',{class:'finding-tags'},badge(SEVERITY[f.severity]||'Обратите внимание',f.severity==='high'?'danger':f.severity==='medium'?'warning':''),badge(CATEGORY[f.category]||'Замечание'))),node('h3',{},f.title||'Замечание'),node('p',{class:'finding-explanation'},f.explanation||'Подробности не предоставлены.'),sourceChips(f.source_ids));
  appendRiskMicroactions(card,f);
  if(f.action)card.append(node('div',{class:'finding-action'},icon('arrow-right'),node('span',{},f.action)));
  const grounds=node('div',{class:'details-content'});
  if(arr(f.legal_refs).length){for(const ref of f.legal_refs){const norm=arr(state.current.legal_snapshot?.norms).find(n=>n.id===(typeof ref==='string'?ref:ref.id));grounds.append(norm?normCard(norm):node('p',{},'Норма не найдена в доступном локальном наборе. Основание требует проверки.'));}}
  else grounds.append(node('p',{},f.category==='legal'?'Прямая ссылка на применимую норму для этого замечания не подтверждена.':'Это замечание об условиях или данных. Оно само по себе не является выводом о нарушении закона.'));
  card.append(node('details',{class:'details-block'},node('summary',{},'Основание и границы вывода'),grounds));
  const status=node('select',{'aria-label':`Статус: ${f.title}`,onchange:e=>updateFinding(f,{status:e.target.value},{undo:true})});for(const [id,label]of Object.entries(FINDING_STATUS))status.append(option(id,label,f.status||'open'));
  const hasEdit=arr(state.current.suggestions).some(e=>e.finding_id===f.id);card.append(node('div',{class:'finding-footer'},status,soonIf(button(hasEdit?'К правке':'Предложить правку',()=>prepareEdit(f),'ghost small','edit'))));
  const entry=findingDraft(f),note=node('textarea',{class:'finding-note',value:entry.value,placeholder:'Контекст или решение по этому пункту…','aria-label':`Заметка: ${f.title}`,maxLength:6000,oninput:e=>drafts.set(entry,e.target.value)});
  card.append(node('details',{class:'details-block',open:entry.dirty},node('summary',{},entry.value?'Личная заметка':'Добавить личную заметку'),node('div',{class:'details-content'},note,draftStatus(entry))));return card;
}

function normCard(n){const card=node('div',{class:'norm-card'},node('h4',{},[n.title,n.article].filter(Boolean).join(' · ')));if(n.text)card.append(node('blockquote',{},n.text));card.append(node('div',{class:'norm-meta'},node('span',{},`Действует с: ${n.valid_from||'не указано'}`),node('span',{},`По: ${n.valid_to||'не указано'}`),node('span',{},`Проверка: ${n.verified_at||'не подтверждена'}`)));const url=safeExternal(n.source_url);if(url)card.append(node('a',{href:url,target:'_blank',rel:'noopener noreferrer',referrerPolicy:'no-referrer'},'Открыть опубликованный источник ↗'));if(n.notes)card.append(node('p',{},n.notes));if(!['verified','current','current_verified','reviewed'].includes(n.status))card.append(notice(legalReviewLabel(n.status),'warning'));return card;}
async function updateFinding(f,patch,{undo=false}={}){
  const id=state.current.id,sequence=state.selectSequence,previous=Object.fromEntries(Object.keys(patch).map(k=>[k,f[k]??(k==='status'?'open':'')]));
  try{
    const updated=await reviewWrite(id,`/api/documents/${id}/findings/${f.id}`,{method:'PATCH',body:patch});
    if(sameDocumentView(id,sequence)){const i=state.current.findings.findIndex(x=>x.id===f.id);if(i>=0)state.current.findings[i]=updated;drafts.reconcile(id,`finding:${f.id}`,updated.note||'',updated.edit_tokens?.note);renderInspector();}
    toast(patch.note!==undefined?'Заметка сохранена.':'Решение сохранено в личном итоге.',{undo:undo?async()=>{const reverted=await reviewWrite(id,`/api/documents/${id}/findings/${f.id}`,{method:'PATCH',body:previous});if(state.current?.id===id){const i=state.current.findings.findIndex(x=>x.id===f.id);if(i>=0)state.current.findings[i]=reverted;renderInspector();}}:null});return updated;
  }catch(e){if(e.code==='edit_conflict')await refreshAfterConflict(id,sequence);else if(sameDocumentView(id,sequence))renderInspector();toast(e.message,{error:true});return null;}
}

async function addNegotiationQuestion(f){return addPreparedQuestion(f.help?.question||f.action||`Просьба уточнить: ${f.title}`,f);}

const SOL_STATUS={clear_conflict:'Явное противоречие',conditional_risk:'Условный риск',unresolved:'Недостаточно данных'};
const pendingSolRequests=new Map(),solRequestErrors=new Map(),solDrafts=new Map();
function solDraftKey(d=state.current){return `punkt.sol-draft.v2:${d.id}:${d.source_revision}:${d.sol_report?.report_sha256||'none'}:${state.solFindingId||'report'}`;}
const solStorageErrors=new Set();
function isDeletedDocument(id){
  if(!id)return false;if(deletedDraftDocuments.has(id))return true;
  if(hasDocumentDeletionMarker(id)){observeDocumentDeletion(id);return true;}
  return false;
}
function clearDeletedDocumentView(id){
  if(state.current?.id!==id)return false;
  const active=document.activeElement,ownedModal=$('modal').dataset.documentId===id,ownedFocus=Boolean(active&&($('workspace')?.contains(active)||ownedModal&&$('modal-content')?.contains(active)));
  if(navigationState.returnToAnalysis?.documentId===id)navigationState.returnToAnalysis=null;
  if(navigationState.sidebarReturnDocumentId===id||focusDocumentOwner(navigationState.sidebarReturn)===id){navigationState.sidebarReturn=null;navigationState.sidebarReturnDocumentId=null;}
  if(navigationState.modalReturn?.documentId===id||focusDocumentOwner(navigationState.modalReturn?.element)===id)navigationState.modalReturn=null;
  state.solReview=null;state.reportViews={};state.workspaceReading=null;state.readingPositions={};state.activeAuditReadingIdentity=null;
  clearTimeout(state.poll);state.selectSequence++;if(state.selectionRequest?.id===id){state.selectionAttempt++;state.selectionRequest=null;state.selectionRenderPending=false;}documentPolling.generation++;documentPolling.owner=null;documentPolling.etag=null;
  clearTransientSelection();state.current=null;state.sourceIds=[];state.activeSourceId=null;state.fileId=null;state.renderKey='';state.asking=false;state.pendingQuestion='';state.pendingViewerPosition=null;
  for(const name of ['inspector','page-view','source-panel','document-title','document-full-title','document-context-summary','document-state-summary','document-meta','context-value','viewer-file','viewer-page-location','viewer-notice','selection-caption'])$(name)?.replaceChildren();
  const file=$('viewer-file');if(file)file.value='';const page=$('viewer-page-input');if(page)page.value='';const counter=$('page-counter');if(counter)counter.textContent='—';
  $('document-switcher')?.setAttribute('aria-label','Сменить договор');
  $('download-original')?.removeAttribute('href');$('download-original')?.removeAttribute('download');
  if(ownedModal){navigationState.modalBack=null;if($('modal').open)closeModal();$('modal-content')?.replaceChildren();}
  $('workspace').inert=false;$('workspace').hidden=true;$('welcome').hidden=false;document.title='Пункт · Договор понятен';renderWelcome();if(ownedFocus)$('welcome-title')?.focus({preventScroll:true});return true;
}
function observeDocumentDeletion(id){
  if(deletedDraftDocuments.has(id))return;
  const result=cleanupDocumentDrafts(id);
  clearDeletedDocumentView(id);
  renderSidebar();
  if(result.status==='deleted_cleanup_pending')toast('Документ удалён. Не удалось завершить очистку в этом браузере.',{error:true,persistent:true,action:{label:'Повторить очистку',run:()=>cleanupDocumentDrafts(id).status==='deleted'}});
}
function receiveDocumentDeletion(event){
  if(event.key?.startsWith(DOCUMENT_DELETION_PREFIX)&&event.newValue==='1'){try{observeDocumentDeletion(decodeURIComponent(event.key.slice(DOCUMENT_DELETION_PREFIX.length)));}catch{/* Ignore malformed foreign storage keys. */}}
}
function documentBrowserDraftKey(key,id){return ['punkt.sol-draft.v1:','punkt.sol-draft.v2:','punkt.qwen-inactive.v1:'].some(prefix=>key.startsWith(`${prefix}${id}:`));}
function cleanupDocumentDrafts(id){
  if(sidebarView.libraryFocus?.id===`document-item-${id}`)sidebarView.libraryFocus=null;
  deletedDraftDocuments.add(id);drafts.discard(id);
  state.documents=state.documents.filter(d=>d.id!==id);
  const base=`/api/documents/${id}`;for(const key of reviewTokens.keys())if(key===base||key.startsWith(base+'/'))reviewTokens.delete(key);
  for(const map of [solDrafts,solRequestErrors])for(const key of map.keys())if(documentBrowserDraftKey(key,id))map.delete(key);
  for(const key of solStorageErrors)if(documentBrowserDraftKey(key,id))solStorageErrors.delete(key);
  pendingSolRequests.delete(id);pendingChatRequests.delete(id);chatRequestErrors.delete(id);chatRequestErrorCodes.delete(id);
  let failed=false;const keys=[];
  try{localStorage.setItem(DOCUMENT_DELETION_PREFIX+encodeURIComponent(id),'1');}catch{failed=true;}
  try{if(typeof forgetDocumentReading==='function'&&forgetDocumentReading(id)===false)failed=true;}catch{failed=true;}
  try{for(let i=0;i<localStorage.length;i++){const key=localStorage.key(i);if(key&&documentBrowserDraftKey(key,id))keys.push(key);}}catch{failed=true;}
  for(const key of keys)try{localStorage.removeItem(key);}catch{failed=true;}
  if(savedView.documentId===id){try{localStorage.removeItem(STORAGE_KEY);savedView={};}catch{failed=true;}}
  return {status:failed?'deleted_cleanup_pending':'deleted'};
}
function hasUnsavedSolDrafts(){return [...solStorageErrors].some(key=>Boolean(solDrafts.get(key)?.question));}
function solDraft(){if(isDeletedDocument(state.current?.id))return {question:''};const key=solDraftKey();if(!solDrafts.has(key)){let value={question:''};try{let stored=JSON.parse(localStorage.getItem(key)||'null');if(!stored&&!state.solFindingId)stored=JSON.parse(localStorage.getItem(`punkt.sol-draft.v1:${state.current.id}:${state.current.sol_report?.report_sha256||'none'}`)||'null');if(stored&&typeof stored.question==='string')value=stored;}catch{solStorageErrors.add(key);}solDrafts.set(key,value);}return solDrafts.get(key);}
function saveSolDraft(value,key=solDraftKey()){const id=key.match(/^punkt\.sol-draft\.v[12]:([^:]+):/)?.[1];if(isDeletedDocument(id))return;solDrafts.set(key,value);try{localStorage.setItem(key,JSON.stringify(value));solStorageErrors.delete(key);}catch{solStorageErrors.add(key);}const status=state.current&&key===solDraftKey()?$('sol-draft-status'):null;if(status)status.textContent=solStorageErrors.has(key)?'Не сохранено в браузере. Текст остаётся в этом окне. Повторите сохранение.':'Черновик сохранён в этом браузере';}
function focusComposer(provider=state.chatProvider){const input=$(provider==='sol'?'sol-chat-input':'chat-input');if(!input)return;input.focus({preventScroll:true});if(provider==='sol'){const d=solDraft();if(input.setSelectionRange&&Number.isInteger(d.caretStart))input.setSelectionRange(d.caretStart,d.caretEnd??d.caretStart);}revealInScrollOwners(input);}
function openSolSource(ref){if(state.current?.sol_report?.fresh!==true){toast('Источник относится к прежней версии комплекта.',{error:true});return;}const file=arr(state.current?.files).find(f=>f.id===ref.file_id);if(!file||!Number.isInteger(ref.page)||ref.page<1||ref.page>viewerPageCount(file)){toast('Страница недоступна в этой версии комплекта.',{error:true});return;}showWorkspacePane('document',{focus:true});state.fileId=file.id;state.page=ref.page;state.viewerMode='original';state.sourceIds=[];state.activeSourceId=null;clearTransientSelection();state.renderKey='';renderViewer();persistView();announce('Открыта страница источника Sol. Точное положение цитаты не установлено.');}
function discussSol(findingId=null){captureDrafts();state.chatProvider='sol';state.solFindingId=findingId;setTab('chat',{capture:false});focusComposer('sol');}
function solSourceButton(ref,disabled=false){const b=button(`${ref.file||ref.file_name||'Источник'} · стр. ${ref.page}`,()=>openSolSource(ref),'source-chip','quote');b.disabled=disabled;return b;}
function renderSolReport(p){
  const r=state.current.sol_report;p.append(node('h2',{class:'inspector-title'},'Отчёт Sol'));
  if(!r){p.append(emptyPanel('Отчёт Sol ещё не прикреплён','После импорта проверенного отчёта здесь появятся выводы и ссылки на страницы.','spark'));return;}
  const documents=arr(r.documents),findings=arr(r.findings),pages=documents.reduce((n,f)=>n+arr(f.covered_pages).length,0);
  p.append(node('p',{class:'inspector-subtitle'},`GPT-6.1 Sol · ${r.snapshot_date||''}`),badge(r.fresh?'Источники совпадают':'Исторический отчёт · источники изменились',r.fresh?'':'warning'),node('p',{},`${documents.length} ${plural(documents.length,['файл','файла','файлов'])} · ${pages} стр. рассмотрено · ${findings.length} ${plural(findings.length,['замечание','замечания','замечаний'])}`),node('details',{class:'details-block'},node('summary',{},'Данные отчёта'),node('p',{class:'inspector-subtitle review-text'},`SHA-256: ${r.report_sha256}`)));
  if(!r.fresh)p.append(notice('Отчёт относится к прежней версии комплекта. Чат Sol и ссылки на текущие страницы отключены.','warning'));
  const discuss=button('Обсудить с Sol',()=>discussSol(),'primary small','message');discuss.disabled=!r.fresh;p.append(discuss);
  for(const text of arr(r.executive_summary))p.append(node('p',{},text));
  const limits=node('details',{class:'details-block',open:true},node('summary',{},'Объём и ограничения · совпадение источников не подтверждает актуальность закона'),node('div',{class:'details-content'},node('p',{},r.normative_basis||''),...arr(r.limitations).map(text=>node('p',{},text))));p.append(limits);
  const identity=solReadingIdentity(state.current);
  if(state.solReview?.identity!==identity)state.solReview=reportViews()[identity]||{identity,selected:findings[0]?.id||null,filter:'all',search:'',scroll:0};reportViews()[identity]=state.solReview;
  p.dataset.reportReadingIdentity=identity;p.dataset.reportReadingKind='sol';const review=state.solReview,filtered=findings.filter(f=>(review.filter==='all'||f.status===review.filter)&&solSearchText(f).includes(review.search.toLocaleLowerCase()));
  if(!filtered.some(f=>f.id===review.selected))review.selected=filtered[0]?.id||null;
  const choose=id=>{review.scroll=index.scrollTop;review.selected=id;persistView();renderInspector();};
  const index=node('nav',{class:'sol-finding-index',dataset:{solReportIdentity:identity},'aria-label':'Замечания Sol'},node('input',{id:'sol-finding-search',type:'search',value:review.search,placeholder:'Найти текст замечания или цитаты','aria-label':'Найти текст замечания Sol и цитаты',oninput:e=>{review.search=e.target.value;persistView();renderInspector();}}),node('select',{id:'sol-finding-filter','aria-label':'Тип замечаний Sol',value:review.filter,onchange:e=>{review.filter=e.target.value;persistView();renderInspector();}},option('all','Все замечания',review.filter),...Object.entries(SOL_STATUS).map(([id,label])=>option(id,label,review.filter))),node('p',{},`${filtered.length} из ${findings.length}`));
  for(const f of filtered)index.append(node('button',{type:'button',class:`sol-index-item ${review.selected===f.id?'active':''}`,'aria-current':review.selected===f.id?'true':null,onclick:()=>choose(f.id)},`${f.id} · ${f.title}`));
  const layout=node('div',{class:'sol-review-layout'},index),detail=node('div',{class:'sol-detail-container'});layout.append(detail);p.append(layout);index.scrollTop=review.scroll||0;index.addEventListener('scroll',()=>{review.scroll=index.scrollTop;persistView();});
  if(!filtered.length){
    if(!findings.length)detail.append(emptyPanel('В отчёте нет замечаний','Смотрите объём и ограничения отчёта выше.','list'));
    else{
      const empty=emptyPanel('Нет совпадений','Поиск и выбранный фильтр скрывают замечания отчёта.','search');
      if(review.search)empty.append(node('p',{},`Поиск: «${review.search}»`));
      empty.append(button('Сбросить поиск и фильтр',()=>{
        if(!state.current||solReadingIdentity(state.current)!==identity||state.solReview!==review)return;
        review.search='';review.filter='all';review.scroll=0;review.innerTop=0;review.outerTop=0;review.anchor=null;review.offset=0;
        persistView();renderInspector({captureReading:false});const search=$('sol-finding-search');if(search){revealInScrollOwners(search);search.focus({preventScroll:true});}
      },'secondary small','repeat'));detail.append(empty);
    }
  }
  for(const f of filtered.filter(f=>f.id===review.selected)){
    const card=node('article',{class:'chat-message sol-finding-detail',tabIndex:-1,dataset:{solFindingId:f.id}},node('h3',{},`${f.id} · ${f.title}`),badge(SOL_STATUS[f.status]||f.status,f.status==='clear_conflict'?'warning':''),node('p',{},f.priority||''),node('p',{},f.conclusion||''));
    for(const [key,label] of [['decision_changing_facts','Что меняет вывод'],['reasoning','Почему'],['alternatives','Что обсудить'],['source_confidence','Проверка источника'],['wording_vs_compliance','Текст и исполнение']])if(f[key])card.append(node('p',{class:key==='decision_changing_facts'?'sol-qualifier':''},node('strong',{},`${label}: `),display(f[key])));
    for(const ref of arr(f.sources))card.append(node('blockquote',{},ref.quote||''),solSourceButton(ref,!r.fresh));
    for(const norm of arr(f.norms))card.append(node('p',{class:'inspector-subtitle'},[norm.title,norm.edition,`Дата нормы: ${norm.effective_date||'не установлена'}`,`Статус даты: ${norm.effective_date_status||'не установлен'}`,norm.effective_date_basis].filter(Boolean).join(' · ')));
    const ask=button('Обсудить с Sol',()=>discussSol(f.id),'secondary small','message');ask.disabled=!r.fresh;card.append(ask);detail.append(card);
  }
  for(const observation of arr(r.cross_document_observations))p.append(node('div',{class:'inline-notice'},`${arr(observation.files).join(', ')}: ${observation.observation}`));
}
function renderSolChat(p){
  const d=state.current,r=d.sol_report,key=solDraftKey(),draft=solDraft(),pending=pendingSolRequests.get(d.id),finding=arr(r?.findings).find(f=>f.id===state.solFindingId);
  p.append(node('h2',{class:'inspector-title'},'Обсудить отчёт с Sol'),node('p',{class:'inspector-subtitle'},'GPT-6.1 Sol · OpenAI, внешний сервис. Получит полный отчёт, доступный подготовленный текст исходников и до 6 последних совместимых пар вопросов и ответов. Выбор замечания задаёт акцент, а не ограничивает исходники.'));
  if(!r){p.append(notice('Для чата Sol сначала нужен прикреплённый отчёт.','warning'));return;}
  p.append(node('p',{class:'inspector-subtitle'},'Сохранённый отчёт можно читать без подключения к Sol. Доступность Sol проверяется при отправке вопроса.'));
  p.append(node('p',{},`Отчёт ${r.report_sha256.slice(0,12)} · ревизия ${d.source_revision}`),node('p',{},finding?`${finding.id} · ${finding.title}`:'Контекст: весь отчёт'));
  if(finding)p.append(button('Обсудить весь отчёт',()=>discussSol(null),'ghost small'));
  if(!r.fresh)p.append(notice('Источники изменились. История сохранена; вопросы по устаревшему отчёту недоступны.','warning'));
  for(const message of arr(d.sol_messages)){
    const same=message.report_sha256===r.report_sha256&&message.source_revision===d.source_revision&&r.fresh;
    const card=node('article',{class:'chat-message',tabIndex:-1,dataset:{answerId:message.id}},node('div',{class:'chat-question'},message.question),node('div',{class:'chat-label'},`${message.model||'Модель не сохранена'} · ${message.provider||'провайдер не сохранён'}${message.finding_id?` · ${message.finding_id}`:''}${same?'':' · прежний контекст'}`),node('div',{class:'chat-answer'},message.answer));
    for(const ref of arr(message.citations))card.append(solSourceButton(ref,!same));p.append(card);
  }
  const latest=arr(d.sol_messages).at(-1);if(latest)p.append(button('К последнему ответу',()=>showChatResult(latest.id),'ghost small','arrow-right'));
  if(pending)p.append(node('div',{class:'chat-message sol-pending',role:'status'},node('strong',{},'Ожидаем ответ на запрос Sol'),node('p',{},pending.question),node('p',{},pending.focusLabel),node('p',{},`Отчёт ${pending.reportSha256.slice(0,12)} · ревизия ${pending.sourceRevision}`),node('p',{},'Один Sol-запрос на документ. Выбор другого замечания не меняет отправленный вопрос.')));
  const error=solRequestErrors.get(key);if(error)p.append(notice(error,'error'));
  const disabled=Boolean(pending)||!r.fresh;
  const validation=node('span',{id:'sol-question-validation',class:'inline-notice error',role:'status','aria-live':'polite',hidden:true});
  const input=node('textarea',{id:'sol-chat-input',value:draft.question,maxLength:2400,'aria-describedby':'sol-draft-status sol-question-validation','aria-label':'Вопрос к Sol по отчёту',disabled,oninput:e=>{saveSolDraft({question:e.target.value,caretStart:e.target.selectionStart,caretEnd:e.target.selectionEnd},key);send.disabled=disabled||e.target.value.trim().length<2;validation.textContent='';validation.hidden=true;},onselect:e=>saveSolDraft({...solDrafts.get(key),caretStart:e.target.selectionStart,caretEnd:e.target.selectionEnd},key),onkeydown:e=>{if(e.key==='Enter'&&!e.shiftKey){e.preventDefault();submitSolQuestion();}}});
  const send=button(pending?'Ожидаем ответ…':'Спросить Sol',submitSolQuestion,'primary small','send');send.disabled=disabled||draft.question.trim().length<2;
  p.append(node('form',{class:'chat-compose',onsubmit:e=>{e.preventDefault();submitSolQuestion();}},node('div',{class:'chat-compose-box'},input,node('div',{class:'chat-compose-footer'},node('span',{id:'sol-draft-status',role:'status','aria-live':'polite'},solStorageErrors.has(key)?'Не сохранено в браузере. Текст остаётся в этом окне.':'Черновик в этом браузере'),button('Сохранить черновик',()=>saveSolDraft(solDraft()),'ghost small'),node('span',{},'Enter — отправить'),send,validation))));
}
async function submitSolQuestion(){
  const d=state.current,r=d?.sol_report,q=$('sol-chat-input')?.value.trim();if(!d||isDeletedDocument(d.id))return;
  if(!q||q.length<2){const feedback=$('sol-question-validation');if(feedback){feedback.hidden=false;feedback.textContent='Введите вопрос: не менее двух символов.';revealInScrollOwners(feedback);}else announce('Введите вопрос: не менее двух символов.');return;}
  if(!r?.fresh||pendingSolRequests.has(d.id))return;
  const key=solDraftKey(d),finding=state.solFindingId||null,signature=JSON.stringify([q,finding,d.source_revision,r.report_sha256]),draft=solDraft();
  const requestId=draft.signature===signature&&draft.requestId?draft.requestId:(globalThis.crypto?.randomUUID?.()||`sol-${Date.now()}-${Math.random().toString(36).slice(2)}`);
  saveSolDraft({question:q,signature,requestId},key);solRequestErrors.delete(key);pendingSolRequests.set(d.id,Object.freeze({question:q,findingId:finding,focusLabel:finding?`${finding} · ${arr(r.findings).find(f=>f.id===finding)?.title||''}`:'Контекст: весь отчёт',reportSha256:r.report_sha256,sourceRevision:d.source_revision}));renderInspector();
  try{
    const answer=await api(`/api/documents/${d.id}/sol-ask`,{method:'POST',body:{question:q,source_revision:d.source_revision,report_sha256:r.report_sha256,finding_id:finding,client_request_id:requestId}});
    if(isDeletedDocument(d.id))return;
    if(state.current?.id===d.id){state.current.sol_messages=arr(state.current.sol_messages);if(!state.current.sol_messages.some(m=>m.id===answer.id))state.current.sol_messages.push(answer);}
    if(solDrafts.get(key)?.requestId===requestId)saveSolDraft({question:''},key);
    announce('Ответ Sol готов.');
  }catch(e){if(!isDeletedDocument(d.id)){solRequestErrors.set(key,e.message);toast(e.message,{error:true});}}
  finally{pendingSolRequests.delete(d.id);if(state.current?.id===d.id&&state.tab==='chat'&&state.chatProvider==='sol')renderInspector();}
}

function questionsForProfile(){if(state.current.profile==='employment')return ['Какая часть оплаты гарантирована?','Что сказано об испытательном сроке?','Какие документы и приложения нужно запросить?','Каковы условия прекращения договора?'];return ['Какие у меня обязательства и сроки?','Как можно расторгнуть договор?','Какая ответственность предусмотрена для сторон?','Каких приложений не хватает?'];}
function renderChat(p){
  p.append(node('label',{class:'input-group'},'Способ ответа',node('select',{id:'chat-provider','aria-label':'Способ ответа',disabled:qwenContextLocked(),value:state.chatProvider||'qwen',onchange:e=>{if(qwenContextLocked())return;captureDrafts();state.chatProvider=e.target.value;persistView();renderInspector();}},option('qwen',currentResponderLabel(),state.chatProvider||'qwen'),soonIf(option('sol',isV2()?'GPT-6.1 Sol · скоро':'GPT-6.1 Sol · OpenAI',state.chatProvider||'qwen'),{badge:false}))),isV2()?node('small',{class:'soon-hint'},'Ответ через Sol появится позже. Сейчас отвечает поиск по тексту договора.'):null);
  if(state.chatProvider==='sol'){renderSolChat(p);return;}
  const entry=chatDraft(),stale=entry.value.selection&&(entry.value.source_revision!==state.current.source_revision||!source(entry.value.selection.source_ids[0])),messages=arr(state.current.messages);
  const intro=node('div',{class:'chat-intro'},node('h2',{class:'inspector-title'},'Спросите о договоре'),node('p',{class:'inspector-subtitle'},`${currentResponderLabel()}. Контекст: договор и выбранный фрагмент, если он указан ниже. Ответ можно сверить по цитате.`),node('div',{class:'suggested-questions'},questionsForProfile().map(q=>node('button',{type:'button',class:'question-chip',disabled:state.asking||qwenContextLocked(),onclick:()=>{if(qwenContextLocked())return;editChatQuestion(entry,entry.value.question?`${entry.value.question}\n${q}`:q);renderInspector();$('chat-input').focus();}},q))));
  if(messages.length)intro.append(button('К последнему ответу',()=>showChatResult(messages.at(-1).id),'ghost small','arrow-right'));p.append(intro);
  for(const answer of messages)p.append(answerCard(answer));
  if(state.asking)p.append(node('div',{class:'chat-message',id:'chat-pending',tabIndex:-1},node('div',{class:'chat-question'},icon('message'),state.pendingQuestion),node('div',{class:'chat-wait'},node('span',{class:'spinner','aria-hidden':'true'}),'Ищем источники и готовим ответ…')));
  const disabled=qwenContextLocked()||state.asking||PROCESSING.has(state.current.status)||!arr(state.current.spans).length;
  const error=chatRequestErrors.get(state.current.id);
  if(error){const problem=node('div',{class:'chat-error',role:'alert',id:'chat-error'},node('strong',{},'Ответ пока не получен'),node('p',{},error),node('p',{},'Ваш вопрос сохранён в поле ниже. Повтор сохраняет тот же запрос.'));if(['question_request_conflict','question_context_changed'].includes(chatRequestErrorCodes.get(state.current.id)))problem.append(node('p',{},'Контекст изменился. Можно явно отправить текст как новый вопрос после проверки источников.'),node('button',{type:'button',id:'chat-send-as-new',class:'button secondary small',disabled:disabled||Boolean(stale)||entry.value.question.trim().length<2,onclick:sendQuestionAsNew},'Отправить как новый вопрос'));p.append(problem);}
  const validation=node('span',{id:'chat-question-validation',class:'inline-notice error',role:'status','aria-live':'polite',hidden:true});
  const input=node('textarea',{id:'chat-input',disabled:qwenContextLocked(),value:entry.value.question,placeholder:entry.value.selection?'Что вы хотите уточнить об этой фразе?':'Например: что будет, если я захочу расторгнуть договор?','aria-label':'Вопрос по документу','aria-describedby':'chat-question-validation',maxLength:2400,oninput:e=>{if(!qwenContextLocked())editChatQuestion(entry,e.target.value);send.disabled=disabled||stale||e.target.value.trim().length<2;const retry=$('chat-send-as-new');if(retry)retry.disabled=send.disabled;validation.textContent='';validation.hidden=true;},onkeydown:e=>{if(e.key==='Enter'&&!e.shiftKey){e.preventDefault();submitQuestion();}}});
  const send=button(state.asking?'Готовим ответ…':error?'Повторить вопрос':'Спросить',submitQuestion,'primary small','send');send.disabled=disabled||stale||entry.value.question.trim().length<2;
  p.append(node('form',{class:'chat-compose',onsubmit:e=>{e.preventDefault();submitQuestion();}},sourceContextCard(entry),node('div',{class:'chat-compose-box'},input,node('div',{class:'chat-compose-footer'},draftStatus(entry),node('span',{},'Enter — отправить'),send,validation))));
  if(PROCESSING.has(state.current.status))p.append(notice('Документ обрабатывается. Вопрос можно написать сейчас и отправить после завершения.','info'));
  else if(state.asking)p.append(notice('Ищем источники и готовим ответ. Можно написать следующий вопрос.','info'));
  else if(!arr(state.current.spans).length)p.append(notice('Вопрос можно написать сейчас. Отправка станет доступна после обработки документа.','info'));
  if(!state.health?.model_available)p.append(notice(state.health?.mode==='rules'?'Базовый режим: найдём подходящие цитаты в договоре. Для свободного объяснения можно подключить модель в настройках.':'Модель пока недоступна. Найдём подходящие цитаты; состояние подключения можно проверить в настройках.','info'));
}

function editChatQuestion(entry,question){const value={...entry.value,question};if(question!==entry.value.question)delete value.client_request_id;drafts.set(entry,value);}
function currentResponderLabel(){const h=state.health;return h?.mode==='rules'?'Базовый режим · поиск по тексту':h?.model_available?`${h.model||'Локальная модель'} · локальный сервис`:'Локальный сервис · поиск по тексту';}
function answerProvenance(a){return a.model?`${a.model}${a.provider?` · ${a.provider}`:''}`:a.mode==='extractive'?'Поиск по тексту договора':a.mode==='llm'?'Локальная модель · название не сохранено':'Автор ответа не сохранён';}
function answerCard(a){const card=node('article',{class:'chat-message',tabIndex:-1,dataset:{answerId:a.id}});card.append(node('div',{class:'chat-question'},icon('message'),a.question||'Вопрос'),node('div',{class:'chat-label'},icon('shield'),answerProvenance(a)),node('div',{class:'chat-answer'},a.answer||'Ответ не предоставлен.'));
  for(const c of arr(a.citations)){const s=source(c.source_id);card.append(node('blockquote',{},c.text||s?.text||''));if(!s)card.append(node('button',{type:'button',class:'source-chip',disabled:true},'Источник недоступен'));}card.append(sourceChips(arr(a.citations).map(c=>c.source_id)));if(arr(a.limitations).length)card.append(node('div',{class:'chat-limitations'},arr(a.limitations).map(display).join('\n')));return card;}
async function sendQuestionAsNew(){if(qwenContextLocked()||state.asking||PROCESSING.has(state.current?.status))return;const question=$('chat-input')?.value.trim();if(!question||question.length<2)return submitQuestion();const entry=chatDraft(),selection=entry.value.selection;if(selection&&(entry.value.source_revision!==state.current.source_revision||arr(selection.source_ids).some(id=>!source(id)))){toast('Выделите фразу заново: источник изменился.',{error:true});return;}const next={...entry.value};delete next.client_request_id;drafts.set(entry,next);return submitQuestion();}
async function submitQuestion(){
  if(!state.current||isDeletedDocument(state.current.id))return;
  if(qwenContextLocked())return;
  if(state.chatProvider==='sol')return submitSolQuestion();
  const input=$('chat-input'),q=input?.value.trim();
  if(!q||q.length<2){const feedback=$('chat-question-validation');if(feedback){feedback.hidden=false;feedback.textContent='Введите вопрос: не менее двух символов.';revealInScrollOwners(feedback);}else announce('Введите вопрос: не менее двух символов.');return;}
  if(state.asking)return;
  if(PROCESSING.has(state.current.status)){toast('Дождитесь завершения обработки.');return;}
  if(!arr(state.current.spans).length){toast('Сначала загрузите и обработайте документ.');return;}
  const d=state.current,id=d.id,entry=chatDraft();
  if(entry.value.selection&&entry.value.source_revision!==d.source_revision){toast('Выделите фразу заново: источник изменился.',{error:true});return;}
  const requestId=entry.value.question.trim()===q&&entry.value.client_request_id?entry.value.client_request_id:(globalThis.crypto?.randomUUID?.()||`ask-${Date.now()}-${Math.random().toString(36).slice(2)}`);drafts.set(entry,{...entry.value,question:q,client_request_id:requestId});const snapshot=structuredClone(entry.value),draftRevision=entry.revision;
  const request={question:q,client_request_id:requestId};if(snapshot.selection){request.selection=snapshot.selection;request.source_revision=snapshot.source_revision;}
  chatRequestErrors.delete(id);chatRequestErrorCodes.delete(id);state.asking=true;state.pendingQuestion=q;pendingChatRequests.set(id,{question:q});renderInspector();showChatResult(null,{pending:true,ifStillActive:true});
  let answerId=null;
  try{
    await drafts.flushEntry(entry);
    if(isDeletedDocument(id))return;
    if(entry.revision!==draftRevision||JSON.stringify(entry.value)!==JSON.stringify(snapshot)){announce('Вопрос изменён до отправки. Отправьте сохранённый вопрос ещё раз.');return;}
    const answer=await api(`/api/documents/${id}/ask`,{method:'POST',body:request});if(isDeletedDocument(id))return;answerId=answer.id;
    if(state.current?.id===id){state.current.messages=arr(state.current.messages);if(!state.current.messages.some(x=>x.id===answer.id))state.current.messages.push(answer);}
    const composing=state.current?.id===id&&document.activeElement===$('chat-input');
    if(!composing&&entry.revision===draftRevision&&JSON.stringify(entry.value)===JSON.stringify(snapshot)){drafts.set(entry,{question:'',selection:null,source_revision:snapshot.source_revision});await drafts.flushEntry(entry).catch(e=>toast(`Ответ готов, но черновик не удалось обновить: ${e.message}`,{error:true}));}
    if(entry.value.client_request_id===requestId){const next={...entry.value};delete next.client_request_id;drafts.set(entry,next);await drafts.flushEntry(entry).catch(e=>toast(e.message,{error:true}));}
    announce('Ответ готов.');
  }catch(e){if(!isDeletedDocument(id)){chatRequestErrors.set(id,e.message);chatRequestErrorCodes.set(id,e.code);toast(e.message,{error:true});}}
  finally{
    pendingChatRequests.delete(id);
    if(state.current?.id===id){
      state.asking=false;state.pendingQuestion='';
      if(state.tab==='chat'){
        const active=document.activeElement,following=active===$('inspector')||Boolean(active?.closest?.('#chat-pending'));
        renderInspector();
        if(following){if(answerId)showChatResult(answerId,{ifStillActive:true});else showChatResult(null,{error:true,ifStillActive:true});}
      }
    }
  }
}

async function prepareEdit(f,{regenerate=false}={}){if(isV2()){toast(SOON_TEXT);return;}if(PROCESSING.has(state.current?.status)){toast('Дождитесь завершения анализа текущей версии.');return;}if(state.generatingEdit){toast('Предложение уже готовится. Дождитесь результата.');return;}const existing=arr(state.current.suggestions).find(e=>e.finding_id===f.id);if(existing&&!regenerate){setTab('edits');setTimeout(()=>document.querySelector(`[data-edit-id="${CSS.escape(existing.id)}"]`)?.scrollIntoView({block:'nearest'}),20);return;}const id=state.current.id;state.generatingEdit=f.id;if(state.tab==='edits')renderInspector();toast('Готовим предложение на основе выбранного замечания.');try{const edit=await api(`/api/documents/${id}/suggestions`,{method:'POST',body:{finding_id:f.id}});if(state.current?.id!==id)return;reviewTokens.set(`/api/documents/${id}/suggestions/${edit.id}`,{...edit.edit_tokens});state.current.suggestions=arr(state.current.suggestions);const index=state.current.suggestions.findIndex(x=>x.id===edit.id);if(index>=0)state.current.suggestions[index]=edit;else state.current.suggestions.push(edit);setTab('edits');toast(edit.mode==='unavailable'?'Автоматическая редакция не подготовлена. Посмотрите причину в карточке.':'Предложение готово. Проверьте смысл изменения.');}catch(e){toast(e.message,{error:true});}finally{state.generatingEdit=null;if(state.current?.id===id&&state.tab==='edits')renderInspector();}}
function renderEditChanges(edit){
  const review=edit.change_review,proposed=edit.status==='custom'?edit.custom_text:edit.proposed;
  if(!proposed||!review||review.basis!=='server_diff')return null;
  const text=node('div',{class:'edit-diff','aria-label':'Добавления и удаления в проекте формулировки'});
  for(const part of arr(review.segments)){
    if(part.kind==='equal')text.append(node('span',{},part.text));
    else if(part.kind==='added'||part.kind==='removed')text.append(node(part.kind==='added'?'ins':'del',{class:`edit-diff-${part.kind}`},node('span',{class:'sr-only'},part.kind==='added'?' Добавлено: ':' Удалено: '),part.text));
  }
  return node('section',{class:'edit-changes'},node('h4',{},'Изменения для проверки'),node('p',{class:'edit-diff-legend'},'Подчёркнуто — добавлено. Зачёркнуто — удалено.'),text,node('p',{class:'edit-diff-notice'},review.notice||'Сравнение текста не подтверждает смысловую или юридическую корректность предложения.'));
}
function renderEdits(p){const edits=arr(state.current.suggestions);p.append(node('div',{class:'inspector-title-row'},node('h2',{class:'inspector-title'},'Рабочие предложения'),badge(`${edits.length} ${plural(edits.length,['правка','правки','правок'])}`)),node('p',{class:'inspector-subtitle'},'Принимайте, редактируйте или отклоняйте предложения. Решения попадут в отчёт; исходный файл хранится отдельно.'));
  if(!edits.length){const e=emptyPanel('Начните с важного замечания','Откройте риск и нажмите «Предложить правку». Будут показаны исходный текст, новая редакция и цель изменения.','edit');e.append(button('Перейти к замечаниям',()=>setTab('risks'),'secondary small','arrow-right'));p.append(e);return;}
  for(const e of edits){const f=arr(state.current.findings).find(f=>f.id===e.finding_id);const card=node('article',{class:'edit-card',dataset:{editId:e.id}},node('div',{class:'edit-card-header'},node('h3',{},f?.title||'Предложение изменения'),badge(EDIT_STATUS[e.status]||'Предложение',['accepted','custom'].includes(e.status)?'good':e.status==='rejected'?'':'info')),node('div',{class:'edit-before'},node('span',{class:'edit-block-label'},'Исходная формулировка'),e.original||'Текст не предоставлен'),node('div',{class:'edit-after'},node('span',{class:'edit-block-label'},e.status==='custom'?'Ваша редакция':'Предлагается'),e.status==='custom'?(e.custom_text||e.proposed):e.proposed||'Предложение не предоставлено'),renderEditChanges(e));
    card.append(node('p',{class:'edit-rationale'},badge(e.status==='custom'?'Ваша редакция':e.mode==='llm'?'Предложение локальной модели':e.mode==='template'?'Шаблон для согласования':'Нужна ручная редакция',e.status!=='custom'&&e.mode==='unavailable'?'warning':'info')));if(e.rationale)card.append(node('p',{class:'edit-rationale'},e.rationale));card.append(sourceChips(e.source_ids));const accept=button(e.status==='accepted'?'Принято':e.status==='custom'?'Ваша редакция':'Принять',()=>changeEdit(e,{status:'accepted'}),'primary small','check');accept.disabled=PROCESSING.has(state.current.status)||['accepted','custom'].includes(e.status)||!display(e.proposed).trim();const reject=button(e.status==='rejected'?'Отклонено':'Отклонить',()=>changeEdit(e,{status:'rejected'}),'ghost small','close');reject.disabled=PROCESSING.has(state.current.status)||e.status==='rejected';const customise=button('Изменить',()=>openCustomEdit(e),'secondary small','edit');customise.disabled=PROCESSING.has(state.current.status);const copy=button('Копировать',()=>copyText(e.status==='custom'?e.custom_text:e.proposed),'ghost small','copy');copy.disabled=!display(e.status==='custom'?e.custom_text:e.proposed).trim();card.append(node('div',{class:'edit-actions'},accept,customise,reject,copy));if(f&&e.status==='proposed'&&state.health?.model_available&&state.health.mode!=='rules'){const generate=button(state.generatingEdit===f.id?'Готовим предложение…':'Уточнить моделью',()=>prepareEdit(f,{regenerate:true}),'ghost small','spark');generate.disabled=PROCESSING.has(state.current.status)||Boolean(state.generatingEdit);card.append(node('div',{class:'edit-actions'},generate));}p.append(card);}
  p.append(notice('Принятые предложения — рабочая редакция для согласования. Экспорт DOCX создаёт отчёт, а не исправления Track Changes в исходном Word-файле.'));}
async function changeEdit(e,patch){if(PROCESSING.has(state.current?.status)){toast('Дождитесь завершения анализа текущей версии.');return null;}const id=state.current.id,sequence=state.selectSequence,previous={status:e.status||'proposed',custom_text:e.custom_text??null};try{const updated=await reviewWrite(id,`/api/documents/${id}/suggestions/${e.id}`,{method:'PATCH',body:patch});if(sameDocumentView(id,sequence)){const i=state.current.suggestions.findIndex(x=>x.id===e.id);if(i>=0)state.current.suggestions[i]=updated;renderInspector();}toast('Решение по правке сохранено.',{undo:async()=>{const reverted=await reviewWrite(id,`/api/documents/${id}/suggestions/${e.id}`,{method:'PATCH',body:previous});if(state.current?.id===id){const i=state.current.suggestions.findIndex(x=>x.id===e.id);if(i>=0)state.current.suggestions[i]=reverted;renderInspector();}}});return updated;}catch(err){if(err.code==='edit_conflict')await refreshAfterConflict(id,sequence);toast(err.message,{error:true});return null;}}
function openCustomEdit(e){const ta=node('textarea',{class:'edit-custom',value:e.custom_text||e.proposed||'','aria-label':'Ваша редакция пункта',maxLength:16000});const body=node('div',{},node('div',{class:'edit-before'},node('span',{class:'edit-block-label'},'Было'),e.original||''),ta,node('p',{class:'modal-note'},'Сохраняется как ваша рабочая редакция. Её можно отменить после сохранения.'));const save=button('Сохранить редакцию',async()=>{if(!ta.value.trim()){modalError(body,new Error('Введите текст редакции.'));return;}save.disabled=true;try{const updated=await changeEdit(e,{status:'custom',custom_text:ta.value});if(updated)closeModal();}catch{}finally{save.disabled=false;}},'primary','check');modal('Ваша формулировка','Уточните предложение перед обсуждением.',body,[button('Назад',closeModal,'secondary'),save],{documentId:state.current.id});ta.focus();}

function renderNotes(p){
  const d=state.current;p.append(node('h2',{class:'inspector-title'},`Файлы текущей версии ${d.version||1}`),node('div',{class:'source-actions'},button('К заметкам',()=>{$('document-notes')?.focus();$('document-notes')?.scrollIntoView({block:'center'});},'ghost small'),button('К вопросам',()=>{$('negotiation-questions')?.focus();$('negotiation-questions')?.scrollIntoView({block:'center'});},'ghost small')),node('div',{class:'section-heading'},'Файлы комплекта',soonIf(button('Добавить файлы',()=>openUpload('attachment'),'ghost small','paperclip'))),fileList());p.append(node('h2',{class:'inspector-title'},'Мои заметки и вопросы'),node('p',{class:'inspector-subtitle'},'Сохраняются автоматически. Можно свободно переходить между вкладками.'));
  const entry=textDraft('notes'),notes=node('textarea',{id:'document-notes',value:entry.value,placeholder:'Например: важен удалённый формат; обещали фиксированную премию…','aria-label':'Ваши ожидания и заметки',maxLength:12000,oninput:e=>drafts.set(entry,e.target.value)});
  p.append(node('div',{class:'form-section'},node('label',{htmlFor:'document-notes'},'Что важно именно вам'),node('p',{class:'hint'},'Личные ожидания хранятся отдельно от условий договора.'),notes,node('div',{class:'draft-controls'},draftStatus(entry),button('Сохранить сейчас',()=>saveDraftNow(entry).catch(()=>{}),'ghost small','check'))));
  const qe=textDraft('questions'),questions=node('textarea',{id:'negotiation-questions',value:qe.value,placeholder:'Один вопрос на строку. Можно добавить из карточки риска.','aria-label':'Вопросы контрагенту',maxLength:30000,oninput:e=>drafts.set(qe,e.target.value)});
  p.append(node('div',{class:'form-section'},node('label',{htmlFor:'negotiation-questions'},'Что уточнить при обсуждении'),node('p',{class:'hint'},'Эти вопросы войдут в ваш личный итог.'),questions,node('div',{class:'draft-controls'},draftStatus(qe),button('Копировать вопросы',()=>copyText(questions.value),'ghost small','copy'))),button('Открыть мой итог',openPersonalBrief,'primary','check'));
  renderReviewHistory(p);p.append(node('div',{class:'section-heading'},'Версии документа',button('Новая версия',()=>openUpload('version'),'ghost small','plus')));
  for(const v of versionFamily(d))p.append(node('button',{type:'button',class:`version-card ${v.id===d.id?'active':''}`,onclick:()=>{if(v.id!==d.id)selectDocument(v.id);}},node('span',{},node('strong',{},`Версия ${v.version||1} · ${v.title||'Договор'}`),node('small',{},`${dateLabel(v.updated_at||v.created_at,true)} · ${STATUS[v.status]||v.status}`)),v.id===d.id?badge('Открыта','good'):icon('chevron-right')));

}

function renderReviewHistory(p){
  const history=arr(state.current.review_history);if(!history.length)return;
  p.append(node('div',{class:'section-heading'},'Предыдущие решения',badge(`${history.length} записей`)),node('p',{class:'inspector-subtitle'},'Архив ваших решений до изменения контекста или источников. Текущие замечания требуют новой проверки.'));
  for(const h of [...history].reverse()){
    const content=node('div',{class:'details-content'},node('p',{},`${PROFILES[h.profile]||h.profile||'Общий профиль'} · ${PARTIES[h.party]||h.party||'Сторона не указана'} · редакция текста ${h.source_revision||'—'}`));
    for(const f of arr(h.findings))content.append(node('div',{class:'review-entry'},node('strong',{},f.title||f.rule_id||'Замечание'),node('div',{},badge(FINDING_STATUS[f.status]||f.status||'Без статуса')),f.note?node('p',{class:'review-text'},f.note):null));
    for(const e of arr(h.suggestions)){
      const f=arr(h.findings).find(x=>x.id===e.finding_id);const entry=node('div',{class:'review-entry'},node('strong',{},f?.title||'Сохранённое предложение'),node('div',{},badge(EDIT_STATUS[e.status]||e.status||'Предложение')));
      const version=e.status==='custom'?e.custom_text:e.proposed;if(version)entry.append(node('p',{class:'review-text'},version));
      if(e.original)entry.append(node('details',{class:'review-original'},node('summary',{},'Исходный фрагмент той редакции'),node('p',{class:'review-text'},e.original)));
      content.append(entry);
    }
    if(arr(h.messages).length){
      content.append(node('h4',{},'Ответы до изменения контекста'));
      for(const m of h.messages){const entry=node('div',{class:'review-entry'},node('strong',{},m.question||'Вопрос'),node('p',{class:'review-text'},m.answer||''));for(const c of arr(m.citations))entry.append(node('blockquote',{},`${c.file_name||'Документ'}, стр. ${c.page||'—'}: ${c.text||''}`));content.append(entry);}
    }
    if(h.clause_audit){
      const a=h.clause_audit,s=a.snapshot||{},historyBody=node('div',{class:'details-content'},node('p',{},`Оценка на ${s.assessment_date||'не указано'}, редакция ${s.edition_date||'не установлена'}. Это прежний текст и прежние выводы.`));
      for(const item of arr(a.items)){
        const entry=node('details',{class:'audit-item'},node('summary',{},`${item.label} · ${AUDIT_STATUS[item.status]||'Не проверено'}`),node('blockquote',{},item.text));
        for(const review of arr(item.assessments))entry.append(auditAssessmentCard(review,s));
        historyBody.append(entry);
      }
      content.append(node('details',{},node('summary',{},`Прежняя проверка ТК РФ · ${a.counts?.total||arr(a.items).length} фрагментов`),historyBody));
    }
    const pack=h.legal_snapshot;
    content.append(node('p',{class:'review-text'},pack?`Правовой пакет этой записи: ${pack.title||'Сохранённый пакет'} · ${pack.version||'без версии'} · ${legalReviewLabel(pack.review_status)}`:'Правовой пакет этой записи не сохранён.'));
    const used=new Set([...arr(h.findings),...arr(h.messages),...arr(h.suggestions)].flatMap(item=>arr(item.legal_refs).map(ref=>typeof ref==='string'?ref:ref.id)));
    for(const n of arr(pack?.norms))if(used.has(n.id))content.append(normCard(n));
    p.append(node('details',{class:'details-block'},node('summary',{},`${dateLabel(h.at,true)} · ${h.reason||'Контекст изменён'}`),content));
  }
}
function versionFamily(d){const docs=[...state.documents];if(!docs.some(x=>x.id===d.id))docs.push(d);const rootOf=x=>{const seen=new Set();let cur=x;while(cur.parent_id&&!seen.has(cur.id)){seen.add(cur.id);const parent=docs.find(z=>z.id===cur.parent_id);if(!parent)return cur.parent_id;cur=parent;}return cur.id;};const root=rootOf(d);return docs.filter(x=>rootOf(x)===root).sort((a,b)=>(b.version||1)-(a.version||1));}
async function saveDocumentText(patch,b){const id=state.current.id;if(patch.questions&&(patch.questions.length>100||patch.questions.some(q=>q.length>2400))){toast('Можно сохранить до 100 вопросов, каждый не длиннее 2400 символов.',{error:true});return;}b.disabled=true;try{const d=await reviewWrite(id,`/api/documents/${id}`,{method:'PATCH',body:patch});if(state.current?.id===id){state.current=d;rememberDocumentTokens(d);reconcileDocumentDrafts(d);}toast('Сохранено.');}catch(e){toast(e.message,{error:true});}finally{b.disabled=false;}}

function openUpload(mode='new',initialFiles=[]){
  if(mode==='attachment'&&isV2()){toast(SOON_TEXT);return;}
  if(!state.csrf){toast('Откройте приложение Пункт и проверьте соединение.',{error:true});return;}
  if(state.uploading){toast('Файлы уже загружаются.');return;}
  if(mode==='new'&&pendingNewUpload){
    const previous=pendingNewUpload;
    if(!initialFiles.length||previous.matches(initialFiles)){previous.resume();return;}
    if(hasUnsentUploadExpectations()){
      const body=node('div',{},notice('В незавершённом комплекте остался ваш текст ожиданий. Он хранится только в этом окне.','warning'),node('p',{},'Продолжите прежний комплект или явно сбросьте его, чтобы начать с выбранными сейчас файлами.'),node('p',{},'Прежний комплект: ',previous.fileNames().join(', ')||'файлы ещё не выбраны'),node('p',{},'Новые выбранные файлы: ',initialFiles.map(file=>file.name).join(', ')));
      modal('Какой комплект продолжить?','Ожидания прежнего договора не попадут в новый автоматически.',body,[button('Продолжить прежний комплект',()=>{if(activeModal(body)&&pendingNewUpload===previous)previous.resume();},'secondary'),button('Начать новый · сбросить текст',()=>{if(!activeModal(body)||state.uploading||pendingNewUpload!==previous)return;retireNewUpload(previous);openUpload('new',initialFiles);},'primary')]);return;
    }
    retireNewUpload(previous);
  }
  let files=[...initialFiles],operationId=null,intent=null,confirmed=null;const current=state.current;
  let collector=null;
  function invalidateUploadIntent(){operationId=null;intent=null;}
  if(mode!=='new'&&!current)return;
  const title=mode==='attachment'?'Добавить файлы к договору':mode==='version'?'Новая версия договора':'Файлы одного договора';
  const submitLabel=mode==='attachment'?'Добавить и обновить':'Разобрать договор';
  const input=node('input',{type:'file',multiple:true,accept:'.pdf,.docx,.png,.jpg,.jpeg,.tif,.tiff,.txt,.odt,.rtf,.doc,.pages',hidden:true,onchange:e=>{addFiles([...e.target.files]);input.value='';}});
  const body=node('div',{},input);if(mode==='version')body.append(node('details',{class:'details-block'},node('summary',{},'Файлы предыдущей версии · не включены в новую'),node('ul',{},arr(current.files).map(f=>node('li',{},f.name))),node('p',{},'Загрузите полный новый комплект. Файлы и решения предыдущей версии автоматически не переносятся.')));
  if(state.health?.preview)body.append(notice('Демонстрационная среда: загружайте только учебные файлы. Они будут обработаны на сервере стенда, а не на вашем компьютере.','warning'));
  const drop=node('div',{class:'modal-drop',role:'button',tabIndex:0,onclick:()=>input.click(),onkeydown:e=>{if(e.key==='Enter'||e.key===' '){e.preventDefault();input.click();}}},icon('upload'),node('strong',{},'Выберите файлы или перетащите сюда'),node('small',{},'PDF, DOCX, TXT, PNG, JPG, TIFF · можно несколько файлов'));
  bindDrop(drop,addFiles);const listing=node('div',{class:'upload-files'}),summary=node('p',{class:'upload-summary',role:'status','aria-live':'polite'}),addMore=button('Добавить ещё файлы',()=>input.click(),'secondary small','plus');
  body.append(drop,node('div',{class:'upload-selection'},summary,addMore),listing);
  body.append(node('p',{class:'modal-note'},`До ${state.health?.limits?.max_file_mb||25} МБ на файл; до ${state.health?.limits?.max_files||12} файлов в договоре; до ${state.health?.limits?.max_request_mb||80} МБ за одну загрузку.`));
  const profile=node('select',{id:'upload-profile'}),party=node('select',{id:'upload-party'});
  for(const [v,t]of Object.entries(PROFILES))profile.append(option(v,t,mode==='new'?'auto':current?.profile||'auto'));
  for(const [v,t]of Object.entries(PARTIES))party.append(option(v,t,mode==='new'?'neutral':current?.party||'neutral'));
  if(mode!=='attachment')body.append(node('div',{class:'modal-fields'},node('div',{class:'input-group'},node('label',{htmlFor:'upload-profile'},'Тип договора'),profile),node('div',{class:'input-group'},node('label',{htmlFor:'upload-party'},'Ваша сторона'),party)));
  const notes=node('textarea',{id:'upload-expectations',value:'',placeholder:'Что особенно важно проверить? Необязательно.','aria-label':'Ваши ожидания от проверки',maxLength:10000});
  if(mode==='new')body.append(node('div',{class:'input-group'},node('label',{htmlFor:'upload-expectations'},'Что важно вам'),notes,node('small',{},'Сохраним в личных заметках отдельно от текста договора.')));
  const retained=node('p',{class:'modal-note'},'Закрытие не удаляет комплект. До загрузки или сброса файлы и ожидания сохраняются только в этом окне.');if(mode==='new')body.append(retained);
  body.append(node('p',{class:'modal-note'},mode==='attachment'?'Файлы дополнят текущий комплект. Анализ обновится с учётом новых данных.':mode==='version'?'Загрузите полный новый комплект. Предыдущая версия и её решения останутся в истории.':state.health?.preview?'Используйте только учебные файлы.':'Модель необязательна. Распознавание нужно только для сканов и фотографий.'));
  const submit=button(submitLabel,upload,'primary','arrow-right'),cancel=button(mode==='new'?'Закрыть':'Отмена',closeModal,'secondary');
  const discard=mode==='new'?button('Сбросить комплект',()=>{
    if(!activeModal(body)||state.uploading||pendingNewUpload!==collector)return;
    const clear=()=>{if(state.uploading||pendingNewUpload!==collector)return;retireNewUpload(collector);openUpload('new');};
    if(!hasUnsentUploadExpectations()){clear();return;}
    const confirmation=node('p',{},confirmed?'Договор уже сохранён. Сброс удалит только неотправленный текст ожиданий из этого окна.':'Вы сможете выбрать файлы заново. Этот текст ещё не сохранён в заметках договора.');
    modal('Сбросить незавершённый комплект?','Текст ожиданий будет удалён из этого окна. Исходные файлы на устройстве останутся.',confirmation,[button('Продолжить комплект',()=>{if(activeModal(confirmation))collector.resume();},'secondary'),button('Сбросить текст и файлы',()=>{if(activeModal(confirmation))clear();},'primary')]);
  },'ghost small'):null;
  const actions=discard?[cancel,discard,submit]:[cancel,submit];
  function resume(){
    if(state.uploading)return false;
    if(collector&&pendingNewUpload!==collector)return false;
    if(!confirmed)retained.textContent='Незавершённый комплект восстановлен. Файлы и ожидания сохранены только в этом окне.';
    modal(title,mode==='attachment'?`К договору «${current.title}»`:mode==='version'?'Предыдущие файлы останутся в истории.':'Все выбранные файлы составят один договор и будут разобраны вместе.',body,actions,{documentId:mode==='new'?null:current.id});return true;
  }
  function transferred(){if(collector)retireNewUpload(collector);}
  profile.onchange=party.onchange=invalidateUploadIntent;
  function addFiles(items){if(items.length)invalidateUploadIntent();files.push(...items);renderFiles();}
  function renderFiles(){body.querySelector('.modal-error')?.remove();const count=mode==='attachment'?arr(current.files).length:0;summary.textContent=`${count?`В договоре: ${count} · добавляем: `:'Выбрано файлов: '}${files.length} · ${sizeLabel(files.reduce((sum,f)=>sum+f.size,0))}`;listing.replaceChildren();files.forEach((f,i)=>listing.append(node('div',{class:'upload-file'},icon('file'),node('span',{class:'upload-file-info'},node('strong',{},f.name),node('small',{},sizeLabel(f.size))),node('button',{type:'button',class:'icon-button','aria-label':`Убрать ${f.name}`,onclick:()=>{invalidateUploadIntent();files.splice(i,1);renderFiles();}},icon('close')))));submit.disabled=!files.length;}
  async function upload(){
    if(!files.length||submit.disabled)return;
    if(state.uploading){toast('Файлы уже загружаются.');return;}
    const invalid=uploadValidation(files,{existingCount:mode==='attachment'?arr(current?.files).length:0});
    if(invalid){modalError(body,new Error(invalid));return;}
    const owner=beginUpload();state.uploading=true;submit.disabled=true;cancel.disabled=true;if(discard)discard.disabled=true;drop.inert=true;listing.inert=true;addMore.disabled=true;input.disabled=true;profile.disabled=true;party.disabled=true;
    submit.replaceChildren(node('span',{class:'spinner','aria-hidden':'true'}),confirmed?'Передаём ожидания…':'Загружаем…');
    const selection=Object.freeze([...files]),signature=JSON.stringify([mode,current?.id||null,profile.value,party.value]);
    if(!intent||intent.signature!==signature||selection.length!==intent.files.length||selection.some((file,index)=>file!==intent.files[index])){
      operationId=globalThis.crypto?.randomUUID?.()||`upload-${Date.now()}-${Math.random().toString(36).slice(2)}`;
      intent=Object.freeze({signature,files:selection});
    }
    const form=new FormData();intent.files.forEach(f=>form.append('files',f));form.append('profile',profile.value);form.append('party',party.value);form.append('operation_id',operationId);
    if(mode==='attachment')form.append('document_id',current.id);if(mode==='version')form.append('parent_id',current.id);
    let created=confirmed;
    try{
      if(!created){
        const result=await api('/api/documents',{method:'POST',body:form});
        if(!result||typeof result.id!=='string'||!result.id.trim()||typeof result.title!=='string'||!Number.isInteger(result.source_revision)||result.source_revision<1||!Object.hasOwn(STATUS,result.status)||!Array.isArray(result.files))throw new Error('Ответ сервиса не соответствует ожидаемому формату. Файлы остаются выбраны; повторите загрузку.');
        created=confirmed=result;
      }
      const expectations=mode==='new'?notes.value:'';
      if(collector&&pendingNewUpload===collector&&expectations.trim()){
        if(state.current?.id===created.id)captureDrafts();
        const prior=drafts.entries.get(drafts.key(created.id,'notes')),visible=state.current?.id===created.id?state.current:null;
        const value=prior?prior.value:visible?.notes??created.notes??'',changed=prior?prior.dirty||prior.revision>0:visible&&visible.edit_tokens?.notes!==created.edit_tokens?.notes;
        if(value!==expectations&&(changed||String(value).trim()))throw Object.assign(new Error('Заметки этого договора уже изменены. Ожидания остались в этом окне: перенесите нужный текст вручную, затем сбросьте незавершённый комплект.'),{code:'upload_expectations_conflict'});
      }
      const open=ownsUploadView(owner,body);
      if(activeModal(body))closeModal();
      if(!expectations.trim())transferred();
      if(await acceptCreatedDocument(created,{notes:expectations,open,onNotesAccepted:transferred})===false||isDeletedDocument(created.id)){
        if(collector&&pendingNewUpload===collector)throw new Error('Загруженный договор удалён. Текст ожиданий остался в этом окне.');
        return;
      }
      announce(mode==='attachment'?'Файлы добавлены. Обновляем анализ.':mode==='version'?'Новая версия создана.':'Комплект загружен. Начинаем разбор.');
    }catch(e){
      if(created){
        if(collector&&pendingNewUpload===collector){
          cancel.disabled=false;discard.disabled=false;submit.disabled=isDeletedDocument(created.id)||e.code==='upload_expectations_conflict';submit.replaceChildren(icon('arrow-right'),'Передать ожидания в заметки');
          retained.textContent=isDeletedDocument(created.id)?'Договор удалён. Скопируйте текст ожиданий или явно сбросьте его.':e.code==='upload_expectations_conflict'?'Заметки уже изменены. Скопируйте нужные ожидания в заметки, затем явно сбросьте этот незавершённый комплект.':'Файлы уже загружены. Повтор передаст ожидания в заметки без новой загрузки файлов.';
          modalError(body,e);collector.recoveryNotice?.remove();collector.recoveryNotice=toast('Ожидания ещё не переданы в заметки. Текст сохранён в этом окне.',{error:true,persistent:true,action:{label:'Вернуться к ожиданиям',run:resume}});
          if(!isDeletedDocument(created.id)&&(!$('modal').open||activeModal(body)))modal('Ожидания не переданы','Комплект уже сохранён; повторно загружать файлы не нужно.',node('div',{},notice(e.message,'warning'),node('p',{},'Ваш текст ожиданий остаётся в незавершённом комплекте.')),[button('Закрыть',closeModal,'secondary'),button('Вернуться к ожиданиям',resume,'secondary'),button('Открыть заметки',async()=>{if(isDeletedDocument(created.id))return false;closeModal();await selectDocument(created.id);if(state.current?.id!==created.id)return false;setTab('notes');return true;},'primary')],{documentId:created.id});
        }
        else if(!$('modal').open||activeModal(body))showCreatedRecovery(created,e);
        else toast('Комплект сохранён, но отображение не обновилось.',{error:true,persistent:true,action:{label:'Открыть загруженный договор',run:async()=>{if(isDeletedDocument(created.id))return false;await selectDocument(created.id);return state.current?.id===created.id;}}});
      }
      else{
        submit.disabled=false;cancel.disabled=false;if(discard)discard.disabled=false;drop.inert=false;listing.inert=false;addMore.disabled=false;input.disabled=false;profile.disabled=false;party.disabled=false;submit.replaceChildren(icon('arrow-right'),submitLabel);
        if(!e.status)body.append(node('p',{class:'modal-note'},'При потере соединения проверьте список договоров перед повторной загрузкой. Файлы остаются выбранными в этом окне.'));
        modalError(body,e);
        if(!activeModal(body)){
          const recovery=node('div',{class:'upload-recovery',role:'alert'},node('p',{},'Загрузка не завершилась. '+e.message),button('Вернуться к загрузке',()=>{resume();recovery.remove();},'secondary small','repeat'));
          $('toast-region').append(recovery);
        }
      }
    }finally{state.uploading=false;}
  }
  if(mode==='new'){collector={notes,resume,fileNames:()=>files.map(file=>file.name),matches:incoming=>incoming.length===files.length&&incoming.every((file,index)=>file===files[index])};pendingNewUpload=collector;}
  modal(title,mode==='attachment'?`К договору «${current.title}»`:mode==='version'?'Предыдущие файлы останутся в истории.':'Все выбранные файлы составят один договор и будут разобраны вместе.',body,actions,{documentId:mode==='new'?null:current.id});renderFiles();
}
function openOcr(s){const documentId=state.current.id,sequence=state.selectSequence,expectedRevision=s.revision||1,sourceRevision=state.current.source_revision,baseText=s.text||'';const f=arr(state.current.files).find(x=>x.id===s.file_id);if(!f)return;const ta=node('textarea',{class:'ocr-textarea',id:'ocr-correction',value:baseText,maxLength:16000,readOnly:isV2()});const original=s.original_text??s.text;const right=node('div',{},node('div',{class:'input-group'},node('label',{htmlFor:'ocr-correction'},'Уточнённый текст фрагмента'),ta,node('small',{},'Проверьте цифры, даты, проценты и отрицания. Не меняйте содержание договора — исправляйте только распознавание.')),node('details',{class:'details-block'},node('summary',{},'Первоначально распознанный текст'),node('div',{class:'details-content ocr-original'},original)));
  const left=node('div',{class:'ocr-image-panel'},pageImage(f,Number(s.page),{selected:[s.id],interactive:false}));const body=node('div',{},node('div',{class:'ocr-grid'},left,right),notice(isV2()?'Подтверждение не меняет текст. Исправить текст в версии 2 пока нельзя: если он расходится с оригиналом, не подтверждайте его.':'Оригинал страницы сохранится. Подтверждение не меняет текст; после исправления результаты будут рассчитаны заново.'));
  const save=button('Текст верен · сохранить',async()=>{if(!ta.value.trim()){modalError(body,new Error('Текст фрагмента не может быть пустым.'));return;}const unchanged=ta.value===baseText;save.disabled=true;try{if(!sameDocumentView(documentId,sequence))throw new Error('Документ изменился. Откройте источник заново.');captureDrafts();if(!await flushBeforeAction())return;const id=documentId;const d=await api(`/api/documents/${id}/spans/${s.id}${unchanged?'/confirm':''}`,{method:unchanged?'POST':'PATCH',body:unchanged?{expected_revision:expectedRevision,source_revision:sourceRevision}:{text:ta.value,expected_revision:expectedRevision}});if(activeModal(body))closeModal();if(isDeletedDocument(id)||isDeletedDocument(d.id))return;if(sameDocumentView(id,sequence)){state.current=d;rememberDocumentTokens(d);reconcileDocumentDrafts(d);state.renderKey='';renderDocument();schedulePoll();}toast(unchanged?'Текст проверен. Подтверждение сохранено.':'Исправление сохранено. Повторно проверяем документ.');}catch(e){modalError(body,e);}finally{save.disabled=false;}},'primary','check');ta.addEventListener('input',()=>{save.textContent=ta.value===baseText?'Текст верен · сохранить':'Уточнить и перепроверить';});modal('Проверьте текст рядом с оригиналом',`${s.file_name} · ${sourceLabel(s)} · редакция распознавания ${expectedRevision}`,body,[button('Отмена',closeModal,'secondary'),save],{wide:true,documentId});setTimeout(()=>left.querySelector('.source-box.selected')?.scrollIntoView({block:'center'}),80);}

async function openExport(){
  const d=state.current;if(!d)return;if(PROCESSING.has(d.status)){toast('Дождитесь завершения анализа.');return;}
  captureDrafts();if(!await flushBeforeAction()||state.current?.id!==d.id)return;
  const personal=node('div',{class:'export-options'});
  for(const [format,title,description] of [['html','Мой короткий итог · HTML','Ключевые условия, базовые замечания и решения, мои заметки и вопросы. Отдельные отчёты Sol и ТК РФ не входят.'],['docx','Мой короткий итог · DOCX','Тот же личный итог в редактируемом документе.'],['txt','Мой короткий итог · TXT','Обычный текст для заметок и дальнейшей работы.']])personal.append(node('a',{class:'export-option',href:`/api/documents/${d.id}/export?view=brief&format=${format}`,download:''},icon('file'),node('span',{},node('strong',{},title),node('small',{},description)),icon('download')));
  const full=node('div',{class:'details-content export-options'});
  for(const format of ['docx','html','json'])full.append(node('a',{class:'export-option',href:`/api/documents/${d.id}/export?format=${format}`,download:''},icon('layers'),node('span',{},node('strong',{},`Полный отчёт · ${format.toUpperCase()}`),node('small',{},format==='json'?'Техническая структура: публичные данные, включая сохранённые варианты ТК РФ. Отдельный отчёт Sol и его чат не включены.':'Условия, базовые замечания и решения, основной отчёт ТК РФ, ответы локального сервиса, правки, история, личные заметки и вопросы. Отдельный отчёт Sol и его чат, а также другие варианты ТК РФ не включены.')),icon('download')));
  modal('Сохранить результат','Личный итог: ваши записи и решения по базовым замечаниям. HTML/DOCX полного отчёта используют основной отчёт ТК РФ независимо от выбранной версии просмотра.',node('div',{},personal,node('details',{class:'details-block'},node('summary',{},'Полный отчёт и данные анализа'),full),node('p',{class:'modal-note'},'Экспорт включает личные заметки. Перед передачей другим людям проверьте содержимое. DOCX — отдельный отчёт, а не исправления в исходном договоре.')),[button('Готово',closeModal,'secondary')],{documentId:d.id});
}

function openDocumentMenu(){const d=state.current;if(!d)return;const body=node('div',{class:'menu-actions'},soonIf(button('Добавить файл к договору',()=>{closeModal();openUpload('attachment');},'secondary','paperclip')),button('Скачать итог или отчёт',()=>{closeModal();openExport();},'secondary','download'),button('Загрузить новую версию',()=>{closeModal();openUpload('version');},'secondary','history'),button('Переименовать',openRename,'secondary','edit'),reanalysisButton('secondary',true),button('Открыть версии и заметки',()=>{closeModal();setTab('notes');},'secondary','note'),button('Удалить этот документ',openDelete,'danger','trash'));modal('Действия с документом',d.title,body,[button('Закрыть',closeModal,'secondary')],{documentId:d.id});}
function openRename(){const d=state.current,sequence=state.selectSequence;if(!d)return;const input=node('input',{id:'rename-input',type:'text',value:d.title||'',maxLength:180});const body=node('div',{class:'input-group'},node('label',{htmlFor:'rename-input'},'Название в библиотеке документов'),input);const save=button('Сохранить',async()=>{const title=input.value.trim();if(!title){modalError(body,new Error('Укажите название документа.'));return;}save.disabled=true;try{const updated=await reviewWrite(d.id,`/api/documents/${d.id}`,{method:'PATCH',body:{title}});if(sameDocumentView(d.id,sequence)){state.current=updated;rememberDocumentTokens(updated);reconcileDocumentDrafts(updated);renderDocument();}if(activeModal(body))closeModal();await refreshDocuments();toast('Название сохранено.');}catch(e){if(e.code==='edit_conflict'){await refreshAfterConflict(d.id,sequence);if(activeModal(body)&&sameDocumentView(d.id,sequence))modalError(body,new Error(`Сохранённое название: «${state.current.title}». Ваш вариант остаётся в поле. Нажмите «Сохранить», если хотите заменить им это название.`));}else if(activeModal(body))modalError(body,e);}finally{save.disabled=false;}},'primary','check');modal('Название документа','Имя исходного файла останется прежним.',body,[button('Отмена',closeModal,'secondary'),save],{documentId:d.id});input.focus();input.select();input.addEventListener('keydown',e=>{if(e.key==='Enter'){e.preventDefault();save.click();}});}
function openDelete(){
  const d=state.current;if(!d)return;
  const body=node('div',{},node('p',{class:'delete-warning'},`Будут удалены «${d.title}», файлы этой версии, анализ, вопросы и заметки. Другие версии нужно удалять отдельно. Действие нельзя отменить.`),node('ul',{class:'delete-files'},arr(d.files).map(f=>node('li',{},f.name))));
  const remove=button('Удалить документ',async()=>{
    remove.disabled=true;
    try{await api(`/api/documents/${d.id}`,{method:'DELETE'});}catch(e){modalError(body,e);remove.disabled=false;return;}
    const cleanup=cleanupDocumentDrafts(d.id);
    if(activeModal(body)){closeModal();$('modal-content')?.replaceChildren();}
    clearDeletedDocumentView(d.id);
    renderSidebar();
    if(cleanup.status==='deleted_cleanup_pending')toast('Документ удалён. Не удалось очистить его черновики в этом браузере.',{error:true,persistent:true,action:{label:'Повторить очистку',run:()=>cleanupDocumentDrafts(d.id).status==='deleted'}});
    else toast('Документ и связанные с этой версией данные удалены.');
    try{await refreshDocuments();}catch(e){toast(`Документ удалён. Не удалось обновить список: ${e.message}`,{error:true});}
  },'danger','trash');
  modal('Удалить документ?',`Версия ${d.version||1}`,body,[button('Оставить',closeModal,'secondary'),remove],{documentId:d.id});
}

async function openSettings(){const body=node('div',{},node('div',{class:'chat-wait'},node('span',{class:'spinner'}),'Проверяем локальные компоненты…'));modal('Настройки Пункта','Проверяем компоненты на устройстве запуска Пункта.',body,[button('Закрыть',closeModal,'secondary')]);try{const r=await Promise.allSettled([api('/api/health'),api('/api/settings'),api('/api/legal')]);if(r[0].status==='fulfilled'){state.health=r[0].value;state.csrf=state.health.csrf_token||state.csrf;renderHealth();}if(r[1].status==='fulfilled')state.settings=r[1].value;if(r[2].status==='fulfilled')state.legal=r[2].value;if(r[0].status==='rejected')throw r[0].reason;if(r[1].status==='rejected')throw r[1].reason;if(activeModal(body))renderSettings();}catch(e){if(activeModal(body))body.replaceChildren(notice(e.message,'error'),button('Проверить ещё раз',openSettings,'secondary small','repeat'));}}
function renderSettings(){
  const h=state.health||{},s=state.settings||{},basic=s.mode==='rules',invalid=Boolean(s.settings_error);
  const wasExpanded=Boolean($('settings-advanced')?.open);
  const status=node('div',{class:`settings-status ${basic&&!invalid||h.model_available?'':'warning'}`},node('strong',{},icon(basic&&!invalid||h.model_available?'check':'info'),invalid?'Нужно исправить настройки':basic?'Можно начать без модели':h.model_available?'Локальная модель готова':'Можно начать с базового разбора'),node('p',{},modelConnectionMessage(h,s)));
  const provider=node('select',{id:'settings-provider'},option('ollama','Ollama',s.provider||'ollama'),option('openai','Другой локальный сервер',s.provider));
  const base=node('input',{id:'settings-url',type:'url',value:s.base_url||'http://127.0.0.1:11434'});
  const modelInput=node('input',{id:'settings-model',type:'text',value:s.model||'',placeholder:'Имя из списка установленных моделей',maxLength:200});
  const timeout=node('input',{id:'settings-timeout',type:'number',value:s.timeout||120,min:10,max:MAX_LLM_TIMEOUT,step:10});
  const mode=node('select',{id:'settings-mode'},option('auto','Использовать модель, если доступна',basic?'rules':'auto'),option('rules','Базовый разбор без модели',basic?'rules':'auto'));
  const body=node('div',{},status);
  if(invalid)body.append(notice(`Сохранённые настройки требуют исправления: ${s.settings_error} Проверьте значения ниже и сохраните их.`,'error'));
  if(h.preview)body.prepend(notice('Это демонстрационная среда на сервере. Используйте только учебные файлы.','warning'));
  function group(label,id,input,hint){return node('div',{class:'input-group'},node('label',{htmlFor:id},label),input,hint?node('small',{},hint):null);}
  body.append(group('Как выполнять разбор','settings-mode',mode,'Базовый режим извлекает условия и находит цитаты. Модель добавляет объяснения и проекты формулировок. Если она недоступна, остаётся базовый разбор.'));
  const connection=node('div',{class:'details-content'},group('Программа модели','settings-provider',provider),group('Название установленной модели','settings-model',modelInput),group('Адрес программы модели','settings-url',base,'Локальный адрес: http://127.0.0.1:порт или http://[::1]:порт. Для Ollama обычно http://127.0.0.1:11434.'),group('Сколько ждать ответ, секунд','settings-timeout',timeout,'Для медленной локальной модели можно увеличить до 30 минут.'));
  if(h.model_error)connection.append(node('p',{class:'modal-note'},`Подробности проверки: ${h.model_error}`));
  const advanced=node('details',{class:'details-block settings-details',id:'settings-advanced',open:invalid||wasExpanded},node('summary',{},'Подключение модели · дополнительные настройки'),connection);
  body.append(advanced,node('div',{class:'help-actions'},button('Как подключить модель',()=>openSettingsHelp('model'),'ghost small','info')));
  const ocr=h.ocr||{},ocrEngine=node('select',{id:'settings-ocr-engine'},option('tesseract','Tesseract (быстро)',s.ocr_engine||'tesseract'),option('vision','Локальная модель (качественнее, медленнее)',s.ocr_engine||'tesseract'));
  body.append(node('div',{class:'help-topic'},node('h3',{},'Сканы и фотографии'),group('Как распознавать страницы','settings-ocr-engine',ocrEngine,'Текущая локальная модель должна поддерживать изображения. Страница может занять 1–1,5 минуты. При недоступном или неполном ответе используем Tesseract и покажем это рядом с файлом. В базовом режиме работает Tesseract.'),node('p',{class:'modal-note'},h.ocr_vision_available?'Локальная модель доступна для распознавания. Проверяйте текст по оригиналу.':ocr.available?'Tesseract готов: русский и английский языки доступны.':'Распознавание пока недоступно. DOCX, TXT и PDF с выделяемым текстом можно открыть уже сейчас.'),!ocr.available?button('Как включить распознавание',()=>openSettingsHelp('ocr'),'secondary small','info'):null));
  const kv=node('dl',{class:'settings-kv'},node('dt',{},'Правовые ссылки'),node('dd',{},legalReviewLabel(state.legal?.review_status)),node('dt',{},'Версия приложения'),node('dd',{},h.version||'Не указана'));
  const tk=h.tk_corpus||{};body.append(node('div',{class:'help-topic'},node('h3',{},'Проверка каждого пункта · ТК РФ'),node('p',{class:'modal-note'},tk.usable?`Локальный снимок доступен: ${tk.citable_article_count||0} статей для цитирования, редакция ${tk.edition_date||'не указана'}. Для оценки нужна подключённая модель.`:'Снимок ТК РФ недоступен или неприменим. Пункты будут явно отмечены как непроверенные.'),node('p',{class:'modal-note'},`Источник получен ${tk.source_checked_at||'дата не указана'}. Снимок нужно обновлять не реже чем раз в ${tk.freshness_max_age_days||7} дней. Актуальность официально не удостоверена.`),...arr(tk.messages).map(message=>node('p',{class:'modal-note'},message))));
  body.append(kv,node('p',{class:'modal-note'},'Сохранение настроек не меняет готовые разборы. Чтобы применить новый режим, откройте нужный договор и нажмите «Повторить анализ» рядом с кнопкой «Добавить файлы».'));
  const save=button('Сохранить и проверить',async()=>{
    save.disabled=true;
    try{
      const url=new URL(base.value.trim());if(url.protocol!=='http:'||!['127.0.0.1','[::1]'].includes(url.hostname)||url.username||url.password)throw new Error('Укажите локальный HTTP-адрес 127.0.0.1 или [::1], без логина и пароля.');
      const t=Number(timeout.value);if(!Number.isInteger(t)||t<10||t>MAX_LLM_TIMEOUT)throw new Error(`Время ожидания — целое число от 10 до ${MAX_LLM_TIMEOUT} секунд.`);
      state.settings=await api('/api/settings',{method:'PATCH',body:{provider:provider.value,base_url:base.value.trim(),model:modelInput.value.trim(),timeout:t,mode:mode.value,ocr_engine:ocrEngine.value}});
      state.health=await api('/api/health');state.csrf=state.health.csrf_token||state.csrf;renderHealth();
      if(activeModal(body))renderSettings();
      toast(state.health.mode==='rules'?'Базовый разбор включён. Можно открыть договор.':state.health.model_available?'Настройки сохранены. Модель готова.':state.health.mode==='llm'?'Настройки сохранены. Модель пока недоступна — проверьте подключение.':'Настройки сохранены. Пока доступен базовый разбор.');
    }catch(e){if(activeModal(body)){advanced.open=true;modalError(body,e);}save.disabled=false;}
  },'primary','check');
  if(isV2()){for(const control of [provider,base,modelInput,timeout,mode,ocrEngine])markSoon(control,{badge:false});markSoon(save);body.prepend(notice('Смена настроек модели скоро появится. Сейчас они задаются при запуске сервера.'));}
  modal('Настройки Пункта','Первый договор можно разобрать без модели.',body,[button('Закрыть',closeModal,'secondary'),save]);
}
async function changeContext(key,value){const d=state.current,sequence=state.selectSequence;if(!d||value===d[key])return;captureDrafts();if(!await flushBeforeAction())return;try{const updated=await reviewWrite(d.id,`/api/documents/${d.id}`,{method:'PATCH',body:{[key]:value}});if(sameDocumentView(d.id,sequence)){state.current=updated;rememberDocumentTokens(updated);reconcileDocumentDrafts(updated);renderDocument();schedulePoll();}toast('Контекст обновлён. Перепроверяем выводы для выбранной стороны и типа.');}catch(e){if(e.code==='edit_conflict')await refreshAfterConflict(d.id,sequence);else if(sameDocumentView(d.id,sequence))renderDocument();toast(e.message,{error:true});}}

function bindEvents(){document.querySelectorAll('[data-icon]').forEach(n=>n.replaceChildren(icon(n.dataset.icon)));$('new-document').addEventListener('click',()=>quickUpload());$('document-search').addEventListener('input',renderSidebar);$('health-button').addEventListener('click',()=>{setSidebarOpen(false,{focus:false});openSettings();});$('mobile-settings').addEventListener('click',openSettings);$('toggle-sidebar').addEventListener('click',()=>setSidebarOpen(!navigationState.sidebarOpen));$('rename-document').addEventListener('click',openRename);$('add-files').addEventListener('click',()=>openUpload('attachment'));$('reanalyze-document').addEventListener('click',reanalyze);$('export-document').addEventListener('click',openExport);$('document-menu').addEventListener('click',openDocumentMenu);
  for(const [v,l]of Object.entries(PROFILES))$('profile-select').append(option(v,l,'auto'));for(const [v,l]of Object.entries(PARTIES))$('party-select').append(option(v,l,'neutral'));$('profile-select').addEventListener('change',e=>changeContext('profile',e.target.value));$('party-select').addEventListener('change',e=>changeContext('party',e.target.value));$('viewer-zoom').addEventListener('change',e=>{state.zoom=Number(e.target.value)||1;renderViewer();persistView();});$('fit-page').addEventListener('click',()=>{state.zoom=1;renderViewer();$('viewer-scroll').scrollLeft=0;persistView();});$('viewer-file').addEventListener('change',e=>{state.fileId=e.target.value;state.page=1;state.sourceIds=[];state.activeSourceId=null;clearTransientSelection();state.renderKey='';renderViewer();persistView();});$('viewer-page-input')?.addEventListener('change',e=>goToLocalPage(e.target.value));$('viewer-page-input')?.addEventListener('keydown',e=>{if(e.key==='Enter'){e.preventDefault();goToLocalPage(e.target.value);}});$('previous-page').addEventListener('click',()=>moveViewerPage(-1));$('next-page').addEventListener('click',()=>moveViewerPage(1));$('modal').addEventListener('click',e=>{if(e.target===$('modal'))closeModal();});
  document.addEventListener('keydown',e=>{if((e.metaKey||e.ctrlKey)&&e.key.toLowerCase()==='o'){e.preventDefault();quickUpload();}if((e.metaKey||e.ctrlKey)&&e.key.toLowerCase()==='k'){e.preventDefault();if(!$('modal').open){setLibraryOpen(true,{focus:false});setSidebarOpen(true,{focus:false});revealInScrollOwners($('document-search'));$('document-search').focus();}}handleSidebarEscape(e);});window.addEventListener('beforeunload',()=>{captureWorkspaceScroll();persistView();});
}
if(window.addEventListener)window.addEventListener('storage',receiveDocumentDeletion);
bindEvents();bindUxEvents();renderWelcome();boot();
